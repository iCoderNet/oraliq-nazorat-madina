"""Telegram agenti (aiogram 3, long polling).

* Bot guruhga qo'shiladi; barcha xabarlarni ko'rishi uchun @BotFather'da privacy mode o'chiriladi
  (/setprivacy -> Disable) yoki bot guruh admini qilinadi.
* Long polling: ommaviy HTTPS manzil kerak emas, universitet serveri/noutbukda ham ishlaydi.
"""
from __future__ import annotations

import asyncio
import html
import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatType, ParseMode
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from .dates import human
from .models import TaskStatus
from .oauth import OAuthManager, parse_redirect
from .text_utils import split_message
from .workflow import Reply, Workflow

log = logging.getLogger(__name__)


def keyboard(buttons):
    if not buttons:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d) for t, d in row] for row in buttons])


class TelegramNotifier:
    def __init__(self, bot: Bot):
        self.bot = bot

    async def send(self, chat_id: int, text: str, buttons=None, reply_to: int | None = None) -> None:
        parts = split_message(text)
        for i, part in enumerate(parts):
            try:
                await self.bot.send_message(
                    chat_id, part, reply_markup=keyboard(buttons) if i == len(parts) - 1 else None,
                    reply_to_message_id=reply_to if i == 0 else None)
            except Exception:  # noqa: BLE001 - foydalanuvchi botni bloklagan bo'lishi mumkin
                log.exception("Xabar yuborilmadi chat=%s", chat_id)


def build_router(wf: Workflow, allowed_chats: set[int], oauth: OAuthManager | None = None) -> Router:
    r = Router()
    groups = F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP})

    def chat_ok(chat_id: int) -> bool:
        return not allowed_chats or chat_id in allowed_chats

    async def answer(msg: Message, replies: list[Reply]) -> None:
        for rep in replies:
            for i, part in enumerate(split_message(rep.text)):
                await msg.reply(part, reply_markup=keyboard(rep.buttons) if i == 0 else None)

    # ---------- umumiy buyruqlar ----------
    @r.message(Command("myid"))
    async def myid(msg: Message):
        await msg.reply(f"Sizning ID: <code>{msg.from_user.id}</code>\nChat ID: <code>{msg.chat.id}</code>")

    @r.message(Command("start"), F.chat.type == ChatType.PRIVATE)
    async def start(msg: Message):
        emp = wf.db.employee_by_telegram(msg.from_user.id, msg.from_user.username)
        if emp:
            wf.db.link_telegram(emp.id, msg.from_user.id)
            await msg.answer(f"Salom, {html.escape(emp.full_name)}! Endi topshiriqlar va eslatmalar shu yerga keladi.\n"
                             "/connect - Google Calendar'ingizni ulash (topshiriqlar o'z taqvimingizga tushadi)\n"
                             "/tasks - mening topshiriqlarim")
        elif msg.from_user.id in wf.manager_ids:
            await msg.answer("Salom! Siz menejer sifatida ro'yxatdasiz.\n/connect - Google Calendar va Drive'ni ulash\n"
                             "/tasks, /report T-1, /weekly, /cancel T-1, /search so'z")
        else:
            await msg.answer("Siz xodimlar ro'yxatida topilmadingiz. Administratorga Telegram username'ingizni yuboring.")

    @r.message(Command("tasks"))
    async def tasks(msg: Message):
        uid = msg.from_user.id
        if uid in wf.manager_ids:
            rows = wf.db.tasks_by_status(TaskStatus.PENDING_CONFIRMATION, TaskStatus.NEEDS_CLARIFICATION,
                                         TaskStatus.SCHEDULED, TaskStatus.IN_PROGRESS, TaskStatus.REPORT_UPLOADED,
                                         TaskStatus.REWORK, TaskStatus.OVERDUE)
        else:
            emp = wf.db.employee_by_telegram(uid, msg.from_user.username)
            if not emp:
                return await msg.reply("Siz xodimlar ro'yxatida yo'qsiz.")
            rows = wf.db.q("""SELECT t.* FROM tasks t JOIN task_assignees a ON a.task_id=t.id
                              WHERE a.employee_id=? AND t.status NOT IN ('completed','cancelled') ORDER BY t.deadline""", (emp.id,))
        if not rows:
            return await msg.reply("Ochiq topshiriqlar yo'q.")
        from datetime import datetime
        lines = [f"• T-{t['id']} {html.escape(t['title'])} — {t['status']}"
                 + (f", {human(datetime.fromisoformat(t['deadline']))}" if t["deadline"] else "") for t in rows]
        await msg.reply("\n".join(lines))

    # ---------- Google hisobini ulash ----------
    def subject_of(msg: Message) -> tuple[str | None, str | None]:
        if msg.from_user.id in wf.manager_ids:
            return "manager", None
        emp = wf.db.employee_by_telegram(msg.from_user.id, msg.from_user.username)
        if emp:
            wf.db.link_telegram(emp.id, msg.from_user.id)
            return f"emp:{emp.id}", emp.google_email
        return None, None

    @r.message(Command("connect"), F.chat.type == ChatType.PRIVATE)
    async def connect(msg: Message):
        if not oauth or not oauth.configured:
            return await msg.reply("Google ulanishi hali sozlanmagan (administrator client_secret.json ni qo'yishi kerak).")
        subject, hint = subject_of(msg)
        if not subject:
            return await msg.reply("Siz xodimlar ro'yxatida topilmadingiz.")
        url = oauth.start(subject, msg.from_user.id, hint)
        what = ("taqvim va Drive (hisobot papkalari)" if subject == "manager" else "faqat taqvimga voqea qo'shish")
        text = (f"🔗 Google hisobingizni ulash uchun quyidagi tugmani bosing va ruxsat bering.\n"
                f"So'raladigan ruxsat: {what}.\n\n"
                "Ruxsatdan keyin sahifa ochilmasa, brauzerning manzil satridagi to'liq manzilni nusxalab shu yerga yuboring.\n"
                "Havola 15 daqiqa amal qiladi.")
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Google bilan ulash", url=url)]])
        await msg.answer(text, reply_markup=kb)

    @r.message(Command("disconnect"), F.chat.type == ChatType.PRIVATE)
    async def disconnect(msg: Message):
        subject, _ = subject_of(msg)
        if subject and oauth:
            oauth.store.delete(subject)
            wf.db.log("oauth", "disconnected", subject=subject)
        await msg.reply("Google hisobi uzildi. To'liq bekor qilish uchun myaccount.google.com/permissions sahifasida ham ilovani o'chiring.")

    @r.message(F.chat.type == ChatType.PRIVATE, F.text.contains("code=") & F.text.contains("state="))
    async def pasted_redirect(msg: Message):
        if not oauth:
            return
        parsed = parse_redirect(msg.text)
        if not parsed:
            return await msg.reply("Manzil to'liq emas. Brauzerdagi butun manzilni yuboring.")
        try:
            res = await asyncio.to_thread(oauth.finish, *parsed)
        except Exception as exc:  # noqa: BLE001
            return await msg.reply(f"❌ {html.escape(str(exc))}")
        try:
            await msg.delete()  # kod bir martalik, lekin chatda qolmagani ma'qul
        except Exception:  # noqa: BLE001
            pass
        await msg.answer(await wf.on_google_connected(res.subject, res.telegram_id, res.email))

    # ---------- menejer buyruqlari ----------
    def task_arg(cmd: CommandObject) -> int | None:
        a = (cmd.args or "").strip().upper().removeprefix("T-").removeprefix("T")
        return int(a) if a.isdigit() else None

    @r.message(Command("report"))
    async def report(msg: Message, command: CommandObject):
        if msg.from_user.id not in wf.manager_ids:
            return
        tid = task_arg(command)
        if not tid:
            return await msg.reply("Foydalanish: /report T-5")
        await wf.poll_drive()
        await wf.summarize(tid)

    @r.message(Command("cancel"))
    async def cancel(msg: Message, command: CommandObject):
        if msg.from_user.id not in wf.manager_ids:
            return
        tid = task_arg(command)
        await msg.reply(await wf.cancel(tid) if tid else "Foydalanish: /cancel T-5")

    @r.message(Command("weekly"))
    async def weekly(msg: Message):
        if msg.from_user.id in wf.manager_ids:
            await wf.weekly_report()

    @r.message(Command("search"))
    async def search(msg: Message, command: CommandObject):
        if msg.from_user.id not in wf.manager_ids or not command.args:
            return
        rows = wf.db.search_summaries(command.args)
        await msg.reply("\n\n".join(r["text"][:800] for r in rows) or "Topilmadi.")

    # ---------- guruh xabarlari ----------
    @r.message(groups, F.text | F.caption)
    async def group_message(msg: Message):
        if not chat_ok(msg.chat.id) or not msg.from_user:
            return
        text = msg.text or msg.caption or ""
        if text.startswith("/"):
            return
        reply_to = None
        if msg.reply_to_message:
            reply_to = msg.reply_to_message.text or msg.reply_to_message.caption
        replies = await wf.handle_message(msg.chat.id, msg.message_id, msg.from_user.id, text, 0, reply_to)
        await answer(msg, replies)

    @r.edited_message(groups, F.text | F.caption)
    async def edited(msg: Message):
        if not chat_ok(msg.chat.id) or not msg.from_user:
            return
        replies = await wf.handle_message(msg.chat.id, msg.message_id, msg.from_user.id,
                                          msg.text or msg.caption or "", msg.edit_date or 1)
        await answer(msg, replies)

    # ---------- tugmalar ----------
    @r.callback_query(F.data.regexp(r"^(confirm|cancel|accept|rework):\d+$"))
    async def buttons(cb: CallbackQuery):
        if cb.from_user.id not in wf.manager_ids:
            return await cb.answer("Faqat kafedra mudiri tasdiqlay oladi.", show_alert=True)
        action, tid = cb.data.split(":")
        tid = int(tid)
        if action == "confirm":
            text = await wf.confirm(tid)
        elif action == "cancel":
            text = await wf.cancel(tid)
        else:
            text = await wf.decide(tid, accepted=action == "accept")
        await cb.answer()
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:  # noqa: BLE001
            pass
        await cb.message.answer(text)

    return r


def create_bot(token: str) -> tuple[Bot, Dispatcher]:
    bot = Bot(token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    return bot, Dispatcher()
