"""Open the standard log file picker in its own GUI process."""

import json
import tkinter as tk
from tkinter import filedialog


if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        path = filedialog.askopenfilename(
            parent=root, title="Choose the Log4OM SQLite database for DX history",
            filetypes=[("Log4OM SQLite database", ("*.sqlite", "*.sqlite3", "*.db", "*.db3", "*.sql")),
                       ("ADIF export", ("*.adi", "*.adif")), ("All files", "*")],
        )
        print(json.dumps(path or None))
    finally:
        root.destroy()
