"""Only use generated test media in a new, isolated directory."""
from pathlib import Path
import json,hashlib,subprocess,tempfile
from dataclasses import replace
from unittest.mock import patch
import tasks,cache_files as cache
import engine as en
from transfer import Download

def test():
    root=Path(tempfile.mkdtemp(dir=Path.cwd()))
    media=root/'media'
    media.mkdir()
    subprocess.run([str(en.FF),'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24',
      '-f','lavfi','-i','sine=frequency=300','-t','4','-c:v','libx264','-preset','ultrafast',
      '-g','48','-c:a','aac','-f','hls','-hls_time','2','-hls_list_size','0',str(media/'video.m3u8')],
      check=True,creationflags=en.FLAGS)
    clips=sorted(media.glob('*.ts'))
    assert len(clips)==2
    key='ee'*32
    def fixture(i):
        ident=f'{i}_1'
        directory=root/str(i)
        dest=directory/'.LumaParts'/cache.cache_key(ident,key)
        dest.mkdir(parents=True)
        t=tasks.Task(str(i),'示例',ident,'','1','abc','线路',key,str(directory),2,0,180,2,count=2)
        with (dest/'checks.jsonl').open('w',encoding='ascii') as f:
            for n,p in enumerate(clips):
                b=p.read_bytes()
                (dest/f'{n:06}.part').write_bytes(b)
                f.write(json.dumps([n,hashlib.sha256(b).hexdigest()])+'\n')
        src=tasks.local_source(t)
        assert src and src.offline
        return t,Download(src,directory,t.title,t.ident,2,0,lambda *v:None)
    t,j=fixture(1)
    (j.cache/'000001.writing').write_bytes(b'partial')
    (j.cache/'merge-000001aaaa22.tmp').write_bytes(b'unfinished')
    tmp=j.cache/'luma-1234abcd';tmp.mkdir()
    (tmp/'run0.ts').write_bytes(b'scratch')
    (tmp/'runs.txt').write_text('test')
    j.download()
    assert j.output.is_file() and j.done.is_set() and not j.cache.exists()
    subprocess.run([str(en.FF),'-v','error','-xerror','-i',str(j.output),'-f','null','-'],
                   check=True,creationflags=en.FLAGS)
    print('PASS: verified offline merge, removal of parts, journal, logs, interrupted writes and scratch')
    t,j=fixture(2)
    with patch('stitch.stitch',side_effect=en.Issue('test')):
        try:j.download()
        except en.Issue:pass
        else:raise AssertionError('expected merge failure')
    assert j.file(1).is_file() and (j.cache/'checks.jsonl').exists() and not j.output
    j.stop.set()
    try:j.download()
    except en.Paused:pass
    assert j.file(1).is_file() and j.file(0).is_file()
    print('PASS: failed and paused jobs keep resume data')
    t,j=fixture(3)
    j.viewers=1;j.download()
    assert j.output.exists() and j.file(0).exists()
    j.viewers=0;j.cleanup()
    assert not j.cache.exists() and j.output.exists()
    print('PASS: cleanup waits for last preview')
    t,j=fixture(4)
    j.viewers=1;j.download()
    t.output=str(j.output);t.state='done'
    tasks.finish_cleanups([t,replace(t,state='paused')])
    assert j.file(1).is_file()
    tasks.finish_cleanups([t])
    assert not j.cache.exists() and j.output.is_file()
    print('PASS: deferred cleanup on restart, skip active duplicate')
    t,j=fixture(5)
    unknown=j.cache/'keep.mp4';unknown.write_bytes(b'keep')
    foreign=j.cache.parent/'other';foreign.mkdir()
    (foreign/'checks.jsonl').write_text('keep')
    j.viewers=1;j.download()
    t.output=str(j.output);t.state='done'
    assert not cache.clear_completed(root,'../other',2,j.output)
    assert not cache.clear_completed(j.directory,j.cache.name,2,j.directory/'missing.mp4')
    assert not cache.clear_completed(j.directory,j.cache.name,2,unknown)
    cache.forget_marker(j.cache)
    tasks.finish_cleanups([t])
    assert j.file(1).exists()
    assert cache.mark_completed(j.directory,j.cache.name,2,j.output)
    # A transient Windows sharing violation on one object must not block the rest.
    old=Path.unlink;calls=[]
    def locked(p,*a,**kw):
        if p==j.file(0) and not calls:
            calls.append(p);raise PermissionError('busy')
        return old(p,*a,**kw)
    with patch.object(Path,'unlink',locked):tasks.finish_cleanups([t])
    assert calls and not j.file(0).exists() and not j.file(1).exists()
    assert unknown.read_bytes()==b'keep' and (foreign/'checks.jsonl').read_text()=='keep'
    print('PASS: missing output, unmarked cache, unrelated files, transient file lock')
if __name__=='__main__':test()

