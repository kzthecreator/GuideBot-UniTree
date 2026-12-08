"""Active map and four operator-recorded points; no ROS or hardware imports."""
import hashlib
import json
import math
from pathlib import Path
import tempfile
import os
import yaml
from GuideBot.configuration import REPO

LABELS = {'point0':'接待位', 'point1':'沙盘前', 'point2':'企业展示墙', 'point3':'电梯'}
ASSETS = REPO/'assets/navigation'
MAPS = REPO/'assets/maps'
LEGACY = REPO/'GuideBot/navigation/config/competition.json'


def atomic_json(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.'+path.name,dir=str(path.parent))
    try:
        with os.fdopen(fd,'w') as out:
            json.dump(value,out,ensure_ascii=False,indent=2,allow_nan=False);out.write('\n')
            out.flush();os.fsync(out.fileno())
        os.replace(name,str(path))
    finally:
        if os.path.exists(name):os.unlink(name)


def map_identity(path):
    path=Path(path)
    cfg=yaml.safe_load(path.read_text())
    image=(path.parent/cfg['image']).resolve()
    if image.parent!=path.parent.resolve() or not image.is_file():
        raise ValueError('地图图片必须位于地图YAML同目录')
    if not math.isfinite(float(cfg['resolution'])) or cfg['resolution']<=0:
        raise ValueError('无效地图分辨率')
    origin=cfg['origin']
    if len(origin)!=3 or not all(type(v) in (int,float) and math.isfinite(v) for v in origin):
        raise ValueError('无效地图原点')
    digest=hashlib.sha256(path.read_bytes()+b'\0'+image.read_bytes()).hexdigest()
    return digest,image


def active_map(assets=ASSETS, legacy=LEGACY):
    assets=Path(assets);legacy=Path(legacy)
    if (assets/'map.json').exists():
        cfg=json.loads((assets/'map.json').read_text())
        path=(REPO/cfg['yaml']).resolve()
        digest,_=map_identity(path)
        if digest!=cfg['sha256']:raise ValueError('当前地图已改变，请重新发布地图并录点')
        return dict(cfg,path=path)
    cfg=json.loads(legacy.read_text())
    path=REPO/'runtime/navigation/g1_nav2/maps'/(cfg['map_id']+'.yaml')
    digest,_=map_identity(path)
    return dict(map_id=cfg['map_id'],path=path,sha256=digest)


def valid_pose(pose):
    if not all(type(pose.get(k)) in (int,float) and math.isfinite(pose[k]) for k in ('x','y','yaw')):
        raise ValueError('点位必须包含有限的x/y/yaw')
    return {k:float(pose[k]) for k in ('x','y','yaw')}


def read_points(identity, path=ASSETS/'points.json'):
    path=Path(path)
    if not path.exists():return {}
    data=json.loads(path.read_text())
    if data.get('map_sha256')!=identity['sha256'] or data.get('map_id')!=identity['map_id']:
        raise ValueError('点位属于旧地图；请先按顺序重新录制全部point')
    for key,value in data['points'].items():
        if key not in LABELS:raise ValueError('未知点位：'+key)
        valid_pose(value)
    return data['points']


def save_point(identity, name, pose, *, replace_all=False, path=ASSETS/'points.json'):
    if name not in LABELS:raise ValueError('未知点位：'+name)
    points={} if replace_all else read_points(identity,path)
    points[name]=dict(valid_pose(pose),name=LABELS[name])
    atomic_json(path,dict(version=1,map_id=identity['map_id'],map_sha256=identity['sha256'],points=points))
    return points


def load_navigation(assets=ASSETS, legacy=LEGACY):
    assets=Path(assets)
    config=json.loads(Path(legacy).read_text())
    if not (assets/'map.json').exists() and not (assets/'points.json').exists():return config
    identity=active_map(assets,legacy)
    try:points=read_points(identity,assets/'points.json')
    except ValueError:points={}
    config.update(map_id=identity['map_id'],waypoints={},reference_start_point0=None,
                  source='assets/navigation/points.json',note='point3 is the elevator destination')
    for key,value in points.items():
        pose=valid_pose(value);pose['audience_yaw']=pose['yaw']
        config['waypoints'][key]=pose
        if key=='point0':config['reference_start_point0']=pose
    return config
