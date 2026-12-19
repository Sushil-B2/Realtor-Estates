"""A listing created from the app must keep its price and size, so the Listings card shows them."""


def test_created_listing_keeps_price_and_size(owner):
    status, body, _ = owner.call("POST", "/api/v1/properties", {
        "title": "Harbour View plots",
        "city": "Nanded",
        "category": "residential",
        "type": "apartment",
        "deal_kind": "sale",
        "pricing": {"basis": "total", "amount": 3500000},
        "area": {"value": 1200, "unit": "sqft"},
        "attributes": {"bedrooms": 2, "bathrooms": 2, "balconies": 1, "floor": 3, "total_floors": 5},
    })
    assert status in (200, 201), body
    pid = body["property"]["id"]
    _, listed, _ = owner.call("GET", "/api/v1/properties")
    row = next(p for p in listed["properties"] if p["id"] == pid)
    assert row["price"] == 3500000
    assert row["size_sqft"] == 1200
