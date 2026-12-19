"""Local fixtures for the 1.0 automatic selection and adaptive downloader."""
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
import tempfile,threading,time,tkinter as tk
from unittest.mock import patch
import engine as en
from Luma import Window
import tasks,transfer
from tuning import Budget,Flow,MAX_THREADS,START_THREADS

def example():
    variants=[
        en.Source('lo','A线路',(),'',['a','b'],[4,4],b'',720,1280,'h264',2.,12.),
        en.Source('hi','B线路',(),'',['a','b'],[4,4],b'',1080,1920,'h264',3.,4.),
        en.Source('sl','C线路',(),'',['a','b'],[4,4],b'',1080,1920,'hevc',4.,1.)]
    w=en.Work('1','测试',en.BASE+'/play/1',[dict(key='1',index=0,name='正片')],[(s.key,s.name) for s in variants])
    return w,variants

def ui():
    w,s=example()
    r=tk.Tk();r.withdraw()
    a=Window(r)
    r.geometry(f'{a.x(922)}x{a.x(701)}+6000+5000')
    r.deiconify();r.update()
    def controls(p):
        for item in p.winfo_children():
            yield item
            yield from controls(item)
    assert a.home_link['text']==en.BASE=='https://www.jianpian.tv'
    assert a.home_link.winfo_width()>=a.home_link.winfo_reqwidth()
    assert not any(c.winfo_class()=='TCombobox' for c in controls(a.settings))
    assert not any(hasattr(a,attr) for attr in ['mode','target','threads'])
    assert not a.pin.get()
    with patch('os.startfile') as launch:
        a.home_link.invoke()
        launch.assert_called_once_with('https://www.jianpian.tv/')
    a.work=w;a.picker.load(w);a.checked=0;a.scan=True
    for i in range(len(s)):a.tree.insert('','end',iid=str(i))
    for i in [0,2,1]:
        a.handle('line',(i,[s[i]],None))
        assert str(a.start['state'])=='disabled'
        a.begin()
        assert not a.qm.items
    a.handle('scanned',None)
    assert str(a.start['state'])=='normal' and a.tree.focus()=='1'
    assert a.choice()==(s[1],0) and s[1].name in a.plan['text']
    a.tree.focus('0');a.activate(None)
    assert a.pin.get() and a.choice()==(s[0],0)
    a.pinbutton.invoke()
    assert not a.pin.get() and a.choice()==(s[1],0) and a.tree.focus()=='1'
    with patch.object(a.qm,'schedule'):
        a.begin()
    t=next(iter(a.qm.items.values()))
    assert t.line=='hi' and t.height==1080 and t.workers==MAX_THREADS and not t.scale
    r.update_idletasks()
    assert a.home_link.winfo_width()>=a.home_link.winfo_reqwidth()
    r.destroy()
    print('PASS: link target, compact settings, pending scan, highlight, manual pin, single queue')

def multiple():
    w,s=example()
    w.episodes.append(dict(key='2',index=1,name='第二集'))
    q=tasks.Queue(lambda *_:None,None)
    with patch.object(q,'schedule'):
        added,_=q.add_many(w,[0,1],Path.cwd(),MAX_THREADS,0,0)
    def lookup(w,ep,line):
        candidate=next(x for x in s if x.key==line[0])
        if ep['index'] and candidate.key=='hi':raise en.Issue('无效片源')
        return [candidate]
    with patch.object(en,'inspect_line',side_effect=lookup):
        for task,best in zip(added,[s[1],s[2]]):
            assert tasks.resolve_episode(task,w,threading.Event())==(best,0)
    fixture=replace(s[0])
    expected=fixture.signature()
    with patch.object(en,'media',return_value=('fixture','')), \
         patch.object(en,'retry_read',side_effect=[ [fixture], b'a'*1000,b'b'*500 ]), \
         patch.object(en.time,'monotonic',side_effect=[1,2,8,10]), \
         patch.object(en.subprocess,'run',return_value=cf_result()):
        x=en.inspect_line(w,w.episodes[0],w.lines[0])[0]
        assert x.sample_time==3 and x.sample_bytes==1500 and abs(x.speed-.0005)<1e-8
        x.sample_hash=''
        assert x.signature()==expected
    print('PASS: independent episode choice, unavailable line, two reads exclude decode time, cache identity')

def cf_result():
    return en.subprocess.CompletedProcess([],0,stderr=b'Video: h264, yuv420p, 1280x720 ')

def feedback():
    def replay(samples):
        f=Flow();limit=START_THREADS;total=0
        yield f.observe(0,0,0,limit,MAX_THREADS)
        for i,size in enumerate(samples,1):
            total+=size
            limit=f.observe(6*i,10*i,total,limit,MAX_THREADS)
            yield limit
    assert list(replay([100,102]))==[4,5,4]
    assert list(replay([100,120,50,50]))==[4,5,5,5,4]
    path=list(replay([100,130,130,130,170,170,170,210,210,210,300,300,300]))
    assert max(path)==8 and path[-1]==8
    b=Budget()
    class Job:workers=MAX_THREADS
    jobs=[Job() for _ in range(6)]
    with ExitStack() as stack:
        for j in jobs:
            stack.enter_context(b.sharing(j))
            assert sum(t.ceiling for t in b.jobs)==MAX_THREADS
            assert all(t.ceiling>=1 for t in b.jobs)
        assert [t.ceiling for t in b.jobs]==[2,2,1,1,1,1]
    assert jobs[0].ceiling==MAX_THREADS and not b.jobs
    print('PASS: adaptive increase, plateau rollback, slowdown, shared budget for 1 to 6 jobs')

def transport():
    _,s=example()
    for reason,isolated in [('HTTP 408',True),('HTTP 429',False)]:
        events=[];calls=[]
        src=replace(s[0],parts=list(range(24)),times=[2]*24)
        def read(i,reader):
            calls.append(i)
            if i==0 and calls.count(0)==1:raise en.StageIssue('分片',reason,True)
            time.sleep(.005)
            return b'valid fixture'
        src.read=read
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            job=transfer.Download(src,directory,'fixture','1',8,0,lambda *args:events.append(args))
            job.merge=lambda:None
            with patch.object(transfer,'PART_DELAYS',(.2,)):
                job.download()
            assert job.count==24 and len(calls)==25 and ('threads',2) in events
            assert (calls.index(0,1)>4)==isolated,calls
    print('PASS: single timeout does not block other pieces, rate limit defers new work')

if __name__=='__main__':
    feedback();multiple();transport();ui()

