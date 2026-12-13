from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, WebAppInfo

# Mini App: Qur'on o'qish/tinglash va namoz vaqtlari (ARM serverdagi Caddy beradi)
MINI_APP_URL = "https://158-101-192-53.sslip.io/quran/app/"


def mini_app_button(script='latin'):
    text = "📱 Qur'on ilovasi" if script == 'latin' else "📱 Қуръон иловаси"
    s = 'latin' if script == 'latin' else 'cyrillic'
    return KeyboardButton(text=text, web_app=WebAppInfo(url=f"{MINI_APP_URL}?s={s}"))


def get_main_keyboard(script='latin'):
    if script == 'latin':
        kb = [
            [mini_app_button(script)],
            [KeyboardButton(text="📖 Qur'on o'qish va tinglash")],
            [KeyboardButton(text="📖 Xatm rejasi")],
            [KeyboardButton(text="🕌 Namoz vaqtlari"), KeyboardButton(text="🌙 Saharlik / Iftorlik")],
            [KeyboardButton(text="🤲 Duolar"), KeyboardButton(text="✨ Kun oyati")],
            [KeyboardButton(text="🧭 Qibla"), KeyboardButton(text="📿 Elektron tasbeh")],
            [KeyboardButton(text="💰 Zakot kalkulyatori"), KeyboardButton(text="✨ Asmo ul-Husna")],
            [KeyboardButton(text="🔍 Qidiruv"), KeyboardButton(text="⚙️ Sozlamalar")],
            [KeyboardButton(text="✉️ Taklif va shikoyat")]
        ]
    else:
        kb = [
            [mini_app_button(script)],
            [KeyboardButton(text="📖 Қуръон ўқиш ва тинглаш")],
            [KeyboardButton(text="📖 Хатм режаси")],
            [KeyboardButton(text="🕌 Намоз вақтлари"), KeyboardButton(text="🌙 Саҳарлик / Ифторлик")],
            [KeyboardButton(text="🤲 Дуолар"), KeyboardButton(text="✨ Кун ояти")],
            [KeyboardButton(text="🧭 Қибла"), KeyboardButton(text="📿 Электрон тасбеҳ")],
            [KeyboardButton(text="💰 Закот калькулятори"), KeyboardButton(text="✨ Асмо ул-Ҳусна")],
            [KeyboardButton(text="🔍 Қидирув"), KeyboardButton(text="⚙️ Созламалар")],
            [KeyboardButton(text="✉️ Таклиф ва шикоят")]
        ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)
