"""Operator Enter flows, map publication and task asset binding without ROS."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from GuideBot.navigation.assets import (active_map, atomic_json, load_navigation,
    map_identity, read_points, save_point)
from GuideBot.navigation.navigator import Navigator
from tools.navigation.record_map import publish_map
from tools.navigation.record_points import collect
from tools.navigation.test_route import walk


def make_map(folder,name='competition',pixel=0):
    folder.mkdir(parents=True,exist_ok=True)
    (folder/(name+'.pgm')).write_bytes(b'P5\n2 2\n255\n'+bytes([pixel])*4)
    path=folder/(name+'.yaml')
    path.write_text('image: '+name+'.pgm\nresolution: 0.05\norigin: [0, 0, 0]\nnegate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n')
    return path


class OperatorToolsTests(unittest.TestCase):
    def test_map_fingerprint_changes_when_only_image_changes(self):
        with tempfile.TemporaryDirectory() as root:
            path=make_map(Path(root));before,_=map_identity(path)
            path.with_suffix('.pgm').write_bytes(b'changed image')
            self.assertNotEqual(map_identity(path)[0],before)

    def test_bad_map_is_not_published_and_old_map_is_untouched(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);maps=root/'maps';nav=root/'nav';nav.mkdir()
            old=make_map(maps/'current',pixel=0)
            nav.joinpath('maps').symlink_to(maps/'current',target_is_directory=True)
            stage=maps/'.stage';stage.mkdir()
            with self.assertRaises(FileNotFoundError):
                publish_map(stage,'competition',assets=root/'assets',maps=maps,nav=nav,old={'path':old})
            self.assertEqual(map_identity(old)[1].read_bytes()[-4:],bytes(4))
            self.assertFalse((maps/'archive').exists())

    def test_publish_archives_old_map_and_switches_active_map(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);maps=root/'maps';nav=root/'nav';nav.mkdir();assets=root/'assets'
            old=make_map(maps/'current',pixel=1);old_bytes=old.with_suffix('.pgm').read_bytes()
            nav.joinpath('maps').symlink_to(maps/'current',target_is_directory=True)
            stage=maps/'.stage';make_map(stage,pixel=2)
            archive=publish_map(stage,'competition',assets=assets,maps=maps,nav=nav,old={'path':old})
            self.assertEqual((archive/'competition.pgm').read_bytes(),old_bytes)
            self.assertEqual((nav/'maps/competition.pgm').read_bytes()[-4:],bytes([2])*4)
            self.assertEqual(active_map(assets)['sha256'],map_identity(maps/'current/competition.yaml')[0])

    def test_single_point_overwrite_preserves_others_without_history(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'points.json';identity=dict(map_id='m',sha256='h')
            save_point(identity,'point0',dict(x=0,y=0,yaw=0),path=path)
            save_point(identity,'point1',dict(x=1,y=2,yaw=.3),path=path)
            save_point(identity,'point1',dict(x=9,y=8,yaw=.7),path=path)
            result=read_points(identity,path)
            self.assertEqual(result['point1']['x'],9)
            self.assertEqual(result['point0']['x'],0)
            self.assertEqual(list(Path(root).iterdir()),[path])

    def test_old_map_points_rejected_for_partial_update(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'points.json'
            old=dict(map_id='m',sha256='old');new=dict(map_id='m',sha256='new')
            save_point(old,'point0',dict(x=0,y=0,yaw=0),path=path)
            with self.assertRaisesRegex(ValueError,'旧地图'):
                save_point(new,'point1',dict(x=0,y=0,yaw=0),path=path)
            save_point(new,'point0',dict(x=1,y=0,yaw=0),replace_all=True,path=path)
            self.assertEqual(set(read_points(new,path)),{'point0'})

    def test_enter_sequence_captures_each_point_once_with_expected_labels(self):
        with tempfile.TemporaryDirectory() as root:
            capture=Mock(side_effect=[dict(x=i,y=0,yaw=.1*i) for i in range(4)])
            prompts=[]
            def prompt(text):prompts.append(text);return ''
            path=Path(root)/'points.json';identity=dict(map_id='m',sha256='h')
            collect(identity,None,capture,prompt,path)
            self.assertEqual(capture.call_count,4)
            for i,label in enumerate(['接待位','沙盘前','企业展示墙','电梯']):
                self.assertIn('录入point'+str(i)+'（'+label+'）',prompts[i])
            self.assertEqual(len(read_points(identity,path)),4)

    def test_quit_before_first_enter_does_not_capture_or_overwrite(self):
        with tempfile.TemporaryDirectory() as root:
            capture=Mock();path=Path(root)/'points.json'
            collect(dict(map_id='m',sha256='h'),None,capture,lambda text:'q',path)
            capture.assert_not_called();self.assertFalse(path.exists())

    def test_bad_pose_does_not_overwrite_saved_point(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'points.json';identity=dict(map_id='m',sha256='h')
            save_point(identity,'point0',dict(x=1,y=2,yaw=3),path=path)
            with self.assertRaises(ValueError):
                save_point(identity,'point0',dict(x=float('nan'),y=0,yaw=0),path=path)
            self.assertEqual(read_points(identity,path)['point0']['x'],1)

    def test_task_configuration_uses_assets_and_point3_as_elevator(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);assets=root/'assets';legacy=root/'legacy.json'
            legacy.write_text(json.dumps(dict(map_id='legacy',waypoints={'elevator':None})))
            path=make_map(root/'map');digest,_=map_identity(path)
            atomic_json(assets/'map.json',dict(map_id='m',sha256=digest,yaml=str(path)))
            identity=active_map(assets)
            for i in range(4):
                save_point(identity,'point'+str(i),dict(x=i,y=0,yaw=.25*i),path=assets/'points.json')
            config=load_navigation(assets,legacy)
            self.assertEqual(config['waypoints']['point3']['x'],3)
            self.assertEqual(config['reference_start_point0']['x'],0)
            self.assertEqual(config['waypoints']['point1']['audience_yaw'],.25)
            self.assertEqual(config['map_id'],'m')

    def test_each_enter_moves_exactly_one_next_point_and_quit_stops(self):
        navigator=Mock();answers=iter(['','q'])
        walk(navigator,['point1','point2','point3'],lambda text:next(answers))
        navigator.navigate.assert_called_once_with('point1')

    def test_custom_navigation_route_preserves_selected_order(self):
        config=dict(map_id='m',waypoints={('point'+str(i)):dict(x=i,y=0,yaw=0,audience_yaw=0) for i in range(4)})
        with tempfile.TemporaryDirectory() as root,patch('GuideBot.navigation.nav2_05.NAV',Path(root)),patch('GuideBot.navigation.nav2_05.IntegratedNavigator') as driver:
            for order in [['point1','point2','point3'],['point0','point1','point2','point3']]:
                nav=Navigator(config,root,threading.Event(),point_ids=order)
                route=json.loads(nav.route.read_text())
                self.assertEqual([point['id'] for point in route['points']],order)
                self.assertEqual([row['point_id'] for row in driver.call_args.args[0]['stations']],order)
                nav.close()

class OperatorArgumentTests(unittest.TestCase):
    def test_numeric_point_zero_selects_only_point0(self):
        from tools.navigation import record_points
        with patch('sys.argv',['record_points.py','--point','0']), \
                patch.object(record_points,'tool_lock'),patch.object(record_points,'active_map',return_value={'map_id':'test'}), \
                patch.object(record_points,'ensure_navigation'),patch.object(record_points,'collect') as collect,patch('builtins.print'):
            record_points.main()
            self.assertEqual(collect.call_args.args[1],'point0')

    def test_default_route_starts_at_zero_and_explicit_skip_starts_at_one(self):
        from tools.navigation import test_route
        for flags,expected in [([],['point0','point1','point2','point3']),
                (['--already-at-point0'],['point1','point2','point3'])]:
            with self.subTest(flags=flags),tempfile.TemporaryDirectory() as directory, \
                    patch('sys.argv',['test_route.py']+flags),patch.object(test_route,'tool_lock'), \
                    patch.object(test_route,'active_map',return_value={'map_id':'test'}), \
                    patch.object(test_route,'read_points',return_value={key:{} for key in ['point0','point1','point2','point3']}), \
                    patch.object(test_route,'load_navigation',return_value={}),patch.object(test_route,'ensure_navigation'), \
                    patch.object(test_route,'STATE',Path(directory)),patch.object(test_route,'Navigator') as navigator, \
                    patch.object(test_route,'walk') as walk,patch('builtins.print'):
                test_route.main()
                self.assertEqual(navigator.call_args.kwargs['point_ids'],expected)
                self.assertEqual(walk.call_args.args[1],expected)
                navigator.return_value.close.assert_called_once()
