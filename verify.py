import sys,subprocess,os,threading,tempfile,concurrent.futures as cf,time,requests
from pathlib import Path
import transfer,engine
from engine import Source,FF,Issue,Paused
from transfer import Download
def verify():
    wd=Path(tempfile.mkdtemp(dir=str(Path.cwd())))
    def run(*args,inp=None):
        r=subprocess.run([str(FF),'-hide_banner','-loglevel','error',*args],input=inp,capture_output=True,creationflags=engine.FLAGS)
        if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[:300])
    run('-f','lavfi','-i','testsrc2=size=640x360:rate=24','-f','lavfi','-i','sine=frequency=500',
        '-t','16','-c:v','libx264','-preset','ultrafast','-g','48','-c:a','aac','-f','hls','-hls_time','2',
        '-hls_list_size','0',str(wd/'video.m3u8'))
    raw=engine.fetch
    def fake(url,ref,**kw):return (wd/url.split('/')[-1]).read_bytes(),url
    engine.fetch=fake
    src=engine.probe(engine.playlist('https://demo.test/video.m3u8','','c','CZ')[0])
    assert src.height==360 and len(src.parts)==8
    trans=transfer.segment
    fail=[]
    def flaky(url,ref):
        if url.endswith('video1.ts') and not fail:
            fail.append(True);raise Issue('test')
        time.sleep(.09)
        return engine.segment(url,ref)
    transfer.segment=flaky
    events=[]
    def create(scale=0,workers=2):
        return Download(src,wd,'试播','1',workers,scale,lambda *ev:events.append(ev))
    j=create(0,1)
    with cf.ThreadPoolExecutor(2) as pool:
        f=pool.submit(j.download)
        for i in range(150):
            if 0 in j.ready or f.done():break
            time.sleep(.02)
        j.stop.set()
        try:f.result();raise AssertionError('no pause')
        except Paused:pass
        assert j.count>0
        print('paused',j.count,flush=True)
        j.close()
        j=create()
        f=pool.submit(j.download)
        while not j.ready and not f.done():time.sleep(.01)
        url=j.preview(False)
        assert requests.get(url,timeout=3).ok
        media=requests.get(url+'/video',timeout=15).content
        f.result()
        run('-xerror','-i','pipe:0','-f','null','-',inp=media)
        print('preview',len(media),flush=True)
    assert fail and any('复用 1 个' in str(ev) for ev in events)
    run('-xerror','-i',str(j.output),'-f','null','-')
    print('merged',j.output.stat().st_size,flush=True)
    j.close()
    j=create(240);j.download()
    run('-xerror','-i',str(j.output),'-f','null','-')
    print('scaled',j.output.stat().st_size,flush=True)
    transfer.segment=trans;engine.fetch=raw
    from dataclasses import replace
    choices=[src,replace(src,height=720,width=1280,speed=1),replace(src,height=1080,width=1920,speed=2)]
    assert engine.pick(choices,0)[0].height==1080
    assert engine.pick(choices,1)[0]==src
    assert engine.pick(choices,2,480)[1]==480
    assert engine.pick(choices,2,720)[1]==0
    assert engine.pick(choices,3)[0].height==1080
    assert engine.pick(choices,4,720)[0].height==1080
    print('PASS',flush=True)
if __name__=='__main__':verify()

