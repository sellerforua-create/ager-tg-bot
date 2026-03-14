from __future__ import annotations

import html
import os
from collections import defaultdict

import httpx
from aiogram import F, Router, types
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from services import cart as cart_service

router = Router()
API_URL = os.getenv("NEXT_PUBLIC_API_URL", "http://localhost:8000")


def _norm_variants(product: dict) -> list[dict]:
    raw = product.get("variants") or product.get("product_variants") or []
    out = []
    for v in raw:
        variant_id = v.get("id") or v.get("variant_id") or v.get("offer_id")
        if variant_id is None:
            continue
        out.append(
            {
                "id": int(variant_id) if str(variant_id).isdigit() else variant_id,
                "size": str(v.get("size") or "—"),
                "color": str(v.get("color") or "—"),
                "price": float(v.get("price") or product.get("price") or 0),
                "available": bool(v.get("available", True)),
            }
        )
    return out


def _size_picker(product: dict) -> InlineKeyboardMarkup:
    variants = _norm_variants(product)
    by_size: dict[str, list[dict]] = defaultdict(list)

    for v in variants:
        by_size[v["size"]].append(v)

    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []

    for size, group in by_size.items():
        available_variant = next((x for x in group if x["available"]), None)
        if available_variant:
            btn = InlineKeyboardButton(
                text=f"{size}",
                callback_data=f"addv:{product['id']}:{available_variant['id']}",
            )
        else:
            btn = InlineKeyboardButton(text=f"{size} ✖", callback_data="variant_unavailable")

        row.append(btn)
        if len(row) == 3:
            rows.append(row)
            row = []

    if row:
        rows.append(row)

    rows.append([InlineKeyboardButton(text="❌ Скасувати", callback_data="close_variant_picker")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data.startswith("add:"))
async def choose_size(callback: types.CallbackQuery):
    product_id = int(callback.data.split(":", 1)[1])

    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(f"{API_URL}/api/products/{product_id}")

    if r.status_code != 200:
        await callback.answer("Не вдалося завантажити товар", show_alert=True)
        return

    product = r.json()
    variants = _norm_variants(product)

    if not variants:
        cart_service.add_item(
            user_id=callback.from_user.id,
            product_id=product["id"],
            name=product.get("name", "Товар"),
            price=float(product.get("price") or 0),
            variant_id=None,
            size="—",
            color="—",
        )
        await callback.answer("✅ Додано до кошика")
        return

    text = (
        f"🧵 <b>{html.escape(str(product.get('name', 'Товар')))}</b>\n"
        f"Оберіть розмір для додавання в кошик:"
    )
    await callback.message.answer(text, parse_mode="HTML", reply_markup=_size_picker(product))
    await callback.answer()


@router.callback_query(F.data == "variant_unavailable")
async def variant_unavailable(callback: types.CallbackQuery):
    await callback.answer("Цього розміру немає в наявності", show_alert=True)


@router.callback_query(F.data == "close_variant_picker")
async def close_variant_picker(callback: types.CallbackQuery):
    await callback.answer("Скасовано")


@router.callback_query(F.data.startswith("addv:"))
async def add_variant_to_cart(callback: types.CallbackQuery):
    _, product_id_str, variant_id_str = callback.data.split(":", 2)
    product_id = int(product_id_str)

    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(f"{API_URL}/api/products/{product_id}")

    if r.status_code != 200:
        await callback.answer("Помилка завантаження", show_alert=True)
        return

    product = r.json()
    variant = next((v for v in _norm_variants(product) if str(v["id"]) == variant_id_str), None)

    if not variant:
        await callback.answer("Варіант не знайдено", show_alert=True)
        return

    if not variant.get("available"):
        await callback.answer("Цей розмір зараз недоступний", show_alert=True)
        return

    cart_service.add_item(
        user_id=callback.from_user.id,
        product_id=product["id"],
        name=product.get("name", "Товар"),
        price=float(variant.get("price") or product.get("price") or 0),
        variant_id=variant.get("id") if isinstance(variant.get("id"), int) else None,
        size=str(variant.get("size") or "—"),
        color=str(variant.get("color") or "—"),
    )

    await callback.answer("✅ Додано до кошика")


async def show_cart_content(msg: types.Message):
    items = cart_service.get_cart(msg.from_user.id)
    if not items:
        await msg.answer("🛒 Ваш кошик порожній. Оберіть товари в каталозі.")
        return

    lines = ["🛒 <b>Ваш кошик</b>\n"]
    buttons: list[list[InlineKeyboardButton]] = []

    for item in items:
        line_sum = item.price * item.quantity
        lines.append(
            f"• <b>{html.escape(item.name)}</b>\n"
            f"  Розмір: {html.escape(item.size)} | Колір: {html.escape(item.color)}\n"
            f"  {item.quantity} × {item.price:.0f}₴ = <b>{line_sum:.0f}₴</b>"
        )
        buttons.append([
            InlineKeyboardButton(
                text=f"❌ {item.name[:18]}",
                callback_data=f"remove_item:{item.line_id}",
            )
        ])

    total = cart_service.get_total(msg.from_user.id)
    lines.append(f"\n💰 <b>Разом: {total:.0f}₴</b>")

    buttons.append([InlineKeyboardButton(text="✅ Оформити замовлення", callback_data="checkout")])
    buttons.append([InlineKeyboardButton(text="🗑 Очистити кошик", callback_data="clear_cart")])

    await msg.answer(
        "\n\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.message(F.text == "🛒 Кошик")
async def show_cart(msg: types.Message):
    await show_cart_content(msg)


@router.callback_query(F.data.startswith("remove_item:"))
async def remove_from_cart(callback: types.CallbackQuery):
    line_id = callback.data.split(":", 1)[1]
    cart_service.remove_item(callback.from_user.id, line_id)
    await callback.answer("Товар видалено")
    await show_cart_content(callback.message)


@router.callback_query(F.data == "clear_cart")
async def clear_cart(callback: types.CallbackQuery):
    cart_service.clear_cart(callback.from_user.id)
    await callback.answer("Кошик очищено")
    await callback.message.answer("🧹 Кошик очищено.")
