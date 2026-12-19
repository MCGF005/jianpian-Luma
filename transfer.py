import json, os, subprocess, threading, hashlib, time, secrets, shutil, webbrowser, html
import concurrent.futures as cf
import stitch
import cache_files
import engine as en
from collections import deque
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from engine import Issue,Paused,FF,FLAGS,safe_name,segment,friendly,fmt
from tuning import Budget,Flow,MAX_THREADS,START_THREADS

PART_DELAYS=(1,2,4)

def digest(data):return hashlib.sha256(data).hexdigest()
class Download:
    def __init__(self,src,directory,title,ident,workers,scale,emit):
        self.src,self.directory,self.title=src,Path(directory),safe_name(title)
        self.workers,self.scale,self.emit=workers,scale,emit
        self.budget=Budget()
        self.limit=min(START_THREADS,workers);self.ceiling=min(MAX_THREADS,workers)
        self.stop=threading.Event();self.done=threading.Event()
        self.n=len(src.parts);self.size=0;self.count=0;self.ready=set()
        self.start=time.monotonic();self.history=deque();self.last=0
        self.cache=self.directory/'.LumaParts'/cache_files.cache_key(ident,src.signature())
        self.deferred=False
        self.output=None;self.server=None;self.viewlock=threading.Lock();self.viewers=0
        self.lock=threading.Lock();self.finishing=False
    def file(self,i):return self.cache/f'{i:06}.part'
    def check(self):
        if self.stop.is_set():raise Paused()
    def report(self,label='',force=False):
        t=time.monotonic()
        if not force and t-self.last<.18:return
        self.last=t
        self.history.append((t,self.size,self.count))
        while len(self.history)>2 and self.history[1][0]<t-10:self.history.popleft()
        a,b,c=self.history[0];dt=max(.001,t-a)
        speed=(self.size-b)/dt/1e6
        eta=(self.n-self.count)*dt/(self.count-c) if self.count>c else None
        self.emit('progress',(self.count,self.n,self.size,speed,eta,label))
    def restore(self):
        journal=self.cache/'checks.jsonl'
        if cache_files.require_regular(journal):
            entries={}
            with journal.open(encoding='ascii',errors='ignore') as stream:
                for line in stream:
                    try:i,h=json.loads(line)
                    except (ValueError,TypeError):continue
                    if isinstance(i,int) and 0<=i<self.n:entries[i]=h
            for i,h in entries.items():
                self.check();p=self.file(i)
                if cache_files.require_regular(p) and p.stat().st_size<=64*1024*1024:
                    data=p.read_bytes()
                    if digest(data)==h:
                        self.ready.add(i);self.size+=len(data)
        self.count=len(self.ready)
        self.report(f'已校验并复用 {self.count} 个分片' if self.count else '正在连接视频源',True)
    def adjust(self,limit):
        limit=max(1,min(self.workers,self.ceiling,limit))
        if limit!=self.limit:
            self.limit=limit
            self.emit('threads',limit)

    def part(self,i):
        self.check()
        try:
            with self.budget.slots:
                self.check()
                data=self.src.read(i,segment)
        except Paused:raise
        except Exception as exc:
            # Disk failures below must never enter the network retry loop.
            return i,None,exc
        self.check()
        f=self.file(i);tmp=f.with_suffix('.writing')
        with cache_files.writer(tmp,'wb') as stream:stream.write(data)
        cache_files.require_regular(f)
        os.replace(tmp,f)
        return i,len(data),digest(data)

    def collect(self,log,pool):
        jobs=deque(i for i in range(self.n) if i not in self.ready)
        pending=set();retry={};attempts={}
        backoff=0;last_error=float('-inf')
        flow=Flow()
        while True:
            self.check()
            now=time.monotonic()
            self.adjust(self.limit if retry else flow.observe(now,self.count,self.size,self.limit,self.ceiling))
            if now>=backoff:
                while len(pending)<self.limit:
                    i=next((idx for idx,due in retry.items() if due<=now),None)
                    if i is not None:del retry[i]
                    elif jobs and (not retry or jobs[0]<min(retry)+28):i=jobs.popleft()
                    else:break
                    pending.add(pool.submit(self.part,i))
            if not pending:
                if not retry:break
                wake=max(backoff,min(retry.values()))
                if self.stop.wait(max(0,wake-time.monotonic())):raise Paused()
                continue
            finished,pending=cf.wait(pending,timeout=.35,return_when=cf.FIRST_COMPLETED)
            failure=None
            for future in finished:
                i,length,value=future.result()
                if length is None:
                    attempt=attempts.get(i,0)
                    temp=en.temporary(value)
                    reason=getattr(value,'reason',str(value))
                    failed_at=time.monotonic()
                    burst=failed_at-last_error<2
                    last_error=failed_at
                    flow.reset(1)
                    if temp:
                        if not burst:self.adjust(self.limit//2)
                    if attempt>=len(PART_DELAYS) or reason.startswith(('403','HTTP 401','404')):
                        err=en.NetworkIssue if temp else Issue
                        if failure is None or not temp:
                            failure=err(f'第 {i+1} 片下载失败（{friendly(value)}），已保留进度')
                        continue
                    attempts[i]=attempt+1
                    delay=PART_DELAYS[attempt]*(3 if reason=='HTTP 429' else 1)
                    retry[i]=failed_at+delay
                    # Only an isolated timeout may keep unrelated pieces moving.
                    if burst or attempt or not temp or not ('超时' in reason or reason=='HTTP 408' or isinstance(value,en.requests.Timeout)):
                        backoff=max(backoff,retry[i])
                    continue
                log.write(json.dumps([i,value])+'\n');log.flush()
                self.size+=length;self.count+=1;self.ready.add(i)
            self.report('正在重试分片' if retry else '下载中',bool(failure))
            if failure:raise failure

    def download(self):
        with cache_files.lease(self.cache.name) as acquired:
            if not acquired:raise Issue('该任务正在下载或清理缓存，请稍后重试')
            with cache_files.secure_tree(self.cache):
                self._download()
            if self.output:
                with self.viewlock:
                    if not self.viewers:
                        self.deferred=not cache_files.clear_completed(self.directory,self.cache.name,self.n,self.output)
                self.emit('complete',str(self.output))
        if self.deferred:self.cleanup()
    def _download(self):
        if any(p.is_symlink() or (p.stat().st_file_attributes&1024 if os.name=='nt' else False)
               for p in (self.cache,self.cache.parent)):raise Issue('缓存目录不可为链接')
        cache_files.forget_marker(self.cache)
        self.restore()
        if getattr(self.src,'offline',False) and self.count!=self.n:
            raise Issue('本地分片不完整，请重新检测片源后续传')
        with self.budget.sharing(self), cache_files.writer(self.cache/'checks.jsonl','a') as log,cf.ThreadPoolExecutor(self.workers) as pool:
            log.write('\n')
            try:self.collect(log,pool)
            except BaseException:
                self.stop.set()
                self.report('已保存进度',True)
                raise
        self.check()
        if self.count!=self.n:raise Issue('分片数量不完整')
        self.finishing=True
        self.report('正在转码，请稍候' if self.scale else '正在合并 MP4',True)
        self.merge()
    def command(self,preview=False):
        cmd=[str(FF),'-nostdin','-v','error','-xerror','-protocol_whitelist','pipe',
             '-fflags','+genpts','-f','mov' if self.src.init else 'mpegts','-i','pipe:0',
             '-map','0:v:0','-map','0:a:0?','-sn','-dn']
        if (preview and self.src.codec!='h264') or (not preview and self.scale):
            if not preview:cmd+=['-vf',f'scale=-2:{self.scale}']
            cmd+=['-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','20','-threads','4']
            if preview:cmd+=['-tune','zerolatency','-g','48']
        else:cmd+=['-c:v','copy']
        if preview:
            return cmd+['-c:a','aac','-b:a','128k','-movflags','frag_keyframe+empty_moov+default_base_moof',
                         '-frag_duration','1500000','-f','mp4','pipe:1']
        return cmd+['-c:a','copy','-movflags','+faststart','-progress','pipe:1','-f','mp4']
    def feed(self,p,cancel):
        try:
            if self.src.init:p.stdin.write(self.src.init)
            for i in range(self.n):
                while i not in self.ready:
                    if cancel.wait(.15) or self.stop.is_set() or p.poll() is not None:return
                if cancel.is_set() or self.stop.is_set():return
                with self.file(i).open('rb') as f:shutil.copyfileobj(f,p.stdin,262144)
        except (OSError,ValueError):
            if not cancel.is_set() and p.poll() is None:p.kill()
        finally:
            try:p.stdin.close()
            except OSError:pass
    def merge(self):
        h=self.scale or self.src.height
        stem=f'{self.title} · {h}p'
        tmp=self.cache/('merge-'+secrets.token_hex(6)+'.tmp')
        err=self.cache/'ffmpeg.log'
        cancel=threading.Event()
        try:
            paths=[self.file(i) for i in range(self.n)]
            offline=getattr(self.src,'offline',False)
            if offline or (not self.src.init and len(stitch.ranges(paths,self.src.times))>1):
                stitch.stitch(paths,tmp,self.stop,lambda msg:self.emit('merge',msg),err,
                              None if offline else self.src.times,self.scale)
                self.check()
            else:
                with cache_files.writer(err,'wb') as log,subprocess.Popen(self.command()+['-n',str(tmp)],stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,stderr=log,creationflags=FLAGS) as p:
                    th=threading.Thread(target=self.feed,args=(p,cancel),daemon=True);th.start()
                    end=0
                    for line in p.stdout:
                        if line.startswith(b'out_time_us='):
                            try:end=float(line.split(b'=')[1])/1e6
                            except ValueError:continue
                            self.emit('merge',('转码' if self.scale else '封装')+' MP4   '+fmt(end)+' / '+fmt(self.src.total))
                    status=p.wait();th.join()
                self.check()
                if status or not tmp.is_file() or tmp.stat().st_size<1024 or end<self.src.total*.95:
                    msg=err.read_text('utf8',errors='replace').strip()[:120]
                    raise Issue('合并未通过校验，已保留分片。'+(msg or '请检查媒体时间戳和磁盘空间'))
            for n in range(10000):
                dest=self.directory/(stem+('' if n==0 else f' ({n})')+'.mp4')
                try:os.rename(tmp,dest)  # Windows rename fails on existing files
                except FileExistsError:continue
                self.output=dest;break
            if self.output is None:raise Issue('同名文件过多')
            with self.viewlock:
                self.done.set()
                args=(self.directory,self.cache.name,self.n,self.output)
                cache_files.mark_completed(*args)
                self.deferred=True
        finally:
            cancel.set()
            try:tmp.unlink(missing_ok=True)
            except OSError:pass
    def cleanup(self):
        with self.viewlock:
            if not self.done.is_set() or self.viewers or not self.deferred:return
            if cache_files.retry_completed(self.directory,self.cache.name,self.n,self.output):
                self.deferred=False
    def preview(self,launch=True):
        if self.output:
            if launch:os.startfile(self.output)
            return
        if 0 not in self.ready:raise Issue('正在缓冲开头，请稍后再试')
        if not self.server:
            job=self
            path='/'+secrets.token_urlsafe(22)
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*args):pass
                def do_GET(self):
                    if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}':
                        return self.send_error(403)
                    if self.path==path:
                        body=('''<!doctype html><html lang="zh"><meta charset="utf-8"><title>映存 · 预览</title>
<style>body{background:#101923;color:#d9ebe9;font:16px "Microsoft YaHei";margin:4vh 6vw}video{background:#000;width:100%;height:76vh;border-radius:12px}p{color:#a8babb;font-size:14px}</style>
<h3>映存　 /　 '''+html.escape(job.title)+'''</h3><video autoplay controls playsinline src="'''+path+'''/video"></video>
<p>正在播放本地已缓存片段。请保持映存运行，等待下载时会自动缓冲。下载完成后可打开完整 MP4 自由拖动进度。</p></html>''').encode()
                        self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8')
                        self.send_header('Content-Length',str(len(body)));self.send_header('Referrer-Policy','no-referrer')
                        self.end_headers();self.wfile.write(body);return
                    if self.path!=path+'/video':return self.send_error(404)
                    with job.viewlock:
                        if job.viewers>=2 or job.done.is_set() or job.stop.is_set():return self.send_error(410)
                        job.viewers+=1
                    cancel=threading.Event();p=None
                    try:
                        self.send_response(200);self.send_header('Content-Type','video/mp4')
                        self.send_header('Cache-Control','no-store');self.send_header('Accept-Ranges','none')
                        self.end_headers()
                        p=subprocess.Popen(job.command(True),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                           stderr=subprocess.DEVNULL,creationflags=FLAGS)
                        threading.Thread(target=job.feed,args=(p,cancel),daemon=True).start()
                        while chunk:=p.stdout.read1(65536):self.wfile.write(chunk)
                    except OSError:pass
                    finally:
                        cancel.set()
                        if p is not None:
                            if p.poll() is None:p.kill()
                            p.wait()
                        with job.viewlock:job.viewers-=1
                        job.cleanup()
            self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            self.url=f'http://127.0.0.1:{self.server.server_port}'+path
            threading.Thread(target=self.server.serve_forever,daemon=True).start()
        if launch:os.startfile(self.url)
        return self.url
    def close(self):
        if not self.done.is_set():self.stop.set()
        if self.server:
            server,self.server=self.server,None
            def end():
                server.shutdown();server.server_close()
            threading.Thread(target=end,daemon=True).start()

