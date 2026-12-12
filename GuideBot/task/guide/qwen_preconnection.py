"""Own the spare Qwen connection while the guide is running locally."""
import asyncio
import json
from contextlib import AsyncExitStack


class QwenPreconnection:
    refresh_s = 120
    retry_s = 5
    wait_s = 7

    def __init__(self, connect, report):
        self.connect = connect
        self.report = report
        self.changed = asyncio.Event()
        self.spare = self.reserved = self.active = None
        self.exits = set()
        self.closed = False
        self.retry_at = 0
        self.worker = asyncio.create_task(self._maintain())

    def _close(self, entry):
        entry[2].cancel()
        task = asyncio.create_task(self._close_entry(entry))
        self.exits.add(task)
        task.add_done_callback(self.exits.discard)

    async def _close_entry(self, entry):
        await asyncio.gather(entry[2], return_exceptions=True)
        try:
            await entry[1].aclose()
        except Exception as error:
            self.report('tour.qwen_close_failed', '关闭问答连接失败。', error=type(error).__name__)

    async def _watch(self, dialogue):
        try:
            while True:
                event = json.loads(await dialogue.recv())
                if event.get('type') == 'error':
                    raise ConnectionError('Qwen idle session error')
        except Exception as error:
            if self.spare and self.spare[0] is dialogue:
                self._close(self.spare)
                self.spare = None
                self.changed.set()
                self.report('tour.qwen_spare_lost', '空闲问答连接中断。', error=type(error).__name__)

    async def _maintain(self):
        loop = asyncio.get_running_loop()
        while not self.closed:
            self.changed.clear()
            if self.active or self.reserved:
                await self.changed.wait()
                continue
            due = max(self.retry_at, self.spare[3] + self.refresh_s if self.spare else 0)
            if due > loop.time():
                try:
                    await asyncio.wait_for(self.changed.wait(), due - loop.time())
                except asyncio.TimeoutError:
                    pass
                continue
            stack = AsyncExitStack()
            try:
                self.report('tour.qwen_preconnect_started', '后台准备问答连接。', refresh=bool(self.spare))
                dialogue = await stack.enter_async_context(self.connect())
            except asyncio.CancelledError:
                await stack.aclose()
                raise
            except Exception as error:
                await stack.aclose()
                self.retry_at = loop.time() + self.retry_s
                self.report('tour.qwen_preconnect_failed', '后台建连失败，将重试。', error=type(error).__name__)
                continue
            old = self.spare
            self.spare = (dialogue, stack, asyncio.create_task(self._watch(dialogue)), loop.time())
            if old:
                self._close(old)
            self.retry_at = 0
            self.changed.set()
            self.report('tour.qwen_preconnect_ready', '后台问答连接已就绪。', refresh=bool(old))

    def reserve(self):
        if self.reserved is None and self.spare:
            self.reserved, self.spare = self.spare, None
            self.reserved[2].cancel()
            self.changed.set()

    async def acquire(self):
        loop = asyncio.get_running_loop()
        started = loop.time()
        while self.reserved is None:
            self.changed.clear()
            self.reserve()
            if self.reserved:
                break
            await asyncio.wait_for(self.changed.wait(), max(0, started + self.wait_s - loop.time()))
        self.active, self.reserved = self.reserved, None
        await asyncio.gather(self.active[2], return_exceptions=True)
        self.report('tour.qwen_connection_used', '使用已初始化的问答连接。', wait_s=loop.time()-started)

    def release(self):
        if self.active or self.reserved:
            self.retry_at = 0
        for entry in (self.active, self.reserved):
            if entry:
                self._close(entry)
        self.active = self.reserved = None
        self.changed.set()

    async def recv(self):
        entry = self.active
        if entry:
            message = await entry[0].recv()
            event = json.loads(message)
            if event.get('type') == 'error' and (event.get('error') or {}).get('code') == 'response_idle_timeout':
                raise ConnectionError('Qwen question session expired')
            return message
        # During narration the background watcher owns the socket.
        await asyncio.Future()

    async def send(self, message):
        await self.active[0].send(message)

    def __getattr__(self, name):
        entry = self.active
        if entry:
            return getattr(entry[0], name)
        raise AttributeError(name)

    async def close(self):
        self.closed = True
        self.worker.cancel()
        await asyncio.gather(self.worker, return_exceptions=True)
        self.release()
        if self.spare:
            self._close(self.spare)
            self.spare = None
        await asyncio.gather(*self.exits, return_exceptions=True)
