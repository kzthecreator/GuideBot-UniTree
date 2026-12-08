"""Bounded SeedDuplex setup retries; no network or audio devices."""
import asyncio
import ssl
import socket
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from websockets.exceptions import InvalidHandshake
from GuideBot.conversation.providers.doubao.session import DoubaoSession, connection_ssl_context


class DoubaoConnectionTests(unittest.TestCase):
    def session(self):
        session = DoubaoSession.__new__(DoubaoSession)
        session.provider_options = dict(headers={'X-Api-App-Id': 'dummy'})
        session.stopping = threading.Event()
        session.report = Mock()
        session._open_dialog = AsyncMock()
        session._connection_socket = AsyncMock(return_value=Mock())
        return session

    def socket(self):
        return SimpleNamespace(close=AsyncMock())

    def test_default_tls_preserves_certificate_and_hostname_verification(self):
        context = connection_ssl_context()
        self.assertGreaterEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_tcp_limit_is_per_socket_and_failed_address_is_closed(self):
        async def exercise():
            s = DoubaoSession.__new__(DoubaoSession)
            first, second = Mock(), Mock()
            loop = SimpleNamespace(getaddrinfo=AsyncMock(return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.2', 443)),
                (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.3', 443))]),
                sock_connect=AsyncMock(side_effect=[OSError('address unavailable'), None]))
            with patch('GuideBot.conversation.providers.doubao.session.asyncio.get_running_loop', return_value=loop), \
                 patch('GuideBot.conversation.providers.doubao.session.socket.socket', side_effect=[first, second]):
                self.assertIs(await s._connection_socket(), second)
                first.close.assert_called_once()
                second.close.assert_not_called()
                second.setsockopt.assert_called_once_with(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1200)
        asyncio.run(exercise())

    def test_transient_handshake_retries_then_opens_one_session(self):
        async def exercise():
            s = self.session(); ws = self.socket()
            with patch('GuideBot.conversation.providers.doubao.session.connect', new_callable=AsyncMock) as connect, \
                 patch('GuideBot.conversation.providers.doubao.session.asyncio.sleep', new_callable=AsyncMock) as sleep:
                connect.side_effect = [asyncio.TimeoutError(), ws]
                async with s._connected_dialog() as actual:
                    self.assertIs(actual, ws)
                self.assertEqual(connect.await_count, 2)
                sleep.assert_awaited_once_with(1)
                s._open_dialog.assert_awaited_once_with(ws)
                ws.close.assert_awaited_once()
                ids = [c.kwargs['additional_headers']['X-Api-Request-Id'] for c in connect.call_args_list]
                self.assertNotEqual(ids[0], ids[1])
        asyncio.run(exercise())

    def test_connection_failure_is_bounded_and_fits_host_readiness_budget(self):
        async def exercise():
            s = self.session()
            with patch('GuideBot.conversation.providers.doubao.session.connect', new_callable=AsyncMock, side_effect=asyncio.TimeoutError()), \
                 patch('GuideBot.conversation.providers.doubao.session.asyncio.sleep', new_callable=AsyncMock) as sleep:
                with self.assertRaisesRegex(ConnectionError, '连续3次'):
                    async with s._connected_dialog():
                        self.fail('Failed connection must not be yielded')
                self.assertEqual(sleep.await_count, 2)
                s._open_dialog.assert_not_awaited()
            self.assertGreater(s.startup_timeout_s, s.connect_attempts*(s.handshake_timeout_s+s.dialog_timeout_s)+3)
        asyncio.run(exercise())

    def test_permission_failure_is_not_retried(self):
        async def exercise():
            s = self.session()
            error = InvalidHandshake('forbidden')
            error.response = SimpleNamespace(status_code=403)
            with patch('GuideBot.conversation.providers.doubao.session.connect', new_callable=AsyncMock, side_effect=error) as connect, \
                 patch('GuideBot.conversation.providers.doubao.session.asyncio.sleep', new_callable=AsyncMock) as sleep:
                with self.assertRaises(InvalidHandshake):
                    async with s._connected_dialog():
                        self.fail('Permission failure must not be yielded')
                self.assertEqual(connect.await_count, 1)
                sleep.assert_not_awaited()
        asyncio.run(exercise())

    def test_failed_session_setup_closes_socket_before_retry(self):
        async def exercise():
            s = self.session(); first = self.socket(); second = self.socket()
            s._open_dialog.side_effect = [asyncio.TimeoutError(), None]
            with patch('GuideBot.conversation.providers.doubao.session.connect', new_callable=AsyncMock, side_effect=[first, second]), \
                 patch('GuideBot.conversation.providers.doubao.session.asyncio.sleep', new_callable=AsyncMock):
                async with s._connected_dialog() as actual:
                    self.assertIs(actual, second)
                    first.close.assert_awaited_once()
                second.close.assert_awaited_once()
        asyncio.run(exercise())

    def test_active_turn_failure_is_not_replayed_by_setup_retry(self):
        async def exercise():
            s = self.session(); ws = self.socket()
            with patch('GuideBot.conversation.providers.doubao.session.connect', new_callable=AsyncMock, return_value=ws) as connect:
                with self.assertRaises(OSError):
                    async with s._connected_dialog():
                        raise OSError('active turn disconnected')
                self.assertEqual(connect.await_count, 1)
                ws.close.assert_awaited_once()
        asyncio.run(exercise())

    def test_cancellation_during_backoff_does_not_attempt_next_connection(self):
        async def exercise():
            s = self.session()
            with patch('GuideBot.conversation.providers.doubao.session.connect', new_callable=AsyncMock, side_effect=asyncio.TimeoutError()) as connect, \
                 patch('GuideBot.conversation.providers.doubao.session.asyncio.sleep', new_callable=AsyncMock, side_effect=lambda delay: s.stopping.set()):
                with self.assertRaises(asyncio.CancelledError):
                    async with s._connected_dialog():
                        self.fail('Cancelled connection must not be yielded')
                self.assertEqual(connect.await_count, 1)
        asyncio.run(exercise())
