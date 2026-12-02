"""All user-facing texts (Russian). Keep one style: friendly, formal «вы», short.

Emoji only at the start of buttons and headings, max one per line.
Templates use str.format(); values are HTML-escaped by the caller.
"""

from typing import Final

# --- Bot profile (setMyDescription / setMyShortDescription / setMyCommands) ---

BOT_DESCRIPTION: Final = (
    "{salon} — салон красоты, {city}.\n\n"
    "Здесь можно за 30 секунд записаться к мастеру, посмотреть услуги и цены "
    "и управлять своими записями."
)
BOT_DESCRIPTION_DEMO: Final = "Это демо-версия. Такой бот настраивается под ваш салон за 3 дня."
BOT_SHORT_DESCRIPTION: Final = "Онлайн-запись в салон красоты «{salon}» за 30 секунд."
BOT_SHORT_DESCRIPTION_DEMO: Final = "Демо-версия."

COMMAND_START: Final = "Главное меню"
COMMAND_MY: Final = "Мои записи"
COMMAND_HELP: Final = "Помощь"

# --- Main menu ---

BTN_BOOK: Final = "📅 Записаться"
BTN_SERVICES: Final = "💅 Услуги и цены"
BTN_MY_BOOKINGS: Final = "🗂 Мои записи"
BTN_CONTACTS: Final = "📍 Адрес и контакты"
BTN_BACK: Final = "← Назад"
BTN_CANCEL: Final = "✖ Отмена"

GREETING: Final = (
    "Здравствуйте, {name}!\n\n"
    "Я бот салона красоты «{salon}». Помогу записаться к мастеру, "
    "покажу услуги и цены, напомню о визите.\n\n"
    "Выберите, что вас интересует:"
)
GREETING_NAME_FALLBACK: Final = "гость"

MAIN_MENU: Final = "Выберите, что вас интересует:"

HELP: Final = (
    "<b>Как пользоваться ботом</b>\n\n"
    "/start — главное меню\n"
    "/my — мои записи\n"
    "/help — эта подсказка\n\n"
    "Все действия — кнопками под сообщениями. "
    "Если что-то пошло не так, просто нажмите /start."
)

COMING_SOON: Final = "Скоро будет доступно"
MY_BOOKINGS_COMING_SOON: Final = "Раздел «Мои записи» скоро будет доступен."
UNKNOWN_MESSAGE: Final = "Пожалуйста, пользуйтесь кнопками. Главное меню — /start."

# --- Services and prices ---

SERVICES_TITLE: Final = "💅 <b>Услуги и цены</b>"
SERVICES_CATEGORY: Final = "<b>{title}</b>"
SERVICES_ITEM: Final = "• {name} — {price}, {duration}\n<i>{description}</i>"

# --- Contacts ---

CONTACTS: Final = (
    "📍 <b>Адрес и контакты</b>\n\n"
    "Салон красоты «{salon}»\n"
    "{address}\n"
    "Телефон: {phone}\n\n"
    "<b>Часы работы</b>\n"
    "{hours}"
)
DAY_OFF: Final = "выходной"

# --- Admin ---

CHAT_ID: Final = "ID этого чата: <code>{chat_id}</code>"

# --- Errors ---

ERROR_GENERIC: Final = "Что-то пошло не так, попробуйте ещё раз."

# --- Formatting vocabulary ---

PRICE_FROM: Final = "от"
HOURS_SHORT: Final = "ч"
MINUTES_SHORT: Final = "мин"

WEEKDAYS_FULL: Final = (
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
    "воскресенье",
)
WEEKDAYS_SHORT: Final = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
WEEKDAYS_SHORT_LOWER: Final = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
MONTHS_GENITIVE: Final = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)
