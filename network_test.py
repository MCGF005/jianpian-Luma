"""Deterministic offline tests for transport recovery, downshifting and source changes."""
from pathlib import Path
import queue,sys,json,time,tempfile,hashlib,threading,subprocess
from unittest.mock import patch
from dataclasses import replace
import engine as en
import tasks,transfer,cache_files
from alternatives import inspect_backups

def test():
    wd=Path(tempfile.mkdtemp(dir=Path.cwd()))
    now=[1000.]
    events=queue.Queue()
    def post(kind,event):
        assert kind=='task'
        events.put(event)
    def manager(store=None):
        return tasks.Queue(post,store,lambda:now[0])
    def pump(m):
        deadline=time.monotonic()+30
        while m.active:
            assert time.monotonic()<deadline
            ev=events.get(timeout=10)
            m.event(*ev)
        assert events.empty()
    def timeout(*_):raise en.requests.ReadTimeout()
    def transient(*_):raise en.StageIssue('分片','连接超时',True)
    work=en.Work('705','测试',en.BASE+'/play/705',[dict(key='1',name='1',index=0)],[('primary','原线路'),('other','备用')])
    with patch.object(en,'media',return_value=('https://fixture.invalid','')),patch.object(en,'playlist',side_effect=timeout),patch.object(en.time,'sleep',return_value=None):
        try:en.inspect_line(work,work.episodes[0],work.lines[0])
        except en.Issue as e:assert en.temporary(e) and str(e)=='清单 · 连接超时'
        else:raise AssertionError()
    assert en.temporary(en.Issue('HTTP 429')) and not en.temporary(en.Issue('403 拒绝访问'))
    assert not en.temporary(en.requests.exceptions.SSLError())
    print('PASS: transport errors survive nested probes, access and certificate errors excluded')
    media=wd/'input';media.mkdir()
    subprocess.run([str(en.FF),'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24',
        '-f','lavfi','-i','sine=frequency=300','-t','10','-c:v','libx264','-preset','ultrafast',
        '-g','48','-c:a','aac','-f','hls','-hls_time','2','-hls_list_size','0',str(media/'video.m3u8')],
        check=True,creationflags=en.FLAGS)
    def fake(url,ref,**kw):return (media/url.split('/')[-1]).read_bytes(),url
    en.fetch=fake
    src=en.probe(en.playlist('https://test.invalid/video.m3u8','','primary','原线路')[0])
    other=replace(src,key='other',name='备用')
    n=len(src.parts)
    assert n==5
    en.load=lambda link:work
    def normal(w,ep,line):
        assert ep['key']=='1'
        return [src if line[0]=='primary' else other]
    en.inspect_line=normal
    orphan=tasks.Task('old','外部测试','705_1',work.link,'1',src.key,src.name,src.signature(),str(wd/'old'),8,0,180,n,
                       count=1,state='error',error='分片 · 连接超时')
    store=tasks.Storage(wd/'state')
    store.save({t.uid:t for t in (orphan,replace(orphan,uid='manual',state='paused'),
               replace(orphan,uid='full',count=n),replace(orphan,uid='permanent',error='分片 · 403 拒绝访问'))},2,'')
    m=manager(store);t=m.items['old']
    assert t.failures==1 and t.concurrency==4 and m.waiting(t)
    assert [m.items[x].state for x in ('manual','full','permanent')]==['paused','error','error']
    en.inspect_line=transient
    for failures,delay in [(2,60),(3,120),(4,300),(5,300)]:
        now[0]=t.retry_at
        m.tick();pump(m)
        assert t.failures==failures and m.seconds(t)==delay and t.count==1
        assert t.concurrency in (2,1)
    expected=t.retry_at;store.close()
    store=tasks.Storage(wd/'state')
    m=manager(store);t=m.items['old']
    assert t.retry_at==expected and t.concurrency==1
    m.change([t.uid],False)
    now[0]+=1000;m.tick()
    assert not m.active and t.state=='paused'
    en.inspect_line=lambda w,ep,line:[replace(src,sample_hash='changed')]
    m.change([t.uid],True);pump(m)
    assert t.state=='error' and '片源已变化' in t.error and not t.retry_at
    store.close()
    print('PASS: legacy migration, serialized checks, 60/120/300 s backoff, restart, pause and mismatched source')

    store=tasks.Storage(wd/'run')
    m=manager(store);m.limit=1
    attempts=[]
    def broken(url,ref):
        if url.endswith('video4.ts'):
            attempts.append(url);raise en.requests.ReadTimeout()
        return en.segment(url,ref)
    en.inspect_line=normal
    transfer.PART_DELAYS=(.03,.04,.05)
    transfer.segment=broken
    t,added=m.add(work,work.episodes[0],src,wd/'new','自动续传',8,0)
    pump(m)
    assert len(attempts)==4 and m.waiting(t) and t.failures==1 and m.seconds(t)==30
    assert 0<t.concurrency<8 and t.count==4,(t.concurrency,t.count)
    cache=Path(t.directory)/'.LumaParts'/cache_files.cache_key(t.ident,t.signature)
    assert len(list(cache.glob('*.part')))==4 and not m.active
    m.tick();assert not m.active
    downloaded=[]
    def good(url,ref):
        downloaded.append(url.split('/')[-1])
        return en.segment(url,ref)
    transfer.segment=good
    # A waiting job releases the only slot.
    newer=replace(work,ident='706')
    second,_=m.add(newer,work.episodes[0],src,wd/'new','另一项',2,0)
    pump(m)
    assert second.state=='done' and m.waiting(t)
    downloaded.clear()
    now[0]+=30;m.tick();pump(m)
    assert downloaded==['video4.ts'] and t.state=='done' and t.count==n and Path(t.output).is_file()
    assert not cache.exists() and not t.failures and not t.limited
    print('PASS: four attempts, adaptive concurrency, released slot, 30 s retry, only missing part requested')

    t=replace(orphan,uid='alternate',directory=str(wd/'switch'),state='paused')
    original=Path(t.directory)/'.LumaParts'/cache_files.cache_key(t.ident,t.signature)
    original.mkdir(parents=True)
    piece=original/'000000.part'
    first=(media/'video0.ts').read_bytes()
    piece.write_bytes(first)
    (original/'checks.jsonl').write_text(json.dumps([0,hashlib.sha256(first).hexdigest()])+'\n')
    t.size=len(first)
    m.items[t.uid]=t
    seen=[]
    inspect_backups(t,threading.Event(),seen.append)
    assert seen[0]==('source',other) and seen[-1][0]=='end'
    assert t.line=='primary' and t.state=='paused' and not m.active
    m.held.add(t.uid)
    en.inspect_line=transient
    transfer.segment=broken
    m.switch_source(t.uid,other);pump(m)
    assert t.line=='other' and m.waiting(t) and piece.read_bytes()==first
    assert t.previous[0]['count']==1
    store.close()
    store=tasks.Storage(wd/'run');m=manager(store);t=m.items[t.uid]
    assert t.previous[0]['signature']==src.signature()
    m.held.add(t.uid)
    transfer.segment=good;downloaded.clear()
    en.inspect_line=normal
    m.switch_source(t.uid,src);pump(m)
    assert t.state=='done' and 'video0.ts' not in downloaded
    assert len(downloaded)==4 and Path(t.output).is_file()
    store.close()
    print('PASS: no silent replacement, alternate cache isolation, switch back after restart, original cache reused')
if __name__=='__main__':test()

