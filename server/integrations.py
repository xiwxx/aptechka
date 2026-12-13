# Интеграции: ИИ-распознавание фото и Telegram-бот.
# Обе работают только если ключ задан в .env — до этого функции честно
# сообщают, что нужна настройка.
import base64
import json
import re
import urllib.parse
import urllib.request
import uuid

from . import config, database

# ===== ИИ =====

DEFAULT_MODELS = {"gemini": "gemini-2.0-flash", "openai": "gpt-4o-mini"}


def _http_json(url: str, payload: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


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

    try:
        if config.AI_PROVIDER == "gemini":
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
        else:  # openai-совместимый API
            model = config.AI_MODEL or DEFAULT_MODELS["openai"]
            raw = _http_json(
                "https://api.openai.com/v1/chat/completions",
                {
                    "model": model,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:{mime_type};base64,{b64}"},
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


def new_link_code() -> str:
    return uuid.uuid4().hex[:8].upper()


def handle_bot_update(update: dict) -> None:
    """Обработка сообщения боту: поддерживаем /start с кодом привязки."""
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
