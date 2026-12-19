"""Offline batch regression. Use a private queue, generated video and an off-screen window."""
import ctypes,sys,threading,subprocess,tkinter as tk,time,tempfile
from pathlib import Path
from dataclasses import replace
import engine as en
import tasks
from Luma import Window

def episodes(n):
    return [dict(key=str(i+1),index=i,name=str(i+1)) for i in range(n)]

def pages():
    old=en.api
    all_eps=episodes(206)
    def api(path):
        page=int(path.split('page=')[1].split('&')[0]) if '?' in path else 1
        return dict(items=all_eps[(page-1)*100:page*100],page_size=100,page=page,total=len(all_eps))
    try:
        en.api=api
        assert en.episode_list('10',{'episodes_truncated':True})==all_eps
        en.api=lambda path:api('wrong')
        try:
            en.episode_list('10',{})
            raise AssertionError('incomplete catalog accepted')
        except en.Issue:pass
    finally:en.api=old

def test():
    pages()
    try:ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:pass
    state=Path(tempfile.mkdtemp(dir=Path.cwd()))
    out=state/'media'
    subprocess.run([str(en.FF),'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24',
        '-f','lavfi','-i','sine=frequency=300','-t','4','-c:v','libx264','-preset','ultrafast',
        '-g','48','-c:a','aac','-f','hls','-hls_time','2','-hls_list_size','0',str(state/'video.m3u8')],
        check=True,creationflags=en.FLAGS)
    fetched=set()
    def fake(url,ref,**kw):
        if ref:fetched.add(ref)
        return (state/url.split('/')[-1]).read_bytes(),url
    en.fetch=fake
    src=en.probe(en.playlist('https://test.invalid/video.m3u8','','fast','测试线路')[0])
    work=en.Work('445','剧集测试',en.BASE+'/play/445',episodes(28),[('fast','测试线路')],24)
    en.load=lambda url:work
    block=threading.Event()
    block.set()
    failures={'2'}
    seen=[]
    def inspect(w,ep,line):
        assert ep['index']==int(ep['key'])-1
        seen.append((ep['key'],line[0]))
        assert block.wait(10)
        if ep['key'] in failures:raise en.Issue('本集暂时不可用')
        return [replace(src,ref=ep['key'],key=line[0],sample_hash='sample-'+ep['key'])]
    en.inspect_line=inspect
    root=tk.Tk();root.geometry('+6000+5000')
    errors=[]
    root.report_callback_exception=lambda *e:errors.append(e)
    app=Window(root)
    m=app.qm
    store=tasks.Storage(state)
    m.store=store
    app.dir.set(str(out));app.limit.set('2');app.set_limit()
    def wait(test,timeout=45):
        end=time.monotonic()+timeout
        while not test():
            root.update()
            if errors:raise errors[0][1]
            if time.monotonic()>end:raise TimeoutError([(t.episode,t.state,t.error) for t in m.items.values()])
            assert len(m.active)<=m.limit
            time.sleep(.016)
        root.update()
    def settle():
        until=time.monotonic()+.15
        wait(lambda:time.monotonic()>=until)
    try:
        settle()
        header=app.switch.master
        assert '退出' not in [i.cget('text') for i in header.winfo_children() if isinstance(i,tk.Button)]
        app.show_details(True)
        p=app.picker
        long=replace(work,episodes=episodes(206),initial=205)
        app.work=long;p.load(long);settle()
        assert p.scroll.winfo_ismapped() and p.canvas.yview()[1]==1,p.canvas.yview()
        p.all_button.invoke()
        assert p.selected()==list(range(206))
        p.tiles[-1].invoke()
        assert len(p.selected())==205
        app.handle('work',work)
        wait(lambda:not app.scan);settle()
        assert not p.selected() and str(app.start['state'])=='disabled'
        assert len(p.tiles)==28 and p.tiles[0]['text']=='第01集' and p.tiles[-1]['text']=='第28集'
        assert p.canvas.yview()==(0.,1.),(p.cols,p.rows,p.canvas.yview())
        assert app.tree.bbox('0')[1]+app.tree.bbox('0')[3]<=app.tree.winfo_height()
        p.tiles[17].invoke();p.tiles[2].invoke();p.tiles[7].invoke()
        assert p.selected()==[2,7,17] and p.all_value.get()==-1
        wait(lambda:not app.scan)
        assert p.index==17 and app.choice()[0].ref=='18'
        p.all_button.invoke();assert len(p.selected())==28
        p.all_button.invoke();assert not p.selected()
        # A dry-run queue verifies noncontiguous selections, lock and atomic saving.
        class Broken:
            def save(self,*a):raise OSError('simulated disk error')
        isolated=tasks.Queue(lambda *a:None,None)
        isolated.closing=True
        isolated.store=Broken()
        try:
            isolated.add_many(work,[17,7,2],out,2,0,1080)
            raise AssertionError('failed save went unnoticed')
        except OSError:assert not isolated.items and not isolated.folder
        isolated.store=None
        added,skipped=isolated.add_many(work,[17,7,2,7],out,2,1,1080,src)
        assert [t.episode for t in added]==['3','8','18'] and not skipped
        assert all(t.line=='fast' for t in added)
        assert tasks.resolve_episode(added[0],work,threading.Event())[0].ref=='3'
        p.all_button.invoke()
        assert p.selected()==list(range(28))
        block.clear()
        app.start.invoke()
        assert app.showing and len(m.items)==28 and len(m.active)==2
        tabs=app.category_buttons
        assert app.queue_kind=='active' and len(app.jobs.get_children())==28
        assert tabs['active']['text'].endswith('28') and tabs['done']['text'].endswith('0')
        assert all('排队' not in app.jobs.set(uid,'c') for uid in m.items)
        tabs['done'].invoke()
        assert app.queue_kind=='done' and not app.jobs.get_children() and not app.current()
        tabs['active'].invoke()
        rows=list(m.items.values())
        assert [t.episode for t in rows]==[str(i+1) for i in range(28)]
        assert rows[17].signature and all(t.plan for t in rows if t!=rows[17])
        app.page_to(False);app.start.invoke()
        assert len(m.items)==28 and '已在队列' in app.qmessage.cget('text')
        app.select_job(rows[4].uid);app.op('toggle')
        assert rows[4].state=='paused'
        m.shutdown();block.set();wait(lambda:not m.active)
        assert b'445' not in (state/'queue-v2.bin').read_bytes()[:20]
        store.close()
        store=tasks.Storage(state)
        app.qm=m=tasks.Queue(app.post,store)
        rows=list(m.items.values())
        assert len(rows)==28 and m.limit==2 and rows[4].state=='paused'
        assert all(t.plan and t.plan['mode']==0 for t in rows if t!=rows[17])
        m.schedule()
        wait(lambda:not m.active)
        assert [t.episode for t in rows if t.state=='error']==['2'],[(t.episode,t.error) for t in rows if t.error]
        assert sum(t.state=='done' for t in rows)==26
        assert list(app.jobs.get_children())==[rows[1].uid,rows[4].uid]
        assert tabs['done']['text'].endswith('26') and tabs['active']['text'].endswith('2')
        app.select_job(rows[1].uid)
        tabs['done'].invoke();settle()
        assert len(app.jobs.get_children())==26 and all(m.items[i].state=='done' for i in app.jobs.get_children())
        assert app.jobs.set(app.current().uid,'h')==str(out) and not app.ops['pause'].winfo_ismapped()
        tabs['active'].invoke();settle()
        assert app.current().uid==rows[1].uid and app.ops['pause'].winfo_ismapped()
        assert app.ops['toggle'].cget('text')=='重试'
        failures.clear();app.op('resume')
        wait(lambda:not m.active)
        assert all(t.state=='done' and not t.plan and t.signature and Path(t.output).is_file() for t in rows)
        assert fetched=={str(i+1) for i in range(28)},fetched
        assert len(list(out.glob('*.mp4')))==28
        assert app.queue_kind=='done' and len(app.jobs.get_children())==28
        assert not list((out/'.LumaParts').rglob('*.part'))
        tabs['active'].invoke()
        assert not app.current() and not app.jobs.get_children()
        app.page_to(False);app.start.invoke()
        assert len(m.items)==28 and not m.active and app.queue_kind=='done'
        print('PASS: active and finished tabs, counts, automatic transfers, selection, original paths')
        assert all(t.state=='done' for t in store.read()[0].values())
        app.page_to(False)
        p.load(replace(work,episodes=episodes(1),initial=0));settle()
        assert not p.tiles and not p.frame.winfo_ismapped() and not p.tools.winfo_ismapped()
        assert not errors,errors
        print('PASS: 206 episodes, scroll, 28 visible, multi-select, select all, deselect, original single mode')
        print('PASS: 28 isolated MP4s, restart, pause, failed episode and retry, order, lock, save rollback, dedup')
    finally:
        block.set()
        app.quit()
        if not app.leaving:wait(lambda:app.leaving)
if __name__=='__main__':test()

