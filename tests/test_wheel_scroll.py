"""Mouse wheel and trackpad scrolling work everywhere, from one shared handler (shared_wheel_scroll).

Whatever scrolls under a mouse wheel must also scroll under a two-finger trackpad swipe, on Windows and macOS:
* Windows sends a precision touchpad as <MouseWheel> with small deltas (a notch is 120). Tk 8.6's own Treeview
  binding computes delta/120 in integer maths, so small deltas scrolled one way only, or not at all.
* Tk 9 (TIP 684) sends a trackpad as <TouchpadScroll>, which <MouseWheel>-only code never sees.
* Panels used to bind_all on <Enter> and unbind_all on <Leave>, so one panel could switch off another's scrolling.
"""

import re
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "modules"))

import shared_wheel_scroll as ws  # noqa: E402
from shared_scrollable_frame import ScrollableFrame  # noqa: E402


@pytest.fixture
def window(tk_window):
    ws.install_wheel_scrolling(tk_window)
    tk_window.deiconify()  # Tk doesn't deliver generated pointer events to an unmapped window
    tk_window.update()
    yield tk_window


@pytest.fixture
def supports_touchpad(window):
    probe = tk.Frame(window)
    try:
        probe.bind("<TouchpadScroll>", lambda e: None)
    except tk.TclError:
        pytest.skip("this Tk predates TIP 684 and has no <TouchpadScroll>")
    finally:
        probe.destroy()


def make_canvas(parent, content_height=2000, view_height=200):
    """A hand-built scrollable canvas, with no scroll code of its own."""
    canvas = tk.Canvas(parent, width=200, height=view_height, highlightthickness=0)
    inner = tk.Frame(canvas, width=200, height=content_height)
    canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.configure(scrollregion=(0, 0, 200, content_height))
    canvas.pack()
    parent.update()
    return canvas, inner


def wheel(widget, delta, shift=False):
    widget.event_generate("<Shift-MouseWheel>" if shift else "<MouseWheel>", delta=delta)


def swipe(widget, dy):
    """A <TouchpadScroll>: %D packs the X delta in the high 16 bits and the signed Y delta in the low 16."""
    widget.event_generate("<TouchpadScroll>", delta=dy & 0xFFFF)


def top(widget):
    return widget.yview()[0]


def test_a_wheel_notch_scrolls_a_plain_canvas(window):
    canvas, _ = make_canvas(window)
    wheel(canvas, -120)
    assert top(canvas) == pytest.approx(ws.WHEEL_NOTCH_PIXELS / 2000)
    wheel(canvas, 120)
    assert top(canvas) == 0.0


def test_small_trackpad_deltas_scroll_both_ways(window):
    """A Windows precision touchpad: a stream of deltas far below one notch."""
    canvas, _ = make_canvas(window)
    for _ in range(10):
        wheel(canvas, -12)
    down = top(canvas)
    assert down == pytest.approx(10 * 12 / 120 * ws.WHEEL_NOTCH_PIXELS / 2000, abs=1 / 2000)
    for _ in range(10):
        wheel(canvas, 12)
    assert top(canvas) < down


def test_deltas_below_a_pixel_add_up(window):
    canvas, _ = make_canvas(window)
    wheel(canvas, -1)  # 0.4 px
    wheel(canvas, -1)
    assert top(canvas) == 0.0
    wheel(canvas, -1)  # 1.2 px in all
    assert top(canvas) == pytest.approx(1 / 2000)


def test_trackpad_swipe_scrolls(window, supports_touchpad):
    canvas, _ = make_canvas(window)
    swipe(canvas, -30)  # fingers up: content up, view down
    assert top(canvas) == pytest.approx(30 / 2000)
    swipe(canvas, 30)
    assert top(canvas) == 0.0


def test_macos_tk86_wheel_deltas_are_lines(window):
    canvas, _ = make_canvas(window)
    state = getattr(window._root(), ws._INSTALLED_ATTR)
    saved, state.delta_in_lines = state.delta_in_lines, True
    try:
        wheel(canvas, -2)
        assert top(canvas) == pytest.approx(2 * ws.AQUA_TK86_PIXELS_PER_DELTA / 2000)
    finally:
        state.delta_in_lines = saved


def test_scrolls_from_over_content_inside_the_canvas(window):
    canvas, inner = make_canvas(window)
    label = tk.Label(inner, text="a card")
    label.place(x=0, y=0)
    window.update()
    wheel(label, -120)
    assert top(canvas) > 0.0


def test_content_that_fits_does_not_scroll(window):
    canvas, _ = make_canvas(window, content_height=100)
    wheel(canvas, -120)
    assert top(canvas) == 0.0


def test_scrollable_frame_scrolls(window):
    frame = ScrollableFrame(window)
    frame.pack()
    tk.Frame(frame.get_frame(), width=200, height=2000).pack()
    frame.canvas.configure(height=200)
    window.update()
    wheel(frame.get_frame(), -120)
    assert top(frame.canvas) > 0.0


def test_a_wheel_over_a_scrollbar_scrolls_what_it_drives(window):
    frame = ScrollableFrame(window)
    frame.pack()
    tk.Frame(frame.get_frame(), width=200, height=2000).pack()
    frame.canvas.configure(height=200)
    window.update()
    wheel(frame.scrollbar, -120)
    assert top(frame.canvas) > 0.0


def test_the_innermost_overflowing_area_scrolls(window):
    """A long text box inside a scrolling panel scrolls itself; one that fits passes the scroll to the panel."""
    canvas, inner = make_canvas(window)
    long_text = tk.Text(inner, height=3, width=20)
    long_text.insert("1.0", "\n".join(str(n) for n in range(100)))
    long_text.place(x=0, y=0)
    short_text = tk.Text(inner, height=10, width=20)
    short_text.insert("1.0", "one line")
    short_text.place(x=0, y=100)
    window.update()

    wheel(long_text, -120)
    assert top(long_text) > 0.0
    assert top(canvas) == 0.0

    wheel(short_text, -120)
    assert top(canvas) > 0.0


@pytest.mark.parametrize("delta", [-15, 15])
def test_a_treeview_scrolls_on_small_deltas_in_both_directions(window, delta):
    tree = ttk.Treeview(window, height=5)
    for n in range(200):
        tree.insert("", "end", text=str(n))
    tree.pack()
    window.update()
    tree.yview_moveto(0.5)
    start = top(tree)
    for _ in range(20):
        wheel(tree, delta)
    assert top(tree) != start
    assert (top(tree) < start) == (delta > 0)


def test_a_listbox_scrolls(window):
    box = tk.Listbox(window, height=5)
    box.insert("end", *range(200))
    box.pack()
    window.update()
    wheel(box, -120)
    assert top(box) > 0.0


def test_a_combobox_or_notebook_under_the_pointer_is_left_alone(window):
    """Scrolling over them scrolls the page; it no longer steps a value or flips a tab."""
    canvas, inner = make_canvas(window)
    combo = ttk.Combobox(inner, values=["a", "b", "c"], state="readonly")
    combo.current(1)
    combo.place(x=0, y=0)
    notebook = ttk.Notebook(inner)
    notebook.add(tk.Frame(notebook, width=50, height=20), text="one")
    notebook.add(tk.Frame(notebook, width=50, height=20), text="two")
    notebook.place(x=0, y=40)
    window.update()

    wheel(combo, -120)
    wheel(notebook, -120)
    assert combo.get() == "b"
    assert notebook.index("current") == 0
    assert top(canvas) > 0.0


def test_shift_wheel_scrolls_sideways(window):
    canvas = tk.Canvas(window, width=200, height=200, highlightthickness=0)
    canvas.configure(scrollregion=(0, 0, 2000, 200))
    canvas.pack()
    window.update()
    wheel(canvas, -120, shift=True)
    assert canvas.xview()[0] > 0.0
    assert top(canvas) == 0.0


def test_a_dialog_never_scrolls_the_window_behind_it(window):
    canvas, inner = make_canvas(window)
    dialog = tk.Toplevel(inner)
    label = tk.Label(dialog, text="nothing to scroll here")
    label.pack()
    dialog.update()
    try:
        wheel(label, -120)
        assert top(canvas) == 0.0
    finally:
        dialog.destroy()


def test_other_scroll_areas_keep_working_after_one_was_used(window):
    """The old per-panel bind_all/unbind_all let one panel switch another off on <Leave>."""
    first, _ = make_canvas(window)
    second, _ = make_canvas(window)
    first.event_generate("<Enter>")
    first.event_generate("<Leave>")
    wheel(second, -120)
    assert top(second) > 0.0
    assert top(first) == 0.0


def test_installing_twice_is_harmless(window):
    canvas, _ = make_canvas(window)
    ws.install_wheel_scrolling(window)
    ws.install_wheel_scrolling(canvas)
    wheel(canvas, -120)
    assert top(canvas) == pytest.approx(ws.WHEEL_NOTCH_PIXELS / 2000)


# Roots that never show a Tk window of their own (only native file dialogs or message boxes), or that hand the
# root straight to an app class which sets it up.
_ROOTS_WITHOUT_TK_CONTENT = {
    "modules/PipelineScript_Business_Contacts.py",        # ContactsApp -> apply_category_icon
    "modules/PipelineScript_Business_InvoiceManager.py",  # InvoiceManager -> apply_category_icon
    "modules/PipelineScript_Data_OpenSyncthing.py",
    "modules/PipelineScript_Photo_EditInAffinity.py",
    "modules/qt_setup.py",                                # a few lines and a bar: nothing in it scrolls
    "modules/shared_message.py",
}


def test_every_tool_window_turns_wheel_scrolling_on():
    """A file that creates a Tk root must set it up through apply_category_icon (which installs wheel scrolling)
    or call install_wheel_scrolling itself."""
    missing = []
    for path in sorted([*REPO_ROOT.glob("*.py"), *REPO_ROOT.glob("modules/**/*.py")]):
        rel = path.relative_to(REPO_ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"\btk\.Tk\(\)", text) or rel in _ROOTS_WITHOUT_TK_CONTENT:
            continue
        if "apply_category_icon" not in text and "install_wheel_scrolling" not in text:
            missing.append(rel)
    assert missing == []


def test_nothing_binds_its_own_wheel_handler():
    """Scroll handling lives in shared_wheel_scroll only; a widget that should scroll just needs to overflow."""
    pattern = re.compile(r"""bind(?:_all|_class)?\([^)]*["']<(?:[\w-]*-)?(?:MouseWheel|TouchpadScroll|Button-[45])>""")
    offenders = []
    for path in sorted([*REPO_ROOT.glob("*.py"), *REPO_ROOT.glob("modules/**/*.py")]):
        if path.name == "shared_wheel_scroll.py":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        offenders += [f"{path.relative_to(REPO_ROOT).as_posix()}: {m.group(0)}" for m in pattern.finditer(text)]
    assert offenders == []
