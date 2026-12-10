"""One final human confirmation after real resource readiness, not thread creation."""
import threading


class StartupGate:
    def __init__(self):
        self.lock = threading.Lock()
        self.released = threading.Event()
        self.owner = None
        self.check = None
        self.announce = None

    def prepare(self, owner, check, announce):
        with self.lock:
            if not self.released.is_set():
                self.owner, self.check, self.announce = owner, check, announce

    def withdraw(self, owner):
        with self.lock:
            if self.owner is owner and not self.released.is_set():
                self.owner = self.check = self.announce = None

    def status(self):
        with self.lock:
            released = self.released.is_set()
            return dict(ready=released or bool(self.check and self.check()), released=released)

    def release(self):
        with self.lock:
            if self.released.is_set():
                return True
            if self.check is None or not self.check():
                raise RuntimeError('初始化尚未就绪或采音已中断，请先检查设备')
            self.announce()
            self.released.set()
            self.owner = self.check = self.announce = None
            return True
