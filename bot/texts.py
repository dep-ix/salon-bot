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
BOT_DESCRIPTION_DEMO: Final = (
    "Это демо-версия бота для салона красоты. Клиенты записываются сами, администратор "
    "подтверждает запись одной кнопкой, бот напоминает о визите и собирает отзывы, "
    "а все записи сразу попадают в Google Таблицу.\n\n"
    "Такой бот настраивается под ваш салон за 3 дня."
)
BOT_SHORT_DESCRIPTION: Final = "Онлайн-запись в салон красоты «{salon}» за 30 секунд."
BOT_SHORT_DESCRIPTION_DEMO: Final = "Демо-версия: такой бот можно настроить для вашего салона."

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

# /start: the banner caption (or the first part of the text when there is no banner).
GREETING: Final = (
    "Здравствуйте, {name}!\n\n"
    "Я бот салона красоты «{salon}». Помогу записаться к мастеру, "
    "покажу услуги и цены, напомню о визите."
)
GREETING_NAME_FALLBACK: Final = "гость"

MAIN_MENU: Final = "🏠 <b>Главное меню</b>\n\nВыберите, что вас интересует:"
MAIN_MENU_PROMPT: Final = "Выберите, что вас интересует:"
MAIN_MENU_DEMO_HINT: Final = (
    "<i>Это демо-версия. Запишитесь на любую услугу, а потом откройте раздел "
    "«Как это видит администратор».</i>"
)
BTN_DEMO_ADMIN: Final = "👀 Как это видит администратор"
BTN_MAP: Final = "🗺 Открыть на карте"

HELP: Final = (
    "<b>Как пользоваться ботом</b>\n\n"
    "Главное меню: /start\n"
    "Ваши записи: /my\n"
    "Эта подсказка: /help\n\n"
    "Всё остальное делается кнопками под сообщениями. "
    "Если что-то пошло не так, просто нажмите /start."
)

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
    "или напишите номер, например +7 999 000-45-67."
)
PHONE_PROMPT: Final = "Отправить номер можно кнопкой ниже."
BTN_SEND_PHONE: Final = "📱 Отправить номер"
PHONE_PLACEHOLDER: Final = "+7 999 000-45-67"
PHONE_INVALID: Final = (
    "Не получилось распознать номер. Нужен номер, который начинается с +7 или 8, "
    "например +7 999 000-45-67."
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
    "📝 <b>Запись создана</b>\n\n"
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
    "<b>{date}, с {start} до {end}</b>\n"
    "{service}, мастер {master}\n"
    "Цена: {price}\n\n"
    "Клиент: {client}, {phone}"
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

# --- «Мои записи» (stage 3) ---

MY_TITLE: Final = "🗂 <b>Мои записи</b>"
MY_LIST_HINT: Final = "Выберите запись, чтобы перенести или отменить её."
MY_EMPTY: Final = "У вас пока нет предстоящих записей."
MY_BOOKING_BUTTON: Final = "{date}, {time}, {service}"
MY_CARD_TITLE: Final = "🗂 <b>Запись №{id}</b>"
MY_STATUS_LINE: Final = "Статус: {status}"
MY_STATUS_NEW: Final = "ждёт подтверждения администратора"
MY_STATUS_CONFIRMED: Final = "подтверждена"
MY_TOO_LATE: Final = (
    "Перенести или отменить запись в боте можно не позже чем за {hours} до визита. "
    "Пожалуйста, позвоните нам: {phone}"
)
MY_NOT_FOUND: Final = "Эта запись уже неактуальна."
BTN_MOVE: Final = "🔁 Перенести"
BTN_CANCEL_BOOKING: Final = "❌ Отменить"
BTN_MY_BOOKINGS_LIST: Final = "🗂 Мои записи"

MOVE_TITLE: Final = "🔁 <b>Перенос записи №{id}</b>"
MOVE_CURRENT: Final = "Сейчас: {date}, {time}"
MOVE_STEP_DATE: Final = "Выберите новую дату. Дни с отметкой ✕ недоступны."
MOVE_STEP_TIME: Final = "Выберите новое время:"
MOVE_NO_TIMES: Final = "На этот день свободного времени нет. Выберите другую дату."
MOVE_CONFIRM: Final = "Перенести запись?"
MOVE_WAS: Final = "Было: {date}, {time}"
MOVE_WILL_BE: Final = "Станет: {date}, {time}"
MOVE_NOW: Final = "Стало: {date}, {time}"
BTN_MOVE_CONFIRM: Final = "✅ Перенести"
MOVE_DONE_TITLE: Final = "🔁 <b>Запись перенесена</b>"
MOVE_DONE_NOTE: Final = "Администратор подтвердит новое время, и мы пришлём вам сообщение."
MOVE_SLOT_TAKEN: Final = "Это время только что заняли. Выберите другое."

CANCEL_CONFIRM: Final = "Отменить запись?"
BTN_CANCEL_CONFIRM: Final = "Да, отменить"
CANCEL_DONE_TITLE: Final = "<b>Запись отменена</b>"
CANCEL_DONE_NOTE: Final = "Если захотите записаться снова, нажмите кнопку ниже."

BOOKING_SUMMARY_LINE: Final = "{service}, мастер {master}"
BOOKING_PRICE: Final = "Цена: {price}"
BOOKING_ADDRESS: Final = "Адрес: {address}"
CLIENT_WHEN: Final = "{date}, {time}"

# --- Reminders (stage 3) ---

REMINDER_TITLE: Final = "🔔 <b>Напоминаем о записи</b>"
REMINDER_WHEN: Final = "{day} в {time}"
REMINDER_TODAY: Final = "Сегодня"
REMINDER_TOMORROW: Final = "Завтра"
REMINDER_ADDRESS: Final = "Адрес: {address}"
REMINDER_CALL_US: Final = "Если планы изменились, позвоните нам: {phone}"
BTN_WILL_COME: Final = "👍 Приду"  # 👍 = «клиент придёт» everywhere
REMINDER_THANKS: Final = "Спасибо, ждём вас."
WILL_COME_DONE: Final = "Спасибо, ждём вас"

# --- Admin group notes (stage 3) ---

ADMIN_MOVED_BOOKING: Final = (
    "🔁 <b>Перенос записи №{id}</b>\n\n"
    "<b>Стало: {date}, с {start} до {end}</b>\n"
    "Было: {old_date}, {old_time}\n"
    "{service}, мастер {master}\n"
    "Цена: {price}\n\n"
    "Клиент: {client}, {phone}"
)
ADMIN_MOVED_LINE: Final = "🔁 Клиент перенёс запись, новая карточка ниже"
ADMIN_CANCELLED_LINE: Final = "❌ Клиент отменил запись"
ADMIN_SALON_CANCELLED_LINE: Final = "❌ Отменено салоном ({admin}, {time})"
ADMIN_CLIENT_CANCELLED: Final = "❌ <b>Клиент отменил запись №{id}</b>"
ADMIN_WILL_COME: Final = "👍 <b>Клиент придёт, запись №{id}</b>"
ADMIN_NOTE_BODY: Final = "<b>{date}, {time}</b>\n{service}, мастер {master}\nКлиент: {client}, {phone}"

CLIENT_SALON_CANCELLED: Final = (
    "<b>К сожалению, мастер не сможет вас принять</b>\n\n"
    "{summary}\n\n"
    "Запись отменена. Пожалуйста, выберите другое время, приносим извинения."
)

# --- Admin panel (stage 3) ---

ADMIN_PANEL: Final = "⚙️ <b>Панель администратора</b>\n\nВыберите раздел:"
BTN_SCHEDULE: Final = "📋 Расписание"
BTN_BLOCK_TIME: Final = "🔒 Закрыть время"  # 🔒 closed time, 🚫 only for a no-show
COMMAND_ADMIN_ONLY: Final = "Эта команда доступна только администраторам."

SCHEDULE_TITLE: Final = "📋 <b>Расписание</b>"
SCHEDULE_PICK: Final = "Выберите день:"
BTN_YESTERDAY: Final = "Вчера"
BTN_TODAY: Final = "Сегодня"
BTN_TOMORROW: Final = "Завтра"
BTN_OTHER_DAY: Final = "📅 Другой день"
SCHEDULE_DAY_TITLE: Final = "📋 <b>Расписание: {date}</b>"
SCHEDULE_MASTER: Final = "<b>{name}</b>"
SCHEDULE_BOOKING: Final = "{time} {client}, {service} ({status})"
SCHEDULE_WILL_COME_MARK: Final = "👍"
SCHEDULE_BLOCK: Final = "закрыто с {start} до {end}"
SCHEDULE_BLOCK_DAY: Final = "весь день закрыт"
SCHEDULE_DAY_OFF: Final = "выходной"
SCHEDULE_FREE: Final = "записей нет"
SCHEDULE_LEGEND: Final = "👍 клиент нажал «Приду» в напоминании."
SCHEDULE_MARK_HINT: Final = "Чтобы отметить, пришёл ли клиент, нажмите на запись ниже."
SCHEDULE_STATUSES: Final = {
    "new": "ждёт подтверждения",
    "confirmed": "подтверждена",
    "attended": "визит состоялся",
    "no_show": "неявка",
}
OUTCOME_BUTTON: Final = "{mark} {time} {client}"
OUTCOME_MARK_NONE: Final = "❔"
OUTCOME_MARK_ATTENDED: Final = "✅"
OUTCOME_MARK_NO_SHOW: Final = "🚫"
OUTCOME_TITLE: Final = "📋 <b>Запись №{id}</b>"
OUTCOME_WHEN: Final = "<b>{date}, {time}</b>"
CLIENT_LINE: Final = "Клиент: {client}, {phone}"
OUTCOME_QUESTION: Final = "Клиент пришёл?"
BTN_ATTENDED: Final = "✅ Пришёл"
BTN_NO_SHOW: Final = "🚫 Не пришёл"
OUTCOME_SAVED_ATTENDED: Final = "Отмечено: визит состоялся"
OUTCOME_SAVED_NO_SHOW: Final = "Отмечено: неявка"
OUTCOME_NOT_YET: Final = "Отметить визит можно после его начала."

BLOCK_TITLE: Final = "🔒 <b>Закрыть время</b>"
BLOCK_INTRO: Final = (
    "В закрытое время мастера нельзя выбрать при записи. "
    "Чтобы снова открыть время, нажмите на него в списке кнопок ниже."
)
BLOCK_LIST_TITLE: Final = "Уже закрыто:"
BLOCK_LIST_EMPTY: Final = "Сейчас закрытого времени нет."
BLOCK_LIST_LINE: Final = "{master}: {period}"
BLOCK_PICK_MASTER: Final = "Выберите мастера:"
BTN_REOPEN: Final = "🔓 {master}, {period}"
BLOCK_REOPENED: Final = "Время снова открыто"
BLOCK_MASTER_LINE: Final = "Мастер: {name}"
BLOCK_DATE_LINE: Final = "Дата: {date}"
BLOCK_HOURS_LINE: Final = "Рабочее время: {hours}"
BLOCK_TIME_LINE: Final = "Время: {time}"
BLOCK_WHOLE_DAY: Final = "весь день"
BLOCK_PICK_DATE: Final = "Выберите дату. Дни с отметкой ✕ у мастера выходные."
BLOCK_DAY_OFF_ALERT: Final = "У мастера в этот день выходной."
BLOCK_PICK_KIND: Final = "Закрыть весь день или часть дня?"
BTN_WHOLE_DAY: Final = "Весь день"
BTN_PART_OF_DAY: Final = "Часть дня"
BLOCK_PICK_START: Final = "С какого времени закрыть?"
BLOCK_PICK_END: Final = "До какого времени закрыть?"
BLOCK_FROM: Final = "с {start}"
BLOCK_CONFIRM: Final = "Закрыть это время?"
BLOCK_HAS_BOOKINGS: Final = "В это время есть записи:"
BLOCK_BOOKING_LINE: Final = "{time} {client}, {service} ({status})"
BLOCK_BOOKINGS_STAY: Final = "Записи останутся в силе. Отменить их можно будет на следующем шаге."
BTN_BLOCK_CONFIRM: Final = "🔒 Закрыть время"
BLOCK_SAVED: Final = "Время закрыто"
BLOCK_SAVED_TITLE: Final = "🔒 <b>Время закрыто</b>"
BLOCK_STILL_BOOKED: Final = "Эти записи остались в силе:"
BLOCK_ASK_CANCEL: Final = "Отменить их и написать клиентам?"
BTN_CANCEL_AND_NOTIFY: Final = "❌ Да, отменить записи"
BTN_KEEP_BOOKINGS: Final = "Оставить записи"
BLOCK_CANCELLED: Final = "Отменено: {count}. Клиенты получили сообщение."
BLOCK_NOTHING_TO_CANCEL: Final = "Отменять уже нечего."
BLOCK_NOT_FOUND: Final = "Это закрытое время уже удалено."

# --- Reviews (stage 4) ---

REVIEW_REQUEST: Final = (
    "💜 <b>Как всё прошло?</b>\n\n"
    "{summary}, {date}.\n"
    "Оцените, пожалуйста, визит, это займёт пару секунд."
)
BTN_RATING: Final = "⭐ {rating}"
REVIEW_YOUR_RATING: Final = "Ваша оценка: {rating} из 5"
REVIEW_THANKS_HIGH: Final = (
    "💜 <b>Спасибо за оценку</b>\n\n"
    "{rating}\n\n"
    "Нам очень приятно. Если найдётся минутка, оставьте, пожалуйста, отзыв на Яндекс Картах: "
    "так другим будет проще найти хорошего мастера."
)
REVIEW_ASK_COMMENT: Final = (
    "<b>Спасибо за честную оценку</b>\n\n"
    "{rating}\n\n"
    "Нам жаль, что визит вас расстроил. Расскажите, пожалуйста, что пошло не так: "
    "напишите ответ одним сообщением. Его прочитает администратор салона."
)
BTN_SKIP: Final = "Пропустить"
REVIEW_COMMENT_THANKS: Final = (
    "<b>Спасибо, что рассказали</b>\n\n"
    "{rating}\n\n"
    "Администратор салона уже получил ваш отзыв. Мы обязательно разберёмся."
)
REVIEW_SKIPPED: Final = (
    "<b>Спасибо за оценку</b>\n\n"
    "{rating}\n\n"
    "Если захотите что-то рассказать, позвоните нам: {phone}"
)
REVIEW_COMMENT_TEXT_ONLY: Final = "Напишите, пожалуйста, ответ обычным текстом."
REVIEW_ALREADY_RATED: Final = "Вы уже оценили этот визит, спасибо."
REVIEW_NOT_FOUND: Final = "Эта запись уже неактуальна."
REVIEW_SAVED: Final = "Спасибо за оценку"

ADMIN_LOW_RATING: Final = "⚠️ <b>Низкая оценка: {rating} из 5, запись №{id}</b>"
ADMIN_LOW_RATING_WAITING: Final = "Комментарий: ждём ответа клиента"
ADMIN_LOW_RATING_COMMENT: Final = "Комментарий: {comment}"
ADMIN_LOW_RATING_NO_COMMENT: Final = "Комментарий: клиент не стал писать"
ADMIN_LOW_RATING_HINT: Final = "Свяжитесь с клиентом, пока он не оставил публичный отзыв."

# --- Demo mode (stage 4) ---

DEMO_PANEL: Final = (
    "👀 <b>Как это видит администратор</b>\n\n"
    "Так выглядит панель администратора салона: расписание мастеров и статистика. "
    "Новые записи приходят в чат администраторов с кнопками «Подтвердить» и «Отклонить», "
    "а клиент сразу получает ответ.\n\n"
    "В демо-версии видны ваши записи и примеры записей. Данные других гостей скрыты."
)
DEMO_HIDDEN_CLIENT: Final = "Гость"
DEMO_HIDDEN_LEGEND: Final = "Записи других гостей демо-версии показаны без имён."
DEMO_CARD_HEADER: Final = "👀 <i>Так эту запись видит администратор салона</i>"
DEMO_CARD_HINT: Final = (
    "<i>В демо-версии вы можете сами подтвердить или отклонить её, "
    "а также посмотреть, как выглядят напоминание и запрос отзыва.</i>"
)
BTN_DEMO_SHOW_REMINDER: Final = "🔔 Показать напоминание"
BTN_DEMO_SHOW_REVIEW: Final = "⭐ Показать запрос отзыва"
DEMO_SHOW_SENT: Final = "Сообщение пришло ниже"
DEMO_SHOW_ONLY_OWN: Final = "Эта кнопка работает только для вашей записи."
DEMO_SHOW_NOT_ACTIVE: Final = "Эта запись отменена, сообщение не отправлено."
DEMO_SHOW_WAIT: Final = "Подождите несколько секунд и нажмите снова."
DEMO_SHOW_FAILED: Final = "Не получилось отправить сообщение, попробуйте ещё раз."
DEMO_ALERT_HEADER: Final = "👀 <i>Так эту оценку видит администратор салона</i>"
DEMO_DECIDER_NAME: Final = "гость демо-версии"
DEMO_ONLY_OWN: Final = "В демо-версии можно подтвердить только свою запись."
DEMO_MODE_OFF: Final = "Демо-версия сейчас выключена."
DEMO_COMMAND_MODE_OFF: Final = "Команда работает только в демо-режиме, а он выключен в .env (DEMO_MODE)."

# --- «📊 Статистика» (stage 4) ---

BTN_STATS: Final = "📊 Статистика"
STATS_TITLE: Final = "📊 <b>Статистика за {days}</b>"
STATS_DATES: Final = "с {start} по {end}"
STATS_BOOKINGS: Final = "Записей: {count}"
STATS_REVENUE: Final = "Выручка: {amount}"
STATS_TOP_SERVICE: Final = "Популярная услуга: {name}"
STATS_NO_TOP_SERVICE: Final = "Популярная услуга: пока нет записей"
STATS_CANCELLED: Final = "Отмены: {percent}% ({part} из {whole})"
STATS_NO_SHOWS: Final = "Неявки: {percent}% ({part} из {whole})"
STATS_NO_CANCELLED: Final = "Отмены: записей пока нет"
STATS_NO_NO_SHOWS: Final = "Неявки: визитов пока нет"
STATS_RATING: Final = "Средняя оценка: {average} из 5 ({count} {word})"
STATS_NO_RATING: Final = "Средняя оценка: оценок пока нет"
STATS_LOAD_TITLE: Final = "<b>Загрузка мастеров</b>"
STATS_LOAD_LINE: Final = "{name}: {percent}%"
STATS_LOAD_TOTAL: Final = "Все мастера: {percent}%"
STATS_UPCOMING_TITLE: Final = "<b>Ближайшие 7 дней</b>"
STATS_UPCOMING: Final = "Записей: {count}, выручка {amount}"
STATS_NOTE: Final = (
    "<i>Записи и выручка считаются так же, как в листе «Сводка»: "
    "новые, подтверждённые и состоявшиеся визиты по дате визита.</i>"
)
BTN_STATS_PERIOD: Final = "📊 За {days}"
DAYS_FORMS: Final = ("день", "дня", "дней")
RATINGS_FORMS: Final = ("оценка", "оценки", "оценок")

# --- /demo_remind, /demo_review, /demo_reset (admins only) ---

DEMO_REMIND_USAGE: Final = "Напишите номер записи, например: /demo_remind 12 или /demo_remind 12 {second}"
DEMO_REMIND_NOT_FOUND: Final = "Запись №{id} не найдена."
DEMO_REMIND_SENT: Final = "Напоминание по записи №{id} отправлено клиенту."
DEMO_REMIND_SENT_TO_YOU: Final = (
    "Запись №{id} из демо-данных, поэтому напоминание отправлено вам."
)
DEMO_REMIND_FAILED: Final = "Не получилось отправить напоминание по записи №{id}. Подробности в логе."

DEMO_REVIEW_USAGE: Final = "Напишите номер записи, например: /demo_review 12"
DEMO_REVIEW_SENT: Final = "Запрос оценки по записи №{id} отправлен клиенту."
DEMO_REVIEW_SENT_TO_YOU: Final = (
    "Запись №{id} из демо-данных, поэтому запрос оценки отправлен вам."
)
DEMO_REVIEW_NOT_ALLOWED: Final = "Запись №{id} отменена или отклонена, её нельзя оценить."
DEMO_REVIEW_FAILED: Final = "Не получилось отправить запрос оценки по записи №{id}. Подробности в логе."

DEMO_RESET_ASK: Final = (
    "🔄 <b>Заполнить бота демо-данными?</b>\n\n"
    "Все записи, клиенты и закрытое время будут удалены, вместо них появятся "
    "вымышленные записи на {past} назад и {ahead} вперёд. "
    "Таблица Google будет переписана. Отменить это нельзя."
)
BTN_DEMO_RESET_CONFIRM: Final = "Да, очистить и заполнить"
DEMO_RESET_RUNNING: Final = "Заполняю демо-данными, это займёт несколько секунд."
DEMO_RESET_DONE: Final = (
    "🔄 <b>Демо-данные готовы</b>\n\n"
    "Записей: {bookings}, клиентов: {clients}.\n"
    "{sheet}"
)
DEMO_RESET_SHEET_OK: Final = "Таблица Google обновлена."
DEMO_RESET_SHEET_FAILED: Final = (
    "Таблицу Google обновить не получилось, подробности в логе. Повторите /demo_reset."
)
DEMO_RESET_SHEET_OFF: Final = "Таблица Google не подключена."
DEMO_RESET_CANCELLED: Final = "Хорошо, данные не тронуты."

HOURS_FORMS: Final = ("час", "часа", "часов")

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
SHEET_SUMMARY_LAST_7_DAYS: Final = "Последние 7 дней"
SHEET_SUMMARY_LAST_30_DAYS: Final = "Последние 30 дней"
SHEET_SUMMARY_PERIOD: Final = "с {start} по {end}"
SHEET_SUMMARY_MASTERS_TITLE: Final = "По мастерам, ближайшие 7 дней"
SHEET_SUMMARY_MASTER: Final = "Мастер"
SHEET_SUMMARY_DAILY_TITLE: Final = "Записи по дням"
SHEET_SUMMARY_DAY_HEADER: Final = "День"
SHEET_SUMMARY_DAY: Final = "{weekday} {date}"
SHEET_SUMMARY_CHART_TITLE: Final = "Записи по дням, ближайшие 14 дней"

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
