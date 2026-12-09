#!/usr/bin/env python3
"""Install a root-owned, narrowly authorized NoMachine recovery command."""
import os
from pathlib import Path
import subprocess
import tempfile

TARGET = Path('/usr/local/libexec/guidebot/nomachine_headless.py')
RULE = Path('/etc/sudoers.d/guidebot-nomachine')


def sudoers_rule():
    return 'fk ALL=(root) NOPASSWD: /usr/bin/python3 -I '+str(TARGET)+' --apply\n'


def main():
    if os.geteuid()!=0:
        raise SystemExit('请使用sudo /usr/bin/python3执行本安装脚本。')
    source=Path(__file__).resolve().with_name('nomachine_headless.py')
    users=('fk',)
    for user in users:
        subprocess.run(['id',user],check=True,stdout=subprocess.DEVNULL)
    for folder in [Path('/usr/local/libexec'),TARGET.parent]:
        folder.mkdir(exist_ok=True)
        st=folder.lstat()
        if folder.is_symlink() or st.st_uid!=0 or st.st_mode&0o022:
            raise RuntimeError('系统程序目录必须由root拥有且其他用户不可写：'+str(folder))
    rule=sudoers_rule()
    fd,name=tempfile.mkstemp(prefix='.guidebot-nomachine-',dir='/etc/sudoers.d')
    try:
        with os.fdopen(fd,'w') as out:out.write(rule)
        os.chmod(name,0o440)
        subprocess.run(['/usr/sbin/visudo','-cf',name],check=True)
        if TARGET.is_symlink():raise RuntimeError('恢复程序目标不得为符号链接')
        fd,staged=tempfile.mkstemp(prefix='.nomachine-',dir=str(TARGET.parent))
        try:
            with os.fdopen(fd,'wb') as out:out.write(source.read_bytes())
            os.chmod(staged,0o755);os.chown(staged,0,0)
            os.replace(staged,str(TARGET))
        finally:
            if os.path.exists(staged):os.unlink(staged)
        os.replace(name,str(RULE))
    finally:
        if os.path.exists(name):os.unlink(name)
    print('已安装自动无头桌面恢复权限；未重启服务、未断开当前桌面。')
    print('仅fk可免密执行固定--apply，不授权仓库脚本、回滚参数或任意root命令。')


if __name__=='__main__':main()
