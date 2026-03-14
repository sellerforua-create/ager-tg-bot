"""Адмін-інструменти: статистика та розсилка повідомлень."""
from __future__ import annotations

import os

import httpx
from aiogram import Bot, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

from handlers.info import get_all_users

router = Router()
ADMIN_ID = int(os.getenv("ADMIN_CHAT_ID", "455255915"))
BOT_TOKEN = os.getenv("BOT_TOKEN")
API_URL = os.getenv("NEXT_PUBLIC_API_URL", "http://localhost:8000")


def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID


class BroadcastFSM(StatesGroup):
    waiting_message = State()


@router.message(Command("admin"))
async def admin_panel(msg: types.Message):
    if not is_admin(msg.from_user.id):
        return

    users_count = len(get_all_users())
    orders_count = "?"

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(f"{API_URL}/api/orders/")
        if resp.status_code == 200:
            payload = resp.json()
            if isinstance(payload, list):
                orders_count = len(payload)
            elif isinstance(payload, dict):
                items = payload.get("items") or payload.get("results") or []
                orders_count = len(items) if isinstance(items, list) else payload.get("total", "?")
    except Exception:
        pass

    await msg.answer(
        "🔧 <b>Адмін-панель</b>\n\n"
        f"👥 Користувачів у боті: {users_count}\n"
        f"🧾 Замовлень: {orders_count}\n\n"
        "Команди:\n"
        "/stats — коротка статистика\n"
        "/broadcast — розсилка всім користувачам\n"
        "/orders_list — останні замовлення",
        parse_mode="HTML",
    )


@router.message(Command("stats"))
async def stats(msg: types.Message):
    if not is_admin(msg.from_user.id):
        return

    users_count = len(get_all_users())
    orders_count = 0
    new_orders = 0

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(f"{API_URL}/api/orders/")
        if resp.status_code == 200:
            data = resp.json()
            orders = data if isinstance(data, list) else data.get("items", [])
            if isinstance(orders, list):
                orders_count = len(orders)
                new_orders = len([o for o in orders if o.get("status") == "new"])
    except Exception:
        pass

    await msg.answer(
        "📊 <b>Статистика</b>\n\n"
        f"👥 Користувачі: {users_count}\n"
        f"🧾 Всього замовлень: {orders_count}\n"
        f"🆕 Нові замовлення: {new_orders}",
        parse_mode="HTML",
    )


@router.message(Command("broadcast"))
async def start_broadcast(msg: types.Message, state: FSMContext):
    if not is_admin(msg.from_user.id):
        return

    total = len(get_all_users())
    await state.set_state(BroadcastFSM.waiting_message)
    await msg.answer(
        f"📣 Надішліть текст розсилки. Одержувачів: {total}.\n"
        "Для скасування — /cancel_broadcast"
    )


@router.message(Command("cancel_broadcast"))
async def cancel_broadcast(msg: types.Message, state: FSMContext):
    if not is_admin(msg.from_user.id):
        return
    await state.clear()
    await msg.answer("Розсилку скасовано.")


@router.message(BroadcastFSM.waiting_message)
async def do_broadcast(msg: types.Message, state: FSMContext):
    if not is_admin(msg.from_user.id):
        return

    users = get_all_users()
    await state.clear()

    if not users:
        await msg.answer("Немає користувачів для розсилки.")
        return

    status = await msg.answer(f"⏳ Надсилаю повідомлення... 0/{len(users)}")

    sent, failed = 0, 0
    bot = Bot(token=BOT_TOKEN)
    try:
        for idx, uid in enumerate(users, start=1):
            try:
                await bot.send_message(uid, msg.text)
                sent += 1
            except Exception:
                failed += 1

            if idx % 20 == 0 or idx == len(users):
                await status.edit_text(f"⏳ Надсилаю повідомлення... {idx}/{len(users)}")
    finally:
        await bot.session.close()

    await status.edit_text(
        "✅ Розсилку завершено\n"
        f"📨 Надіслано: {sent}\n"
        f"❌ Помилок: {failed}"
    )


@router.message(Command("orders_list"))
async def orders_list(msg: types.Message):
    if not is_admin(msg.from_user.id):
        return

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(f"{API_URL}/api/orders/")
    except Exception:
        await msg.answer("Помилка з'єднання з API.")
        return

    if resp.status_code != 200:
        await msg.answer("Не вдалося завантажити замовлення.")
        return

    data = resp.json()
    orders = data if isinstance(data, list) else data.get("items", [])

    if not orders:
        await msg.answer("Замовлень ще немає.")
        return

    lines = ["📦 <b>Останні замовлення:</b>"]
    for o in orders[-10:]:
        lines.append(
            f"#{o.get('id')} | {o.get('customer_name', '?')} | {o.get('customer_phone', '?')} | {o.get('total_price', '?')}₴"
        )

    await msg.answer("\n".join(lines), parse_mode="HTML")
