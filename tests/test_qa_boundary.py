import os
import tempfile
import tkinter as tk
from datetime import date

from helpers import check, close_window, pump

import detector
import gui
import openpyxl
import scraper
import storage


def test_settings_boundaries():
    """Settings accept exact min/max bounds and reject below-min, above-max, and invalid types."""
    for key, (low, high) in storage.SETTINGS_LIMITS.items():
        default_val = storage.DEFAULT_SETTINGS[key]

        check(f"settings {key} exact low ({low}) accepted",
              storage.sanitize_settings({key: low})[key] == low)
        check(f"settings {key} exact high ({high}) accepted",
              storage.sanitize_settings({key: high})[key] == high)
        check(f"settings {key} numeric str low ({str(low)!r}) accepted",
              storage.sanitize_settings({key: str(low)})[key] == low)
        check(f"settings {key} below low ({low - 1}) -> default",
              storage.sanitize_settings({key: low - 1})[key] == default_val)
        check(f"settings {key} above high ({high + 1}) -> default",
              storage.sanitize_settings({key: high + 1})[key] == default_val)

    bad_values = [None, "", "   ", "abc", "12.5", True, False, 15.5, float("inf"), float("nan"), [], {}]
    for bad in bad_values:
        sanitized = storage.sanitize_settings({
            "max_items": bad,
            "max_text_length": bad,
            "check_interval_ms": bad,
            "auto_delete_days": bad,
        })
        check(f"settings rejects invalid type/value {bad!r}", sanitized == storage.DEFAULT_SETTINGS)

    for bad_root in (None, [], "string", 123, True, 3.14):
        check(f"settings non-dict root {bad_root!r} -> defaults",
              storage.sanitize_settings(bad_root) == storage.DEFAULT_SETTINGS)


def test_detector_boundaries_and_negative():
    """Detector handles empty inputs, non-string types, and exact length/format boundaries."""
    for empty_or_bad in ("", "   ", "\t\r\n", None, 0, 12345, [], {}, True):
        check(f"detect_type({empty_or_bad!r}) == 'text'", detector.detect_type(empty_or_bad) == "text")
        check(f"is_phone({empty_or_bad!r}) is False", detector.is_phone(empty_or_bad) is False)

    # Hex color length boundaries: only 3 or 6 hex digits allowed.
    color_cases = [
        ("#", "text"),
        ("#12", "text"),
        ("#123", "color"),
        ("#AbC", "color"),
        ("#1234", "text"),
        ("#12345", "text"),
        ("#123456", "color"),
        ("#aBcDeF", "color"),
        ("#1234567", "text"),
        ("#12345g", "text"),
        ("ff8800", "text"),
    ]
    for sample, expected in color_cases:
        check(f"color boundary {sample!r} -> {expected!r}", detector.detect_type(sample) == expected)

    # IBAN boundaries: TR + exactly 24 digits.
    iban_cases = [
        ("TR" + "0" * 23, "text"),
        ("TR" + "0" * 24, "iban"),
        ("tr" + "9" * 24, "iban"),
        ("TR" + "0" * 25, "text"),
        ("DE" + "0" * 24, "text"),
        ("TR33 0006 1005 1978 6457 8413 2A", "text"),
    ]
    for sample, expected in iban_cases:
        check(f"iban boundary {sample[:12]}... (len {len(sample)}) -> {expected!r}",
              detector.detect_type(sample) == expected)

    # Phone boundaries: 10..13 digits, optional Tel:/Telefon: prefix.
    phone_cases = [
        ("1" * 9, "text"),
        ("1" * 10, "phone"),
        ("1" * 13, "phone"),
        ("1" * 14, "text"),
        ("Tel: ", "text"),
        ("Telefon:", "text"),
        ("Tel: " + "5" * 9, "text"),
        ("Tel: " + "5" * 10, "phone"),
        ("Telefon: +" + "9" * 13, "phone"),
        ("Telefon: +" + "9" * 14, "text"),
    ]
    for sample, expected in phone_cases:
        check(f"phone boundary {sample!r} -> {expected!r}", detector.detect_type(sample) == expected)

    # URL & email edge cases.
    url_email_cases = [
        ("http://", "text"),
        ("https://", "text"),
        ("www.", "text"),
        ("https://a.co", "url"),
        ("HTTPS://EXAMPLE.COM/path?q=1", "url"),
        ("https://example.com extra text", "text"),
        ("@domain.com", "text"),
        ("user@", "text"),
        ("user@localhost", "text"),
        ("a@b.c", "email"),
    ]
    for sample, expected in url_email_cases:
        check(f"url/email boundary {sample!r} -> {expected!r}", detector.detect_type(sample) == expected)


def test_storage_boundaries():
    """trim_history, remove_expired, count_by_day, count_by_type, and Excel handle edge bounds."""
    # trim_history with empty, zero, negative, and all-pinned lists.
    empty = []
    storage.trim_history(empty, max_items=0)
    check("trim_history on empty list stays empty", empty == [])

    items = [
        {"text": "a", "type": "text", "timestamp": "2026-12-09 10:00:00", "pinned": False},
        {"text": "b", "type": "text", "timestamp": "2026-12-09 09:00:00", "pinned": True},
        {"text": "c", "type": "text", "timestamp": "2026-12-09 08:00:00", "pinned": False},
    ]
    storage.trim_history(items, max_items=0)
    check("trim_history(max_items=0) keeps only pinned", [e["text"] for e in items] == ["b"])

    neg_items = [
        {"text": "a", "type": "text", "timestamp": "2026-12-09 10:00:00", "pinned": False},
        {"text": "b", "type": "text", "timestamp": "2026-12-09 09:00:00", "pinned": True},
    ]
    storage.trim_history(neg_items, max_items=-10)
    check("trim_history(max_items=-10) safely keeps only pinned", [e["text"] for e in neg_items] == ["b"])

    # remove_expired exact cutoff date boundary & invalid timestamps.
    today = date(2026, 12, 9)
    dated = [
        {"text": "on_cutoff", "type": "text", "timestamp": "2026-12-02 00:00:00", "pinned": False},
        {"text": "one_day_past", "type": "text", "timestamp": "2026-12-01 23:59:59", "pinned": False},
        {"text": "old_pinned", "type": "text", "timestamp": "2020-01-01 00:00:00", "pinned": True},
        {"text": "bad_ts", "type": "text", "timestamp": "not-a-date", "pinned": False},
        {"text": "missing_ts", "type": "text", "pinned": False},
    ]
    kept_7 = [e["text"] for e in storage.remove_expired(dated, 7, today=today)]
    check("remove_expired keeps exact cutoff day, pinned, and malformed timestamps",
          kept_7 == ["on_cutoff", "old_pinned", "bad_ts", "missing_ts"])
    check("remove_expired negative days disables expiry",
          len(storage.remove_expired(dated, -5, today=today)) == len(dated))

    # count_by_day boundary values.
    check("count_by_day(days=0) -> []", storage.count_by_day(dated, days=0, today=today) == [])
    check("count_by_day(days=-3) -> []", storage.count_by_day(dated, days=-3, today=today) == [])
    one_day = storage.count_by_day(
        [{"text": "t", "type": "text", "timestamp": "2026-12-09 12:00:00", "pinned": False},
         {"text": "bad", "type": "text", "timestamp": None, "pinned": False}],
        days=1,
        today=today,
    )
    check("count_by_day(days=1) counts today and skips malformed", len(one_day) == 1 and one_day[0][1] == 1)
    check("count_by_type([]) == {}", storage.count_by_type([]) == {})

    # export_to_excel with empty history produces a valid file with header row only.
    with tempfile.TemporaryDirectory() as folder:
        excel_path = os.path.join(folder, "empty.xlsx")
        storage.export_to_excel([], excel_path)
        rows = list(openpyxl.load_workbook(excel_path)["History"].values)
        check("export_to_excel([]) writes header only", rows == [("text", "type", "timestamp", "pinned")])


def test_scraper_and_search_negative():
    """Scraper and Turkish search helpers handle None, non-str, and empty inputs safely."""
    for bad in (None, 123, [], {}):
        check(f"normalize_url({bad!r}) == ''", scraper.normalize_url(bad) == "")
        check(f"extract_title({bad!r}) is None", scraper.extract_title(bad) is None)
        check(f"turkish_lower({bad!r}) == ''", gui.turkish_lower(bad) == "")
        check(f"turkish_upper({bad!r}) == ''", gui.turkish_upper(bad) == "")
        check(f"matches_search({bad!r}, 'abc') is False", gui.matches_search(bad, "abc") is False)
        check(f"matches_search('abc', {bad!r}) is False", gui.matches_search("abc", bad) is False)

    check("normalize_url('') == ''", scraper.normalize_url("") == "")
    check("normalize_url('   ') == ''", scraper.normalize_url("   ") == "")
    check("normalize_url uppercase WWW", scraper.normalize_url("WWW.TEST.COM") == "https://WWW.TEST.COM")
    check("extract_title(b'') is None", scraper.extract_title(b"") is None)
    check("matches_search('', 'anything') is True", gui.matches_search("", "anything") is True)
    check("matches_search('x', '') is False", gui.matches_search("x", "") is False)


def test_gui_boundary_validation():
    """GUI guards invalid color hex in copy_rgb, out-of-range apply_settings, and dialog validation."""
    saved_originals = {
        "load_history": gui.load_history,
        "save_history": gui.save_history,
        "load_settings": gui.load_settings,
        "save_settings": gui.save_settings,
        "paste": gui.pyperclip.paste,
        "copy": gui.pyperclip.copy,
        "showerror": gui.messagebox.showerror,
    }
    errors = []
    fake_clip = {"text": ""}

    gui.load_history = lambda: [
        {"text": "notacolor", "type": "color", "timestamp": "2026-12-09 10:00:00", "pinned": False},
        {"text": "#12345", "type": "color", "timestamp": "2026-12-09 09:00:00", "pinned": False},
    ]
    gui.save_history = lambda history: True
    gui.load_settings = lambda: dict(storage.DEFAULT_SETTINGS)
    gui.save_settings = lambda settings: True
    gui.pyperclip.paste = lambda: fake_clip["text"]
    gui.pyperclip.copy = lambda text: fake_clip.__setitem__("text", text)
    gui.messagebox.showerror = lambda *args: errors.append(args)

    root = tk.Tk()
    try:
        app = gui.ClipboardApp(root)
        pump(root, 0.1)

        # Invalid color records must not crash copy_rgb().
        for idx in (0, 1):
            app.tree.selection_set(str(idx))
            pump(root, 0.05)
            app.copy_rgb()
            check(f"copy_rgb invalid color idx={idx} shows safe status",
                  app.status_label.cget("text") == "Geçersiz renk kodu")

        # Direct apply_settings with invalid/out-of-bounds values sanitizes cleanly.
        app.apply_settings({"max_items": -99, "max_text_length": 9999999, "check_interval_ms": "bad", "auto_delete_days": 500})
        check("apply_settings sanitizes invalid inputs to defaults", app.settings == storage.DEFAULT_SETTINGS)

        # Settings dialog rejects out-of-range and non-numeric inputs via showerror.
        win = app.open_settings()
        pump(root, 0.05)
        container = win.winfo_children()[0]
        spinboxes = [w for w in container.winfo_children() if w.winfo_class() == "TSpinbox"]
        btn_frame = [w for w in container.winfo_children() if isinstance(w, tk.Widget) and w.winfo_class() == "TFrame"][0]
        save_btn = [b for b in btn_frame.winfo_children() if b.cget("text") == "Kaydet"][0]

        # Test below minimum (max_items = 9)
        spinboxes[0].delete(0, "end")
        spinboxes[0].insert(0, "9")
        errors_before = len(errors)
        save_btn.invoke()
        check("settings dialog rejects below-min max_items=9", len(errors) == errors_before + 1 and win.winfo_exists())

        # Test above maximum (max_items = 1001)
        spinboxes[0].delete(0, "end")
        spinboxes[0].insert(0, "1001")
        errors_before = len(errors)
        save_btn.invoke()
        check("settings dialog rejects above-max max_items=1001", len(errors) == errors_before + 1 and win.winfo_exists())

        # Test empty/non-numeric value
        spinboxes[0].delete(0, "end")
        spinboxes[0].insert(0, "abc")
        errors_before = len(errors)
        save_btn.invoke()
        check("settings dialog rejects non-numeric 'abc'", len(errors) == errors_before + 1 and win.winfo_exists())

        # Test valid boundary save (exact min values)
        for spin, val in zip(spinboxes, ("10", "100", "200", "0")):
            spin.delete(0, "end")
            spin.insert(0, val)
        save_btn.invoke()
        pump(root, 0.05)
        check("settings dialog accepts exact lower bounds and closes",
              not win.winfo_exists() and app.settings == {
                  "max_items": 10,
                  "max_text_length": 100,
                  "check_interval_ms": 200,
                  "auto_delete_days": 0,
              })

        # Text length boundary against new max_text_length=100.
        app.add_clipboard_text("x" * 101)
        check("101 chars rejected at max_text_length=100", "çok uzun" in app.status_label.cget("text"))
        app.add_clipboard_text("y" * 100)
        check("exact 100 chars accepted at max_text_length=100", app.history[0]["text"] == "y" * 100)
    finally:
        close_window(root)
        gui.load_history = saved_originals["load_history"]
        gui.save_history = saved_originals["save_history"]
        gui.load_settings = saved_originals["load_settings"]
        gui.save_settings = saved_originals["save_settings"]
        gui.pyperclip.paste = saved_originals["paste"]
        gui.pyperclip.copy = saved_originals["copy"]
        gui.messagebox.showerror = saved_originals["showerror"]


def run():
    """Run all boundary and negative QA tests."""
    test_settings_boundaries()
    test_detector_boundaries_and_negative()
    test_storage_boundaries()
    test_scraper_and_search_negative()
    test_gui_boundary_validation()

