"""A single formal guarded relative turn, without NavigateToPose or business tasks."""
import math


def run_turn_only(point,degrees,timeout,*,save,spin_until,enabled,current_pose,align,
                  wait_stopped,read_command,consume,stopped,checkpoint,spin):
    save('ready_for_enable',point=point['id'],index=1,total=1,turn_only=True,turn_degrees=degrees)
    if not spin_until(enabled,10):raise RuntimeError('Turn test enable timeout')
    target=current_pose()[2]+math.radians(degrees)
    save('presenting',point=point['id'],index=1,total=1,turn_only=True,turn_degrees=degrees)
    error,_=align(target,timeout,local_reference=True)
    wait_stopped()
    save('arrived',point=point['id'],index=1,total=1,turn_only=True,yaw_error=round(error,4))
    while not stopped():
        checkpoint();spin()
        command=read_command()
        if command:
            consume(command)
            if command.get('command')=='next':
                save('finishing',reason='standalone turn complete');return
            if command.get('command')=='stop':raise RuntimeError('Turn test cancelled')
    raise RuntimeError('Turn test stopped')
