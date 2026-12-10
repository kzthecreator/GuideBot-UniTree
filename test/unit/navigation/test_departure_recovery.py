"""Exercise the real request builder without ROS, navigation or pose publication."""
import ast
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

SCRIPT=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts/tour_integrated_05.py'

class DepartureRecoveryTests(unittest.TestCase):
    def request(self,path):
        tree=ast.parse(SCRIPT.read_text())
        function=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='relocalize')
        class RemoveNonlocal(ast.NodeTransformer):
            def visit_Nonlocal(self,node):return None
        function=RemoveNonlocal().visit(function)
        module=ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[]))
        with tempfile.TemporaryDirectory() as folder:
            request=Path(folder)/'request.json';result=Path(folder)/'result.json';captured=[]
            def spin(*args,**kwargs):
                data=json.loads(request.read_text());captured.append(data)
                result.write_text(json.dumps(dict(seq=data['seq'],applied=False,verified=False,reason='no_fit')))
            env=dict(helper=object(),reloc_seq=[0],preview=False,reloc_mode='apply',corridor_stats=dict(path=path),
                reloc_request=request,reloc_result=result,Path=Path,json=json,os=os,
                time=SimpleNamespace(monotonic=lambda:1.),stop_requested=False,
                rclpy=SimpleNamespace(spin_once=spin),node=object(),following=False,save=Mock())
            exec(compile(module,str(SCRIPT),'exec'),env)
            env['relocalize']('drift06',None,30.)
            return captured[0]

    def test_single_target_uses_existing_bounded_stationary_matcher(self):
        request=self.request([(2,3)])
        self.assertNotEqual(request['reason'],'drift06')
        self.assertNotIn('path',request)
        self.assertEqual(request['mode'],'apply')

    def test_valid_corridor_preserves_wide_recovery(self):
        path=[(0,0),(2,3)]
        request=self.request(path)
        self.assertEqual(request['reason'],'drift06')
        self.assertEqual(request['path'],[list(p) for p in path])
