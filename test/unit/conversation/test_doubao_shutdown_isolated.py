"""Run the actual shutdown methods without cloud/audio/SDK dependencies."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
import unittest


def shutdown_class():
    path=Path(__file__).resolve().parents[3]/'GuideBot/conversation/doubao.py'
    tree=ast.parse(path.read_text())
    original=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='DoubaoSession')
    names={'_close_socket','_close_dialog','_dialogue_with_shutdown'}
    methods=[n for n in original.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names]
    cls=ast.ClassDef(name='Shutdown',bases=[],keywords=[],body=methods,decorator_list=[])
    module=ast.Module(body=[cls],type_ignores=[])
    namespace=dict(asyncio=asyncio)
    exec(compile(ast.fix_missing_locations(module),str(path),'exec'),namespace)
    return namespace['Shutdown']


class ShutdownTests(unittest.TestCase):
    def test_cancel_during_close_waits_for_close_to_finish(self):
        async def run():
            s=shutdown_class()();started=asyncio.Event();finish=asyncio.Event();closed=[]
            async def close():
                started.set();await finish.wait();closed.append(True)
            task=asyncio.create_task(s._close_dialog(SimpleNamespace(close=close)))
            await started.wait();task.cancel();await asyncio.sleep(0)
            self.assertFalse(task.done())
            finish.set()
            with self.assertRaises(asyncio.CancelledError):await task
            self.assertEqual(closed,[True])
        asyncio.run(run())

    def test_repeated_stop_does_not_cancel_pending_tls_close(self):
        async def run():
            s=shutdown_class()();s.loop=asyncio.get_running_loop()
            s.transport_cancel_requested=False
            started=asyncio.Event();finish=asyncio.Event();closed=[]
            async def close():
                started.set();await finish.wait();closed.append(True)
            async def transport():
                try:await asyncio.Future()
                finally:await s._close_dialog(SimpleNamespace(close=close))
            s.transport_task=asyncio.create_task(transport());await asyncio.sleep(0)
            s._close_socket();await started.wait()
            s._close_socket();s._close_socket();await asyncio.sleep(0);await asyncio.sleep(0)
            self.assertFalse(s.transport_task.done())
            finish.set()
            with self.assertRaises(asyncio.CancelledError):await s.transport_task
            self.assertEqual(closed,[True])
        asyncio.run(run())

    def test_ssl_callbacks_have_time_before_transport_loop_finishes(self):
        async def run():
            s=shutdown_class()();callbacks=[]
            async def dialogue():
                asyncio.get_running_loop().call_later(.05,callbacks.append,'connection_lost')
            s._dialogue=dialogue
            await s._dialogue_with_shutdown()
            self.assertEqual(callbacks,['connection_lost'])
        asyncio.run(run())

    def test_close_request_after_loop_shutdown_is_noop(self):
        s=shutdown_class()();s.loop=asyncio.new_event_loop();s.loop.close()
        s.transport_task=None
        s._close_socket()


if __name__=='__main__':unittest.main()
