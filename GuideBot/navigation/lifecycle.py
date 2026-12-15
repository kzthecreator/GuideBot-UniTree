"""Competition navigation: checkpoint at rest, retained low-CPU standby between legs."""
import atexit
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
import uuid

from GuideBot.configuration import REPO
from GuideBot.navigation.assets import atomic_json,map_identity
from GuideBot.navigation.runtime_client import NavigationRuntime
from GuideBot.navigation.stack import NAV,STATE,CONTAINER,nav_environment,container_running,require_navigation,read_pose,wait_navigation_ready

_OWNER=None

def owner_descriptor():return _OWNER

def competition_active():
    try:fd=os.open('/tmp/guidebot-competition-navigation.lock',os.O_RDONLY|os.O_NOFOLLOW)
    except FileNotFoundError:return False
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return True
        return False
    finally:os.close(fd)

def acquire_owner():
    global _OWNER
    if _OWNER is not None:return
    path='/tmp/guidebot-competition-navigation.lock'
    try:
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_RDONLY,0o644)
        os.fchmod(fd,0o644)  # A restrictive per-user umask must not break sharing.
    except FileExistsError:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        os.close(fd);raise RuntimeError('另一个正式任务持有导航；不能同时运行main.py') from None
    _OWNER=fd


def fingerprint(config):return map_identity(NAV/'maps'/(config['map_id']+'.yaml'))[0]


def assert_checkout(runtime_token=None):
    result=subprocess.run(['docker','inspect',CONTAINER],capture_output=True,text=True,check=True,timeout=5)
    inspected=json.loads(result.stdout)[0]
    if runtime_token is not None and (not inspected.get('Args') or inspected['Args'][-1]!=runtime_token):
        raise RuntimeError('导航容器令牌不匹配，拒绝接管或停止')
    mounts={v['Destination']:Path(v['Source']).resolve() for v in inspected['Mounts']}
    for name in ('scripts','config','maps','runtime'):
        if mounts.get('/work/'+name)!=(NAV/name).resolve():
            raise RuntimeError('正式任务不能管理另一份仓库的导航栈；请使用栈所属仓库')


def stop_monitors():
    result=subprocess.run(['docker','ps','--format','{{.Names}}'],capture_output=True,text=True,check=True,timeout=5)
    names=[n for n in result.stdout.splitlines() if re.fullmatch(r'guidebot-(?:browser-rviz|rviz)-\d+-[A-Za-z0-9_-]+',n)]
    for name in names:
        subprocess.run(['docker','stop','-t','3',name],capture_output=True,text=True,check=True,timeout=15)
    # Browser owners clean up VNC/X/web when their viewer exits; wait for our worker too.
    from GuideBot.navigation.browser_monitor import current,worker_alive
    own=current()
    if own:
        directory,state=own
        deadline=time.monotonic()+12
        while worker_alive(state['pid'],directory) and time.monotonic()<deadline:time.sleep(.1)
        if worker_alive(state['pid'],directory):raise RuntimeError('浏览器后台未退出，尚未进入任务')


def watcher_command(checkpoint):
    return ['bash','--noprofile','--norc','-c','source "$1" >/dev/null && shift && exec /usr/bin/python3 "$@"',
        'guidebot-stationary',str(REPO/'runtime/navigation/env.sh'),str(NAV/'scripts/stationary_watch.py'),'--checkpoint',str(checkpoint)]

def watcher_alive(pid,checkpoint):
    if not isinstance(pid,int):return False
    try:
        proc=Path('/proc')/str(pid)
        if proc.stat().st_uid!=os.getuid():return False
        command=(proc/'cmdline').read_bytes().split(b'\0')
        return str(NAV/'scripts/stationary_watch.py').encode() in command and str(checkpoint).encode() in command
    except OSError:return False


def stop_watcher(checkpoint):
    data=json.loads(Path(checkpoint).read_text());pid=data.get('watcher_pid')
    if not isinstance(pid,int):return
    proc=Path('/proc')/str(pid)
    try:
        command=(proc/'cmdline').read_bytes().split(b'\0')
        if str(NAV/'scripts/stationary_watch.py').encode() not in command or str(checkpoint).encode() not in command:return
        os.kill(pid,signal.SIGTERM)
    except (OSError,ProcessLookupError):return
    deadline=time.monotonic()+4
    while proc.exists() and time.monotonic()<deadline:
        try:
            if (proc/'stat').read_text().rsplit(') ',1)[1].startswith('Z'):break
        except OSError:break
        time.sleep(.05)
    else:
        if proc.exists():raise RuntimeError('站定监测未退出，不能启动导航')


def start_watcher(checkpoint):
    checkpoint=Path(checkpoint);status=checkpoint.with_name('stationary-status.json');status.unlink(missing_ok=True)
    data=json.loads(checkpoint.read_text())
    existing=data.get('watcher_pid')
    process=None
    if not watcher_alive(existing,checkpoint):
        process=_spawn_watcher(checkpoint)
        data['watcher_pid']=process.pid;atomic_json(checkpoint,data)
    deadline=time.monotonic()+6
    while time.monotonic()<deadline:
        if process is not None and process.poll() is not None:raise RuntimeError('站定里程计监测启动失败；检查stationary-watch.log')
        try:
            result=json.loads(status.read_text())
            if result.get('checkpoint_id')==data['id'] and result.get('ready'):
                if result.get('moved') or result.get('fault'):raise RuntimeError('保存位姿后检测到移动或里程计故障')
                return
        except (OSError,ValueError):pass
        time.sleep(.05)
    if process is not None:process.terminate();process.wait(timeout=4)
    raise RuntimeError('未收到站定里程计，不进入单点任务')


def _spawn_watcher(checkpoint):
    env=nav_environment()
    env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',OMP_WAIT_POLICY='PASSIVE',GOMP_SPINCOUNT='0')
    with checkpoint.with_name('stationary-watch.log').open('a') as log:
        process=subprocess.Popen(watcher_command(checkpoint),env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    return process


def validate_stationary(checkpoint):
    data=json.loads(Path(checkpoint).read_text())
    try:status=json.loads(Path(checkpoint).with_name('stationary-status.json').read_text())
    except (OSError,ValueError):raise RuntimeError('站定监测缺失，请重新运行main.py确认初始位置') from None
    if (status.get('checkpoint_id')!=data['id'] or not status.get('ready') or
        status.get('pid')!=data.get('watcher_pid') or not watcher_alive(data.get('watcher_pid'),checkpoint) or
        not 0<=time.time()-status.get('updated',0)<=1 or status.get('moved') or status.get('fault') or
        status.get('raw_age_s') is None or status['raw_age_s']>.5):
        raise RuntimeError('站定期间发生位移或里程计失联，旧位姿不可自动恢复；请重新运行main.py定位')
    return data


def stop_stack():
    if container_running(CONTAINER):
        assert_checkout()
        subprocess.run(['docker','stop','-t','8',CONTAINER],capture_output=True,text=True,check=True,timeout=18)
        if container_running(CONTAINER):raise RuntimeError('导航栈未退出')


def snapshot(config,checkpoint,point=None,pose=None,runtime_token=None):
    if pose is None:pose=read_pose(snapshot=True)
    data=dict(id=uuid.uuid4().hex,map_id=config['map_id'],map_sha256=fingerprint(config),
        saved_at=time.time(),point=point,pose=pose,raw_odom=pose['raw_odom'],runtime_token=runtime_token)
    try:
        prior=json.loads(Path(checkpoint).read_text())
        if watcher_alive(prior.get('watcher_pid'),checkpoint):data['watcher_pid']=prior['watcher_pid']
    except (OSError,ValueError):pass
    atomic_json(checkpoint,data)
    return data


def cleanup_parked_start(checkpoint):
    """Cancel before task activation without leaving an inactive stack behind."""
    stop_watcher(checkpoint)
    data=json.loads(Path(checkpoint).read_text())
    if not data.get('runtime_token') or not container_running(CONTAINER):return
    runtime=NavigationRuntime(token=data['runtime_token'])
    try:status=runtime.status()
    except RuntimeError:return
    if status.get('mode')=='standby':
        assert_checkout(runtime.token);stop_stack()


def prepare_stationary_start(config,initial):
    acquire_owner();assert_checkout()
    runtime=NavigationRuntime();runtime.status()
    while True:
        answer = input('请核对RViz中位置、朝向和激光；Enter检查轮廓，通过后关闭监控并进入待机（q取消）：').strip()
        if answer:
            raise RuntimeError('尚未确认定位；未停止导航或开始任务')
        try:
            pose = read_pose(snapshot=True, check_footprint=True)
        except RuntimeError:
            print('无法核验机器人轮廓，请确认地图和定位已就绪，再按 Enter 重试。', flush=True)
            continue
        if pose.get('footprint_clear') is True:
            break
        print('轮廓检查未通过：当前估计位姿的机器人轮廓与地图阻挡区域重叠。'
              'RViz 保持打开，请核对实际站位并调整定位，再按 Enter 重试。', flush=True)
    directory=STATE/('competition-'+uuid.uuid4().hex);directory.mkdir(parents=True,mode=0o700)
    checkpoint=directory/'pose-checkpoint.json'
    try:
        stop_monitors()
        runtime.call('standby',bridge_stopped=True)
        snapshot(config,checkpoint,initial.get('point'),pose=pose,runtime_token=runtime.token)
    except BaseException:
        if checkpoint.exists():stop_watcher(checkpoint)
        # Enter already authorized parking, and no task/velocity bridge has
        # started. Do not leave an unusable inactive container on failure.
        try:
            assert_checkout(runtime.token);stop_stack()
        except Exception as cleanup_error:
            print('导航初始化清理未完成：'+str(cleanup_error),flush=True)
        raise
    atexit.register(cleanup_parked_start,checkpoint)
    print('位姿已保存、RViz已关闭；导航常驻低CPU待机。',flush=True)
    return dict(initial,checkpoint=str(checkpoint))


class StationaryStack:
    def __init__(self,config,checkpoint,emit=lambda *a,**k:None,stopping=None):
        self.config,self.checkpoint,self.emit=config,Path(checkpoint),emit
        self.started=False;self.process=None;self.closed=False
        self.stopping=stopping
        saved=json.loads(self.checkpoint.read_text())
        self.runtime=NavigationRuntime(token=saved.get('runtime_token'),stopping=stopping)
        self.resident=bool(saved.get('runtime_token'))

    @contextmanager
    def phase(self,name):
        started=time.monotonic()
        self.emit('navigation.phase_started',phase=name)
        try:
            yield
        except BaseException as error:
            self.emit('navigation.phase_failed',phase=name,duration_s=round(time.monotonic()-started,3),error=type(error).__name__)
            raise
        else:
            self.emit('navigation.phase_finished',phase=name,duration_s=round(time.monotonic()-started,3))

    def resume(self):
        if self.closed or (self.stopping is not None and self.stopping.is_set()):raise InterruptedError('Navigation stopped')
        data=json.loads(self.checkpoint.read_text())
        if data['map_id']!=self.config['map_id'] or data['map_sha256']!=fingerprint(self.config):
            raise RuntimeError('地图已改变，拒绝旧位姿先验')
        if not self.resident or not container_running(CONTAINER):raise RuntimeError('常驻导航栈已退出，请重新初始化main.py')
        assert_checkout(self.runtime.token)
        if self.runtime.status().get('mode')!='standby':raise RuntimeError('导航栈未处于本站待机状态')
        self.emit('navigation.restoring',point=data.get('point'))
        with self.phase('resume_retained_navigation'):
            result=self.runtime.call('resume',pose=data['pose'])
        self.started=True
        self.emit('navigation.restored',point=data.get('point'))

    def suspend(self,point):
        if not self.started:raise RuntimeError('Navigation stack is not owned by this leg')
        with self.phase('park_retained_navigation'):
            result=self.runtime.call('standby',bridge_stopped=True)
        with self.phase('save_pose_checkpoint'):
            snapshot(self.config,self.checkpoint,point,pose=result['pose'],runtime_token=self.runtime.token)
        self.started=False
        self.emit('navigation.stationary',point=point,checkpoint=str(self.checkpoint))

    def close(self):
        if self.closed:return
        self.closed=True
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix='stationary-cleanup') as executor:
            watcher = executor.submit(stop_watcher, self.checkpoint)
            if self.resident and container_running(CONTAINER):
                # Preserve the session fence: never stop a replacement stack.
                try:status=self.runtime.status()
                except RuntimeError:
                    status=json.loads((NAV/'logs/navigation_runtime_status.json').read_text())
                    if status.get('token')!=self.runtime.token:raise
                assert_checkout(self.runtime.token);stop_stack()
            watcher.result()
