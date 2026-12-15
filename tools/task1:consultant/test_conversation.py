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
        gestures=False, timestamps=False, no_motion=True, diagnose_audio=getattr(args, 'diagnose_audio', None))
    owner = SimpleNamespace(options=options)
    options, prepared = TaskConversation(owner)._options('consultant')
    if options.get('diagnose_audio') is None and options['voice_provider'] == 'qwen':
        options['diagnose_audio'] = True
    if getattr(args, 'hybrid_endpointing', False):
        if options['voice_provider'] != 'qwen' or options['force_submit'] or prepared.get('answer_after_final_asr'):
            raise ValueError('混合判停需要 Qwen 云端自动判停')
        if not prepared['audio'].get('listen_denoise') or not prepared['audio'].get('listen_agc'):
            raise ValueError('混合判停验收需要开启 DPDFNet 降噪和 AGC')
        prepared['hybrid_endpointing'] = True
        if not args.verify_voiceprint:
            prepared['voiceprint_enrollment'] = dict(prepared.get('voiceprint_enrollment', {}), enabled=False)
    elif options['voice_provider'] == 'qwen' and not options['force_submit'] and not prepared.get('answer_after_final_asr'):
        prepared['hybrid_endpointing'] = True
    prepared['greeting'] = False
    from GuideBot.task.consultant.wake import configure_exit
    configure_exit(prepared)
    session = build_session(options, directory, prepared, None)
    session.allow_voiceprint_with_diagnostics = options['voice_provider'] == 'qwen'
    finished = threading.Event()
    wake = {}
    def on_wake(state):
        wake.update(state=state, elapsed_s=time.monotonic()-session.started_at)
        session.report('experiment.consultant.wake_exit', '聆听阶段识别到唤醒词，正常退出问答测试。', state=state)
        finished.set()
    session.task_wake_callback = on_wake
    session.detect_listen_wake = True
    session.mark_question_start_only = True
    session._initial_dialog_state = lambda: 'listen'
    session._ready_message = lambda: (
        '任务一问答已就绪，请直接提问，无需先唤醒；聆听时说“{}”结束测试；'
        '回复期间不打断，空Enter标记提问开始，stop退出。'.format(
            ' / '.join(session.audio_options['wake_words'])))
    profile = REPO/'GuideBot/task/consultant/providers'/options['voice_provider']
    for name in ('prompt.md','skills.json'):
        (directory/name).write_bytes((profile/name).read_bytes())
    if getattr(args, 'verify_voiceprint', False):
        original_report = session.report
        completed_responses = set()

        def report(stage, message, *positional, **details):
            original_report(stage, message, *positional, **details)
            if stage == 'qwen.voiceprint.active_response_completed':
                response_id = details.get('response_id')
                if response_id:
                    completed_responses.add(response_id)
            elif stage == 'playback.drained_estimated' and details.get('response_id') in completed_responses:
                if not session.voiceprint_verified.is_set():
                    session.voiceprint_verified.set()
                    print('voiceprint_verified，声纹验收通过，可以继续提问。', flush=True)
            elif stage.startswith('qwen.voiceprint.') and stage.rsplit('.', 1)[-1] in (
                    'disabled', 'storage_unavailable', 'fallback'):
                session.voiceprint_failure = details.get('reason') or stage
                if session.voiceprint_failure == 'insufficient_samples':
                    print('声纹采样不足，本次声纹验收未通过，继续普通问答。', flush=True)

        session.voiceprint_verified = threading.Event()
        session.voiceprint_failure = None
        session.report = report
    return session, finished, wake, options['voice_provider']


def wait_ready(session, finished):
    deadline = time.monotonic()+session.startup_timeout_s
    ready = getattr(session, 'listen_ready', session.ready)
    while not ready.wait(.1):
        if finished.is_set():
            return
        if session.errors or session.stopping.is_set():
            raise RuntimeError('; '.join(session.errors) or '问答启动已停止')
        if time.monotonic()>deadline:
            raise TimeoutError('问答启动超时')


def interact(session, finished, stream=None):
    stream = stream or sys.stdin
    while True:
        failure = getattr(session, 'voiceprint_failure', None)
        if failure and failure != 'insufficient_samples':
            raise RuntimeError('声纹验收未通过：' + failure)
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
            print('每题开口前按一次空Enter；stop退出；说唤醒词正常结束。',flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--voice-provider',choices=('qwen','stepfun','doubao'),help='默认沿用conversation配置')
    boolean_option(parser,'force-submit',default=None,help='默认沿用conversation判停配置')
    boolean_option(parser, 'diagnose-audio', default=None, help='保存本机音频诊断录音，Qwen 独立测试默认开启')
    parser.add_argument('--hybrid-endpointing', action='store_true',
                        help='Qwen 首轮 server_vad，播完后同步历史并切换 smart_turn_v2')
    parser.add_argument('--verify-voiceprint', action='store_true',
                        help='验证声纹注册、切换及切换后应答，通过后继续问答')
    parser.add_argument('--output',type=Path,help='新建实验目录；不覆盖已有目录')
    args = parser.parse_args(argv)
    if args.hybrid_endpointing:
        if args.voice_provider not in (None, 'qwen') or args.force_submit or args.diagnose_audio is False:
            parser.error('--hybrid-endpointing requires Qwen automatic endpointing and audio diagnostics')
        args.voice_provider = 'qwen'
        args.force_submit = False
        args.diagnose_audio = True
    if args.verify_voiceprint:
        if args.voice_provider not in (None, 'qwen') or args.force_submit:
            parser.error('--verify-voiceprint requires Qwen automatic endpointing')
        from GuideBot.conversation.providers.qwen.voiceprint import voiceprint_oss_settings
        try:
            voiceprint_oss_settings()
        except (OSError, ValueError) as error:
            parser.error(str(error))
        args.voice_provider = 'qwen'
        args.force_submit = False
    print('任务一问答测试：直接开始聆听；不播放欢迎录音、不导航、不执行手势。',flush=True)
    print('云端回复时不打断；聆听阶段识别到配置的唤醒词即退出，不进入任务二。',flush=True)
    print('Qwen 独立测试默认在本机保存诊断音轨。每题开口前按一次空 Enter 标记时间。', flush=True)
    try:
        if input('按Enter授权连接云端、加载模型及收音播放；Ctrl+C取消：').strip():
            return 0
    except (EOFError,KeyboardInterrupt):
        return 0
    directory = args.output or Path(os.getenv('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'guidebot/experiments'/(
        'consultant-conversation-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    directory = directory.expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    session = None; reason = 'error'; status = 1
    metadata = dict(experiment='consultant-conversation', task=1, cloud=True,
                    navigation=False, gestures=False, enter_semantics='question_start_only',
                    hybrid_endpointing=args.hybrid_endpointing)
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
        if args.verify_voiceprint:
            verified = session is not None and session.voiceprint_verified.is_set()
            metadata['voiceprint_verified'] = verified
            if not verified:
                if session is not None and session.voiceprint_failure:
                    metadata['voiceprint_failure'] = session.voiceprint_failure
                status = 1
                metadata['status'] = status
                print('声纹验收未通过，尚未完成切换后的播报。', file=sys.stderr)
        atomic_json(directory/'experiment.json',metadata)
        print('问答测试结束：{}；日志：{}'.format(reason,directory),flush=True)
    return status


if __name__ == '__main__':
    raise SystemExit(main())
