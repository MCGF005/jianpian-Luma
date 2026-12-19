"""HLS media-playlist parsing, RFC 8216 sections 4.3.2.4 and 5.
Only identity AES-128 with a normal public HTTPS key URI is supported.
Key bytes and URLs are never included in the task journal.
"""
from urllib.parse import urljoin,urlparse
import re,threading
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

class HlsError(ValueError): pass

def attributes(s):
    return {k:v.strip('"') for k,v in re.findall(r'(?:^|,)\s*([A-Z0-9-]+)=("[^"]*"|[^,]+)',s)}

class Key:
    __slots__=('url','iv','_bytes','_lock')
    def __init__(self,url,iv):
        self.url=url
        self.iv=iv
        self._lock=threading.Lock()
        self._bytes=None
    def read(self,fetch,ref):
        with self._lock:
            if self._bytes is None:
                value=fetch(self.url,ref,cap=16384)[0]
                if len(value)!=16:raise HlsError('密钥响应格式不符')
                self._bytes=value
            return self._bytes
    def decode(self,data,seq):
        if not data or len(data)%16:raise HlsError('加密分片长度异常')
        iv=self.iv if self.iv is not None else seq.to_bytes(16,'big')
        try:return unpad(AES.new(self._bytes,AES.MODE_CBC,iv).decrypt(data),16)
        except ValueError:raise HlsError('AES-128 分片校验失败') from None

def key_tag(s,base):
    params=attributes(s.split(':',1)[1])
    method=params.get('METHOD')
    if method=='NONE':return None
    if method!='AES-128' or params.get('KEYFORMAT','identity')!='identity':
        raise HlsError('不支持 DRM 或非标准全片加密')
    uri=params.get('URI','')
    url=urljoin(base,uri)
    if not uri or urlparse(url).scheme!='https':
        raise HlsError('密钥未提供公开 HTTPS 地址')
    iv=None
    if 'IV' in params:
        if not re.fullmatch(r'0[xX][a-fA-F0-9]{1,32}',params['IV']):raise HlsError('IV 格式无效')
        iv=int(params['IV'],16).to_bytes(16,'big')
    return Key(url,iv)

def parse(pl,base):
    active=None;seq=0;duration=None;parts=[];times=[];ciphers=[]
    init=init_cipher=None
    for raw in pl.splitlines():
        line=raw.strip()
        if not line:continue
        if line.startswith('#EXT-X-MEDIA-SEQUENCE:'):
            value=line.partition(':')[2].strip()
            if not re.fullmatch('[0-9]{1,20}',value) or parts:raise HlsError('媒体序号不正确')
            seq=int(value)
        elif line.startswith('#EXT-X-KEY:'):
            active=key_tag(line,base)
        elif line.startswith('#EXT-X-MAP:'):
            attr=attributes(line.partition(':')[2])
            if 'BYTERANGE' in attr or not attr.get('URI'):raise HlsError('不支持该初始化片段')
            link=urljoin(base,attr['URI'])
            if init and (link!=init or active!=init_cipher):raise HlsError('不支持多个初始化片段')
            if active and active.iv is None:raise HlsError('初始化片段缺少 IV')
            init=link;init_cipher=active
        elif line.startswith('#EXTINF:'):
            token=line.partition(':')[2].partition(',')[0].strip()
            if not re.fullmatch(r'\d{1,7}(\.\d*)?',token) or duration is not None:
                raise HlsError('分片时长不正确')
            duration=float(token)
        elif not line.startswith('#'):
            if not duration or len(parts)>=60000:raise HlsError('分片数量或时长异常')
            parts.append(urljoin(base,line));times.append(duration)
            ciphers.append((active,seq) if active else None)
            duration=None;seq+=1
    if not parts or duration is not None:raise HlsError('播放清单不完整')
    return parts,times,ciphers if any(ciphers) else [],init,(init_cipher,0) if init_cipher else None

