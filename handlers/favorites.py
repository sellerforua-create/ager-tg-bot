"""Обране: збереження та перегляд улюблених товарів."""
from __future__ import annotations

import os

import httpx
from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

router = Router()
API_URL = os.getenv("NEXT_PUBLIC_API_URL", "http://localhost:8000")

# user_id -> product_id -> product_json
_favorites: dict[int, dict[int, dict]] = {}


def toggle_favorite(user_id: int, product_id: int, product_data: dict) -> bool:
    """True якщо додано, False якщо видалено."""
    favs = _favorites.setdefault(user_id, {})
    if product_id in favs:
        favs.pop(product_id, None)
        return False
    favs[product_id] = product_data
    return True


def remove_favorite_by_id(user_id: int, product_id: int) -> None:
    _favorites.setdefault(user_id, {}).pop(product_id, None)


def get_favorites(user_id: int) -> list[dict]:
    return list(_favorites.get(user_id, {}).values())


@router.message(Command("favorites"))
@router.message(F.text == "❤️ Обране")
async def show_favorites(msg: types.Message):
    items = get_favorites(msg.from_user.id)
    if not items:
        await msg.answer("❤️ Обране порожнє. Натискайте ❤️ на товарах, щоб зберегти їх.")
        return

    await msg.answer(f"❤️ Ваше обране: {len(items)} товарів")
    for p in items:
        price = p.get("price") or p.get("min_price") or 0
        caption = f"<b>{p.get('name', 'Товар')}</b>\n💰 {price} ₴"
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="🛒 До кошика", callback_data=f"add:{p['id']}"),
                    InlineKeyboardButton(text="💔 Видалити", callback_data=f"unfav:{p['id']}"),
                ]
            ]
        )
        if p.get("image_url"):
            try:
                await msg.answer_photo(p["image_url"], caption=caption, parse_mode="HTML", reply_markup=markup)
                continue
            except Exception:
                pass
        await msg.answer(caption, parse_mode="HTML", reply_markup=markup)


@router.callback_query(F.data.startswith("fav:"))
async def add_or_remove_favorite(callback: types.CallbackQuery):
    product_id = int(callback.data.split(":", 1)[1])

    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(f"{API_URL}/api/products/{product_id}")

    if r.status_code != 200:
        await callback.answer("Помилка завантаження", show_alert=True)
        return

    product = r.json()
    added = toggle_favorite(callback.from_user.id, product_id, product)
    await callback.answer("❤️ Додано до обраного" if added else "💔 Видалено з обраного")


@router.callback_query(F.data.startswith("unfav:"))
async def remove_favorite(callback: types.CallbackQuery):
    product_id = int(callback.data.split(":", 1)[1])
    remove_favorite_by_id(callback.from_user.id, product_id)
    await callback.answer("💔 Видалено")
    await show_favorites(callback.message)
