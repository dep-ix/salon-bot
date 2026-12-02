"""Renders booking steps into the single flow message (the chat stays clean)."""

from __future__ import annotations

from typing import Any

from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, Message, ReplyKeyboardRemove, User

from bot import texts
from bot.config import AppConfig
from bot.keyboards import booking as kb
from bot.keyboards.booking import Step
from bot.keyboards.main_menu import main_menu_keyboard
from bot.services.booking import BookingService
from bot.services.draft import Draft, Key, load_draft
from bot.utils.contacts import normalize_name
from bot.utils.screens import delete_quietly, edit_screen
from bot.views import booking as views
from bot.views.info import menu_text


class BookingFlow(StatesGroup):
    category = State()
    service = State()
    master = State()
    date = State()
    time = State()
    contact = State()
    name = State()
    phone = State()
    confirm = State()
    taken = State()


STEP_STATES: dict[Step, State] = {
    Step.CATEGORY: BookingFlow.category,
    Step.SERVICE: BookingFlow.service,
    Step.MASTER: BookingFlow.master,
    Step.DATE: BookingFlow.date,
    Step.TIME: BookingFlow.time,
    Step.CONTACT: BookingFlow.contact,
    Step.NAME: BookingFlow.name,
    Step.PHONE: BookingFlow.phone,
    Step.CONFIRM: BookingFlow.confirm,
    Step.SLOT_TAKEN: BookingFlow.taken,
}

Screen = tuple[str, InlineKeyboardMarkup]


class FlowScreen:
    def __init__(
        self,
        bot: Bot,
        state: FSMContext,
        config: AppConfig,
        booking_service: BookingService,
        user: User,
    ) -> None:
        self.bot = bot
        self.state = state
        self.config = config
        self.booking = booking_service
        self.user = user

    async def start(self, message: Message) -> None:
        """Starts a new flow inside `message` (keeps a known name/phone pair)."""
        data = await self.state.get_data()
        await self._close_phone_prompt(data)
        kept: dict[str, Any] = {key: data[key] for key in (Key.NAME, Key.PHONE) if data.get(key)}
        await self.state.set_data(
            {
                Key.FLOW_CHAT: message.chat.id,
                Key.FLOW_MESSAGE: message.message_id,
                Key.FLOW_IS_PHOTO: bool(message.photo),
                **kept,
            }
        )
        await self.show(Step.CATEGORY)

    async def show(self, step: Step, *, error: bool = False) -> None:
        data = await self.state.get_data()
        if step is not Step.PHONE:
            await self._close_phone_prompt(data)
        draft = load_draft(data, self.config)
        step = self._fallback_if_incomplete(step, draft)
        if step is Step.CONTACT and not draft.has_contact:
            draft = await self._load_saved_contact(draft, data)
            if not draft.has_contact:
                step = Step.NAME

        text, markup = await self._render(step, draft, error=error)
        await self._edit(data, text, markup)
        await self.state.set_state(STEP_STATES[step])
        if step is Step.PHONE:
            await self._open_phone_prompt()

    async def finish(self, text: str, markup: InlineKeyboardMarkup) -> None:
        """Shows the final screen and ends the flow (the name/phone pair is kept)."""
        data = await self.state.get_data()
        await self._close_phone_prompt(data)
        await self._edit(data, text, markup)
        await self.state.set_state(None)
        await self.state.set_data({k: data[k] for k in (Key.NAME, Key.PHONE) if data.get(k)})

    async def cancel(self, *, demo: bool) -> None:
        """Back to the main menu (`demo`: the menu has the demo button)."""
        await self.finish(menu_text(demo=demo), main_menu_keyboard(demo=demo))

    # --- rendering ---

    @staticmethod
    def _fallback_if_incomplete(step: Step, draft: Draft) -> Step:
        """Stale or broken data (e.g. after a config edit) restarts from the first step."""
        needs: dict[Step, tuple[object, ...]] = {
            Step.SERVICE: (draft.category,),
            Step.MASTER: (draft.service,),
            Step.DATE: (draft.service, draft.master_chosen or None),
            Step.TIME: (draft.service, draft.day),
            Step.CONTACT: (draft.service, draft.day, draft.start),
            Step.NAME: (draft.service, draft.day, draft.start),
            Step.PHONE: (draft.service, draft.day, draft.start),
            Step.CONFIRM: (draft.service, draft.day, draft.start, draft.name, draft.phone),
            Step.SLOT_TAKEN: (draft.service, draft.day, draft.start),
        }
        return Step.CATEGORY if any(v is None for v in needs.get(step, ())) else step

    async def _render(self, step: Step, draft: Draft, *, error: bool) -> Screen:
        config = self.config
        match step:
            case Step.CATEGORY:
                categories = [c for c in config.categories if config.services_in(c.id)]
                return views.category_text(draft, config), kb.categories_keyboard(categories)
            case Step.SERVICE:
                assert draft.category is not None
                services = config.services_in(draft.category.id)
                return views.service_text(draft, config, services), kb.services_keyboard(services)
            case Step.MASTER:
                assert draft.service is not None
                masters = config.masters_for(draft.service.id)
                return views.master_text(draft, config, masters), kb.masters_keyboard(masters)
            case Step.DATE:
                assert draft.service is not None
                days = await self.booking.days(draft.service.id, draft.master_id)
                return views.date_text(draft, config), kb.dates_keyboard(days)
            case Step.TIME:
                assert draft.service is not None and draft.day is not None
                starts = await self.booking.times(draft.service.id, draft.master_id, draft.day)
                text = views.time_text(draft, config, has_times=bool(starts))
                return text, kb.times_keyboard(starts)
            case Step.CONTACT:
                return views.contact_text(draft, config), kb.contact_keyboard()
            case Step.NAME:
                profile_name = normalize_name(self.user.first_name)
                back_to = Step.CONTACT if draft.has_contact else Step.TIME
                text = views.name_text(
                    draft, config, has_profile_name=profile_name is not None, error=error
                )
                return text, kb.name_keyboard(profile_name, back_to)
            case Step.PHONE:
                return views.phone_text(draft, config, error=error), kb.phone_keyboard()
            case Step.CONFIRM:
                return views.confirm_text(draft, config), kb.confirm_keyboard()
            case Step.SLOT_TAKEN:
                return await self._render_slot_taken(draft)
            case Step.MENU:
                raise ValueError("Step.MENU is not a flow screen; use cancel()")

    async def _render_slot_taken(self, draft: Draft) -> Screen:
        assert draft.service is not None
        target = draft.starts_at(self.config)
        assert target is not None
        alternatives = await self.booking.nearest(draft.service.id, draft.master_id, target)
        text = views.slot_taken_text(draft, self.config, has_alternatives=bool(alternatives))
        return text, kb.slot_taken_keyboard(alternatives)

    async def _load_saved_contact(self, draft: Draft, data: dict[str, Any]) -> Draft:
        saved = await self.booking.saved_contact(self.user.id)
        if saved is None:
            return draft
        await self.state.update_data({Key.NAME: saved.name, Key.PHONE: saved.phone})
        return load_draft({**data, Key.NAME: saved.name, Key.PHONE: saved.phone}, self.config)

    async def _edit(self, data: dict[str, Any], text: str, markup: InlineKeyboardMarkup) -> None:
        await edit_screen(
            self.bot,
            data[Key.FLOW_CHAT],
            data[Key.FLOW_MESSAGE],
            is_photo=data.get(Key.FLOW_IS_PHOTO, False),
            text=text,
            markup=markup,
        )

    # --- phone step helper message ---

    async def _open_phone_prompt(self) -> None:
        data = await self.state.get_data()
        if data.get(Key.PHONE_PROMPT):
            return
        prompt = await self.bot.send_message(
            data[Key.FLOW_CHAT], texts.PHONE_PROMPT, reply_markup=kb.phone_reply_keyboard()
        )
        await self.state.update_data({Key.PHONE_PROMPT: prompt.message_id})

    async def _close_phone_prompt(self, data: dict[str, Any]) -> None:
        await close_phone_prompt(self.bot, self.state, data)


async def close_phone_prompt(
    bot: Bot, state: FSMContext, data: dict[str, Any] | None = None
) -> None:
    """Deletes the phone helper message and hides the reply keyboard, if they are shown."""
    data = data if data is not None else await state.get_data()
    prompt_id = data.get(Key.PHONE_PROMPT)
    if not prompt_id:
        return
    chat_id = data[Key.FLOW_CHAT]
    await delete_quietly(bot, chat_id, prompt_id)
    # A reply keyboard is only hidden by a message with ReplyKeyboardRemove.
    cleanup = await bot.send_message(
        chat_id, texts.KEYBOARD_CLEANUP, reply_markup=ReplyKeyboardRemove()
    )
    await delete_quietly(bot, chat_id, cleanup.message_id)
    await state.update_data({Key.PHONE_PROMPT: None})
    data[Key.PHONE_PROMPT] = None
