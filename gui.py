import tkinter as tk
from tkinter import ttk

import pyperclip

from detector import detect_type
from storage import load_history, save_history, add_entry

CHECK_INTERVAL_MS = 500  # how often the clipboard is checked
PREVIEW_LENGTH = 60


class ClipboardApp:
    def __init__(self, root):
        """Load the history, build the window and start watching the clipboard."""
        self.root = root
        self.history = load_history()

        # Remember the current clipboard so it is not added at startup.
        self.last_text = self.read_clipboard()

        self.build_widgets()
        self.refresh_list()
        self.check_clipboard()

    def build_widgets(self):
        """Create the history table with a scrollbar."""
        list_frame = ttk.Frame(self.root, padding=10)
        list_frame.pack(fill="both", expand=True)

        columns = ("pin", "time", "type", "preview")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings")
        self.tree.heading("pin", text="📌")
        self.tree.heading("time", text="Zaman")
        self.tree.heading("type", text="Tür")
        self.tree.heading("preview", text="İçerik")
        self.tree.column("pin", width=30, anchor="center", stretch=False)
        self.tree.column("time", width=140, stretch=False)
        self.tree.column("type", width=70, stretch=False)
        self.tree.column("preview", width=500)

        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def read_clipboard(self):
        """Return the clipboard text, or an empty string if it cannot be read."""
        try:
            return pyperclip.paste()
        except pyperclip.PyperclipException:
            # Another program may be using the clipboard right now.
            return ""

    def check_clipboard(self):
        """Add new clipboard text to the history, then check again later."""
        text = self.read_clipboard()

        if text != self.last_text and text.strip() != "":
            self.last_text = text
            item_type = detect_type(text)
            add_entry(self.history, text, item_type)
            save_history(self.history)
            self.refresh_list()

        # Run this method again after CHECK_INTERVAL_MS (no threads needed).
        self.root.after(CHECK_INTERVAL_MS, self.check_clipboard)

    def refresh_list(self):
        """Clear the table and show all records, pinned ones first."""
        self.tree.delete(*self.tree.get_children())

        pinned = [i for i, entry in enumerate(self.history) if entry["pinned"]]
        others = [i for i, entry in enumerate(self.history) if not entry["pinned"]]

        for index in pinned + others:
            entry = self.history[index]
            pin_mark = "📌" if entry["pinned"] else ""
            values = (pin_mark, entry["timestamp"], entry["type"], self.make_preview(entry["text"]))
            # The row id is the record's index in self.history.
            self.tree.insert("", "end", iid=str(index), values=values)

    def make_preview(self, text):
        """Return the first line of the text, cut to PREVIEW_LENGTH characters."""
        # splitlines() handles both "\n" and Windows "\r\n" line endings.
        lines = text.strip().splitlines()
        first_line = lines[0] if lines else ""
        if len(first_line) > PREVIEW_LENGTH:
            return first_line[:PREVIEW_LENGTH] + "..."
        return first_line
