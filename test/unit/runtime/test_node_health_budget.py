"""Replay a lost ROS health reply without starting ROS or hardware."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from runtime.orchestrator.node_control import request_node_control

class NodeHealthBudgetTests(unittest.TestCase):
    def test_one_lost_health_reply_retries_within_worker_watchdog_budget(self):
        client=Mock(); first,second=object(),object()
        client.call_async.side_effect=[first,second]
        reply=SimpleNamespace(accepted=True)
        wait=Mock(side_effect=[TimeoutError('fixture missing reply'),reply])
        request=SimpleNamespace(command='health')
        self.assertIs(request_node_control(client,request,wait,'motion',health=True),reply)
        self.assertLess(sum(call.args[1] for call in wait.call_args_list),4)
        client.remove_pending_request.assert_called_once_with(first)
        self.assertEqual(client.call_async.call_count,2)
    def test_persistent_health_failure_remains_fatal_and_pending_calls_are_removed(self):
        client=Mock();wait=Mock(side_effect=TimeoutError('fixture missing reply'))
        with self.assertRaises(TimeoutError):
            request_node_control(client,SimpleNamespace(command='health'),wait,'motion',health=True)
        self.assertEqual(client.call_async.call_count,2)
        self.assertEqual(client.remove_pending_request.call_count,2)
        self.assertLess(sum(call.args[1] for call in wait.call_args_list),4)
    def test_motion_start_is_never_retried(self):
        client=Mock();wait=Mock(side_effect=TimeoutError())
        with self.assertRaises(TimeoutError):
            request_node_control(client,SimpleNamespace(command='start'),wait,'motion')
        self.assertEqual(client.call_async.call_count,1)
    def test_rejection_is_not_reported_healthy_or_retried(self):
        client=Mock();wait=Mock(return_value=SimpleNamespace(accepted=False))
        with self.assertRaises(RuntimeError):
            request_node_control(client,SimpleNamespace(command='health'),wait,'motion',health=True)
        self.assertEqual(client.call_async.call_count,1)
