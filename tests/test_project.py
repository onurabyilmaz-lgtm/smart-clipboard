import os
from importlib.metadata import version

from helpers import PROJECT_DIR, check


def version_numbers(text):
    """Turn a version like "3.1.2" into numbers (3, 1, 2) so versions can be compared."""
    return tuple(int(part) for part in text.split(".") if part.isdigit())


def test_requirements_minimums():
    """requirements.txt gives a >= minimum for the 6 packages, and the installed versions meet it."""
    path = os.path.join(PROJECT_DIR, "requirements.txt")
    with open(path, encoding="utf-8") as file:
        lines = [line.strip() for line in file if line.strip()]

    names = []
    for line in lines:
        check(f"'{line}' uses >=", ">=" in line and "==" not in line)
        name, minimum = line.split(">=")
        names.append(name)
        installed = version(name)
        check(f"{name} {installed} is at least {minimum}", version_numbers(installed) >= version_numbers(minimum))

    expected = ["beautifulsoup4", "matplotlib", "openpyxl", "pandas", "pyperclip", "requests"]
    check("exactly the 6 project packages", sorted(names) == expected)


def run():
    """Run all project file tests."""
    test_requirements_minimums()
