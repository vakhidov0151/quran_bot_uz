"""Namoz vaqtlari (Aladhan API) — bitta umumiy kesh.

Eslatmalar ham, «Namoz vaqtlari» / «Saharlik» tugmalari ham shu yerdan oladi: bir joy uchun kuniga
bitta so'rov. Joylashuv ~5 km katakka yaxlitlanadi (vaqt farqi 20 soniyadan kam), shunda so'rovlar ham kam bo'ladi.
"""
import asyncio
import datetime
import logging
from zoneinfo import ZoneInfo

import aiohttp

log = logging.getLogger("prayer_times")

GRID = 0.05  # daraja; 0.05° ≈ 5.5 km, namoz vaqti farqi < 20 soniya
PARAMS = "method=99&methodSettings=15.5,null,15&school=1"

location_cache = {}      # loc_key -> {"date", "timings", "timezone", "readable", "hijri"}
location_tz = {}         # loc_key -> vaqt mintaqasi
location_retry_at = {}   # loc_key -> API xato bergandan keyin qayta urinish vaqti

_session = None
_sem = None  # Aladhan ko'p parallel so'rovga 429 qaytaradi


def loc_key(lat, lon):
    return f"{round(round(float(lat) / GRID) * GRID, 2)}_{round(round(float(lon) / GRID) * GRID, 2)}"


def _cell_center(key):
    lat, lon = key.split("_")
    return float(lat), float(lon)


def _parse_timings(data):
    raw_timings = data['data']['timings']
    timings = {k: v.split(" ")[0][:5] for k, v in raw_timings.items()}
    m_time = datetime.datetime.strptime(timings['Maghrib'], "%H:%M")
    m_time += datetime.timedelta(minutes=5)  # shom: quyosh botgandan 5 daqiqa keyin
    timings['Maghrib'] = m_time.strftime("%H:%M")
    return timings


def _shared():
    global _session, _sem
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10))
    if _sem is None:
        _sem = asyncio.Semaphore(2)
    return _session, _sem


async def fetch_timings(key):
    """Joylashuv katagi uchun BUGUNGI (mahalliy sana bo'yicha) namoz vaqtlari. Keshlanadi. Olib bo'lmasa None."""
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    tz_name = location_tz.get(key)
    local_date = datetime.datetime.now(ZoneInfo(tz_name)).strftime("%d-%m-%Y") if tz_name else None

    cached = location_cache.get(key)
    if cached and local_date and cached['date'] == local_date:
        return cached
    if location_retry_at.get(key, now_utc) > now_utc:
        return None

    session, sem = _shared()
    lat, lon = _cell_center(key)
    async with sem:
        cached = location_cache.get(key)  # navbat kutayotganda boshqasi olib qo'ygan bo'lishi mumkin
        if cached and local_date and cached['date'] == local_date:
            return cached
        try:
            for _ in range(2):
                path = f"timings/{local_date}" if local_date else "timings"
                async with session.get(f"https://api.aladhan.com/v1/{path}?latitude={lat}&longitude={lon}&{PARAMS}") as response:
                    if response.status == 429:
                        location_retry_at[key] = now_utc + datetime.timedelta(minutes=1)
                        log.info("Aladhan 429 (%s) — 1 daqiqadan keyin qayta urinamiz", key)
                        return None
                    if response.status != 200:
                        raise RuntimeError(f"HTTP {response.status}")
                    data = await response.json()
                await asyncio.sleep(0.3)  # API'ni ketma-ket so'rovlar bilan bosmaslik uchun
                tz_name = data['data']['meta']['timezone']
                location_tz[key] = tz_name
                d = data['data']['date']
                entry = {
                    "date": d['gregorian']['date'],
                    "timings": _parse_timings(data),
                    "timezone": tz_name,
                    "readable": d['readable'],
                    "hijri": d['hijri'],
                }
                real_local_date = datetime.datetime.now(ZoneInfo(tz_name)).strftime("%d-%m-%Y")
                if entry["date"] == real_local_date:
                    location_cache[key] = entry
                    return entry
                local_date = real_local_date  # boshqa kun uchun qaytdi — aniq sana bilan qayta so'raymiz
        except Exception as e:  # noqa: BLE001
            log.warning("Namoz vaqtini olib bo'lmadi (%s): %s", key, e)
            location_retry_at[key] = now_utc + datetime.timedelta(minutes=5)
    return None


async def today_for(lat, lon):
    return await fetch_timings(loc_key(lat, lon))
