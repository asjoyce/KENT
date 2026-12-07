"""
Simulates an *external* AI buyer agent querying the merchant's catalog —
this is the proof that the catalog is genuinely agent-readable, not just
usable by your own checkout code.

Usage: python demo_catalog.py
"""

from catalog import Catalog, CatalogError


def ai_buyer_agent(catalog: Catalog):
    print("=== AI Buyer Agent session ===\n")

    # 1. Buyer asks: "show me electronics"
    print("Buyer: show me electronics")
    results = catalog.search_catalog(category="electronics")
    for p in results:
        stock_note = "in stock" if p.in_stock else "OUT OF STOCK"
        print(f"  - {p.id} | {p.name} | ₹{p.price} | {stock_note}")

    # 2. Buyer wants earbuds specifically
    print("\nBuyer: find wireless earbuds")
    matches = catalog.search_catalog(query="earbuds")
    chosen = matches[0]
    print(f"  -> matched {chosen.id}: {chosen.name}")

    # 3. Buyer checks stock before committing
    print(f"\nBuyer: check stock for {chosen.id}, qty=1")
    available = catalog.check_stock(chosen.id, quantity=1)
    print(f"  -> available: {available}")

    # 4. Upsell agent would query co-purchase data here
    print(f"\nUpsell agent: what's commonly bought with {chosen.id}?")
    related = catalog.co_purchased_with(chosen.id)
    for r in related:
        note = "in stock" if r.in_stock else "OUT OF STOCK — would be excluded from upsell"
        print(f"  - {r.id} | {r.name} | ₹{r.price} | {note}")

    # 5. Buyer tries to buy the out-of-stock item deliberately — graceful failure path
    print("\nBuyer: I'd like the USB-C Fast Charger (sku_003)")
    try:
        product = catalog.get_product("sku_003")
        if not catalog.check_stock(product.id, quantity=1):
            print(f"  -> Agent response: '{product.name} is currently out of stock. "
                  f"Would you like me to notify you when it's back, or suggest an alternative?'")
        else:
            print("  -> would proceed to checkout")
    except CatalogError as e:
        print(f"  -> Agent response: 'Sorry, I couldn't find that product.' ({e})")

    # 6. Buyer asks for an unknown product id — another failure path
    print("\nBuyer: I'd like product sku_999")
    try:
        catalog.get_product("sku_999")
    except CatalogError as e:
        print(f"  -> Agent response: 'Sorry, I couldn't find that product.' ({e})")

    # 7. What the raw agent-facing schema looks like (what an external AI buyer sees)
    print("\n=== Raw agent-facing schema (truncated) ===")
    schema = catalog.as_agent_schema()
    print(f"Merchant: {schema['merchant']['name']}, {len(schema['products'])} products exposed")
    print(schema["products"][0])


if __name__ == "__main__":
    catalog = Catalog()
    ai_buyer_agent(catalog)
