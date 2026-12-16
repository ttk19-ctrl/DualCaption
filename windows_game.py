"""Find a window by image path. Never execute the selected file."""
import ctypes as c, ctypes.wintypes as wt
import os
from pathlib import Path
from loopback import kernel as k, P,U
u=c.WinDLL("user32")
u.GetForegroundWindow.restype=P
u.GetWindowThreadProcessId.argtypes=[P,c.POINTER(U)]
u.GetClientRect.argtypes=[P,c.POINTER(wt.RECT)]
u.ClientToScreen.argtypes=[P,c.POINTER(wt.POINT)]
u.IsIconic.argtypes=[P]
k.OpenProcess.restype=P
k.CreateToolhelp32Snapshot.restype=P
k.QueryFullProcessImageNameW.argtypes=[P,U,wt.LPWSTR,c.POINTER(U)]
k.CreateJobObjectW.restype=P
k.AssignProcessToJobObject.argtypes=[P,P]
k.SetInformationJobObject.argtypes=[P,U,P,U]
k.CreateMutexW.restype=P
k.Process32FirstW.argtypes=k.Process32NextW.argtypes=[P,P]
class Entry(c.Structure):
    _fields_=[('size',U),('usage',U),('pid',U),('heap',P),('module',U),
              ('threads',U),('parent',U),('pri',c.c_long),('flags',U),('name',c.c_wchar*260)]
def single_instance():
    handle=k.CreateMutexW(None,False,'Local\\DualCaption_Desktop_v1')
    if not handle:raise c.WinError(c.get_last_error())
    if c.get_last_error()==183:
        k.CloseHandle(handle)
        return None
    return handle

def bind_worker(p):
    # KILL_ON_JOB_CLOSE applies only to the subtitle backend and its children.
    job=k.CreateJobObjectW(None,None)
    data=(c.c_byte*144)()
    U.from_buffer(data,16).value=0x2000
    if not (job and k.SetInformationJobObject(job,9,data,144)
            and k.AssignProcessToJobObject(job,int(p._handle))):
        err=c.get_last_error()
        if job:k.CloseHandle(job)
        p.kill()
        p.wait()
        raise c.WinError(err)
    return job

def image_path(handle):
    buf=c.create_unicode_buffer(32768)
    n=U(len(buf))
    if k.QueryFullProcessImageNameW(handle,0,buf,c.byref(n)):
        return Path(buf.value)


_ENUM = c.WINFUNCTYPE(wt.BOOL, P, wt.LPARAM)
u.EnumWindows.argtypes = [_ENUM, wt.LPARAM]
u.IsWindowVisible.argtypes = [P]


def window_pids():
    """Only process IDs of visible top-level windows. Never read titles."""
    pids = set()

    @_ENUM
    def collect(hwnd, unused):
        if u.IsWindowVisible(hwnd):
            pid = U()
            u.GetWindowThreadProcessId(hwnd, c.byref(pid))
            if pid.value and pid.value != os.getpid():
                pids.add(pid.value)
        return True

    u.EnumWindows(collect, 0)
    return pids


def visible_programs():
    paths = set()
    for pid in window_pids():
        h = k.OpenProcess(0x1000, False, pid)
        if h:
            try:
                path = image_path(h)
                if (path and path.suffix.lower() == ".exe"
                        and path.name.lower() not in ("explorer.exe", "shellexperiencehost.exe",
                                                      "applicationframehost.exe", "searchhost.exe",
                                                      "startmenuexperiencehost.exe")):
                    paths.add(path)
            finally:
                k.CloseHandle(h)
    return sorted(paths, key=lambda p: (p.name.lower() != "remoteplay.exe", p.name.lower(), p))


def running(exe):
    exe=Path(exe).resolve(strict=True)
    snap=k.CreateToolhelp32Snapshot(2,0)
    if snap==P(-1).value:raise c.WinError(c.get_last_error())
    e=Entry()
    e.size=c.sizeof(e)
    try:
        visible = window_pids()
        found=k.Process32FirstW(snap,c.byref(e))
        while found:
            if e.pid in visible and e.name.casefold()==exe.name.casefold():
                h=k.OpenProcess(0x101000,False,e.pid)
                if h:
                    if image_path(h)==exe:return e.pid,h
                    k.CloseHandle(h)
            found=k.Process32NextW(snap,c.byref(e))
    finally:k.CloseHandle(snap)

def foreground_rect(pid):
    hwnd=u.GetForegroundWindow()
    owner=U()
    u.GetWindowThreadProcessId(hwnd,c.byref(owner))
    if owner.value!=pid or u.IsIconic(hwnd):return None
    r=wt.RECT()
    pt=wt.POINT()
    if not u.GetClientRect(hwnd,c.byref(r)) or not u.ClientToScreen(hwnd,c.byref(pt)):return None
    if r.right<400 or r.bottom<240:return None
    return pt.x,pt.y,r.right,r.bottom


class Target:
    def __init__(self,pid,handle):
        self.pid=pid
        self.handle=handle

    def alive(self):
        return bool(self.handle) and k.WaitForSingleObject(self.handle,0)==258

    def close(self):
        if self.handle:
            k.CloseHandle(self.handle)
            self.handle=None
