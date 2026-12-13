# Capsula — сервер приложения.
# FastAPI + SQLite. Раздаёт фронтенд и предоставляет API:
#   авторизация, CRUD лекарств/напоминаний/семьи,
#   ИИ-распознавание по фото (нужен ключ в .env),
#   привязка Telegram-бота (нужен токен в .env).
import hashlib
import secrets
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, database, integrations, notifier

ROOT = Path(__file__).resolve().parent.parent

BOT_USERNAME = None  # узнаём при старте, если токен задан


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), 100_000
    ).hex()


def make_salt() -> str:
    return secrets.token_hex(16)


def auth(request: Request) -> dict:
    """Зависимость: пользователь по токену из заголовка Authorization."""
    header = request.headers.get("Authorization", "")
    token = header.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(401, "Нужна авторизация.")
    user = database.get_user_by_token(token)
    if not user:
        raise HTTPException(401, "Сессия истекла. Войдите заново.")
    return {"user": user, "token": token}


def public_user(user) -> dict:
    return {"id": user["id"], "name": user["name"], "email": user["email"]}


# ===== lifespan: инициализация базы + фоновые задачи бота =====

@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    global BOT_USERNAME
    if config.telegram_configured():
        try:
            BOT_USERNAME = integrations.get_bot_username()
        except integrations.TelegramError as e:
            print(f"[telegram] {e}")
        if BOT_USERNAME:
            print(f"[telegram] бот запущен: @{BOT_USERNAME}")
            app.state.bot_task = asyncio_create_task(notifier.bot_polling_loop())
            app.state.scheduler_task = asyncio_create_task(notifier.scheduler_loop())
        else:
            print("[telegram] токен задан, но Telegram API недоступен — уведомления выключены")
    else:
        print("[telegram] токен не задан в .env — Telegram-бот отключён (это нормально до настройки)")
    if not config.ai_configured():
        print("[ai] ключ ИИ не задан в .env — распознавание по фото вернёт подсказку (это нормально до настройки)")
    yield
    for attr in ("bot_task", "scheduler_task"):
        task = getattr(app.state, attr, None)
        if task:
            task.cancel()


def asyncio_create_task(coro):
    import asyncio
    return asyncio.create_task(coro)


app = FastAPI(title="Capsula API", lifespan=lifespan)


# ===== АВТОРИЗАЦИЯ =====

@app.post("/api/auth/register")
def register(body: dict):
    name = (body.get("name") or "").strip()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    if not name or not email or not password:
        raise HTTPException(400, "Заполните все поля.")
    import re
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(400, "Некорректный email.")
    if len(password) < 4:
        raise HTTPException(400, "Пароль должен быть минимум 4 символа.")
    if database.get_user_by_email(email):
        raise HTTPException(400, "Этот email уже зарегистрирован.")
    salt = make_salt()
    user = database.create_user(name, email, hash_password(password, salt), salt)
    token = secrets.token_hex(32)
    database.create_session(user["id"], token)
    return {"token": token, "user": public_user(user)}


@app.post("/api/auth/login")
def login(body: dict):
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    if not email or not password:
        raise HTTPException(400, "Введите email и пароль.")
    user = database.get_user_by_email(email)
    if not user or user["password_hash"] != hash_password(password, user["salt"]):
        raise HTTPException(400, "Неверный email или пароль.")
    token = secrets.token_hex(32)
    database.create_session(user["id"], token)
    return {"token": token, "user": public_user(user)}


@app.post("/api/auth/demo")
def demo_login():
    """Демо-вход: создаёт (при необходимости) демо-пользователя с примерами."""
    email = "guest@capsula.ru"
    user = database.get_user_by_email(email)
    if not user:
        salt = make_salt()
        user = database.create_user("Гость", email, hash_password("guest123", salt), salt)
        _seed_demo(user["id"])
    token = secrets.token_hex(32)
    database.create_session(user["id"], token)
    return {"token": token, "user": public_user(user)}


def _seed_demo(user_id: int) -> None:
    import datetime
    plus = lambda d: (datetime.date.today() + datetime.timedelta(days=d)).isoformat()
    for med in [
        {"name": "Парацетамол", "purpose": "головная боль, температура", "quantity": 12, "unit": "таб.", "expiry": plus(200), "dosage": "500 мг"},
        {"name": "Витамин С", "purpose": "иммунитет", "quantity": 8, "unit": "таб.", "expiry": plus(10), "dosage": ""},
        {"name": "Аспирин", "purpose": "боль, жар", "quantity": 5, "unit": "таб.", "expiry": "2024-01-01", "dosage": ""},
        {"name": "Магний B6", "purpose": "нервы, сон", "quantity": 40, "unit": "капс.", "expiry": plus(500), "dosage": ""},
    ]:
        database.insert_item("medicines", user_id, {**med, "created_at": database.now_iso()})
    for rem in [
        {"medicine": "Парацетамол", "time": "08:00", "note": "После завтрака"},
        {"medicine": "Витамин С", "time": "20:00", "note": ""},
    ]:
        database.insert_item("reminders", user_id, rem)
    for member in [
        {"name": "Мама", "role": "мама", "avatar": "👵"},
        {"name": "Артём", "role": "сын", "avatar": "👦"},
    ]:
        database.insert_item("family", user_id, member)


@app.post("/api/auth/logout")
def logout(auth_data: dict = Depends(auth)):
    database.delete_session(auth_data["token"])
    return {"ok": True}


@app.get("/api/me")
def me(auth_data: dict = Depends(auth)):
    return public_user(auth_data["user"])


@app.patch("/api/me")
def update_me(body: dict, auth_data: dict = Depends(auth)):
    user = auth_data["user"]
    name = (body.get("name") or "").strip()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    if not name or not email:
        raise HTTPException(400, "Заполните имя и email.")
    import re
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(400, "Некорректный email.")
    if password and len(password) < 4:
        raise HTTPException(400, "Пароль должен быть минимум 4 символа.")
    if email != user["email"] and database.get_user_by_email(email):
        raise HTTPException(400, "Этот email уже занят.")

    fields = {"name": name, "email": email}
    if password:
        salt = make_salt()
        fields["salt"] = salt
        fields["password_hash"] = hash_password(password, salt)
    updated = database.update_user(user["id"], fields)
    return public_user(updated)


# ===== CRUD: лекарства / напоминания / семья =====

@app.get("/api/medicines")
def medicines_list(auth_data: dict = Depends(auth)):
    return database.list_items("medicines", auth_data["user"]["id"])


@app.post("/api/medicines", status_code=201)
def medicines_create(body: dict, auth_data: dict = Depends(auth)):
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Укажите название.")
    data = {
        "name": name,
        "purpose": (body.get("purpose") or "").strip(),
        "quantity": _to_number(body.get("quantity")),
        "unit": (body.get("unit") or "таб.").strip(),
        "expiry": (body.get("expiry") or "").strip(),
        "dosage": (body.get("dosage") or "").strip(),
        "created_at": database.now_iso(),
    }
    return database.insert_item("medicines", auth_data["user"]["id"], data)


@app.put("/api/medicines/{item_id}")
def medicines_update(item_id: int, body: dict, auth_data: dict = Depends(auth)):
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Укажите название.")
    data = {
        "name": name,
        "purpose": (body.get("purpose") or "").strip(),
        "quantity": _to_number(body.get("quantity")),
        "unit": (body.get("unit") or "таб.").strip(),
        "expiry": (body.get("expiry") or "").strip(),
        "dosage": (body.get("dosage") or "").strip(),
    }
    item = database.update_item("medicines", item_id, auth_data["user"]["id"], data)
    if not item:
        raise HTTPException(404, "Лекарство не найдено.")
    return item


@app.delete("/api/medicines/{item_id}")
def medicines_delete(item_id: int, auth_data: dict = Depends(auth)):
    if not database.delete_item("medicines", item_id, auth_data["user"]["id"]):
        raise HTTPException(404, "Лекарство не найдено.")
    return {"ok": True}


@app.get("/api/reminders")
def reminders_list(auth_data: dict = Depends(auth)):
    return database.list_items("reminders", auth_data["user"]["id"])


@app.post("/api/reminders", status_code=201)
def reminders_create(body: dict, auth_data: dict = Depends(auth)):
    medicine = (body.get("medicine") or "").strip()
    time_ = (body.get("time") or "").strip()
    if not medicine or not time_:
        raise HTTPException(400, "Выберите лекарство и время.")
    return database.insert_item(
        "reminders", auth_data["user"]["id"],
        {"medicine": medicine, "time": time_, "note": (body.get("note") or "").strip()},
    )


@app.delete("/api/reminders/{item_id}")
def reminders_delete(item_id: int, auth_data: dict = Depends(auth)):
    if not database.delete_item("reminders", item_id, auth_data["user"]["id"]):
        raise HTTPException(404, "Напоминание не найдено.")
    return {"ok": True}


@app.get("/api/family")
def family_list(auth_data: dict = Depends(auth)):
    return database.list_items("family", auth_data["user"]["id"])


@app.post("/api/family", status_code=201)
def family_create(body: dict, auth_data: dict = Depends(auth)):
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Введите имя.")
    return database.insert_item(
        "family", auth_data["user"]["id"],
        {"name": name, "role": (body.get("role") or "").strip(), "avatar": (body.get("avatar") or "👤")},
    )


@app.delete("/api/family/{item_id}")
def family_delete(item_id: int, auth_data: dict = Depends(auth)):
    if not database.delete_item("family", item_id, auth_data["user"]["id"]):
        raise HTTPException(404, "Член семьи не найден.")
    return {"ok": True}


def _to_number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0


# ===== ИНТЕГРАЦИИ: статус, ИИ, Telegram =====

@app.get("/api/integrations")
def integrations_status():
    return {
        "ai": {
            "configured": config.ai_configured(),
            "provider": config.AI_PROVIDER if config.ai_configured() else None,
        },
        "telegram": {
            "configured": config.telegram_configured(),
            "bot_username": BOT_USERNAME,
        },
    }


@app.post("/api/ai/recognize")
async def ai_recognize(file: UploadFile = File(...)):
    """Распознавание упаковки по фото. Без ключа в .env вернёт подсказку."""
    image = await file.read()
    if not image:
        raise HTTPException(400, "Файл пустой.")
    if len(image) > 10 * 1024 * 1024:
        raise HTTPException(400, "Файл слишком большой (максимум 10 МБ).")
    mime = file.content_type or "image/jpeg"
    result = await _recognize_in_thread(image, mime)
    return result


async def _recognize_in_thread(image: bytes, mime: str) -> dict:
    import asyncio
    return await asyncio.to_thread(integrations.recognize_medicine, image, mime)


@app.get("/api/telegram/status")
def telegram_status(auth_data: dict = Depends(auth)):
    chat_id = database.get_chat_id(auth_data["user"]["id"])
    return {
        "configured": config.telegram_configured(),
        "bot_username": BOT_USERNAME,
        "linked": chat_id is not None,
    }


@app.post("/api/telegram/link-code")
def telegram_link_code(auth_data: dict = Depends(auth)):
    if not config.telegram_configured():
        raise HTTPException(400, "Бот не настроен: задайте TELEGRAM_BOT_TOKEN в .env и перезапустите сервер.")
    code = integrations.new_link_code()
    database.save_link_code(auth_data["user"]["id"], code)
    return {"code": code, "bot_username": BOT_USERNAME}


@app.post("/api/telegram/unlink")
def telegram_unlink(auth_data: dict = Depends(auth)):
    database.unlink_chat(auth_data["user"]["id"])
    return {"ok": True}


@app.post("/api/telegram/test")
def telegram_test(auth_data: dict = Depends(auth)):
    chat_id = database.get_chat_id(auth_data["user"]["id"])
    if not chat_id:
        raise HTTPException(400, "Сначала привяжите аптечку: отправьте боту /start с кодом.")
    try:
        integrations.send_message(chat_id, "🔔 Тестовое сообщение из Capsula — уведомления работают!")
    except integrations.TelegramError as e:
        raise HTTPException(502, str(e))
    return {"ok": True}


# ===== РАЗДАЧА ФРОНТЕНДА =====

@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(ROOT / "screenshots" / "app.jpg")


app.mount("/", StaticFiles(directory=ROOT, html=True), name="static")
