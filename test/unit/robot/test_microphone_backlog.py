"""Backlog recovery never uploads buffered stale UDP audio."""
import socket
import unittest
from unittest.mock import Mock
from GuideBot.robot.audio.runtime import _discard_stale_microphone

class MicrophoneBacklogTests(unittest.TestCase):
    def test_keeps_latest_packet_and_counts_discarded_audio(self):
        sock = Mock()
        sock.recvfrom.side_effect = [(b'old', None), (b'new', None), BlockingIOError()]
        stats = {}
        self.assertEqual(_discard_stale_microphone(sock, b'first', stats), b'new')
        self.assertEqual(stats['microphone_stale_packets_dropped'], 2)
        self.assertEqual(stats['microphone_backlog_resets'], 1)
        sock.recvfrom.assert_called_with(65535, socket.MSG_DONTWAIT)

    def test_no_queued_audio_does_not_reset(self):
        sock = Mock()
        sock.recvfrom.side_effect = BlockingIOError()
        stats = {}
        self.assertEqual(_discard_stale_microphone(sock, b'fresh', stats), b'fresh')
        self.assertNotIn('microphone_backlog_resets', stats)

    def test_unbounded_backlog_fails_instead_of_uploading_stale_input(self):
        sock = Mock()
        sock.recvfrom.return_value = (b'old', None)
        with self.assertRaisesRegex(RuntimeError, '1024'):
            _discard_stale_microphone(sock, b'first', {})

    def test_real_timeout_socket_drains_then_returns_without_waiting(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            receiver.bind(('127.0.0.1', 0))
            receiver.settimeout(.2)
            for packet in (b'old', b'new'):
                sender.sendto(packet, receiver.getsockname())
            stats = {}
            self.assertEqual(_discard_stale_microphone(receiver, b'first', stats), b'new')
            self.assertEqual(receiver.gettimeout(), .2)
            self.assertEqual(stats['microphone_stale_packets_dropped'], 2)
            self.assertEqual(_discard_stale_microphone(receiver, b'fresh', stats), b'fresh')
            self.assertEqual(receiver.gettimeout(), .2)

    def test_socket_timeout_restored_even_when_drain_fails(self):
        sock = Mock()
        sock.gettimeout.return_value = .2
        sock.recvfrom.side_effect = OSError('read failed')
        with self.assertRaisesRegex(OSError, 'read failed'):
            _discard_stale_microphone(sock, b'first', {})
        sock.settimeout.assert_called_once_with(.2)
