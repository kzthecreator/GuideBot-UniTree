"""Python deployment bootstrap. All conversation activation is requested through ROS."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
import queue
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import time
import uuid

from GuideBot.compat import boolean_option
from runtime.app.local_runtime import LocalRuntime
from runtime.app.environment import sdk_environment
from runtime.ipc.channel import call
from runtime.ipc.health import health_span
from runtime.app.terminal_input import TerminalInput

REPO = Path(__file__).resolve().parents[2]




def parser():
    result = argparse.ArgumentParser(description='GuideBot: ROS2-managed voice and gesture system. Enter authorizes hardware.')
    boolean_option(result, 'diagnose-audio', default=None,
                   help='Save audio diagnostics, disabled by default during Qwen Task 1 consultation.')
    boolean_option(result, 'force-submit', default=None,
                   help='Local VAD ends input; Qwen/StepFun commit + response.create; Doubao commit only. Enter remains diagnostic.')
    result.add_argument('--vad-energy', type=int, choices=range(5001), default=4999, metavar='0..5000')
    result.add_argument('--sync-knowledge', dest='sync_knowledge_before_start', action='store_true')
    result.add_argument('--service', choices=('conversation','competition'), help='Choose a business service; omitted opens a menu')
    result.add_argument('--task', type=int, choices=(1,2,3), help='Run only one competition task; omitted runs 1 -> 2 -> 3')
    result.add_argument('--only-audio', action='store_true',
                        help='Run Task 1 → 2 with voice and gestures, without navigation')
    result.add_argument('--elepress-root', type=Path, help='Installed ELEPRESS2 directory for task 3')
    result.add_argument('--fast', action='store_true', help='Shorten the task 1 sandbox recording to its opening and question invitation')
    result.add_argument('--check', action='store_true', help='Validate competition resources without hardware or API')
    result.add_argument('--voice')
    boolean_option(result, 'timestamps', default=None)
    result.add_argument('--voice-provider', choices=('qwen', 'stepfun', 'doubao'),
                        help='Conversation and competition default to qwen (M260C + DPDFNet + AGC)')
    result.add_argument('--gestures', action='store_true', help='Enable simulated gesture planning')
    result.add_argument('--no-motion', action='store_true',
                        help='Skip only live reply gesture LLM planning; navigation and prepared actions are unchanged')
    result.add_argument('--gesture-backend', choices=('simulated','unitree'))
    return result




def conversation_command(line, *, speech_marks=False):
    if not line.strip():return 'mark' if speech_marks else 'stop'
    if line.strip().lower() == 'stop':return 'stop'
    raise ValueError('普通对话不支持打断；输入stop停止会话')


def tour_command(line):
    parts = line.split()
    if not parts:
        return dict(command='wake')
    if len(parts) == 1 and parts[0].isascii() and parts[0].isdecimal() and len(parts[0]) <= 6:
        return dict(command='play_point', fields={'index': int(parts[0])})
    if len(parts) == 1 and parts[0] in {'status','pause','resume','wake'}:
        return dict(command=parts[0])
    if len(parts) in {2,3} and parts[0] == 'arrived':
        fields = dict(point_id=parts[1])
        if len(parts) == 3: fields['task_id'] = parts[2]
        return dict(command='arrived', fields=fields)
    raise ValueError('空回车唤醒，或输入点位编号、status、pause、resume、arrived POINT_ID [TASK_ID]')


def session_control(root, session_id, command, mode, timeout=120):
    deadline = time.monotonic()+timeout
    while True:
        result = call(root/'ipc/ros.sock', dict(op='session', session_id=session_id,
                      generation=1, command=command, mode=mode), max(.1, deadline-time.monotonic()))
        if result['accepted']:
            return result
        if (command == 'stop' and result['reason'] == 'Session transition in progress'
                and time.monotonic() < deadline):
            time.sleep(.05)
            continue
        raise RuntimeError('ROS session rejected: '+result['reason'])


def check_session_health(root, session_id, mode):
    try:
        with health_span(root, 'launcher', 'health.first'):
            return session_control(root, session_id, 'health', mode, 5)
    except socket.timeout:
        print('ROS 健康检查等待超时，正在重试。', flush=True)
        try:
            with health_span(root, 'launcher', 'health.retry'):
                return session_control(root, session_id, 'health', mode, 2)
        except socket.timeout as error:
            raise RuntimeError('ROS 健康检查连续两次超时') from error


def confirm_initialized_start(root, session_id, child, *, timeout=120, input_stream=None):
    """Keep initialization faults visible while waiting for the final Enter."""
    stream = sys.stdin if input_stream is None else input_stream
    deadline = time.monotonic()+timeout
    prompted = False
    while True:
        if child.poll() is not None:raise RuntimeError('Host worker exited during initialization')
        status = call(root/'ipc/resources.sock', dict(op='startup_status',
                      session_id=session_id, generation=1), 2)
        if status['failed']:
            raise RuntimeError('Initialization failed: '+'; '.join(status.get('errors') or ['voice resources stopped']))
        if status['ready'] and not prompted:
            if stream.isatty():
                # Discard keys typed while activate/model loading blocked the
                # launcher. Only an Enter after this prompt may start tasks.
                import termios
                termios.tcflush(stream.fileno(), termios.TCIFLUSH)
            print('初始化检查通过；按最后一次 Enter 开始，Ctrl+C取消：', flush=True)
            prompted = True
        if not prompted and time.monotonic() >= deadline:
            raise TimeoutError('Final initialization readiness timed out')
        readable, _, _ = select.select([stream], [], [], .1)
        if not readable:continue
        line = stream.readline()
        if not line:raise RuntimeError('Interactive final Enter required; task was not started')
        if line.strip().lower() in {'q','stop'}:raise InterruptedError('Cancelled before final startup confirmation')
        if not status['ready'] or not prompted:
            print('初始化尚未完成，本次输入未启动任务。', flush=True)
            continue
        if line.strip():
            print('请按空回车开始，或输入stop取消。', flush=True)
            continue
        call(root/'ipc/resources.sock', dict(op='startup_confirm', session_id=session_id, generation=1), 2)
        return


def diagnostic_enter(root, session_id, tour, pressed_at):
    """Consume logging-only Enter; only tours may fall back to existing control."""
    try:
        result = call(root/'ipc/resources.sock', dict(op='speech_marker', session_id=session_id,
                      generation=1, pressed_at=pressed_at), 2)
    except (OSError, ValueError, RuntimeError) as error:
        print('发言标记失败（'+type(error).__name__+'）；本次回车未执行控制。', flush=True)
        return True
    if not result['handled'] and tour:
        return False
    messages = {'start': '发言开始已标记', 'end': '发言结束已标记',
                'auto_ended': '该段已随豆包回复自动结束',
                'not_listening': '当前非聆听，未开始标记；输入stop退出',
                'inactive': '当前会话未激活，未标记'}
    label = messages.get(result['status'], result['status'])
    print(label + (f"（#{result['mark_id']}）" if 'mark_id' in result else '')+'。', flush=True)
    return True


def stop_worker(process):
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=65)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)




def main(argv=None):
    with ExitStack() as handoff_cleanup:
        return _main(argv, handoff_cleanup)


def _main(argv, handoff_cleanup):
    args = parser().parse_args(argv)
    if sys.version_info[:2] != (3, 8):
        raise RuntimeError('ROS2 Foxy requires Python 3.8; current: '+sys.version.split()[0]+
                           '. Activate the GuideBot Python 3.8 environment before running main.py')
    if args.service is None:
        args.service = 'competition'
    if args.task is not None and args.service != 'competition':
        raise ValueError('--task cannot be combined with another service')
    from GuideBot.conversation.configuration import configuration
    common = configuration()
    args.voice_provider = args.voice_provider or common['provider']
    if args.force_submit is None:
        args.force_submit = common['endpointing']['mode'] == 'local_vad'
    if args.only_audio and (args.service != 'competition' or args.task is not None):
        raise ValueError('--only-audio runs Task 1 → 2 and cannot be combined with --task or --service conversation')
    elevator_enabled = False
    elevator_preparation = None
    elepress_root = args.elepress_root
    if args.service == 'competition':
        from GuideBot.task.runtime import preflight
        navigation_prepared = preflight(vars(args))
        if not args.only_audio and args.task in (None, 3):
            elevator_enabled = True
            if args.check:
                from GuideBot.task.elevator.handoff import resolve_entry
                resolve_entry(elepress_root)
            if not args.check and not sys.stdin.isatty():
                raise RuntimeError('ELEPRESS2 需要现场交互终端')
        if args.check:
            print('比赛资源检查通过；未启动设备或调用API。')
            return 0
        if args.gesture_backend is None and not args.gestures:
            args.gesture_backend = 'unitree'
    elif args.check:
        raise ValueError('--check validates the competition task entry')
    del args.elepress_root
    from runtime.app.services import validate_options, voice_provider
    args.voice_provider = voice_provider(vars(args))
    shared_frontend = True
    validate_options(vars(args))
    # Import-only bootstrap: no SDK initialization, models, recording or playback.
    from GuideBot.conversation.knowledge import load_environment, load_secret
    load_environment()
    if args.voice_provider == 'doubao':
        from GuideBot.conversation.providers.doubao.session import settings
        settings()
    elif args.voice_provider == 'qwen':
        from GuideBot.conversation.providers.qwen.session import settings
        settings(vars(args))
    else:
        load_secret()
    gestures = args.gestures or args.gesture_backend is not None
    if gestures and args.timestamps is False:
        raise ValueError('Gesture text alignment requires timestamps; remove --no-timestamps')
    if gestures and args.service == 'conversation':
        # Promoted after operator acceptance; inherited by all ROS/SDK workers.
        os.environ.setdefault('GUIDEBOT_GESTURE_EXPERIMENT', 'original-end')
    if gestures and not args.no_motion:
        from GuideBot.actions.provider import validate_configuration
        validate_configuration()
    if args.service == 'competition':
        from GuideBot.navigation.lifecycle import acquire_owner
        acquire_owner()
        if not args.only_audio:
            from GuideBot.navigation.initialization import initialize_navigation
            from GuideBot.navigation.lifecycle import prepare_stationary_start
            args.navigation_initialization = initialize_navigation(navigation_prepared['navigation'], args.task)
            args.navigation_initialization = prepare_stationary_start(navigation_prepared['navigation'], args.navigation_initialization)
    mode = 'robot' if args.gesture_backend == 'unitree' else 'simulation' if gestures else 'voice'
    runtime = LocalRuntime(timing=os.environ.get('GUIDEBOT_GESTURE_TIMING_MODE', 'immediate'),
                           prepared_only=args.no_motion)
    session_id = uuid.uuid4().hex
    child = None
    terminal_input = None
    activated = False
    stop_reason = None
    from runtime.app.planner_server import PlannerServer
    planner_server = PlannerServer(runtime.root) if gestures and not args.no_motion else None
    try:
        if planner_server:
            planner_server.start()
        runtime.start()
        args.final_start_confirmation = bool(shared_frontend)
        (runtime.root/'worker.json').write_text(json.dumps(dict(options=vars(args), session_id=session_id)))
        (runtime.root/'worker.json').chmod(0o600)
        (runtime.root/'session.json').write_text(json.dumps(dict(session_id=session_id, generation=1,
            mode=mode, state='standby', voice_directory=str(runtime.root/'session'),
            ros_log=str(runtime.root/'ros.log'))), encoding='utf-8')
        owner_fds=()
        if args.service=='competition':
            from GuideBot.navigation.lifecycle import owner_descriptor
            fd=owner_descriptor()
            if fd is not None:owner_fds=(fd,)
        child = subprocess.Popen([sys.executable, '-m', 'runtime.app.worker', '--root', str(runtime.root)],
                                 cwd=REPO, env=dict(sdk_environment(), GUIDEBOT_GESTURE_TIMING_MODE=runtime.timing),
                                 pass_fds=owner_fds)
        deadline = time.monotonic()+25
        while not (runtime.root/'worker.ready').exists():
            if child.poll() is not None:
                raise RuntimeError('Host worker preparation failed')
            if time.monotonic() > deadline:
                raise TimeoutError('Host worker preparation timed out')
            time.sleep(.1)
        print(f'ROS2 system ready (standby). Session logs: {runtime.root}/session', flush=True)
        denoise = common['listen_denoise'] == 'dpdfnet'
        agc = common['listen_agc']
        processing = ('DPDFNet降噪' if denoise else '原声') + (' → AGC' if agc else '')
        print({'doubao':'豆包','stepfun':'StepFun','qwen':'Qwen'}[args.voice_provider]
              + ' · M260C · 聆听：' + processing + ' · Mode: ' + mode, flush=True)
        if shared_frontend:
            print(('提交策略：本地VAD判停 → ' +
                   ('commit + response.create' if args.voice_provider in ('stepfun','qwen') else 'commit（豆包仍保留云端判停）'))
                  if args.force_submit else '提交策略：云端自动判停（未开启强制提交）', flush=True)
        try:
            input('Press Enter to initialize; Ctrl+C to cancel: ')
        except EOFError:
            raise RuntimeError('Interactive Enter required; hardware was not started') from None
        call(runtime.root/'ipc/resources.sock', dict(op='authorize', session_id=session_id, generation=1))
        session_control(runtime.root, session_id, 'start', mode)
        activated = True
        index = json.loads((runtime.root/'session.json').read_text())
        index['state'] = 'active'
        (runtime.root/'session.json').write_text(json.dumps(index), encoding='utf-8')
        if shared_frontend:
            confirm_initialized_start(runtime.root, session_id, child)
        print('ROS2 session active.', flush=True)
        if args.only_audio:
            print('语音动作联测已启动，按正式顺序运行任务一和任务二，各点位直接进入讲解。', flush=True)
        if args.service == 'competition':
            print('比赛任务已启动；聆听时空回车标记发言，讲稿播放时空回车打断；stop退出。',flush=True)
        else:
            print('请使用已配置的唤醒词；聆听时空回车标记发言起止，stop停止会话。',flush=True)
        if shared_frontend:
            terminal_input = TerminalInput(sys.stdin, lambda at: diagnostic_enter(
                runtime.root, session_id, args.service in {'competition'}, at))
        while True:
            if child.poll() is not None:
                raise RuntimeError('Host worker exited')
            if args.service == 'competition':
                status = call(runtime.root/'ipc/resources.sock', dict(op='competition_status', session_id=session_id, generation=1), 2)
                if status.get('errors'):
                    raise RuntimeError(status['errors'][0])
                if status['completed']:
                    stop_reason = 'competition_completed'
                    if elevator_enabled:
                        from GuideBot.task.elevator.handoff import ensure_vision, resolve_entry

                        def prepare_elevator():
                            entry = resolve_entry(elepress_root)
                            ensure_vision(entry, vision_cleanup)
                            return entry

                        vision_cleanup = handoff_cleanup.enter_context(ExitStack())
                        executor = handoff_cleanup.enter_context(
                            ThreadPoolExecutor(max_workers=1, thread_name_prefix='elevator-vision'))
                        elevator_preparation = executor.submit(prepare_elevator)
                    break
            health = check_session_health(runtime.root, session_id, mode)
            if health['state'] != 'active':
                raise RuntimeError('ROS session ended: '+health['state'])
            if terminal_input is not None:
                try:
                    raw_line = terminal_input.lines.get(timeout=.2)
                except queue.Empty:
                    continue
                readable = True
            else:
                readable, _, _ = select.select([sys.stdin], [], [], .2)
                raw_line = sys.stdin.readline() if readable else None
            if readable:
                if not raw_line:
                    stop_reason = 'terminal_eof'
                    break
                line = raw_line.strip()
                if args.service in {'competition'} and line.lower() == 'stop':
                    stop_reason = 'terminal_stop_command'
                    break
                if args.service not in {'competition'}:
                    try:command=conversation_command(line, speech_marks=shared_frontend)
                    except ValueError as error:
                        print(str(error),flush=True);continue
                    if command == 'mark':
                        diagnostic_enter(runtime.root, session_id, False, time.monotonic())
                        continue
                    if command=='stop':
                        stop_reason='terminal_enter' if not line else 'terminal_stop_command';break
                if args.service in {'competition'}:
                    try:
                        request = tour_command(line)
                        value = call(runtime.root/'ipc/resources.sock', dict(op='tour',
                            session_id=session_id, generation=1, **request), 5)
                        if request['command'] == 'wake':
                            print('已请求回车唤醒；看到“正在听”后请提问。', flush=True)
                        else:
                            print(json.dumps(value, ensure_ascii=False), flush=True)
                    except (ValueError, RuntimeError) as error:
                        print('Tour command rejected: '+str(error), flush=True)
                else:
                    print('输入stop停止会话。' if shared_frontend else 'Press an empty Enter to stop.', flush=True)
    finally:
        if terminal_input is not None:
            terminal_input.close()
        original_error = sys.exc_info()[1]
        if original_error is not None:
            stop_reason = ('launcher_sigint' if isinstance(original_error, KeyboardInterrupt)
                           else f'{type(original_error).__name__}: {original_error}')
        if activated:
            stop_record = dict(reason=stop_reason, time=time.time())
            try:
                (runtime.root/'stop-reason.json').write_text(json.dumps(stop_record), encoding='utf-8')
                print(f'GuideBot stop reason: {stop_reason}', flush=True)
            except OSError:
                pass
        try:
            if activated:
                try:
                    session_control(runtime.root, session_id, 'stop', mode)
                except Exception as cleanup_error:
                    if original_error is None:
                        raise
                    print('Session cleanup also failed: '+str(cleanup_error), flush=True)
        finally:
            # Resource watchdog and cleanup remain available if ROS is already gone.
            try:
                stop_worker(child)
            finally:
                try:
                    runtime.stop()
                finally:
                    if planner_server:
                        planner_server.stop()
        if (runtime.root/'session.json').exists():
            index = json.loads((runtime.root/'session.json').read_text())
            index['state'] = 'closed'
            (runtime.root/'session.json').write_text(json.dumps(index), encoding='utf-8')
        print(f'Session stopped. Logs: {runtime.root}', flush=True)
    result = runtime.root/'session/result.json'
    if result.exists() and json.loads(result.read_text()).get('errors'):
        raise RuntimeError('Voice session reported errors; inspect '+str(result))
    if elevator_preparation is not None:
        from GuideBot.task.elevator.handoff import press_elevator
        return press_elevator(elevator_preparation.result(), close_vision_on_exit=True)
    return 0
