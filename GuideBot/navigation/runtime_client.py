"""Fenced file RPC to the retained navigation node. No ROS process per query."""
import json
import fcntl
import math
from pathlib import Path
import threading
import time
import uuid
from GuideBot.navigation.assets import atomic_json
from GuideBot.navigation.stack import NAV


class NavigationRuntime:
    def __init__(self,root=None,token=None,stopping=None):
        self.root=Path(root) if root is not None else NAV/'logs'
        self.token=token;self.stopping=stopping;self.lock=threading.Lock()

    def status(self):
        try:data=json.loads((self.root/'navigation_runtime_status.json').read_text())
        except (OSError,ValueError):raise RuntimeError('导航常驻服务未就绪；请用当前代码重启导航栈') from None
        updated=data.get('updated_monotonic')
        if (type(updated) not in (int,float) or not math.isfinite(updated)
            or not 0<=time.monotonic()-updated<=2 or not isinstance(data.get('token'),str)):
            raise RuntimeError('导航常驻服务状态已过期')
        if self.token is not None and self.token!=data['token']:raise RuntimeError('导航栈已被替换，拒绝沿用旧位置')
        if data.get('error') or data.get('mode')=='fault':raise RuntimeError('导航常驻服务故障：'+str(data.get('error')))
        if self.token is None:self.token=data['token']
        return data

    def call(self,op,**fields):
        with self.lock, (self.root/'navigation_runtime_command.lock').open('a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise RuntimeError('另一个导航转换正在进行') from None
            self.status();seq=uuid.uuid4().hex;started=time.monotonic()
            request=dict(token=self.token,seq=seq,op=op,expires_monotonic=started+75,**fields)
            atomic_json(self.root/'navigation_runtime_command.json',request)
            while time.monotonic()-started<75:
                if self.stopping is not None and self.stopping.is_set():raise InterruptedError('Navigation stopped')
                try:data=json.loads((self.root/'navigation_runtime_result.json').read_text())
                except (OSError,ValueError):data={}
                if data.get('token')==self.token and data.get('seq')==seq:
                    if data.get('error'):raise RuntimeError('导航转换失败：'+str(data['error']))
                    return dict(data['result'],duration_s=data['duration_s'])
                self.status();time.sleep(.03)
            raise RuntimeError('导航常驻转换等待超时')
