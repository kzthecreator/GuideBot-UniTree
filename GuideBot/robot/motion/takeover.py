"""Cooperative handoff of the shared motion controller; never remove its lock."""
import fcntl
import os
from pathlib import Path
import signal
import stat
import time

from .client import request as socket_request, SOCKET_NAME

LOCK = Path('/tmp/g1_arm_motion_library.lock')


def lock_owner(path=LOCK):
    try:info=path.stat()
    except FileNotFoundError:return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or path.is_symlink():
        raise RuntimeError('Invalid shared motion lock')
    for line in Path('/proc/locks').read_text().splitlines():
        parts=line.split()
        if len(parts)<6 or parts[1]!='FLOCK' or parts[3]!='WRITE':continue
        device=parts[5].split(':')
        if len(device)!=3:continue
        if (int(device[0],16),int(device[1],16),int(device[2])) == (os.major(info.st_dev),os.minor(info.st_dev),info.st_ino):
            pid=int(parts[4])
            if pid>1:return pid
    return None


def lock_free(path=LOCK):
    try:fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW)
    except FileNotFoundError:return True
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return False
        return True
    finally:os.close(fd)


def identity(pid):
    try:
        proc=Path('/proc')/str(pid)
        argv=[v.decode() for v in (proc/'cmdline').read_bytes().split(b'\0') if v]
        start=(proc/'stat').read_text().rsplit(') ',1)[1].split()[19]
        return argv,start,proc.stat().st_uid
    except (OSError,ValueError,UnicodeError):return None


def retire_existing(request,*,clock=time.monotonic,sleep=time.sleep,inspect_lock=True,timeout=35,lock_path=LOCK):
    """Ask the holder itself to quit, then verify lock release before new startup.

    Abstract Unix sockets are shared across local accounts, so a responsive
    motion server can release itself even when we cannot signal its UID.
    """
    deadline=clock()+timeout
    owner=lock_owner(lock_path) if inspect_lock else None
    if owner is not None:
        original=identity(owner)
        if original is None:
            if lock_free(lock_path):return
            raise RuntimeError('Cannot identify existing motion controller')
        argv,_,uid=original
        name=Path(argv[0]).name if argv else ''
        allowed={'motion_library_server','teach','teach_with_name','record_motion','demo_standing_waist_gesture'}
        if name not in allowed:
            if lock_free(lock_path):return
            raise RuntimeError('Shared motion lock held by unrecognized process PID '+str(owner))
        print('正在接管上肢：请求旧控制器 PID {} 安全退出。'.format(owner),flush=True)
        if name=='motion_library_server':
            address=SOCKET_NAME
            if '--socket-name' in argv:
                index=argv.index('--socket-name')+1
                if index>=len(argv):raise RuntimeError('Invalid old controller socket arguments')
                address='\0'+argv[index]
            try:
                socket_request(address,{'退出':True},expected_pid=owner)
            except OSError:
                # Native SIGTERM uses the existing braking/ramp-down path.
                # Recheck PID identity; never signal a recycled PID or SIGKILL.
                if identity(owner)!=original:raise RuntimeError('Motion controller changed during handoff')
                try:os.kill(owner,signal.SIGTERM)
                except ProcessLookupError:pass
                except PermissionError as error:
                    raise RuntimeError('旧控制器不响应退出且属于其他用户，当前账户无权发退出信号；请由该用户停止 PID '+str(owner)) from error
        else:
            if identity(owner)!=original:raise RuntimeError('Motion controller changed during handoff')
            try:os.kill(owner,signal.SIGTERM)
            except ProcessLookupError:pass
            except PermissionError as error:
                raise RuntimeError('旧动作工具属于其他用户且无控制端口；请由该用户停止 PID '+str(owner)) from error
        while not lock_free(lock_path):
            current=lock_owner(lock_path)
            if current is not None and current!=owner:raise RuntimeError('Another controller acquired motion during handoff')
            if clock()>=deadline:raise TimeoutError('旧控制器未在{}秒内安全释放上肢；不会同时启动第二个控制器'.format(timeout))
            sleep(.1)
        return
    # Also retire a legacy/default socket server (e.g. an offline server without
    # the live flock). With injected test transports no real process is touched.
    try:request({'状态':True})
    except OSError:return
    print('正在接管上肢：等待旧控制服务停止并释放。',flush=True)
    request({'退出':True})
    while True:
        try:request({'状态':True})
        except OSError:break
        if clock()>=deadline:raise TimeoutError('旧motion控制服务未退出，不能同时发布上肢控制')
        sleep(.1)
    if inspect_lock and not lock_free(lock_path):raise RuntimeError('Motion lock was acquired by another controller')
