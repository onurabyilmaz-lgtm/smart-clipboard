import hashlib
import os
import tempfile
import tkinter as tk

from helpers import check, close_window, pump, wait_until

import gui
import openpyxl
import pyperclip
import storage


class FakeClipboard:
    """In-memory clipboard mock with optional failure injection for cross-platform isolation."""

    def __init__(self, initial=""):
        self.value = initial
        self.paste_error = None
        self.copy_error = None
        self.copy_calls = []

    def paste(self):
        if self.paste_error is not None:
            raise self.paste_error
        return self.value

    def copy(self, text):
        if self.copy_error is not None:
            raise self.copy_error
        self.value = text
        self.copy_calls.append(text)


def file_fingerprint(path):
    """Return (exists, mtime, sha256) to verify real project files are never touched."""
    if not os.path.exists(path):
        return (False, None, None)
    with open(path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    return (True, os.path.getmtime(path), digest)


def test_cross_platform_clipboard_and_os_behaviors():
    """Simulate Linux/Wayland None/PyperclipException, Windows CRLF/locked clipboard, and macOS."""
    saved = {
        "load_history": gui.load_history,
        "save_history": gui.save_history,
        "load_settings": gui.load_settings,
        "save_settings": gui.save_settings,
        "paste": gui.pyperclip.paste,
        "copy": gui.pyperclip.copy,
        "showerror": gui.messagebox.showerror,
        "saveas": gui.filedialog.asksaveasfilename,
        "export": gui.export_to_excel,
    }
    clip = FakeClipboard(initial=None)  # Simulates Linux/Wayland image/empty returning None
    errors = []

    gui.load_history = lambda: []
    gui.save_history = lambda history: True
    gui.load_settings = lambda: dict(storage.DEFAULT_SETTINGS, check_interval_ms=200)
    gui.save_settings = lambda settings: True
    gui.pyperclip.paste = clip.paste
    gui.pyperclip.copy = clip.copy
    gui.messagebox.showerror = lambda *args: errors.append(args)

    root = tk.Tk()
    try:
        app = gui.ClipboardApp(root)
        pump(root, 0.1)
        check("Linux/Wayland paste() -> None handled safely at startup", app.last_text == "" and app.history == [])

        # Simulate clipboard locked by another process (Windows RDP / headless Linux xclip missing).
        clip.paste_error = pyperclip.PyperclipException("clipboard busy")
        check("read_clipboard catches PyperclipException", app.read_clipboard() == "")
        clip.paste_error = OSError("xclip not found")
        check("read_clipboard catches OSError", app.read_clipboard() == "")
        clip.paste_error = None

        # Simulate Windows CRLF multiline clipboard content.
        clip.value = "Windows Satır 1\r\nWindows Satır 2\r\n"
        added_win = wait_until(root, lambda: len(app.history) == 1, timeout=1.5)
        check("Windows CRLF clipboard ingested via mocked polling", added_win)
        check("Windows CRLF preview extracts clean first line",
              app.make_preview(app.history[0]["text"]) == "Windows Satır 1")

        # Simulate macOS/Unix LF multiline content.
        clip.value = "macOS Satır 1\nmacOS Satır 2"
        added_mac = wait_until(root, lambda: len(app.history) == 2, timeout=1.5)
        check("macOS/Unix LF clipboard ingested via mocked polling", added_mac)
        check("macOS/Unix LF preview extracts clean first line",
              app.make_preview(app.history[0]["text"]) == "macOS Satır 1")

        # Simulate locked clipboard during copy actions -> no crash, friendly status message.
        app.tree.selection_set("0")
        pump(root, 0.05)
        clip.copy_error = pyperclip.PyperclipException("OpenClipboard failed")
        app.copy_selected()
        check("copy_selected catches PyperclipException safely",
              app.status_label.cget("text") == "Panoya kopyalanamadı")
        app.copy_uppercase()
        check("copy_uppercase catches PyperclipException safely",
              app.status_label.cget("text") == "Panoya kopyalanamadı")
        clip.copy_error = None

        # Simulate OSError during Excel export (e.g., read-only filesystem / invalid drive).
        gui.filedialog.asksaveasfilename = lambda **kwargs: "/nonexistent_drive/out.xlsx"
        gui.export_to_excel = lambda records, path: (_ for _ in ()).throw(OSError("read-only filesystem"))
        errors_before = len(errors)
        app.export_excel()
        check("export_excel catches generic OSError and alerts user", len(errors) == errors_before + 1)
    finally:
        close_window(root)
        gui.load_history = saved["load_history"]
        gui.save_history = saved["save_history"]
        gui.load_settings = saved["load_settings"]
        gui.save_settings = saved["save_settings"]
        gui.pyperclip.paste = saved["paste"]
        gui.pyperclip.copy = saved["copy"]
        gui.messagebox.showerror = saved["showerror"]
        gui.filedialog.asksaveasfilename = saved["saveas"]
        gui.export_to_excel = saved["export"]


def test_full_isolated_e2e_lifecycle():
    """End-to-end app lifecycle using 100% isolated temp files & fake clipboard, zero real side effects."""
    real_history_before = file_fingerprint(storage.HISTORY_FILE)
    real_settings_before = file_fingerprint(storage.SETTINGS_FILE)
    real_clipboard_before = pyperclip.paste()

    saved = {
        "load_history": gui.load_history,
        "save_history": gui.save_history,
        "load_settings": gui.load_settings,
        "save_settings": gui.save_settings,
        "paste": gui.pyperclip.paste,
        "copy": gui.pyperclip.copy,
        "webbrowser_open": gui.webbrowser.open,
        "fetch_title": gui.fetch_title,
        "which": gui.shutil.which,
        "popen": gui.subprocess.Popen,
        "askyesnocancel": gui.messagebox.askyesnocancel,
        "saveas": gui.filedialog.asksaveasfilename,
    }

    with tempfile.TemporaryDirectory() as folder:
        temp_history_path = os.path.join(folder, "history.json")
        temp_settings_path = os.path.join(folder, "settings.json")
        temp_excel_path = os.path.join(folder, "e2e_export.xlsx")

        clip = FakeClipboard(initial="startup-ignored-text")
        opened_urls = []
        vscode_files = []

        gui.load_history = lambda: storage.load_history(temp_history_path)
        gui.save_history = lambda h: storage.save_history(h, temp_history_path)
        gui.load_settings = lambda: storage.load_settings(temp_settings_path)
        gui.save_settings = lambda s: storage.save_settings(s, temp_settings_path)
        gui.pyperclip.paste = clip.paste
        gui.pyperclip.copy = clip.copy
        gui.webbrowser.open = lambda url: opened_urls.append(url)
        gui.fetch_title = lambda url: "Python Resmi Sitesi"
        gui.shutil.which = lambda cmd: "/fake/bin/code"
        gui.subprocess.Popen = lambda args, *a, **kw: vscode_files.append(args[1])
        gui.messagebox.askyesnocancel = lambda *args: True
        gui.filedialog.asksaveasfilename = lambda **kwargs: temp_excel_path

        # Session 1: boot, ingest all 7 types, smart actions, pause/resume, settings, export, close.
        root1 = tk.Tk()
        try:
            app1 = gui.ClipboardApp(root1)
            app1.settings["check_interval_ms"] = 200  # keep test snappy
            pump(root1, 0.1)
            check("E2E: startup clipboard ignored, starts empty", app1.history == [])

            samples = [
                ("https://www.python.org", "url"),
                ("dev@ornek.com", "email"),
                ("#0f8", "color"),
                ("TR33 0006 1005 1978 6457 8413 26", "iban"),
                ("+90 532 123 45 67", "phone"),
                ("def selam():\n    return 'merhaba'", "code"),
                ("istanbul ışık", "text"),
            ]
            for expected_count, (sample_text, expected_type) in enumerate(samples, start=1):
                clip.value = sample_text
                ok = wait_until(root1, lambda c=expected_count: len(app1.history) == c, timeout=1.5)
                check(f"E2E: polled and typed {expected_type}",
                      ok and app1.history[0]["type"] == expected_type)

            # Find URL index (oldest = 6), fetch title, pin it.
            url_idx = next(i for i, e in enumerate(app1.history) if e["type"] == "url")
            app1.tree.selection_set(str(url_idx))
            pump(root1, 0.05)
            app1.fetch_selected_title()
            check("E2E: URL title fetched and stored", app1.history[url_idx].get("title") == "Python Resmi Sitesi")
            app1.open_url()
            check("E2E: URL opened via fake browser", opened_urls[-1] == "https://www.python.org")
            app1.toggle_pin_selected()
            check("E2E: URL pinned to top of table", app1.history[int(app1.tree.get_children()[0])]["type"] == "url")

            # Execute smart actions (all routed through FakeClipboard & mocks).
            def select_by_type(t):
                idx = next(i for i, e in enumerate(app1.history) if e["type"] == t)
                app1.tree.selection_set(str(idx))
                pump(root1, 0.05)

            select_by_type("color")
            app1.copy_rgb()
            check("E2E: short hex #0f8 -> rgb(0, 255, 136)", clip.value == "rgb(0, 255, 136)")

            select_by_type("iban")
            app1.copy_iban_compact()
            check("E2E: compact IBAN copied to fake clipboard", clip.value == "TR330006100519786457841326")

            select_by_type("phone")
            app1.copy_phone_digits()
            check("E2E: phone digits copied to fake clipboard", clip.value == "905321234567")

            select_by_type("text")
            app1.copy_uppercase()
            check("E2E: Turkish uppercase copied to fake clipboard", clip.value == "İSTANBUL IŞIK")

            select_by_type("email")
            app1.send_email()
            check("E2E: mailto opened via fake browser", opened_urls[-1] == "mailto:dev@ornek.com")

            select_by_type("code")
            app1.open_in_vscode()
            check("E2E: VS Code temp .py file created",
                  len(vscode_files) == 1 and vscode_files[0].endswith(".py") and os.path.exists(vscode_files[0]))

            # Next poll must NOT re-ingest what smart action wrote to clipboard.
            count_before_poll = len(app1.history)
            pump(root1, 0.35)
            check("E2E: self-copied smart output not re-added", len(app1.history) == count_before_poll)

            # Pause -> secret password ignored -> resume -> password still skipped -> new item added.
            app1.toggle_pause()
            clip.value = "SuperSecretPassword!99"
            pump(root1, 0.35)
            check("E2E: secret ignored while paused", len(app1.history) == count_before_poll)
            app1.toggle_pause()
            pump(root1, 0.35)
            check("E2E: secret skipped after resume", len(app1.history) == count_before_poll)

            # Apply custom settings and persist.
            app1.apply_settings({
                "max_items": 20,
                "max_text_length": 5000,
                "check_interval_ms": 300,
                "auto_delete_days": 30,
            })

            # Filter and export only visible records to temp Excel.
            app1.type_var.set("url")
            app1.on_filter_change()
            app1.export_excel()
            excel_rows = list(openpyxl.load_workbook(temp_excel_path)["History"].values)
            check("E2E: filtered Excel export has header + 1 URL row",
                  len(excel_rows) == 2 and excel_rows[1][0] == "https://www.python.org")

            # Close Session 1 properly via on_close().
            app1.on_close()
            check("E2E: VS Code temp file cleaned on close", not os.path.exists(vscode_files[0]))
        except Exception:
            if root1.winfo_exists():
                close_window(root1)
            raise

        # Session 2: boot fresh instance from the temp files and verify full state restoration.
        root2 = tk.Tk()
        try:
            app2 = gui.ClipboardApp(root2)
            pump(root2, 0.1)
            check("E2E Session 2: restored all 7 records from temp history.json", len(app2.history) == 7)
            restored_url = next(e for e in app2.history if e["type"] == "url")
            check("E2E Session 2: restored pinned flag and URL title",
                  restored_url["pinned"] is True and restored_url.get("title") == "Python Resmi Sitesi")
            check("E2E Session 2: restored custom settings from temp settings.json",
                  app2.settings == {
                      "max_items": 20,
                      "max_text_length": 5000,
                      "check_interval_ms": 300,
                      "auto_delete_days": 30,
                  })
        finally:
            close_window(root2)
            gui.load_history = saved["load_history"]
            gui.save_history = saved["save_history"]
            gui.load_settings = saved["load_settings"]
            gui.save_settings = saved["save_settings"]
            gui.pyperclip.paste = saved["paste"]
            gui.pyperclip.copy = saved["copy"]
            gui.webbrowser.open = saved["webbrowser_open"]
            gui.fetch_title = saved["fetch_title"]
            gui.shutil.which = saved["which"]
            gui.subprocess.Popen = saved["popen"]
            gui.messagebox.askyesnocancel = saved["askyesnocancel"]
            gui.filedialog.asksaveasfilename = saved["saveas"]

    check("E2E isolation: real clipboard untouched", pyperclip.paste() == real_clipboard_before)
    check("E2E isolation: real history.json fingerprint unchanged",
          file_fingerprint(storage.HISTORY_FILE) == real_history_before)
    check("E2E isolation: real settings.json fingerprint unchanged",
          file_fingerprint(storage.SETTINGS_FILE) == real_settings_before)


def run():
    """Run all cross-platform and mock isolation E2E QA tests."""
    test_cross_platform_clipboard_and_os_behaviors()
    test_full_isolated_e2e_lifecycle()
