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
        ("TR33 0006 1005 1978 6457 8413 26", "iban"),
        ("tr330006100519786457841326", "iban"),
        ("+90 532 123 45 67", "phone"),
        ("(0212) 555-12-34", "phone"),
        ("05321234567", "phone"),
        ("Tel: 0532 123 45 67", "phone"),
        ("Tel : +90 532 123 45 67", "phone"),
        ("Telefon: (0212) 555-12-34", "phone"),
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
    """Dates, short numbers and plain text with 'Telefon' must not be phone numbers."""
    check("'2026-12-04' is text, not phone", detect_type("2026-12-04") == "text")
    check("'12345' is text, not phone", detect_type("12345") == "text")
    check("'Telefon numaram yok' is text, not phone", detect_type("Telefon numaram yok") == "text")


def test_phone_digit_limits():
    """A phone number must have 10 to 13 digits; longer numbers are text."""
    check("9 digits is text", detect_type("532 123 456") == "text")
    check("13 digits is phone", detect_type("+90 532 123 45 67 8") == "phone")
    check("14 digits is text", detect_type("+90 0532 123 45 67 8") == "text")
    check("24 digits without TR is text", detect_type("330006100519786457841326") == "text")


def test_invalid_iban():
    """23-digit IBAN and 24 digits without TR must not be detected as iban."""
    check("23-digit IBAN is text", detect_type("TR33 0006 1005 1978 6457 8413 2") == "text")
    check("24 digits without TR is not iban", detect_type("330006100519786457841326") != "iban")


def test_not_code():
    """Normal text with a space before '(' must stay text."""
    check("'Merhaba (nasılsın)' is text", detect_type("Merhaba (nasılsın)") == "text")


def run():
    """Run all detector tests."""
    test_detect_types()
    test_not_phone()
    test_phone_digit_limits()
    test_invalid_iban()
    test_not_code()
