"""Compact map evidence for a stall; no ROS imports or control output."""
from array import array
import base64
import math


def grid_evidence(grid, pose, goal):
    info=grid.info;origin=info.origin.position;q=info.origin.orientation
    yaw=math.atan2(2*(q.w*q.z+q.x*q.y),1-2*(q.y*q.y+q.z*q.z))
    raw=grid.data.tobytes() if hasattr(grid.data,'tobytes') else array('b',grid.data).tobytes()
    def cell(x,y):
        dx,dy=x-origin.x,y-origin.y
        col=math.floor((math.cos(yaw)*dx+math.sin(yaw)*dy)/info.resolution)
        row=math.floor((-math.sin(yaw)*dx+math.cos(yaw)*dy)/info.resolution)
        value=int(grid.data[row*info.width+col]) if 0<=col<info.width and 0<=row<info.height else None
        return dict(column=col,row=row,value=value)
    return dict(width=info.width,height=info.height,resolution=info.resolution,
        origin=[origin.x,origin.y,yaw],start_cell=cell(*pose[:2]),goal_cell=cell(goal['x'],goal['y']),
        data_i8_base64=base64.b64encode(raw).decode('ascii'))
