"""The real report function must survive switching healthy/stale log severity."""
import ast
import inspect
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

SCRIPT=Path(__file__).resolve().parents[3]/'runtime/navigation/g1_nav2/scripts/mapping_inputs.py'

class SensorHealthLoggingTests(unittest.TestCase):
    def test_input_pause_and_recovery_do_not_crash_humble_logger(self):
        tree=ast.parse(SCRIPT.read_text())
        method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='report_health')
        namespace=dict(json=json,time=SimpleNamespace(monotonic=lambda:10.))
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method],type_ignores=[])),str(SCRIPT),'exec'),namespace)
        class Logger:
            callers={}
            def _log(self,level,message):
                frame=inspect.currentframe().f_back.f_back;site=(frame.f_code.co_filename,frame.f_lineno)
                previous=self.callers.setdefault(site,level)
                if previous!=level:raise ValueError('Logger severity cannot be changed between calls.')
            def info(self,message):self._log('info',message)
            def warn(self,message):self._log('warn',message)
        logger=Logger()
        obj=SimpleNamespace(counts=dict(scan=10,odom=50),health_previous=dict(scan=0,odom=0),raw_counts=dict(cloud=10,odom=50),raw_previous=dict(cloud=0,odom=0),sensor_clock=SimpleNamespace(fault=None,last_rejection=None,offset=0,recoveries=0,recovery_samples=0),last_odom=10.,get_logger=lambda:logger)
        report=namespace['report_health']
        report(obj);report(obj)  # no new input: warn
        obj.counts.update(scan=20,odom=100);report(obj)  # recovered: info
