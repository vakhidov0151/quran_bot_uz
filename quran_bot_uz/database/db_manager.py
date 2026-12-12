import re
import aiosqlite
import datetime
from zoneinfo import ZoneInfo
from config import DB_PATH, USER_DB_PATH

def cyrillic_to_latin(text: str) -> str:
    if not text: return ""
    mapping = {
        'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo', 'ж': 'j', 'з': 'z', 'и': 'i', 'й': 'y',
        'к': 'k', 'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u', 'ф': 'f',
        'х': 'x', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sh', 'ъ': "'", 'ы': 'i', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
        'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Е': 'E', 'Ё': 'Yo', 'Ж': 'J', 'З': 'Z', 'И': 'I', 'Й': 'Y',
        'К': 'K', 'Л': 'L', 'М': 'M', 'Н': 'N', 'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T', 'У': 'U', 'Ф': 'F',
        'Х': 'X', 'Ц': 'Ts', 'Ч': 'Ch', 'Ш': 'Sh', 'Щ': 'Sh', 'Ъ': "'", 'Ы': 'I', 'Ь': '', 'Э': 'E', 'Ю': 'Yu', 'Я': 'Ya'
    }
    text = text.replace('ў', "o'").replace('ғ', "g'").replace('қ', "q").replace('ҳ', "h")
    text = text.replace('Ў', "O'").replace('Ғ', "G'").replace('Қ', "Q").replace('Ҳ', "H")
    result = [mapping.get(char, char) for char in text]
    return "".join(result)

def latin_to_cyrillic(text: str) -> str:
    if not text: return ""
    mapping = {
        'a': 'а', 'b': 'б', 'v': 'в', 'g': 'г', 'd': 'д', 'e': 'е', 'j': 'ж', 'z': 'з', 'i': 'и', 'y': 'й',
        'k': 'к', 'l': 'л', 'm': 'м', 'n': 'н', 'o': 'о', 'p': 'п', 'r': 'р', 's': 'с', 't': 'т', 'u': 'у', 'f': 'ф',
        'x': 'х', 'q': 'қ', 'h': 'ҳ'
    }
    text = text.lower()
    text = text.replace("o'", "ў").replace("g'", "ғ").replace("sh", "ш").replace("ch", "ч").replace("ts", "ц")
    result = [mapping.get(char, char) for char in text]
    return "".join(result)

_APOSTROPHES = "'ʻʼ‘’`"
_LAT_SINGLE = {
    'a': 'а', 'b': 'б', 'c': 'с', 'd': 'д', 'e': 'е', 'f': 'ф', 'g': 'г', 'h': 'ҳ', 'i': 'и', 'j': 'ж',
    'k': 'к', 'l': 'л', 'm': 'м', 'n': 'н', 'o': 'о', 'p': 'п', 'q': 'қ', 'r': 'р', 's': 'с', 't': 'т',
    'u': 'у', 'v': 'в', 'w': 'в', 'x': 'х', 'y': 'й', 'z': 'з'
}
_LAT_PAIRS = {'sh': 'ш', 'ch': 'ч', 'yo': 'ё', 'yu': 'ю', 'ya': 'я'}

def uz_latin_to_cyrillic(text: str) -> str:
    """Matnni ko'rsatish uchun Lotindan Kirillga o'giradi (katta-kichik harflar saqlanadi)."""
    if not text: return ""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        low = ch.lower()
        nxt = text[i + 1] if i + 1 < n else ''
        word_start = i == 0 or not text[i - 1].isalpha()
        if low in ('o', 'g') and nxt and nxt in _APOSTROPHES:
            cyr, i = ('ў' if low == 'o' else 'ғ'), i + 2
        elif nxt and (low + nxt.lower()) in _LAT_PAIRS:
            cyr, i = _LAT_PAIRS[low + nxt.lower()], i + 2
        elif low == 'y' and nxt.lower() == 'e' and word_start:
            cyr, i = 'е', i + 2
        elif low == 'e' and word_start:
            cyr, i = 'э', i + 1
        elif ch in _APOSTROPHES:
            out.append('ъ')
            i += 1
            continue
        elif low in _LAT_SINGLE:
            cyr, i = _LAT_SINGLE[low], i + 1
        else:
            out.append(ch)
            i += 1
            continue
        out.append(cyr.upper() if ch.isupper() else cyr)
    return "".join(out)

async def init_user_db():
    """Foydalanuvchilar jadvali va migratsiyalar — bot ishga tushganda BIR marta."""
    async with aiosqlite.connect(USER_DB_PATH) as db:
        # WAL: o'qish va yozish bir-birini to'smaydi (ko'p foydalanuvchi bir vaqtda bosganda "database is locked" bo'lmaydi).
        # Ma'lumotga tegmaydi, faqat yozish usulini o'zgartiradi; sozlama faylda saqlanadi
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            latitude REAL,
            longitude REAL,
            script TEXT DEFAULT 'latin',
            qari TEXT DEFAULT 'alafasy',
            notify_enabled INTEGER DEFAULT 1,
            notify_off TEXT DEFAULT ''
        )
        """)
        for col_sql in ("script TEXT DEFAULT 'latin'", "qari TEXT DEFAULT 'alafasy'",
                        "notify_enabled INTEGER DEFAULT 1", "notify_off TEXT DEFAULT ''",
                        "blocked INTEGER DEFAULT 0"):  # 1 — botni bloklagan, xabar yuborilmaydi
            try:
                await db.execute(f"ALTER TABLE users ADD COLUMN {col_sql}")
            except aiosqlite.OperationalError:
                pass  # ustun allaqachon bor
        # Murojaatlar: admin qaysi xabarga Reply qilsa, javob kimga borishini biladi
        await db.execute("""
        CREATE TABLE IF NOT EXISTS feedback_messages (
            admin_message_id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL
        )
        """)
        # Xatm rejalari alohida jadvalda: users jadvali va sozlamalarga tegmaydi
        await db.execute("""
        CREATE TABLE IF NOT EXISTS xatm_plans (
            user_id INTEGER PRIMARY KEY,
            plan_days INTEGER NOT NULL,
            current_day INTEGER NOT NULL DEFAULT 1,
            read_page INTEGER NOT NULL DEFAULT 0,
            remind_mode TEXT NOT NULL DEFAULT 'off',
            status TEXT NOT NULL DEFAULT 'active',
            completed_count INTEGER NOT NULL DEFAULT 0,
            last_read_at TEXT,
            last_reminded_date TEXT,
            snooze_until TEXT,
            unanswered INTEGER NOT NULL DEFAULT 0
        )
        """)
        await db.commit()

async def ensure_user(user_id: int):
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("INSERT OR IGNORE INTO users (user_id, script, qari) VALUES (?, 'latin', 'alafasy')", (user_id,))
        await db.commit()

async def set_user_script(user_id: int, script: str):
    await ensure_user(user_id)
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("UPDATE users SET script = ? WHERE user_id = ?", (script, user_id))
        await db.commit()

async def get_user_script(user_id: int) -> str:
    try:
        async with aiosqlite.connect(USER_DB_PATH) as db:
            async with db.execute("SELECT script FROM users WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                if row and row[0]: return row[0]
    except: pass
    return 'latin'

async def get_users_count() -> int:
    try:
        async with aiosqlite.connect(USER_DB_PATH) as db:
            async with db.execute("SELECT COUNT(*) FROM users") as cursor:
                row = await cursor.fetchone()
                return row[0] if row else 0
    except:
        return 0

async def set_user_qari(user_id: int, qari: str):
    await ensure_user(user_id)
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("UPDATE users SET qari = ? WHERE user_id = ?", (qari, user_id))
        await db.commit()

async def get_user_qari(user_id: int) -> str:
    try:
        async with aiosqlite.connect(USER_DB_PATH) as db:
            async with db.execute("SELECT qari FROM users WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                if row and row[0]: return row[0]
    except: pass
    return 'alafasy'

async def get_notify_settings(user_id: int):
    """(barcha xabarnomalar yoqilganmi, o'chirilgan namozlar to'plami)."""
    async with aiosqlite.connect(USER_DB_PATH) as db:
        async with db.execute("SELECT notify_enabled, notify_off FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
    if not row:
        return True, set()
    return row[0] != 0, {p for p in (row[1] or "").split(",") if p}

async def toggle_notify_enabled(user_id: int):
    await ensure_user(user_id)
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("UPDATE users SET notify_enabled = CASE WHEN COALESCE(notify_enabled, 1) = 0 THEN 1 ELSE 0 END WHERE user_id = ?", (user_id,))
        await db.commit()

async def toggle_notify_prayer(user_id: int, prayer_key: str):
    await ensure_user(user_id)
    _, off = await get_notify_settings(user_id)
    off.symmetric_difference_update({prayer_key})
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("UPDATE users SET notify_off = ? WHERE user_id = ?", (",".join(sorted(off)), user_id))
        await db.commit()

async def mark_user_blocked(user_id: int):
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("UPDATE users SET blocked = 1 WHERE user_id = ?", (user_id,))
        await db.commit()

async def unblock_user(user_id: int):
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("UPDATE users SET blocked = 0 WHERE user_id = ?", (user_id,))
        await db.commit()

async def get_blocked_ids():
    async with aiosqlite.connect(USER_DB_PATH) as db:
        async with db.execute("SELECT user_id FROM users WHERE COALESCE(blocked, 0) = 1") as cursor:
            return {r[0] for r in await cursor.fetchall()}

async def get_active_users_count() -> int:
    async with aiosqlite.connect(USER_DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM users WHERE COALESCE(blocked, 0) = 0") as cursor:
            return (await cursor.fetchone())[0]

async def save_feedback_message(admin_message_id: int, user_id: int):
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("INSERT OR REPLACE INTO feedback_messages (admin_message_id, user_id) VALUES (?, ?)",
                         (admin_message_id, user_id))
        await db.commit()

async def get_feedback_user(admin_message_id: int):
    async with aiosqlite.connect(USER_DB_PATH) as db:
        async with db.execute("SELECT user_id FROM feedback_messages WHERE admin_message_id = ?", (admin_message_id,)) as cursor:
            row = await cursor.fetchone()
    return row[0] if row else None

# === XATM REJASI ===
_XATM_FIELDS = {"plan_days", "current_day", "read_page", "remind_mode", "status",
                "last_reminded_date", "snooze_until", "unanswered"}

async def get_xatm_plan(user_id: int):
    async with aiosqlite.connect(USER_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM xatm_plans WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
    return dict(row) if row else None

async def start_xatm_plan(user_id: int, plan_days: int):
    """Yangi xatmni boshidan boshlaydi. Eslatma vaqti va tugatilgan xatmlar soni saqlanadi."""
    await ensure_user(user_id)
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute("""
            INSERT INTO xatm_plans (user_id, plan_days) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET plan_days = excluded.plan_days, current_day = 1, read_page = 0,
                status = 'active', snooze_until = NULL, unanswered = 0
        """, (user_id, plan_days))
        await db.commit()

async def update_xatm_plan(user_id: int, **fields):
    bad = set(fields) - _XATM_FIELDS
    if bad:
        raise ValueError(f"Noma'lum ustunlar: {bad}")
    assignments = ", ".join(f"{name} = ?" for name in fields)
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute(f"UPDATE xatm_plans SET {assignments} WHERE user_id = ?", (*fields.values(), user_id))
        await db.commit()

async def complete_xatm_day(user_id: int, day: int, read_at: str):
    """Kunni o'qilgan deb belgilaydi. Tugma ikki marta bosilsa ham bir marta sanaladi.

    Natija: yangilangan reja yoki (bu kun allaqachon belgilangan bo'lsa) None."""
    async with aiosqlite.connect(USER_DB_PATH) as db:
        cur = await db.execute("""
            UPDATE xatm_plans SET current_day = current_day + 1, read_page = 0, last_read_at = ?,
                unanswered = 0, snooze_until = NULL, status = 'active'
            WHERE user_id = ? AND current_day = ? AND status IN ('active', 'paused')
        """, (read_at, user_id, day))
        if cur.rowcount != 1:
            await db.commit()
            return None
        await db.execute("""
            UPDATE xatm_plans SET status = 'completed', completed_count = completed_count + 1
            WHERE user_id = ? AND current_day > plan_days
        """, (user_id,))
        await db.commit()
    return await get_xatm_plan(user_id)

async def get_xatm_reminder_candidates():
    async with aiosqlite.connect(USER_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT x.*, u.latitude, u.longitude, u.script FROM xatm_plans x JOIN users u ON u.user_id = x.user_id
            WHERE x.status = 'active' AND (x.remind_mode != 'off' OR x.snooze_until IS NOT NULL)
              AND COALESCE(u.blocked, 0) = 0
        """) as cursor:
            return [dict(r) for r in await cursor.fetchall()]

async def get_verses_between(start: tuple, end: tuple, script='latin'):
    """start oyatidan end oyatigacha (end kirmaydi), Qur'on tartibida."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT surah_id, verse_id, surah_name_uz, text_arabic, text_uzbek FROM verses
            WHERE (surah_id > ? OR (surah_id = ? AND verse_id >= ?))
              AND (surah_id < ? OR (surah_id = ? AND verse_id < ?))
            ORDER BY surah_id, verse_id
        """, (start[0], start[0], start[1], end[0], end[0], end[1])) as cursor:
            rows = await cursor.fetchall()
    return [translate_dict(dict(r), script) for r in rows]

def translate_dict(d: dict, script: str):
    if script == 'cyrillic': return d
    for k, v in d.items():
        if isinstance(v, str) and not v.startswith('http') and not any('\u0600' <= c <= '\u06FF' for c in v):
            d[k] = cyrillic_to_latin(v)
    return d

async def get_all_surahs(script='latin'):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        query = "SELECT DISTINCT surah_id, surah_name_uz, surah_name_ar FROM verses ORDER BY surah_id"
        async with db.execute(query) as cursor:
            rows = await cursor.fetchall()
            return [translate_dict(dict(row), script) for row in rows]

async def get_surah_info(surah_id: int, script='latin'):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        query = "SELECT surah_id, surah_name_uz, surah_name_ar, COUNT(verse_id) as total_verses FROM verses WHERE surah_id = ? GROUP BY surah_id"
        async with db.execute(query, (surah_id,)) as cursor:
            row = await cursor.fetchone()
            return translate_dict(dict(row), script) if row else None

async def get_verse(surah_id: int, verse_id: int, script='latin'):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM verses WHERE surah_id = ? AND verse_id = ?", (surah_id, verse_id)) as cursor:
            row = await cursor.fetchone()
            return translate_dict(dict(row), script) if row else None

def normalize_surah_name(name: str) -> str:
    """Sura nomini taqqoslash uchun soddalashtiradi: "Al-Faatiha", "Fotiha", "Фотиҳа" -> "fatiha"."""
    s = cyrillic_to_latin(name or "").lower()
    s = re.sub(r"^\s*(a[a-z]{1,2}|oli)[-\s]+", "", s)    # al-, an-, ar-, ash-, "Oli Imron" ...
    s = s.replace("kh", "x").replace("gh", "g").replace("th", "t").replace("dh", "z").replace("w", "v")
    s = re.sub(r"[^a-z]", "", s)                          # tutuq belgisi, chiziqcha, bo'shliq
    s = s.replace("oo", "u").replace("o", "a").replace("e", "i")  # "Noor" -> "nur"; o'zbekcha "o"/"e" ~ "a"/"i"
    s = re.sub(r"(.)\1+", r"\1", s)                       # aa -> a, ee -> e, mm -> m
    return s

_surah_names_cache = None

# === SURA NOMI VA OYAT RAQAMI BO'YICHA QIDIRISH (masalan: "Baqara 255", "Fotiha 7", "Бақара 255") ===
async def get_verse_by_sura_name(keyword: str, verse_id: int, script='latin'):
    global _surah_names_cache
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if _surah_names_cache is None:
            async with db.execute("SELECT DISTINCT surah_id, surah_name_uz FROM verses ORDER BY surah_id") as cursor:
                _surah_names_cache = [(r['surah_id'], normalize_surah_name(r['surah_name_uz'])) for r in await cursor.fetchall()]

        query = normalize_surah_name(keyword)
        if len(query) < 2:
            return None
        surah_id = next((sid for sid, n in _surah_names_cache if n == query), None) \
            or next((sid for sid, n in _surah_names_cache if n.startswith(query)), None) \
            or next((sid for sid, n in _surah_names_cache if query in n), None)
        if surah_id is None:
            return None

        async with db.execute("SELECT * FROM verses WHERE surah_id = ? AND verse_id = ?", (surah_id, verse_id)) as cursor:
            row = await cursor.fetchone()
            return translate_dict(dict(row), script) if row else None

async def save_user_location(user_id: int, latitude: float, longitude: float):
    await ensure_user(user_id)
    async with aiosqlite.connect(USER_DB_PATH) as db:
        await db.execute(
            "UPDATE users SET latitude = ?, longitude = ? WHERE user_id = ?",
            (latitude, longitude, user_id)
        )
        await db.commit()

async def get_user_location(user_id: int):
    try:
        async with aiosqlite.connect(USER_DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT latitude, longitude FROM users WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row and row['latitude'] else None
    except:
        return None

async def get_all_users_locations():
    try:
        async with aiosqlite.connect(USER_DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT user_id, latitude, longitude FROM users WHERE latitude IS NOT NULL") as cursor:
                rows = await cursor.fetchall()
                return [dict(r) for r in rows]
    except Exception as e:
        print(f"Baza xatosi: {e}")
        return []

async def get_all_duas(script='latin'):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS duas (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, text_arabic TEXT, text_translit TEXT, text_uzbek TEXT)")
        
        count = 0
        async with db.execute("SELECT COUNT(*) FROM duas") as cursor:
            count = (await cursor.fetchone())[0]
            
        if count < 10:
            await db.execute("DROP TABLE duas")
            await db.execute("CREATE TABLE duas (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, text_arabic TEXT, text_translit TEXT, text_uzbek TEXT)")
            duas_data = [
                ("Раббана атина", "رَبَّنَا آتِنَا فِي الدُّنْيَا حَسَنَةً وَفِي الْآخِرَةِ حَسَنَةً وَقِنَا عَذَابَ النَّارِ", "Раббана атина фид-дуня ҳасанатан ва фил-ахироти ҳасанатан ва қина азабан-нар.", "Парвардигоро, бизга бу дунёда ҳам, охиратда ҳам яхшиликни бергин ва бизни дўзах олови азобидан сақлагин."),
                ("Илм сўраш дуоси", "رَبِّ زِدْنِي عِلْمًا", "Робби зидни илман.", "Парвардигорим, илмимни зиёда қилгин."),
                ("Ота-она ҳаққига дуо", "رَّبِّ ارْحَمْهُمَا كَمَا رَبَّيَانِي صَغِيرًا", "Роббирҳамҳума кама роббаяни соғийро.", "Парвардигорим, мени гўдаклик чоғимда тарбиялаганларидек, Сен ҳам уларга раҳм қилгин."),
                ("Қалбни ҳидоятда тутиш", "رَبَّنَا لَا تُزِغْ قُلُوبَنَا بَعْدَ إِذْ هَدَيْتَنَا وَهَبْ لَنَا مِن لَّدُنكَ رَحْمَةً ۚ إِنَّكَ أَنتَ الْوَهَّابُ", "Роббана ла тузиғ қулубана баъда из ҳадайтана ва ҳаб лана мин ладунка роҳматан, иннака антал-ваҳҳаб.", "Парвардигоро, бизни ҳидоят қилганингдан кейин дилларимизни ҳақ йўлдан оғдирма ва бизга Ўз ҳузурингдин раҳмат ато эт. Албатта, Сен барча неъматларни ато этгувчисан."),
                ("Ғам-ташвишдан паноҳ сўраш", "اللَّهُمَّ إِنِّي أَعُوذُ بِكَ مِنَ الْهَمِّ وَالْحَزَنِ", "Аллоҳумма инни аъузу бика минал ҳамми вал ҳазан.", "Ё Аллоҳ, мен Сендан ғам ва қайғудан паноҳ сўрайман."),
                ("Қарздан қутулиш дуоси", "اللَّهُمَّ اكْفِنِي بِحَلَالِكَ عَنْ حَرَامِكَ وَأَغْنِنِي بِفَضْلِكَ عَمَّنْ سِوَاكَ", "Аллоҳуммакфини биҳалалика ъан ҳаромика ва ағнини бифазлика ъамман сивака.", "Ё Аллоҳ, менга ҳалолинг билан ҳаромингдан кифоя қилгин ва Ўз фазлинг билан мени Ўзингдан бошқалардан беҳожат қилгин."),
                ("Шифо сўраш дуоси", "أَنِّي مَسَّنِيَ الضُّرُّ وَأَنتَ أَرْحَمُ الرَّاحِمِينَ", "Анни массанияд-дурру ва анта арҳамур-роҳимийн.", "(Парвардигорим), Албатта, менга бало етди. Сен раҳмлиларнинг раҳмлироғисан."),
                ("Истиғфор (Юнус а.с. дуоси)", "لَّا إِلَهَ إِلَّا أَنتَ سُبْحَانَكَ إِنِّي كُنتُ مِنَ الظَّالِمِينَ", "Ла илаҳа илла анта субҳанака инни кунту миназ-золимийн.", "Сендан ўзга илоҳ йўқ. Сен поксан. Албатта, мен золимлардан бўлдим."),
                ("Уйга киришда ўқиладиган дуо", "بِسْمِ اللَّهِ وَلَجْنَا، وَبِسْمِ اللَّهِ خَرَجْنَا، وَعَلَى رَبِّنَا تَوَكَّلْنَا", "Бисмиллаҳи валажна, ва бисмиллаҳи харожна, ва ъала Роббина таваккална.", "Аллоҳнинг номи билан кирдик ва Аллоҳнинг номи билан чиқдик ҳамда Роббимизга таваккал қилдик."),
                ("Сафар дуоси", "سُبْحَانَ الَّذِي سَخَّرَ لَنَا هَذَا وَمَا كُنَّا لَهُ مُقْرِنِينَ وَإِنَّا إِلَى رَبِّنَا لَمُنقَلِبُونَ", "Субҳаналлази саххоро лана ҳаза ва ма кунна лаҳу муқринийн, ва инна ила Роббина ламунқолибун.", "Бизга буни бўйсундириб қўйган Зот покдир. Биз бунга қодир эмас эдик. Ва албатта биз Роббимизга қайтгувчилармиз.")
            ]
            await db.executemany("INSERT INTO duas (title, text_arabic, text_translit, text_uzbek) VALUES (?, ?, ?, ?)", duas_data)
            await db.commit()
            
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM duas") as cursor:
            rows = await cursor.fetchall()
            return [translate_dict(dict(row), script) for row in rows]

async def get_dua_by_id(dua_id: int, script='latin'):
    # Deploydan keyin jadval hali yaratilmagan bo'lishi mumkin (eski xabardagi tugma bosilsa)
    await get_all_duas(script)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM duas WHERE id = ?", (dua_id,)) as cursor:
            row = await cursor.fetchone()
            return translate_dict(dict(row), script) if row else None

async def search_verses_by_text(keyword: str, script='latin', page: int = 1, limit: int = 10):
    """So'z bo'yicha qidiruv. Natija: (shu sahifadagi oyatlar, jami topilganlar soni)."""
    # Oyatlar matni kirillda. Kirillcha yozilgan so'z o'zgarmaydi, lotinchasi o'giriladi
    search_word = uz_latin_to_cyrillic(keyword.lower())
    # SQLite LIKE kirill harflarida katta-kichikni farqlaydi — gap boshidagi so'z uchun bosh harfli variant ham
    capitalized = search_word[:1].upper() + search_word[1:]
    escape = lambda s: s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    where = "text_uzbek LIKE ? ESCAPE '\\' OR text_uzbek LIKE ? ESCAPE '\\'"
    params = (f"%{escape(search_word)}%", f"%{escape(capitalized)}%")
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(f"SELECT COUNT(*) FROM verses WHERE {where}", params) as cursor:
            total = (await cursor.fetchone())[0]
        async with db.execute(f"SELECT * FROM verses WHERE {where} ORDER BY surah_id, verse_id LIMIT ? OFFSET ?",
                              (*params, limit, (page - 1) * limit)) as cursor:
            rows = await cursor.fetchall()
    return [translate_dict(dict(row), script) for row in rows], total

CUSTOM_VERSES = [
    (1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (1, 6), (1, 7),
    (2, 104), (2, 138), (2, 153), (2, 172), (2, 183), (2, 208), (2, 254), (2, 255), (2, 264), (2, 267), (2, 278), (2, 282),
    (3, 2), (3, 5), (3, 6), (3, 7), (3, 8), (3, 9), (3, 100), (3, 102), (3, 118), (3, 130), (3, 149), (3, 200),
    (4, 29), (4, 59), (4, 133), (4, 135), (4, 136), (4, 144),
    (5, 1), (24, 31),
    (55, 19), (55, 27), (55, 29), (55, 33), (55, 37), (55, 46), (55, 60)
]

async def get_random_verse(script='latin'):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        now = datetime.datetime.now(ZoneInfo("Asia/Tashkent"))
        
        if now.weekday() == 4:
            # Juma kuni uchun Maxsus: Juma surasi, 9-10 oyatlar
            async with db.execute("SELECT * FROM verses WHERE surah_id = 62 AND verse_id IN (9, 10) ORDER BY verse_id") as cursor:
                rows = await cursor.fetchall()
                if rows and len(rows) == 2:
                    row1 = dict(rows[0])
                    row2 = dict(rows[1])
                    
                    combined = row1.copy()
                    combined['verse_id'] = "9-10"
                    
                    ar_col = 'text_arabic' if 'text_arabic' in row1 else 'arabic'
                    uz_col = 'text_uzbek' if 'text_uzbek' in row1 else 'uzbek' if 'uzbek' in row1 else 'text'
                    
                    combined[ar_col] = row1.get(ar_col, '') + " ۝ " + row2.get(ar_col, '')
                    combined[uz_col] = row1.get(uz_col, '') + " " + row2.get(uz_col, '')
                    
                    return translate_dict(combined, script)
                    
        day_index = now.toordinal() % len(CUSTOM_VERSES)
        sura_id, ayah_id = CUSTOM_VERSES[day_index]
        async with db.execute("SELECT * FROM verses WHERE surah_id = ? AND verse_id = ?", (sura_id, ayah_id)) as cursor:
            row = await cursor.fetchone()
            return translate_dict(dict(row), script) if row else None

async def get_all_asmaulhusna(script='latin'):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS asma (id INTEGER PRIMARY KEY, arabic TEXT, latin TEXT, uzbek TEXT)")
        
        # Cursor'ni yopib keyin drop qilish uchun
        count = 0
        async with db.execute("SELECT COUNT(*) FROM asma") as cursor:
            count = (await cursor.fetchone())[0]
            
        if count < 99:
            await db.execute("DROP TABLE asma")
            await db.execute("CREATE TABLE asma (id INTEGER PRIMARY KEY, arabic TEXT, latin TEXT, uzbek TEXT)")
            asma_data = [
                    (1, "الرَّحْمَنُ", "Ar-Rahmon", "Mehribon — Barcha maxluqotlarga rahmat qiluvchi."),
                    (2, "الرَّحِيمُ", "Ar-Rohiym", "Rahmli — Oxiratda faqat mo'minlarga rahmat qiluvchi."),
                    (3, "الْمَلِكُ", "Al-Malik", "Podshoh — Barcha narsaning egasi va haqiqiy hukmdori."),
                    (4, "الْقُدُّوسُ", "Al-Quddus", "Muqaddas — Barcha ayb va nuqsonlardan pok zot."),
                    (5, "السَّلَامُ", "As-Salom", "Omonlik beruvchi — Barcha ofatlardan salomat saqlovchi."),
                    (6, "الْمُؤْمِنُ", "Al-Mo'min", "Iymon va omonlik beruvchi."),
                    (7, "الْمُهَيْمِنُ", "Al-Muhaymin", "Kuzatib turuvchi — Hamma narsani asrab, himoya qiluvchi."),
                    (8, "الْعَزِيزُ", "Al-Aziz", "Izzatli — Barcha narsadan g'olib va qudratli."),
                    (9, "الْجَبَّارُ", "Al-Jabbor", "Nuqsonlarni tuzatuvchi, xohishiga bo'ysundiruvchi."),
                    (10, "الْمُتَكَبِّرُ", "Al-Mutakabbir", "Ulug'vor — Kibr va ulug'lik faqat unga xos zot."),
                    (11, "الْخَالِقُ", "Al-Xoliq", "Yaratuvchi — Barcha narsani yo'qdan bor qiluvchi."),
                    (12, "الْبَارِئُ", "Al-Bari'", "Yo'qdan paydo qiluvchi."),
                    (13, "الْمُصَوِّرُ", "Al-Musovvir", "Maxluqotlarga suvrat va shakl beruvchi."),
                    (14, "الْغَفَّارُ", "Al-G'offor", "Bandalarning xatolarini ko'plab kechiruvchi."),
                    (15, "الْقَهَّارُ", "Al-Qohhor", "Barcha maxluqotlarni o'z hukmiga bo'ysundiruvchi."),
                    (16, "الْوَهَّابُ", "Al-Vahhob", "Ne'matlarni ne'mat qilib, behisob beruvchi."),
                    (17, "الرَّزَّاقُ", "Ar-Razzoq", "Barcha maxluqotlarning rizqini yetkazib beruvchi."),
                    (18, "الْفَتَّاحُ", "Al-Fattoh", "Barcha mushkullarni ochuvchi, yengillik beruvchi."),
                    (19, "الْعَلِيمُ", "Al-Aliym", "Barcha narsani o'ta aniqlik bilan biluvchi."),
                    (20, "الْقَابِضُ", "Al-Qobiz", "Xohlagan bandasining rizqini tor qiluvchi."),
                    (21, "الْبَاسِطُ", "Al-Bosit", "Xohlagan bandasining rizqini keng qiluvchi."),
                    (22, "الْخَافِضُ", "Al-Xofiz", "Kofir va zolimlarning martabasini pasaytiruvchi."),
                    (23, "الرَّافِعُ", "Ar-Rofe'", "Mo'minlarning darajasini ko'taruvchi."),
                    (24, "الْمُعِزُّ", "Al-Mu'izz", "Xohlagan bandasini aziz qiluvchi."),
                    (25, "الْمُذِلُّ", "Al-Muzill", "Xohlagan bandasini xor qiluvchi."),
                    (26, "السَّمِيعُ", "As-Samiy'", "Barcha narsani eshituvchi."),
                    (27, "الْبَصِيرُ", "Al-Basiyr", "Barcha narsani ko'ruvchi."),
                    (28, "الْحَكَمُ", "Al-Hakam", "Adolat bilan hukm qiluvchi."),
                    (29, "الْعَدْلُ", "Al-Adl", "Mutlaq adolat qiluvchi zot."),
                    (30, "اللَّطِيفُ", "Al-Latiyf", "O'ta lutfli, sirlarni biluvchi."),
                    (31, "الْخَبِيرُ", "Al-Xobiyr", "Hamma narsadan xabardor."),
                    (32, "الْحَلِيمُ", "Al-Haliym", "Jazo berishga shoshmaydigan, hilm egasi."),
                    (33, "الْعَظِيمُ", "Al-Aziym", "O'ta ulug' va azamatli zot."),
                    (34, "الْغَفُورُ", "Al-G'ofur", "Ko'p mag'firat qiluvchi, kechiruvchi."),
                    (35, "الشَّكُورُ", "Ash-Shakur", "Oz amalga ko'p savob beruvchi."),
                    (36, "الْعَلِيُّ", "Al-Aliy", "Martabasi oliy va yuksak."),
                    (37, "الْكَبِيرُ", "Al-Kabiyr", "Zoti va qadr-qimmati ulug' zot."),
                    (38, "الْحَفِيظُ", "Al-Hafiyz", "Barcha narsani o'z panohida saqlovchi."),
                    (39, "الْمُقِيتُ", "Al-Muqiyt", "Barcha maxluqotlarga rizq va quvvat beruvchi."),
                    (40, "الْحَسِيبُ", "Al-Hasiyb", "Kifoya qiluvchi, qiyomatda hisob-kitob qiluvchi."),
                    (41, "الْجَلِيلُ", "Al-Jaliyl", "Sifatlarida ulug'lik egasi."),
                    (42, "الْكَرِيمُ", "Al-Kariym", "O'ta saxovatli, karamli zot."),
                    (43, "الرَّقِيبُ", "Ar-Roqiyb", "Barcha narsani kuzatib, nazorat qilib turuvchi."),
                    (44, "الْمُجِيبُ", "Al-Mujiyb", "Duolarni ijobat qiluvchi, qabul qiluvchi."),
                    (45, "الْوَاسِعُ", "Al-Vose'", "Ilmi va rahmati barcha narsani qamrab olgan."),
                    (46, "الْحَكِيمُ", "Al-Hakiym", "Hikmat sohibi, har bir ishni hikmat bilan qiluvchi."),
                    (47, "الْوَدُودُ", "Al-Vadud", "Bandalarni yaxshi ko'ruvchi va sevimli zot."),
                    (48, "الْمَجِيدُ", "Al-Majiyd", "Shon-sharafi, qadri ulug' zot."),
                    (49, "الْبَاعِثُ", "Al-Bo'is", "O'liklarni tiriltiruvchi, payg'ambarlar yuboruvchi."),
                    (50, "الشَّهِيدُ", "Ash-Shahiyd", "Barcha narsaga guvoh bo'lib turuvchi."),
                    (51, "الْحَقُّ", "Al-Haq", "Haqiqatdan mavjud, o'zgarmas zot."),
                    (52, "الْوَكِيلُ", "Al-Vakiyl", "Barcha ishlarni o'ziga topshiriladigan vakil."),
                    (53, "الْقَوِيُّ", "Al-Qoviy", "Haqiqiy quvvat va kuch egasi."),
                    (54, "الْمَتِينُ", "Al-Matiyn", "Juda qudratli, hech qachon zaiflashmaydigan."),
                    (55, "الْوَلِيُّ", "Al-Valiy", "Mo'minlarning do'sti, yordamchisi."),
                    (56, "الْحَمِيدُ", "Al-Hamiyd", "Barcha maqtovlarga munosib va loyiq."),
                    (57, "الْمُحْصِي", "Al-Muhsiy", "Barcha narsaning soni va hisobini biluvchi."),
                    (58, "الْمُبْدِئُ", "Al-Mubdi'", "Barcha narsani yo'qdan bor qilib boshlovchi."),
                    (59, "الْمُعِيدُ", "Al-Mu'iyd", "Yaratilganlarni yana o'z holiga qaytaruvchi (o'ldirib, tiriltiruvchi)."),
                    (60, "الْمُحْيِي", "Al-Muhyi", "Tiriltiruvchi, hayot baxsh etuvchi."),
                    (61, "الْمُمِيتُ", "Al-Mumiyt", "O'ldiruvchi, jonni oluvchi."),
                    (62, "الْحَيُّ", "Al-Hayy", "Doim tirik, o'lmaydigan barhayot zot."),
                    (63, "الْقَيُّومُ", "Al-Qoyyum", "O'z-o'zidan qoim turuvchi, barchani ushlab turuvchi."),
                    (64, "الْوَاجِدُ", "Al-Vojid", "Barcha narsani topuvchi, hech narsaga muhtoj emas."),
                    (65, "الْمَاجِدُ", "Al-Mojid", "Ulug'lik va sharaf egasi."),
                    (66, "الْوَاحِدُ", "Al-Vohid", "Yakka, yagona zot."),
                    (67, "الْأَحَد", "Al-Ahad", "Hech qanday sherigi va o'xshashi yo'q."),
                    (68, "الصَّمَدُ", "As-Somad", "Barchaning hojati unga tushadigan, o'zi behojat zot."),
                    (69, "الْقَادِرُ", "Al-Qodir", "Barcha narsaga qodir."),
                    (70, "الْمُقْتَدِرُ", "Al-Muqtadir", "O'ta qudratli, qudratini namoyon qiluvchi."),
                    (71, "الْمُقَدِّمُ", "Al-Muqoddim", "Olg'a suruvchi, xohlaganini oldinga o'tkazuvchi."),
                    (72, "الْمُؤَخِّرُ", "Al-Muaxxir", "Ortga suruvchi, xohlaganini orqaga qoldiruvchi."),
                    (73, "الْأَوَّلُ", "Al-Avval", "Hamma narsadan avval bor bo'lgan, boshlanishi yo'q."),
                    (74, "الْآخِرُ", "Al-Axir", "Hamma narsa yo'q bo'lganda ham qoluvchi, oxiri yo'q."),
                    (75, "الظَّاهِرُ", "Az-Zohir", "Mavjudligi va qudrati ochiq-oydin ko'rinib turuvchi."),
                    (76, "الْبَاطِنُ", "Al-Botin", "Zoti ko'zdan maxfiy, lekin hamma narsaning botinini biluvchi."),
                    (77, "الْوَالِي", "Al-Voliy", "Barcha ishlarni va maxluqotlarni boshqaruvchi."),
                    (78, "الْمُتَعَالِي", "Al-Muta'ol", "Yaratilganlarning barcha nuqsonli sifatlaridan oliy."),
                    (79, "الْبَرُّ", "Al-Barr", "Keng yaxshilik qiluvchi, mehribon."),
                    (80, "التَّوَّابُ", "At-Tavvob", "Bandalarning tavbalarini ko'plab qabul qiluvchi."),
                    (81, "الْمُنْتَقِمُ", "Al-Muntaqim", "Zolimlardan va osiylardan intiqom oluvchi."),
                    (82, "الْعَفُوُّ", "Al-Afuvv", "Gunohlarni kechiruvchi, o'chirib yuboruvchi."),
                    (83, "الرَّءُوفُ", "Ar-Ra'uf", "O'ta mehribon va shafqatli."),
                    (84, "مَالِكُ الْمُلْكِ", "Molikul-Mulk", "Barcha mulkning yagona va mutlaq egasi."),
                    (85, "ذُو الْجَلَالِ وَالْإِكْرَامِ", "Zul-Jaloli val-Ikrom", "Ulug'lik, sharaf va ikrom egasi."),
                    (86, "الْمُقْسِطُ", "Al-Muqsit", "O'ta adolatli zot."),
                    (87, "الْجَامِعُ", "Al-Jome'", "Qiyomat kuni barchani bir joyga jamlovchi."),
                    (88, "الْغَنِيُّ", "Al-G'oniy", "Hamma unga muhtoj, O'zi hech kimga muhtoj bo'lmagan boy."),
                    (89, "الْمُغْنِي", "Al-Mug'niy", "Xohlagan bandasini boy va behojat qiluvchi."),
                    (90, "الْمَانِعُ", "Al-Mone'", "Man qiluvchi, yomonliklarni to'suvchi."),
                    (91, "الضَّارُّ", "Ad-Dorr", "Xohlaganiga zarar yetkazuvchi."),
                    (92, "النَّافِعُ", "An-Nofe'", "Xohlaganiga manfaat va foyda beruvchi."),
                    (93, "النُّورُ", "An-Nur", "O'z zoti va barcha maxluqotlarini nurlantiruvchi."),
                    (94, "الْهَادِي", "Al-Hadiy", "To'g'ri yo'lga, hidoyatga boshlovchi."),
                    (95, "الْبَدِيعُ", "Al-Badiy'", "O'xshashi va misoli yo'q narsalarni yaratuvchi."),
                    (96, "الْبَاقِي", "Al-Boqiy", "Doimiy qoluvchi, foniylikdan yiroq zot."),
                    (97, "الْوَارِثُ", "Al-Voris", "Barcha narsa foniydir, barcha narsa Unga meros bo'lib qoladi."),
                    (98, "الرَّشِيدُ", "Ar-Rashiyd", "Barcha ishlarni to'g'ri va hikmat bilan boshqaruvchi."),
                    (99, "الصَّبُورُ", "As-Sabur", "Gunohkorlarga jazo berishga shoshilmaydigan, o'ta sabrli.")
            ]
            await db.executemany("INSERT INTO asma (id, arabic, latin, uzbek) VALUES (?, ?, ?, ?)", asma_data)
            await db.commit()
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM asma ORDER BY id") as cursor:
            rows = await cursor.fetchall()
            return [_asma_for_script(dict(row), script) for row in rows]

def _asma_for_script(asma: dict, script: str) -> dict:
    # Asmo ul-Husna ma'lumotlari Lotinda saqlangan — Kirill tanlaganlar uchun o'giramiz
    if script == 'cyrillic':
        for key in ('latin', 'uzbek'):
            if asma.get(key):
                asma[key] = uz_latin_to_cyrillic(asma[key])
    return asma

async def get_asma_by_id(asma_id: int, script='latin'):
    # Deploydan keyin jadval hali yaratilmagan bo'lishi mumkin (eski xabardagi tugma bosilsa)
    await get_all_asmaulhusna(script)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM asma WHERE id = ?", (asma_id,)) as cursor:
            row = await cursor.fetchone()
            return _asma_for_script(dict(row), script) if row else None
