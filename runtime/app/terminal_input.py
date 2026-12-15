"""Timestamp stdin independently of a potentially slow ROS health request."""
import queue
import select
import threading
import time


class TerminalInput:
    def __init__(self, stream, on_empty):
        self.stream, self.on_empty = stream, on_empty
        self.lines = queue.Queue()
        self.stopping = threading.Event()
        self.tty = stream.isatty()
        self.thread = threading.Thread(target=self._read, name='terminal-input', daemon=True)
        self.thread.start()

    def _read(self):
        while not self.stopping.is_set():
            if self.tty and not select.select([self.stream], [], [], .1)[0]:
                continue
            if self.stopping.is_set():
                return
            line = self.stream.readline()
            pressed_at = time.monotonic()
            if self.stopping.is_set():
                return
            if line and not line.strip() and self.on_empty(pressed_at):
                continue
            self.lines.put(line)
            if not line:
                return

    def close(self):
        self.stopping.set()
        if self.tty:
            self.thread.join()
