"""Кошик в пам'яті (user_id -> товари з варіантами розмір/колір)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from uuid import uuid4


@dataclass
class CartItem:
    product_id: int
    variant_id: Optional[int]
    name: str
    size: str
    color: str
    price: float
    quantity: int = 1
    line_id: str = field(default_factory=lambda: uuid4().hex[:10])


_carts: Dict[int, List[CartItem]] = {}


def add_item(
    user_id: int,
    product_id: int,
    name: str,
    price: float,
    variant_id: Optional[int],
    size: str,
    color: str,
) -> None:
    cart = _carts.setdefault(user_id, [])
    size = (size or "—").strip()
    color = (color or "—").strip()

    for item in cart:
        if (
            item.product_id == product_id
            and item.variant_id == variant_id
            and item.size.lower() == size.lower()
            and item.color.lower() == color.lower()
        ):
            item.quantity += 1
            return

    cart.append(
        CartItem(
            product_id=product_id,
            variant_id=variant_id,
            name=name,
            price=float(price or 0),
            size=size,
            color=color,
        )
    )


def remove_item(user_id: int, line_id: str) -> None:
    cart = _carts.get(user_id, [])
    _carts[user_id] = [item for item in cart if item.line_id != line_id]


def get_cart(user_id: int) -> List[CartItem]:
    return _carts.get(user_id, [])


def clear_cart(user_id: int) -> None:
    _carts[user_id] = []


def get_total(user_id: int) -> float:
    return sum(item.price * item.quantity for item in get_cart(user_id))


def count_positions(user_id: int) -> int:
    return len(get_cart(user_id))


def total_units(user_id: int) -> int:
    return sum(item.quantity for item in get_cart(user_id))
