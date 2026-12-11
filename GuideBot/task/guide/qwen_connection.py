"""Maintain an unused Qwen question connection while local narration runs."""
import asyncio
import json

from websockets.exceptions import ConnectionClosed

from GuideBot.conversation.m260c import TourQuestionConnectionTimeout


class NarrationConnection:
    refresh_s = 150
    retry_s = 5
    question_wait_s = 7

    def __init__(self, connection, factory, trace):
        self.loop = asyncio.get_running_loop()
        self.current = connection
        self.factory = factory
        self.trace = trace
        self.refresh_at = self.loop.time() + self.refresh_s
        self.candidate = None
        self.closing = set()
        self.narrating = False
        self.used = False
        self.question_started = False

    @property
    def ws(self):
        return self.current[1].ws

    async def _open(self):
        context = self.factory()
        dialogue = await context.__aenter__()
        return context, dialogue, self.loop.time()

    def _close_context(self, context):
        task = asyncio.create_task(context.__aexit__(None, None, None))
        self.closing.add(task)
        task.add_done_callback(self._closed)

    def _retire(self):
        if self.current is not None:
            context, _ = self.current
            self._close_context(context)
            self.current = None

    def _closed(self, task):
        self.closing.discard(task)
        if not task.cancelled() and task.exception():
            self.trace('tour.qwen_close_failed', error_type=type(task.exception()).__name__)

    def wait_for_wake(self):
        self.narrating = True
        if self.used:
            self._retire()
            self.refresh_at = self.loop.time()
            self.used = False

    def _maintain(self):
        if self.candidate is None and self.loop.time() >= self.refresh_at:
            self.trace('tour.qwen_refresh_started', connected=self.current is not None)
            self.candidate = asyncio.create_task(self._open())

    def _adopt_candidate(self):
        candidate, self.candidate = self.candidate, None
        try:
            context, dialogue, ready_at = candidate.result()
        except Exception as error:
            self.refresh_at = self.loop.time() + self.retry_s
            self.trace('tour.qwen_refresh_failed', error_type=type(error).__name__)
            return
        if self.loop.time() >= ready_at + self.refresh_s:
            self._close_context(context)
            self.refresh_at = self.loop.time()
            return
        self._retire()
        self.current = context, dialogue
        self.refresh_at = ready_at + self.refresh_s
        self.trace('tour.qwen_refresh_ready')

    async def recv(self):
        if not self.narrating:
            return await self.current[1].recv()

        receiver = None
        try:
            while True:
                self._maintain()
                if receiver is None and self.current is not None:
                    receiver = asyncio.create_task(self.current[1].recv())
                pending = [task for task in (receiver, self.candidate) if task is not None]
                if pending:
                    await asyncio.wait(pending, timeout=.1, return_when=asyncio.FIRST_COMPLETED)
                else:
                    await asyncio.sleep(.1)
                if receiver is not None and receiver.done():
                    try:
                        message = receiver.result()
                    except (OSError, ConnectionClosed):
                        message = None
                    receiver = None
                    event = json.loads(message) if message is not None else {}
                    if message is not None and not (
                            event.get('type') == 'error'
                            and (event.get('error') or {}).get('code') == 'response_idle_timeout'):
                        return message
                    self.trace('tour.qwen_narration_disconnected')
                    self._retire()
                    if self.candidate is None:
                        self.refresh_at = self.loop.time()
                if self.candidate is not None and self.candidate.done():
                    if receiver is not None:
                        receiver.cancel()
                        await asyncio.gather(receiver, return_exceptions=True)
                        receiver = None
                    self._adopt_candidate()
        finally:
            if receiver is not None:
                receiver.cancel()
                await asyncio.gather(receiver, return_exceptions=True)

    async def update_question_context(self, instructions):
        self.narrating = False
        deadline = self.loop.time() + self.question_wait_s
        while True:
            if self.current is not None:
                try:
                    if await asyncio.wait_for(self.current[1].update_question_context(instructions), .35):
                        return True
                except (asyncio.TimeoutError, OSError, ConnectionClosed):
                    pass
                self._retire()
                if self.candidate is None:
                    self.refresh_at = self.loop.time()
            remaining = deadline - self.loop.time()
            if remaining <= 0:
                raise TourQuestionConnectionTimeout()
            self._maintain()
            if self.candidate is not None:
                done, _ = await asyncio.wait([self.candidate], timeout=remaining)
                if done:
                    self._adopt_candidate()
            else:
                await asyncio.sleep(min(.1, remaining))

    async def send(self, message):
        if json.loads(message)['type'] == 'input_audio_unmute.commit':
            self.used = True
            self.question_started = True
        await self.current[1].send(message)

    async def close(self):
        if self.candidate is not None:
            self.candidate.cancel()
            result, = await asyncio.gather(self.candidate, return_exceptions=True)
            self.candidate = None
            if isinstance(result, tuple):
                await result[0].__aexit__(None, None, None)
        self._retire()
        await asyncio.gather(*self.closing, return_exceptions=True)
