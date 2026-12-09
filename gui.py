import os
import re
import shutil
import subprocess
import tempfile
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

import pyperclip
import requests
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from detector import detect_type
from scraper import TIMEOUT_SECONDS, TitleError, fetch_title, normalize_url
from storage import (
    CHECK_INTERVAL_MS,
    DEFAULT_SETTINGS,
    MAX_TEXT_LENGTH,
    SETTINGS_LIMITS,
    sanitize_settings,
    load_history,
    save_history,
    load_settings,
    save_settings,
    add_entry,
    trim_history,
    remove_expired,
    toggle_pin,
    delete_entry,
    clear_unpinned,
    count_by_type,
    count_by_day,
    export_to_excel,
)

STATUS_CLEAR_MS = 3000   # how long a status message stays visible
PREVIEW_LENGTH = 60
TITLE_LENGTH = 80        # longer page titles are cut in the detail panel
MIN_WIDTH = 760          # smallest window size, so buttons and details stay visible
MIN_HEIGHT = 480
PAUSED_TEXT = "⏸ Duraklatıldı"

# Chart colors: one blue for the bars, dark/grey for the text.
BAR_COLOR = "#257de0"
TEXT_COLOR = "#191919"
TEXT_COLOR_LIGHT = "#666666"
ALL_TYPES = "Tümü"
TYPE_CHOICES = [ALL_TYPES, "url", "email", "color", "iban", "phone", "code", "text"]
TYPE_COLORS = {
    "url": "#E2F0A8",
    "email": "#B7E4C7",
    "color": "#F8C8DC",
    "iban": "#FFE0A3",
    "phone": "#D9C2FF",
    "code": "#D0D7DE",
    "text": "#FFFFFF",
}


def turkish_lower(text):
    """Lowercase text with Turkish rules (İ -> i, I -> ı) before normal lower()."""
    if not isinstance(text, str):
        return ""
    # Python's lower() turns "I" into "i" and "İ" into "i̇", which is wrong for Turkish.
    return text.replace("İ", "i").replace("I", "ı").lower()


def turkish_upper(text):
    """Uppercase text with Turkish rules (i -> İ, ı -> I) before normal upper()."""
    if not isinstance(text, str):
        return ""
    return text.replace("i", "İ").replace("ı", "I").upper()


def matches_search(query, text):
    """Return True if query is found in text with Turkish OR normal lowercase rules."""
    if not isinstance(query, str) or not isinstance(text, str):
        return False
    if query == "":
        return True
    # Rule 1 (Turkish): "ışık" finds "IŞIK", "istanbul" finds "İstanbul".
    if turkish_lower(query) in turkish_lower(text):
        return True
    # Rule 2 (normal/English): "gmail" finds "GMAIL", "import" finds "IMPORT".
    return query.lower() in text.lower()


def filter_and_sort_indices(history, query="", selected_type=ALL_TYPES):
    """Return matching history indexes with pinned records first, preserving relative order."""
    clean_query = query.strip() if isinstance(query, str) else ""
    query_tr = turkish_lower(clean_query) if clean_query else ""
    query_en = clean_query.lower() if clean_query else ""
    check_type = selected_type != ALL_TYPES

    pinned = []
    others = []
    for index, entry in enumerate(history):
        if check_type and entry.get("type") != selected_type:
            continue
        if clean_query:
            text = entry.get("text", "")
            if not isinstance(text, str):
                continue
            if query_tr not in turkish_lower(text) and query_en not in text.lower():
                continue
        if entry.get("pinned"):
            pinned.append(index)
        else:
            others.append(index)
    return pinned + others


class ClipboardApp:
    def __init__(self, root):
        """Load settings and history, build the window and start watching the clipboard."""
        self.root = root
        self.settings = load_settings()
        self.history = load_history()
        if self.settings["auto_delete_days"] > 0:
            pruned = remove_expired(self.history, self.settings["auto_delete_days"])
            if len(pruned) != len(self.history):
                self.history = pruned
                save_history(self.history)
        self.status_job = None  # id of the after() call that clears the status bar
        self.paused = False     # True while the "Duraklat" button is on
        self.temp_files = []    # temporary files opened in VS Code, deleted on close

        # Remember the current clipboard so it is not added at startup.
        self.last_text = self.read_clipboard()

        self.root.minsize(MIN_WIDTH, MIN_HEIGHT)
        # Call on_close() when the user closes the window with the X button.
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.build_widgets()
        self.refresh_list()
        self.check_clipboard()

    # ------------------------------------------------------------------
    # Building the window
    # ------------------------------------------------------------------

    def build_widgets(self):
        """Create the status bar, search bar, detail panel, buttons and history table."""
        # Packing order matters: when the window gets small, the widgets packed
        # FIRST keep their space. So the bottom parts are packed before the table,
        # and the table (which can shrink) is packed last.
        self.build_status_bar()
        self.build_search_bar()
        self.build_detail_panel()
        self.build_buttons()
        self.build_table()

    def build_status_bar(self):
        """Create the status bar at the bottom with settings and pause buttons on its right."""
        status_frame = ttk.Frame(self.root)
        status_frame.pack(side="bottom", fill="x")

        self.pause_button = ttk.Button(status_frame, text="Duraklat", command=self.toggle_pause)
        self.pause_button.pack(side="right", padx=4, pady=2)

        self.settings_button = ttk.Button(status_frame, text="Ayarlar", command=self.open_settings)
        self.settings_button.pack(side="right", padx=(4, 0), pady=2)

        self.status_label = ttk.Label(status_frame, text="", relief="sunken", anchor="w", padding=(6, 2))
        self.status_label.pack(side="left", fill="x", expand=True)

    def build_search_bar(self):
        """Create the search box, the type filter and the record counter."""
        search_frame = ttk.Frame(self.root, padding=(10, 10, 10, 0))
        search_frame.pack(fill="x")

        ttk.Label(search_frame, text="Ara:").pack(side="left")
        self.search_var = tk.StringVar()
        # Every time the text changes, the list is filtered again.
        self.search_var.trace_add("write", self.on_filter_change)
        search_entry = ttk.Entry(search_frame, textvariable=self.search_var, width=30)
        search_entry.pack(side="left", padx=(5, 15))

        ttk.Label(search_frame, text="Tür:").pack(side="left")
        self.type_var = tk.StringVar(value=ALL_TYPES)
        type_box = ttk.Combobox(search_frame, textvariable=self.type_var, values=TYPE_CHOICES,
                                state="readonly", width=10)
        type_box.pack(side="left", padx=5)
        type_box.bind("<<ComboboxSelected>>", self.on_filter_change)

        # Shows how many records are visible, e.g. "3 / 10 kayıt".
        self.count_label = ttk.Label(search_frame, text="")
        self.count_label.pack(side="right")

    def build_table(self):
        """Create the history table (Treeview) with a scrollbar and key bindings."""
        list_frame = ttk.Frame(self.root, padding=(10, 6, 10, 0))
        list_frame.pack(fill="both", expand=True)

        columns = ("pin", "time", "type", "preview")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("pin", text="📌")
        self.tree.heading("time", text="Zaman")
        self.tree.heading("type", text="Tür")
        self.tree.heading("preview", text="İçerik")
        self.tree.column("pin", width=30, anchor="center", stretch=False)
        self.tree.column("time", width=140, stretch=False)
        self.tree.column("type", width=70, stretch=False)
        self.tree.column("preview", width=500)

        for item_type, bg_color in TYPE_COLORS.items():
            self.tree.tag_configure(item_type, background=bg_color, foreground="#111111")

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Events: selecting a row, double click, Enter and Delete keys.
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self.copy_selected)
        self.tree.bind("<Return>", self.copy_selected)
        self.tree.bind("<Delete>", self.delete_selected)

    def build_buttons(self):
        """Create the row of action buttons under the table."""
        self.button_frame = ttk.Frame(self.root, padding=(10, 6))
        self.button_frame.pack(side="bottom", fill="x")

        frame = self.button_frame
        ttk.Button(frame, text="Kopyala", command=self.copy_selected).pack(side="left", padx=(0, 5))
        ttk.Button(frame, text="Sabitle / Kaldır", command=self.toggle_pin_selected).pack(side="left", padx=5)
        ttk.Button(frame, text="Sil", command=self.delete_selected).pack(side="left", padx=5)
        ttk.Button(frame, text="Temizle", command=self.clear_history).pack(side="left", padx=5)
        ttk.Button(frame, text="Excel'e Aktar", command=self.export_excel).pack(side="right")
        ttk.Button(frame, text="İstatistik", command=self.show_stats).pack(side="right", padx=5)

    def build_detail_panel(self):
        """Create the panel that shows the full text of the selected record."""
        self.detail_frame = ttk.LabelFrame(self.root, text="Detay", padding=6)
        self.detail_frame.pack(side="bottom", fill="x", padx=10, pady=(0, 10))

        # Right side: URL buttons and the color box (only for colors).
        side_frame = ttk.Frame(self.detail_frame)
        side_frame.pack(side="right", fill="y", padx=(6, 0))

        self.open_button = ttk.Button(side_frame, text="Tarayıcıda aç", command=self.open_url, state="disabled")
        self.open_button.pack(side="top", fill="x")

        self.title_button = ttk.Button(side_frame, text="Başlığı getir", command=self.fetch_selected_title,
                                       state="disabled")
        self.title_button.pack(side="top", fill="x", pady=(4, 0))

        # A plain tk.Label is used because ttk widgets do not accept a "bg" color.
        self.color_box = tk.Label(side_frame, width=8, height=2, relief="solid", borderwidth=1)
        # Smart buttons shown for each non-URL record type.
        self.mail_button = ttk.Button(side_frame, text="Mail Gönder", command=self.send_email)
        self.iban_button = ttk.Button(side_frame, text="Boşluksuz Kopyala", command=self.copy_iban_compact)
        self.vscode_button = ttk.Button(side_frame, text="VS Code'da Aç", command=self.open_in_vscode)
        self.rgb_button = ttk.Button(side_frame, text="RGB Kopyala", command=self.copy_rgb)
        self.phone_button = ttk.Button(side_frame, text="Rakamları Kopyala", command=self.copy_phone_digits)
        self.upper_button = ttk.Button(side_frame, text="Büyük Harf Kopyala", command=self.copy_uppercase)
        self.smart_widgets = (
            self.color_box,
            self.mail_button,
            self.iban_button,
            self.vscode_button,
            self.rgb_button,
            self.phone_button,
            self.upper_button,
        )
        # These widgets are hidden at the start; show_details() packs them when needed.

        # Page title of a URL ("Başlık: ..."), shown above the text only when known.
        self.title_label = ttk.Label(self.detail_frame, text="", anchor="w")

        # Left side: read-only text area with the full content.
        self.detail_text = tk.Text(self.detail_frame, height=5, wrap="word", state="disabled")
        self.detail_text.pack(side="left", fill="both", expand=True)

    # ------------------------------------------------------------------
    # Clipboard watching and the table
    # ------------------------------------------------------------------

    def read_clipboard(self):
        """Return the clipboard text, or an empty string if it cannot be read."""
        try:
            text = pyperclip.paste()
        except (pyperclip.PyperclipException, OSError):
            # Another program may be using the clipboard right now.
            return ""
        return text if isinstance(text, str) else ""

    def write_clipboard(self, text):
        """Copy text to the clipboard safely; return True on success, False on failure."""
        try:
            pyperclip.copy(text)
        except (pyperclip.PyperclipException, OSError):
            self.show_status("Panoya kopyalanamadı")
            return False
        self.last_text = text
        return True

    def check_clipboard(self):
        """Add new clipboard text to the history (unless paused), then check again later."""
        text = self.read_clipboard()

        if not self.paused and text != self.last_text and text.strip() != "":
            self.last_text = text
            self.add_clipboard_text(text)

        # Run this method again after the configured interval (no threads needed).
        self.root.after(self.settings["check_interval_ms"], self.check_clipboard)

    def add_clipboard_text(self, text):
        """Save a new clipboard text to the history, unless it exceeds the length limit."""
        max_len = self.settings["max_text_length"]
        if len(text) > max_len:
            self.show_status(f"Metin çok uzun ({len(text)} karakter), kaydedilmedi")
            return

        # Remember the selection BEFORE the list changes (indexes will shift).
        selected_entry = self.get_selected_entry()
        item_type = detect_type(text)
        add_entry(self.history, text, item_type, max_items=self.settings["max_items"])
        saved = save_history(self.history)
        self.refresh_list(selected_entry)
        if saved is False:
            self.show_status("Geçmiş diske kaydedilemedi")

    def refresh_list(self, selected_entry=None):
        """Redraw the table (pinned first, filtered) and select selected_entry again if given."""
        self.tree.delete(*self.tree.get_children())

        # Only the records that match the search box and the type filter, pinned first.
        ordered = filter_and_sort_indices(
            self.history,
            query=self.search_var.get(),
            selected_type=self.type_var.get(),
        )

        self.count_label.config(text=f"{len(ordered)} / {len(self.history)} kayıt")

        for index in ordered:
            entry = self.history[index]
            pin_mark = "📌" if entry["pinned"] else ""
            values = (pin_mark, entry["timestamp"], entry["type"], self.make_preview(entry["text"]))
            tag = entry["type"] if entry["type"] in TYPE_COLORS else "text"
            # The row id is the record's index in self.history.
            self.tree.insert("", "end", iid=str(index), values=values, tags=(tag,))

        # Indexes may have changed, so find the selected record again.
        # It is selected only if it still exists AND is visible after filtering.
        new_id = None
        if selected_entry is not None and selected_entry in self.history:
            new_id = str(self.history.index(selected_entry))

        if new_id is not None and self.tree.exists(new_id):
            self.tree.selection_set(new_id)
            self.tree.see(new_id)
            self.show_details(selected_entry)
        else:
            self.clear_details()

    def matches_filter(self, entry):
        """Return True if the record fits the search text and the selected type."""
        selected_type = self.type_var.get()
        if selected_type != ALL_TYPES and entry["type"] != selected_type:
            return False

        # Search is not case-sensitive (Turkish and normal rules, see matches_search).
        return matches_search(self.search_var.get().strip(), entry["text"])

    def on_filter_change(self, *args):
        """Redraw the list when the search text or the type filter changes."""
        self.refresh_list(self.get_selected_entry())

    def make_preview(self, text):
        """Return the first line of the text, cut to PREVIEW_LENGTH characters."""
        # splitlines() handles both "\n" and Windows "\r\n" line endings.
        lines = text.strip().splitlines()
        first_line = lines[0] if lines else ""
        if len(first_line) > PREVIEW_LENGTH:
            return first_line[:PREVIEW_LENGTH] + "..."
        return first_line

    def get_selected_index(self):
        """Return the history index of the selected row, or None if nothing is selected."""
        selection = self.tree.selection()
        if not selection:
            return None
        return int(selection[0])

    def get_selected_entry(self):
        """Return the selected record (dict), or None if nothing is selected."""
        index = self.get_selected_index()
        if index is None:
            return None
        return self.history[index]

    # ------------------------------------------------------------------
    # Detail panel
    # ------------------------------------------------------------------

    def on_select(self, event):
        """Show the details of the row the user selected."""
        entry = self.get_selected_entry()
        if entry is None:
            self.clear_details()
        else:
            self.show_details(entry)

    def hide_smart_widgets(self):
        """Hide all type-specific widgets in the detail panel."""
        for widget in self.smart_widgets:
            widget.pack_forget()

    def show_details(self, entry):
        """Fill the detail panel with the full text, color box, page title and smart buttons."""
        self.set_detail_text(entry["text"])
        self.hide_smart_widgets()

        item_type = entry["type"]
        if item_type == "color":
            try:
                self.color_box.config(bg=entry["text"].strip())
                self.color_box.pack(side="top", pady=(6, 0))
            except tk.TclError:
                pass
            self.rgb_button.pack(side="top", fill="x", pady=(4, 0))
        elif item_type == "email":
            self.mail_button.pack(side="top", fill="x", pady=(6, 0))
        elif item_type == "iban":
            self.iban_button.pack(side="top", fill="x", pady=(6, 0))
        elif item_type == "code":
            self.vscode_button.pack(side="top", fill="x", pady=(6, 0))
        elif item_type == "phone":
            self.phone_button.pack(side="top", fill="x", pady=(6, 0))
        elif item_type == "text":
            self.upper_button.pack(side="top", fill="x", pady=(6, 0))

        # Page title: old records may not have the "title" field, so get() is used.
        self.show_title(entry.get("title"))

        # "Open in browser" and "Get title" buttons: only active for URLs.
        if item_type == "url":
            self.open_button.config(state="normal")
            self.title_button.config(state="normal")
        else:
            self.open_button.config(state="disabled")
            self.title_button.config(state="disabled")

    def clear_details(self):
        """Empty the detail panel when no record is selected."""
        self.set_detail_text("")
        self.hide_smart_widgets()
        self.show_title(None)
        self.open_button.config(state="disabled")
        self.title_button.config(state="disabled")

    def show_title(self, title):
        """Show "Başlık: ..." above the text, or hide the line if title is None."""
        if not title:
            self.title_label.pack_forget()
            return

        if len(title) > TITLE_LENGTH:
            title = title[:TITLE_LENGTH] + "..."
        self.title_label.config(text=f"Başlık: {title}")
        # before=... keeps the label above the text, even when it is packed again later.
        self.title_label.pack(side="top", fill="x", pady=(0, 4), before=self.detail_text)

    def set_detail_text(self, text):
        """Put text into the read-only Text widget."""
        self.detail_text.config(state="normal")   # unlock to change it
        self.detail_text.delete("1.0", "end")
        self.detail_text.insert("1.0", text)
        self.detail_text.config(state="disabled")  # lock again

    def open_url(self):
        """Open the selected URL in the default web browser."""
        entry = self.get_selected_entry()
        if entry is None or entry["type"] != "url":
            self.show_status("Önce bir URL kaydı seç")
            return

        webbrowser.open(normalize_url(entry["text"]))
        self.show_status("Tarayıcıda açıldı")

    def send_email(self):
        """Open the default mail app addressed to the selected email."""
        entry = self.get_selected_entry()
        if entry is None or entry["type"] != "email":
            self.show_status("Önce bir e-posta kaydı seç")
            return

        webbrowser.open(f"mailto:{entry['text'].strip()}")
        self.show_status("Mail uygulaması açıldı")

    def copy_iban_compact(self):
        """Copy the selected IBAN without spaces to the clipboard."""
        entry = self.get_selected_entry()
        if entry is None or entry["type"] != "iban":
            self.show_status("Önce bir IBAN kaydı seç")
            return

        compact = "".join(entry["text"].split())
        if self.write_clipboard(compact):
            self.show_status("Boşluksuz IBAN kopyalandı")

    def open_in_vscode(self):
        """Save the selected code snippet to a temp file and open it in VS Code."""
        entry = self.get_selected_entry()
        if entry is None or entry["type"] != "code":
            self.show_status("Önce bir kod kaydı seç")
            return

        code_cmd = shutil.which("code")
        if not code_cmd:
            self.show_status("VS Code bulunamadı")
            return

        text = entry["text"]
        suffix = ".py" if re.search(r"^\s*(def |class |import |from )", text, re.MULTILINE) else ".txt"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix, mode="w", encoding="utf-8") as tmp:
            tmp.write(text)
            temp_path = tmp.name

        self.temp_files.append(temp_path)
        subprocess.Popen([code_cmd, temp_path])
        self.show_status("VS Code'da açıldı")

    def copy_rgb(self):
        """Convert the selected hex color to rgb(...) and copy it to the clipboard."""
        entry = self.get_selected_entry()
        if entry is None or entry["type"] != "color":
            self.show_status("Önce bir renk kaydı seç")
            return

        hex_value = entry["text"].strip().lstrip("#")
        if len(hex_value) == 3:
            hex_value = "".join(ch * 2 for ch in hex_value)
        if len(hex_value) != 6:
            self.show_status("Geçersiz renk kodu")
            return
        try:
            r = int(hex_value[0:2], 16)
            g = int(hex_value[2:4], 16)
            b = int(hex_value[4:6], 16)
        except ValueError:
            self.show_status("Geçersiz renk kodu")
            return
        rgb_text = f"rgb({r}, {g}, {b})"
        if self.write_clipboard(rgb_text):
            self.show_status(f"Kopyalandı: {rgb_text}")

    def copy_phone_digits(self):
        """Copy only the digits of the selected phone number to the clipboard."""
        entry = self.get_selected_entry()
        if entry is None or entry["type"] != "phone":
            self.show_status("Önce bir telefon kaydı seç")
            return

        digits = "".join(re.findall(r"\d", entry["text"]))
        if self.write_clipboard(digits):
            self.show_status(f"Rakamlar kopyalandı: {digits}")

    def copy_uppercase(self):
        """Copy the selected text in uppercase to the clipboard."""
        entry = self.get_selected_entry()
        if entry is None or entry["type"] != "text":
            self.show_status("Önce bir metin kaydı seç")
            return

        upper_text = turkish_upper(entry["text"])
        if self.write_clipboard(upper_text):
            self.show_status("Büyük harf olarak kopyalandı")

    def fetch_selected_title(self):
        """Download the title of the selected URL, save it in the record and show it."""
        entry = self.get_selected_entry()
        if entry is None or entry["type"] != "url":
            self.show_status("Önce bir URL kaydı seç")
            return

        # The title was downloaded before: no need to download it again.
        if entry.get("title"):
            self.show_title(entry["title"])
            self.show_status("Başlık zaten kayıtlı")
            return

        # No threads: the window freezes while the page downloads (usually under a
        # second, a few seconds at most for a slow or unreachable site).
        # So show a message and a busy cursor first, and draw them right now.
        self.status_label.config(text="Başlık getiriliyor...")
        self.root.config(cursor="watch")
        self.root.update_idletasks()

        try:
            title = fetch_title(entry["text"])
        except requests.Timeout:
            # Checked before ConnectionError: a connect timeout is both kinds.
            self.show_status(f"Zaman aşımı: site {TIMEOUT_SECONDS} saniyede cevap vermedi")
            return
        except requests.ConnectionError:
            self.show_status("Bağlantı kurulamadı (internet yok veya site bulunamadı)")
            return
        except requests.HTTPError as error:
            self.show_status(f"Sayfa hata verdi ({error.response.status_code})")
            return
        except TitleError as error:
            self.show_status(str(error))  # "not HTML" or "no title"
            return
        except (requests.RequestException, ValueError):
            # Any other problem, for example an address that is not a valid URL.
            self.show_status("Başlık alınamadı")
            return
        finally:
            self.root.config(cursor="")  # runs in every case, also after return

        entry["title"] = title
        save_history(self.history)
        self.show_title(title)
        self.show_status("Başlık getirildi")

    # ------------------------------------------------------------------
    # Button actions
    # ------------------------------------------------------------------

    def copy_selected(self, event=None):
        """Copy the selected record back to the clipboard."""
        entry = self.get_selected_entry()
        if entry is None:
            self.show_status("Önce bir kayıt seç")
            return

        if self.write_clipboard(entry["text"]):
            self.show_status("Kopyalandı")

    def toggle_pin_selected(self):
        """Pin or unpin the selected record."""
        index = self.get_selected_index()
        if index is None:
            self.show_status("Önce bir kayıt seç")
            return

        toggle_pin(self.history, index)
        save_history(self.history)
        self.refresh_list(self.history[index])

        if self.history[index]["pinned"]:
            self.show_status("Sabitlendi")
        else:
            self.show_status("Sabitleme kaldırıldı")

    def delete_selected(self, event=None):
        """Delete the selected record."""
        index = self.get_selected_index()
        if index is None:
            self.show_status("Önce bir kayıt seç")
            return

        delete_entry(self.history, index)
        save_history(self.history)
        self.refresh_list()
        self.show_status("Silindi")

    def clear_history(self):
        """Delete all records except the pinned ones, after asking the user."""
        answer = messagebox.askyesno("Temizle", "Sabitlenmemiş tüm kayıtlar silinsin mi?")
        if not answer:
            return

        self.history = clear_unpinned(self.history)
        save_history(self.history)
        self.refresh_list()
        self.show_status("Sabitlenmemiş kayıtlar temizlendi")

    def is_filter_active(self):
        """Return True if there is search text or a type other than "Tümü"."""
        return self.search_var.get().strip() != "" or self.type_var.get() != ALL_TYPES

    def export_excel(self):
        """Ask which records to export (if a filter is on), then save them as an Excel file."""
        if not self.history:
            self.show_status("Aktarılacak kayıt yok")
            return

        records = self.history
        if self.is_filter_active():
            # Yes -> only visible records, No -> whole history, Cancel -> stop.
            answer = messagebox.askyesnocancel(
                "Excel'e Aktar",
                "Arama/filtre aktif. Sadece görünen kayıtlar mı aktarılsın?\n\n"
                "Evet: Sadece görünen kayıtlar\n"
                "Hayır: Tüm geçmiş",
            )
            if answer is None:
                return
            if answer:
                records = [entry for entry in self.history if self.matches_filter(entry)]

        if not records:
            self.show_status("Aktarılacak kayıt yok")
            return

        path = filedialog.asksaveasfilename(
            title="Excel'e Aktar",
            defaultextension=".xlsx",
            filetypes=[("Excel dosyası", "*.xlsx")],
            initialfile="pano_gecmisi.xlsx",
        )
        if not path:
            return  # the user pressed Cancel

        try:
            export_to_excel(records, path)
        except OSError:
            # Usually happens when the same file is already open in Excel or path is unwritable.
            messagebox.showerror("Hata", "Dosya kaydedilemedi. Excel'de açıksa kapatıp tekrar dene.")
            return

        self.show_status(f"Excel'e aktarıldı ({len(records)} kayıt): {os.path.basename(path)}")

    def show_stats(self):
        """Open a window with switchable charts (by type or last 7 days), and return the figure."""
        counts = count_by_type(self.history)
        if not counts:
            self.show_status("Grafik için kayıt yok")
            return None

        window = tk.Toplevel(self.root)
        window.title("İstatistik")

        chart_mode = tk.StringVar(value="types")
        options_frame = ttk.Frame(window, padding=(10, 8, 10, 0))
        options_frame.pack(fill="x")

        figure = Figure(figsize=(5.5, 3.5), dpi=100)
        canvas = FigureCanvasTkAgg(figure, master=window)

        def draw_chart():
            """Clear the figure and redraw the selected statistics chart."""
            figure.clear()
            chart = figure.add_subplot()

            if chart_mode.get() == "types":
                type_counts = count_by_type(self.history)
                # Sort from small to big: barh draws from the bottom, so the biggest bar is on top.
                types = sorted(type_counts, key=type_counts.get)
                values = [type_counts[item_type] for item_type in types]
                bars = chart.barh(types, values, height=0.6, color=BAR_COLOR)

                # Write each number at the end of its bar, so the x axis is not needed.
                chart.bar_label(bars, padding=4, color=TEXT_COLOR)
                chart.set_xticks([])
                chart.spines[["top", "right", "bottom"]].set_visible(False)
                chart.spines["left"].set_color(TEXT_COLOR_LIGHT)
                chart.tick_params(axis="y", length=0, colors=TEXT_COLOR)
                chart.margins(x=0.12)
                chart.set_title(f"Türlere göre kayıt sayısı (toplam {len(self.history)})",
                                loc="left", color=TEXT_COLOR)
            else:
                day_counts = count_by_day(self.history, days=7)
                labels = [label for label, _ in day_counts]
                values = [value for _, value in day_counts]
                bars = chart.bar(labels, values, width=0.6, color=BAR_COLOR)

                chart.bar_label(bars, padding=3, color=TEXT_COLOR)
                chart.set_yticks([])
                chart.spines[["top", "right", "left"]].set_visible(False)
                chart.spines["bottom"].set_color(TEXT_COLOR_LIGHT)
                chart.tick_params(axis="x", length=0, colors=TEXT_COLOR, labelsize=8)
                chart.margins(y=0.15)
                chart.set_title("Son 7 günde kopyalanan kayıt sayısı",
                                loc="left", color=TEXT_COLOR)

            figure.tight_layout()
            canvas.draw()

        ttk.Radiobutton(options_frame, text="Tür dağılımı", variable=chart_mode,
                        value="types", command=draw_chart).pack(side="left", padx=(0, 12))
        ttk.Radiobutton(options_frame, text="Son 7 gün", variable=chart_mode,
                        value="days", command=draw_chart).pack(side="left")

        canvas.get_tk_widget().pack(fill="both", expand=True)
        draw_chart()
        return figure

    # ------------------------------------------------------------------
    # Settings dialog
    # ------------------------------------------------------------------

    def apply_settings(self, new_settings):
        """Save new settings and immediately apply history limits to the current list."""
        self.settings = sanitize_settings(new_settings)
        saved_settings = save_settings(self.settings)

        selected_entry = self.get_selected_entry()
        self.history = remove_expired(self.history, self.settings["auto_delete_days"])
        trim_history(self.history, max_items=self.settings["max_items"])
        saved_history = save_history(self.history)
        self.refresh_list(selected_entry)
        if saved_settings is False or saved_history is False:
            self.show_status("Ayarlar uygulandı ancak diske kaydedilemedi")
        else:
            self.show_status(f"Ayarlar kaydedildi (limit: {self.settings['max_items']} kayıt)")

    def open_settings(self):
        """Open a dialog so the user can configure limits dynamically instead of fixed defaults."""
        window = tk.Toplevel(self.root)
        window.title("Ayarlar")
        window.resizable(False, False)

        container = ttk.Frame(window, padding=14)
        container.pack(fill="both", expand=True)

        fields = [
            ("max_items", "Maksimum kayıt sayısı (10–1000):", 10),
            ("max_text_length", "Maksimum metin uzunluğu (100–100000):", 500),
            ("check_interval_ms", "Pano kontrol aralığı (200–5000 ms):", 100),
            ("auto_delete_days", "Eski kayıtları otomatik sil (gün, 0=kapalı):", 1),
        ]

        vars_by_key = {}
        for row, (key, label_text, step) in enumerate(fields):
            low, high = SETTINGS_LIMITS[key]
            ttk.Label(container, text=label_text).grid(row=row, column=0, sticky="w", pady=5, padx=(0, 12))
            var = tk.StringVar(value=str(self.settings[key]))
            vars_by_key[key] = var
            spin = ttk.Spinbox(container, from_=low, to=high, increment=step, textvariable=var, width=10)
            spin.grid(row=row, column=1, sticky="e", pady=5)

        def reset_defaults():
            """Restore all inputs in the dialog to their default values."""
            for key, default_val in DEFAULT_SETTINGS.items():
                vars_by_key[key].set(str(default_val))

        def on_save():
            """Validate the inputs, apply and save the settings, then close the window."""
            parsed = {}
            for key, label_text, _ in fields:
                low, high = SETTINGS_LIMITS[key]
                try:
                    value = int(vars_by_key[key].get().strip())
                except ValueError:
                    messagebox.showerror("Hata", f"Geçersiz sayı: {label_text}")
                    return
                if not (low <= value <= high):
                    messagebox.showerror("Hata", f"{label_text} {low} ile {high} arasında olmalı.")
                    return
                parsed[key] = value

            self.apply_settings(parsed)
            window.destroy()

        btn_frame = ttk.Frame(container)
        btn_frame.grid(row=len(fields), column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(btn_frame, text="Varsayılana Sıfırla", command=reset_defaults).pack(side="left")
        ttk.Button(btn_frame, text="Kaydet", command=on_save).pack(side="right")

        return window

    # ------------------------------------------------------------------
    # Status bar
    # ------------------------------------------------------------------

    def show_status(self, message):
        """Show a short message in the status bar and clear it after 3 seconds."""
        self.status_label.config(text=message)

        # If an older message is still waiting to be cleared, cancel that timer.
        if self.status_job is not None:
            self.root.after_cancel(self.status_job)
        self.status_job = self.root.after(STATUS_CLEAR_MS, self.clear_status)

    def clear_status(self):
        """Remove the message; while paused, show the paused text again instead."""
        if self.paused:
            self.status_label.config(text=PAUSED_TEXT)
        else:
            self.status_label.config(text="")
        self.status_job = None

    # ------------------------------------------------------------------
    # Pause and closing
    # ------------------------------------------------------------------

    def toggle_pause(self):
        """Stop or restart saving the clipboard (useful when copying passwords)."""
        self.paused = not self.paused

        if self.paused:
            self.pause_button.config(text="Devam et")
            self.clear_status()  # shows the paused text and keeps it
        else:
            # Skip whatever was copied during the pause (it may be a password).
            self.last_text = self.read_clipboard()
            self.pause_button.config(text="Duraklat")
            self.show_status("Devam ediliyor")

    def on_close(self):
        """Save the history, clean temp files, cancel after() calls and close."""
        save_history(self.history)

        for path in self.temp_files:
            try:
                os.remove(path)
            except OSError:
                pass
        self.temp_files.clear()

        # after() calls still waiting would try to run on a closed window and
        # print errors, so cancel every one of them first.
        for job in self.root.tk.call("after", "info"):
            self.root.after_cancel(job)

        self.root.destroy()
