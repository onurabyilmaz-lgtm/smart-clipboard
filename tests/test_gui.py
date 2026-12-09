import os
import subprocess
import sys
import tempfile
import tkinter as tk

from helpers import PROJECT_DIR, check, close_window, pump, wait_until

import openpyxl
import pyperclip
import requests
import gui
from scraper import TitleError

# Things the fake dialogs and browser remember, so the tests can check them.
# "export_choice" is the fake answer to "only visible records?" (True/False/None).
fake = {"opened_urls": [], "errors": [], "save_path": "", "export_choice": True, "saved": [], "settings": []}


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
    # Never write the real history.json; only remember how many records were "saved".
    gui.save_history = lambda history: fake["saved"].append(len(history))
    gui.load_settings = lambda: dict(gui.DEFAULT_SETTINGS)
    gui.save_settings = lambda settings: fake["settings"].append(dict(settings))
    gui.messagebox.askyesno = lambda *args: True
    gui.messagebox.askyesnocancel = lambda *args: fake["export_choice"]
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


def fake_fetch(answer, calls):
    """Return a fake fetch_title that remembers each URL and returns or raises answer."""
    def fetch(url):
        calls.append(url)
        if isinstance(answer, Exception):
            raise answer
        return answer
    return fetch


def test_title_button():
    """"Başlığı getir": only for URLs, saves and shows the title, errors only change the status bar."""
    real_fetch = gui.fetch_title
    calls = []
    root, app = make_app()
    try:
        check("title: button disabled without selection", str(app.title_button.cget("state")) == "disabled")
        select(app, 1)
        check("title: button disabled for colors", str(app.title_button.cget("state")) == "disabled")
        app.fetch_selected_title()
        check("title: non-URL asks for a URL", status(app) == "Önce bir URL kaydı seç")

        select(app, 0)
        check("title: button enabled for URLs", str(app.title_button.cget("state")) == "normal")
        check("title: no title line at the start", not app.title_label.winfo_ismapped())

        # Error cases: the app does not crash, shows a message and saves nothing.
        connect_timeout = requests.exceptions.ConnectTimeout("connect timeout")
        not_found = requests.HTTPError("404", response=type("R", (), {"status_code": 404})())
        errors = [
            (requests.ConnectionError("no internet"), "Bağlantı kurulamadı"),
            (requests.Timeout("read timeout"), "Zaman aşımı"),
            (connect_timeout, "Zaman aşımı"),  # is also a ConnectionError
            (not_found, "(404)"),
            (TitleError("Sayfada başlık bulunamadı"), "Sayfada başlık bulunamadı"),
            (TitleError("Bu adres bir HTML sayfası değil"), "HTML sayfası değil"),
            (requests.exceptions.InvalidURL("bad url"), "Başlık alınamadı"),
        ]
        saved_before = len(fake["saved"])
        for error, message in errors:
            gui.fetch_title = fake_fetch(error, calls)
            app.fetch_selected_title()
            check(f"title error {type(error).__name__}: '{message}' in status", message in status(app))
        check("title errors: nothing saved", len(fake["saved"]) == saved_before)
        check("title errors: no title in the record", "title" not in app.history[0])
        check("title errors: normal cursor again", app.root.cget("cursor") == "")

        # Success: title saved in the record and shown above the text.
        gui.fetch_title = fake_fetch("Örnek Site", calls)
        app.fetch_selected_title()
        pump(root, 0.1)
        check("title: fetched with the record's URL", calls[-1] == "https://example.com")
        check("title: saved in the record", app.history[0]["title"] == "Örnek Site")
        check("title: history saved", len(fake["saved"]) == saved_before + 1)
        check("title: status message", status(app) == "Başlık getirildi")
        check("title: line shown", app.title_label.winfo_ismapped())
        check("title: line text", app.title_label.cget("text") == "Başlık: Örnek Site")
        check("title: detail text unchanged", app.detail_text.get("1.0", "end-1c") == "https://example.com")

        # Second press: no new download.
        count = len(calls)
        app.fetch_selected_title()
        check("title: not downloaded again", len(calls) == count)
        check("title: 'already saved' message", status(app) == "Başlık zaten kayıtlı")

        # Other record hides the line; coming back shows it again ABOVE the text.
        select(app, 3)
        check("title: hidden for a record without title", not app.title_label.winfo_ismapped())
        select(app, 0)
        check("title: shown again", app.title_label.winfo_ismapped())
        check("title: above the text", app.title_label.winfo_y() < app.detail_text.winfo_y())

        # A very long title is cut, but the full title is kept in the record.
        app.history[0]["title"] = "u" * 200
        app.show_details(app.history[0])
        check("title: long title cut", app.title_label.cget("text") == "Başlık: " + "u" * gui.TITLE_LENGTH + "...")
    finally:
        gui.fetch_title = real_fetch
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
        check("status shows count and file name", status(app) == "Excel'e aktarıldı (5 kayıt): pano.xlsx")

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

        radios = [w for w in windows[0].winfo_children()[0].winfo_children() if w.winfo_class() == "TRadiobutton"]
        check("two chart mode radiobuttons", len(radios) == 2)
        radios[1].invoke()
        pump(root, 0.1)
        windows_after = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        check("switching chart stays in same window", len(windows_after) == 1)
        day_chart = figure.axes[0]
        check("7-day chart has 7 bars", len(day_chart.patches) == 7)

        app.history = []
        check("empty history: no window", app.show_stats() is None)
        check("empty history: message shown", status(app) == "Grafik için kayıt yok")
    finally:
        close_window(root)


# ----------------------------------------------------------------------
# Step 8: pause, long text, closing, window size, Excel question
# ----------------------------------------------------------------------

def test_pause():
    """While paused nothing is saved; the status stays; text copied during pause is skipped."""
    root, app = make_app()
    try:
        app.toggle_pause()
        check("button says 'Devam et'", app.pause_button.cget("text") == "Devam et")
        check("status shows paused text", status(app) == gui.PAUSED_TEXT)

        pyperclip.copy("gizli sifre 123")
        pump(root, 1.0)
        check("nothing saved while paused", len(app.history) == 5)

        app.show_status("kısa mesaj")
        pump(root, 3.3)
        check("paused text comes back after a message", status(app) == gui.PAUSED_TEXT)

        app.toggle_pause()
        pump(root, 1.0)
        check("button says 'Duraklat' again", app.pause_button.cget("text") == "Duraklat")
        check("text copied during pause is not added", len(app.history) == 5)

        pyperclip.copy("devam sonrası metin")
        added = wait_until(root, lambda: app.history[0]["text"] == "devam sonrası metin")
        check("new text is saved after resume", added)
    finally:
        close_window(root)


def test_long_text():
    """Texts longer than MAX_TEXT_LENGTH are not saved and a warning is shown."""
    root, app = make_app()
    try:
        too_long = "a" * (gui.MAX_TEXT_LENGTH + 1)
        pyperclip.copy(too_long)
        warned = wait_until(root, lambda: "çok uzun" in status(app))
        check("long text: warning shown", warned)
        check("long text: warning text",
              status(app) == f"Metin çok uzun ({gui.MAX_TEXT_LENGTH + 1} karakter), kaydedilmedi")
        check("long text: not saved", len(app.history) == 5)

        exactly_max = "b" * gui.MAX_TEXT_LENGTH
        pyperclip.copy(exactly_max)
        added = wait_until(root, lambda: app.history[0]["text"] == exactly_max)
        check("text of exactly MAX_TEXT_LENGTH is saved", added)
    finally:
        close_window(root)


def test_min_size():
    """The window cannot get smaller than the minimum; buttons and details stay visible."""
    root, app = make_app()
    try:
        root.geometry("300x200")
        pump(root, 0.3)
        check("width not below minimum", root.winfo_width() >= gui.MIN_WIDTH)
        check("height not below minimum", root.winfo_height() >= gui.MIN_HEIGHT)

        window_bottom = root.winfo_height()
        detail_bottom = app.detail_frame.winfo_y() + app.detail_frame.winfo_height()
        check("detail panel fully inside the window", detail_bottom <= window_bottom)
        check("buttons visible", app.button_frame.winfo_ismapped() and app.button_frame.winfo_height() > 20)

        # Every button must fit inside the button row (nothing cut off on the right).
        row_width = app.button_frame.winfo_width()
        buttons = app.button_frame.winfo_children()
        check("all buttons fit in the row", all(b.winfo_x() + b.winfo_width() <= row_width for b in buttons))
        check("pause button visible", app.pause_button.winfo_ismapped())
        check("table still has room", app.tree.winfo_height() > 60)
    finally:
        close_window(root)


def test_excel_question():
    """With a filter on, the user chooses visible records or all; without a filter, all are exported."""
    root, app = make_app()
    folder = tempfile.TemporaryDirectory()
    try:
        def exported_rows():
            return len(list(openpyxl.load_workbook(fake["save_path"])["History"].values)) - 1

        asked = []
        gui.messagebox.askyesnocancel = lambda *args: asked.append(args) or fake["export_choice"]

        fake["save_path"] = os.path.join(folder.name, "nofilter.xlsx")
        app.export_excel()
        check("no filter: question not asked", asked == [])
        check("no filter: all 5 exported", exported_rows() == 5)

        app.type_var.set("color")
        app.on_filter_change()

        fake["export_choice"] = True
        fake["save_path"] = os.path.join(folder.name, "visible.xlsx")
        app.export_excel()
        check("filter on: question asked", len(asked) == 1)
        check("answer Yes: only 2 visible exported", exported_rows() == 2)

        fake["export_choice"] = False
        fake["save_path"] = os.path.join(folder.name, "all.xlsx")
        app.export_excel()
        check("answer No: all 5 exported", exported_rows() == 5)

        fake["export_choice"] = None
        fake["save_path"] = os.path.join(folder.name, "cancel.xlsx")
        app.export_excel()
        check("answer Cancel: no file", not os.path.exists(fake["save_path"]))
    finally:
        fake["export_choice"] = True
        gui.messagebox.askyesnocancel = lambda *args: fake["export_choice"]
        close_window(root)
        folder.cleanup()


def test_close_cancels_timers():
    """on_close saves the history and leaves no after() call waiting."""
    root, app = make_app()
    app.show_status("deneme")  # starts the 3-second status timer
    real_destroy = root.destroy
    root.destroy = lambda: None  # keep the window for a moment, so we can look inside
    saves_before = len(fake["saved"])
    try:
        check("timers are waiting before close", len(root.tk.call("after", "info")) >= 2)
        app.on_close()
        check("close: history saved", len(fake["saved"]) == saves_before + 1)
        check("close: no after() call left", len(root.tk.call("after", "info")) == 0)
    finally:
        real_destroy()


def test_close_without_errors():
    """Closing saves the history and prints no error, even with a chart and a status timer open."""
    # Run the app in a separate Python process, so its error output can be read.
    script = f"""
import sys
sys.path.insert(0, {PROJECT_DIR!r})
import tkinter as tk
import gui
gui.load_history = lambda: [{{"text": "a", "type": "text", "timestamp": "2026-12-04 10:00:00", "pinned": False}}]
gui.save_history = lambda history: print("SAVED", len(history))
root = tk.Tk()
app = gui.ClipboardApp(root)
root.after(300, app.show_stats)
root.after(400, lambda: app.show_status("deneme"))
root.after(1000, app.on_close)
root.mainloop()
print("CLOSED")
"""
    environment = dict(os.environ, PYTHONIOENCODING="utf-8")
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                            encoding="utf-8", timeout=30, env=environment)
    check("close: history saved", "SAVED 1" in result.stdout)
    check("close: window closed", "CLOSED" in result.stdout)
    check("close: no error output", result.stderr.strip() == "")
    if result.stderr.strip():
        print(result.stderr)


def test_category_colors():
    """Each record type gets its own hex background color and readable dark text."""
    root, app = make_app()
    try:
        for text in ["a@b.com", "TR33 0006 1005 1978 6457 8413 26", "+90 532 123 45 67"]:
            app.add_clipboard_text(text)

        seen_types = set()
        for row_id in app.tree.get_children():
            entry_type = app.history[int(row_id)]["type"]
            seen_types.add(entry_type)
            tags = list(app.tree.item(row_id, "tags"))
            check(f"color tag for {entry_type}", tags == [entry_type])
            check(
                f"color hex for {entry_type}",
                str(app.tree.tag_configure(entry_type, "background")) == gui.TYPE_COLORS[entry_type],
            )
            check(
                f"color fg for {entry_type}",
                str(app.tree.tag_configure(entry_type, "foreground")) == "#111111",
            )
        check("all 7 types present", seen_types == set(gui.TYPE_COLORS.keys()))
    finally:
        close_window(root)


def test_smart_buttons():
    """Type-specific smart buttons appear and perform their actions."""
    root, app = make_app()
    old_which = gui.shutil.which
    old_popen = gui.subprocess.Popen
    created_temp = []
    try:
        for text in ["a@b.com", "TR33 0006 1005 1978 6457 8413 26", "+90 532 123 45 67", "istanbul ışık"]:
            app.add_clipboard_text(text)

        # Indexes after adding 4 items on top of sample_history:
        # 0: "istanbul ışık" (text), 1: phone, 2: iban, 3: email,
        # 4: url, 5: color (#ff8800), 7: "Python dersi..." (text), 8: code
        select(app, 3)
        check("smart: mail button shown", bool(app.mail_button.winfo_manager()))
        app.send_email()
        check("smart: mailto opened", fake["opened_urls"][-1] == "mailto:a@b.com")

        select(app, 2)
        check("smart: iban button shown", bool(app.iban_button.winfo_manager()))
        app.copy_iban_compact()
        check("smart: iban compact copied", pyperclip.paste() == "TR330006100519786457841326")

        select(app, 5)
        check("smart: rgb button shown", bool(app.rgb_button.winfo_manager()))
        app.copy_rgb()
        check("smart: rgb copied", pyperclip.paste() == "rgb(255, 136, 0)")

        select(app, 1)
        check("smart: phone button shown", bool(app.phone_button.winfo_manager()))
        app.copy_phone_digits()
        check("smart: phone digits copied", pyperclip.paste() == "905321234567")

        select(app, 8)
        check("smart: vscode button shown", bool(app.vscode_button.winfo_manager()))
        gui.shutil.which = lambda cmd: None
        app.open_in_vscode()
        check("smart: missing vscode status", status(app) == "VS Code bulunamadı")

        gui.shutil.which = lambda cmd: "code"
        gui.subprocess.Popen = (
            lambda args, *a, **kw: created_temp.append(args[1])
            if args and args[0] == "code"
            else old_popen(args, *a, **kw)
        )
        app.open_in_vscode()
        gui.subprocess.Popen = old_popen
        check("smart: vscode temp file created", len(created_temp) == 1 and os.path.exists(created_temp[0]))

        select(app, 7)
        check("smart: upper button shown", bool(app.upper_button.winfo_manager()))
        app.copy_uppercase()
        check("smart: uppercase exact", pyperclip.paste() == "PYTHON DERSİ\r\nİKİNCİ SATIR")

        select(app, 0)
        app.copy_uppercase()
        check("smart: turkish upper istanbul isik", pyperclip.paste() == "İSTANBUL IŞIK")
        check("smart: turkish_upper helper", gui.turkish_upper("istanbul ışık") == "İSTANBUL IŞIK")
    finally:
        gui.shutil.which = old_which
        gui.subprocess.Popen = old_popen
        app.on_close()
        if created_temp:
            check("smart: temp file deleted on close", not os.path.exists(created_temp[0]))


def test_settings_dialog():
    """Settings button opens the dialog and dynamic limits are applied immediately."""
    fake["settings"].clear()
    root, app = make_app()
    try:
        check("settings button visible", app.settings_button.winfo_ismapped())
        win = app.open_settings()
        pump(root, 0.1)
        check("settings dialog opened", isinstance(win, tk.Toplevel) and win.winfo_exists())
        win.destroy()

        # Put 12 records in history, pin the oldest, then lower max_items to 10.
        app.history = [
            {"text": f"item {i}", "type": "text", "timestamp": "2026-12-09 10:00:00", "pinned": (i == 11)}
            for i in range(12)
        ]
        app.refresh_list()
        app.apply_settings({
            "max_items": 10,
            "max_text_length": 150,
            "check_interval_ms": 500,
            "auto_delete_days": 0,
        })
        check("settings saved via save_settings", len(fake["settings"]) == 1 and fake["settings"][0]["max_items"] == 10)
        check("history trimmed to new max_items=10", len(app.history) == 10)
        check("pinned oldest record kept after trim", any(e["text"] == "item 11" for e in app.history))

        # Dynamic max_text_length (150) should reject 151-character text.
        app.add_clipboard_text("x" * 151)
        check("dynamic max_text_length rejects 151 chars", "çok uzun" in status(app))
        check("151-char text not added", len(app.history) == 10)
    finally:
        close_window(root)


def run():
    """Run all GUI tests."""
    use_fakes()
    test_clipboard_watching()
    test_make_preview()
    test_buttons_without_selection()
    test_detail_panel()
    test_title_button()
    test_shortcuts_and_copy()
    test_pin_and_clear()
    test_selection_kept_after_new_copy()
    test_status_clears()
    test_search_and_filter()
    test_filter_hides_selection()
    test_turkish_search_box()
    test_excel_button()
    test_stats_chart()
    test_pause()
    test_long_text()
    test_min_size()
    test_excel_question()
    test_close_cancels_timers()
    test_close_without_errors()
    test_category_colors()
    test_smart_buttons()
    test_settings_dialog()
