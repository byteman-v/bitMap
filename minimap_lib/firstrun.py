# First start: downloads the game reference with a small progress window and a Cancel button.
# The download is the same routine as the daily update (one request for the commit, one per table - this
# is what the progress counts). The window is tkinter from the standard library, because the main
# pywebview window does not exist yet. Without tkinter the download runs with no window and no cancel.
# Cancel takes effect before the next request; the running request is not interrupted.
import threading

from minimap_lib import gamedata, i18n

STEPS = 1 + len(gamedata.TABLES)
POLL_MS = 100


class Cancelled(Exception):
    pass


def download(ref_dir, on_step=None, cancelled=None, update=gamedata.update, get=gamedata.http_get):
    done = 0

    def counted(url, *args, **kw):
        nonlocal done
        if cancelled and cancelled():
            raise Cancelled()
        data = get(url, *args, **kw)
        done += 1
        if on_step:
            on_step(done, STEPS)
        return data

    return update(ref_dir, get=counted)


def label(done, total):
    return i18n.t("Downloading the game reference… {done} of {total}", done=done, total=total)


def _tk_window(title, on_cancel):
    try:
        import tkinter as tk
        from tkinter import ttk

        root = tk.Tk()
        root.title(title)
        root.resizable(False, False)
        root.attributes("-topmost", True)
        root.protocol("WM_DELETE_WINDOW", on_cancel)
        text = ttk.Label(root, text=label(0, STEPS), padding=(16, 14, 16, 6))
        text.pack(fill="x")
        bar = ttk.Progressbar(root, length=360, maximum=STEPS, mode="determinate")
        bar.pack(padx=16)
        button = ttk.Button(root, text=i18n.t("Cancel"), command=on_cancel)
        button.pack(pady=12)
        root.update_idletasks()
        x = (root.winfo_screenwidth() - root.winfo_width()) // 2
        y = (root.winfo_screenheight() - root.winfo_height()) // 2
        root.geometry(f"+{x}+{y}")
        return root, text, bar, button
    except Exception:
        return None


# Runs work in a background thread while the window shows progress. tkinter is not thread-safe: the worker
# only writes numbers into state, and the window reads them itself every POLL_MS.
def with_progress(work, title, window=_tk_window):
    state = {"done": 0, "total": STEPS, "result": None, "error": None, "finished": False, "cancel": False}

    def cancel():
        state["cancel"] = True

    made = window(title, cancel)
    if made is None:
        return work(None, lambda: False)
    root, text, bar, button = made

    def step(done, total):
        state["done"], state["total"] = done, total

    def run():
        try:
            state["result"] = work(step, lambda: state["cancel"])
        except BaseException as e:
            state["error"] = e
        finally:
            state["finished"] = True

    def poll():
        bar.configure(maximum=state["total"], value=state["done"])
        if state["cancel"]:
            button.configure(state="disabled")
        else:
            text.configure(text=label(state["done"], state["total"]))
        if state["finished"]:
            root.destroy()
        else:
            root.after(POLL_MS, poll)

    threading.Thread(target=run, daemon=True).start()
    root.after(POLL_MS, poll)
    root.mainloop()
    if state["error"] is not None:
        raise state["error"]
    return state["result"]


def run(ref_dir, title):
    return with_progress(lambda on_step, cancelled: download(ref_dir, on_step, cancelled), title)
