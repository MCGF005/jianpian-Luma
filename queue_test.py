"""Process-level GUI integration test. Uses only locally generated media."""
import time,sys,threading,subprocess,os,tkinter as tk
from pathlib import Path
from Luma import Window
import engine as en, tasks, transfer
wd=Path(sys.argv[1]).resolve()
state=Path(sys.argv[2]).resolve();state.mkdir(parents=True,exist_ok=True)
if len(sys.argv)==3:
    for mode in ['first','second','third']:
        subprocess.run([sys.executable,'-X','utf8',__file__,str(wd),str(state),mode],check=True,timeout=60)
    print('ALL PASSED')
    sys.exit()
phase=sys.argv[3]
def fake(url,ref,**kw):return (wd/url.split('/')[-1]).read_bytes(),url
en.fetch=fake
def fixture(i):
    meta=en.Work(str(i),'任务'+str(i),en.BASE+'/play/'+str(i),[{'key':'1','index':0,'name':'电影'}],[('cz','CZ')])
    src=en.probe(en.playlist('https://example.com/video.m3u8',str(i),'cz','CZ')[0])
    return meta,src
allmedia={str(i):fixture(i) for i in range(5)}
en.load=lambda url:allmedia[url.split('/')[-1]][0]
en.inspect_line=lambda w,ep,line:[allmedia[w.ident][1]]
calls=[]
def slow(url,ref):
    calls.append((ref,url.split('/')[-1]))
    time.sleep(.25+.1*int(url.split('video')[-1].split('.')[0]) if phase=='first' else .1)
    return en.segment(url,ref)
transfer.segment=slow
root=tk.Tk();root.withdraw()
store=tasks.Storage(state)
app=Window(root,store)
m=app.qm
def wait(pred):
    deadline=time.time()+30
    while not pred():
        if time.time()>deadline:raise TimeoutError([(t.title,t.state,t.error) for t in m.items.values()])
        root.update();time.sleep(.015)
        assert len(m.active)<=m.limit
def exit_window():
    app.quit()
    wait(lambda:app.leaving)
    assert not m.active
if phase=='first':
    app.limit.set('2');app.set_limit()
    for i,(work,src) in enumerate(allmedia.values()):
        app.work=work;app.picker.load(work);app.sources={'one':src}
        app.dir.set(str(state/'media'))
        app.begin()
        assert len(m.items)==i+1
        if i==4:app.op('toggle')
        app.page_to(False)
    app.page_to(True)
    assert len(m.active)==2
    wait(lambda:all(t.count>=2 for t in list(m.items.values())[:2]))
    exit_window()
    print('first exit',[(t.count,t.state) for t in m.items.values()],flush=True)
    assert all(0<t.count<8 for t in list(m.items.values())[:2])
    assert b'jianpian.tv' not in (state/'queue-v2.bin').read_bytes()
elif phase=='second':
    assert len(m.active)==2 and m.limit==2
    rows=list(m.items.values())
    assert rows[-1].state=='paused'
    original=[t.count for t in rows[:2]]
    wait(lambda:all(t.state=='done' for t in rows[:4]))
    assert not any(a in ('0','1') and b=='video0.ts' for a,b in calls),calls
    assert len(calls)==32-sum(original),(original,calls)
    assert rows[-1].state=='paused'
    app.select_job(rows[-1].uid);app.op('toggle')
    wait(lambda:rows[-1].state=='done')
    assert len(list((state/'media').glob('*.mp4')))==5
    print('resumed without re-fetch',original,'all done',len(rows),flush=True)
    exit_window()
else:
    assert len(m.items)==5 and not m.active and not calls
    assert all(t.state=='done' and Path(t.output).exists() for t in m.items.values())
    print('no duplicates after restart');exit_window()

