# Читает настройки из файла .env в корне проекта.
# Ключи оставлены пустыми (заглушки) — вставишь свои позже.
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# ИИ-распознавание: "gemini" или "openai" (пусто — функция отключена)
AI_PROVIDER = os.getenv("AI_PROVIDER", "gemini").strip().lower()
AI_API_KEY = os.getenv("AI_API_KEY", "").strip()
AI_MODEL = os.getenv("AI_MODEL", "").strip()  # пусто — возьмём модель по умолчанию

# Telegram-бот
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

# Файл базы данных
DB_PATH = ROOT / "data" / "capsula.db"


def ai_configured() -> bool:
    return bool(AI_API_KEY) and AI_PROVIDER in ("gemini", "openai")


def telegram_configured() -> bool:
    return bool(TELEGRAM_BOT_TOKEN)
