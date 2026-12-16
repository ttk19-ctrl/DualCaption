"""GameSub worker transport and conversion of Veyra caption events for Hud.qml."""
import sys,subprocess,json,queue,threading,time,struct,os,logging
from pathlib import Path
if __name__ == '__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))
import hashlib
import windows_game as win
import loopback
BASE=Path(__file__).resolve().parent
# Pin the tested code and UI. Resource packs are independently user supplied.
COMPATIBLE = '4805ad6fda1ee2d78f151ad44187c8ec7044307893275b9d93466380362cc001'


def verify(folder):
    root=Path(folder).resolve(strict=True)
    error='当前 GameSub 版本未通过兼容检查。请取消勾选附加频道，仍可使用剧情字幕。'
    paths=[root/'resources.json',root/'prepare-needed.txt',root/'prepare-ready.txt']
    for name in ('libs','app','ui'):
        directory=root/name
        if directory.is_symlink() or directory.is_junction():raise ValueError(error)
        for path in directory.rglob('*'):
            if path.is_symlink() or path.is_junction():raise ValueError(error)
            if path.is_file():paths.append(path)
    if len(paths)!=1872:raise ValueError(error)
    h=hashlib.sha256()
    for name in sorted(p.relative_to(root).as_posix() for p in paths):
        path=root/name
        if path.is_symlink():raise ValueError(error)
        with path.open('rb') as f:
            h.update((name+'\0'+hashlib.file_digest(f,'sha256').hexdigest()+'\n').encode())
    if h.hexdigest()!=COMPATIBLE:raise ValueError(error)
    if (root/'prepare-ready.txt').read_bytes()!=(root/'prepare-needed.txt').read_bytes():
        raise ValueError('请先在原程序完成字幕库准备。')
    return root

CHANNEL_MODES={'radioDisplayMode':'gameSubRadioDisplayMode',
               'npcDisplayMode':'gameSubNpcDisplayMode',
               'musicDisplayMode':'gameSubLyricsDisplayMode',
               'policeLanguageMode':'gameSubPoliceLanguageMode'}

def language_modes(path):
    """Read only the five native language settings, once per HUD session."""
    try:
        with path.open('rb') as f:
            prefs=json.loads(f.read(1048577).decode('utf-8-sig'))
        if not isinstance(prefs,dict):prefs={}
    except (OSError,ValueError,RecursionError):
        prefs={}
    def mode(key,default):
        value=prefs.get(key)
        return value if type(value) is int and value in (0,1,2) else default
    default=mode('gameSubDisplayMode',2)
    return dict(displayMode=default,**{field:mode(key,default) for field,key in CHANNEL_MODES.items()})

def clock(): return time.perf_counter_ns()//1000

def worker(folder):
    GS=verify(folder)
    # Use a separate interpreter so the recognizer never loads into the GUI or the game.
    sys.path[:0]=[str(GS/'libs'),str(GS/'app')]
    from gamesub.veyra_worker import run
    return run(None,None,str(GS/'resources.json'),'zh-Hans')

def audio_frame(kind,payload=b'',timestamp=0):
    return struct.pack('<IIQqII',0x52534156,kind,1,timestamp,len(payload),0)+payload

class Bridge:
    def __init__(self,game,folder,offset=0):
        self.game=game
        self.events=queue.SimpleQueue()
        self.closed=threading.Event()
        self.started=threading.Event()
        self.live=threading.Event()
        self.error=''
        self.loaded=0
        self.sent=self.credit=self.signal=0
        self.offset=offset
        self.when=time.monotonic()
        self.last_credit=self.when
        env=os.environ.copy()
        env.update(GAMESUB_OBS_PORT='0',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
                   OMP_NUM_THREADS='1',NUMBA_NUM_THREADS='1',NUMBA_CACHE_DIR=str(BASE/'local'/'cache'))
        self.proc=subprocess.Popen([str(Path(sys.executable).with_name('python.exe')),'-I','-B','-u','-X','utf8',str(BASE/'bridge.py'),str(folder)],
            cwd=BASE,env=env,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.BELOW_NORMAL_PRIORITY_CLASS,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0)
        self.job=win.bind_worker(self.proc)
        self.threads=[threading.Thread(target=fn,daemon=True) for fn in (self.read,self.errors,self.capture)]
        for t in self.threads:t.start()
    def fail(self,msg):
        if not self.closed.is_set() and not self.error:
            self.error=str(msg)[:180]
            logging.error('Bridge: %s',self.error)
    def errors(self):
        for line in self.proc.stderr:
            if b'Error' in line or b'Exception' in line:
                logging.warning('Worker: %s',line.decode('utf8','replace')[:250].strip())
    def read(self):
        try:
            # Buffered reader prevents one Win32 read syscall per character.
            import io
            for line in io.BufferedReader(self.proc.stdout):
                m=json.loads(line)
                kind=m.get('event')
                if kind=='credit':
                    self.credit+=m['bytes']
                    self.last_credit=time.monotonic()
                elif kind=='ready':
                    if 2 not in m['audio_protocols']:raise RuntimeError('字幕引擎版本不兼容')
                    self.started.set()
                elif kind=='resource_status':
                    self.loaded=m['loaded']
                    logging.info('GameSub loaded %s/4',self.loaded)
                    if m.get('issues'):self.fail(m['issues'][0].get('message'))
                elif kind in ('error','resource_error'):
                    self.fail(m.get('message','字幕引擎错误'))
                elif kind in ('music','police','caption') and m.get('epoch')==1:
                    self.events.put(m)
            self.fail('字幕识别进程已停止')
        except Exception as e:self.fail(e)
    def write(self,data):
        view=memoryview(data)
        while view:
            n=self.proc.stdin.write(view)
            if not n:raise BrokenPipeError()
            view=view[n:]
    def send(self,pcm,pts):
        if self.closed.is_set():return
        # Bound outstanding samples to 250 ms. Late data must never build up.
        if self.sent-self.credit>96000:return
        if not self.signal and pcm.count(0)<len(pcm):
            self.signal=1
            logging.info('First nonzero process audio block')
        self.write(audio_frame(3,pcm,pts))
        self.sent+=len(pcm)
    def capture(self):
        try:
            while not self.started.wait(.2):
                if self.closed.is_set():return
            if self.closed.is_set() or not self.game.alive():return
            cfg=dict(protocol=2,sample_rate=48000,channels=2,channel_mask=3,sample_format='f32le',
                offset_ms=self.offset,npc_mode='precision',media_stereo_filter=False)
            self.write(audio_frame(2)+audio_frame(1,json.dumps(cfg).encode()))
            loopback.stream(self.game.pid,self.closed,self.send,self.live.set)
        except Exception as e:self.fail(e)
    def check(self):
        if self.proc.poll()!=None:self.fail('字幕后端意外退出')
        if time.monotonic()-self.when>100 and not (self.live.is_set() and self.loaded==4):self.fail('字幕库初始化超时')
        if self.sent-self.credit>96000 and time.monotonic()-self.last_credit>15:self.fail('音频处理超时')
    def close(self):
        self.closed.set()
        self.threads[2].join(.6)
        try:
            if not self.threads[2].is_alive() and self.proc.poll() is None:
                self.write(audio_frame(4))
                self.proc.stdin.close()
                self.proc.wait(timeout=2.5)
        except (OSError,subprocess.TimeoutExpired):pass
        finally:
            win.k.CloseHandle(self.job)
            self.proc.wait(timeout=4)
            logging.info('Stopped. PCM sent=%s accepted=%s',self.sent,self.credit)

class HudState:
    def __init__(self,folder):
        self.modes=language_modes(folder.parent/'runtime_local/user-data-2.0.0/qml-preferences.v1.json')
        self.lines=[]
        self.police=None
        self.song=None
        self.revision=0
    def feed(self,m):
        self.revision+=1
        if m['event']=='police':
            s=m.get('status')
            if not s or s.get('lastReport',{}).get('confirmed'):self.police=s
        elif m['event']=='music':
            self.song=m.get('music')
        elif m['event']=='caption':
            if m.get('reason') in ('gap','stale_pcm'):return
            self.lines=[]
            for x in m.get('channels') or [m]:
                text=x.get('source_text') or x.get('source','')
                zh=x.get('translated_text') or x.get('translation','')
                end=x.get('valid_until_us') or m.get('valid_until_us') or 0
                if end and (zh or text):
                    self.lines.append((end,dict(visible=True,source=x.get('source_kind','npc'),
                       channel=x.get('channel',''),original=text,translation=zh,audioId=x.get('audio_id',''),
                       presentationId=x.get('presentation_id',''),speakerRole=x.get('speaker_role') or x.get('speaker',''),
                       updatedAt=x.get('capture_timestamp') or clock()/1e6)))
    def snapshot(self):
        now=clock()
        lines=[l for end,l in self.lines if end>now]
        music=None
        s=self.song
        if s and (s.get('valid_until_us') or 0)>now:
            music=dict(visible=True,audioId=s.get('audio_id',''),title=s.get('title',''),artist=s.get('artist',''),
                currentIndex=s.get('current_index',-1),instrumental=s.get('instrumental',False),
                positionSeconds=s.get('position_seconds',0),cues=[dict(index=x['index'],original=x.get('original',''),
                translation=x.get('translation',''),startSeconds=x.get('start_seconds',0),endSeconds=x.get('end_seconds',0))
                for x in s.get('cues',[])])
        return dict(**self.modes,active=True,reducedMotion=True,timeSeconds=now/1e6,
            caption=dict(visible=True,channels=lines) if lines else None, music=music,policeStatus=self.police)
if __name__=='__main__':
    sys.exit(worker(sys.argv[1]))
