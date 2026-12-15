import asyncio
import logging
import datetime
from zoneinfo import ZoneInfo
import aiosqlite
import os
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramRetryAfter, TelegramForbiddenError, TelegramBadRequest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from config import BOT_TOKEN, DB_PATH, USER_DB_PATH, PRAYER_NAMES
from handlers import start, xatm, feedback
from database.db_manager import (init_user_db, get_xatm_reminder_candidates, update_xatm_plan,
                                 mark_user_blocked, unblock_user, get_blocked_ids)
import prayer_times as PT
from webapi import start_api

logging.basicConfig(level=logging.INFO)
logging.getLogger("apscheduler").setLevel(logging.WARNING)  # har daqiqadagi "job executed" yozuvlari kerak emas
log = logging.getLogger("main")

# TOSHKEN VAQTINI QAT'IY BELGILASH
TASHKENT_TZ = ZoneInfo("Asia/Tashkent")

# Namoz vaqti kirgandan keyin shu daqiqalar ichida xabar yuboriladi (aniq daqiqaga bog'lanmaymiz:
# foydalanuvchilar ko'p bo'lsa yoki tekshiruv kechiksa ham hech kim chetda qolmaydi)
NOTIFY_WINDOW_MINUTES = 20
# Telegram limiti ~30 xabar/soniya — biz 25 tadan yuboramiz
SEND_RATE_PER_SECOND = 25
# Xatm eslatmasi: namozdan shuncha keyin keladi (namoz xabarnomasi bilan ustma-ust tushmasin)
XATM_AFTER_PRAYER_MINUTES = 30
# Vaqt kirgandan keyin shu muddat ichida yuboriladi (bot o'chib yonsa yoki API javob bermasa ham)
XATM_WINDOW_HOURS = 3
# Shuncha eslatmaga javob bo'lmasa, "davom etamizmi?" deb so'raladi
XATM_MAX_UNANSWERED = 3

sent_by_date = {}        # mahalliy sana -> {(user_id, prayer_key)}
blocked_ids = set()      # botni bloklaganlar: ularga xabar yuborilmaydi (bazada users.blocked = 1)

STARTED_AT = datetime.datetime.now(datetime.timezone.utc)
send_queue: asyncio.Queue = None


async def message_sender(bot: Bot):
    """Navbatdagi xabarlarni Telegram limitiga rioya qilib yuboradi."""
    while True:
        chat_id, text, *options = await send_queue.get()
        send_options = options[0] if options else {"parse_mode": "Markdown"}
        try:
            for _attempt in range(3):
                try:
                    await bot.send_message(chat_id, text, **send_options)
                    break
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after + 1)
                except TelegramForbiddenError:
                    # Botni bloklagan: keyingi xabarlar unga yuborilmaydi (Telegram limitini band qilmasin).
                    # Botga qaytib yozsa, belgi o'zi olinadi (unblock_middleware)
                    blocked_ids.add(chat_id)
                    try:
                        await mark_user_blocked(chat_id)
                    except Exception as e:
                        log.warning("Bloklangan deb belgilab bo'lmadi (%s): %s", chat_id, e)
                    break
                except TelegramBadRequest:
                    break  # chat yo'q
                except Exception as e:
                    log.warning("Xabar yuborilmadi (%s): %s", chat_id, e)
                    break
        finally:
            send_queue.task_done()
        await asyncio.sleep(1 / SEND_RATE_PER_SECOND)


async def unblock_middleware(handler, event, data):
    """Botni bloklagan foydalanuvchi qaytib yozsa yoki tugma bossa, unga yana xabar yuboriladi."""
    user = data.get("event_from_user")
    if user is not None and user.id in blocked_ids:
        blocked_ids.discard(user.id)
        try:
            await unblock_user(user.id)
        except Exception as e:
            log.warning("Blok belgisini olib bo'lmadi (%s): %s", user.id, e)
    return await handler(event, data)


def _prayer_message(p_names, script):
    p_name = p_names[0] if script == 'latin' else p_names[1]
    if script == 'latin':
        return f"🕌 **{p_name} vaqti kirdi!**\n\n_(Alloh ibodatlaringizni qabul qilsin!)_\n\n👉 @al\\_qurani\\_karim\\_bot"
    return f"🕌 **{p_name} вақти кирди!**\n\n_(Аллоҳ ибодатларингизни қабул қилсин!)_\n\n👉 @al\\_qurani\\_karim\\_bot"


async def check_and_send_prayer_notifications(bot: Bot):
    # Har daqiqada ishga tushadi. Vaqt har bir joylashuvning o'z mintaqasi bo'yicha hisoblanadi.
    try:
        async with aiosqlite.connect(USER_DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT user_id, latitude, longitude, script, notify_off FROM users "
                                  "WHERE latitude IS NOT NULL AND COALESCE(notify_enabled, 1) != 0 "
                                  "AND COALESCE(blocked, 0) = 0") as cursor:
                users = await cursor.fetchall()

        if not users:
            return

        # Bir xil joydagilarni guruhlaymiz: API'ga har joy uchun bitta so'rov (kesh prayer_times'da)
        by_loc = {}
        for user in users:
            by_loc.setdefault(PT.loc_key(user['latitude'], user['longitude']), []).append(user)

        async def _load(key):
            return key, await PT.fetch_timings(key)
        results = await asyncio.gather(*(_load(k) for k in by_loc))

        skip_before = STARTED_AT - datetime.timedelta(minutes=2)  # qayta ishga tushganda takror yubormaslik uchun
        for loc_key, entry in results:
            if not entry:
                continue
            now_local = datetime.datetime.now(ZoneInfo(entry['timezone']))
            if entry['date'] != now_local.strftime("%d-%m-%Y"):
                continue
            sent = sent_by_date.setdefault(entry['date'], set())

            for p_key, p_names in PRAYER_NAMES.items():
                try:
                    hh, mm = map(int, entry['timings'][p_key].split(":"))
                except (KeyError, ValueError):
                    continue
                p_dt = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if not (p_dt <= now_local < p_dt + datetime.timedelta(minutes=NOTIFY_WINDOW_MINUTES)):
                    continue
                if p_dt < skip_before:
                    continue
                for user in by_loc[loc_key]:
                    if p_key in (user['notify_off'] or "").split(","):
                        continue  # foydalanuvchi shu namoz xabarini o'chirgan
                    mark = (user['user_id'], p_key)
                    if mark in sent:
                        continue
                    sent.add(mark)
                    send_queue.put_nowait((user['user_id'], _prayer_message(p_names, user['script'])))

        # Eski kunlarning yozuvlarini tozalaymiz
        while len(sent_by_date) > 3:
            sent_by_date.pop(next(iter(sent_by_date)))

    except Exception as e:
        log.exception("Xatolik (Checker): %s", e)


async def check_and_send_juma_notifications(bot: Bot):
    try:
        from database.db_manager import get_random_verse

        async with aiosqlite.connect(USER_DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT user_id, script FROM users WHERE COALESCE(notify_enabled, 1) != 0 "
                                  "AND COALESCE(blocked, 0) = 0") as cursor:
                users = await cursor.fetchall()

        if not users:
            return

        # Oyat hamma uchun bir xil — har yozuv turi uchun bir marta tayyorlaymiz
        texts = {}
        for script in ('latin', 'cyrillic'):
            verse = await get_random_verse(script)
            if not verse:
                continue
            title = "✨ **Juma ayyomi muborak! Kun oyati** ✨" if script == 'latin' else "✨ **Жума айёми муборак! Кун ояти** ✨"
            sura_text, oyat_text = ("surasi", "oyat") if script == 'latin' else ("сураси", "оят")
            name = verse.get('surah_name_uz', verse.get('name_uz', ''))
            v_id = verse.get('verse_id', verse.get('id', ''))
            ar = verse.get('text_arabic', verse.get('arabic', ''))
            uz = verse.get('text_uzbek', verse.get('uzbek', verse.get('text', '')))
            texts[script] = f"{title}\n\n📖 **{name} {sura_text}, {v_id}-{oyat_text}**\n\n📝 {ar}\n\n🇺🇿 {uz}\n\n👉 @al\\_qurani\\_karim\\_bot"

        for user in users:
            text = texts.get(user['script'] or 'latin') or texts.get('latin')
            if text:
                send_queue.put_nowait((user['user_id'], text))

    except Exception as e:
        log.exception("Xatolik (Juma Checker): %s", e)


def _parse_utc(value):
    return datetime.datetime.fromisoformat(value) if value else None


def xatm_due_time(mode, now_local, timings):
    """Bugungi eslatma vaqti. Hisoblab bo'lmasa None."""
    if mode in xatm.HOUR_MODES:
        return now_local.replace(hour=xatm.HOUR_MODES[mode], minute=0, second=0, microsecond=0)
    if mode in xatm.PRAYER_MODES and timings:
        hh, mm = map(int, timings[xatm.PRAYER_MODES[mode][0]].split(":"))
        return now_local.replace(hour=hh, minute=mm, second=0, microsecond=0) + datetime.timedelta(minutes=XATM_AFTER_PRAYER_MINUTES)
    return None


async def check_and_send_xatm_reminders(bot: Bot):
    try:
        plans = await get_xatm_reminder_candidates()
        if not plans:
            return

        # Joylashuvi bor foydalanuvchilar uchun vaqt mintaqasi va namoz vaqtlari (kesh bilan)
        keys = {PT.loc_key(p['latitude'], p['longitude']) for p in plans if p['latitude'] is not None}

        async def _load(key):
            return key, await PT.fetch_timings(key)
        entries = dict(await asyncio.gather(*(_load(k) for k in keys)))

        now_utc = datetime.datetime.now(datetime.timezone.utc)
        for plan in plans:
            timings = None
            tz = TASHKENT_TZ
            if plan['latitude'] is not None:
                entry = entries.get(PT.loc_key(plan['latitude'], plan['longitude']))
                if not entry:
                    continue  # API javob bermadi — keyingi daqiqada qayta urinamiz
                tz, timings = ZoneInfo(entry['timezone']), entry['timings']

            now_local = now_utc.astimezone(tz)
            today = now_local.strftime("%Y-%m-%d")
            last_read = _parse_utc(plan['last_read_at'])
            if last_read and last_read.astimezone(tz).date() == now_local.date():
                continue  # bugungi vird o'qilgan — eslatma kerak emas

            snooze_until = _parse_utc(plan['snooze_until'])
            snooze_due = snooze_until is not None and now_utc >= snooze_until
            due = xatm_due_time(plan['remind_mode'], now_local, timings)
            regular_due = (due is not None and plan['last_reminded_date'] != today
                           and due <= now_local < due + datetime.timedelta(hours=XATM_WINDOW_HOURS))
            if not snooze_due and not regular_due:
                continue

            script = plan['script'] or 'latin'
            if regular_due and plan['unanswered'] >= XATM_MAX_UNANSWERED:
                await update_xatm_plan(plan['user_id'], status='paused', last_reminded_date=today, snooze_until=None)
                text, kb = xatm.build_pause_question(script)
            else:
                fields = {"snooze_until": None}
                if regular_due:
                    fields.update(last_reminded_date=today, unanswered=plan['unanswered'] + 1)
                await update_xatm_plan(plan['user_id'], **fields)
                text, kb = await xatm.build_reminder(plan, script)
            send_queue.put_nowait((plan['user_id'], text, {"parse_mode": "HTML", "reply_markup": kb}))

    except Exception as e:
        log.exception("Xatolik (Xatm Checker): %s", e)


async def main():
    global send_queue
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    # feedback va xatm birinchi: start.router'dagi umumiy qidiruv handleri ularning tugmasini ushlab qolmasin
    dp.include_router(feedback.router)
    dp.include_router(xatm.router)
    dp.include_router(start.router)

    if not os.path.exists(DB_PATH):
        print(f"DIQQAT: {DB_PATH} fayli topilmadi!")

    os.makedirs(os.path.dirname(USER_DB_PATH), exist_ok=True)
    await init_user_db()
    blocked_ids.update(await get_blocked_ids())
    dp.update.outer_middleware(unblock_middleware)

    send_queue = asyncio.Queue()
    sender_task = asyncio.create_task(message_sender(bot))

    scheduler = AsyncIOScheduler(timezone=TASHKENT_TZ)
    scheduler.add_job(check_and_send_prayer_notifications, "cron", minute="*", args=(bot,),
                      max_instances=1, coalesce=True, misfire_grace_time=30)
    # 30-soniyada: namoz tekshiruvi vaqtlarni keshlab olganidan keyin (API'ga ortiqcha so'rov ketmasin)
    scheduler.add_job(check_and_send_xatm_reminders, "cron", minute="*", second=30, args=(bot,),
                      max_instances=1, coalesce=True, misfire_grace_time=30)
    # Juma xabarnomasi: Har juma kuni soat 08:00 da (Toshkent vaqti bilan)
    scheduler.add_job(check_and_send_juma_notifications, "cron", day_of_week="fri", hour=8, minute=0, args=(bot,),
                      max_instances=1, coalesce=True, misfire_grace_time=600)
    scheduler.start()

    # Mini App uchun API (xatm rejasi). Ishga tushmasa ham bot ishlayveradi
    api_runner = None
    try:
        api_runner = await start_api()
    except Exception:
        log.exception("Mini App API ishga tushmadi")

    print("🚀 Bot muvaffaqiyatli ishga tushdi!")
    try:
        await dp.start_polling(bot)
    finally:
        sender_task.cancel()
        if api_runner:
            await api_runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
