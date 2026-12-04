import os
from importlib.metadata import version

from helpers import PROJECT_DIR, check


def version_numbers(text):
    """Turn a version like "3.1.2" into numbers (3, 1, 2) so versions can be compared."""
    return tuple(int(part) for part in text.split(".") if part.isdigit())


def test_requirements_minimums():
    """requirements.txt gives a >= minimum for the 4 packages, and the installed versions meet it."""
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

    check("exactly the 4 project packages", sorted(names) == ["matplotlib", "openpyxl", "pandas", "pyperclip"])


def run():
    """Run all project file tests."""
    test_requirements_minimums()
