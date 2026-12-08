"""Check SeedDuplex TLS/WebSocket/session setup without audio or robot resources."""
import argparse
import asyncio
import json
from pathlib import Path
import ssl
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from GuideBot.conversation.providers.doubao.session import DoubaoSession, settings


async def probe(count, tour_config=None, start_point=0):
    prepared = None
    if tour_config:
        from runtime.app.services import prepare
        prepared = prepare(dict(service='tour', voice_provider='doubao',
                                gesture_backend='unitree', tour_config=str(tour_config)))
        config = prepared['doubao']
    else:
        config = settings()
    results = []
    for index in range(count):
        if prepared is not None:
            from GuideBot.task.guide.doubao import DoubaoTourSession
            from GuideBot.task.guide.controller import TourController
            from GuideBot.task.guide.context import render
            session = DoubaoTourSession.__new__(DoubaoTourSession)
            session.tour = TourController(prepared['bundle']['definition']['points'],
                                          prepared['bundle']['definition']['bundle_id'])
            if not 0 <= start_point < len(session.tour.points):
                raise ValueError('Invalid starting point')
            session.tour.point_index = start_point
            session.last_snapshot = session.tour.snapshot()
            session.last_context = prepared['prompt']+'\n\n'+render(prepared['context_template'], session.tour)
            session.resume_point = None
        else:
            session = DoubaoSession.__new__(DoubaoSession)
        session.provider_options = config
        session.instructions = config['instructions']
        session.dialog_id = None
        session.stopping = threading.Event()
        events = []
        def report(kind, message, **details):
            events.append(dict(type=kind, **details))
            print(kind, json.dumps(details, ensure_ascii=False), flush=True)
        session.report = report
        started = time.monotonic()
        try:
            async with session._connected_dialog() as ws:
                tls = ws.transport.get_extra_info('ssl_object').version()
                await session._send_event(ws, 'session.close')
            result = dict(index=index+1, status='passed', tls=tls,
                          duration_s=time.monotonic()-started, events=events)
        except Exception as error:
            result = dict(index=index+1, status='failed', error_type=type(error).__name__,
                          duration_s=time.monotonic()-started, events=events)
        results.append(result)
        print('connection', index+1, result['status'], round(result['duration_s'], 3), flush=True)
    return dict(openssl=ssl.OPENSSL_VERSION, results=results,
                tour_config=str(tour_config) if tour_config else None, start_point=start_point,
                audio_started=False, robot_started=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, choices=range(1, 6), default=1)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--tour-config', type=Path)
    parser.add_argument('--start-point', type=int, default=0)
    args = parser.parse_args()
    result = asyncio.run(probe(args.count, args.tour_config, args.start_point))
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    return 0 if all(r['status'] == 'passed' for r in result['results']) else 1


if __name__ == '__main__':
    sys.exit(main())
