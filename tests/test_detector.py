from helpers import check

from detector import detect_type


def test_detect_types():
    """Each sample text must be detected as the expected type."""
    samples = [
        ("https://www.python.org", "url"),
        ("www.google.com", "url"),
        ("ali.veli@ogrenci.edu.tr", "email"),
        ("#ff8800", "color"),
        ("#FFF", "color"),
        ("#ggg", "text"),
        ("+90 532 123 45 67", "phone"),
        ("(0212) 555-12-34", "phone"),
        ("05321234567", "phone"),
        ("def topla(a, b):\n    return a + b", "code"),
        ("int x = 5;", "code"),
        ("<div>Merhaba</div>", "code"),
        ('print("merhaba")', "code"),
        ("len(liste)", "code"),
        ("Merhaba dünya; nasılsın?", "text"),
        ("Yarın saat 10'da toplantı var.", "text"),
    ]
    for text, expected in samples:
        check(f"detect_type({text!r}) == {expected!r}", detect_type(text) == expected)


def test_not_phone():
    """Dates and short numbers must not be detected as phone numbers."""
    check("'2026-12-04' is text, not phone", detect_type("2026-12-04") == "text")
    check("'12345' is text, not phone", detect_type("12345") == "text")


def test_not_code():
    """Normal text with a space before '(' must stay text."""
    check("'Merhaba (nasılsın)' is text", detect_type("Merhaba (nasılsın)") == "text")


def run():
    """Run all detector tests."""
    test_detect_types()
    test_not_phone()
    test_not_code()
