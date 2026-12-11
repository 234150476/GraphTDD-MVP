from inventory import total_value


def test_total_value_multiplies_price_and_quantity() -> None:
    items = [
        {"price": 5, "quantity": 3},
        {"price": 2, "quantity": 4},
    ]
    assert total_value(items) == 23


def test_total_value_empty_inventory() -> None:
    assert total_value([]) == 0
