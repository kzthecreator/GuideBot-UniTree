import asyncio
from contextlib import asynccontextmanager
import json
import unittest
from unittest.mock import AsyncMock, Mock

from GuideBot.task.guide.qwen_connection import NarrationConnection


class NarrationConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.events = asyncio.Queue()
        self.old = Mock(recv=AsyncMock(side_effect=self.events.get),
                        update_question_context=AsyncMock(return_value=True), send=AsyncMock())
        self.new = Mock(recv=AsyncMock(side_effect=asyncio.Queue().get),
                        update_question_context=AsyncMock(return_value=True), send=AsyncMock())
        self.opening = asyncio.Event()
        self.release = asyncio.Event()
        self.old_closed = asyncio.Event()
        self.trace = Mock()
        self.fail_open = False

        @asynccontextmanager
        async def old():
            try:
                yield self.old
            finally:
                self.old_closed.set()

        @asynccontextmanager
        async def replacement():
            self.opening.set()
            await self.release.wait()
            if self.fail_open:
                raise OSError('offline fixture')
            yield self.new

        context = old()
        self.connection = NarrationConnection((context, await context.__aenter__()),
                                               replacement, self.trace)
        self.connection.wait_for_wake()
        self.connection.refresh_at = self.connection.loop.time()
        self.addAsyncCleanup(self.connection.close)

    async def start_refresh(self):
        receive = asyncio.create_task(self.connection.recv())
        self.addAsyncCleanup(self.cancel_receive, receive)
        await asyncio.wait_for(self.opening.wait(), 1)
        return receive

    async def cancel_receive(self, receive):
        receive.cancel()
        await asyncio.gather(receive, return_exceptions=True)

    async def wait_for_trace(self, event):
        async def until_seen():
            while not any(call.args[0] == event for call in self.trace.call_args_list):
                await asyncio.sleep(.001)
        await asyncio.wait_for(until_seen(), 1)

    async def test_wake_during_refresh_uses_current_connection(self):
        receive = await self.start_refresh()
        await self.cancel_receive(receive)
        self.assertTrue(await self.connection.update_question_context('question during refresh'))
        self.old.update_question_context.assert_awaited_once()
        self.new.update_question_context.assert_not_awaited()
        self.assertFalse(self.old_closed.is_set())
        await self.connection.send(json.dumps(dict(type='input_audio_unmute.commit')))
        self.release.set()
        self.connection.wait_for_wake()
        receive = asyncio.create_task(self.connection.recv())
        self.addAsyncCleanup(self.cancel_receive, receive)
        await self.wait_for_trace('tour.qwen_refresh_ready')
        await asyncio.wait_for(self.old_closed.wait(), 1)
        await self.cancel_receive(receive)
        self.assertTrue(await self.connection.update_question_context('second question'))
        self.new.update_question_context.assert_awaited_once()

    async def test_successful_refresh_switches_after_new_connection_is_ready(self):
        receive = await self.start_refresh()
        self.assertFalse(self.old_closed.is_set())
        self.release.set()
        await self.wait_for_trace('tour.qwen_refresh_ready')
        await asyncio.wait_for(self.old_closed.wait(), 1)
        await self.cancel_receive(receive)
        self.assertTrue(await self.connection.update_question_context('question after refresh'))
        self.new.update_question_context.assert_awaited_once()

    async def test_failed_refresh_leaves_old_connection_ready(self):
        self.fail_open = True
        receive = await self.start_refresh()
        self.release.set()
        await self.wait_for_trace('tour.qwen_refresh_failed')
        self.assertFalse(self.old_closed.is_set())
        await self.cancel_receive(receive)
        self.assertTrue(await self.connection.update_question_context('question after failure'))
        self.old.update_question_context.assert_awaited_once()

    async def test_idle_disconnect_waits_for_candidate_when_visitor_wakes(self):
        receive = await self.start_refresh()
        self.events.put_nowait(json.dumps(dict(type='error', error=dict(code='response_idle_timeout'))))
        await asyncio.wait_for(self.old_closed.wait(), 1)
        await self.cancel_receive(receive)
        preparing = asyncio.create_task(self.connection.update_question_context('offline question'))
        self.addAsyncCleanup(self.cancel_receive, preparing)
        await asyncio.sleep(0)
        self.assertFalse(preparing.done())
        self.release.set()
        self.assertTrue(await asyncio.wait_for(preparing, 1))
        self.new.update_question_context.assert_awaited_once()
