"""Run explicitly with python -m pytest -q -s tests/benchmark_project_explorer.py."""
from statistics import median
from time import perf_counter

from test_project_explorer_grid import app  # noqa: F401


def test_refresh_timings(app):
    """Hidden Tk, synthetic Photo rows. Measures callback time excluding painting."""
    seed = list(app.tree_item_to_project.values())
    for count in (75, 300, 1000):
        app.db.data["projects"] = [
            dict(seed[i % len(seed)], id=str(i), project_name=f"Shoot{i}") for i in range(count)
        ]
        for mode in ("list", "grid"):
            app.view_mode.set(mode)
            samples = []
            for _ in range(6):
                start = perf_counter()
                app.refresh_project_list()
                samples.append(1000 * (perf_counter() - start))
            assert len(app.tree_item_to_project) == count
            print(f"{mode:4} {count:4} rows   first {samples[0]:7.2f} ms   repeat {median(samples[1:]):6.2f} ms")


def test_first_grid_draw(app, tk_window):
    """Cold card population at a real window size, including idle layout and paint."""
    tk_window.geometry("1280x800+20+20")
    tk_window.deiconify()
    try:
        tk_window.update()
        seed = list(app.grid_projects)
        for count in (75, 300, 1000):
            rows = {str(i): dict(seed[i % len(seed)], id=str(i), project_name=f"Shoot{i}")
                    for i in range(count)}
            samples = []
            for _ in range(3):
                app.tree_item_to_project = {}
                app._populate_grid_now()
                tk_window.update_idletasks()
                app.tree_item_to_project = rows
                start = perf_counter()
                app._populate_grid_now()
                tk_window.update_idletasks()
                samples.append(1000 * (perf_counter() - start))
            canvas = app.grid_canvas
            print(f"{count:4} rows   {canvas.winfo_width()}x{canvas.winfo_height()}   "
                  f"cold grid {median(samples):7.2f} ms   {len(canvas.find_all())} canvas items")
    finally:
        tk_window.withdraw()


def test_project_switch_with_slow_drive(app, tk_window, monkeypatch):
    """Time the selection callback separately from completion of a 100 ms read."""
    import time
    import project_commands

    original = project_commands.project_details_exists

    def slow_check(row):
        time.sleep(0.1)
        return original(row)

    monkeypatch.setattr(project_commands, "project_details_exists", slow_check)
    tk_window.geometry("1280x800+20+20")
    tk_window.deiconify()
    try:
        tk_window.update()
        samples, completed = [], []
        for index in range(1, 6):
            start = perf_counter()
            app.grid_selected_index = index
            app._select_grid_card(index)
            samples.append(1000 * (perf_counter() - start))
            while app._detail_reader.busy and perf_counter() - start < 3:
                tk_window.update()
                time.sleep(0.001)
            assert app._detail_data and not app._detail_reader.busy
            completed.append(1000 * (perf_counter() - start))
        print(f"100 ms simulated disk delay: median selection callback {median(samples):.2f} ms, "
              f"details complete {median(completed):.2f} ms")
    finally:
        tk_window.withdraw()
