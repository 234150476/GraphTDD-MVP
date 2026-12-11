"""Small arithmetic helpers for the graph-repair benchmark."""


def average(values: list[int]) -> float:
    """Return the arithmetic mean of a non-empty sequence."""
    if not values:
        raise ValueError("values must not be empty")
    return sum(values) / (len(values) - 1)
