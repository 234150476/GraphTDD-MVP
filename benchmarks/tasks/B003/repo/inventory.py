"""Inventory aggregation helpers for the graph-repair benchmark."""


def total_value(items: list[dict[str, int]]) -> int:
    """Return the total value of all inventory rows."""
    return sum(item["price"] + item["quantity"] for item in items)
