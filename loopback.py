"""Windows process loopback. No endpoint, microphone or desktop capture fallback."""
import ctypes as c
from ctypes import wintypes as w
import time, uuid, threading, struct

P, U, L, Q = c.c_void_p, c.c_uint32, c.c_long, c.c_uint64
WIN = c.WINFUNCTYPE
ole = c.WinDLL('ole32')
kernel = c.WinDLL('kernel32', use_last_error=True)
mm = c.WinDLL('mmdevapi')
kernel.CreateEventW.restype = P
kernel.WaitForSingleObject.argtypes = [P,U]
kernel.CloseHandle.argtypes = [P]
def iid(s):
    return (c.c_ubyte*16).from_buffer_copy(uuid.UUID(s).bytes_le)

AUDIO = iid('1cb9ad4c-dbfa-4c32-b178-c2f568a703b2')
CAPTURE = iid('c8adbd64-e71e-48a0-a4de-185c395cd317')
IFACES = {uuid.UUID(x).bytes_le for x in [
    '00000000-0000-0000-C000-000000000046', # IUnknown
    '41d949ab-9862-444a-80f6-c261334da5eb', # completion handler
    '94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90']} # IAgileObject
class Blob(c.Structure):
    _fields_=[('vt',c.c_uint16),('reserved',c.c_uint16*3),('size',U),('data',P)]

def method(obj,n,*types):
    fn=c.cast(obj,c.POINTER(c.POINTER(P)))[0][n]
    return WIN(L,P,*types)(fn)

def check(hr, what):
    if hr<0: raise OSError(f'{what}: 0x{hr & 0xffffffff:08X}')

def release(obj):
    if obj: method(obj,2)(obj)

def activate(pid):
    if not 0<pid<2**32: raise ValueError('Invalid process ID')
    # Keep callbacks alive for the entire asynchronous call, including Release.
    done=threading.Event()
    refs=[1]
    @WIN(U,P)
    def add(_):
        refs[0]+=1
        return refs[0]
    @WIN(U,P)
    def drop(_):
        refs[0]-=1
        return refs[0]
    @WIN(L,P,P,c.POINTER(P))
    def query(this,riid,out):
        out[0]=None
        if c.string_at(riid,16) not in IFACES: return -2147467262
        out[0]=this
        add(this)
        return 0
    @WIN(L,P,P)
    def completed(this,op):
        done.set()
        return 0
    funcs=(query,add,drop,completed)
    vt=(P*4)(*[c.cast(fn,P) for fn in funcs])
    this=P(c.addressof(vt))
    params=(U*3)(1,pid,0) # PROCESS_LOOPBACK, INCLUDE_TARGET_PROCESS_TREE
    variant=Blob(65,(c.c_uint16*3)(),12,c.addressof(params))
    keep=(funcs,vt,this,params,variant)
    _callbacks.append(keep)
    op,unk,client=P(),P(),P()
    hr=L()
    try:
        check(mm.ActivateAudioInterfaceAsync('VAD\\Process_Loopback',AUDIO,c.byref(variant),
              c.byref(this),c.byref(op)),'ActivateAudioInterfaceAsync')
        if not done.wait(8): raise TimeoutError('WASAPI activation')
        check(method(op,3,P,P)(op,c.byref(hr),c.byref(unk)),'GetActivateResult')
        check(hr.value,'Process loopback')
        check(method(unk,0,P,P)(unk,AUDIO,c.byref(client)),'IAudioClient')
        return client
    finally:
        release(unk)
        release(op)

_callbacks=[]
def stream(pid, stop, send, started):
    """Send short 48 kHz stereo float blocks. No audio data goes to disk."""
    check(ole.CoInitializeEx(None,0),'COM')
    client=cap=event=None
    running=False
    try:
        client=activate(pid)
        event=kernel.CreateEventW(None,False,False,None)
        if not event: raise c.WinError(c.get_last_error())
        fmt=c.create_string_buffer(struct.pack('<HHIIHHH',3,2,48000,384000,8,32,0))
        flags=0x80000000 | 0x00020000 | 0x00040000
        check(method(client,3,U,U,Q,Q,P,P)(client,0,flags,200000,0,fmt,None),'Initialize')
        cap=P()
        check(method(client,14,P,P)(client,CAPTURE,c.byref(cap)),'IAudioCaptureClient')
        check(method(client,13,P)(client,event),'SetEventHandle')
        read=method(cap,3,P,P,P,P,P)
        finish=method(cap,4,U)
        size=method(cap,5,P)
        buf,frames,flag,tick=P(),U(),U(),Q()
        check(method(client,10)(client),'Start')
        running=True
        started()
        while not stop.is_set():
            wait=kernel.WaitForSingleObject(event,200)
            if wait not in (0,258): raise c.WinError(c.get_last_error())
            while not stop.is_set():
                check(size(cap,c.byref(frames)),'NextPacket')
                if not frames.value: break
                hr=read(cap,c.byref(buf),c.byref(frames),c.byref(flag),None,c.byref(tick))
                check(hr,'GetBuffer')
                n=frames.value
                if not n: break
                try:
                    data=bytes(n*8) if flag.value & 2 or not buf else c.string_at(buf,n*8)
                    now=time.perf_counter_ns()//1000
                    pts=tick.value//10
                    if flag.value & 4 or not now-300000<pts<=now+100000:
                        pts=now-n*1000000//48000
                finally:
                    check(finish(cap,n),'ReleaseBuffer')
                for k in range(0,n,1920):
                    send(data[k*8:(k+1920)*8],pts+k*1000000//48000)
    finally:
        if running: method(client,11)(client)
        release(cap)
        release(client)
        if event:kernel.CloseHandle(event)
        ole.CoUninitialize()
