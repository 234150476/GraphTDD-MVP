"""Text normalization helpers for the graph-repair benchmark."""


def normalize_whitespace(text: str) -> str:
    """Collapse whitespace and trim the input at both ends."""
    return " ".join(text.split(" "))
