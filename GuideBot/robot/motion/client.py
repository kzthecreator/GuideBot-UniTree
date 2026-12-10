"""Local socket client for the G1 motion controller."""
import json
import socket
import struct


SOCKET_NAME = "\0g1_arm_motion_library"


def request(socket_name, payload, *, expected_pid=None):
    encoded = (json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(3.0)
        client.connect(socket_name)
        if expected_pid is not None:
            peer=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[0]
            if peer!=expected_pid:raise OSError('Motion socket belongs to a replacement controller')
        client.sendall(encoded)
        client.shutdown(socket.SHUT_WR)
        response = client.makefile(encoding="utf-8").readline()
    if not response:
        raise OSError("控制服务端未返回状态")
    result = json.loads(response)
    if not result.get("ok"):
        raise ValueError(result.get("error", "指令被拒绝"))
    return result
