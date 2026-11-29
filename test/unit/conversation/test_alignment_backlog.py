import queue
import unittest
from unittest.mock import Mock
from GuideBot.conversation.alignment.timestamps import StreamingTimestamps

class AlignmentBacklogTests(unittest.TestCase):
    def test_full_ipc_coalesces_without_losing_audio_or_text(self):
        worker=StreamingTimestamps('/tmp/unused',Mock())
        worker.enabled=True
        worker.incoming=queue.Queue(maxsize=1)
        worker.incoming.put(('busy',None,None,0))
        for _ in range(1000):
            worker.send('audio','r',b'\x01\x00'*16)
            worker.send('text_delta','r','字')
        self.assertTrue(worker.enabled)
        self.assertEqual(len(worker.pending),1)
        worker.incoming.get()
        with worker.pending_lock:worker._flush_pending()
        action,rid,bundle,_=worker.incoming.get()
        self.assertEqual(action,'bundle')
        self.assertEqual(bytes(bundle['audio']),b'\x01\x00'*16000)
        self.assertEqual(bundle['text'],'字'*1000)

    def test_cancel_drops_pending_old_audio_before_next_reply(self):
        worker=StreamingTimestamps('/tmp/unused',Mock());worker.enabled=True
        worker.incoming=queue.Queue(maxsize=1);worker.incoming.put(('busy',None,None,0))
        worker.send('audio','old',b'\x00\x00'*16)
        worker.send('cancel','old');worker.send('audio','new',b'\x01\x00'*16)
        self.assertEqual(list(worker.pending),['old','new'])
        self.assertEqual(worker.pending['old'][0],'cancel')
        self.assertNotIn('old',worker.sent_audio_samples)
