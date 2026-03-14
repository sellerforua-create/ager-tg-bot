from __future__ import annotations

import os

import httpx
from aiogram import Bot, F, Router, types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from services import cart as cart_service

router = Router()
API_URL = os.getenv("NEXT_PUBLIC_API_URL", "http://localhost:8000")
ADMIN_ID = int(os.getenv("ADMIN_CHAT_ID", "455255915"))
BOT_TOKEN = os.getenv("BOT_TOKEN")


class OrderFSM(StatesGroup):
    waiting_name = State()
    waiting_phone = State()
    waiting_confirm = State()


@router.callback_query(F.data == "checkout")
async def start_order(callback: types.CallbackQuery, state: FSMContext):
    items = cart_service.get_cart(callback.from_user.id)
    if not items:
        await callback.answer("Кошик порожній", show_alert=True)
        return

    await state.set_state(OrderFSM.waiting_name)
    await callback.message.answer(
        "📝 Вкажіть, будь ласка, <b>ім’я та прізвище</b> отримувача:",
        parse_mode="HTML",
    )
    await callback.answer()


@router.message(OrderFSM.waiting_name)
async def got_name(msg: types.Message, state: FSMContext):
    name = (msg.text or "").strip()
    if len(name) < 3:
        await msg.answer("Введіть коректне ім'я та прізвище.")
        return

    await state.update_data(name=name)
    await state.set_state(OrderFSM.waiting_phone)
    await msg.answer("📞 Вкажіть номер телефону у форматі <b>+380XXXXXXXXX</b>", parse_mode="HTML")


@router.message(OrderFSM.waiting_phone)
async def got_phone(msg: types.Message, state: FSMContext):
    phone = (msg.text or "").strip()
    digits = phone.replace("+", "").replace(" ", "").replace("-", "")

    if not digits.isdigit() or len(digits) < 10:
        await msg.answer("⚠️ Невірний формат номера. Спробуйте ще раз: +380XXXXXXXXX")
        return

    await state.update_data(phone=phone)
    data = await state.get_data()
    items = cart_service.get_cart(msg.from_user.id)
    total = cart_service.get_total(msg.from_user.id)

    lines = []
    for i in items:
        line_sum = i.price * i.quantity
        lines.append(
            f"• {i.name}\n"
            f"  Розмір: {i.size} | Колір: {i.color}\n"
            f"  {i.quantity} × {i.price:.0f}₴ = {line_sum:.0f}₴"
        )

    text = (
        f"📋 <b>Підтвердіть замовлення</b>\n\n"
        f"👤 {data['name']}\n"
        f"📞 {data['phone']}\n\n"
        f"🛒 <b>Товари:</b>\n" + "\n".join(lines) + f"\n\n💰 <b>Разом: {total:.0f}₴</b>"
    )

    buttons = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Підтвердити", callback_data="confirm_order")],
            [InlineKeyboardButton(text="❌ Скасувати", callback_data="cancel_order")],
        ]
    )

    await state.set_state(OrderFSM.waiting_confirm)
    await msg.answer(text, parse_mode="HTML", reply_markup=buttons)


@router.callback_query(F.data == "confirm_order", OrderFSM.waiting_confirm)
async def confirm_order(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    items = cart_service.get_cart(callback.from_user.id)

    if not items:
        await callback.message.answer("Кошик порожній.")
        await state.clear()
        return

    total = cart_service.get_total(callback.from_user.id)
    user = callback.from_user

    order_payload = {
        "customer_name": data.get("name"),
        "customer_phone": data.get("phone"),
        "customer_telegram_id": user.id,
        "items": [
            {
                "product_id": i.product_id,
                "product_name": i.name,
                "variant_id": i.variant_id,
                "size": i.size,
                "color": i.color,
                "price": i.price,
                "quantity": i.quantity,
            }
            for i in items
        ],
    }

    try:
        async with httpx.AsyncClient(timeout=25) as client:
            resp = await client.post(f"{API_URL}/api/orders/", json=order_payload)
    except Exception:
        await callback.message.answer("❌ Не вдалося створити замовлення. Спробуйте пізніше.")
        await state.clear()
        return

    if resp.status_code not in (200, 201):
        await callback.message.answer("❌ Помилка при оформленні замовлення. Спробуйте пізніше.")
        await state.clear()
        return

    created = resp.json() if resp.content else {}
    order_id = created.get("id", "—")

    cart_service.clear_cart(callback.from_user.id)

    await callback.message.answer(
        f"🎉 <b>Замовлення #{order_id} прийнято!</b>\n\n"
        f"Ми зателефонуємо для підтвердження.\n"
        f"🚚 Доставка: Нова Пошта\n"
        f"↩️ Повернення: 14 днів\n\n"
        f"Дякуємо за покупку 💛",
        parse_mode="HTML",
    )

    admin_lines = [
        f"• {i.name} | {i.size}/{i.color} | ×{i.quantity} = {i.price * i.quantity:.0f}₴"
        for i in items
    ]
    tg_link = f"@{user.username}" if user.username else f"tg://user?id={user.id}"
    admin_text = (
        f"🛍 <b>Нове замовлення #{order_id}</b>\n\n"
        f"👤 {data.get('name')}\n"
        f"📞 {data.get('phone')}\n"
        f"💬 {tg_link}\n\n"
        f"{chr(10).join(admin_lines)}\n\n"
        f"💰 <b>Сума: {total:.0f}₴</b>"
    )

    try:
        bot = Bot(token=BOT_TOKEN)
        await bot.send_message(ADMIN_ID, admin_text, parse_mode="HTML")
        await bot.session.close()
    except Exception:
        pass

    await state.clear()
    await callback.answer()


@router.callback_query(F.data == "cancel_order")
async def cancel_order(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer("Скасовано")
    await callback.message.answer("Замовлення скасовано. Товари залишились у кошику.")
