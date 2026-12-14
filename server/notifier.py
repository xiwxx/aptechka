# Фоновые задачи: приём обновлений бота и отправка напоминаний в Telegram.
# Запускаются автоматически, если в .env задан TELEGRAM_BOT_TOKEN.
import asyncio
import datetime
import traceback

from . import config, database, integrations

BOT_POLL_SECONDS = 3
SCHEDULER_SECONDS = 30


async def bot_polling_loop() -> None:
    """Long polling: получает сообщения пользователей (/start с кодом)."""
    offset = 0
    while True:
        try:
            url = (
                f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/getUpdates"
                f"?timeout=25&offset={offset}"
            )
            import json
            import urllib.request

            def fetch():
                with urllib.request.urlopen(url, timeout=35) as resp:
                    return json.loads(resp.read().decode("utf-8"))

            result = await asyncio.to_thread(fetch)
            for update in result.get("result", []):
                offset = update["update_id"] + 1
                await asyncio.to_thread(integrations.handle_bot_update, update)
        except asyncio.CancelledError:
            raise
        except Exception:
            traceback.print_exc()
            await asyncio.sleep(5)


def _local_today() -> str:
    return datetime.date.today().isoformat()


def _local_time_now() -> str:
    return datetime.datetime.now().strftime("%H:%M")


def check_and_send_once() -> int:
    """Разовый проход: напоминания на текущее время + просроченные лекарства.

    Возвращает число отправленных сообщений. Вызывается планировщиком.
    """
    if not config.telegram_configured():
        return 0
    today = _local_today()
    now_time = _local_time_now()
    sent = 0

    for user in database.all_linked_users():
        user_id, chat_id = user["id"], user["chat_id"]

        # --- напоминания о приёме ---
        for rem in database.user_reminders_raw(user_id):
            if rem["time"] != now_time:
                continue
            if database.notification_sent(user_id, "reminder", rem["id"], today):
                continue
            text = f"⏰ <b>{rem['time']}</b> — пора принять <b>{rem['medicine']}</b>"
            if rem["note"]:
                text += f"\n📝 {rem['note']}"
            try:
                integrations.send_reminder(chat_id, text, rem["id"])
                database.mark_notification(user_id, "reminder", rem["id"], today)
                sent += 1
            except integrations.TelegramError:
                traceback.print_exc()

        # --- отложенные напоминания (кнопка «Через 10 минут») ---
        for snooze in database.due_snoozes_for_user(user_id):
            rem = database.get_reminder_by_id(snooze["reminder_id"])
            if not rem or rem["user_id"] != user_id:
                database.delete_snooze(snooze["id"])
                continue
            text = f"⏰ <b>Возвращаюсь!</b> Пора принять <b>{rem['medicine']}</b>"
            if rem["note"]:
                text += f"\n📝 {rem['note']}"
            try:
                integrations.send_reminder(chat_id, text, rem["id"])
            except integrations.TelegramError:
                traceback.print_exc()
                continue
            database.delete_snooze(snooze["id"])
            sent += 1

        # --- предупреждение о сроках годности (раз в день) ---
        meds = database.user_medicines_raw(user_id)
        soon, expired = [], []
        for med in meds:
            status = _medicine_status(med["expiry"])
            if status == "expired":
                expired.append(med)
            elif status == "soon":
                soon.append(med)
        key_items = {m["id"] for m in soon + expired}
        if key_items and not database.notification_sent(
            user_id, "expiry", "daily-digest", today
        ):
            lines = ["📦 <b>Проверка аптечки</b>"]
            if expired:
                lines.append("⛔️ Просрочено: " + ", ".join(m["name"] for m in expired))
            if soon:
                lines.append("🟡 Истекает в течение 30 дней: " + ", ".join(m["name"] for m in soon))
            try:
                integrations.send_message(chat_id, "\n".join(lines))
                database.mark_notification(user_id, "expiry", "daily-digest", today)
                sent += 1
            except integrations.TelegramError:
                traceback.print_exc()
    return sent


def _medicine_status(expiry: str) -> str:
    if not expiry:
        return "ok"
    try:
        exp = datetime.date.fromisoformat(expiry)
    except ValueError:
        return "ok"
    days = (exp - datetime.date.today()).days
    if days < 0:
        return "expired"
    if days <= 30:
        return "soon"
    return "ok"


async def scheduler_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(check_and_send_once)
        except asyncio.CancelledError:
            raise
        except Exception:
            traceback.print_exc()
        await asyncio.sleep(SCHEDULER_SECONDS)
