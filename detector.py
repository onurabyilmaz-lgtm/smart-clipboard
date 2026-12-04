import re

# Simple one-line patterns, checked in this order.
PATTERNS = [
    ("url", re.compile(r"^(https?://|www\.)\S+$", re.IGNORECASE)),
    ("email", re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")),
    ("color", re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")),
]

# Phone: only digits, spaces, +, -, ( and ) are allowed.
PHONE_CHARS = re.compile(r"^[\d\s+()-]+$")

# Code: typical keywords or symbols that appear in source code.
CODE_PATTERN = re.compile(
    r"^\s*(def |class |import |from \S+ import |return\b)"  # Python keywords
    r"|[{}]"                                                # curly braces
    r"|;\s*$"                                               # line ending with ;
    r"|=>"                                                  # arrow function
    r"|</?\w+>"                                             # HTML tag
    r"|\w+\([^()\n]*\)",                                    # function call: name(...)
    re.MULTILINE,
)


def is_phone(text):
    """Return True if text has only phone characters and at least 10 digits."""
    if not PHONE_CHARS.match(text):
        return False
    digits = re.findall(r"\d", text)
    return len(digits) >= 10


def detect_type(text):
    """Detect the type of the given text and return it as a string."""
    text = text.strip()

    for item_type, pattern in PATTERNS:
        if pattern.match(text):
            return item_type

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
        ("+90 532 123 45 67", "phone"),
        ("(0212) 555-12-34", "phone"),
        ("05321234567", "phone"),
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
