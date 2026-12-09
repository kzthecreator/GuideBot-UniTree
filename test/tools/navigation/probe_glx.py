#!/usr/bin/env python3
"""Read-only X11/legacy GLX context probe; no windows, goals or motion."""
import argparse
import ctypes as c
import json
import re
import sys


class VisualInfo(c.Structure):
    _fields_=[('visual',c.c_void_p),('visualid',c.c_ulong),('screen',c.c_int),
              ('depth',c.c_int),('visual_class',c.c_int),('red_mask',c.c_ulong),
              ('green_mask',c.c_ulong),('blue_mask',c.c_ulong),
              ('colormap_size',c.c_int),('bits_per_rgb',c.c_int)]


def context_version(x,gl,display,visual,context):
    """Query a context on an invisible 1x1 pixmap, not a visible window."""
    info=c.cast(visual,c.POINTER(VisualInfo)).contents
    x.XRootWindow.argtypes=[c.c_void_p,c.c_int];x.XRootWindow.restype=c.c_ulong
    x.XCreatePixmap.argtypes=[c.c_void_p,c.c_ulong,c.c_uint,c.c_uint,c.c_uint];x.XCreatePixmap.restype=c.c_ulong
    x.XFreePixmap.argtypes=[c.c_void_p,c.c_ulong]
    gl.glXCreateGLXPixmap.argtypes=[c.c_void_p,c.c_void_p,c.c_ulong];gl.glXCreateGLXPixmap.restype=c.c_ulong
    gl.glXDestroyGLXPixmap.argtypes=[c.c_void_p,c.c_ulong]
    gl.glXMakeCurrent.argtypes=[c.c_void_p,c.c_ulong,c.c_void_p];gl.glXMakeCurrent.restype=c.c_int
    pixmap=x.XCreatePixmap(display,x.XRootWindow(display,info.screen),1,1,info.depth)
    drawable=gl.glXCreateGLXPixmap(display,visual,pixmap)
    try:
        if not gl.glXMakeCurrent(display,drawable,context):return None
        gl.glGetString.argtypes=[c.c_uint];gl.glGetString.restype=c.c_char_p
        value=gl.glGetString(0x1f02)
        return value.decode(errors='replace') if value else None
    finally:
        gl.glXMakeCurrent(display,0,None)
        if drawable:gl.glXDestroyGLXPixmap(display,drawable)
        if pixmap:x.XFreePixmap(display,pixmap)


def rviz_version_supported(version):
    match=re.match(r'^(\d+)\.(\d+)',version or '')
    return bool(match and tuple(map(int,match.groups())) >= (1,5))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-rviz',action='store_true')
    args=parser.parse_args()
    x=c.CDLL('libX11.so.6'); gl=c.CDLL('libGL.so.1')
    x.XOpenDisplay.argtypes=[c.c_char_p];x.XOpenDisplay.restype=c.c_void_p
    x.XCloseDisplay.argtypes=[c.c_void_p]
    x.XSync.argtypes=[c.c_void_p,c.c_int]
    errors=[]
    handler=c.CFUNCTYPE(c.c_int,c.c_void_p,c.c_void_p)(lambda display,event:errors.append('X11_error') or 0)
    x.XSetErrorHandler.argtypes=[type(handler)];x.XSetErrorHandler(handler)
    display=x.XOpenDisplay(None)
    result={'x11':bool(display)}
    if not display:
        print(json.dumps(result));return 1
    try:
        gl.glXQueryVersion.argtypes=[c.c_void_p,c.POINTER(c.c_int),c.POINTER(c.c_int)]
        major=c.c_int();minor=c.c_int()
        result['glx_available']=bool(gl.glXQueryVersion(display,c.byref(major),c.byref(minor)))
        result['glx_version']=[major.value,minor.value]
        gl.glXQueryServerString.argtypes=[c.c_void_p,c.c_int,c.c_int];gl.glXQueryServerString.restype=c.c_char_p
        vendor=gl.glXQueryServerString(display,0,1)
        result['glx_vendor']=vendor.decode(errors='replace') if vendor else None
        gl.glXChooseVisual.argtypes=[c.c_void_p,c.c_int,c.POINTER(c.c_int)];gl.glXChooseVisual.restype=c.c_void_p
        visual=gl.glXChooseVisual(display,0,(c.c_int*2)(4,0))
        result['rgba_visual']=bool(visual)
        if visual:
            gl.glXCreateContext.argtypes=[c.c_void_p,c.c_void_p,c.c_void_p,c.c_int];gl.glXCreateContext.restype=c.c_void_p
            context=gl.glXCreateContext(display,visual,None,0)
            x.XSync(display,0)
            result['indirect_context']=bool(context) and not errors
            result['x11_errors']=len(errors)
            if context and not errors:
                result['opengl_version']=context_version(x,gl,display,visual,context)
            if context:
                gl.glXDestroyContext.argtypes=[c.c_void_p,c.c_void_p];gl.glXDestroyContext(display,context)
            x.XFree.argtypes=[c.c_void_p];x.XFree(visual)
        print(json.dumps(result),flush=True)
        if args.require_rviz and result.get('opengl_version') is not None and not rviz_version_supported(result['opengl_version']):
            print('当前SSH X11提供OpenGL '+str(result.get('opengl_version'))+
                  '，不满足本机RViz/OGRE至少1.5的要求；停止启动，避免Initializing反复失败。'
                  'XQuartz的+iglx不会提高这条链路的OpenGL版本。',file=sys.stderr)
            return 2
        return 0 if result.get('indirect_context') else 1
    finally:x.XCloseDisplay(display)


if __name__=='__main__':raise SystemExit(main())
