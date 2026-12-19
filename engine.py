"""Public Jianpian pages and standard HLS VOD playlists. Never runs remote scripts."""
import concurrent.futures as cf
import hashlib, ipaddress, json, os, re, socket, subprocess, sys, threading, time
from dataclasses import dataclass,field
from contextlib import contextmanager
import hls_vod
from urllib.parse import urlparse, urljoin, parse_qs
from pathlib import Path
from collections import deque
from functools import lru_cache
import requests

BASE='https://www.jianpian.tv'
FF=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'ffmpeg.exe'
if not FF.exists() and not getattr(sys,'frozen',False):
    FF=FF.parent.parent/'film'/'ffmpeg.exe'
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)
local=threading.local()
class Issue(Exception): pass
class NetworkIssue(Issue):
    """A temporary transport error. Preserve the classification through diagnostic wrapping."""
class Paused(Exception): pass
class StageIssue(Issue):
    def __init__(self,phase,reason,temporary=False):
        self.phase=phase
        self.reason=reason
        self.temporary=temporary
        super().__init__(phase+' · '+reason)
def temporary(e):
    if isinstance(e,NetworkIssue):return True
    if isinstance(e,StageIssue):return e.temporary
    if isinstance(e,requests.exceptions.SSLError):return False
    return isinstance(e,(requests.Timeout,requests.ConnectionError,requests.exceptions.ChunkedEncodingError)) or (
        isinstance(e,Issue) and str(e) in ('HTTP 408','HTTP 429','HTTP 500','HTTP 502','HTTP 503','HTTP 504'))

def unavailable(errors,fallback,prefix=''):
    # A failed probe must not hide a timeout behind a generic "no sources" message.
    transient=next((e for e in errors if temporary(e)),None)
    if transient is not None:return NetworkIssue(prefix+friendly(transient))
    return Issue(prefix+(friendly(errors[0]) if errors else fallback))
@contextmanager
def stage(phase):
    try:yield
    except (StageIssue,Paused):raise
    except Exception as e:raise StageIssue(phase,friendly(e),temporary(e)) from None
def friendly(e):
    if isinstance(e,(Issue,hls_vod.HlsError)): return str(e)
    if isinstance(e,requests.exceptions.SSLError): return '证书校验失败'
    if isinstance(e,requests.exceptions.ProxyError): return '代理连接失败'
    if isinstance(e,requests.Timeout): return '连接超时'
    if isinstance(e,subprocess.TimeoutExpired):return '解码超时'
    if isinstance(e,requests.RequestException): return '网络连接失败'
    if isinstance(e,OSError): return '无法读写，请检查目录权限和剩余空间：'+str(e)[:100]
    return '数据格式或程序异常（'+type(e).__name__+'）'
def fmt(seconds):
    h,r=divmod(max(0,int(seconds)),3600)
    return f'{h:02}:{r//60:02}:{r%60:02}'
def safe_name(s):
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',s).strip(' .')[:74].rstrip('. ')
    if not name or re.match(r'^(CON|PRN|AUX|NUL|COM\d|LPT\d)(\.|$)',name,re.I): name='影片_'+name
    return name
@lru_cache(maxsize=128)
def public(host):
    try: ips=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    except OSError: raise NetworkIssue('域名解析失败')
    for x in ips:
        addr=ipaddress.ip_address(x[4][0])
        if not addr.is_global or addr.is_multicast: raise Issue('不接受本地或私有网络地址')
class PublicSession(requests.Session):
    """Retain environment proxies and TLS settings, never import netrc credentials."""
    def __init__(self):
        super().__init__()
        self.auth=self.anonymous

    @staticmethod
    def anonymous(request):
        request.headers.pop('Authorization',None)
        return request

    def rebuild_auth(self,prepared_request,response):
        self.anonymous(prepared_request)

def fetch(url,ref=BASE+'/',payload=None,cap=4_000_000):
    if not hasattr(local,'s'): local.s=PublicSession()
    for hop in range(5):
        u=urlparse(url)
        if u.scheme!='https' or not u.hostname or u.username or u.password or '\\' in u.netloc:
            raise Issue('仅支持公开 HTTPS 资源')
        public(u.hostname)
        src=urlparse(ref)
        # Never forward the page path or query string to another site.
        origin=('https://'+src.netloc+'/') if src.scheme=='https' and not src.username else ''
        headers={'Referer':ref if src.netloc==u.netloc else origin} if origin else {}
        with local.s.request('POST' if payload else 'GET',url,json=payload,headers=headers,
                stream=True,timeout=(7,15),allow_redirects=False) as r:
            if r.is_redirect and not payload:
                url=urljoin(url,r.headers['Location']); continue
            if r.status_code==403:
                try:preview=next(r.iter_content(2048),b'').lower()
                except requests.RequestException:preview=b''
                if b'the region has been denied' in preview:raise Issue('403 地区限制')
                raise Issue('403 拒绝访问')
            if r.status_code==404:raise Issue('404 资源不存在')
            if r.status_code!=200: raise Issue('HTTP '+str(r.status_code))
            data=bytearray()
            for block in r.iter_content(131072):
                data.extend(block)
                if len(data)>cap: raise Issue('单次响应过大')
            return bytes(data),r.url
    raise Issue('重定向过多')
def retry_read(fn,*args,**kwargs):
    try:return fn(*args,**kwargs)
    except Exception as e:
        if not temporary(e):raise
        time.sleep(.35)
        return fn(*args,**kwargs)
def api(route,ref=BASE+'/',payload=None):
    raw,_=retry_read(fetch,BASE+'/api/jp'+route,ref,payload,9_000_000)
    try: return json.loads(raw)
    except ValueError: raise Issue('未收到有效的网页数据')
def search(q):
    from urllib.parse import urlencode
    res=api('/search?'+urlencode({'q':q,'page_size':50}))
    return [(str(a['id']),str(a['title']),str(a.get('year') or ''),str(a.get('area') or ''),str(a.get('remarks') or ''),str(a.get('kind') or ''),str(a.get('poster_url') or ''))
            for a in res.get('items',[]) if str(a.get('id','')).isdigit()]
@dataclass
class Work:
    ident:str
    title:str
    link:str
    episodes:list
    lines:list
    initial:int=0

def episode_list(wid,data):
    """Read every catalog page. Do not silently offer only page one for Select all."""
    eps=data.get('episodes') or []
    expected=int(data.get('episode_total') or 0)
    if eps and not data.get('episodes_truncated') and len(eps)>=expected:return eps
    path='/works/'+wid+'/episodes'
    page=1
    result=[];seen=set()
    while True:
        payload=api(path if page==1 else f'{path}?page={page}&page_size={size}')
        if page==1:
            size=int(payload.get('page_size') or len(payload.get('items') or []) or 100)
            expected=int(payload.get('total') or expected)
        previous=len(result)
        for ep in payload.get('items') or []:
            key=str(ep['key'])
            if key not in seen:
                result.append(ep);seen.add(key)
        if len(result)>=expected:return result
        if len(result)==previous or int(payload.get('page',page))!=page:
            raise Issue('剧集列表未读完整，请重新解析影片')
        page+=1

def load(link):
    u=urlparse(link)
    if u.scheme!='https': raise Issue('请粘贴 HTTPS 播放链接')
    if u.hostname not in ('www.jianpian.tv','jianpian.tv') or u.path.endswith('.m3u8'):
        if '.m3u8' not in link.lower():raise Issue('请使用荐片播放页或公开 M3U8 链接')
        return Work(hashlib.sha256((u.netloc+u.path).encode()).hexdigest()[:16],Path(u.path).stem or '视频',
                    link,[{'name':'正片','key':'1','index':0}],[('direct','直连')])
    m=re.fullmatch(r'/(?:play|detail|video|vod|movie|works?)/(\d+)/?',u.path)
    if not m: raise Issue('请粘贴含 /play/影片编号 的荐片链接')
    wid=m[1]; query=parse_qs(u.query)
    with cf.ThreadPoolExecutor(2) as ex:
        detail=ex.submit(api,'/works/'+wid)
        data=api('/works/'+wid+'/playback-manifest')
        title=detail.result()['title']
    eps=episode_list(wid,data)
    lines=[(a['key'],a['name']) for a in data['lines'] if
           {'hls','custom'}.intersection(a.get('protocols') or []) and not a.get('entitlement_required')]
    pref=query.get('line',[''])[0]
    lines.sort(key=lambda l:(l[0]!=pref,l[0]!='hnm3u8'))
    if not eps or not lines:raise Issue('没有可供网页访问的 HLS 线路')
    initial=next((i for i,a in enumerate(eps) if str(a.get('key')) in query.get('episode',[]) or
                  str(a.get('index')) in query.get('episode_index',[])),0)
    return Work(wid,title,link,eps,lines,initial)
def media(work,ep,key):
    if key=='direct':return work.link,work.link.split('?')[0]
    ref=BASE+'/play/'+work.ident+'?line='+key
    a=api('/media/access',ref,{'episode_index':ep['index'],'episode_key':ep['key'],
          'preferred_line_key':key,'work_id':int(work.ident)})
    if a.get('fallback') or (a.get('line') or {}).get('key')!=key:raise Issue('未提供此版本')
    if str(a.get('episode_key',ep['key']))!=str(ep['key']):raise Issue('返回了其他集数')
    url=urljoin(BASE,a.get('url') or '')
    if not a.get('url') or not (a.get('protocol')=='hls' or urlparse(url).path.lower().endswith('.m3u8')):
        raise Issue('非网页 HLS 片源')
    return url,ref
def segment(url,ref):
    data=fetch(url,ref,cap=64*1024*1024)[0]
    return validate(data)
def validate(data):
    if len(data)<16 or not ((data[:1]==b'G' and len(data)%188==0 and data[188:189]==b'G') or
                            data[4:8] in (b'ftyp',b'styp',b'moof',b'sidx',b'emsg',b'moov')):
        raise Issue('不是完整的 TS 或 MP4 分片')
    return data
def read_piece(url,ref,cipher=None,reader=segment,phase='分片'):
    if cipher is None:
        with stage(phase):return reader(url,ref)
    key,seq=cipher
    with stage('密钥'):key.read(fetch,ref)
    with stage(phase):
        data=fetch(url,ref,cap=64*1024*1024)[0]
        return validate(key.decode(data,seq))
@dataclass
class Source:
    key:str
    name:str
    variant:tuple
    ref:str
    parts:list
    times:list
    init:bytes
    height:int=0
    width:int=0
    codec:str=''
    bitrate:float=0
    speed:float=0
    sample_hash:str=''
    ciphers:list=field(default_factory=list,repr=False)
    sample_bytes:int=field(default=0,repr=False)
    sample_time:float=field(default=0,repr=False)
    def read(self,i,reader=segment):
        return read_piece(self.parts[i],self.ref,self.ciphers[i] if self.ciphers else None,reader)
    @property
    def total(self): return sum(self.times)
    def signature(self):
        obj=[self.key,self.variant,self.width,self.height,self.codec,self.times,self.sample_hash]
        return hashlib.sha256(json.dumps(obj).encode()+self.init).hexdigest()
def playlist(url,ref,key,name,variant=(),depth=0):
    if depth>2:raise Issue('播放清单嵌套过多')
    b,base=fetch(url,ref,cap=10_000_000)
    pl=b.decode('utf-8-sig','replace').strip()
    if not pl.startswith('#EXTM3U'):raise Issue('无效播放清单')
    for line in pl.splitlines():
        if line.startswith('#EXT-X-SESSION-KEY:'):hls_vod.key_tag(line,base)
    if '#EXT-X-BYTERANGE' in pl:raise Issue('暂不支持字节范围分片')
    if '#EXT-X-STREAM-INF:' in pl:
        results=[];errors=[]
        for i,(attrs,path) in enumerate(re.findall(r'#EXT-X-STREAM-INF:([^\r\n]+)\r?\n([^\r\n]+)',pl)[:10]):
            if 'AUDIO=' in attrs and re.search(r'#EXT-X-MEDIA:.*TYPE=AUDIO.*URI=',pl):
                errors.append(Issue('音视频分离，暂不支持'));continue
            try:results+=playlist(urljoin(base,path.strip()),ref,key,name,variant+(i,),depth+1)
            except Exception as e:errors.append(e)
        if not results:raise unavailable(errors,'未找到可播放版本')
        return results
    if '#EXT-X-ENDLIST' not in pl:raise Issue('仅支持有结束标记的点播清单')
    parts,times,ciphers,init_url,initial=hls_vod.parse(pl,base)
    init=read_piece(init_url,ref,initial,phase='初始化') if init_url else b''
    return [Source(key,name,variant,ref,parts,times,init,ciphers=ciphers)]
def probe(src):
    k=len(src.parts)//2
    t=time.monotonic()
    data=retry_read(src.read,k)
    src.sample_time=max(.001,time.monotonic()-t)
    src.sample_bytes=len(data)
    src.speed=src.sample_bytes/1e6/src.sample_time
    src.sample_hash=hashlib.sha256(data).hexdigest()
    src.bitrate=len(data)*8/src.times[k]/1e6
    p=subprocess.run([str(FF),'-hide_banner','-protocol_whitelist','pipe','-f','mov' if src.init else 'mpegts',
                      '-i','pipe:0','-frames:v','1','-f','null','-'],input=src.init+data,capture_output=True,
                      timeout=15,creationflags=FLAGS)
    match=re.search(r'Video: (\w+)[^\r\n]*? (\d{2,5})x(\d{2,5})\b',p.stderr.decode('utf8','replace'))
    if p.returncode or not match:raise Issue('无法识别视频编码')
    src.codec=match[1];src.width=int(match[2]);src.height=int(match[3])
    return src
def inspect_line(w,ep,line):
    key,name=line
    with stage('地址'):url,ref=media(w,ep,key)
    result=[]; errors=[]
    with stage('清单'):sources=retry_read(playlist,url,ref,key,name)
    for src in sources:
        try:
            with stage('解码'):probe(src)
            if len(src.parts)>1:
                # Include both existing probes, but never the intervening FFmpeg decode.
                start=time.monotonic()
                head=retry_read(src.read,0)
                src.sample_time+=max(.001,time.monotonic()-start)
                src.sample_bytes+=len(head)
                src.speed=src.sample_bytes/1e6/src.sample_time
            result.append(src)
        except Exception as e:errors.append(e)
    if not result:raise unavailable(errors,'不可用')
    return result
MODES=['自动最高画质','原始画质','指定清晰度','画质优先','速度优先']
def pick(sources,mode,target=0):
    if not sources:raise Issue('没有可用线路，请重新检测')
    candidates=sources
    if mode in (2,4) and target:
        candidates=[s for s in sources if s.height>=target]
        if not candidates:raise Issue('没有达到目标分辨率的片源，请降低目标或切换到自动最高画质')
    if mode==2 and target:
        candidates=[s for s in candidates if s.height==min(x.height for x in candidates)]
    def score(s):
        pixels=s.width*s.height
        br=s.bitrate*{'hevc':1.5,'av1':1.65,'vp9':1.35}.get(s.codec,1)
        if mode==3:return (pixels**.5*br**.35,s.speed)
        if mode==4:return (s.speed,pixels)
        if mode==1:return (-sources.index(s),pixels)
        return (s.height,pixels,s.speed,br)
    src=max(candidates,key=score)
    return src,target if mode==2 and 0<target<src.height else 0

