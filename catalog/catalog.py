"""
Agent-readable catalog layer.

This is the foundation everything else reads from: checkout queries it to
resolve a buyer's request, upsell queries the co-purchase map, campaign
orchestrator queries stock + margin to decide what to promote.

The schema is deliberately flat and explicit (no nested surprises) so an
external AI buyer agent — not just your own — can query it without needing
custom parsing logic per field.
"""

import json
import os
from dataclasses import dataclass
from typing import Optional


CATALOG_PATH = os.path.join(os.path.dirname(__file__), "data.json")


@dataclass
class Product:
    id: str
    name: str
    category: str
    price: float
    stock: int
    margin_percent: float
    max_discount_percent: float
    description: str

    @property
    def in_stock(self) -> bool:
        return self.stock > 0


class CatalogError(Exception):
    """Raised for catalog lookups that fail — e.g. unknown product id."""


class Catalog:
    def __init__(self, path: str = CATALOG_PATH):
        self.path = path
        self._load()

    def _load(self) -> None:
        with open(self.path) as f:
            raw = json.load(f)
        self.merchant = raw["merchant"]
        self._products: dict[str, Product] = {
            p["id"]: Product(**p) for p in raw["products"]
        }
        self._co_purchase_map: dict[str, list[str]] = raw.get("co_purchase_map", {})

    def reload(self) -> None:
        """Re-read data.json from disk — useful after a campaign updates stock/price."""
        self._load()

    def get_product(self, product_id: str) -> Product:
        product = self._products.get(product_id)
        if product is None:
            raise CatalogError(f"No product with id '{product_id}'")
        return product

    def search_catalog(
        self, *, query: Optional[str] = None, category: Optional[str] = None, in_stock_only: bool = False
    ) -> list[Product]:
        """
        Simple search an agent (yours or external) can call. `query` matches
        against name/description case-insensitively.
        """
        results = list(self._products.values())

        if category:
            results = [p for p in results if p.category == category]

        if query:
            q = query.lower()
            results = [
                p for p in results
                if q in p.name.lower() or q in p.description.lower()
            ]

        if in_stock_only:
            results = [p for p in results if p.in_stock]

        return results

    def check_stock(self, product_id: str, quantity: int = 1) -> bool:
        product = self.get_product(product_id)
        return product.stock >= quantity

    def co_purchased_with(self, product_id: str) -> list[Product]:
        """Products frequently bought alongside this one — feeds the upsell agent."""
        related_ids = self._co_purchase_map.get(product_id, [])
        return [self._products[pid] for pid in related_ids if pid in self._products]

    def all_products(self) -> list[Product]:
        return list(self._products.values())

    def as_agent_schema(self) -> dict:
        """
        A structured, self-describing snapshot of the catalog — this is what
        you'd expose over an API endpoint for an external AI buyer to query.
        """
        return {
            "merchant": self.merchant,
            "products": [
                {
                    "id": p.id,
                    "name": p.name,
                    "category": p.category,
                    "price": p.price,
                    "currency": self.merchant.get("currency", "INR"),
                    "in_stock": p.in_stock,
                    "stock": p.stock,
                    "max_discount_percent": p.max_discount_percent,
                    "description": p.description,
                }
                for p in self._products.values()
            ],
        }
