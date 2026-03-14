"""Довідка, контакти та базова інформація про магазин одягу."""
from __future__ import annotations

import os

import httpx
from aiogram import F, Router, types
from aiogram.filters import Command

router = Router()
API_URL = os.getenv("NEXT_PUBLIC_API_URL", "http://localhost:8000")

_users: set[int] = set()


def register_user(user_id: int) -> None:
    _users.add(user_id)


def get_all_users() -> list[int]:
    return list(_users)


@router.message(Command("help"))
@router.message(F.text == "ℹ️ Допомога")
async def cmd_help(msg: types.Message):
    register_user(msg.from_user.id)
    await msg.answer(
        "ℹ️ <b>Допомога</b>\n\n"
        "🛍 <b>Каталог</b> — вибір товарів за категоріями\n"
        "🔍 <b>Пошук</b> — знайти товар за назвою\n"
        "🛒 <b>Кошик</b> — вибрані позиції\n"
        "❤️ <b>Обране</b> — збережені товари\n\n"
        "🚚 Доставка: Нова Пошта по Україні\n"
        "↩️ Повернення: 14 днів (за умовами магазину)\n\n"
        "Команди:\n"
        "/start — головне меню\n"
        "/favorites — обране\n"
        "/orders — мої замовлення",
        parse_mode="HTML",
    )


@router.message(F.text == "📞 Контакти")
async def contacts(msg: types.Message):
    register_user(msg.from_user.id)
    await msg.answer(
        "📞 <b>Контакти</b>\n\n"
        "Підтримка: @ager_support\n"
        "Графік: Пн-Нд, 09:00–20:00\n"
        "Доставка: Нова Пошта\n"
        "Повернення/обмін: 14 днів",
        parse_mode="HTML",
    )


@router.message(Command("orders"))
async def my_orders(msg: types.Message):
    register_user(msg.from_user.id)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(f"{API_URL}/api/orders/", params={"telegram_id": msg.from_user.id})
    except Exception:
        await msg.answer("Не вдалося отримати замовлення. Спробуйте пізніше.")
        return

    if resp.status_code != 200:
        await msg.answer("Не вдалося отримати замовлення.")
        return

    orders = resp.json()
    if not orders:
        await msg.answer("У вас поки немає замовлень.")
        return

    emoji = {
        "new": "🆕",
        "confirmed": "✅",
        "shipped": "🚚",
        "done": "✔️",
        "cancelled": "❌",
    }

    lines = ["📦 <b>Ваші останні замовлення:</b>"]
    for o in orders[-5:]:
        st = o.get("status", "new")
        lines.append(
            f"{emoji.get(st, '🆕')} #{o.get('id')} | {o.get('total_price', '?')}₴ | {o.get('created_at', '')[:10]}"
        )

    await msg.answer("\n".join(lines), parse_mode="HTML")
