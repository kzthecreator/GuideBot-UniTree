#!/usr/bin/env python3
"""反复唤醒打断与续讲；默认模拟回复，Enter仅标记，不触发打断。"""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import json
import math
import os
from pathlib import Path
import select
import sys
import time
import uuid
# Resolve from the script, independently of VS Code's working directory and
# the number of tool subdirectories.
_repo_root = next(parent for parent in Path(__file__).resolve().parents
                  if (parent / 'main.py').is_file() and (parent / 'GuideBot').is_dir())
sys.path.insert(0, str(_repo_root))

from GuideBot.asset_store import AssetStore
from GuideBot.configuration import REPO
from GuideBot.task.guide.registration import atomic_json
from GuideBot.task.guide.function_resume import FunctionResumeMixin
from GuideBot.task.guide.qwen import QwenLocalResumeSession, QwenParallelSearchResumeSession, QwenTourSession

SCENES={1:'guide_point1_sandbox',2:'guide_point2_company_wall'}


class TrialSession(FunctionResumeMixin,QwenTourSession):
    """The production guide frontend, interrupt controller and function resume."""
    pass


class SimulatedDialogue:
    """Local reply events only; there is no network client in this class."""
    def __init__(self,session,pause):
        self.session,self.pause=session,pause
        self.events=asyncio.Queue();self.task=None

    async def send(self,message):
        event=json.loads(message);kind=event['type']
        if kind=='input_audio_unmute.commit':
            if self.task is None:self.task=asyncio.create_task(self.reply())
        elif kind=='response.cancel' and self.task is not None:
            self.task.cancel()
        elif kind not in {'input_audio_buffer.append','input_audio_mute.commit'}:
            raise ValueError('Unsupported simulated event: '+kind)

    async def reply(self):
        try:
            await self._reply()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self.session.fail(error)

    async def _reply(self):
        await asyncio.sleep(self.pause)
        s=self.session;p=s.planner
        token=p.interruption_id
        s._tool('tour_resume',dict(action='context',interruption_id=token))
        boundary=p.previous_boundary()
        result=s._tool('tour_resume',dict(action='plan',interruption_id=token,resume_text=p.text[boundary['text_offset']:]))
        if not result.get('ok'):raise RuntimeError('Simulated resume plan rejected')
        s.report('experiment.simulated_reply','模拟回答结束，从打断前最近的标点续讲。',
                 simulated_pause_s=self.pause,**boundary)
        rid='simulation-'+uuid.uuid4().hex
        # Use the production reply/drain transition. No fabricated ASR result,
        # TTS audio, cloud request, or Enter-triggered interrupt is involved.
        for event in [dict(type='response.output_text.delta',response_id=rid,delta='模拟回答结束，继续讲解。'),
                      dict(type='response.output_audio.done',response_id=rid,status='completed')]:
            await self.events.put(json.dumps(event,ensure_ascii=False))

    async def recv(self):return await self.events.get()

    async def close(self):
        if self.task is not None:
            self.task.cancel();await asyncio.gather(self.task,return_exceptions=True)


class SimulatedTrial(TrialSession):
    background_qwen = False
    repeat_unanswered_question = False
    simulation_pause=2.0

    @asynccontextmanager
    async def _connected_dialog(self):
        dialogue=SimulatedDialogue(self,self.simulation_pause)
        self.report('experiment.local_dialog','本轮使用本地模拟回复，不连接Qwen。')
        try:yield dialogue
        finally:await dialogue.close()

    def _ready_message(self):
        return '模拟实验就绪：说“小波小波”打断；Enter只标记，模拟等待后自动续讲。'


class AecWakeTrial(SimulatedTrial):
    mark_only = False
    stopped_at = None

    def _ready_message(self):
        return 'AEC 唤醒实验就绪。Enter 标记后请说“小波小波”。'

    def _detect_wake(self, pcm):
        detected = super()._detect_wake(pcm)
        if detected and self.mark_only:
            self.report('experiment.wake_hit', '已识别“小波小波”，继续播放。')
            return False
        return detected

    async def _wake_tour(self, ws, state, rid, source):
        self.stopped_at = None
        await super()._wake_tour(ws, state, rid, source)

    def _playback_event(self, kind, **details):
        super()._playback_event(kind, **details)
        if kind == 'playback.stopped' and details.get('reason') == 'tour_question_begin':
            self.stopped_at = details['stop_finished']

    async def _turns(self, ws, state):
        if state != 'listen':
            return await super()._turns(ws, state)
        deadline = time.monotonic() + 3
        while not self.stopping.is_set():
            if self.stopped_at is not None:
                if time.monotonic() >= self.stopped_at + 1:
                    self.report('experiment.aec_resume', '停播已满 1 秒，恢复讲稿。')
                    await self._finish_question()
                    return 'wake'
            elif time.monotonic() >= deadline:
                raise RuntimeError('等待停播确认超时')
            await asyncio.sleep(.01)
        return 'wake'


def build_trial(args,directory):
    from GuideBot.task.guide.assets import wav_info
    from GuideBot.conversation.m260c import audio_settings
    from GuideBot.conversation.configuration import apply_audio, configuration
    asset=AssetStore().get(SCENES[args.point]);key='point_'+str(args.point)
    if args.mode=='real':
        from GuideBot.conversation.providers.qwen.session import settings
        prepared=apply_audio(settings({'prompt_task':'guide'}))
        cls=QwenLocalResumeSession if args.local_resume else TrialSession
        if getattr(args, 'parallel_search', False):
            cls = QwenParallelSearchResumeSession
    else:
        # Read local voice/DSP settings, never load credentials in simulation.
        cfg=json.loads((REPO/'GuideBot/conversation/providers/qwen/config/realtime.json').read_text())
        prepared=apply_audio(dict(cfg,secret='local-simulation-only',audio=audio_settings(),
                                  knowledge='',greeting=False,lead_ms=0))
        cls=AecWakeTrial if args.mode in {'aec-resume', 'aec-mark'} else SimulatedTrial
    for flag,target in [('control','serial'),('data','data_serial')]:
        if getattr(args,flag):prepared['audio'][target]=getattr(args,flag)
    profile=REPO/'GuideBot/task/guide/providers/qwen/prompt.md'
    tools=json.loads((profile.parent/'skills.json').read_text())['tools']
    if not args.local_resume:
        if 'tour_resume' not in tools:raise ValueError('导览实验需要tour_resume技能')
        from GuideBot.task.guide.skills import resume_tool
        resume_tool('qwen')
    prepared['enable_search']='search' in tools and prepared.get('enable_search',False)
    bundle=dict(definition=dict(bundle_id='wake-repeat-trial',points=[dict(id=key,name=asset['id'],
        script=asset['text'],segments=[dict(key=key,text=asset['text'],start=0,end=len(asset['text']))])]),
        path=asset['path'],max_duration_s=600,
        audio={key:wav_info(asset['audio'].read_bytes(),max_duration_s=600)},audio_paths={key:asset['audio']})
    prompt = profile.read_text()
    session=cls(prepared['secret'],directory,bundle,prompt,
        '当前点位：{point_name}\n当前讲稿：{script}',scene_assets={key:asset},qwen=prepared,
        resume_mode='hybrid' if args.local_resume else 'legacy',
        gestures=False,timestamps=False,diagnose_audio=True,chunk_ms=200,
        gain=args.gain,force_submit=configuration()['endpointing']['mode']=='local_vad' if args.mode=='real' else False)
    session.gesture_cache_status=None
    if args.mode=='simulate':session.simulation_pause=args.pause
    if args.mode=='aec-mark':session.mark_only=True
    return session,asset


def mark_attempt(session,index,at,expected_phrase='小波小波'):
    """Record intended wake speech; deliberately does not call request_wake."""
    rid=session.tour.output_id
    playhead=(session.playback_offset+session.speaker.estimated_played_seconds(rid)) if rid else None
    diagnostic=getattr(session,'audio_diagnostic',None)
    samples=None
    if diagnostic is not None:
        with diagnostic.lock:samples=diagnostic.offsets['microphone']
    row=dict(id=index,expected_phrase=expected_phrase,elapsed_s=at-session.started_at,marked_monotonic=at,
             estimated_playhead_s=playhead,phase=session.tour.phase,
             interaction=session.tour.interaction,capture_sample_offset=samples)
    session.report('experiment.wake_mark','即将说唤醒词的人工标记（不触发打断）。',**row)
    return row


def main(argv=None, *, dialogue_only=False):
    description = 'Task 2 单点语音测试，使用真实 Qwen 问答和续讲。' if dialogue_only else __doc__
    parser=argparse.ArgumentParser(description=description)
    parser.add_argument('--point',type=int,choices=(1,2),default=None if dialogue_only else 1)
    if dialogue_only:
        parser.set_defaults(mode='real', pause=2.)
    else:
        parser.add_argument('--mode',choices=('simulate','real','aec-resume','aec-mark'),default='simulate',
            help='aec-resume 命中停播一秒再续讲，aec-mark 命中只打印。simulate 模拟问答，real 使用 Qwen')
        parser.add_argument('--pause',type=float,default=2.,help='模拟回答等待秒数，默认2；真实模式忽略')
    parser.add_argument('--local-resume', action='store_true', help='Point 2 真实 Qwen 问答，本地选续讲切点')
    parser.add_argument('--parallel-search', action='store_true',
                        help='在 Point 2 本地续讲实验中启用 Qwen 与高德并行查询')
    parser.add_argument('--gain',type=float,default=float(os.getenv('G1_SPEAKER_GAIN','1.5')))
    parser.add_argument('--control',help='M260C控制串口')
    parser.add_argument('--data',help='M260C原始音频串口')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args(argv)
    if not math.isfinite(args.pause) or not 0<=args.pause<=30:parser.error('--pause应为0到30秒')
    if not math.isfinite(args.gain) or not 0<args.gain<=4:parser.error('--gain应在0到4之间')
    if args.point is None:
        try:
            while args.point is None:
                choice = input('请选择 1（point1 沙盘）或 2（point2 企业墙），q 退出：').strip().lower()
                if choice == 'q':
                    return 0
                if choice in ('1', '2'):
                    args.point = int(choice)
        except (EOFError, KeyboardInterrupt):
            return 0
    if args.local_resume and (args.point != 2 or args.mode != 'real'):
        parser.error('--local-resume 需要 Point 2 真实问答模式')
    if args.parallel_search and not args.local_resume:
        parser.error('--parallel-search 需要 --point 2 --local-resume')
    behavior = '识别到“小波小波”时只打印命中' if args.mode == 'aec-mark' else '识别到“小波小波”才打断'
    print(f'播放 point{args.point}，模式 {args.mode}。{behavior}。',flush=True)
    print('播放中空Enter标记双词，输入 single 再按Enter标记单词，输入 stop 结束。',flush=True)
    if args.local_resume:
        print('真实 Qwen 问答，本地锁定续讲切点。', flush=True)
    elif args.mode=='real':
        print('真实模式会连接Qwen：打断后请提问，模型回答并选择续播点。',flush=True)
    try:
        answer=input('按Enter授权加载模型、录音和播放；Ctrl+C取消：')
        if answer.strip():return 0
    except (EOFError,KeyboardInterrupt):return 0
    directory=args.output or Path(os.getenv('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'guidebot/experiments'/(
        'tour-wake-point{}-{}-'.format(args.point,args.mode)+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    directory=directory.expanduser().resolve();directory.mkdir(parents=True,exist_ok=False)
    session=None;markers=[];reason='error';result={};status=1
    metadata=dict(experiment='repeated-tour-wake',point=args.point,mode=args.mode,
        cloud=args.mode=='real',local_resume=args.local_resume,parallel_search=args.parallel_search,wake_words=list(TrialSession.interrupt_wake_words),speaker_chunk_ms=200,simulate_pause_s=args.pause,
        speaker_gain=args.gain,speaker_volume=100,
        enter_semantics='mark about-to-speak only; never requests wake or resume',markers=markers)
    atomic_json(directory/'experiment.json',metadata)
    try:
        session,asset=build_trial(args,directory)
        (directory/'narration-source-24k.wav').write_bytes(asset['audio'].read_bytes())
        (directory/'narration-timestamps.json').write_bytes((asset['path']/'timestamps.json').read_bytes())
        metadata.update(narration_asset=asset['id'],narration_audio_sha256=asset['manifest']['audio_sha256'],
                        wake_words=session.audio_options['wake_words'])
        atomic_json(directory/'experiment.json',metadata)
        session.start()
        metadata['session_started_monotonic']=session.started_at
        atomic_json(directory/'experiment.json',metadata)
        deadline=time.monotonic()+session.startup_timeout_s
        while not session.ready.wait(.1):
            if session.stopping.is_set():raise RuntimeError('; '.join(session.errors) or '实验启动已停止')
            if time.monotonic()>deadline:raise TimeoutError('等待实验就绪超时')
        print('实验已就绪；每次Enter标记后说“小波小波”。日志：'+str(directory),flush=True)
        while True:
            if session.errors:raise RuntimeError('; '.join(session.errors))
            if session.task_completed.is_set() and not session.speaker.is_playing():
                reason='complete';status=0;break
            if session.stopping.is_set():raise RuntimeError('实验意外停止')
            ready,_,_=select.select([sys.stdin],[],[],.05)
            if not ready:continue
            line=sys.stdin.readline();at=time.monotonic()
            if not line or line.strip().lower()=='stop':
                reason='operator_stop' if line else 'stdin_closed';status=0;break
            command = line.strip().lower()
            if command not in ('', 'single'):
                print('空Enter标记双词，single 标记单词，stop 结束。',flush=True)
                continue
            if not session._wake_allowed():
                print('请等讲稿播放后再标记。', flush=True)
                continue
            phrase = '小波' if command == 'single' else '小波小波'
            markers.append(mark_attempt(session,len(markers)+1,at,phrase))
            atomic_json(directory/'experiment.json',metadata)
            print('已标记第{}次，请说“{}”。'.format(len(markers), phrase), flush=True)
    except KeyboardInterrupt:reason='keyboard_interrupt';status=0
    except Exception as error:
        metadata['error']=str(error)
        print('实验失败：'+str(error),file=sys.stderr)
    finally:
        if session is not None:
            try:result=session.stop()
            except Exception as error:metadata['cleanup_error']=str(error);status=1
        metadata.update(stop_reason=reason,result=result)
        atomic_json(directory/'experiment.json',metadata)
        print('实验日志和分阶段录音：'+str(directory),flush=True)
    return status

if __name__=='__main__':raise SystemExit(main())
