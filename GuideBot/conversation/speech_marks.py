"""Human speech boundaries for offline review; no audio or dialogue control."""
import threading
import time


class SpeechMarks:
    def __init__(self, emit, clock=time.monotonic):
        self.emit, self.clock = emit, clock
        self.lock = threading.Lock()
        self.counter = self.listen_id = 0
        self.active = None
        self.pending = []
        self.last_auto_end = None
        self.closed = False

    def _emit(self, kind, **fields):
        try:
            self.emit(kind, listen_id=self.listen_id, **fields)
        except OSError:
            pass  # Diagnostics must never stop the dialogue.

    def _end(self, at, reason):
        mark = self.active
        self.active = None
        self._emit('end', mark_id=mark['id'], start_at=mark['start'], marked_at=at,
                   duration_s=max(0., at-mark['start']), reason=reason)
        return mark

    def _finish(self, reason):
        at = self.clock()
        if self.active is not None:
            self._end(at, reason)
        if self.pending:
            self._emit('unanswered', marked_at=at, mark_ids=list(self.pending), reason=reason)
            self.pending.clear()

    def new_listen(self):
        with self.lock:
            if self.closed:
                return
            self._finish('listen_restarted_without_reply')
            self.listen_id += 1

    def toggle(self, listening, pressed_at=None):
        at = self.clock() if pressed_at is None else pressed_at
        with self.lock:
            if self.closed:
                return dict(handled=False, status='inactive')
            if self.last_auto_end is not None:
                start, end, mark_id = self.last_auto_end
                if start <= at <= end:
                    self._emit('ignored', marked_at=at, mark_id=mark_id, reason='reply_already_ended')
                    return dict(handled=True, status='auto_ended', mark_id=mark_id)
            if self.active is not None:
                mark = self._end(at, 'enter')
                return dict(handled=True, status='end', mark_id=mark['id'])
            return self._start(listening, at)

    def start(self, listening, pressed_at=None):
        at = self.clock() if pressed_at is None else pressed_at
        with self.lock:
            if self.closed:
                return dict(handled=False, status='inactive')
            if listening and self.active is not None:
                self._end(at, 'next_question')
            return self._start(listening, at)

    def _start(self, listening, at):
        if not listening:
            self._emit('ignored', marked_at=at, reason='not_listening')
            return dict(handled=False, status='not_listening')
        self.counter += 1
        self.active = dict(id=self.counter, start=at)
        self.pending.append(self.counter)
        self._emit('start', marked_at=at, mark_id=self.counter)
        return dict(handled=True, status='start', mark_id=self.counter)

    def transcript(self, text, turn):
        with self.lock:
            if self.pending:
                self._emit('asr', marked_at=self.clock(), mark_ids=list(self.pending),
                           transcript=text, turn=turn)

    def reply(self, response_id):
        with self.lock:
            if not self.pending:
                return
            at = self.clock()
            if self.active is not None:
                mark = self._end(at, 'cloud_reply')
                self.last_auto_end = (mark['start'], at, mark['id'])
            # Multiple attempts may precede one cloud turn. Record candidates,
            # never claim that every marked question received its own answer.
            self._emit('reply', marked_at=at, response_id=response_id, mark_ids=list(self.pending))
            self.pending.clear()

    def finish(self, reason):
        with self.lock:
            if reason == 'session_stopped':
                self.closed = True
            self._finish(reason)
