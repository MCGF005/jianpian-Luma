"""Offline media tests. Only synthetic video, no external network or user directory."""
import concurrent.futures as cf
import os, time, tempfile, threading, subprocess, collections
from pathlib import Path
from unittest.mock import patch
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import engine as e, transfer, tasks

def test():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as root:
        wd=Path(root)
        def run(*args):
            subprocess.run([str(e.FF),'-hide_banner','-v','error',*args],
               check=True,capture_output=True,timeout=45,creationflags=e.FLAGS)
        run('-f','lavfi','-i','testsrc2=size=512x288:rate=24','-f','lavfi','-i','sine=frequency=500',
            '-t','12','-c:v','libx264','-preset','ultrafast','-g','48','-c:a','aac','-f','hls',
            '-hls_time','2','-hls_list_size','0',str(wd/'v.m3u8'))
        keys=[os.urandom(16),os.urandom(16)]
        iv=(123).to_bytes(16,'big')
        url='https://fixture.invalid/'
        main=url+'list.m3u8'
        paths=['item%d.ts'%i for i in range(6)]
        lines=['#EXTM3U','#EXT-X-MEDIA-SEQUENCE:37']
        obj={url+'rot/a,1':keys[0],url+'rot/b':keys[1]}
        for i,part in enumerate(paths):
            raw=(wd/f'v{i}.ts').read_bytes()
            if i==0:lines.append('#EXT-X-KEY:METHOD=AES-128,URI="rot/a,1",KEYFORMAT="identity"')
            if i==3:lines.append('#EXT-X-KEY:METHOD=AES-128,URI="rot/b",IV=0x7b')
            if i==5:lines.append('#EXT-X-KEY:METHOD=NONE')
            if i!=5:raw=AES.new(keys[int(i>=3)],AES.MODE_CBC,iv if i>=3 else (37+i).to_bytes(16,'big')).encrypt(pad(raw,16))
            obj[url+part]=raw
            lines.extend(['#EXTINF:2.0,',part])
        lines.append('#EXT-X-ENDLIST')
        obj[main]='\n'.join(lines).encode()
        hits=collections.Counter()
        def fetch(link,*args,**kw):
            hits[link]+=1
            if link.endswith('.ts'):time.sleep(.06)
            return obj[link],link
        with patch.object(e,'fetch',fetch):
            work=e.load(main)
            def get():return e.inspect_line(work,work.episodes[0],work.lines[0])[0]
            src=get()
            assert src.height==288 and src.ciphers and src.ciphers[5] is None
            with cf.ThreadPoolExecutor(4) as pool:
                result=list(pool.map(src.read,range(6)))
            for i,buf in enumerate(result):assert buf==(wd/f'v{i}.ts').read_bytes()
            assert hits[url+'rot/a,1']==hits[url+'rot/b']==1
            print('PASS: IV, sequence number, rotated keys, parallel downloads, clear fragment')
            store=tasks.Storage(wd/'isolated')
            task=tasks.Task('id','demo','work_1',main,'1',src.key,src.name,src.signature(),root,2,0,288,6)
            store.save({'id':task},2,root)
            saved=tasks.protect(store.path.read_bytes(),True)
            assert all(key not in saved and key.hex().encode() not in saved for key in keys)
            assert b'rot/a,1' not in saved
            store.close()
            def emit(k,v):
                if k=='progress' and v[0]>=1:job.stop.set()
            job=transfer.Download(src,wd,'恢复测试','work_1',1,0,emit)
            with cf.ThreadPoolExecutor(1) as pool:
                f=pool.submit(job.download)
                for n in range(100):
                    if job.count>=1 or f.done():break
                    time.sleep(.02)
                job.stop.set()
                try:f.result()
                except e.Paused:pass
            assert 0<job.count<6
            resumed=tasks.refresh(task)
            seen=hits[url+paths[0]]
            restored=transfer.Download(resumed,wd,'恢复测试','work_1',3,0,lambda *args:None)
            restored.download()
            assert hits[url+paths[0]]==seen and restored.output.exists()
            run('-xerror','-i',str(restored.output),'-f','null','-')
            print('PASS: no media keys in queue, restart, verified resume, full MP4 decode')
            obj[main]=b'#EXTM3U\n#EXT-X-KEY:METHOD=SAMPLE-AES,URI="drm"\n#EXTINF:2,\nx.ts\n#EXT-X-ENDLIST'
            try:get();raise AssertionError('DRM not rejected')
            except e.Issue as err:assert 'DRM' in str(err)
            assert hits[url+'drm']==0
            obj[main]='\n'.join(lines).encode()
            obj[url+'rot/b']=b'no-key'
            try:get();raise AssertionError('bad response')
            except e.Issue as err:assert '密钥' in str(err)
            assert '代理' in e.friendly(e.requests.exceptions.ProxyError('example'))
            print('PASS: protected streams rejected, invalid response, proxy diagnostics')
        def metadata(route,*args):
            if route=='/works/1':return {'title':'demo'}
            if route.endswith('/playback-manifest'):
                return {'episodes':work.episodes,'lines':[{'name':'DS','key':'dsdy','protocols':['custom']},
                 {'name':'GF','key':'co','protocols':['co']},
                 {'name':'restricted','key':'premium','protocols':['hls'],'entitlement_required':True}]}
            return {'line':{'key':'dsdy'},'episode_key':'1','url':main,'protocol':'hls'}
        with patch.object(e,'api',metadata):
            work=e.load(e.BASE+'/play/1')
            assert work.lines==[('dsdy','DS')] and e.media(work,work.episodes[0],'dsdy')[0]==main
        print('PASS: custom HLS discovery and exclusion of restricted lines')
if __name__=='__main__':test()

