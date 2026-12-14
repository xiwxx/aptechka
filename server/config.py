# Читает настройки из файла .env в корне проекта.
# Ключи оставлены пустыми (заглушки) — вставишь свои позже.
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# ИИ-распознавание: "gigachat" (работает в РФ), "gemini" или "openai"
AI_PROVIDER = os.getenv("AI_PROVIDER", "gigachat").strip().lower()
AI_API_KEY = os.getenv("AI_API_KEY", "").strip()  # ключ проекта (см. README)
AI_MODEL = os.getenv("AI_MODEL", "").strip()  # пусто — возьмём модель по умолчанию
# Свой адрес API — для OpenAI-совместимых сервисов вроде Cloud.ru (пусто = официальный)
AI_BASE_URL = os.getenv("AI_BASE_URL", "").strip().rstrip("/")

# Telegram-бот
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

# Файл базы данных
DB_PATH = ROOT / "data" / "capsula.db"


def ai_configured() -> bool:
    return bool(AI_API_KEY) and AI_PROVIDER in ("gigachat", "gemini", "openai")


def telegram_configured() -> bool:
    return bool(TELEGRAM_BOT_TOKEN)
