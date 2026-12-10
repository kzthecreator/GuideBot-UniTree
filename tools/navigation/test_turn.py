#!/usr/bin/env python3
"""只测正式版原地转向及TF健康链路；不导航到点、不播放、不连接Qwen。"""
import argparse
import json
import math
from pathlib import Path
import queue
import shutil
import sys
import threading
import time
import uuid
from datetime import datetime

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from GuideBot.configuration import REPO
from GuideBot.navigation.stack import NAV,STATE,read_pose,require_navigation,wait_navigation_ready
from GuideBot.navigation.nav2_05 import IntegratedNavigator,read_json
from GuideBot.task.guide.registration import atomic_json


def arguments(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--angle',type=float,default=150,help='相对转角，正数向左、负数向右；默认150度；绝对值10～170')
    parser.add_argument('--health-mode',choices=('independent','shared'),default='independent',help='independent为正式修复版；shared为旧版共用执行器，仅供对照')
    parser.add_argument('--timeout',type=float,default=30,help='转向本身超时秒数，5～60；默认30')
    parser.add_argument('--output',type=Path,help='实验日志目录，默认存入用户state目录')
    parser.add_argument('--check',action='store_true',help='只检查参数，不连接ROS、设备或云端')
    args=parser.parse_args(argv)
    if not math.isfinite(args.angle) or not 10<=abs(args.angle)<=170:parser.error('--angle绝对值应在10～170度之间')
    if not math.isfinite(args.timeout) or not 5<=args.timeout<=60:parser.error('--timeout应在5～60秒之间')
    return args


def main(argv=None):
    args=arguments(argv)
    if args.check:
        print('转向实验参数检查通过；未连接ROS、设备或云端。');return 0
    from GuideBot.navigation.assets import active_map
    from GuideBot.navigation.lifecycle import acquire_owner,assert_checkout
    from GuideBot.robot.motion.takeover import retire_existing
    from GuideBot.robot.motion.client import request,SOCKET_NAME
    from tools.navigation.common import tool_lock
    with tool_lock():
        acquire_owner()  # Shares the same formal-task exclusion lock.
        print('请先在RViz确认当前位置；本工具只在原地转向，不会前往point1。',flush=True)
        require_navigation(active_map()['map_id']);assert_checkout();wait_navigation_ready()
        pose=read_pose()
        direction='左' if args.angle>0 else '右'
        print('当前位置 x={:.3f}, y={:.3f}；请先在RViz核对定位。'.format(pose['x'],pose['y']))
        print('仅原地向{}转{:.0f}°，沿用正式版0.8rad/s转向和避障/TF保护。'.format(direction,abs(args.angle)))
        print('健康模式：{}。Enter授权后会安全退出已有motion控制器；Ctrl+C停止。'.format(args.health_mode))
        try:answer=input('请确认站稳且周围有转向空间，按Enter开始；q退出：').strip()
        except (EOFError,KeyboardInterrupt):return 0
        if answer:return 0
        directory=(args.output or STATE/('turn-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])).expanduser().resolve()
        directory.mkdir(parents=True,exist_ok=False)
        retire_existing(lambda payload:request(SOCKET_NAME,payload))
        # The target coordinates only satisfy the runner's route schema. The
        # dedicated branch never creates NavigateToPose goals or requests linear velocity.
        point=dict(id='turn_test',x=pose['x'],y=pose['y'],yaw=pose['yaw'],audience_yaw=pose['yaw'])
        route=NAV/'routes/generated'/('turn-'+uuid.uuid4().hex+'.json');route.parent.mkdir(parents=True,exist_ok=True)
        atomic_json(route,dict(points=[point]))
        atomic_json(directory/'experiment.json',dict(angle_deg=args.angle,health_mode=args.health_mode,timeout_s=args.timeout,
                    expected_speed_rad_s=.8,tf_limit_s=.5,translation_requested=False,cloud=False,audio=False))
        events=queue.Queue()
        driver=IntegratedNavigator(dict(route=str(route),stations=[dict(navigation_id='turn_test',point_id='turn_test')],
            turn_only_degrees=args.angle,turn_health_mode=args.health_mode,turn_timeout=args.timeout),
            lambda kind,**fields:events.put((kind,fields)),directory)
        print('日志：'+str(directory),flush=True)
        result=dict(ok=False,reason='cancelled',run=driver.run)
        try:
            token=uuid.uuid4().hex;driver.go_to('turn_test',token)
            last_display=0.;last_stage=None
            while True:
                try:kind,fields=events.get(timeout=.2)
                except queue.Empty:
                    state=read_json(driver.status);now=time.monotonic()
                    if state.get('run')==driver.run and (state.get('stage')!=last_stage or now-last_display>=1):
                        last_stage=state.get('stage');last_display=now
                        labels={'warming':'准备传感器/TF与转向防护','checking_turn_start':'确认机器人站稳',
                                'ready_for_enable':'保护就绪，准备转向','presenting':'正在转向',
                                'turn_settling':'转向已结束，等待站稳','arrived':'完成'}
                        if last_stage in labels:
                            suffix=('，剩余约{:.1f}°'.format(math.degrees(state['yaw_error'])) if last_stage=='presenting' and 'yaw_error' in state else '')
                            print(labels[last_stage]+suffix,flush=True)
                    continue
                if kind=='fault':raise RuntimeError(fields['reason'])
                if kind=='arrived' and fields.get('task_id')==token:
                    driver.finish_and_wait();result.update(ok=True,reason='turn_completed');break
            print('转向完成并已停止。',flush=True)
        except (KeyboardInterrupt,EOFError):print('\n已请求停止转向。',flush=True)
        except Exception as error:
            result['reason']=str(error);print('转向测试失败：'+str(error),file=sys.stderr)
        finally:
            try:driver.cancel_and_wait()
            finally:
                route.unlink(missing_ok=True)
                for source,name in [(NAV/'logs'/('turn-trace-'+driver.run+'.jsonl'),'turn-trace.jsonl'),
                                    (NAV/'logs'/('tour_bridge_'+driver.run+'.jsonl'),'bridge.jsonl')]:
                    if source.is_file():shutil.copyfile(source,directory/name)
                atomic_json(directory/'result.json',result)
                print('复盘日志：'+str(directory),flush=True)
        return 0 if result['ok'] else 1


if __name__=='__main__':
    try:raise SystemExit(main())
    except (KeyboardInterrupt,EOFError):print('\n已取消。')
    except Exception as error:print('转向测试失败：'+str(error),file=sys.stderr);raise SystemExit(1)
