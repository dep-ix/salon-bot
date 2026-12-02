"""All user-facing texts (Russian). Keep one style: friendly, formal «вы», short.

Text style (checked by tests/test_text_style.py): no dashes, bullets, middle dots or arrows;
emoji only at the start of buttons and headings, max one per line.
Templates use str.format(); values are HTML-escaped by the caller.
"""

from typing import Final

# --- Bot profile (setMyDescription / setMyShortDescription / setMyCommands) ---

BOT_DESCRIPTION: Final = (
    "Салон красоты «{salon}», {city}.\n\n"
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
BTN_BACK: Final = "← Назад"  # the only arrow allowed in user-facing texts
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
    "Главное меню: /start\n"
    "Ваши записи: /my\n"
    "Эта подсказка: /help\n\n"
    "Всё остальное делается кнопками под сообщениями. "
    "Если что-то пошло не так, просто нажмите /start."
)

COMING_SOON: Final = "Скоро будет доступно"
MY_BOOKINGS_COMING_SOON: Final = "Раздел «Мои записи» скоро будет доступен."
UNKNOWN_MESSAGE: Final = "Пожалуйста, пользуйтесь кнопками. Открыть главное меню: /start"

# --- Services and prices ---

SERVICES_TITLE: Final = "💅 <b>Услуги и цены</b>"
SERVICES_CATEGORY: Final = "<b>{title}</b>"
SERVICES_ITEM: Final = "{name}\n{price}, {duration}\n<i>{description}</i>"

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

# --- Booking flow ---

BOOKING_TITLE: Final = "📅 <b>Запись</b>"
SUMMARY_SERVICE: Final = "Услуга: {name}"
SUMMARY_MASTER: Final = "Мастер: {name}"
SUMMARY_ANY_MASTER: Final = "любой свободный"
SUMMARY_DATE: Final = "Дата: {date}"
SUMMARY_TIME: Final = "Время: {time}"

STEP_CATEGORY: Final = "Выберите направление:"
STEP_SERVICE: Final = "Выберите услугу:"
STEP_MASTER: Final = "Выберите мастера:"
MASTER_LINE: Final = "{name}, {specialization}"
BTN_ANY_MASTER: Final = "Любой свободный мастер"
STEP_DATE: Final = "Выберите дату. Дни с отметкой ✕ недоступны."
DATE_UNAVAILABLE_MARK: Final = "✕"
DAY_OFF_ALERT: Final = "Это выходной день. Выберите другую дату."
DAY_FULL_ALERT: Final = "На этот день свободного времени нет. Выберите другую дату."
STEP_TIME: Final = "Выберите время:"
NO_TIMES: Final = "На этот день свободного времени не осталось. Выберите другую дату."

STEP_CONTACT: Final = "Записать на имя {name}, {phone}?"
BTN_YES: Final = "Да"
BTN_CHANGE_CONTACT: Final = "Изменить данные"
STEP_NAME: Final = "Как к вам обращаться? Напишите имя."
STEP_NAME_WITH_PROFILE: Final = "Как к вам обращаться? Напишите имя или нажмите кнопку ниже."
NAME_INVALID: Final = "Пожалуйста, напишите имя буквами, от 2 до 50 символов."
STEP_PHONE: Final = (
    "Укажите номер телефона: нажмите кнопку «Отправить номер» внизу экрана "
    "или напишите номер, например +7 999 123-45-67."
)
PHONE_PROMPT: Final = "Отправить номер можно кнопкой ниже."
BTN_SEND_PHONE: Final = "📱 Отправить номер"
PHONE_PLACEHOLDER: Final = "+7 999 123-45-67"
PHONE_INVALID: Final = (
    "Не получилось распознать номер. Нужен номер, который начинается с +7 или 8, "
    "например +7 999 123-45-67."
)
KEYBOARD_CLEANUP: Final = "…"

STEP_CONFIRM: Final = "Проверьте, пожалуйста, данные записи:"
BOOKING_CARD: Final = (
    "Услуга: {service}\n"
    "Мастер: {master}\n"
    "Дата: {date}\n"
    "Время: {time}\n"
    "Цена: {price}\n"
    "Адрес: {address}\n"
    "На имя: {name}, {phone}"
)
BTN_CONFIRM: Final = "✅ Подтвердить"
BTN_EDIT: Final = "✏️ Изменить"

BOOKING_CREATED: Final = (
    "✅ <b>Запись создана</b>\n\n"
    "{card}\n\n"
    "Администратор скоро подтвердит запись, и мы пришлём вам сообщение."
)
BTN_TO_MENU: Final = "🏠 Главное меню"

SLOT_TAKEN: Final = "Извините, это время только что заняли. Вот ближайшее свободное:"
SLOT_TAKEN_NONE: Final = (
    "Извините, это время только что заняли, а свободных окон рядом нет. "
    "Пожалуйста, выберите другую дату."
)
BTN_OTHER_DATE: Final = "📅 Выбрать другую дату"
ALT_SLOT_BUTTON: Final = "{date}, {time}"

FLOW_CANCELLED: Final = "Запись отменена"
STALE_BUTTON: Final = "Эта кнопка больше не активна. Откройте меню: /start"

# --- Admin notifications ---

ADMIN_NEW_BOOKING: Final = (
    "🆕 <b>Новая запись №{id}</b>\n\n"
    "Клиент: {client}\n"
    "Телефон: {phone}\n"
    "Услуга: {service}\n"
    "Мастер: {master}\n"
    "Дата: {date}\n"
    "Время: с {start} до {end}\n"
    "Цена: {price}"
)
ADMIN_CONFIRMED_LINE: Final = "✅ Подтверждено ({admin}, {time})"
ADMIN_REJECTED_LINE: Final = "❌ Отклонено ({admin}, {time})"
BTN_ADMIN_CONFIRM: Final = "✅ Подтвердить"
BTN_ADMIN_REJECT: Final = "❌ Отклонить"
ADMIN_NO_ACCESS: Final = "Нет доступа"
ADMIN_ALREADY_DECIDED: Final = "Эта запись уже обработана"
ADMIN_DONE_CONFIRMED: Final = "Запись подтверждена"
ADMIN_DONE_REJECTED: Final = "Запись отклонена"
ADMIN_NAME_FALLBACK: Final = "администратор"

# --- Client notifications ---

CLIENT_BOOKING_SUMMARY: Final = "{service}, мастер {master}\n{date}, {time}"
CLIENT_CONFIRMED: Final = (
    "✅ <b>Запись подтверждена</b>\n\n"
    "{summary}\n\n"
    "Ждём вас по адресу: {address}"
)
CLIENT_REJECTED: Final = (
    "<b>К сожалению, администратор не смог подтвердить запись</b>\n\n"
    "{summary}\n\n"
    "Пожалуйста, выберите другое время."
)

# --- Admin ---

CHAT_ID: Final = "ID этого чата: <code>{chat_id}</code>"

# --- Google Sheets (seen by the salon owner) ---

SHEET_BOOKINGS: Final = "Записи"
SHEET_SUMMARY: Final = "Сводка"
SHEET_COLUMNS: Final = (
    "№",
    "Создана",
    "Клиент",
    "Телефон",
    "Услуга",
    "Мастер",
    "Дата",
    "Время",
    "Цена",
    "Статус",
    "Оценка",
    "Комментарий",
)
# Keys are BookingStatus values.
SHEET_STATUSES: Final = {
    "new": "Новая",
    "confirmed": "Подтверждена",
    "rejected": "Отклонена",
    "cancelled": "Отменена",
    "no_show": "Неявка",
    "attended": "Визит состоялся",
}

SHEET_SUMMARY_TITLE: Final = "Сводка по записям"
SHEET_SUMMARY_NOTE: Final = (
    "Считается автоматически по листу «Записи», по дате визита. "
    "Учитываются записи «Новая», «Подтверждена» и «Визит состоялся». "
    "Выручка считается по ценам услуг, для услуг «от» по минимальной цене."
)
SHEET_SUMMARY_PERIOD_HEADER: Final = "Период"
SHEET_SUMMARY_DATES_HEADER: Final = "Даты"
SHEET_SUMMARY_BOOKINGS_HEADER: Final = "Записей"
SHEET_SUMMARY_REVENUE_HEADER: Final = "Выручка"
SHEET_SUMMARY_TODAY: Final = "Сегодня"
SHEET_SUMMARY_NEXT_7_DAYS: Final = "Ближайшие 7 дней"
SHEET_SUMMARY_MONTH: Final = "Этот месяц"
SHEET_SUMMARY_PERIOD: Final = "с {start} по {end}"
SHEET_SUMMARY_MASTERS_TITLE: Final = "По мастерам, ближайшие 7 дней"
SHEET_SUMMARY_MASTER: Final = "Мастер"

# --- Errors ---

ERROR_GENERIC: Final = "Что-то пошло не так, попробуйте ещё раз."

# --- Formatting vocabulary ---

PRICE_FROM: Final = "от"
TIME_RANGE: Final = "с {start} до {end}"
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
