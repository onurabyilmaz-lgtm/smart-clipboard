import os
import sys

import helpers  # sets up the import path, must come first
import pyperclip
import storage

import test_detector
import test_scraper
import test_storage
import test_search
import test_gui
import test_project
import test_qa_boundary
import test_qa_persistence
import test_qa_stress
import test_qa_isolation


def file_state(path):
    """Return (exists, modified time) of a file, to see later if it was changed."""
    if os.path.exists(path):
        return True, os.path.getmtime(path)
    return False, None


def main():
    """Run every test file, restore the clipboard and print the totals."""
    old_clipboard = pyperclip.paste()
    history_before = file_state(storage.HISTORY_FILE)
    settings_before = file_state(storage.SETTINGS_FILE)

    modules = (
        test_detector,
        test_scraper,
        test_storage,
        test_search,
        test_gui,
        test_project,
        test_qa_boundary,
        test_qa_persistence,
        test_qa_stress,
        test_qa_isolation,
    )

    try:
        for module in modules:
            print(f"\n== {module.__name__} ==")
            module.run()
    finally:
        # Put back what was on the clipboard before the tests.
        pyperclip.copy(old_clipboard)

    print("\n== safety ==")
    helpers.check("clipboard restored", pyperclip.paste() == old_clipboard)
    helpers.check("real history.json not changed", file_state(storage.HISTORY_FILE) == history_before)
    helpers.check("real settings.json not changed", file_state(storage.SETTINGS_FILE) == settings_before)

    passed = helpers.results["passed"]
    failed = helpers.results["failed"]
    print(f"\nTOTAL: {passed} passed, {failed} failed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
