"""Authoritative ROS session lifecycle; host workers never start themselves."""
from runtime.ros2.nodes.common import *

from runtime.orchestrator.session import ROLES, SessionCoordinator
from runtime.ipc.health import health_span
from runtime.orchestrator.node_control import request_node_control


class SessionManager(Node, SessionCoordinator):
    def __init__(self):
        super().__init__('session_manager')
        offline = os.environ.get('GUIDEBOT_ROS_OFFLINE') == '1'
        self.initialize_session(offline=offline, managed_resources=(not offline or
            os.environ.get('GUIDEBOT_ROS_MANAGED_TEST') == '1'))
        self.control_clients = {role: self.create_client(SessionControl, '/guidebot/internal/'+role+'/control',
                       callback_group=ReentrantCallbackGroup()) for role in ROLES}
        self.control = self.create_service(SessionControl, '/guidebot/session/control', self.control_session,
                                          callback_group=ReentrantCallbackGroup())
        self.timer = self.create_timer(.5, self.check_health, callback_group=ReentrantCallbackGroup())

    def worker(self, op, timeout=60):
        with health_span(ROOT.parent, 'session', 'worker.'+op, enabled=op in {'health', 'heartbeat'}):
            return call(ROOT/'resources.sock', dict(op=op, session_id=self.session_id,
                                                  generation=self.generation), timeout)

    def node_control(self, role, command):
        with health_span(ROOT.parent, 'session', role+'.health', enabled=command == 'health'):
            client = self.control_clients[role]
            request_node_control(client, message(SessionControl.Request,
                dict(session_id=self.session_id, generation=self.generation,
                     command=command, mode=self.mode)), wait, role, health=command == 'health',
                on_retry=lambda name: self.get_logger().warning(
                    'ROS health response timed out; retrying once: '+name))

    def host_heartbeat(self):
        with health_span(ROOT.parent, 'session', 'host.heartbeat'):
            return call(ROOT/'host.sock', dict(op='heartbeat', session_id=self.session_id,
                                              generation=self.generation), 2)

    def log_health_error(self, message):
        self.get_logger().error(message)
