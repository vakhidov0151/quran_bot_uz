import math
import html
import hashlib
import aiohttp
import os
import datetime
import re
from config import ADMIN_IDS, NISAB_SOM, PRAYER_NAMES, CITIES
from aiogram import Router, F
from aiogram.filters import CommandStart, Command
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from keyboards.reply import get_main_keyboard
from keyboards.inline import get_surahs_keyboard, get_verses_keyboard, get_asma_keyboard
from database.db_manager import (
    save_user_location, get_user_location, get_all_surahs, 
    get_surah_info, get_verse, get_all_duas, get_dua_by_id, search_verses_by_text,
    set_user_script, get_user_script, get_random_verse, set_user_qari, get_user_qari,
    get_verse_by_sura_name, get_all_asmaulhusna, get_asma_by_id, get_users_count, ensure_user,
    get_notify_settings, toggle_notify_enabled, toggle_notify_prayer
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

router = Router()

# Qorilar. Kalit users.qari ustunida saqlanadi — mavjud kalitlarni o'zgartirmang, faqat yangisini qo'shing.
#   full      — to'liq suralar manzili (001.mp3 ... 114.mp3)
#   ayah_api  — alquran.cloud'dagi oyatma-oyat nashr
#   ayah_url  — oyatma-oyat fayllarning to'g'ridan-to'g'ri manzili
#   ayah_skip — hali eshitib tasdiqlanmagan oyatlar ("sura:oyat")
# Oyat ayah_skip'da bo'lsa yoki fayli ochilmasa, uni DEFAULT_QARI o'qiydi va bu xabarda yozib qo'yiladi
DEFAULT_QARI = 'alafasy'
QARIS = {
    'alafasy': {'name': "Mishary Rashid Alafasy", 'full': 'https://server8.mp3quran.net/afs/', 'ayah_api': 'ar.alafasy'},
    'husary': {'name': "Mahmud Xalil al-Husayri", 'full': 'https://server13.mp3quran.net/husr/', 'ayah_api': 'ar.husary'},
    'abdulbasit': {'name': "Abdulbosit Abdussomad", 'full': 'https://server7.mp3quran.net/basit/', 'ayah_api': 'ar.abdulbasitmurattal'},
    'minshawi': {'name': "Muhammad Siddiq Minshaviy", 'full': 'https://server10.mp3quran.net/minsh/', 'ayah_api': 'ar.minshawi'},
    'ghamdi': {'name': "Sa'd al-G'omidiy", 'full': 'https://cdn.mp3quran.net/audio/saad-ghamdi/r1/',
               'ayah_url': 'https://everyayah.com/data/Ghamadi_40kbps/{surah:03d}{verse:03d}.mp3'},
    # Oyatlarini o'zimiz Madina mus'hafi bo'yicha bo'lganmiz, ARM serverda turadi
    'alijon': {'name': "Alijon qori", 'full': 'https://cdn.mp3quran.net/audio/alijon-hamdan/r1/',
               'ayah_url': 'https://158-101-192-53.sslip.io/quran/alijon/{surah:03d}{verse:03d}.mp3', 'ayah_skip': {"5:19", "37:151", "37:152"}},
}

def get_qari_inline_keyboard(script):
    text = "🎙 **O'zingizga ma'qul Qorini tanlang:**" if script == 'latin' else "🎙 **Ўзингизга маъқул Қорини танланг:**"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🎙 {qari['name']}", callback_data=f"set_qari:{code}")] for code, qari in QARIS.items()
    ])
    return text, kb

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext = None):
    if state:
        await state.clear()
    # Statistikaga va Juma xabarnomasiga kirishi uchun darhol ro'yxatga olamiz
    await ensure_user(message.from_user.id)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇺🇿 Lotincha (Lotin)", callback_data="set_script:latin"),
            InlineKeyboardButton(text="🇺🇿 Кириллча (Kirill)", callback_data="set_script:cyrillic")
        ]
    ])
    # Ismda _ * [ ` bo'lsa Markdown buziladi — shuning uchun HTML va ismni ekranlaymiz
    text = (
        f"Assalomu alaykum, {html.escape(message.from_user.full_name)}!\n\n"
        "📖 <b>Qur'oni Karim botiga xush kelibsiz.</b>\n\n"
        "Iltimos, o'zingizga qulay yozuv turini tanlang / Пожалуйста, выберите удобный шрифт:"
    )
    await message.answer(text, reply_markup=keyboard, parse_mode="HTML")

def is_admin(user_id: int) -> bool:
    # ADMIN_IDS o'rnatilmagan bo'lsa, avvalgidek hammaga ochiq qoladi
    return not ADMIN_IDS or user_id in ADMIN_IDS

@router.message(Command("stat", "users"))
async def stat_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    script = await get_user_script(message.from_user.id)
    count = await get_users_count()
    if script == 'latin':
        text = f"📊 **Bot statistikasi:**\n\nAyni damda botimizdan **{count} ta** foydalanuvchi foydalanmoqda."
    else:
        text = f"📊 **Бот статистикаси:**\n\nАйни дамда ботимиздан **{count} та** фойдаланувчи фойдаланмоқда."
    await message.answer(text, parse_mode="Markdown")

@router.message(Command("test_namoz"))
async def test_namoz_handler(message: Message):
    if not is_admin(message.from_user.id):
        return
    script = await get_user_script(message.from_user.id)
    msg = "🕌 **Test namoz vaqti kirdi!**\n\n_(Alloh ibodatlaringizni qabul qilsin!)_\n\n👉 @al\\_qurani\\_karim\\_bot" if script == 'latin' else "🕌 **Тест намоз вақти кирди!**\n\n_(Аллоҳ ибодатларингизни қабул қилсин!)_\n\n👉 @al\\_qurani\\_karim\\_bot"
    await message.answer(msg, parse_mode="Markdown")

@router.callback_query(F.data.startswith("set_script:"))
async def set_script_callback(call: CallbackQuery):
    script = call.data.split(":")[1]
    await set_user_script(call.from_user.id, script)
    
    text, kb = get_qari_inline_keyboard(script)
    await call.message.delete()
    await call.message.answer(text, reply_markup=kb, parse_mode="Markdown")
    await call.answer()

@router.callback_query(F.data.startswith("set_qari:"))
async def set_qari_callback(call: CallbackQuery):
    qari = call.data.split(":")[1]
    await set_user_qari(call.from_user.id, qari)
    script = await get_user_script(call.from_user.id)
    
    menu_text = "✅ **Saqlandi!** \n\nPastdagi menyudan kerakli bo'limni tanlang:" if script == 'latin' else "✅ **Сақланди!** \n\nПастдаги менюдан керакли бўлимни танланг:"
    await call.message.delete()
    await call.message.answer(menu_text, reply_markup=get_main_keyboard(script), parse_mode="Markdown")
    await call.answer()

def build_settings_menu(script):
    text = "⚙️ **Sozlamalar**\n\nNimani o'zgartirmoqchisiz?" if script == 'latin' else "⚙️ **Созламалар**\n\nНимани ўзгартирмоқчисиз?"

    btn_lang = "🇺🇿 Yozuvni o'zgartirish" if script == 'latin' else "🇺🇿 Ёзувни ўзгартириш"
    btn_qari = "🎙 Qorini o'zgartirish" if script == 'latin' else "🎙 Қорини ўзгартириш"
    btn_notify = "🔔 Namoz xabarnomalari" if script == 'latin' else "🔔 Намоз хабарномалари"
    btn_city = "🏙 Shaharni tanlash" if script == 'latin' else "🏙 Шаҳарни танлаш"

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_lang, callback_data="change_lang")],
        [InlineKeyboardButton(text=btn_qari, callback_data="change_qari")],
        [InlineKeyboardButton(text=btn_notify, callback_data="notify_menu")],
        [InlineKeyboardButton(text=btn_city, callback_data="city_menu")],
        [InlineKeyboardButton(text="📖 Xatm rejasi" if script == 'latin' else "📖 Хатм режаси", callback_data="xatm_menu")],
        [InlineKeyboardButton(text="✉️ Taklif va shikoyat" if script == 'latin' else "✉️ Таклиф ва шикоят", callback_data="fb_menu")]
    ])
    return text, keyboard

@router.message(F.text.in_({"⚙️ Sozlamalar", "⚙️ Созламалар"}))
async def settings_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    text, keyboard = build_settings_menu(script)
    await message.answer(text, reply_markup=keyboard, parse_mode="Markdown")

@router.callback_query(F.data == "settings_menu")
async def settings_menu_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    text, keyboard = build_settings_menu(script)
    await call.message.edit_text(text, reply_markup=keyboard, parse_mode="Markdown")
    await call.answer()

async def build_notify_menu(user_id, script):
    enabled, off = await get_notify_settings(user_id)
    has_location = await get_user_location(user_id)
    latin = script == 'latin'

    if enabled:
        text = "🔔 **Namoz xabarnomalari: yoqilgan**\n\nQaysi namozlar uchun xabar kelishini tanlang:" if latin else "🔔 **Намоз хабарномалари: ёқилган**\n\nҚайси намозлар учун хабар келишини танланг:"
    else:
        text = "🔕 **Xabarnomalar o'chirilgan**\n\nNamoz va Juma xabarlari kelmaydi." if latin else "🔕 **Хабарномалар ўчирилган**\n\nНамоз ва Жума хабарлари келмайди."
    if not has_location:
        text += "\n\n⚠️ Xabar kelishi uchun joylashuv yuboring yoki shaharni tanlang." if latin else "\n\n⚠️ Хабар келиши учун жойлашув юборинг ёки шаҳарни танланг."

    rows = []
    if enabled:
        for key, names in PRAYER_NAMES.items():
            name = names[0] if latin else names[1]
            rows.append([InlineKeyboardButton(text=f"{'🔕' if key in off else '✅'} {name}", callback_data=f"notify_p:{key}")])
        toggle_text = "🔕 Hammasini o'chirish" if latin else "🔕 Ҳаммасини ўчириш"
    else:
        toggle_text = "🔔 Yoqish" if latin else "🔔 Ёқиш"
    rows.append([InlineKeyboardButton(text=toggle_text, callback_data="notify_all")])
    rows.append([InlineKeyboardButton(text="🔙 Orqaga" if latin else "🔙 Орқага", callback_data="settings_menu")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)

@router.callback_query(F.data == "notify_menu")
async def notify_menu_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    text, keyboard = await build_notify_menu(call.from_user.id, script)
    await call.message.edit_text(text, reply_markup=keyboard, parse_mode="Markdown")
    await call.answer()

@router.callback_query(F.data == "notify_all")
async def notify_all_callback(call: CallbackQuery):
    await toggle_notify_enabled(call.from_user.id)
    await notify_menu_callback(call)

@router.callback_query(F.data.startswith("notify_p:"))
async def notify_prayer_callback(call: CallbackQuery):
    key = call.data.split(":")[1]
    if key in PRAYER_NAMES:
        await toggle_notify_prayer(call.from_user.id, key)
    await notify_menu_callback(call)

def build_city_keyboard(script):
    idx = 0 if script == 'latin' else 1
    rows, row = [], []
    for key, city in CITIES.items():
        row.append(InlineKeyboardButton(text=city[idx], callback_data=f"city:{key}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows)

def location_request_keyboard(script):
    latin = script == 'latin'
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📍 Joylashuvni jo'natish" if latin else "📍 Жойлашувни жўнатиш", request_location=True)],
        [KeyboardButton(text="🏙 Shaharni tanlash" if latin else "🏙 Шаҳарни танлаш")],
        [KeyboardButton(text="🔙 Asosiy menyu" if latin else "🔙 Асосий меню")]
    ], resize_keyboard=True)

@router.message(F.text.in_({"🏙 Shaharni tanlash", "🏙 Шаҳарни танлаш"}))
async def city_prompt_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    text = "🏙 Viloyat markazini tanlang:" if script == 'latin' else "🏙 Вилоят марказини танланг:"
    await message.answer(text, reply_markup=build_city_keyboard(script))

@router.callback_query(F.data == "city_menu")
async def city_menu_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    text = "🏙 Viloyat markazini tanlang:" if script == 'latin' else "🏙 Вилоят марказини танланг:"
    await call.message.edit_text(text, reply_markup=build_city_keyboard(script))
    await call.answer()

@router.callback_query(F.data.startswith("city:"))
async def city_selected_callback(call: CallbackQuery):
    city = CITIES.get(call.data.split(":")[1])
    if not city:
        await call.answer()
        return
    script = await get_user_script(call.from_user.id)
    await save_user_location(call.from_user.id, city[2], city[3])
    name = city[0] if script == 'latin' else city[1]
    msg = f"✅ {name} saqlandi!\n\nEndi «🕌 Namoz vaqtlari» tugmasini bosing." if script == 'latin' else f"✅ {name} сақланди!\n\nЭнди «🕌 Намоз вақтлари» тугмасини босинг."
    await call.message.delete()
    await call.message.answer(msg, reply_markup=get_main_keyboard(script))
    await call.answer()

@router.callback_query(F.data == "change_lang")
async def change_lang_callback(call: CallbackQuery):
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🇺🇿 Lotincha (Lotin)", callback_data="set_script_only:latin"),
            InlineKeyboardButton(text="🇺🇿 Кириллча (Kirill)", callback_data="set_script_only:cyrillic")
        ]
    ])
    await call.message.edit_text("Yozuv turini tanlang / Ёзувни танланг:", reply_markup=keyboard)
    await call.answer()

@router.callback_query(F.data.startswith("set_script_only:"))
async def set_script_only_callback(call: CallbackQuery):
    script = call.data.split(":")[1]
    await set_user_script(call.from_user.id, script)
    msg = "✅ Yozuv turi o'zgartirildi." if script == 'latin' else "✅ Ёзув тури ўзгартирилди."
    await call.message.delete()
    await call.message.answer(msg, reply_markup=get_main_keyboard(script))
    await call.answer()

@router.callback_query(F.data == "change_qari")
async def change_qari_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    text, kb = get_qari_inline_keyboard(script)
    await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    await call.answer()

@router.message(F.text.in_({"🔙 Asosiy menyu", "🔙 Асосий меню"}))
async def back_to_main_handler(message: Message, state: FSMContext = None):
    if state:
        await state.clear()
    script = await get_user_script(message.from_user.id)
    text = "Asosiy menyu:" if script == 'latin' else "Асосий меню:"
    await message.answer(text, reply_markup=get_main_keyboard(script))

@router.message(F.location)
async def handle_location(message: Message):
    script = await get_user_script(message.from_user.id)
    await save_user_location(message.from_user.id, message.location.latitude, message.location.longitude)
    msg_text = "✅ Joylashuvingiz muvaffaqiyatli saqlandi!\n\nEndi «🕌 Namoz vaqtlari» tugmasini bosing." if script == 'latin' else "✅ Жойлашувингиз муваффақиятли сақланди!\n\nЭнди «🕌 Намоз вақтлари» тугмасини босинг."
    await message.answer(msg_text, reply_markup=get_main_keyboard(script))

@router.message(F.text.in_({"🕌 Namoz vaqtlari", "🕌 Намоз вақтлари"}))
async def prayer_times_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    location = await get_user_location(message.from_user.id)
    
    if not location or not location['latitude']:
        kb = location_request_keyboard(script)
        msg_text = "Siz hali joylashuvingizni yubormagansiz.\n\nIltimos, pastdagi **«📍 Joylashuvni jo'natish»** tugmasini bosing." if script == 'latin' else "Сиз ҳали жойлашувингизни юбормагансиз.\n\nИлтимос, пастдаги **«📍 Жойлашувни жўнатиш»** тугмасини босинг."
        await message.answer(msg_text, reply_markup=kb, parse_mode="Markdown")
        return

    try:
        lat = float(location['latitude'])
        lon = float(location['longitude'])
        aladhan_url = f"http://api.aladhan.com/v1/timings?latitude={lat}&longitude={lon}&method=99&methodSettings=15.5,null,15&school=1"
        
        async with aiohttp.ClientSession() as session:
            async with session.get(aladhan_url, timeout=8) as response:
                if response.status == 200:
                    data = await response.json()
                    raw_timings = data['data']['timings']
                    timings = {k: v.split(" ")[0][:5] for k, v in raw_timings.items()}
                    m_time = datetime.datetime.strptime(timings['Maghrib'], "%H:%M")
                    m_time += datetime.timedelta(minutes=5)
                    timings['Maghrib'] = m_time.strftime("%H:%M")
                    h_date = data['data']['date']['hijri']
                    
                    if script == 'latin':
                        text = (f"🕌 **Namoz vaqtlari** (Joylashuvingiz bo'yicha)\n\n"
                                f"🗓 Milodiy: {data['data']['date']['readable']}\n"
                                f"🌙 Hijriy: {h_date['day']} {h_date['month']['en']}, {h_date['year']}-yil\n\n"
                                f"🌅 Bomdod: {timings['Fajr']}\n🌄 Quyosh: {timings['Sunrise']}\n"
                                f"☀️ Peshin: {timings['Dhuhr']}\n🌇 Asr: {timings['Asr']}\n"
                                f"🌆 Shom: {timings['Maghrib']}\n🌃 Xufton: {timings['Isha']}\n\n"
                                f"👉 @al\\_qurani\\_karim\\_bot")
                    else:
                        text = (f"🕌 **Намоз вақтлари** (Жойлашувингиз бўйича)\n\n"
                                f"🗓 Милодий: {data['data']['date']['readable']}\n"
                                f"🌙 Ҳижрий: {h_date['day']} {h_date['month']['en']}, {h_date['year']}-йил\n\n"
                                f"🌅 Бомдод: {timings['Fajr']}\n🌄 Қуёш: {timings['Sunrise']}\n"
                                f"☀️ Пешин: {timings['Dhuhr']}\n🌇 Аср: {timings['Asr']}\n"
                                f"🌆 Шом: {timings['Maghrib']}\n🌃 Хуфтон: {timings['Isha']}\n\n"
                                f"👉 @al\\_qurani\\_karim\\_bot")
                    await message.answer(text, parse_mode="Markdown")
                else:
                    await message.answer("API serverida xatolik yuz berdi." if script == 'latin' else "API серверида хатолик юз берди.")
    except Exception as e:
        await message.answer(f"Xatolik: {e}")

@router.message(F.text.in_({"🌙 Saharlik / Iftorlik", "🌙 Саҳарлик / Ифторлик"}))
async def ramadan_times_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    location = await get_user_location(message.from_user.id)
    
    if not location or not location['latitude']:
        kb = location_request_keyboard(script)
        msg_text = "Saharlik va Iftorlik vaqtlarini bilish uchun joylashuvingiz kerak.\n\nIltimos, pastdagi **«📍 Joylashuvni jo'natish»** tugmasini bosing." if script == 'latin' else "Саҳарлик ва Ифторлик вақтларини билиш учун жойлашувингиз керак.\n\nИлтимос, пастдаги **«📍 Жойлашувни жўнатиш»** тугмасини босинг."
        await message.answer(msg_text, reply_markup=kb, parse_mode="Markdown")
        return

    try:
        lat = float(location['latitude'])
        lon = float(location['longitude'])
        aladhan_url = f"http://api.aladhan.com/v1/timings?latitude={lat}&longitude={lon}&method=99&methodSettings=15.5,null,15&school=1"
        
        async with aiohttp.ClientSession() as session:
            async with session.get(aladhan_url, timeout=8) as response:
                if response.status == 200:
                    data = await response.json()
                    raw_timings = data['data']['timings']
                    timings = {k: v.split(" ")[0][:5] for k, v in raw_timings.items()}
                    
                    m_time = datetime.datetime.strptime(timings['Maghrib'], "%H:%M")
                    m_time += datetime.timedelta(minutes=5)
                    iftorlik_time = m_time.strftime("%H:%M")
                    saharlik_time = timings['Imsak']
                    
                    h_date = data['data']['date']['hijri']
                    
                    if script == 'latin':
                        text = (f"🌙 **Saharlik va Iftorlik vaqtlari**\n"
                                f"📍 Joylashuvingiz bo'yicha\n"
                                f"🗓 {data['data']['date']['readable']} ({h_date['day']} {h_date['month']['en']}, {h_date['year']})\n\n"
                                f"🌅 **Saharlik (Imsak/Ro'za yopish):** {saharlik_time}\n"
                                f"🌆 **Iftorlik (Shom/Og'iz ochish):** {iftorlik_time}\n\n"
                                f"🤲 **Saharlik (Ro'za tutish) duosi:**\n"
                                f"Navaytu an asuma sovma shahri ramazona minal fajri ilal mag'ribi, xolisan lillahi ta'ala. Allohu akbar.\n"
                                f"_Ma'nosi: Ramazon oyining ro'zasini subhdan to kun botguncha xolis Alloh taolo uchun tutishni niyat qildim. Alloh buyukdir._\n\n"
                                f"🤲 **Iftorlik (Og'iz ochish) duosi:**\n"
                                f"Allohumma laka sumtu va bika aamantu va a'layka tavakkaltu va a'laa rizqika aftartu, fag'firliy ma qoddamtu va maa axxortu. Birahmatika ya arhamar rohiymiyn.\n"
                                f"_Ma'nosi: Ey Alloh, ushbu ro'zamni Sen uchun tutdim va Senga iymon keltirdim va Senga tavakkal qildim va bergan rizqing bilan iftor qildim. Ey mehribonlarning eng mehriboni, mening avvalgi va keyingi gunohlarimni mag'firat qilgil._\n\n"
                                f"👉 @al\\_qurani\\_karim\\_bot")
                    else:
                        text = (f"🌙 **Саҳарлик ва Ифторлик вақтлари**\n"
                                f"📍 Жойлашувингиз бўйича\n"
                                f"🗓 {data['data']['date']['readable']} ({h_date['day']} {h_date['month']['en']}, {h_date['year']})\n\n"
                                f"🌅 **Саҳарлик (Имсак/Рўза ёпиш):** {saharlik_time}\n"
                                f"🌆 **Ифторлик (Шом/Оғиз очиш):** {iftorlik_time}\n\n"
                                f"🤲 **Саҳарлик (Рўза тутиш) дуоси:**\n"
                                f"Навайту ан асума совма шаҳри рамазона минал фажри илал мағриби, холисан лиллаҳи таъала. Аллоҳу акбар.\n"
                                f"_Маъноси: Рамазон ойининг рўзасини субҳдан то кун ботгунча холис Аллоҳ таоло учун тутишни ният қилдим. Аллоҳ буюкдир._\n\n"
                                f"🤲 **Ифторлик (Оғиз очиш) дуоси:**\n"
                                f"Аллоҳумма лака сумту ва бика ааманту ва аълайка таваккалту ва аълаа ризқика афтарту, фағфирлий ма қоддамту ва маа аххорту. Бироҳматика я арҳамар роҳимийн.\n"
                                f"_Маъноси: Эй Аллоҳ, ушбу рўзамни Сен учун тутдим ва Сенга иймон келтирдим ва Сенга таваккал қилдим ва берган ризқинг билан ифтор қилдим. Эй меҳрибонларнинг энг меҳрибони, менинг аввалги ва кейинги гуноҳларимни мағфират қилгил._\n\n"
                                f"👉 @al\\_qurani\\_karim\\_bot")
                    await message.answer(text, parse_mode="Markdown")
                else:
                    await message.answer("API serverida xatolik yuz berdi." if script == 'latin' else "API серверида хатолик юз берди.")
    except Exception as e:
        await message.answer(f"Xatolik: {e}")

@router.message(F.text.in_({"✨ Kun oyati", "✨ Кун ояти"}))
async def daily_verse_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    verse = await get_random_verse(script)
    if verse:
        title = "✨ **Kun oyati** ✨" if script == 'latin' else "✨ **Кун ояти** ✨"
        sura_text, oyat_text = ("surasi", "oyat") if script == 'latin' else ("сураси", "оят")
        name = verse.get('surah_name_uz', verse.get('name_uz', ''))
        v_id = verse.get('verse_id', verse.get('id', ''))
        ar = verse.get('text_arabic', verse.get('arabic', ''))
        uz = verse.get('text_uzbek', verse.get('uzbek', verse.get('text', '')))
        
        text = f"{title}\n\n📖 **{name} {sura_text}, {v_id}-{oyat_text}**\n\n📝 {ar}\n\n🇺🇿 {uz}\n\n👉 @al\\_qurani\\_karim\\_bot"
        await message.answer(text, parse_mode="Markdown")

@router.message(F.text.in_({"📖 Qur'on o'qish va tinglash", "📖 Қуръон ўқиш ва тинглаш"}))
async def quran_read_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    surahs = await get_all_surahs(script)
    msg_text = "📖 **Kerakli surani tanlang:**" if script == 'latin' else "📖 **Керакли сурани танланг:**"
    await message.answer(msg_text, reply_markup=get_surahs_keyboard(surahs, page=1, script=script), parse_mode="Markdown")

@router.callback_query(F.data.startswith("page:"))
async def surah_page_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    surahs = await get_all_surahs(script)
    await call.message.edit_reply_markup(reply_markup=get_surahs_keyboard(surahs, page=int(call.data.split(":")[1]), script=script))
    await call.answer()

@router.callback_query(F.data.startswith("surah:"))
async def surah_clicked_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    surah_id = int(call.data.split(":")[1])
    surah_info = await get_surah_info(surah_id, script)
    if surah_info:
        sura_text = "surasi" if script == 'latin' else "сураси"
        tanlang = "Kerakli oyatni tanlang:" if script == 'latin' else "Керакли оятни танланг:"
        name = surah_info.get('surah_name_uz', surah_info.get('name_uz', 'Sura'))
        tot_verses = surah_info.get('total_verses', surah_info.get('verses_count', 0))
        await call.message.edit_text(f"📖 **{name} {sura_text}**\n{tanlang}", reply_markup=get_verses_keyboard(surah_id, tot_verses, page=1, script=script), parse_mode="Markdown")
    await call.answer()

@router.callback_query(F.data.startswith("vpage:"))
async def verse_page_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    _, surah_id, page = call.data.split(":")
    surah_info = await get_surah_info(int(surah_id), script)
    tot_verses = surah_info.get('total_verses', surah_info.get('verses_count', 0))
    await call.message.edit_reply_markup(reply_markup=get_verses_keyboard(int(surah_id), tot_verses, page=int(page), script=script))
    await call.answer()

@router.callback_query(F.data == "back_to_surahs")
async def back_to_surahs_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    surahs = await get_all_surahs(script)
    msg_text = "📖 **Kerakli surani tanlang:**" if script == 'latin' else "📖 **Керакли сурани танланг:**"
    await call.message.edit_text(msg_text, reply_markup=get_surahs_keyboard(surahs, page=1, script=script), parse_mode="Markdown")
    await call.answer()

@router.callback_query(F.data.startswith("full:"))
async def full_surah_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    qari_code = await get_user_qari(call.from_user.id)
    surah_id = int(call.data.split(":")[1])
    surah_info = await get_surah_info(surah_id, script)
    
    if surah_info:
        qari = QARIS.get(qari_code, QARIS[DEFAULT_QARI])
        qari_name = qari['name']
        padded_id = str(surah_id).zfill(3)
        audio_url = f"{qari['full']}{padded_id}.mp3"
        name = surah_info.get('surah_name_uz', surah_info.get('name_uz', f"{surah_id}-sura"))
        
        msg = f"🎧 **{name}** (To'liq)\n🎙 {qari_name}" if script == 'latin' else f"🎧 **{name}** (Тўлиқ)\n🎙 {qari_name}"
        await call.message.answer(f"{msg}\n\n📥 **Audio havola:** [Tinglash / Yuklab olish]({audio_url})\n\n👉 @al\\_qurani\\_karim\\_bot", parse_mode="Markdown")
    await call.answer()

@router.callback_query(F.data.startswith("verse:"))
async def verse_clicked_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    _, surah_id, verse_id = call.data.split(":")
    verse = await get_verse(int(surah_id), int(verse_id), script)
    
    if verse:
        sura_text, oyat_text = ("surasi", "oyat") if script == 'latin' else ("сураси", "оят")
        name = verse.get('surah_name_uz', verse.get('name_uz', ''))
        v_id = verse.get('verse_id', verse.get('id', ''))
        ar = verse.get('text_arabic', verse.get('arabic', ''))
        uz = verse.get('text_uzbek', verse.get('uzbek', verse.get('text', '')))
        
        text = f"📖 **{name} {sura_text}, {v_id}-{oyat_text}**\n\n📝 {ar}\n\n🇺🇿 {uz}\n\n👉 @al\\_qurani\\_karim\\_bot"
        
        btn_text = "▶️ Oyatni tinglash" if script == 'latin' else "▶️ Оятни тинглаш"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=btn_text, callback_data=f"play_audio:{surah_id}:{verse_id}")]])
        
        await call.message.answer(text, reply_markup=kb, parse_mode="Markdown")
    await call.answer()

@router.callback_query(F.data.startswith("play_audio:"))
async def play_audio_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    qari_code = await get_user_qari(call.from_user.id)
    _, surah_id, verse_id = call.data.split(":")
    
    qari = QARIS.get(qari_code, QARIS[DEFAULT_QARI])
    sura_text, oyat_text = ("surasi", "oyat") if script == 'latin' else ("сураси", "оят")
    note = ""

    await call.answer("Yuklanmoqda... / Юкланмоқда...", show_alert=False)

    try:
        if 'ayah_api' not in qari:
            if f"{surah_id}:{verse_id}" not in qari.get('ayah_skip', ()):
                audio_url = qari['ayah_url'].format(surah=int(surah_id), verse=int(verse_id))
                caption = f"🎙 {surah_id}-{sura_text}, {verse_id}-{oyat_text}\n\n👉 @al\\_qurani\\_karim\\_bot"
                try:
                    await call.message.answer_audio(audio=audio_url, caption=caption, parse_mode="Markdown",
                                                    title=f"{surah_id}:{verse_id}", performer=qari['name'])
                    return
                except TelegramBadRequest as e:  # fayl ochilmadi: foydalanuvchi oyatsiz qolmasin
                    print(f"Oyat audiosi ochilmadi ({audio_url}): {e}")
            default = QARIS[DEFAULT_QARI]
            note = (f"\n\nℹ️ Bu oyatni {default['name']} o'qidi: {qari['name']} yozuvi hozircha yo'q.") if script == 'latin' else (
                    f"\n\nℹ️ Бу оятни {default['name']} ўқиди: {qari['name']} ёзуви ҳозирча йўқ.")
            qari = default

        url = f"https://api.alquran.cloud/v1/ayah/{surah_id}:{verse_id}/{qari['ayah_api']}"
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=5) as response:
                if response.status == 200:
                    data = await response.json()
                    audio_url = data['data']['audio']
                    caption = f"🎙 {surah_id}-{sura_text}, {verse_id}-{oyat_text}{note}\n\n👉 @al\\_qurani\\_karim\\_bot"
                    await call.message.answer_audio(audio=audio_url, caption=caption, parse_mode="Markdown")
                else:
                    await call.message.answer("Audio topilmadi." if script == 'latin' else "Аудио топилмади.")
    except Exception as e:
        await call.message.answer(f"Xato: {e}")

@router.message(F.text.in_({"🤲 Duolar", "🤲 Дуолар"}))
async def duas_menu_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    duas = await get_all_duas(script)
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for dua in duas:
        builder.row(InlineKeyboardButton(text=dua['title'], callback_data=f"dua:{dua['id']}"))
    msg_text = "🤲 **Kerakli duoni tanlang:**" if script == 'latin' else "🤲 **Керакли дуони танланг:**"
    await message.answer(msg_text, reply_markup=builder.as_markup(), parse_mode="Markdown")

@router.callback_query(F.data.startswith("dua:"))
async def dua_detail_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    dua = await get_dua_by_id(int(call.data.split(":")[1]), script)
    if dua:
        oqilishi = "O'qilishi" if script == 'latin' else "Ўқилиши"
        manosi = "Ma'nosi" if script == 'latin' else "Маъноси"
        text = f"🤲 **{dua['title']}**\n\n📝 {dua['text_arabic']}\n\n📖 {oqilishi}: _{dua['text_translit']}_\n\n🇺🇿 {manosi}: {dua['text_uzbek']}\n\n👉 @al\\_qurani\\_karim\\_bot"
        btn_back = "🔙 Orqaga" if script == 'latin' else "🔙 Орқага"
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=btn_back, callback_data="back_to_duas")]])
        await call.message.edit_text(text, reply_markup=keyboard, parse_mode="Markdown")
    await call.answer()

@router.callback_query(F.data == "back_to_duas")
async def back_to_duas_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    duas = await get_all_duas(script)
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for dua in duas:
        builder.row(InlineKeyboardButton(text=dua['title'], callback_data=f"dua:{dua['id']}"))
    msg_text = "🤲 **Kerakli duoni tanlang:**" if script == 'latin' else "🤲 **Керакли дуони танланг:**"
    await call.message.edit_text(msg_text, reply_markup=builder.as_markup(), parse_mode="Markdown")
    await call.answer()

@router.message(F.text.in_({"🔍 Qidiruv", "🔍 Қидирув"}))
async def search_prompt_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    text = "🔍 **Qidiruv**\n\nQidirmoqchi bo'lgan so'zingizni yoki oyat raqamini yuboring (Masalan: _sabr_ yoki _2:255_ yoki _Baqara 255_):" if script == 'latin' else "🔍 **Қидирув**\n\nҚидирмоқчи бўлган сўзингизни ёки оят рақамини юборинг (Масалан: _сабр_ ёки _2:255_ ёки _Бақара 255_):"
    await message.answer(text, parse_mode="Markdown")

@router.message(F.text.in_({"📿 Elektron tasbeh", "📿 Электрон тасбеҳ"}))
async def tasbih_start_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    dhikrs = [{"text": "Субҳаналлоҳ" if script == 'cyrillic' else "Subhanalloh", "limit": 33}, 
              {"text": "Алҳамдулиллаҳ" if script == 'cyrillic' else "Alhamdulillah", "limit": 33}, 
              {"text": "Аллоҳу Акбар" if script == 'cyrillic' else "Allohu Akbar", "limit": 34}]
    btn_sanash = "📿 Санаш" if script == 'cyrillic' else "📿 Sanash"
    btn_reset = "🔄 Бошидан бошлаш" if script == 'cyrillic' else "🔄 Boshidan boshlash"
    title_text = "📿 **Электрон тасбеҳ**" if script == 'cyrillic' else "📿 **Elektron tasbeh**"
    soni_text = "Сони" if script == 'cyrillic' else "Soni"
    
    dhikr = dhikrs[0]
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{btn_sanash} (0)", callback_data="tasbih:0:0")],
        [InlineKeyboardButton(text=btn_reset, callback_data="tasbih:reset:0")]
    ])
    await message.answer(f"{title_text}\n\n👉 **{dhikr['text']}**\n{soni_text}: 0 / {dhikr['limit']}", reply_markup=keyboard, parse_mode="Markdown")

@router.callback_query(F.data.startswith("tasbih:"))
async def tasbih_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    dhikrs = [{"text": "Субҳаналлоҳ" if script == 'cyrillic' else "Subhanalloh", "limit": 33}, 
              {"text": "Алҳамдулиллаҳ" if script == 'cyrillic' else "Alhamdulillah", "limit": 33}, 
              {"text": "Аллоҳу Акбар" if script == 'cyrillic' else "Allohu Akbar", "limit": 34}]
    btn_sanash = "📿 Санаш" if script == 'cyrillic' else "📿 Sanash"
    btn_reset = "🔄 Бошидан бошлаш" if script == 'cyrillic' else "🔄 Boshidan boshlash"
    title_text = "📿 **Электрон тасбеҳ**" if script == 'cyrillic' else "📿 **Elektron tasbeh**"
    soni_text = "Сони" if script == 'cyrillic' else "Soni"

    _, dhikr_index, count = call.data.split(":")
    if dhikr_index == "reset":
        index, current_count = 0, 0
    else:
        index, current_count = int(dhikr_index), int(count) + 1
        
    if current_count >= dhikrs[index]['limit']:
        index, current_count = index + 1, 0
        if index >= len(dhikrs): index = 0
            
    active_dhikr = dhikrs[index]
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{btn_sanash} ({current_count})", callback_data=f"tasbih:{index}:{current_count}")],
        [InlineKeyboardButton(text=btn_reset, callback_data="tasbih:reset:0")]
    ])
    try:
        await call.message.edit_text(f"{title_text}\n\n👉 **{active_dhikr['text']}**\n{soni_text}: {current_count} / {active_dhikr['limit']}", reply_markup=keyboard, parse_mode="Markdown")
    except Exception: pass
    await call.answer()

@router.message(F.text.in_({"✨ Asmo ul-Husna", "✨ Асмо ул-Ҳусна"}))
async def asma_menu_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    asma_list = await get_all_asmaulhusna(script)
    
    msg_text = "✨ **Allohning 99 go'zal ismi (Asmo ul-Husna)**\n\nMarhamat, ismlardan birini tanlang:" if script == 'latin' else "✨ **Аллоҳнинг 99 гўзал исми (Асмо ул-Ҳусна)**\n\nМарҳамат, исмлардан бирини танланг:"
    await message.answer(msg_text, reply_markup=get_asma_keyboard(asma_list, page=1, script=script), parse_mode="Markdown")

@router.callback_query(F.data.startswith("apage:"))
async def asma_page_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    asma_list = await get_all_asmaulhusna(script)
    page = int(call.data.split(":")[1])
    
    try:
        await call.message.edit_reply_markup(reply_markup=get_asma_keyboard(asma_list, page=page, script=script))
    except Exception:
        pass
    await call.answer()

@router.callback_query(F.data.startswith("asma:"))
async def asma_detail_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    asma_id = int(call.data.split(":")[1])
    asma = await get_asma_by_id(asma_id, script)
    
    if asma:
        text = f"✨ **{asma['id']}. {asma['latin']}**\n\n📝 {asma['arabic']}\n\n🇺🇿 **Ma'nosi:** {asma['uzbek']}\n\n👉 @al\\_qurani\\_karim\\_bot" if script == 'latin' else f"✨ **{asma['id']}. {asma['latin']}**\n\n📝 {asma['arabic']}\n\n🇺🇿 **Маъноси:** {asma['uzbek']}\n\n👉 @al\\_qurani\\_karim\\_bot"
        
        # Calculate which page this name belongs to so we can return to it
        page = ((asma_id - 1) // 30) + 1
        
        btn_back = "🔙 Orqaga" if script == 'latin' else "🔙 Орқага"
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=btn_back, callback_data=f"back_to_asma:{page}")]])
        await call.message.edit_text(text, reply_markup=keyboard, parse_mode="Markdown")
    await call.answer()

@router.callback_query(F.data.startswith("back_to_asma"))
async def back_to_asma_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    asma_list = await get_all_asmaulhusna(script)
    
    parts = call.data.split(":")
    page = int(parts[1]) if len(parts) > 1 else 1
    
    msg_text = "✨ **Allohning 99 go'zal ismi (Asmo ul-Husna)**\n\nMarhamat, ismlardan birini tanlang:" if script == 'latin' else "✨ **Аллоҳнинг 99 гўзал исми (Асмо ул-Ҳусна)**\n\nМарҳамат, исмлардан бирини танланг:"
    await call.message.edit_text(msg_text, reply_markup=get_asma_keyboard(asma_list, page=page, script=script), parse_mode="Markdown")
    await call.answer()

@router.message(F.text.in_({"🧭 Qibla", "🧭 Қибла"}))
async def qibla_handler(message: Message):
    script = await get_user_script(message.from_user.id)
    location = await get_user_location(message.from_user.id)
    
    if not location or not location['latitude']:
        kb = location_request_keyboard(script)
        msg_text = "Qiblani aniqlash uchun joylashuvingiz kerak.\n\nIltimos, pastdagi **«📍 Joylashuvni jo'natish»** tugmasini bosing." if script == 'latin' else "Қиблани аниқлаш учун жойлашувингиз керак.\n\nИлтимос, пастдаги **«📍 Жойлашувни жўнатиш»** тугмасини босинг."
        await message.answer(msg_text, reply_markup=kb, parse_mode="Markdown")
        return

    try:
        lat = float(location['latitude'])
        lon = float(location['longitude'])
        
        # Ka'ba koordinatalari
        lat_k = math.radians(21.422487)
        lon_k = math.radians(39.826206)
        lat_u = math.radians(lat)
        lon_u = math.radians(lon)

        y = math.sin(lon_k - lon_u)
        x = math.cos(lat_u) * math.tan(lat_k) - math.sin(lat_u) * math.cos(lon_k - lon_u)

        qibla = math.degrees(math.atan2(y, x))
        qibla = (qibla + 360) % 360
        
        qibla_link = "https://qiblafinder.withgoogle.com/"
        
        if script == 'latin':
            text = (f"🧭 **Qibla yo'nalishi**\n\n"
                    f"Sizning joylashuvingiz bo'yicha Qibla (Ka'ba) yo'nalishi Shimoldan soat mili bo'ylab taxminan **{qibla:.1f}°** gradusda joylashgan.\n\n"
                    f"📱 Aniqroq ko'rish uchun maxsus 3D xaritadan foydalaning:\n👉 [Qibla Finder Google]({qibla_link})\n\n"
                    f"👉 @al\\_qurani\\_karim\\_bot")
        else:
            text = (f"🧭 **Қибла йўналиши**\n\n"
                    f"Сизнинг жойлашувингиз бўйича Қибла (Каъба) йўналиши Шимолдан соат мили бўйлаб тахминан **{qibla:.1f}°** градусда жойлашган.\n\n"
                    f"📱 Аниқроқ кўриш учун махсус 3D харитадан фойдаланинг:\n👉 [Qibla Finder Google]({qibla_link})\n\n"
                    f"👉 @al\\_qurani\\_karim\\_bot")
            
        await message.answer(text, parse_mode="Markdown", disable_web_page_preview=True)
    except Exception as e:
        await message.answer(f"Xatolik: {e}")

# === ZAKOT KALKULYATORI ===

class ZakatState(StatesGroup):
    waiting_for_wealth = State()

@router.message(F.text.in_({"💰 Zakot kalkulyatori", "💰 Закот калькулятори"}))
async def zakat_start(message: Message, state: FSMContext):
    script = await get_user_script(message.from_user.id)
    text = ("💰 **Zakot kalkulyatori**\n\n"
            "Zakot — Islomning besh arkonidan biri. Zakot berish uchun boyligingiz nisob miqdoriga yetgan bo'lishi kerak. "
            "(Nisob — taxminan 85 gramm tilla yoki shunga teng mablag').\n\n"
            "Iltimos, o'zingizdagi barcha jami boylikni (naqd pul, bankdagi pul, sotiladigan mollar, tilla va kumushlar qiymati) "
            "**so'mda** raqamlar bilan kiriting.\n"
            "_(Masalan: 50000000)_") if script == 'latin' else ("💰 **Закот калькулятори**\n\n"
            "Закот — Исломнинг беш арконидан бири. Закот бериш учун бойлигингиз нисоб миқдорига етган бўлиши керак. "
            "(Нисоб — тахминан 85 грамм тилла ёки шунга тенг маблағ).\n\n"
            "Илтимос, ўзингиздаги барча жами бойликни (нақд пул, банкдаги пул, сотиладиган моллар, тилла ва кумушлар қиймати) "
            "**сўмда** рақамлар билан киритинг.\n"
            "_(Масалан: 50000000)_")
    await message.answer(text, parse_mode="Markdown")
    await state.set_state(ZakatState.waiting_for_wealth)

@router.message(ZakatState.waiting_for_wealth)
async def zakat_calculate(message: Message, state: FSMContext):
    script = await get_user_script(message.from_user.id)
    if not message.text:
        # Rasm, stiker va h.k. — summani qayta so'raymiz (holat saqlanadi)
        ask = "Iltimos, summani raqamlar bilan yozing. Masalan: 50000000" if script == 'latin' else "Илтимос, суммани рақамлар билан ёзинг. Масалан: 50000000"
        await message.answer(ask)
        return
    text = message.text.replace(" ", "").replace(",", "").replace(".", "")

    # Agar faqat raqam bo'lmasa (masalan "2:255" yoki oddiy so'z yozilgan bo'lsa)
    if not text.isdigit():
        await state.clear()
        await search_verses_handler(message)
        return

    wealth = int(text)

    if wealth < NISAB_SOM:
        await state.clear()
        if wealth < 10000:
            # 10,000 dan kichik raqamlar aniq Sura/Oyat qidiruvi bo'ladi (masalan "2 255" = 2255)
            await search_verses_handler(message)
            return

        nisab_str = "{:,}".format(NISAB_SOM).replace(",", " ")
        err = f"❌ Zakot berish uchun mablag'ingiz Nisob miqdoriga (taxminan {nisab_str} so'm) yetgan bo'lishi kerak. Kiritilgan summa yetarli emas." if script == 'latin' else f"❌ Закот бериш учун маблағингиз Нисоб миқдорига (тахминан {nisab_str} сўм) етган бўлиши керак. Киритилган сумма етарли эмас."
        await message.answer(err, reply_markup=get_main_keyboard(script))
        return
        
    zakat_amount = wealth / 40  # 2.5%
    
    formatted_wealth = "{:,}".format(wealth).replace(",", " ")
    formatted_zakat = "{:,}".format(int(zakat_amount)).replace(",", " ")
    
    if script == 'latin':
        res = (f"📊 **Natija:**\n\n"
               f"Siz kiritgan umumiy mablag': **{formatted_wealth} so'm**\n"
               f"Agar ushbu mablag' nisobga yetgan bo'lsa va unga egalik qilganingizga 1 qamariy yil (354 kun) to'lgan bo'lsa, sizning zakot miqdoringiz:\n\n"
               f"💰 **{formatted_zakat} so'm** (2.5%) bo'ladi.\n\n"
               f"_Eslatma: Zakot miqdorini aniq belgilash va o'sha yilgi nisob miqdorini bilish uchun O'zbekiston Musulmonlari Idorasi fatvolariga tayanishingiz tavsiya etiladi._\n\n"
               f"👉 @al\\_qurani\\_karim\\_bot")
    else:
        res = (f"📊 **Натижа:**\n\n"
               f"Сиз киритган умумий маблағ: **{formatted_wealth} сўм**\n"
               f"Агар ушбу маблағ нисобга етган бўлса ва унга эгалик қилганингизга 1 қамарий йил (354 кун) тўлган бўлса, сизнинг закот миқдорингиз:\n\n"
               f"💰 **{formatted_zakat} сўм** (2.5%) бўлади.\n\n"
               f"_Эслатма: Закот миқдорини аниқ белгилаш ва ўша йилги нисоб миқдорини билиш учун Ўзбекистон Мусулмонлари Идораси фатволарига таянишингиз тавсия этилади._\n\n"
               f"👉 @al\\_qurani\\_karim\\_bot")
               
    await message.answer(res, parse_mode="Markdown", reply_markup=get_main_keyboard(script))
    await state.clear()

# === SO'Z BO'YICHA QIDIRUV: SAHIFALASH ===
SEARCH_PAGE_SIZE = 10
SEARCH_TEXT_LIMIT = 300  # 10 ta oyat bitta xabarga (4096 belgi) sig'ishi uchun
# Tugmaga so'zning o'zi sig'maydi (64 bayt), shuning uchun qisqa kalit. Bot qayta yonsa kesh tozalanadi
search_keywords = {}

def remember_search_keyword(keyword: str) -> str:
    key = hashlib.sha1(keyword.lower().encode()).hexdigest()[:12]
    if key not in search_keywords and len(search_keywords) >= 5000:
        search_keywords.pop(next(iter(search_keywords)))
    search_keywords[key] = keyword
    return key

async def build_search_page(keyword: str, page: int, script: str):
    """(matn, klaviatura) yoki hech narsa topilmasa (None, None)."""
    verses, total = await search_verses_by_text(keyword, script, page, SEARCH_PAGE_SIZE)
    if not total:
        return None, None
    pages = (total + SEARCH_PAGE_SIZE - 1) // SEARCH_PAGE_SIZE
    if page > pages:  # kam ehtimol, lekin eski tugma bosilsa oxirgi sahifani ko'rsatamiz
        page = pages
        verses, total = await search_verses_by_text(keyword, script, page, SEARCH_PAGE_SIZE)

    latin = script == 'latin'
    first = (page - 1) * SEARCH_PAGE_SIZE + 1
    last = first + len(verses) - 1
    text = f"🔍 **Natijalar: {first}–{last} / {total} ta**\n\n" if latin else f"🔍 **Натижалар: {first}–{last} / {total} та**\n\n"
    oyat_text = "oyat" if latin else "оят"
    trimmed = False
    example = None

    for v in verses:
        name = v.get('surah_name_uz', v.get('name_uz', 'Sura'))
        s_id = v.get('surah_id', 0)
        v_id = v.get('verse_id', v.get('id', 0))
        uz_text = v.get('text_uzbek', v.get('uzbek', v.get('text', '')))
        if len(uz_text) > SEARCH_TEXT_LIMIT:
            uz_text = uz_text[:SEARCH_TEXT_LIMIT].rsplit(" ", 1)[0] + "…"
            trimmed = True
            example = example or f"{s_id}:{v_id}"
        text += f"📖 **{name}, {v_id}-{oyat_text}** ({s_id}:{v_id})\n{uz_text}\n\n---\n"

    if trimmed:
        text += f"\n✂️ To'liq o'qish uchun raqamini yozing, masalan: {example}\n" if latin else f"\n✂️ Тўлиқ ўқиш учун рақамини ёзинг, масалан: {example}\n"
    text += "\n👉 @al\\_qurani\\_karim\\_bot"

    kb = None
    if pages > 1:
        key = remember_search_keyword(keyword)
        row = []
        if page > 1:
            row.append(InlineKeyboardButton(text="⬅️ Oldingi" if latin else "⬅️ Олдинги", callback_data=f"sp:{key}:{page - 1}"))
        row.append(InlineKeyboardButton(text=f"{page} / {pages}", callback_data="sp_noop"))
        if page < pages:
            row.append(InlineKeyboardButton(text="Keyingi ➡️" if latin else "Кейинги ➡️", callback_data=f"sp:{key}:{page + 1}"))
        kb = InlineKeyboardMarkup(inline_keyboard=[row])
    return text, kb

def _plain_search_text(text: str) -> str:
    return text.replace("**", "").replace("*", "").replace(r"\_", "_")

@router.callback_query(F.data == "sp_noop")
async def search_page_noop_callback(call: CallbackQuery):
    await call.answer()

@router.callback_query(F.data.startswith("sp:"))
async def search_page_callback(call: CallbackQuery):
    script = await get_user_script(call.from_user.id)
    _, key, page = call.data.split(":")
    keyword = search_keywords.get(key)
    if not keyword:
        msg = "Qidiruv eskirgan. So'zni qaytadan yozing." if script == 'latin' else "Қидирув эскирган. Сўзни қайтадан ёзинг."
        await call.answer(msg, show_alert=True)
        return
    text, kb = await build_search_page(keyword, int(page), script)
    if text:
        try:
            await call.message.edit_text(text, reply_markup=kb, parse_mode="Markdown")
        except TelegramBadRequest as e:
            if "message is not modified" not in str(e):
                await call.message.edit_text(_plain_search_text(text), reply_markup=kb)
    await call.answer()

# === AQLLI QIDIRUV (2:255 yeki Baqara 255) ===
@router.message(F.text & ~F.text.in_({"📖 Qur'on o'qish va tinglash", "📖 Қуръон ўқиш ва тинглаш", "🕌 Namoz vaqtlari", "🕌 Намоз вақтлари", "🌙 Saharlik / Iftorlik", "🌙 Саҳарлик / Ифторлик", "✨ Kun oyati", "✨ Кун ояти", "🤲 Duolar", "🤲 Дуолар", "🧭 Qibla", "🧭 Қибла", "✨ Asmo ul-Husna", "✨ Асмо ул-Ҳусна", "🔍 Qidiruv", "🔍 Қидирув", "📿 Elektron tasbeh", "📿 Электрон тасбеҳ", "🔙 Asosiy menyu", "🔙 Асосий меню", "⚙️ Sozlamalar", "⚙️ Созламалар", "💰 Zakot kalkulyatori", "💰 Закот калькулятори"}))
async def search_verses_handler(message: Message):
    try:
        keyword = message.text.strip()
        if len(keyword) < 2: return
            
        script = await get_user_script(message.from_user.id)
        
        # 1-QADAM: Raqamlar orqali tekshirish (masalan: 2:255, 2 255, 2.255)
        m1 = re.match(r"^(\d+)(?:\s+|:|\.|-)+(\d+)$", keyword)
        # 2-QADAM: Sura nomi orqali tekshirish (masalan: baqara 255, fotiha 7)
        m2 = re.match(r"^([^\d]+)(?:\s+|:|\.|-)+(\d+)$", keyword)
        
        verse = None
        surah_id, verse_id = 0, 0
        
        if m1:
            surah_id = int(m1.group(1))
            verse_id = int(m1.group(2))
            verse = await get_verse(surah_id, verse_id, script)
        elif m2:
            s_name = m2.group(1).strip()
            verse_id = int(m2.group(2))
            verse = await get_verse_by_sura_name(s_name, verse_id, script)
            if verse:
                surah_id = verse.get('surah_id', 0)
        
        # Agar "2:255" tipida topilsa, chiroyli qilib audiosi bilan birga chiqaramiz
        if verse:
            sura_text, oyat_text = ("surasi", "oyat") if script == 'latin' else ("сураси", "оят")
            name = verse.get('surah_name_uz', verse.get('name_uz', ''))
            v_id = verse.get('verse_id', verse.get('id', ''))
            ar = verse.get('text_arabic', verse.get('arabic', ''))
            uz = verse.get('text_uzbek', verse.get('uzbek', verse.get('text', '')))
            
            text = f"📖 **{name} {sura_text}, {v_id}-{oyat_text}**\n\n📝 {ar}\n\n🇺🇿 {uz}\n\n👉 @al\\_qurani\\_karim\\_bot"
            
            btn_text = "▶️ Oyatni tinglash" if script == 'latin' else "▶️ Оятни тинглаш"
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=btn_text, callback_data=f"play_audio:{surah_id}:{verse_id}")]])
            
            await message.answer(text, reply_markup=kb, parse_mode="Markdown")
            return
            
        # Agar format "2:255" bo'lmasa, unda oddiy so'zma-so'z izlashga o'tadi
        text, kb = await build_search_page(keyword, 1, script)
        if not text:
            msg = f"«{keyword}» bo'yicha hech narsa topilmadi." if script == 'latin' else f"«{keyword}» бўйича ҳеч нарса топилмади."
            await message.answer(msg)
            return

        try:
            await message.answer(text, reply_markup=kb, parse_mode="Markdown")
        except TelegramBadRequest:
            await message.answer(_plain_search_text(text), reply_markup=kb)
    except Exception as e:
        await message.answer(f"Xatolik (Qidiruv): {e}")
