import asyncio
from contextlib import asynccontextmanager
import unittest

from GuideBot.task.guide.qwen_preconnection import QwenPreconnection


class PreconnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_failed_refresh_keeps_spare_and_questions_replenish(self):
        events = asyncio.Queue()
        pending_refresh = asyncio.Event()
        closed = []
        attempts = 0

        class Dialogue:
            async def recv(self):
                await asyncio.Future()

        @asynccontextmanager
        async def connect():
            nonlocal attempts
            attempts += 1
            if attempts == 2:
                await pending_refresh.wait()
                raise OSError('offline')
            dialogue = Dialogue()
            try:
                yield dialogue
            finally:
                closed.append(dialogue)

        pool = QwenPreconnection(connect, lambda event, *args, **kwargs: events.put_nowait(event))
        pool.refresh_s = .01
        try:
            for expected in ('tour.qwen_preconnect_started', 'tour.qwen_preconnect_ready',
                             'tour.qwen_preconnect_started'):
                self.assertEqual(await asyncio.wait_for(events.get(), 1), expected)
            first = pool.spare[0]
            pending_refresh.set()
            self.assertEqual(await asyncio.wait_for(events.get(), 1), 'tour.qwen_preconnect_failed')
            pool.reserve()
            await pool.acquire()
            self.assertIs(pool.active[0], first)
            self.assertEqual(closed, [])
            pool.release()
            self.assertEqual(await asyncio.wait_for(events.get(), 1), 'tour.qwen_connection_used')
            self.assertEqual(await asyncio.wait_for(events.get(), 1), 'tour.qwen_preconnect_started')
            self.assertEqual(await asyncio.wait_for(events.get(), 1), 'tour.qwen_preconnect_ready')
            await pool.acquire()
            self.assertIsNot(pool.active[0], first)
        finally:
            await pool.close()
        self.assertIn(first, closed)

    async def test_bounded_wait_does_not_cancel_background_connection(self):
        ready = asyncio.Event()

        @asynccontextmanager
        async def connect():
            await ready.wait()
            yield None

        pool = QwenPreconnection(connect, lambda *args, **kwargs: None)
        pool.wait_s = .01
        try:
            with self.assertRaises(asyncio.TimeoutError):
                await pool.acquire()
            self.assertFalse(pool.worker.done())
        finally:
            await pool.close()
