import os
import tempfile
from datetime import date

from helpers import check

import openpyxl
import storage


def test_add_and_duplicate():
    """New records go to the top; copying the same text again moves it up."""
    history = []
    storage.add_entry(history, "a", "text")
    storage.add_entry(history, "b", "text")
    storage.add_entry(history, "a", "text")
    check("duplicate moved to top, no new record", [e["text"] for e in history] == ["a", "b"])
    check("record has 4 fields", sorted(history[0].keys()) == ["pinned", "text", "timestamp", "type"])


def test_title_kept_on_duplicate():
    """A downloaded page title stays in the record when the same URL is copied again."""
    history = []
    storage.add_entry(history, "https://python.org", "url")
    history[0]["title"] = "Python"
    storage.add_entry(history, "başka metin", "text")
    storage.add_entry(history, "https://python.org", "url")
    check("title kept after copying the URL again", history[0].get("title") == "Python")
    check("record without title has no title field", "title" not in history[1])


def test_limit_keeps_pinned():
    """Over MAX_ITEMS, the oldest UNPINNED record is removed, pinned ones stay."""
    history = []
    for number in range(storage.MAX_ITEMS):
        storage.add_entry(history, str(number), "text")
    storage.toggle_pin(history, len(history) - 1)  # pin the oldest ("0")
    storage.add_entry(history, "new", "text")
    texts = [e["text"] for e in history]
    check("length stays at MAX_ITEMS", len(history) == storage.MAX_ITEMS)
    check("pinned oldest record is kept", "0" in texts)
    check("oldest unpinned record is removed", "1" not in texts)


def test_pin_delete_clear():
    """toggle_pin, delete_entry and clear_unpinned change the list correctly."""
    history = []
    for text in ["x", "y", "z"]:
        storage.add_entry(history, text, "text")  # list is now z, y, x
    storage.toggle_pin(history, 1)               # pin "y"
    check("toggle_pin pins", history[1]["pinned"] is True)
    storage.delete_entry(history, 0)             # delete "z"
    check("delete_entry removes", [e["text"] for e in history] == ["y", "x"])
    check("clear_unpinned keeps only pinned", [e["text"] for e in storage.clear_unpinned(history)] == ["y"])


def test_save_and_load():
    """Saved data loads back the same; missing or broken files give an empty list."""
    # A temporary folder is used, so the real history.json is never touched.
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "history.json")
        history = []
        storage.add_entry(history, "İstanbul ışık", "text")
        storage.save_history(history, path)
        check("save + load returns the same data", storage.load_history(path) == history)
        check("missing file -> empty list", storage.load_history(os.path.join(folder, "none.json")) == [])

        broken = os.path.join(folder, "broken.json")
        with open(broken, "w", encoding="utf-8") as file:
            file.write("{ this is not json")
        check("broken file -> empty list", storage.load_history(broken) == [])


def test_count_by_type():
    """count_by_type counts records for each type."""
    history = []
    storage.add_entry(history, "a", "text")
    storage.add_entry(history, "b", "text")
    storage.add_entry(history, "#fff", "color")
    check("counts per type", storage.count_by_type(history) == {"color": 1, "text": 2})


def test_count_by_day():
    """count_by_day counts records per day for the last 7 days, ignoring older ones."""
    today = date(2026, 12, 4)
    empty_result = storage.count_by_day([], days=7, today=today)
    check("empty history gives 7 days", len(empty_result) == 7)
    check("empty history has all zeros", all(count == 0 for _, count in empty_result))
    check("first day label format", empty_result[0][0] == "Cmt 28.11")
    check("today label format", empty_result[-1][0] == "Cum 04.12")

    history = [
        {"text": "old", "type": "text", "timestamp": "2026-11-27 10:00:00", "pinned": False},
        {"text": "mid1", "type": "text", "timestamp": "2026-12-01 09:00:00", "pinned": False},
        {"text": "mid2", "type": "text", "timestamp": "2026-12-01 18:30:00", "pinned": False},
        {"text": "now", "type": "text", "timestamp": "2026-12-04 12:00:00", "pinned": False},
    ]
    counts = dict(storage.count_by_day(history, days=7, today=today))
    check("older than 7 days ignored", sum(counts.values()) == 3)
    check("multiple records on same day", counts["Sal 01.12"] == 2)
    check("today has 1 record", counts["Cum 04.12"] == 1)
    check("day with no records is 0", counts["Çar 02.12"] == 0)


def test_excel_file():
    """The Excel file has the 4 columns, Turkish text and limited column width."""
    history = []
    storage.add_entry(history, "x" * 200, "text")
    storage.add_entry(history, "İstanbul", "text")
    history[0]["title"] = "Sayfa başlığı"  # the title must NOT become a 5th column

    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "export.xlsx")
        storage.export_to_excel(history, path)
        sheet = openpyxl.load_workbook(path)["History"]

    rows = list(sheet.values)
    check("header row", rows[0] == ("text", "type", "timestamp", "pinned"))
    check("Turkish text kept", rows[1][0] == "İstanbul")
    check("column width is at most 60", sheet.column_dimensions["A"].width == storage.MAX_COLUMN_WIDTH)


def test_settings_and_dynamic_limits():
    """Settings save/load cleanly, reject invalid values, and drive dynamic trim/expiry."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "settings.json")
        check("missing settings -> defaults", storage.load_settings(path) == storage.DEFAULT_SETTINGS)

        custom = {"max_items": 25, "max_text_length": 500, "check_interval_ms": 1000, "auto_delete_days": 14}
        storage.save_settings(custom, path)
        check("save + load settings", storage.load_settings(path) == custom)

        broken = os.path.join(folder, "broken_settings.json")
        with open(broken, "w", encoding="utf-8") as file:
            file.write("{ invalid json")
        check("broken settings -> defaults", storage.load_settings(broken) == storage.DEFAULT_SETTINGS)

    sanitized = storage.sanitize_settings({
        "max_items": -5,
        "max_text_length": "abc",
        "check_interval_ms": True,
        "auto_delete_days": 30,
    })
    check("invalid max_items falls back to default", sanitized["max_items"] == storage.MAX_ITEMS)
    check("invalid max_text_length falls back to default", sanitized["max_text_length"] == storage.MAX_TEXT_LENGTH)
    check("bool check_interval_ms rejected", sanitized["check_interval_ms"] == storage.CHECK_INTERVAL_MS)
    check("valid auto_delete_days kept", sanitized["auto_delete_days"] == 30)

    history = []
    for n in range(15):
        storage.add_entry(history, str(n), "text", max_items=10)
    check("dynamic max_items=10 trims list", len(history) == 10)

    today = date(2026, 12, 9)
    dated = [
        {"text": "fresh", "type": "text", "timestamp": "2026-12-08 10:00:00", "pinned": False},
        {"text": "old_unpinned", "type": "text", "timestamp": "2026-11-01 10:00:00", "pinned": False},
        {"text": "old_pinned", "type": "text", "timestamp": "2026-11-01 10:00:00", "pinned": True},
    ]
    check("auto_delete_days=0 keeps all", len(storage.remove_expired(dated, 0, today=today)) == 3)
    kept = [e["text"] for e in storage.remove_expired(dated, 7, today=today)]
    check("expired unpinned removed, pinned kept", kept == ["fresh", "old_pinned"])


def run():
    """Run all storage tests."""
    test_add_and_duplicate()
    test_title_kept_on_duplicate()
    test_limit_keeps_pinned()
    test_pin_delete_clear()
    test_save_and_load()
    test_count_by_type()
    test_count_by_day()
    test_excel_file()
    test_settings_and_dynamic_limits()
