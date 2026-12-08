"""Exercise the active tour with real audio/gesture data and fake I/O.

No microphone, speaker, cloud, ROS runtime or robot is started. Transport wake,
reply drain and silence timeout ordering are covered by the Doubao unit tests.
"""
import argparse
import asyncio
import json
import queue
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO), str(Path(__file__).resolve().parent)]
from prepare_versions import CONFIG, verify
from GuideBot.configuration import read_prompt
from GuideBot.actions.catalog import Catalog
from GuideBot.task.guide.assets import read_pcm
from GuideBot.task.guide.doubao import DoubaoTourSession
from GuideBot.task.guide.gestures import load_gestures, validate_segment


async def terminal_question(session):
    session.loop = asyncio.get_running_loop()
    session.ready.set()
    async def tour_event(kind):
        session._dispatch(kind)
    async def receive():
        await asyncio.Future()
    session._tour_event = tour_event
    reply = queue.Queue()
    session._handle_control(dict(command='wake', fields={}, reply=reply))
    assert reply.get_nowait()[0]
    ws = SimpleNamespace(send=AsyncMock(), recv=receive)
    assert await asyncio.wait_for(session._turns(ws, 'wake'), 1) == 'listen'


def check(config, terminal_wake=False):
    bundle, summary = verify(config)
    gestures = load_gestures(bundle)
    catalog = Catalog()
    trace = []
    with tempfile.TemporaryDirectory() as temp, \
         patch('GuideBot.conversation.m260c.WakeWord'), \
         patch('GuideBot.conversation.core.StreamingSpeaker'):
        session = DoubaoTourSession('offline-only', Path(temp), bundle,
            read_prompt('tour/prompt.md'), read_prompt('tour/context_template.md'),
            doubao=dict(wake_files={}, knowledge='离线测试资料', voice='offline'),
            diagnose_audio=False, aec=False, agc=False, gestures=False)
        session.report = MagicMock()
        session.prepared_gestures = gestures
        session.resume_segments = gestures['segments']
        session.gesture_enabled = True
        session.gestures = MagicMock()
        session._dispatch('start')
        for point in bundle['definition']['points']:
            assert session.tour.point['id'] == point['id']
            for index, segment in enumerate(point['segments']):
                assert session.tour.segment_index == index
                rid = session.tour.output_id
                duration = bundle['audio'][segment['key']]['duration_s']
                session.speaker.estimated_played_seconds.return_value = duration*.55
                if terminal_wake:
                    asyncio.run(terminal_question(session))
                else:
                    session._dispatch('question_begin')
                assert session.tour.output_id is None
                cue = dict(session.resume_point)
                state = session._tour_state()
                assert state['当前点位'] == point['name']
                assert state['续讲开头'] and state['续讲开头'] in segment['text']
                assert 0 <= cue['offset_s'] < duration
                ws = SimpleNamespace(send=AsyncMock())
                asyncio.run(session._handle_tool_calls(ws, [dict(name='get_tour_state', call_id='offline')]))
                tool = json.loads(ws.send.call_args.args[0])['items'][0]
                assert json.loads(tool['content'][0]['text'])['续讲开头'] == state['续讲开头']
                session._dispatch('playback_drained', response_id=rid)
                assert session.tour.segment_index == index
                session.speaker.reset_mock()
                session.gestures.reset_mock()
                session._dispatch('question_finish')
                resumed = session.tour.output_id
                assert resumed is not None and resumed != rid
                actual = b''.join(c.args[1] for c in session.speaker.feed.call_args_list)
                expected = read_pcm(bundle, segment['key'])[round(cue['offset_s']*24000)*2:]
                assert actual == expected
                prepared = json.loads(session.gestures.submit.call_args.kwargs['text'])
                validate_segment(prepared, catalog, duration-cue['offset_s'])
                trace.append(dict(point=point['id'], segment=index, phase='question_finish',
                                  trigger='terminal_enter' if terminal_wake else 'question_begin',
                                  resume_opening=state['续讲开头'], offset_s=cue['offset_s'],
                                  resumed_actions=len(prepared['plans']), audio_suffix_matches=True))
                session._dispatch('playback_drained', response_id=resumed)
            if session.tour.phase == 'NAVIGATING':
                session._dispatch('arrived', point_id=session.tour.nav_target, task_id=session.tour.nav_task)
        assert session.tour.phase == 'COMPLETED'
        session._dispatch('play_point', index=0)
        session.speaker.estimated_played_seconds.return_value = .1
        session._dispatch('question_begin')
        session._dispatch('play_point', index=2)
        selected = session.tour.output_id
        session._dispatch('question_finish')
        assert session.tour.output_id == selected and session.tour.point_index == 2
        session._dispatch('pause')
        assert session.tour.phase == 'PAUSED'
        session._dispatch('resume')
        assert session.tour.phase == 'NARRATING'
        session._dispatch('stop')
        assert session.tour.phase == 'STOPPED'
    return dict(version=summary, trace=trace, status='passed',
                checked=['all_points_and_segments', 'question_begin', 'state_tool',
                         'stale_audio_fenced', 'sentence_resume_audio_and_actions',
                         'manual_arrival', 'completion', 'switch_during_question', 'pause_resume_stop'],
                physical_execution_verified=False, io='mocked')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--terminal-wake', action='store_true')
    parser.add_argument('--config', type=Path, default=CONFIG)
    args = parser.parse_args()
    report = dict(current=check(args.config, args.terminal_wake))
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(encoded+'\n', encoding='utf-8')
    print('PASS: active tour, {} segment interruption/resume checks; no hardware'.format(
        len(report['current']['trace'])))


if __name__ == '__main__':
    main()
