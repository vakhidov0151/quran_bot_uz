"""Mini App uchun kichik API: botdagi «Xatm rejasi» ilovada ham ko'rinsin va «O'qidim» shu yerdan ham bosilsin.

Faqat 127.0.0.1 da tinglaydi. Tashqaridan ARM serverdagi Caddy orqali keladi (/quran/api/* → SSH tunnel → shu port).
Har bir so'rov Telegram initData imzosi bilan tekshiriladi: foydalanuvchi faqat o'z rejasini ko'radi va o'zgartiradi.
"""
import datetime
import hashlib
import hmac
import json
import logging
import time
from urllib.parse import parse_qsl

from aiohttp import web

from config import BOT_TOKEN, HIZB_STARTS, XATM_PLANS
from database.db_manager import complete_xatm_day, get_verses_between, get_xatm_plan, start_xatm_plan, update_xatm_plan
from handlers.xatm import part_label, part_range

log = logging.getLogger("webapi")

API_PORT = 8091
INIT_DATA_MAX_AGE = 24 * 3600   # Telegram ilovani ochganda yangi initData beradi


def check_init_data(init_data: str, token: str = BOT_TOKEN, max_age: int = INIT_DATA_MAX_AGE):
    """Telegram WebApp initData imzosini tekshiradi. To'g'ri bo'lsa foydalanuvchi ID'si, aks holda None."""
    if not init_data or not token:
        return None
    try:
        data = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=True))
    except ValueError:
        return None
    received = data.pop("hash", None)
    if not received:
        return None
    check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        return None
    try:
        if time.time() - int(data.get("auth_date", "0")) > max_age:
            return None
        user_id = int(json.loads(data["user"])["id"])
    except (KeyError, ValueError, TypeError):
        return None
    return user_id


async def plan_json(user_id: int, script: str):
    plan = await get_xatm_plan(user_id)
    if not plan:
        return {"plan": None, "plans": list(XATM_PLANS)}
    out = {
        "status": plan["status"], "days": plan["plan_days"], "day": plan["current_day"],
        "completed": plan["completed_count"], "remind": plan["remind_mode"],
    }
    if plan["status"] in ("active", "paused", "stopped") and plan["current_day"] <= plan["plan_days"]:
        days, day = plan["plan_days"], plan["current_day"]
        verses = await get_verses_between(*part_range(days, day), script)
        if verses:
            out["label"] = part_label(days, day, script)
            out["from"] = [verses[0]["surah_id"], verses[0]["verse_id"]]
            out["to"] = [verses[-1]["surah_id"], verses[-1]["verse_id"]]
    return {"plan": out, "plans": list(XATM_PLANS)}


def _script(request):
    return "cyrillic" if request.query.get("s") == "cyrillic" else "latin"


async def _user(request):
    user_id = check_init_data(request.headers.get("X-Init-Data", ""))
    if user_id is None:
        raise web.HTTPUnauthorized(text='{"error":"auth"}', content_type="application/json")
    return user_id


async def get_plan(request):
    user_id = await _user(request)
    return web.json_response(await plan_json(user_id, _script(request)))


async def post_action(request):
    user_id = await _user(request)
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text='{"error":"json"}', content_type="application/json")
    action = body.get("action")
    plan = await get_xatm_plan(user_id)

    if action == "done":
        # Kun raqami bilan: tugma ikki marta bosilsa ham (botdan va ilovadan) bir marta sanaladi
        day = body.get("day")
        if not isinstance(day, int):
            raise web.HTTPBadRequest(text='{"error":"day"}', content_type="application/json")
        await complete_xatm_day(user_id, day, datetime.datetime.now(datetime.timezone.utc).isoformat())
    elif action == "start":
        days = body.get("days")
        if days not in XATM_PLANS:
            raise web.HTTPBadRequest(text='{"error":"days"}', content_type="application/json")
        if plan and plan["status"] in ("active", "paused"):
            # Botdagi kabi: sur'at o'zgaradi, o'qilganlar saqlanadi
            done_hizb = (plan["current_day"] - 1) * (len(HIZB_STARTS) // plan["plan_days"])
            new_day = done_hizb // (len(HIZB_STARTS) // days) + 1
            await update_xatm_plan(user_id, plan_days=days, current_day=new_day, read_page=0, status="active")
        else:
            await start_xatm_plan(user_id, days)
    elif action == "continue":
        if plan and plan["status"] in ("stopped", "paused"):
            await update_xatm_plan(user_id, status="active", unanswered=0)
    else:
        raise web.HTTPBadRequest(text='{"error":"action"}', content_type="application/json")
    return web.json_response(await plan_json(user_id, _script(request)))


def build_app():
    app = web.Application(client_max_size=4096)
    app.router.add_get("/api/xatm", get_plan)
    app.router.add_post("/api/xatm", post_action)
    return app


async def start_api():
    runner = web.AppRunner(build_app(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", API_PORT).start()
    log.info("Mini App API: 127.0.0.1:%s", API_PORT)
    return runner
