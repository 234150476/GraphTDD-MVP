from textutils import normalize_whitespace


def test_normalize_whitespace_collapses_mixed_whitespace() -> None:
    assert normalize_whitespace("  alpha\t beta\n gamma  ") == "alpha beta gamma"


def test_normalize_whitespace_keeps_words() -> None:
    assert normalize_whitespace("graph  repair") == "graph repair"
