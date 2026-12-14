#!/usr/bin/env python3
"""手动移动机器人进行SLAM；Enter保存新地图，成功后归档并覆盖当前地图。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from GuideBot.configuration import REPO
from GuideBot.navigation.assets import ASSETS, MAPS, active_map, atomic_json, map_identity
from GuideBot.navigation import browser_monitor
from tools.navigation.common import NAV, STATE, container_running, nav_environment, run, tool_lock


def publish_map(stage, map_id, *, assets=ASSETS, maps=MAPS, nav=NAV, old=None):
    """Only called after map_saver succeeds; old map survives an aborted recording."""
    stage=Path(stage);assets=Path(assets);maps=Path(maps);nav=Path(nav)
    digest,_=map_identity(stage/(map_id+'.yaml'))
    if (nav/'maps').exists() and not (nav/'maps').is_symlink():
        raise ValueError('runtime导航maps必须为资源软链接；请先迁移旧目录')
    archive=None
    if old is not None:
        old_path=Path(old['path']);_,image=map_identity(old_path)
        archive=maps/'archive'/(datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
        archive.mkdir(parents=True)
        shutil.copy2(old_path,archive/old_path.name);shutil.copy2(image,archive/image.name)
    current=maps/'current'
    # Rename the old current aside until the new directory is installed.
    previous=maps/('.previous-'+uuid.uuid4().hex)
    if current.exists():current.rename(previous)
    try:stage.rename(current)
    except BaseException:
        if previous.exists():previous.rename(current)
        raise
    if previous.exists():shutil.rmtree(previous)
    link=nav/('maps.pending-'+uuid.uuid4().hex)
    link.symlink_to(os.path.relpath(str(current),str(nav)),target_is_directory=True)
    try:
        if (nav/'maps').exists() and not (nav/'maps').is_symlink():
            raise ValueError('runtime导航maps必须为资源软链接；请先迁移旧目录')
        os.replace(str(link),str(nav/'maps'))
    finally:
        if link.is_symlink():link.unlink()
    path=current/(map_id+'.yaml')
    atomic_json(assets/'map.json',dict(version=1,map_id=map_id,
        yaml=str(path.relative_to(REPO)) if REPO in path.parents else str(path),sha256=digest))
    return archive


def stop(process):
    if process is None or process.poll() is not None:return
    process.terminate()
    try:process.wait(timeout=8)
    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=3)


def open_rviz():
    if not os.environ.get('DISPLAY'):raise RuntimeError('--rviz需要在SSH X11转发终端运行')
    auth=NAV/'runtime'/('mapping-xauth-'+uuid.uuid4().hex)
    auth.touch(mode=0o600)
    data=run(['xauth','nlist',os.environ['DISPLAY']],capture_output=True).stdout
    data='\n'.join('ffff'+line[4:] for line in data.splitlines())+'\n'
    run(['xauth','-f',auth,'nmerge','-'],input=data,capture_output=True)
    command=['docker','exec','-e','DISPLAY='+os.environ['DISPLAY'],
        '-e','XAUTHORITY=/work/runtime/'+auth.name,'-e','QT_X11_NO_MITSHM=1',
        '-e','LIBGL_ALWAYS_SOFTWARE=1','-e','LP_NUM_THREADS=2','guidebot-mapping',
        'bash','-c','source /opt/ros/humble/setup.bash; exec rviz2 -d /work/config/mapping_competition.rviz']
    return subprocess.Popen(command),auth


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name',default='competition',help='新地图名，默认competition')
    parser.add_argument('--rviz',action='store_true',help='同时通过SSH X11转发打开建图RViz')
    args=parser.parse_args()
    if not re.fullmatch('[A-Za-z0-9_-]+',args.name):parser.error('地图名仅允许字母、数字、下划线和短横线')
    with tool_lock():
        monitor = browser_monitor.current()
        for name in ('guidebot-nav-guard','guidebot-mapping','guidebot-nav-preview','guidebot-nav-preview-04'):
            if container_running(name):
                hint = ('。保留已打开的浏览器 RViz，然后重新运行本命令' if monitor
                        else '。停止后可在支持 X11 的终端用本命令加 --rviz 监看')
                raise RuntimeError('请先在原终端停止 '+name+hint)
        if args.rviz and not os.environ.get('DISPLAY'):raise RuntimeError('--rviz请在SSH X11转发终端使用')
        try:old=active_map()
        except FileNotFoundError:old=None
        MAPS.mkdir(parents=True,exist_ok=True)
        stage=Path(tempfile.mkdtemp(prefix='.record-',dir=str(MAPS)))
        STATE.mkdir(parents=True,exist_ok=True);(NAV/'runtime').mkdir(exist_ok=True)
        (NAV/'logs').mkdir(exist_ok=True)
        socket=NAV/'runtime'/('mapping-'+uuid.uuid4().hex[:8]+'.sock')
        processes=[];rviz=None;auth=None;published=False
        try:
            input('按Enter开始只读建图；请自行遥控移动机器人，本工具不发送运动指令：')
            with (STATE/'mapping-sensor.log').open('w') as log:
                source=subprocess.Popen(['bash','--noprofile','--norc','-c',
                    'source "$1" >/dev/null; exec /usr/bin/python3 "$2" --socket "$3"',
                    'mapping',str(REPO/'runtime/navigation/env.sh'),str(NAV/'scripts/host_sensor_bridge.py'),str(socket)],
                    env=nav_environment(),stdout=log,stderr=subprocess.STDOUT)
            processes.append(source)
            with (STATE/'mapping.log').open('w') as log:
                command=['docker','run','--rm','--name','guidebot-mapping','--network','host',
                    '--user',str(os.getuid())+':'+str(os.getgid()),'--entrypoint','/bin/bash',
                    '-e','ROS_DOMAIN_ID=42','-e','ROS_LOCALHOST_ONLY=0',
                    '-e','CYCLONEDDS_URI=file:///work/config/cyclone_preview.xml',
                    '-e','ROS_LOG_DIR=/tmp/guidebot_mapping_ros','-e','OPENBLAS_NUM_THREADS=1']
                for local,remote,mode in [(NAV/'scripts','scripts','ro'),(NAV/'config','config','ro'),
                        (NAV/'runtime','runtime','rw'),(NAV/'logs','logs','rw'),(stage,'maps','rw')]:
                    command+=['-v',str(local.resolve())+':/work/'+remote+':'+mode]
                command+=['guidebot-nav2:humble','/work/scripts/container_mapping.sh','/work/runtime/'+socket.name]
                processes.append(subprocess.Popen(command,env=nav_environment(),stdout=log,stderr=subprocess.STDOUT))
            for _ in range(120):
                if any(p.poll() is not None for p in processes):raise RuntimeError('建图启动失败；查看 '+str(STATE))
                if container_running('guidebot-mapping'):break
                time.sleep(.25)
            else:raise RuntimeError('建图容器启动超时')
            if args.rviz:rviz,auth=open_rviz()
            elif monitor:
                directory, _ = monitor
                print('建图监看可继续使用已有浏览器 RViz。连接地址文件 '+str(directory/'url'))
            else:
                print('需要图形监看时，可在支持 X11 的终端用 --rviz 启动本工具。')
            print('建图中：自行移动覆盖所需区域，推荐回到起点闭环。Ctrl+C放弃，不替换旧地图。')
            while True:
                answer=input('确认地图完整后按Enter保存并替换；q放弃：').strip()
                if answer.lower()=='q':return 0
                if answer:continue
                try:
                    run(['docker','exec','guidebot-mapping','bash','-c',
                         'source /opt/ros/humble/setup.bash; exec ros2 run nav2_map_server map_saver_cli -f "$1" --ros-args -p save_map_timeout:=15.0',
                         'save','/work/maps/'+args.name],timeout=35)
                    map_identity(stage/(args.name+'.yaml'))
                except (subprocess.SubprocessError,ValueError,FileNotFoundError) as error:
                    print('地图尚未保存成功，旧地图未改动：'+str(error));continue
                # Stop writers before publishing the saved snapshot.
                run(['docker','stop','-t','3','guidebot-mapping'],stdout=subprocess.DEVNULL)
                archive=publish_map(stage,args.name,old=old);published=True
                print('地图已保存：'+str(MAPS/'current'))
                if archive:print('旧地图已归档：'+str(archive))
                print('请先启动新地图的导航栈。')
                print('bash runtime/navigation/g1_nav2/run_guard_055_squeeze_07_turn.sh start ' + args.name)
                print('设置初始位置后运行 python tools/navigation/record_points.py 录制新点位。')
                break
        finally:
            stop(rviz)
            if auth:auth.unlink(missing_ok=True)
            if container_running('guidebot-mapping'):
                subprocess.run(['docker','stop','-t','3','guidebot-mapping'],stdout=subprocess.DEVNULL)
            for process in reversed(processes):stop(process)
            if not published and stage.exists():shutil.rmtree(stage)
            socket.unlink(missing_ok=True)
    return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (KeyboardInterrupt,EOFError):print('\n已放弃建图，未发布新地图。')
    except Exception as error:print('建图失败：'+str(error),file=sys.stderr);raise SystemExit(1)
