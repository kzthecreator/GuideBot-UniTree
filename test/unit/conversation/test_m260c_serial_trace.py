"""A valid firmware frame must pass the real session diagnostic callback."""
import io
import json
import struct
import threading
import time
import unittest
from GuideBot.conversation.providers.doubao.session import DoubaoSession
from GuideBot.robot.audio.m260c.serial import serial_frames


class SerialTraceTests(unittest.TestCase):
    def test_valid_frame_logs_through_session_without_argument_collision(self):
        session=DoubaoSession.__new__(DoubaoSession)
        session.log_lock=threading.Lock();session.log=io.StringIO()
        session.started_at=time.monotonic()
        payload=b'\x00'*16
        frame=struct.pack('<BBBHH',0xa5,1,6,len(payload),42)+payload
        frame+=bytes((-sum(frame)&255,))
        frames=serial_frames(None,bytearray(frame),1,trace=session._audio_trace)
        self.assertEqual(next(frames),(6,42,payload))
        frames.close()
        event=json.loads(session.log.getvalue())
        self.assertEqual(event['type'],'serial.frame')
        self.assertEqual(event['frame_kind'],6)
        self.assertEqual(event['message_id'],42)
