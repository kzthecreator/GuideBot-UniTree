"""Manual M260C corpus collection. No cloud, playback, wake word or DSP."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import select
import sys
import threading
import time
import uuid
import wave

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
from GuideBot.robot.audio.m260c.array import RATE, mix_microphones
from GuideBot.robot.audio.m260c.capture import CAPTURE_FRAMES, microphone_packets

QUESTIONS = REPO/'test/fixtures/audio/questions-20.json'


def load_questions(path=QUESTIONS):
    manifest = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = manifest['questions']
    if len(rows) != 20 or [q['id'] for q in rows] != list(range(1, 21)):
        raise ValueError('Expected the fixed ordered set of 20 questions')
    return manifest


class Cancelled(Exception):
    pass


def collect_question(recorder, question):
    # Do not display the question until the keypress has been recorded as a
    # start. Showing "please speak" before it made users speak before marking.
    at = enter('\n[{}/20] 按 Enter 开始本题（按下后显示题目）：'.format(question['id']), recorder)
    recorder.begin(question, at)
    print('（Enter）请说：'+question['text'], flush=True)
    at = enter('说完后按 Enter：', recorder)
    recorder.end(at)
    print('（Enter）说话结束', flush=True)


def enter(prompt, recorder=None):
    print(prompt, end='', flush=True)
    while True:
        if recorder is not None:
            recorder.check()
        ready, _, _ = select.select([sys.stdin], [], [], .1)
        if not ready:
            continue
        line = sys.stdin.readline()
        at = time.monotonic()
        if not line or line.strip().lower() in {'stop', 'q'}:
            raise Cancelled('operator_stop' if line else 'stdin_closed')
        if line.strip():
            print('请直接按 Enter；stop 结束并保存。', flush=True)
            continue
        return at


class Recorder:
    def __init__(self, directory, manifest, distances, *, control=None, data=None,
                 source=microphone_packets):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.manifest, self.distances = manifest, distances
        self.control, self.data, self.source = control, data, source
        self.lock = threading.RLock()
        self.stopping, self.ready, self.done = threading.Event(), threading.Event(), threading.Event()
        self.stats, self.samples, self.error = {}, 0, None
        self.started = time.monotonic()
        self.active, self.annotations = None, []
        self.events = (self.directory/'events.jsonl').open('w', encoding='utf-8')
        self.index = (self.directory/'capture-index.jsonl').open('w', encoding='utf-8')
        self.thread = threading.Thread(target=self._capture, name='question-recorder', daemon=True)
        self.state = 'prepared'
        self.metadata = dict(schema=1, created_at=datetime.now().astimezone().isoformat(),
            sample_rate=RATE, mono='rounded mean of raw channels 0..5, identical to conversation',
            raw_channels=8, processing='none', cloud=False, playback=False,
            distance_note='Suggested distances only, not measured. Operator moves before each group.',
            planned_distances_m=distances, reference_note='Scripted reference, not verified actual transcription',
            planned_questions=manifest)
        prompt = REPO/manifest['prompt_path']
        if prompt.is_file():
            self.metadata['current_prompt_sha256'] = hashlib.sha256(prompt.read_bytes()).hexdigest()
            (self.directory/'prompt-snapshot.md').write_bytes(prompt.read_bytes())
        self.checkpoint()

    def event(self, event_type, at=None, **fields):
        with self.lock:
            self.events.write(json.dumps(dict(type=event_type, elapsed=(at if at is not None else time.monotonic())-self.started,
                                               written_samples=self.samples, **fields), ensure_ascii=False)+'\n')
            self.events.flush()

    def checkpoint(self):
        with self.lock:
            value = dict(self.metadata, state=self.state, samples=self.samples,
                         stats=dict(self.stats), error=self.error, annotations=self.annotations)
            tmp = self.directory/'session.json.tmp'
            tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            tmp.replace(self.directory/'session.json')

    def start(self):
        self.state = 'recording'
        self.thread.start()
        deadline = time.monotonic()+15
        while not self.ready.wait(.1):
            self.check()
            if time.monotonic() >= deadline:
                raise RuntimeError('等待M260C首包超时')
        self.check()

    def check(self):
        if self.error:
            raise RuntimeError(self.error)
        if self.done.is_set() and not self.stopping.is_set():
            raise RuntimeError('采集提前结束')

    def _capture(self):
        expected = 0
        try:
            with wave.open(str(self.directory/'microphone-16k.wav'), 'wb') as mono, \
                    wave.open(str(self.directory/'microphone-8ch-16k.wav'), 'wb') as raw:
                mono.setparams((1, 2, RATE, 0, 'NONE', ''))
                raw.setparams((8, 2, RATE, 0, 'NONE', ''))
                for seq, block, received in self.source(self.stopping, self.stats,
                        control=self.control, data=self.data, trace=self.event):
                    if block.ndim != 2 or block.shape[1] != 8:
                        raise ValueError('M260C原始帧必须是8通道')
                    pcm = mix_microphones(block).tobytes()
                    with self.lock:
                        if seq != expected:
                            self.event('capture.gap', received, expected_seq=expected, actual_seq=seq,
                                       missing_samples=max(0, seq-expected)*CAPTURE_FRAMES,
                                       policy='record_only_no_padding')
                        expected = seq+1
                        self.index.write(json.dumps(dict(seq=seq, sample_offset=self.samples,
                            samples=len(block), received_elapsed=received-self.started,
                            consumed_elapsed=time.monotonic()-self.started))+'\n')
                        self.index.flush()
                        # writeframes patches the WAV header on each packet so
                        # recordings remain readable even after interruption.
                        mono.writeframes(pcm)
                        raw.writeframes(block.astype('<i2', copy=False).tobytes())
                        self.samples += len(block)
                        self.stats['microphone_packets'] = self.stats.get('microphone_packets', 0)+1
                    self.ready.set()
        except Exception as error:
            self.error = str(error)
            self.event('capture.error', message=self.error)
        finally:
            self.done.set()

    def begin(self, question, at):
        with self.lock:
            if self.active is not None:
                raise ValueError('Previous question is still active')
            self.active = dict(question, start_elapsed=at-self.started, start_sample=self.samples,
                               planned_distance_m=self.distances[question['position_index']-1],
                               actual_distance_m=None, status='recording', verbatim_verified=False)
            self.annotations.append(self.active)
            self.event('speech.start', at, question_id=question['id'])
            self.checkpoint()

    def end(self, at, reason='enter'):
        with self.lock:
            if self.active is None:
                return
            self.active.update(end_elapsed=at-self.started, end_sample=self.samples,
                               end_reason=reason, status='complete' if reason=='enter' else 'interrupted')
            self.event('speech.end', at, question_id=self.active['id'], reason=reason)
            self.active = None
            self.checkpoint()

    def finish(self, reason):
        self.end(time.monotonic(), reason)
        self.stopping.set()
        if self.thread.ident is not None:
            self.thread.join(timeout=20)
            if self.thread.is_alive():
                # Keep handles open for the capture thread; do not race it by
                # exporting or closing its trace files while it still writes.
                self.error = self.error or 'M260C采集线程未在20秒内停止'
                self.state = 'capture_stop_failed'
                self.checkpoint()
                raise RuntimeError(self.error)
        self.state = 'complete' if reason=='complete' and not self.error else 'interrupted'
        try:
            self.export_clips()
            self.event('session.end', reason=reason, error=self.error)
            self.checkpoint()
        finally:
            self.events.close()
            self.index.close()

    def export_clips(self):
        path = self.directory/'microphone-16k.wav'
        if not path.is_file():
            return
        clips = self.directory/'clips'
        clips.mkdir(exist_ok=True)
        with wave.open(str(path), 'rb') as source:
            total = source.getnframes()
            for row in self.annotations:
                start = max(0, row['start_sample']-int(.3*RATE))
                end = min(total, row.get('end_sample',total)+int(.5*RATE))
                name = 'question-{:02d}.wav'.format(row['id'])
                source.setpos(start)
                with wave.open(str(clips/name), 'wb') as target:
                    target.setparams((1, 2, RATE, 0, 'NONE', ''))
                    target.writeframes(source.readframes(max(0,end-start)))
                row.update(clip='clips/'+name, clip_start_sample=start, clip_end_sample=end,
                           speech_start_in_clip_s=(row['start_sample']-start)/RATE,
                           speech_end_in_clip_s=(row.get('end_sample',total)-start)/RATE)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--questions', type=Path, default=QUESTIONS, help='Question JSON; defaults to original 20')
    parser.add_argument('--list', action='store_true', help='Print the fixed questions; no devices')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--distances', default='1,1.5,2,2.5', help='Four suggested distances in meters, 5 questions per position')
    parser.add_argument('--control', default=os.getenv('GUIDEBOT_M260C_SERIAL'))
    parser.add_argument('--data', default=os.getenv('GUIDEBOT_M260C_DATA_SERIAL'))
    args = parser.parse_args(argv)
    distances = [float(value) for value in args.distances.split(',')]
    if len(distances) != 4 or any(not np.isfinite(v) or v <= 0 for v in distances) or distances != sorted(set(distances)):
        parser.error('--distances requires four positive, increasing distances')
    manifest = load_questions(args.questions)
    prompt = REPO/manifest['prompt_path']
    if prompt.is_file() and hashlib.sha256(prompt.read_bytes()).hexdigest() != manifest['prompt_sha256']:
        print('注意：当前prompt与固定题库来源版本不同；本次仍使用固定题库，并单独保存当前prompt快照。', flush=True)
    if args.list:
        for q in manifest['questions']:
            print('{:02d}. [位置{}，建议{}m] {}'.format(q['id'], q['position_index'], distances[q['position_index']-1], q['text']))
        return 0
    if sys.version_info[:2] != (3,8):
        raise RuntimeError('请激活GuideBot Python3.8环境')
    print('只采集M260C原声，不连接云端、不播放回复、不运行唤醒/降噪/AGC/VAD。')
    print('每题两次Enter：先按开始键，题目才会显示；看到“请说”再念，说完再按Enter。移动期间持续录音。')
    print('stop或Ctrl+C提前结束并保存；请先退出其他占用M260C的会话。')
    try:
        enter('按 Enter 授权并开始后台录音，Ctrl+C取消：')
    except (Cancelled,KeyboardInterrupt):
        print('\n已取消，未启动设备。')
        return 0
    os.umask(0o077)
    directory = args.output or Path.home()/'.local/state/guidebot/experiments'/(
        'questions-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    recorder = Recorder(directory, manifest, distances, control=args.control, data=args.data)
    reason = 'incomplete'
    result = 0
    print('录音目录：'+str(recorder.directory.resolve()), flush=True)
    try:
        recorder.start()
        previous_position = None
        for q in manifest['questions']:
            if q['position_index'] != previous_position:
                print('\n请移动至位置{}：建议距阵列{}米，面向阵列，移动后再开始下一题。'.format(
                    q['position_index'], distances[q['position_index']-1]), flush=True)
                previous_position = q['position_index']
            collect_question(recorder, q)
        # Capture the final question's post-roll without another keypress.
        deadline = time.monotonic()+.5
        while time.monotonic() < deadline:
            recorder.check()
            time.sleep(.02)
        reason = 'complete'
    except Cancelled as error:
        reason = str(error)
    except KeyboardInterrupt:
        reason = 'ctrl_c'
    except Exception as error:
        reason, result = 'error', 1
        print('\n采集失败：'+str(error), file=sys.stderr)
    finally:
        recorder.finish(reason)
        print('\n已保存：{}（完成{}/20题）'.format(recorder.directory.resolve(),
            sum(r['status']=='complete' for r in recorder.annotations)), flush=True)
    return result


if __name__ == '__main__':
    sys.exit(main())
