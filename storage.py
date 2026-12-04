import json
import os
from datetime import datetime, timedelta

import pandas as pd
from openpyxl.utils import get_column_letter

# Folder where this file lives, so history.json is always in the project folder.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_FILE = os.path.join(BASE_DIR, "history.json")
MAX_ITEMS = 100
MAX_COLUMN_WIDTH = 60
DAY_NAMES = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]  # short Turkish day names, Monday first


def load_history(path=HISTORY_FILE):
    """Load the history list from a JSON file, or return an empty list."""
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except (json.JSONDecodeError, OSError):
        # The file is broken or cannot be read: start with an empty history.
        return []


def save_history(history, path=HISTORY_FILE):
    """Save the history list to a JSON file."""
    with open(path, "w", encoding="utf-8") as file:
        json.dump(history, file, ensure_ascii=False, indent=2)


def create_entry(text, item_type):
    """Create a new history record (a dict with 4 fields)."""
    return {
        "text": text,
        "type": item_type,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "pinned": False,
    }


def add_entry(history, text, item_type):
    """Add text to the top of the history, moving it up if it already exists."""
    for index, entry in enumerate(history):
        if entry["text"] == text:
            # Same text copied again: move the old record to the top.
            old_entry = history.pop(index)
            new_entry = create_entry(text, item_type)
            new_entry["pinned"] = old_entry["pinned"]
            # Keep the downloaded page title, so it is not downloaded again.
            if "title" in old_entry:
                new_entry["title"] = old_entry["title"]
            history.insert(0, new_entry)
            return

    history.insert(0, create_entry(text, item_type))
    trim_history(history)


def trim_history(history):
    """Remove the oldest unpinned records while the list is longer than MAX_ITEMS."""
    while len(history) > MAX_ITEMS:
        # Search from the end (oldest) for a record that is not pinned.
        removed = False
        for index in range(len(history) - 1, -1, -1):
            if not history[index]["pinned"]:
                history.pop(index)
                removed = True
                break
        if not removed:
            # Everything is pinned: nothing can be removed.
            break


def toggle_pin(history, index):
    """Pin the record at the given index, or unpin it if it is already pinned."""
    history[index]["pinned"] = not history[index]["pinned"]


def delete_entry(history, index):
    """Delete the record at the given index."""
    history.pop(index)


def clear_unpinned(history):
    """Return a new list that keeps only the pinned records."""
    return [entry for entry in history if entry["pinned"]]


def count_by_type(history):
    """Count how many records there are for each type."""
    counts = {}
    for entry in history:
        item_type = entry["type"]
        counts[item_type] = counts.get(item_type, 0) + 1
    return counts


def count_by_day(history, days=7, today=None):
    """Return a list of (day_label, count) pairs for the last `days` days including today."""
    end_day = today or datetime.now().date()
    date_list = [end_day - timedelta(days=offset) for offset in range(days - 1, -1, -1)]
    counts = {day: 0 for day in date_list}

    for entry in history:
        try:
            entry_date = datetime.strptime(entry["timestamp"], "%Y-%m-%d %H:%M:%S").date()
        except (ValueError, KeyError, TypeError):
            continue
        if entry_date in counts:
            counts[entry_date] += 1

    return [(f"{DAY_NAMES[day.weekday()]} {day.strftime('%d.%m')}", counts[day]) for day in date_list]


def export_to_excel(history, path):
    """Write the history to an Excel (.xlsx) file using pandas."""
    table = pd.DataFrame(history, columns=["text", "type", "timestamp", "pinned"])

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        table.to_excel(writer, sheet_name="History", index=False)
        sheet = writer.sheets["History"]  # the openpyxl worksheet

        # Make each column as wide as its longest value (max 60 characters).
        for column_number, column in enumerate(sheet.columns, start=1):
            longest = 0
            for cell in column:
                for line in str(cell.value).split("\n"):
                    longest = max(longest, len(line))
            width = min(longest + 2, MAX_COLUMN_WIDTH)
            sheet.column_dimensions[get_column_letter(column_number)].width = width


def run_self_test():
    """Try the storage functions on a separate test file and print the results."""
    test_file = os.path.join(BASE_DIR, "test_history.json")
    test_excel = os.path.join(BASE_DIR, "test_export.xlsx")
    history = []

    add_entry(history, "https://www.python.org", "url")
    add_entry(history, "#ff8800", "color")
    add_entry(history, "Merhaba dünya", "text")
    add_entry(history, "https://www.python.org", "url")  # duplicate: moves to top
    print("After adding (newest first):", [e["text"] for e in history])

    toggle_pin(history, 2)
    print("Pinned record:", history[2]["text"])

    save_history(history, test_file)
    loaded = load_history(test_file)
    print("Saved and loaded the same data:", loaded == history)

    print("Count by type:", count_by_type(history))

    history = clear_unpinned(history)
    print("After clearing unpinned:", [e["text"] for e in history])

    print("Missing file gives empty list:", load_history("no_such_file.json") == [])

    export_to_excel(loaded, test_excel)
    print("Excel file created:", os.path.exists(test_excel))

    # Clean up the test files.
    os.remove(test_file)
    os.remove(test_excel)


if __name__ == "__main__":
    run_self_test()
