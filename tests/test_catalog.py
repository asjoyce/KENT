import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from catalog import Catalog, CatalogError


@pytest.fixture
def catalog():
    return Catalog()


def test_get_product_returns_correct_product(catalog):
    product = catalog.get_product("sku_001")
    assert product.name == "Wireless Earbuds Pro"


def test_get_product_raises_for_unknown_id(catalog):
    with pytest.raises(CatalogError):
        catalog.get_product("sku_999")


def test_search_by_category(catalog):
    results = catalog.search_catalog(category="electronics")
    assert all(p.category == "electronics" for p in results)
    assert len(results) > 0


def test_search_by_query_matches_name_or_description(catalog):
    results = catalog.search_catalog(query="earbuds")
    ids = {p.id for p in results}
    assert "sku_001" in ids
    assert "sku_002" in ids  # matched via description mentioning "Earbuds Pro"


def test_search_in_stock_only_excludes_zero_stock(catalog):
    results = catalog.search_catalog(category="electronics", in_stock_only=True)
    assert all(p.in_stock for p in results)
    assert "sku_003" not in {p.id for p in results}  # sku_003 is the deliberate stock-out


def test_check_stock_true_when_available(catalog):
    assert catalog.check_stock("sku_001", quantity=1) is True


def test_check_stock_false_when_out_of_stock(catalog):
    assert catalog.check_stock("sku_003", quantity=1) is False


def test_co_purchased_with_returns_related_products(catalog):
    related = catalog.co_purchased_with("sku_001")
    ids = {p.id for p in related}
    assert "sku_002" in ids


def test_co_purchased_with_empty_for_unmapped_product(catalog):
    related = catalog.co_purchased_with("sku_002")
    assert related == []


def test_as_agent_schema_exposes_expected_fields(catalog):
    schema = catalog.as_agent_schema()
    assert "merchant" in schema
    assert "products" in schema
    product = schema["products"][0]
    for field in ("id", "name", "category", "price", "currency", "in_stock", "max_discount_percent"):
        assert field in product
