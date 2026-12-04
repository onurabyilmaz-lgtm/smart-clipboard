import tkinter as tk

from gui import ClipboardApp


def main():
    """Create the main window and start the application."""
    root = tk.Tk()
    root.title("Smart Clipboard Manager")
    root.geometry("800x500")
    app = ClipboardApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
