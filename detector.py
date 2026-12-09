import re

# Simple one-line patterns, checked in this order.
PATTERNS = [
    ("url", re.compile(r"^(https?://|www\.)\S+$", re.IGNORECASE)),
    ("email", re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")),
    ("color", re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")),
]

# Turkish IBAN: "TR" (case-insensitive) followed by 24 digits, optional spaces.
IBAN_PATTERN = re.compile(r"^tr(?:\s*\d){24}$", re.IGNORECASE)

# Phone: optional "Tel:" / "Telefon:" prefix, then digits, spaces, +, -, ( and ).
PHONE_PREFIX = re.compile(r"^(?:telefon|tel)\s*:\s*", re.IGNORECASE)
PHONE_CHARS = re.compile(r"^[\d\s+()-]+$")
MIN_PHONE_DIGITS = 10  # e.g. 532 123 45 67 -> 10 digits
MAX_PHONE_DIGITS = 13  # e.g. +90 532 123 45 67 -> 12 digits, plus 1 for safety

# Code: typical keywords or symbols that appear in source code.
CODE_PATTERN = re.compile(
    r"^\s*(def |class |import |from \S+ import |return\b)"  # Python keywords
    r"|[{}]"                                                # curly braces
    r"|;\s*$"                                               # line ending with ;
    r"|=>"                                                  # arrow function
    r"|</?\w+>"                                             # HTML tag
    r"|\w\([^()\n]*\)",                                     # function call: name(...)
    re.MULTILINE,
)


def is_phone(text):
    """Return True if text (after optional Tel/Telefon prefix) has only phone characters and 10-13 digits."""
    if not isinstance(text, str):
        return False
    text = PHONE_PREFIX.sub("", text).strip()
    if not PHONE_CHARS.match(text):
        return False
    digits = re.findall(r"\d", text)
    return MIN_PHONE_DIGITS <= len(digits) <= MAX_PHONE_DIGITS


def detect_type(text):
    """Detect the type of the given text and return it as a string."""
    if not isinstance(text, str):
        return "text"
    text = text.strip()

    for item_type, pattern in PATTERNS:
        if pattern.match(text):
            return item_type

    if IBAN_PATTERN.match(text):
        return "iban"

    if is_phone(text):
        return "phone"

    if CODE_PATTERN.search(text):
        return "code"

    return "text"


def run_self_test():
    """Check detect_type with sample texts and print OK or FAIL for each."""
    samples = [
        ("https://www.python.org", "url"),
        ("www.google.com", "url"),
        ("ali.veli@ogrenci.edu.tr", "email"),
        ("#ff8800", "color"),
        ("#FFF", "color"),
        ("#ggg", "text"),
        ("TR33 0006 1005 1978 6457 8413 26", "iban"),
        ("tr330006100519786457841326", "iban"),
        ("TR33 0006 1005 1978 6457 8413 2", "text"),
        ("330006100519786457841326", "text"),
        ("+90 532 123 45 67 8", "phone"),
        ("+90 0532 123 45 67 8", "text"),
        ("+90 532 123 45 67", "phone"),
        ("(0212) 555-12-34", "phone"),
        ("05321234567", "phone"),
        ("Tel: 0532 123 45 67", "phone"),
        ("Tel : +90 532 123 45 67", "phone"),
        ("Telefon: (0212) 555-12-34", "phone"),
        ("Telefon numaram yok", "text"),
        ("2026-12-04", "text"),
        ("12345", "text"),
        ("def topla(a, b):\n    return a + b", "code"),
        ("int x = 5;", "code"),
        ("<div>Merhaba</div>", "code"),
        ('print("merhaba")', "code"),
        ("len(liste)", "code"),
        ("Merhaba (nasılsın)", "text"),
        ("Merhaba dünya; nasılsın?", "text"),
        ("Yarın saat 10'da toplantı var.", "text"),
    ]

    failures = 0
    for text, expected in samples:
        result = detect_type(text)
        status = "OK  " if result == expected else "FAIL"
        if result != expected:
            failures += 1
        print(f"{status} {text!r:45} -> {result} (expected {expected})")

    print(f"\n{len(samples) - failures}/{len(samples)} tests passed.")


if __name__ == "__main__":
    run_self_test()
