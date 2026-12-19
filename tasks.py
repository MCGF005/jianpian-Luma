"""The UI thread owns task state. Only immutable snapshots go to workers."""
import ctypes as c
import json, os, threading, time, uuid, re, math
import concurrent.futures as cf
from functools import lru_cache
from pathlib import Path
from dataclasses import dataclass,asdict,field
import engine as en
import cache_files
from transfer import Download
from episodes import episode_name
from tuning import Budget,MAX_THREADS,START_THREADS

DELAYS=(30,60,120,300)
SUGGEST_AFTER=3
EXTRA_FIELDS=('retry_at','failures','limited','previous')

def old_network_failure(t):
    # Only migrate known 2.5 network messages, never user pauses or failed merges.
    if t.state!='error' or (t.total and t.count>=t.total):return False
    return bool(re.search(r'(?:^| · |（|。)(?:连接超时|网络连接失败|域名解析失败|代理连接失败|HTTP (?:408|429|500|502|503|504))(?:），已保留进度)?$',t.error))

class Blob(c.Structure):
    _fields_=[('size',c.c_uint32),('ptr',c.c_void_p)]
def protect(raw,decode=False):
    buf=c.create_string_buffer(raw)
    src=Blob(len(raw),c.addressof(buf));out=Blob()
    func=c.windll.crypt32.CryptUnprotectData if decode else c.windll.crypt32.CryptProtectData
    if not func(c.byref(src),None,None,None,None,1,c.byref(out)):
        raise en.Issue('Windows 无法解密或保存任务，请使用原来的 Windows 账户')
    try:return c.string_at(out.ptr,out.size)
    finally:c.windll.kernel32.LocalFree(c.c_void_p(out.ptr))

@dataclass
class Task:
    uid:str
    title:str
    ident:str
    link:str
    episode:str
    line:str
    name:str
    signature:str
    directory:str
    workers:int
    scale:int
    height:int
    total:int
    count:int=0
    size:int=0
    state:str='queued'
    output:str=''
    error:str=''
    plan:dict=None
    retry_at:float=0
    failures:int=0
    limited:int=0
    previous:list=field(default_factory=list)

    @property
    def concurrency(self):
        return max(1,min(self.workers,self.limited or self.workers))

class Storage:
    def __init__(self,folder):
        import msvcrt
        folder=Path(folder);folder.mkdir(exist_ok=True,parents=True)
        self.path=folder/'queue-v2.bin'
        self.lock=(folder/'session.lock').open('a+b')
        self.lock.seek(0)
        try:msvcrt.locking(self.lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            self.lock.close()
            raise en.Issue('映存已经在运行。请在原窗口中添加影片，或等它完全退出后再打开。')
    def read(self):
        if not self.path.exists():return {},3,''
        try:
            data=json.loads(protect(self.path.read_bytes(),True))
            plans=data.get('plans',{})
            recovery=data.get('recovery',{})
            items=[Task(**t,plan=plans.get(t['uid']),**recovery.get(t['uid'],{})) for t in data['items']]
            return {t.uid:t for t in items},min(6,max(1,int(data['limit']))),data['folder']
        except Exception:
            raise en.Issue('无法读取本机队列。为避免覆盖，已保留原文件。\n'+str(self.path))
    def save(self,items,limit,folder):
        # New options stay outside the v2 rows so earlier builds can read the queue.
        rows=[asdict(t) for t in items.values()]
        plans={};recovery={}
        for row in rows:
            plan=row.pop('plan')
            if plan:plans[row['uid']]=plan
            extra={key:row.pop(key) for key in EXTRA_FIELDS}
            if any(extra.values()):recovery[row['uid']]=extra
        raw=json.dumps(dict(items=rows,plans=plans,recovery=recovery,limit=limit,folder=folder),
                       ensure_ascii=False).encode('utf8')
        tmp=self.path.with_suffix('.tmp')
        with cache_files.writer(tmp,'wb') as f:
            f.write(protect(raw));f.flush();os.fsync(f.fileno())
        os.replace(tmp,self.path)
    def close(self):self.lock.close()

def local_source(t):
    if not t.total or t.count!=t.total:return
    cache=Path(t.directory)/'.LumaParts'/cache_files.cache_key(t.ident,t.signature)
    if not cache.exists():return
    cache_files.check_tree(cache)
    if not cache_files.require_regular(cache/'checks.jsonl'):return
    paths=[cache/f'{i:06}.part' for i in range(t.total)]
    if any(not cache_files.require_regular(f) for f in paths) or not all_ts(paths[0]):return
    src=en.Source(t.line,t.name,(),'',list(map(str,paths)),[],b'',height=t.height)
    src.signature=lambda:t.signature
    src.offline=True
    return src

def all_ts(path):
    with path.open('rb') as f:b=f.read(189)
    return b[:1]==b'G' and b[188:189]==b'G'

def apply_receipts(items,store):
    if not store:return
    record=store.path.with_name('recovered-v21.bin')
    if not record.exists():return
    try:
        recovered=json.loads(protect(record.read_bytes(),True))
        for t in items.values():
            r=recovered.get(t.uid)
            if not r or t.signature!=r['signature'] or t.state!='error':continue
            dest=Path(r['output'])
            if dest.parent!=Path(t.directory) or dest.suffix.lower()!='.mp4':continue
            if dest.is_file() and dest.stat().st_size==r['size'] and dest.stat().st_mtime_ns==r['mtime']:
                t.output=str(dest);t.count=t.total;t.state='done';t.error=''
    except (OSError,KeyError,ValueError,en.Issue):pass

def refresh(t):
    w=en.load(t.link)
    ep=next((e for e in w.episodes if str(e['key'])==t.episode),None)
    line=next((l for l in w.lines if l[0]==t.line),None)
    if not ep or not line or (t.line!='direct' and f'{w.ident}_{t.episode}'!=t.ident):
        raise en.Issue('原集数或线路不可用，请重新检测片源')
    src=next((s for s in en.inspect_line(w,ep,line) if s.signature()==t.signature),None)
    if not src:raise en.Issue('片源已变化，已保留原缓存。请重新解析并添加新版本。')
    return src

@lru_cache(maxsize=8)
def recent_catalog(link,period):
    # Restored batches share a catalog, never an episode's media addresses.
    return en.load(link)

def resolve_episode(t,work,cancel):
    if work is None:work=recent_catalog(t.link,int(time.monotonic()//300))
    ep=next((e for e in work.episodes if str(e['key'])==t.episode),None)
    if not ep or f'{work.ident}_{t.episode}'!=t.ident:raise en.Issue('目录中已找不到这一集，请重新解析')
    lines=[line for line in work.lines if not t.line or line[0]==t.line]
    if not lines:raise en.Issue('这一集没有指定的线路')
    def examine(line):
        if cancel.is_set():raise en.Paused()
        return en.inspect_line(work,ep,line)
    sources=[];errors=[]
    with cf.ThreadPoolExecutor(max_workers=min(3,len(lines))) as pool:
        results=[pool.submit(examine,line) for line in lines]
        for result in results:
            if cancel.is_set():raise en.Paused()
            try:sources.extend(result.result())
            except en.Paused:raise
            except Exception as exc:errors.append(exc)
    if cancel.is_set():raise en.Paused()
    if not sources:raise en.unavailable(errors,'请稍后重试','本集没有可用线路。')
    if t.line:
        sources=[s for s in sources if s.key==t.line and list(s.variant)==t.plan['variant']]
        if not sources:raise en.Issue('本集没有锁定的线路版本')
    return en.pick(sources,t.plan['mode'],t.plan['target'])

def finish_cleanups(items):
    unfinished={(Path(t.directory),cache_files.cache_key(t.ident,t.signature))
                for t in items if t.state!='done'}
    for t in items:
        if t.state!='done' or not t.output or not t.total or t.count!=t.total:continue
        key=cache_files.cache_key(t.ident,t.signature)
        if (Path(t.directory),key) not in unfinished:
            cache_files.retry_completed(t.directory,key,t.total,t.output)

class Queue:
    def __init__(self,post,store,clock=time.time):
        self.post=post;self.store=store
        self.budget=Budget()
        self.clock=clock;self.held=set()
        self.items,self.limit,self.folder=store.read() if store else ({},3,'')
        apply_receipts(self.items,store)
        stagger=0
        for t in self.items.values():
            if old_network_failure(t):
                t.state='queued';t.failures=1;t.limited=max(1,t.workers//2)
                t.retry_at=self.clock()+3+stagger
                stagger=min(stagger+4,60)
            if t.state!='done':
                t.workers=MAX_THREADS
                t.limited=min(t.limited or START_THREADS,START_THREADS)
            if t.retry_at:t.retry_at=min(t.retry_at,self.clock()+DELAYS[-1])
        if store and self.items:
            snapshots=[Task(**asdict(t)) for t in self.items.values()]
            threading.Thread(target=finish_cleanups,args=(snapshots,),daemon=True).start()
        self.active={};self.fresh={};self.jobs={};self.stats={};self.closing=False
        self.catalog={}
        self.dirty=False;self.saved=time.monotonic()
    def save(self):
        if self.store:self.store.save(self.items,self.limit,self.folder)
        self.dirty=False;self.saved=time.monotonic()
    def add(self,w,ep,src,directory,title,workers,scale):
        ident=f'{w.ident}_{ep["key"]}'
        link=w.link if src.key=='direct' else en.BASE+'/play/'+w.ident
        sig=src.signature()
        for t in self.items.values():
            if t.ident==ident and t.signature==sig and t.state!='done':
                if t.line=='direct' and t.uid not in self.active:
                    t.link=link;self.fresh[t.uid]=(src,time.monotonic());self.save()
                return t,False
        uid=uuid.uuid4().hex
        t=Task(uid,title,ident,link,str(ep['key']),src.key,src.name,sig,str(directory),
               workers,scale,scale or src.height,len(src.parts))
        self.items[uid]=t;self.folder=str(directory)
        try:self.save()
        except Exception:
            del self.items[uid];raise
        self.fresh[uid]=(src,time.monotonic())
        self.schedule()
        return t,True
    def add_many(self,w,indices,directory,workers,mode,target,locked=None,preview=None):
        """Commit one ordered batch before any worker can start."""
        known={t.ident:t for t in self.items.values()
               if t.state!='done' or (t.output and Path(t.output).is_file())}
        link=en.BASE+'/play/'+w.ident
        added=[];skipped=[];fresh={}
        for i in sorted(set(indices)):
            ep=w.episodes[i]
            ident=f'{w.ident}_{ep["key"]}'
            if ident in known:
                skipped.append(known[ident]);continue
            uid=uuid.uuid4().hex
            title=w.title+' · '+episode_name(ep)
            plan=dict(mode=mode,target=target,variant=list(locked.variant) if locked else [])
            t=Task(uid,title,ident,link,str(ep['key']),locked.key if locked else '',
                   locked.name if locked else en.MODES[mode],'',str(directory),workers,0,0,0,plan=plan)
            if preview and i==preview[0]:
                src,scale=preview[1:]
                self.set_source(t,src,scale)
                fresh[uid]=(src,time.monotonic())
            known[ident]=t;added.append(t)
        if added:
            previous=self.folder
            self.folder=str(directory)
            self.items.update((t.uid,t) for t in added)
            try:self.save()
            except Exception:
                for t in added:self.items.pop(t.uid)
                self.folder=previous
                raise
            self.fresh.update(fresh)
            self.catalog[link]=(w,time.monotonic())
            if len(self.catalog)>8:self.catalog.pop(next(iter(self.catalog)))
            self.schedule()
        return added,skipped
    @staticmethod
    def set_source(t,src,scale):
        t.line=src.key;t.name=src.name;t.signature=src.signature()
        t.scale=scale;t.height=scale or src.height;t.total=len(src.parts);t.plan=None
    def waiting(self,t):
        return t.state=='queued' and t.uid not in self.active and t.retry_at>0
    def seconds(self,t):
        return max(0,math.ceil(t.retry_at-self.clock()))
    def tick(self):
        if self.closing:return False
        delayed=[t for t in self.items.values() if self.waiting(t)]
        if any(not self.seconds(t) for t in delayed):self.schedule()
        return bool(delayed)
    def switch_source(self,uid,src):
        if self.closing or uid not in self.held or uid in self.active:
            raise en.Issue('任务状态已变更，请重新选择')
        t=self.items[uid];sig=src.signature()
        if t.state=='done' or src.key in ('direct',t.line) or not src.parts:
            raise en.Issue('请选用其他可用线路')
        if any(o.uid!=uid and o.state!='done' and o.ident==t.ident and o.signature==sig for o in self.items.values()):
            raise en.Issue('该线路已在队列中')
        old=Task(**asdict(t))
        cached=next((v for v in t.previous if v['signature']==sig),None)
        history=[v for v in t.previous if v['signature']!=sig]
        if t.signature:
            history.append(dict(signature=t.signature,line=t.line,name=t.name,count=t.count,
                                size=t.size,scale=t.scale,total=t.total))
        t.previous=history
        scale=cached['scale'] if cached else t.scale
        self.set_source(t,src,scale if 0<scale<src.height else 0)
        t.count=cached['count'] if cached else 0;t.size=cached['size'] if cached else 0
        t.state='queued';t.error='';t.retry_at=t.failures=t.limited=0
        try:self.save()
        except Exception:
            self.items[uid]=old
            raise
        self.fresh[uid]=(src,time.monotonic())
        self.held.discard(uid)
        self.schedule()
    def schedule(self):
        if self.closing:return
        probing={self.items[uid].line for uid in self.active if uid not in self.jobs and self.items[uid].failures}
        for uid,t in self.items.items():
            if len(self.active)>=self.limit:return
            if uid in self.active or uid in self.held or t.state!='queued' or t.retry_at>self.clock():continue
            if t.failures and t.line in probing:continue
            if t.failures:probing.add(t.line)
            t.retry_at=0
            src,ts=self.fresh.pop(uid,(None,0))
            cancel=threading.Event();self.active[uid]=cancel
            self.stats[uid]=(0,None,'正在检测本集线路' if t.plan else '正在检查原线路' if t.failures else '正在准备' if src else '正在重新获取片源')
            work,seen=self.catalog.get(t.link,(None,0))
            if time.monotonic()-seen>=300:work=None
            threading.Thread(target=self.run,args=(Task(**asdict(t)),src if time.monotonic()-ts<120 else None,cancel,work),
                             daemon=True).start()
    def run(self,t,src,cancel,work=None):
        def emit(k,v):self.post('task',(t.uid,k,v))
        try:
            if cancel.is_set():raise en.Paused()
            if t.plan:src,t.scale=resolve_episode(t,work,cancel)
            elif src is None:src=local_source(t) or refresh(t)
            if cancel.is_set():raise en.Paused()
            job=Download(src,t.directory,t.title,t.ident,t.workers,t.scale,emit)
            job.budget=self.budget;job.stop=cancel;job.limit=min(START_THREADS,t.concurrency)
            emit('ready',job)
            try:job.download()
            except en.Issue as err:
                if not getattr(src,'offline',False) or '本地分片不完整' not in str(err):raise
                if cancel.is_set():raise en.Paused()
                job=Download(refresh(t),t.directory,t.title,t.ident,t.workers,t.scale,emit)
                job.budget=self.budget;job.stop=cancel;job.limit=min(START_THREADS,t.concurrency)
                emit('ready',job);job.download()
        except en.Paused:emit('stopped',None)
        except Exception as e:emit('network' if en.temporary(e) else 'failed',en.friendly(e))
    def event(self,uid,k,v):
        t=self.items[uid]
        if k=='ready':
            self.jobs[uid]=v
            t.limited=v.limit if v.limit<t.workers else 0
            if t.plan:
                self.set_source(t,v.src,v.scale)
                self.save()
        elif k=='threads':
            t.limited=v if v<t.workers else 0
            self.dirty=True
        elif k=='progress':
            if v[0]>t.count:
                t.failures=0;t.error=''
            t.count,t.total,t.size,speed,eta,label=v
            self.stats[uid]=(speed,eta,label);self.dirty=True
        elif k=='merge':self.stats[uid]=(0,None,v)
        else:
            self.active.pop(uid,None);self.stats.pop(uid,None)
            if k=='complete':
                t.state='done';t.output=v;t.count=t.total;t.error=''
                t.failures=t.retry_at=t.limited=0
            elif k=='network' and not self.closing and t.state!='paused':
                t.state='queued';t.error=v
                t.retry_at=self.clock()+DELAYS[min(t.failures,len(DELAYS)-1)]
                t.failures+=1
                if uid not in self.jobs or not t.limited:t.limited=max(1,t.concurrency//2)
            elif k=='failed' and not self.closing and t.state!='paused':
                t.state='error';t.error=v;t.retry_at=t.failures=0
            if k!='complete':
                j=self.jobs.pop(uid,None)
                if j:j.close()
            self.save();self.schedule()
        if self.dirty and time.monotonic()-self.saved>=3:self.save()
    def change(self,ids,resume):
        for i in ids:
            t=self.items[i]
            if t.state=='done':continue
            if resume:
                if i in self.active:continue
                t.state='queued';t.error='';t.retry_at=0
            else:
                if t.state!='queued':continue
                t.state='paused';t.retry_at=0
                if i in self.active:self.active[i].set()
        self.save();self.schedule()
    def forget(self,i):
        self.forget_many([i])
    def forget_many(self,ids):
        ids=set(ids)
        if ids.intersection(self.active) or ids.intersection(self.held):
            raise en.Issue('请先暂停所选任务，等待停止并关闭备用线路窗口')
        old=self.items
        self.items={k:v for k,v in old.items() if k not in ids}
        try:self.save()
        except Exception:
            self.items=old
            raise
        for i in ids:
            j=self.jobs.pop(i,None)
            if j:j.close()
            self.fresh.pop(i,None)
    def shutdown(self):
        self.closing=True
        self.save()
        for cancel in self.active.values():cancel.set()
        for j in list(self.jobs.values()):j.close()
    def state(self,t):
        if t.uid in self.held:return '选择线路'
        if t.uid in self.active:
            if self.active[t.uid].is_set():return '正在停止'
            j=self.jobs.get(t.uid)
            if not j:return '检测原线路' if t.failures else '检测线路' if t.plan else '获取片源'
            if j.finishing:return '转码中' if t.scale else '合并中'
            return '下载中' if t.uid in self.stats and j.last else '核对缓存'
        if self.waiting(t):
            seconds=self.seconds(t)
            return ('重试 '+en.fmt(seconds)[3:]) if seconds else '等待检测'
        return dict(queued='待开始',paused='已暂停',error='需重试',done='已完成')[t.state]

