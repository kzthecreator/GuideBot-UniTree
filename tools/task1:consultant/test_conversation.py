#!/usr/bin/env python3
"""任务一问答实测：直接聆听，聆听时识别唤醒词后正常退出；不导航或做动作。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import select
import sys
import threading
import time
from types import SimpleNamespace
import uuid

_repo = next(parent for parent in Path(__file__).resolve().parents
             if (parent/'main.py').is_file() and (parent/'GuideBot').is_dir())
sys.path.insert(0, str(_repo))

from GuideBot.compat import boolean_option
from GuideBot.configuration import REPO
from GuideBot.conversation.configuration import configuration
from GuideBot.task.guide.registration import atomic_json
from GuideBot.task.runtime import TaskConversation


def build_trial(args, directory):
    """Use the formal task's provider profile, search whitelist and frontend."""
    from GuideBot.conversation.session import build_session
    common = configuration()
    options = dict(voice_provider=args.voice_provider or common['provider'],
        force_submit=(common['endpointing']['mode']=='local_vad'
                      if args.force_submit is None else args.force_submit),
        gestures=False, timestamps=False, no_motion=True, diagnose_audio=True)
    owner = SimpleNamespace(options=options)
    options, prepared = TaskConversation(owner)._options('consultant')
    prepared['greeting'] = False
    from GuideBot.task.consultant.wake import configure_exit
    configure_exit(prepared)
    session = build_session(options, directory, prepared, None)
    finished = threading.Event()
    wake = {}
    def on_wake(state):
        wake.update(state=state, elapsed_s=time.monotonic()-session.started_at)
        session.report('experiment.consultant.wake_exit', '聆听阶段识别到唤醒词，正常退出问答测试。', state=state)
        finished.set()
    session.task_wake_callback = on_wake
    session.detect_listen_wake = True
    session._initial_dialog_state = lambda: 'listen'
    session._ready_message = lambda: (
        '任务一问答已就绪，请直接提问，无需先唤醒；聆听时说“{}”结束测试；'
        '回复期间不打断，空Enter仅标记发言，stop退出。'.format(
            ' / '.join(session.audio_options['wake_words'])))
    profile = REPO/'GuideBot/task/consultant/providers'/options['voice_provider']
    for name in ('prompt.md','skills.json'):
        (directory/name).write_bytes((profile/name).read_bytes())
    return session, finished, wake, options['voice_provider']


def wait_ready(session, finished):
    deadline = time.monotonic()+session.startup_timeout_s
    while not session.ready.wait(.1):
        if finished.is_set():
            return
        if session.errors or session.stopping.is_set():
            raise RuntimeError('; '.join(session.errors) or '问答启动已停止')
        if time.monotonic()>deadline:
            raise TimeoutError('问答启动超时')


def interact(session, finished, stream=None):
    stream = stream or sys.stdin
    while True:
        if session.errors:
            raise RuntimeError('; '.join(session.errors))
        # The production wake callback sets stopping as well: treat it as success.
        if finished.is_set():
            return 'wake_detected'
        if session.stopping.is_set():
            raise RuntimeError('问答意外停止')
        readable,_,_ = select.select([stream],[],[],.05)
        if not readable:
            continue
        line = stream.readline()
        if not line:
            return 'stdin_closed'
        if line.strip().lower() == 'stop':
            return 'operator_stop'
        if not line.strip():
            session.mark_speech(time.monotonic())
        else:
            print('空Enter仅标记发言起止；stop退出；说唤醒词正常结束。',flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--voice-provider',choices=('qwen','stepfun','doubao'),help='默认沿用conversation配置')
    boolean_option(parser,'force-submit',default=None,help='默认沿用conversation判停配置')
    parser.add_argument('--output',type=Path,help='新建实验目录；不覆盖已有目录')
    args = parser.parse_args(argv)
    print('任务一问答测试：直接开始聆听；不播放欢迎录音、不导航、不执行手势。',flush=True)
    print('云端回复时不打断；聆听阶段识别到配置的唤醒词即退出，不进入任务二。',flush=True)
    try:
        if input('按Enter授权连接云端、加载模型及收音播放；Ctrl+C取消：').strip():
            return 0
    except (EOFError,KeyboardInterrupt):
        return 0
    directory = args.output or Path(os.getenv('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'guidebot/experiments'/(
        'consultant-conversation-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    directory = directory.expanduser().resolve()
    directory.mkdir(parents=True,exist_ok=False)
    session = None; reason = 'error'; status = 1
    metadata = dict(experiment='consultant-conversation', task=1, cloud=True,
                    navigation=False, gestures=False, enter_semantics='speech_log_only')
    atomic_json(directory/'experiment.json',metadata)
    try:
        session, finished, wake, provider = build_trial(args,directory)
        metadata.update(provider=provider,wake= wake)
        session.start()
        wait_ready(session,finished)
        print('问答就绪，请直接提问；聆听时说“{}”退出。日志：{}'.format(
            ' / '.join(session.audio_options['wake_words']),directory),flush=True)
        reason = interact(session,finished)
        status = 0
    except KeyboardInterrupt:
        reason = 'keyboard_interrupt'; status = 0
    except Exception as error:
        metadata['error'] = str(error)
        print('问答测试失败：'+str(error),file=sys.stderr)
    finally:
        if session is not None:
            try:
                result = session.stop()
                atomic_json(directory/'result.json',result)
                if session.errors:
                    metadata['session_errors'] = list(session.errors); status = 1
            except Exception as error:
                metadata['cleanup_error'] = str(error); status = 1
        metadata.update(stop_reason=reason,status=status)
        atomic_json(directory/'experiment.json',metadata)
        print('问答测试结束：{}；日志：{}'.format(reason,directory),flush=True)
    return status


if __name__ == '__main__':
    raise SystemExit(main())
