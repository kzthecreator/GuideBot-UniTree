"""Per-response diagnostics; command submission is not physical completion."""
import json
import queue
import threading
from pathlib import Path


class DialogueSummary:
    def __init__(self, directory):
        self.path = Path(directory) / 'gesture-summary.json'
        self.responses = {}

    def start(self):
        self.pending = queue.SimpleQueue()
        self.worker = threading.Thread(target=self._run, name='gesture-summary', daemon=True)
        self.worker.start()

    def submit(self, event):
        self.pending.put(event)

    def close(self):
        self.pending.put(None)
        self.worker.join(timeout=3)

    def _run(self):
        while True:
            event = self.pending.get()
            for index in range(256):
                if event is None:
                    break
                self.observe(event, flush=False)
                if index == 255:
                    break
                try:
                    event = self.pending.get_nowait()
                except queue.Empty:
                    break
            try:
                self.flush()
            except OSError:
                pass
            if event is None:
                return

    def observe(self, event, *, flush=True):
        rid = event.get('response_id')
        if not rid or rid == '__scheduler__':
            return
        row = self.responses.setdefault(rid, dict(response_id=rid, text='', planner_requests=[],
            candidates=[], dispatched=[], scheduled=[], skipped=[], cancelled=[],
            completed=[], alignment=dict(updates=0, anchor_count=0), errors=[]))
        kind = event['kind']
        if kind == 'gesture.text':
            row['text'] = event['text']
            row['text_complete'] = event.get('complete', False)
        elif kind == 'gesture.alignment_snapshot':
            row['alignment'] = dict(updates=row['alignment']['updates']+1,
                                    anchor_count=event['anchor_count'], version=event.get('version'))
        elif kind in {'gesture.planner_started', 'gesture.planner_result'}:
            row['planner_requests'].append(event)
        else:
            field = {'gesture.planned':'candidates', 'gesture.command':'dispatched',
                'gesture.scheduled':'scheduled', 'gesture.revised':'scheduled',
                'gesture.skipped':'skipped', 'gesture.rejected':'skipped',
                'gesture.alignment_rejected':'errors', 'gesture.cancelled':'cancelled',
                'gesture.completed':'completed'}.get(kind)
            if field:
                row[field].append(event)
            if event.get('execution_error'):
                row['errors'].append(event)
        row['updated_monotonic'] = event['monotonic']
        if flush:
            self.flush()

    def flush(self):
        document = dict(note='Live snapshots. Dispatched means command submitted, not physical success. Alignment is estimated; inspect audio/video for actual synchrony.', responses=list(self.responses.values()))
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        temporary.replace(self.path)
