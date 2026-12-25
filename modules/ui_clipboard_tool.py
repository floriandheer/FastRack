"""The small window of the tools that put the text on the clipboard right (Format Genres, Format Titles). It stays beside a music
player, so it's no page in FastRack."""
import tkinter as tk
from typing import Callable, Optional

from shared_color_button import make_button
from shared_window_icon import apply_category_icon

POLL_INTERVAL_MS = 250
BG, BG_DARKER, FG, FG_MUTED, BORDER = "#1c2128", "#161b22", "#f0f6fc", "#8b949e", "#30363d"
GREEN, GREEN_HOVER = "#238636", "#2ea043"


class ClipboardTool:
    def __init__(self, root: tk.Tk, name: str, hint: str, normalize: Callable[[str], str], fits: Callable[[str], bool], auto: bool) -> None:
        """fits(text): may it change this by itself? The clipboard also holds what you copied for something else."""
        self.root, self.normalize, self.fits = root, normalize, fits
        root.title(name)
        root.configure(bg=BG)
        root.geometry("440x340")
        root.minsize(380, 300)
        self.auto_var = tk.BooleanVar(value=auto)
        self.topmost_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="")
        self._last_clipboard: Optional[str] = None      # what it saw or wrote last, so it leaves its own text alone
        self._build_ui(name, hint)
        self._apply_topmost()
        self._poll_clipboard()

    def _build_ui(self, name: str, hint: str) -> None:
        outer = tk.Frame(self.root, bg=BG, padx=14, pady=12)
        outer.pack(fill=tk.BOTH, expand=True)
        tk.Label(outer, text=name, bg=BG, fg=FG, font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(outer, text=hint, bg=BG, fg=FG_MUTED, font=("Segoe UI", 9), justify=tk.LEFT).pack(anchor="w", pady=(0, 10))
        for text, variable, command in (("Format what I copy by itself, while this window is open", self.auto_var, None),
                                        ("Keep this window on top", self.topmost_var, self._apply_topmost)):
            tk.Checkbutton(outer, text=text, variable=variable, command=command, bg=BG, fg=FG, activebackground=BG, activeforeground=FG,
                           selectcolor=BG_DARKER, font=("Segoe UI", 9)).pack(anchor="w")

        bottom = tk.Frame(outer, bg=BG)
        bottom.pack(side=tk.BOTTOM, fill=tk.X)
        make_button(bottom, text="Format clipboard", command=self._format_now, bg=GREEN, fg="#ffffff", activebackground=GREEN_HOVER,
                    activeforeground="#ffffff", font=("Segoe UI", 10, "bold"), relief="flat", bd=0, padx=14, pady=7, cursor="hand2").pack(side=tk.RIGHT)
        tk.Label(bottom, textvariable=self.status_var, bg=BG, fg=FG_MUTED, font=("Segoe UI", 9), anchor="w").pack(side=tk.LEFT, fill=tk.X)

        self.preview = tk.Text(outer, height=4, wrap=tk.WORD, bg=BG_DARKER, fg=FG, insertbackground=FG, relief="flat", bd=0, highlightthickness=1,
                               highlightbackground=BORDER, highlightcolor=BORDER, font=("Consolas", 10), padx=8, pady=6)
        self.preview.pack(fill=tk.BOTH, expand=True, pady=10)
        self._set_preview("")

    def _apply_topmost(self) -> None:
        try:
            self.root.attributes("-topmost", bool(self.topmost_var.get()))
        except tk.TclError:
            pass

    def _set_preview(self, text: str) -> None:
        self.preview.configure(state=tk.NORMAL)
        self.preview.delete("1.0", tk.END)
        if text:
            self.preview.insert("1.0", text)
        self.preview.configure(state=tk.DISABLED)

    def _read_clipboard(self) -> Optional[str]:
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return None

    def _write_clipboard(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()              # so it stays there when this window closes

    def _format_now(self) -> None:
        current = self._read_clipboard()
        formatted = self.normalize(current) if current else ""
        if not formatted:
            self.status_var.set("There is no text on the clipboard")
            return
        if formatted == current:
            self.status_var.set("It was right already")
        else:
            self._write_clipboard(formatted)
            self.status_var.set("Formatted: paste it")
        self._last_clipboard = formatted
        self._set_preview(formatted)

    def _poll_clipboard(self) -> None:
        try:
            current = self._read_clipboard() if self.auto_var.get() else None
            if current is not None and current != self._last_clipboard:
                self._last_clipboard = current
                formatted = self.normalize(current) if self.fits(current) else ""
                if formatted and formatted != current:
                    self._write_clipboard(formatted)
                    self._last_clipboard = formatted
                    self._set_preview(formatted)
                    self.status_var.set("Formatted: paste it")
        finally:
            self.root.after(POLL_INTERVAL_MS, self._poll_clipboard)


def run(*about, **more) -> int:
    root = tk.Tk()
    apply_category_icon(root)
    ClipboardTool(root, *about, **more)
    root.mainloop()
    return 0
