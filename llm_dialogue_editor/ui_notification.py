import os
from threading import Event
import tkinter as tk


class UINotification:
    """Wake the Tk thread without calling Tk from a worker thread."""

    def __init__(self, root, callback):
        self.root = root
        self.callback = callback
        self.pending = None
        if not hasattr(root.tk, "createfilehandler"):
            self.pending = Event()
            self.poll_id = root.after(30, self._poll)
            root.bind("<Destroy>", self._on_destroy, add="+")
            return

        self.read_fd, self.write_fd = os.pipe()
        os.set_blocking(self.read_fd, False)
        os.set_blocking(self.write_fd, False)
        try:
            root.tk.createfilehandler(self.read_fd, tk.READABLE, self._on_readable)
        except Exception:
            os.close(self.read_fd)
            os.close(self.write_fd)
            raise
        root.bind("<Destroy>", self._on_destroy, add="+")

    def notify(self):
        if self.pending is not None:
            self.pending.set()
            return
        if self.write_fd is None:
            return
        try:
            os.write(self.write_fd, b"1")
        except BlockingIOError:
            pass  # A pending notification already wakes the UI thread.

    def _poll(self):
        self.poll_id = self.root.after(30, self._poll)
        if self.pending.is_set():
            self.pending.clear()
            self.callback()

    def _on_readable(self, _fd, _mask):
        try:
            while os.read(self.read_fd, 4096):
                pass
        except BlockingIOError:
            pass
        self.callback()

    def _on_destroy(self, event):
        if event.widget is self.root:
            if self.pending is not None:
                self.root.after_cancel(self.poll_id)
                return
            self.root.tk.deletefilehandler(self.read_fd)
            os.close(self.read_fd)
            os.close(self.write_fd)
            self.read_fd = self.write_fd = None
