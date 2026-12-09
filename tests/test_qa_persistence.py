import json
import os
import tempfile
import tkinter as tk

from helpers import check, close_window, pump

import gui
import storage


def test_history_corruption_recovery():
    """Corrupted, binary, empty, wrong-root, or partially malformed history.json recovers safely."""
    with tempfile.TemporaryDirectory() as folder:
        cases = [
            ("empty.json", b""),
            ("whitespace.json", b"   \n\t  "),
            ("truncated.json", b'[{"text": "hello", "type": "text"'),
            ("binary_garbage.json", b"\xff\xfe\x00\x80\x81invalid-utf8"),
            ("root_dict.json", b'{"text": "not a list"}'),
            ("root_null.json", b"null"),
            ("root_number.json", b"42"),
            ("root_string.json", b'"corrupted"'),
            ("root_bool.json", b"true"),
        ]
        for filename, raw_bytes in cases:
            path = os.path.join(folder, filename)
            with open(path, "wb") as f:
                f.write(raw_bytes)
            check(f"corrupted history ({filename}) -> []", storage.load_history(path) == [])

        # Directory passed where a file is expected (OSError / IsADirectoryError).
        check("history path is directory -> []", storage.load_history(folder) == [])

        # Mixed valid + malformed entries: valid ones recovered, malformed ones dropped/sanitized.
        mixed_path = os.path.join(folder, "mixed.json")
        mixed_data = [
            {"text": "valid record", "type": "text", "timestamp": "2026-12-09 10:00:00", "pinned": True},
            {"text": "missing fields only text"},
            {"text": "https://ok.com", "type": "url", "timestamp": "2026-12-09 09:00:00", "pinned": False, "title": "OK"},
            {"text": "bad title", "type": "url", "timestamp": "2026-12-09 08:00:00", "pinned": 1, "title": 999},
            {"text": 12345, "type": "text", "timestamp": "2026-12-09 07:00:00", "pinned": False},
            {"type": "text", "timestamp": "2026-12-09 06:00:00", "pinned": False},
            None,
            "not a dict",
            99,
        ]
        with open(mixed_path, "w", encoding="utf-8") as f:
            json.dump(mixed_data, f)

        loaded = storage.load_history(mixed_path)
        check("mixed history recovers 4 valid records", len(loaded) == 4)
        check("mixed history keeps valid record intact",
              loaded[0] == {"text": "valid record", "type": "text", "timestamp": "2026-12-09 10:00:00", "pinned": True})
        check("mixed history fills missing fields safely",
              loaded[1] == {"text": "missing fields only text", "type": "text", "timestamp": "", "pinned": False})
        check("mixed history preserves valid title", loaded[2].get("title") == "OK")
        check("mixed history drops non-str title and coerces pinned to bool",
              "title" not in loaded[3] and loaded[3]["pinned"] is True)


def test_settings_corruption_recovery():
    """Corrupted, binary, empty, wrong-root, or partial settings.json recovers to defaults."""
    with tempfile.TemporaryDirectory() as folder:
        cases = [
            ("empty.json", b""),
            ("truncated.json", b'{"max_items": 50'),
            ("binary_garbage.json", b"\xff\xfe\x00\x80invalid-utf8"),
            ("root_list.json", b"[1, 2, 3]"),
            ("root_null.json", b"null"),
            ("root_string.json", b'"oops"'),
        ]
        for filename, raw_bytes in cases:
            path = os.path.join(folder, filename)
            with open(path, "wb") as f:
                f.write(raw_bytes)
            check(f"corrupted settings ({filename}) -> defaults",
                  storage.load_settings(path) == storage.DEFAULT_SETTINGS)

        check("settings path is directory -> defaults",
              storage.load_settings(folder) == storage.DEFAULT_SETTINGS)

        partial_path = os.path.join(folder, "partial.json")
        with open(partial_path, "w", encoding="utf-8") as f:
            json.dump({"max_items": 250, "check_interval_ms": 999999, "extra_unknown_key": "ignored"}, f)
        loaded = storage.load_settings(partial_path)
        check("partial settings keeps valid max_items=250", loaded["max_items"] == 250)
        check("partial settings resets out-of-range check_interval_ms",
              loaded["check_interval_ms"] == storage.CHECK_INTERVAL_MS)
        check("partial settings drops unknown keys", "extra_unknown_key" not in loaded)


def test_read_write_errors_and_atomic_safety():
    """Unwritable paths return False cleanly; interrupted atomic writes preserve previous valid file."""
    with tempfile.TemporaryDirectory() as folder:
        # Non-existent parent directory -> save returns False, does not raise.
        bad_dir_file = os.path.join(folder, "no_such_subdir", "history.json")
        check("save_history to missing dir returns False", storage.save_history([], bad_dir_file) is False)
        check("save_settings to missing dir returns False",
              storage.save_settings(storage.DEFAULT_SETTINGS, bad_dir_file) is False)

        # Target path is a directory -> save returns False, leaves no leftover temp files.
        subdir = os.path.join(folder, "dir_target")
        os.mkdir(subdir)
        check("save_history when target is dir returns False", storage.save_history([], subdir) is False)
        leftovers = [name for name in os.listdir(folder) if name.startswith(".tmp_")]
        check("no temp files left behind after failed save", leftovers == [])

        # Atomic write failure during os.replace keeps previous valid file intact.
        valid_path = os.path.join(folder, "history.json")
        original = [{"text": "keep me", "type": "text", "timestamp": "2026-12-09 10:00:00", "pinned": True}]
        check("initial save_history succeeds", storage.save_history(original, valid_path) is True)

        real_replace = storage.os.replace
        try:
            def failing_replace(src, dst):
                raise OSError("simulated disk full during rename")

            storage.os.replace = failing_replace
            ok = storage.save_history(
                [{"text": "new data", "type": "text", "timestamp": "2026-12-09 11:00:00", "pinned": False}],
                valid_path,
            )
            check("atomic write failure returns False", ok is False)
        finally:
            storage.os.replace = real_replace

        check("previous valid history preserved after failed atomic write",
              storage.load_history(valid_path) == original)
        leftovers_after = [name for name in os.listdir(folder) if name.startswith(".tmp_")]
        check("temp file cleaned up after os.replace error", leftovers_after == [])

        # Read permission error via mocked open -> safe fallback.
        real_open = open

        def failing_open(*args, **kwargs):
            raise PermissionError("access denied")

        storage.open = failing_open
        try:
            check("load_history handles PermissionError -> []", storage.load_history(valid_path) == [])
            check("load_settings handles PermissionError -> defaults",
                  storage.load_settings(valid_path) == storage.DEFAULT_SETTINGS)
        finally:
            del storage.open


def test_unicode_persistence_roundtrip():
    """Turkish characters, emojis, CRLF, quotes, and backslashes survive save/load intact."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "unicode_history.json")
        samples = [
            "İstanbul'da ılık öğle güneşi — ŞĞÜÖÇıİ",
            'Satır 1\r\nSatır 2\t"tırnak" \\ters\\bölü',
            "Emoji test 🚀📌🎨 #ff8800",
        ]
        history = []
        for text in samples:
            storage.add_entry(history, text, "text")
        storage.toggle_pin(history, 1)

        check("unicode save_history returns True", storage.save_history(history, path) is True)
        reloaded = storage.load_history(path)
        check("unicode roundtrip identical", reloaded == history)


def test_gui_survives_disk_corruption_and_write_errors():
    """ClipboardApp boots cleanly from corrupted files and survives disk write errors."""
    saved_originals = {
        "load_history": gui.load_history,
        "save_history": gui.save_history,
        "load_settings": gui.load_settings,
        "save_settings": gui.save_settings,
        "paste": gui.pyperclip.paste,
        "copy": gui.pyperclip.copy,
    }
    with tempfile.TemporaryDirectory() as folder:
        broken_hist = os.path.join(folder, "history.json")
        broken_sett = os.path.join(folder, "settings.json")
        with open(broken_hist, "wb") as f:
            f.write(b"\xff\xfe{broken")
        with open(broken_sett, "wb") as f:
            f.write(b"{broken")

        # Point GUI loaders to broken files, and simulate write failures returning False.
        gui.load_history = lambda: storage.load_history(broken_hist)
        gui.load_settings = lambda: storage.load_settings(broken_sett)
        gui.save_history = lambda history: False
        gui.save_settings = lambda settings: False
        gui.pyperclip.paste = lambda: ""
        gui.pyperclip.copy = lambda text: None

        root = tk.Tk()
        try:
            app = gui.ClipboardApp(root)
            pump(root, 0.1)
            check("app boots with empty history from corrupted history.json", app.history == [])
            check("app boots with default settings from corrupted settings.json",
                  app.settings == storage.DEFAULT_SETTINGS)

            app.add_clipboard_text("disk yazma hatası testi")
            check("app stays alive on save_history failure", len(app.history) == 1)
            check("status warns user when history cannot be saved",
                  "kaydedilemedi" in app.status_label.cget("text"))

            app.apply_settings({"max_items": 50, "max_text_length": 500, "check_interval_ms": 500, "auto_delete_days": 0})
            check("app stays alive on save_settings failure", app.settings["max_items"] == 50)
            check("status warns user when settings cannot be saved",
                  "kaydedilemedi" in app.status_label.cget("text"))
        finally:
            close_window(root)
            gui.load_history = saved_originals["load_history"]
            gui.save_history = saved_originals["save_history"]
            gui.load_settings = saved_originals["load_settings"]
            gui.save_settings = saved_originals["save_settings"]
            gui.pyperclip.paste = saved_originals["paste"]
            gui.pyperclip.copy = saved_originals["copy"]


def run():
    """Run all data persistence and corruption recovery QA tests."""
    test_history_corruption_recovery()
    test_settings_corruption_recovery()
    test_read_write_errors_and_atomic_safety()
    test_unicode_persistence_roundtrip()
    test_gui_survives_disk_corruption_and_write_errors()

