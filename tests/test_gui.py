import os
import tempfile
import tkinter as tk

from helpers import check, close_window, pump, wait_until

import openpyxl
import pyperclip
import gui

# Things the fake dialogs and browser remember, so the tests can check them.
fake = {"opened_urls": [], "errors": [], "save_path": ""}


def sample_history():
    """Return a new list of sample records used instead of the real history.json."""
    return [
        {"text": "https://example.com", "type": "url", "timestamp": "2026-12-04 10:00:00", "pinned": False},
        {"text": "#ff8800", "type": "color", "timestamp": "2026-12-04 09:00:00", "pinned": False},
        {"text": "notacolor", "type": "color", "timestamp": "2026-12-04 08:00:00", "pinned": False},
        {"text": "Python dersi\r\nikinci satır", "type": "text", "timestamp": "2026-12-04 07:00:00", "pinned": False},
        {"text": "print('PYTHON')", "type": "code", "timestamp": "2026-12-04 06:00:00", "pinned": False},
    ]


def use_fakes():
    """Replace file saving, dialogs and the browser with harmless fake versions."""
    gui.load_history = sample_history
    gui.save_history = lambda history: None  # never write the real history.json
    gui.messagebox.askyesno = lambda *args: True
    gui.messagebox.showerror = lambda *args: fake["errors"].append(args)
    gui.webbrowser.open = lambda url: fake["opened_urls"].append(url)
    gui.filedialog.asksaveasfilename = lambda **kwargs: fake["save_path"]


def make_app():
    """Create a window with the app and let it start."""
    root = tk.Tk()
    app = gui.ClipboardApp(root)
    pump(root, 0.2)
    return root, app


def select(app, index):
    """Select the row that shows history[index]."""
    app.tree.selection_set(str(index))
    pump(app.root, 0.1)


def visible_texts(app):
    """Return the texts of the rows that are visible in the table."""
    return [app.history[int(row)]["text"] for row in app.tree.get_children()]


def status(app):
    """Return the text in the status bar."""
    return app.status_label.cget("text")


# ----------------------------------------------------------------------
# Step 3: clipboard watching
# ----------------------------------------------------------------------

def test_clipboard_watching():
    """Startup text is skipped; new clipboard text is added on top with its type."""
    pyperclip.copy("baslangic metni")
    root, app = make_app()
    try:
        check("clipboard text at startup is not added", len(app.history) == 5)
        pyperclip.copy("https://yeni-site.com")
        added = wait_until(root, lambda: app.history[0]["text"] == "https://yeni-site.com")
        check("new clipboard text added on top", added)
        check("new record type is url", app.history[0]["type"] == "url")
        check("new row shown in the table", "https://yeni-site.com" in visible_texts(app))
    finally:
        close_window(root)


def test_make_preview():
    """Preview shows only the first line (also with \\r\\n) and is cut to 60 chars."""
    root, app = make_app()
    try:
        check("first line only with \\r\\n", app.make_preview("satir1\r\nsatir2") == "satir1")
        check("empty text gives empty preview", app.make_preview("   ") == "")
        check("long line is cut", app.make_preview("a" * 100) == "a" * 60 + "...")
    finally:
        close_window(root)


# ----------------------------------------------------------------------
# Step 4: buttons, detail panel, shortcuts, status bar
# ----------------------------------------------------------------------

def test_buttons_without_selection():
    """Buttons do not crash when nothing is selected; the status bar asks to select."""
    root, app = make_app()
    try:
        for action in (app.copy_selected, app.toggle_pin_selected, app.delete_selected):
            action()
            check(f"{action.__name__} without selection", status(app) == "Önce bir kayıt seç")
    finally:
        close_window(root)


def test_detail_panel():
    """URL enables the browser button; colors show a box; a bad color does not crash."""
    root, app = make_app()
    try:
        select(app, 0)
        check("url: full text shown", app.detail_text.get("1.0", "end-1c") == "https://example.com")
        check("url: open button enabled", str(app.open_button.cget("state")) == "normal")
        app.open_url()
        check("url: browser opened", fake["opened_urls"][-1] == "https://example.com")

        select(app, 1)
        check("color: box visible", app.color_box.winfo_ismapped())
        check("color: box has that color", app.color_box.cget("bg") == "#ff8800")
        check("color: open button disabled", str(app.open_button.cget("state")) == "disabled")

        select(app, 2)
        check("invalid color: box hidden, no crash", not app.color_box.winfo_ismapped())
    finally:
        close_window(root)


def test_shortcuts_and_copy():
    """Enter copies the selected record; the copied text is not added again."""
    root, app = make_app()
    try:
        check("double click is bound", app.tree.bind("<Double-1>") != "")
        select(app, 0)
        app.tree.focus_force()
        app.tree.event_generate("<Return>")
        copied = wait_until(root, lambda: pyperclip.paste() == "https://example.com")
        check("Enter copies to clipboard", copied)
        check("status says Kopyalandı", status(app) == "Kopyalandı")
        pump(root, 0.7)
        check("copied text is not added again", len(app.history) == 5)

        select(app, 3)
        app.tree.event_generate("<Delete>")
        pump(root, 0.1)
        check("Delete key removes the record", "Python dersi\r\nikinci satır" not in visible_texts(app))
        check("status says Silindi", status(app) == "Silindi")
        check("detail panel cleared after delete", app.detail_text.get("1.0", "end-1c") == "")
    finally:
        close_window(root)


def test_pin_and_clear():
    """Pinned record goes to the top and stays selected; Temizle keeps pinned only."""
    root, app = make_app()
    try:
        select(app, 1)
        app.toggle_pin_selected()
        check("status says Sabitlendi", status(app) == "Sabitlendi")
        check("pinned row is first", visible_texts(app)[0] == "#ff8800")
        check("selection kept after pin", app.get_selected_entry()["text"] == "#ff8800")

        app.clear_history()
        check("clear keeps only pinned", [e["text"] for e in app.history] == ["#ff8800"])
    finally:
        close_window(root)


def test_selection_kept_after_new_copy():
    """When new text arrives, the same record stays selected (indexes shift)."""
    root, app = make_app()
    try:
        select(app, 0)
        pyperclip.copy("yeni gelen metin")
        wait_until(root, lambda: app.history[0]["text"] == "yeni gelen metin")
        check("selection still on the same record", app.get_selected_entry()["text"] == "https://example.com")
    finally:
        close_window(root)


def test_status_clears():
    """A status message disappears after 3 seconds."""
    root, app = make_app()
    try:
        app.show_status("deneme")
        check("message shown", status(app) == "deneme")
        pump(root, 3.3)
        check("message cleared after 3 s", status(app) == "")
    finally:
        close_window(root)


# ----------------------------------------------------------------------
# Step 5: search and type filter
# ----------------------------------------------------------------------

def test_search_and_filter():
    """Search box and type filter work alone and together; the counter updates."""
    root, app = make_app()
    try:
        check("counter shows 5 / 5", app.count_label.cget("text") == "5 / 5 kayıt")

        app.search_var.set("python")
        pump(root, 0.1)
        check("search 'python' finds 2 records", sorted(visible_texts(app)) ==
              sorted(["Python dersi\r\nikinci satır", "print('PYTHON')"]))
        check("counter shows 2 / 5", app.count_label.cget("text") == "2 / 5 kayıt")

        app.type_var.set("code")
        app.on_filter_change()
        check("search + type code -> 1 record", visible_texts(app) == ["print('PYTHON')"])

        app.search_var.set("")
        app.type_var.set("color")
        app.on_filter_change()
        check("type color -> 2 records", visible_texts(app) == ["#ff8800", "notacolor"])
    finally:
        close_window(root)


def test_filter_hides_selection():
    """A selected record that is filtered out is unselected and details are cleared."""
    root, app = make_app()
    try:
        select(app, 0)
        app.search_var.set("example")
        pump(root, 0.1)
        check("selection kept when still visible", app.get_selected_entry()["text"] == "https://example.com")
        app.search_var.set("bulunmayan-kelime")
        pump(root, 0.1)
        check("no rows for unknown word", visible_texts(app) == [])
        check("details cleared", app.detail_text.get("1.0", "end-1c") == "")
    finally:
        close_window(root)


def test_turkish_search_box():
    """The search box uses both Turkish and normal lowercase rules."""
    root, app = make_app()
    try:
        for text in ["İstanbul", "IŞIK", "AHMET@GMAIL.COM", "IMPORT", "kir lekesi", "sıkı"]:
            app.history.append({"text": text, "type": "text", "timestamp": "2026-12-04 01:00:00", "pinned": False})
        cases = [
            ("istanbul", ["İstanbul"]),
            ("ışık", ["IŞIK"]),
            ("gmail", ["AHMET@GMAIL.COM"]),
            ("import", ["IMPORT"]),
            ("kır", []),
            ("siki", []),
        ]
        for query, expected in cases:
            app.search_var.set(query)
            pump(root, 0.05)
            check(f"search box {query!r} -> {expected}", visible_texts(app) == expected)
    finally:
        close_window(root)


# ----------------------------------------------------------------------
# Step 6: Excel button
# ----------------------------------------------------------------------

def test_excel_button():
    """Export works; Cancel does nothing; a locked file shows an error; empty history is handled."""
    root, app = make_app()
    folder = tempfile.TemporaryDirectory()
    try:
        fake["save_path"] = os.path.join(folder.name, "pano.xlsx")
        app.export_excel()
        check("Excel file created", os.path.exists(fake["save_path"]))
        rows = list(openpyxl.load_workbook(fake["save_path"])["History"].values)
        check("Excel has header + 5 records", len(rows) == 6)
        check("status shows file name", status(app) == "Excel'e aktarıldı: pano.xlsx")

        app.clear_status()
        fake["save_path"] = ""  # user pressed Cancel
        app.export_excel()
        check("Cancel: nothing happens", status(app) == "")

        # Pretend the file is open in Excel.
        def locked_file(history, path):
            raise PermissionError("file is open")
        original = gui.export_to_excel
        gui.export_to_excel = locked_file
        fake["save_path"] = os.path.join(folder.name, "acik.xlsx")
        errors_before = len(fake["errors"])
        app.export_excel()
        gui.export_to_excel = original
        check("locked file: error shown, no crash", len(fake["errors"]) == errors_before + 1)

        app.history = []
        app.export_excel()
        check("empty history: message shown", status(app) == "Aktarılacak kayıt yok")
    finally:
        close_window(root)
        folder.cleanup()


# ----------------------------------------------------------------------
# Step 7: statistics chart
# ----------------------------------------------------------------------

def test_stats_chart():
    """The chart window opens with one bar per type, biggest on top; empty history is handled."""
    root, app = make_app()
    try:
        figure = app.show_stats()
        pump(root, 0.2)
        windows = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        check("stats window opened", len(windows) == 1)

        chart = figure.axes[0]
        labels = [label.get_text() for label in chart.get_yticklabels()]
        widths = [bar.get_width() for bar in chart.patches]
        # Sample history: color 2, url 1, text 1, code 1 -> 4 bars.
        check("one bar per type", len(chart.patches) == 4)
        check("biggest bar (color = 2) is on top", labels[-1] == "color" and widths[-1] == 2)
        check("title shows the total", "toplam 5" in chart.get_title(loc="left"))

        app.history = []
        check("empty history: no window", app.show_stats() is None)
        check("empty history: message shown", status(app) == "Grafik için kayıt yok")
    finally:
        close_window(root)


def run():
    """Run all GUI tests."""
    use_fakes()
    test_clipboard_watching()
    test_make_preview()
    test_buttons_without_selection()
    test_detail_panel()
    test_shortcuts_and_copy()
    test_pin_and_clear()
    test_selection_kept_after_new_copy()
    test_status_clears()
    test_search_and_filter()
    test_filter_hides_selection()
    test_turkish_search_box()
    test_excel_button()
    test_stats_chart()
