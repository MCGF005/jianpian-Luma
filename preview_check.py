import os,sys,subprocess,tempfile,threading,time
from pathlib import Path
import transfer,engine
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
wd=Path(sys.argv[1]).resolve()
temp=Path(tempfile.mkdtemp(dir=str(wd.parent)))
def fake(url,ref,**kw):return (wd/url.split('/')[-1]).read_bytes(),url
engine.fetch=fake
src=engine.probe(engine.playlist('https://demo.test/video.m3u8','','c','CZ')[0])
j=transfer.Download(src,temp,'Demo','1',1,0,lambda *_:None)
j.cache.mkdir(parents=True)
for i in range(4):
    j.file(i).write_bytes((wd/f'video{i}.ts').read_bytes());j.ready.add(i)
url=j.preview(False)
ok=threading.Event()
class Local(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=='/playing':ok.set()
        if self.path=='/wait':ok.wait(15)
        self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers()
        if self.path=='/':
            self.wfile.write(('<video autoplay muted onplaying="fetch(\'/playing\')" src="'+url+'/video"></video><img src="/wait">').encode())
server=ThreadingHTTPServer(('127.0.0.1',0),Local)
threading.Thread(target=server.serve_forever,daemon=True).start()
edge=Path(os.environ['ProgramFiles(x86)'])/'Microsoft/Edge/Application/msedge.exe'
p=subprocess.Popen([str(edge),'--headless=new','--disable-gpu','--disable-background-networking','--no-first-run',
    '--no-default-browser-check','--disable-sync','--disable-extensions','--autoplay-policy=no-user-gesture-required',
    '--user-data-dir='+str(temp/'temp-profile'), '--dump-dom',f'http://127.0.0.1:{server.server_port}/'],
    creationflags=engine.FLAGS,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
started=ok.wait(16)
print('playing with 4/8 parts:',started,flush=True)
for i in range(4,8):
    j.file(i).write_bytes((wd/f'video{i}.ts').read_bytes());j.ready.add(i)
try:out,err=p.communicate(timeout=8)
except subprocess.TimeoutExpired:p.terminate();p.wait()
j.close();server.shutdown()
assert started

