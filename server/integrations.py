# Интеграции: ИИ-распознавание фото и Telegram-бот.
# Обе работают только если ключ задан в .env — до этого функции честно
# сообщают, что нужна настройка.
import base64
import json
import re
import ssl
import urllib.parse
import urllib.request
import uuid

from . import config, database

# ===== ИИ =====

DEFAULT_MODELS = {
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
}

# Адрес GigaChat (можно переопределить через AI_BASE_URL) — проверен, работает
GIGA_API_BASE = "https://gigachat.devices.sberbank.ru/api/v1"


def _http_json(url: str, payload: dict, headers: dict, unverified_tls: bool = False) -> dict:
    import ssl
    context = None
    if unverified_tls:
        # Сбер использует российские TLS-сертификаты, которых нет
        # в стандартном наборе Python — для их хостов отключаем проверку
        context = ssl._create_unverified_context()
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60, context=context) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _gigachat_token() -> str:
    """Токен GigaChat живёт 30 минут — берём новый перед каждым запросом."""
    payload = "scope=GIGACHAT_API_PERS".encode("utf-8")
    req = urllib.request.Request(
        "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
        data=payload,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),
            "Authorization": f"Basic {config.AI_API_KEY}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30, context=ssl._create_unverified_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))["access_token"]


def _gigachat_upload_image(token: str, image_bytes: bytes, mime_type: str) -> str:
    """Загружает картинку в хранилище GigaChat и возвращает её file_id."""
    base = config.AI_BASE_URL or GIGA_API_BASE
    boundary = "----capsula" + uuid.uuid4().hex
    pre = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="purpose"\r\n\r\n'
        "general\r\n"
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="packaging"\r\n'
        f"Content-Type: {mime_type}\r\n\r\n"
    ).encode("utf-8")
    post = f"\r\n--{boundary}--\r\n".encode("utf-8")
    body = pre + image_bytes + post

    req = urllib.request.Request(
        f"{base}/files",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60, context=ssl._create_unverified_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))["id"]


def recognize_medicine(image_bytes: bytes, mime_type: str) -> dict:
    """Отправляет фото в ИИ и просит вернуть JSON с полями лекарства.

    Возвращает {"recognized": bool, "message": str, "fields": {...}}.
    """
    if not config.ai_configured():
        return {
            "recognized": False,
            "message": (
                "ИИ-распознавание пока не настроено. Вставь API-ключ в файл .env "
                "(AI_API_KEY) и перезапусти сервер — после этого фото будет "
                "распознаваться автоматически."
            ),
            "fields": {},
        }

    prompt = (
        "На фото упаковка лекарства. Определи: название препарата (name), "
        "для чего применяется (purpose), дозировку с упаковки (dosage, например '500 мг'). "
        'Ответь строго JSON-объектом без пояснений: {"name": "...", "purpose": "...", "dosage": "..."} '
        "Если поле определить не удалось — поставь пустую строку."
    )
    b64 = base64.b64encode(image_bytes).decode("ascii")
    image_url = f"data:{mime_type};base64,{b64}"

    try:
        if config.AI_PROVIDER == "gigachat":
            base = config.AI_BASE_URL or GIGA_API_BASE
            token = _gigachat_token()
            file_id = _gigachat_upload_image(token, image_bytes, mime_type)
            model = config.AI_MODEL or "GigaChat-2-Pro"
            raw = _http_json(
                f"{base}/chat/completions",
                {
                    "model": model,
                    "messages": [
                        {
                            "role": "user",
                            "content": prompt,
                            "attachments": [file_id],
                        }
                    ],
                    "max_tokens": 500,
                },
                {"Authorization": f"Bearer {token}"},
                unverified_tls=True,
            )
            text = raw["choices"][0]["message"]["content"]
        elif config.AI_PROVIDER == "gemini":
            model = config.AI_MODEL or DEFAULT_MODELS["gemini"]
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={config.AI_API_KEY}"
            )
            payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": mime_type, "data": b64}},
                        ]
                    }
                ]
            }
            raw = _http_json(url, payload, {})
            text = raw["candidates"][0]["content"]["parts"][0]["text"]
        else:  # openai-совместимый API (OpenAI, Cloud.ru и подобные)
            model = config.AI_MODEL or DEFAULT_MODELS["openai"]
            base = config.AI_BASE_URL or "https://api.openai.com/v1"
            raw = _http_json(
                f"{base}/chat/completions",
                {
                    "model": model,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": image_url},
                                },
                            ],
                        }
                    ],
                    "max_tokens": 500,
                },
                {"Authorization": f"Bearer {config.AI_API_KEY}"},
            )
            text = raw["choices"][0]["message"]["content"]
    except Exception as e:  # сеть, ключ, лимиты — показываем пользователю
        return {
            "recognized": False,
            "message": f"Не удалось связаться с ИИ: {e}. Проверь ключ в .env и подключение к интернету.",
            "fields": {},
        }

    fields = _parse_fields(text)
    if not fields.get("name"):
        return {
            "recognized": False,
            "message": "ИИ не смог определить название препарата по этому фото. Попробуй снимок ближе и чётче.",
            "fields": {},
        }
    return {"recognized": True, "message": "", "fields": fields}


def _parse_fields(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return {k: str(data.get(k) or "").strip() for k in ("name", "purpose", "dosage")}


# ===== Telegram =====

class TelegramError(Exception):
    pass


def tg_call(method: str, payload: dict | None = None) -> dict:
    """Вызов метода Telegram Bot API."""
    if not config.telegram_configured():
        raise TelegramError("Токен бота не задан в .env (TELEGRAM_BOT_TOKEN).")
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{method}"
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise TelegramError(f"Ошибка Telegram API: {e}") from e
    if not result.get("ok"):
        raise TelegramError(f"Telegram API ответил ошибкой: {result.get('description')}")
    return result["result"]


def get_bot_username() -> str | None:
    try:
        return tg_call("getMe").get("username")
    except TelegramError:
        return None


def send_message(chat_id: str, text: str) -> None:
    tg_call("sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML"})


def send_reminder(chat_id: str, text: str, reminder_id: int) -> None:
    """Напоминание с кнопками «Принял / Не принял / Через 10 минут»."""
    tg_call(
        "sendMessage",
        {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "reply_markup": {
                "inline_keyboard": [[
                    {"text": "✅ Принял", "callback_data": f"took:{reminder_id}"},
                    {"text": "❌ Не принял", "callback_data": f"skip:{reminder_id}"},
                ], [
                    {"text": "⏰ Через 10 минут", "callback_data": f"snooze:{reminder_id}"},
                ]]
            },
        },
    )


def _answer_callback(callback_id: str, text: str) -> None:
    try:
        tg_call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})
    except TelegramError:
        pass


def _edit_message(chat_id: str, message_id: str, text: str) -> None:
    try:
        tg_call(
            "editMessageText",
            {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML"},
        )
    except TelegramError:
        pass  # сообщение уже могли отредактировать — не критично


def handle_callback_query(cb: dict) -> None:
    """Нажатие на «✅ Принял» / «❌ Не принял» под напоминанием."""
    kind, _, rem_id_raw = (cb.get("data") or "").partition(":")
    if kind not in ("took", "skip", "snooze") or not rem_id_raw.isdigit():
        return
    message = cb.get("message") or {}
    chat_id = str(message.get("chat", {}).get("id", ""))
    if not chat_id:
        return

    # находим пользователя по чату
    with database.get_db() as db:
        link = db.execute(
            "SELECT user_id FROM telegram_links WHERE chat_id = ?", (chat_id,)
        ).fetchone()
    if not link:
        _answer_callback(cb["id"], "Сначала привяжи аптечку в приложении")
        return
    user_id = link["user_id"]

    reminder = database.get_reminder_by_id(int(rem_id_raw))
    if not reminder or reminder["user_id"] != user_id:
        _answer_callback(cb["id"], "Это напоминание не найдено")
        return

    base_text = message.get("text") or "Напоминание"
    if kind == "took":
        result = database.decrement_medicine(user_id, reminder["medicine"])
        if result:
            med, qty = result
            add = f"✅ <b>Принято</b>: {reminder['medicine']}\n📦 Осталось: {qty:g} {med['unit']}"
            if qty == 0:
                add += "\n⚠️ Запас закончился — пора в аптеку!"
            note = "принято"
        else:
            add = f"✅ <b>Принято</b>: {reminder['medicine']}\n(не нашла это лекарство в аптечке — количество не меняла)"
            note = "принято"
    elif kind == "skip":
        add = "❌ <b>Не принято</b> — записала, в следующий раз напомню"
        note = "не принял"
    else:  # snooze
        database.add_snooze(user_id, reminder["id"], minutes=10)
        add = "⏰ <b>Хорошо, напомню через 10 минут</b>"
        note = "напомню через 10 минут"
    _edit_message(chat_id, str(message.get("message_id", "")), base_text + "\n\n" + add)
    _answer_callback(cb["id"], note)


def new_link_code() -> str:
    return uuid.uuid4().hex[:8].upper()


def handle_bot_update(update: dict) -> None:
    """Обработка апдейтов бота: /start с кодом привязки + кнопки напоминаний."""
    if update.get("callback_query"):
        handle_callback_query(update["callback_query"])
        return
    message = update.get("message") or update.get("channel_post")
    if not message:
        return
    chat_id = str(message["chat"]["id"])
    text = (message.get("text") or "").strip()

    if text.startswith("/start"):
        parts = text.split()
        if len(parts) >= 2:
            user_id = database.consume_link_code(parts[1].upper())
            if user_id:
                database.link_chat(user_id, chat_id)
                name = database.get_user_by_id(user_id)["name"]
                send_message(
                    chat_id,
                    f"✅ Аптечка Capsula привязана, {name}!\n"
                    "Буду напоминать о приёме лекарств и сроках годности.",
                )
                return
        send_message(
            chat_id,
            "Привяжи аптечку: в приложении открой «Напоминания» → «Подключить Telegram-бота», "
            "сгенерируй код и пришли мне команду /start с этим кодом.",
        )
    else:
        send_message(chat_id, "Я понимаю только команду /start с кодом привязки 🙂")
