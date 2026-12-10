"""Isolated Enter-triggered G1 narration resume comparison."""
import argparse
from bisect import bisect_right
from datetime import datetime
from functools import partial
import hashlib
import json
from pathlib import Path
import select
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from GuideBot.actions.catalog import Catalog
from GuideBot.actions.service import GestureService
from GuideBot.asset_store import AssetStore, SCENES
from GuideBot.conversation.output import play_segment
from GuideBot.conversation.playback import StreamingSpeaker
from GuideBot.task.guide.assets import read_pcm, wav_info
from GuideBot.task.guide.gestures import validate_segment
from GuideBot.task.guide.resume import remaining_gestures
from GuideBot.task.guide.resume_planner import ResumePlanner
from runtime.app.environment import sdk_environment
from runtime.app.workers.motion import MotionRuntime
from runtime.app.workers.motion_executor import MotionExecutor

RATE = 24000


def approved_points(asset, pcm, plans, point):
    markers = []
    base = text_offset = 0
    for part in ((0, 1) if point == 1 else (2,)):
        plan = json.loads((plans / f'point_{part}.json').read_text(encoding='utf-8'))
        for segment in plan['segments']:
            prepared = segment['prepared']
            segment_text = prepared['text']
            if asset['text'][text_offset:text_offset + len(segment_text)] != segment_text:
                raise ValueError('Approved resume map transcript mismatch')
            start = base + round(segment['start_s'] * RATE)
            end = base + round(segment['end_s'] * RATE)
            digest = hashlib.sha256(pcm[start * 2:end * 2]).hexdigest()
            for marker in prepared['resume_points']:
                if (marker['map_version'] != 2 or marker['source_pcm_sha256'] != digest
                        or not 0 <= marker['offset_samples'] <= round(marker['start_s'] * RATE) < end - start):
                    raise ValueError('Approved resume map does not match scene PCM')
                markers.append(dict(sentence_id=marker['sentence_id'],
                                    opening=marker['opening'], reason=marker['selection_reason'],
                                    text_offset=text_offset + marker['text_offset'],
                                    start_s=start / RATE + marker['start_s'],
                                    sample=start + marker['offset_samples']))
            text_offset += len(segment_text)
        base = end
        if part == 0:
            if asset['text'][text_offset] != '\n':
                raise ValueError('Merged scene opening separator mismatch')
            text_offset += 1
    if base * 2 != len(pcm) or text_offset != len(asset['text']):
        raise ValueError('Approved resume map does not cover the full scene')
    return markers


# Scene hashes bind these operator-approved sample offsets to the auditioned WAVs.
APPROVED_CLAUSE_CUTS = {
    1: ('3b8c3c922120f7abbfa9d089669a71a18669293850d78203995f2829b947532f',
        ((1, 404, 1836523, 1837063), (6, 637, 2937119, 2937659))),
    2: ('5eaec021432e7de0deefe52b3762ba2085ee8d3c46bbfa2455f45228cfb2d162',
        ((14, 314, 1456680, 1460400),)),
}


def hybrid_points(asset, approved, point):
    audio_hash, cuts = APPROVED_CLAUSE_CUTS[point]
    if asset['manifest']['audio_sha256'] != audio_hash:
        raise ValueError('现场录音与已试听确认的切点不匹配')
    additions = [
        dict(sentence_id=f'approved-clause:{review_id}', text_offset=offset,
             opening=asset['text'][offset:offset + 48], reason='approved_clause',
             start_s=quiet_end / RATE, sample=sample)
        for review_id, offset, sample, quiet_end in cuts
    ]
    markers = sorted(approved + additions, key=lambda row: row['text_offset'])
    for previous, current in zip(markers, markers[1:]):
        if (previous['text_offset'] >= current['text_offset']
                or previous['start_s'] >= current['start_s']
                or previous['sample'] >= current['sample']):
            raise ValueError('新增续讲切点与已验收句首顺序不一致')
    return markers


def choose(mode, planner, markers, played, previous):
    if mode == 'current':
        planner.interrupt(played)
        point = planner.previous_boundary()
        return dict(sample=round(point['audio_offset_s'] * RATE),
                    opening=point['next_text'], reason='punctuation_word_start',
                    sentence_id=point['boundary_id'])
    index = bisect_right([row['start_s'] for row in markers], played) - 1
    index = max(0, index, previous)
    return dict(markers[index], index=index)


def run(args, asset, bundle, key, catalog, planner, markers, directory):
    stopping = threading.Event()
    errors = []
    started = threading.Event()
    ended = threading.Event()
    reset = threading.Event()
    audio_stopped = threading.Event()
    rid = None
    with (directory / 'events.jsonl').open('w', encoding='utf-8') as log:
        lock = threading.Lock()

        def record(kind, **fields):
            with lock:
                log.write(json.dumps(dict(kind=kind, monotonic=time.monotonic(), **fields),
                                     ensure_ascii=False, default=str) + '\n')
                log.flush()

        def failure(error):
            errors.append(str(error))
            record('error', message=str(error))
            ended.set()

        def gesture_event(kind, **fields):
            if kind == 'gesture.navigation_ready' and fields.get('response_id') == rid:
                reset.set()
            if kind == 'gesture.error' or (kind == 'gesture.rejected' and
                                           fields.get('reason') == 'invalid_prepared_plan'):
                failure(fields)

        def playback_event(kind, **fields):
            record(kind, **fields)
            if fields.get('response_id') != rid:
                return
            if kind == 'playback.started':
                gestures.submit('playback', rid, origin=time.monotonic())
                started.set()
            if kind == 'playback.stopped':
                audio_stopped.set()
            if kind == 'playback.drained_estimated':
                ended.set()

        motion = MotionRuntime(popen=partial(subprocess.Popen, env=sdk_environment()))
        motion.log_directory = directory
        gestures = GestureService(directory, gesture_event, catalog=catalog,
                                  planner=SimpleNamespace(semantic=True, model='offline-prepared'),
                                  execution_mode='robot',
                                  executor=MotionExecutor(catalog, mode='robot', request=motion.request))
        speaker = StreamingSpeaker(stopping, failure, chunk_ms=200, gain=args.gain,
                                   on_event=playback_event)
        offset, previous = 0.0, 0
        record('experiment', mode=args.mode, scene=asset['id'],
               audio_sha256=asset['manifest']['audio_sha256'],
               actions_sha256=asset['manifest']['actions_sha256'])
        try:
            motion.start()
            gestures.start()
            if not speaker.start():
                raise RuntimeError('G1 扬声器启动失败')
            while True:
                rid = uuid.uuid4().hex
                started.clear()
                ended.clear()
                prepared = remaining_gestures(asset['actions'], offset, catalog)
                record('narration', response_id=rid, offset_s=offset, actions=len(prepared['plans']))
                gestures.submit('prepared', rid, text=json.dumps(prepared, ensure_ascii=False))
                play_segment(speaker, bundle, key, rid, offset_s=offset)
                while not ended.is_set():
                    if motion.process.poll() is not None:
                        raise RuntimeError('动作服务意外退出')
                    if not select.select([sys.stdin], [], [], .1)[0]:
                        continue
                    line = sys.stdin.readline()
                    if not line or line.strip().lower() == 'stop':
                        return
                    if line.strip() or not started.is_set() or ended.is_set():
                        continue
                    played = offset + speaker.estimated_played_seconds(rid)
                    audio_stopped.clear()
                    speaker.interrupt('experiment_enter')
                    reset.clear()
                    gestures.submit('cancel', rid, reason='tour_navigation_handoff')
                    point = choose(args.mode, planner, markers, played, previous)
                    record('resume_selected', response_id=rid, played_s=played,
                           previous_offset_s=offset, **point)
                    offset = point['sample'] / RATE
                    previous = point.get('index', 0)
                    print(f'打断 {played:.3f}s → 续讲 {offset:.3f}s  {point["opening"]}', flush=True)
                    if not reset.wait(5):
                        raise RuntimeError('动作取消未确认')
                    if not audio_stopped.wait(5):
                        raise RuntimeError('扬声器停止未确认')
                    time.sleep(args.pause)
                    break
                else:
                    if errors:
                        raise RuntimeError(errors[-1])
                    return
                if errors:
                    raise RuntimeError(errors[-1])
        except Exception as error:
            record('experiment_failed', message=str(error))
            raise
        finally:
            try:
                speaker.close()
            finally:
                try:
                    gestures.close()
                finally:
                    motion.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--point', type=int, choices=(1, 2), default=2)
    parser.add_argument('--mode', choices=('current', 'approved', 'hybrid'), default='current')
    parser.add_argument('--plans', type=Path,
                        default=Path('/home/kwx/GuideBot-live-A/developer/tour/motion_plans'))
    parser.add_argument('--pause', type=float, default=1.0)
    parser.add_argument('--gain', type=float, default=1.5)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not 0 <= args.pause <= 10 or not 0 < args.gain <= 3:
        parser.error('检查 pause 或 gain 参数')
    key = f'point_{args.point}'
    asset = AssetStore().get(SCENES[key])
    bundle = dict(audio_paths={key: asset['audio']}, max_duration_s=600,
                  audio={key: wav_info(asset['audio'].read_bytes(), max_duration_s=600)})
    pcm = read_pcm(bundle, key)
    catalog = Catalog()
    planner = ResumePlanner(asset['path'] / 'timestamps.json')
    markers = approved_points(asset, pcm, args.plans, args.point)
    if args.mode == 'hybrid':
        markers = hybrid_points(asset, markers, args.point)
    cuts = {marker['sample'] for marker in markers}
    cuts.update(round(row['audio_offset_s'] * RATE) for row in planner.boundaries.values())
    for sample in cuts:
        offset = sample / RATE
        validate_segment(remaining_gestures(asset['actions'], offset, catalog),
                         catalog, len(pcm) / (2 * RATE) - offset)
    print(f'{asset["id"]} · {len(asset["actions"]["plans"])} 个动作 · '
          f'{len(markers)} 个已验收续讲切点 · 共检查 {len(cuts)} 个续播位置')
    if args.check:
        return
    if not sys.stdin.isatty():
        parser.error('真机试验需要交互终端')
    input(f'{args.mode} 模式，按 Enter 启动。播放中 Enter 打断，输入 stop 退出。')
    directory = Path.home() / '.local/state/guidebot/experiments' / (
        f'tour-resume-{args.point}-{args.mode}-{datetime.now():%Y%m%d-%H%M%S-%f}')
    directory.mkdir(parents=True, mode=0o700)
    print(f'日志目录 {directory}', flush=True)
    run(args, asset, bundle, key, catalog, planner, markers, directory)


if __name__ == '__main__':
    main()
