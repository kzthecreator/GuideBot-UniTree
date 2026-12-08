"""Node control RPC policy, independent of ROS imports for fault replay."""


def request_node_control(client, request, wait, role, *, health=False, on_retry=None):
    # A 20-second health wait starves the host's 4-second watchdog. Only
    # read-only health requests may be retried; never duplicate start/stop.
    for attempt in range(2 if health else 1):
        if not client.wait_for_service(timeout_sec=.25 if health else 5):
            raise RuntimeError('Required ROS node unavailable: '+role)
        future = client.call_async(request)
        try:
            result = wait(future, 1 if health else 20)
        except TimeoutError:
            client.remove_pending_request(future)
            if not health or attempt == 1:
                raise
            if on_retry:
                on_retry(role)
            continue
        if not result.accepted:
            raise RuntimeError('ROS node rejected '+request.command+': '+role)
        return result
