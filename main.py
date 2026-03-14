from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

import httpx
from aiogram import Bot, Dispatcher, F, Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
load_dotenv(os.path.join(os.path.dirname(__file__), "../.env"))

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_URL = os.getenv("NEXT_PUBLIC_API_URL", "http://localhost:8000")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
router = Router()


class SearchState(StatesGroup):
    waiting_query = State()


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛍 Каталог"), KeyboardButton(text="🔍 Пошук")],
            [KeyboardButton(text="🛒 Кошик"), KeyboardButton(text="❤️ Обране")],
            [KeyboardButton(text="📞 Контакти"), KeyboardButton(text="ℹ️ Допомога")],
        ],
        resize_keyboard=True,
    )


TOP_CATEGORY_NAMES = {
    "women": ["жін", "жен", "woman", "women"],
    "men": ["чолов", "муж", "man", "men"],
    "kids": ["діт", "дет", "kids", "child"],
    "shoes": ["взут", "обув"],
    "accessories": ["аксес", "accessor"],
    "sale": ["розпрод", "sale", "акц"],
}

TOP_CATEGORY_LABELS = {
    "women": "👗 Жінкам",
    "men": "👔 Чоловікам",
    "kids": "🧒 Дітям",
    "shoes": "👟 Взуття",
    "accessories": "👜 Аксесуари",
    "sale": "🔥 Розпродаж",
}

SEARCH_SYNONYMS = {
    "сукня": ["сукня", "плаття", "платье"],
    "футболка": ["футболка", "тішот", "t-shirt", "футба"],
    "джинси": ["джинси", "jeans"],
    "кросівки": ["кросівки", "кеды", "sneakers"],
    "куртка": ["куртка", "ветровка", "пуховик"],
}

LAST_SEARCH_QUERY: dict[int, str] = {}


async def api_get(path: str, params: dict[str, Any] | None = None) -> Any | None:
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            resp = await client.get(f"{API_URL}{path}", params=params)
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception:
        return None


def _as_list(data: Any) -> list[dict]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("items", "results", "data"):
            val = data.get(key)
            if isinstance(val, list):
                return val
    return []


def _find_by_id(nodes: list[dict], category_id: int) -> dict | None:
    for node in nodes:
        if int(node.get("id", -1)) == category_id:
            return node
        child = _find_by_id(node.get("children", []) or [], category_id)
        if child:
            return child
    return None


def _find_first_by_keywords(nodes: list[dict], keywords: list[str]) -> dict | None:
    for node in nodes:
        name = str(node.get("name", "")).lower()
        if any(k in name for k in keywords):
            return node
        child = _find_first_by_keywords(node.get("children", []) or [], keywords)
        if child:
            return child
    return None


def _extract_total(data: Any, fallback_len: int) -> int:
    if isinstance(data, dict):
        for key in ("total", "count"):
            if isinstance(data.get(key), int):
                return data[key]
    return fallback_len


def _extract_image(product: dict) -> str | None:
    if product.get("image_url"):
        return product["image_url"]
    images = product.get("images")
    if isinstance(images, list) and images:
        return images[0]
    return None


async def send_product_card(target_msg: types.Message, product: dict):
    price = product.get("price") or product.get("min_price") or 0
    old_price = product.get("old_price") or product.get("min_old_price")
    available = product.get("available", True)

    text = f"<b>{product.get('name', 'Товар')}</b>\n"
    if old_price and float(old_price) > float(price):
        text += f"<s>{float(old_price):.0f} ₴</s>  <b>{float(price):.0f} ₴</b>\n"
    else:
        text += f"<b>{float(price):.0f} ₴</b>\n"
    text += "✅ В наявності" if available else "❌ Немає в наявності"

    buttons = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🛒 До кошика", callback_data=f"add:{product['id']}"),
                InlineKeyboardButton(text="❤️", callback_data=f"fav:{product['id']}"),
            ]
        ]
    )

    image = _extract_image(product)
    if image:
        try:
            await target_msg.answer_photo(image, caption=text, parse_mode="HTML", reply_markup=buttons)
            return
        except Exception:
            pass

    await target_msg.answer(text, parse_mode="HTML", reply_markup=buttons)


async def show_products(
    msg: types.Message,
    *,
    category_id: int | None = None,
    page: int = 1,
    search: str | None = None,
    sort: str | None = None,
):
    params: dict[str, Any] = {"page": page, "limit": 5}
    if category_id is not None:
        params["category_id"] = category_id
    if search:
        params["search"] = search
    if sort:
        params["sort"] = sort

    data = await api_get("/api/products/", params=params)
    if data is None:
        await msg.answer("Не вдалося завантажити товари. Спробуйте ще раз.")
        return

    items = _as_list(data)
    total = _extract_total(data, len(items))

    if not items:
        await msg.answer("Товари не знайдено.")
        return

    for p in items:
        await send_product_card(msg, p)

    shown = page * 5
    if shown < total:
        cb = f"catp:{category_id}:{page+1}" if category_id else f"searchp:{search}:{page+1}"
        await msg.answer(
            f"Показано {min(shown, total)} з {total}",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Ще товари →", callback_data=cb)]]
            ),
        )


@router.message(Command("start"))
async def cmd_start(msg: types.Message):
    from handlers.info import register_user

    register_user(msg.from_user.id)
    await msg.answer(
        f"👋 Вітаємо, {msg.from_user.first_name}!\n\n"
        "Це бот магазину одягу <b>AGER</b>.\n"
        "Тут ви можете швидко знайти потрібний одяг, вибрати розмір і оформити замовлення.\n\n"
        "🚚 Доставка: Нова Пошта\n"
        "↩️ Повернення: 14 днів",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )


async def get_catalog_tree() -> list[dict]:
    data = await api_get("/api/categories/tree")
    return _as_list(data)


@router.message(F.text == "🛍 Каталог")
async def catalog(msg: types.Message):
    tree = await get_catalog_tree()

    rows: list[list[InlineKeyboardButton]] = []
    for key in ("women", "men", "kids", "shoes", "accessories", "sale"):
        category = _find_first_by_keywords(tree, TOP_CATEGORY_NAMES[key]) if tree else None
        if category:
            cb = f"cat:{category['id']}:1"
        elif key == "sale":
            cb = "topsale"
        else:
            cb = f"topsearch:{key}"
        rows.append([InlineKeyboardButton(text=TOP_CATEGORY_LABELS[key], callback_data=cb)])

    await msg.answer(
        "🛍 <b>Каталог</b>\nОберіть розділ:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("cat:"))
async def open_category(callback: types.CallbackQuery):
    _, cat_id_str, page_str = callback.data.split(":", 2)
    category_id = int(cat_id_str)
    page = int(page_str)

    tree = await get_catalog_tree()
    node = _find_by_id(tree, category_id)

    if node and node.get("children") and page == 1:
        rows = [
            [InlineKeyboardButton(text=f"📂 {c.get('name', 'Категорія')}", callback_data=f"cat:{c['id']}:1")]
            for c in node.get("children", [])[:25]
        ]
        rows.append([InlineKeyboardButton(text="🧾 Показати товари цієї категорії", callback_data=f"catp:{category_id}:1")])
        rows.append([InlineKeyboardButton(text="⬅️ До топ-категорій", callback_data="catalog_back")])

        await callback.message.answer(
            f"<b>{node.get('name', 'Категорія')}</b>\nОберіть підкатегорію або перегляньте товари:",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
    else:
        await show_products(callback.message, category_id=category_id, page=page)

    await callback.answer()


@router.callback_query(F.data == "catalog_back")
async def catalog_back(callback: types.CallbackQuery):
    await catalog(callback.message)
    await callback.answer()


@router.callback_query(F.data.startswith("catp:"))
async def category_page(callback: types.CallbackQuery):
    _, cat_id_str, page_str = callback.data.split(":", 2)
    await show_products(callback.message, category_id=int(cat_id_str), page=int(page_str))
    await callback.answer()


@router.callback_query(F.data == "topsale")
async def top_sale(callback: types.CallbackQuery):
    await show_products(callback.message, page=1, sort="price_asc")
    await callback.answer()


@router.callback_query(F.data.startswith("topsearch:"))
async def fallback_top_search(callback: types.CallbackQuery):
    key = callback.data.split(":", 1)[1]
    labels = {
        "women": "жіночий",
        "men": "чоловічий",
        "kids": "дитячий",
        "shoes": "взуття",
        "accessories": "аксесуари",
    }
    query = labels.get(key, key)
    await show_products(callback.message, search=query)
    await callback.answer()


def expand_query(text: str) -> list[str]:
    terms = {text.strip()}
    lower = text.lower()
    for key, syn in SEARCH_SYNONYMS.items():
        if key in lower:
            terms.update(syn)
    return [t for t in terms if t]


async def search_products(query: str, page: int = 1) -> dict[str, Any]:
    found: dict[int, dict] = {}

    for term in expand_query(query)[:3]:
        data = await api_get("/api/products/", params={"search": term, "limit": 25, "page": 1})
        if data is None:
            continue
        for item in _as_list(data):
            pid = item.get("id")
            if isinstance(pid, int):
                found[pid] = item

    all_items = list(found.values())
    page_size = 5
    start = (page - 1) * page_size
    end = start + page_size

    return {
        "items": all_items[start:end],
        "total": len(all_items),
        "page": page,
    }


@router.message(F.text == "🔍 Пошук")
async def search_prompt(msg: types.Message, state: FSMContext):
    await state.set_state(SearchState.waiting_query)
    await msg.answer("🔎 Введіть назву товару (наприклад: сукня, джинси, кросівки)")


@router.message(SearchState.waiting_query)
async def handle_search_fsm(msg: types.Message, state: FSMContext):
    await state.clear()
    await do_search(msg, msg.text or "", page=1)


async def do_search(msg: types.Message, query: str, page: int = 1):
    query = query.strip()
    if len(query) < 2:
        await msg.answer("Введіть щонайменше 2 символи для пошуку.")
        return

    LAST_SEARCH_QUERY[msg.chat.id] = query
    data = await search_products(query, page=page)
    items = data["items"]
    total = data["total"]

    if not items:
        await msg.answer(f"За запитом «{query}» нічого не знайдено.")
        return

    await msg.answer(f"🔍 Знайдено: {total} товарів за запитом «{query}»")
    for item in items:
        await send_product_card(msg, item)

    shown = page * 5
    if shown < total:
        LAST_SEARCH_QUERY[msg.chat.id] = query
        await msg.answer(
            f"Показано {min(shown, total)} з {total}",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="Ще результати →",
                            callback_data=f"searchp:{page+1}",
                        )
                    ]
                ]
            ),
        )


@router.callback_query(F.data.startswith("searchp:"))
async def search_next_page(callback: types.CallbackQuery):
    page = int(callback.data.split(":", 1)[1])
    query = LAST_SEARCH_QUERY.get(callback.message.chat.id)
    if not query:
        await callback.answer("Повторіть пошук", show_alert=True)
        return
    await do_search(callback.message, query=query, page=page)
    await callback.answer()


@router.message(F.text & ~F.text.startswith("/"))
async def text_search_fallback(msg: types.Message):
    if msg.text in {"🛍 Каталог", "🔍 Пошук", "🛒 Кошик", "❤️ Обране", "📞 Контакти", "ℹ️ Допомога"}:
        return
    if len((msg.text or "").strip()) >= 2:
        await do_search(msg, msg.text or "", page=1)


async def main():
    from handlers import admin as admin_handler
    from handlers import cart as cart_handler
    from handlers import favorites as fav_handler
    from handlers import info as info_handler
    from handlers import order as order_handler

    dp.include_router(router)
    dp.include_router(cart_handler.router)
    dp.include_router(order_handler.router)
    dp.include_router(fav_handler.router)
    dp.include_router(info_handler.router)
    dp.include_router(admin_handler.router)

    print("[bot] AGER clothing bot started ✅")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
