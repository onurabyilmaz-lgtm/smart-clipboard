from helpers import check

from gui import matches_search, turkish_lower


def test_turkish_lower():
    """turkish_lower turns İ into i and I into ı."""
    check("turkish_lower('İSTANBUL IŞIK')", turkish_lower("İSTANBUL IŞIK") == "istanbul ışık")


def test_matches_search():
    """Search finds Turkish and English upper case, but keeps i and ı different."""
    cases = [
        ("ışık", "IŞIK", True),
        ("istanbul", "İstanbul", True),
        ("gmail", "AHMET@GMAIL.COM", True),
        ("import", "IMPORT", True),
        ("kır", "kir lekesi", False),
        ("siki", "sıkı", False),
    ]
    for query, text, expected in cases:
        check(f"matches_search({query!r}, {text!r}) == {expected}", matches_search(query, text) == expected)


def run():
    """Run all search tests."""
    test_turkish_lower()
    test_matches_search()
