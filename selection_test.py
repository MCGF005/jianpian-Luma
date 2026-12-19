"""Exercise the real Tk checkboxes, sort order and batch actions with no live queue."""
import time,tkinter as tk,ctypes
from unittest.mock import patch
import tasks, engine as en
from Luma import Window
def test():
    try:ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:pass
    r=tk.Tk();r.geometry('+6000+5000')
    a=Window(r);j=a.jobs;m=a.qm
    errors=[]
    r.report_callback_exception=lambda *e:errors.append(e)
    def pump(sec=.07):
        until=time.monotonic()+sec
        while time.monotonic()<until:r.update();time.sleep(.01)
        if errors:raise errors[0][1]
    def click(x,y):
        j.event_generate('<ButtonPress-1>',x=x,y=y)
        j.event_generate('<ButtonRelease-1>',x=x,y=y)
        pump()
    def row(uid):
        j.see(uid);pump()
        x,y,w,h=j.bbox(uid,'#0')
        hit=next(k for k in range(x,x+w) if j.identify_element(k,y+h//2)=='image')
        click(hit+3,y+h//2)
    def header():click(a.checkwidth//2,12)
    try:
        for i in range(40):
            done=i>=3
            t=tasks.Task(str(i),'测试片 · 第%02d集'%(i+1),'701_'+str(i+1),'https://test.invalid/',str(i+1),
               'old','原线路','ab','D:\\sample',8,0,1080,100,100 if done else 41,128000000,
               state='done' if done else 'paused',output='sample.mp4' if done else '')
            m.items[t.uid]=t
        a.page_to(True);pump()
        assert not a.marked()
        row('1');row('2')
        assert a.marked()=={'1','2'} and a.ops['resume']['text']=='继续所选'
        assert j.heading('#0')['image'][0]==str(a.picker.icons['tristateimage'])
        with patch.object(m,'schedule'):
            a.ops['resume'].invoke();pump()
            assert m.items['0'].state=='paused' and m.items['1'].state==m.items['2'].state=='queued'
            a.ops['pause'].invoke();pump()
            assert m.items['1'].state==m.items['2'].state=='paused'
        a.category_buttons['done'].invoke();pump()
        assert not a.marked()
        row('3');row('39')
        assert a.marked()=={'3','39'}
        header();assert len(a.marked())==37
        header();assert not a.marked()
        row('6')
        a.category_buttons['active'].invoke();pump()
        assert a.marked()=={'1','2'}
        header();assert len(a.marked())==3
        header();assert not a.marked()
        row('1');row('2')
        a.handle('task',('1','complete','finished.mp4'));pump(.18)
        assert a.marked()=={'2'}
        a.category_buttons['done'].invoke();pump()
        assert a.marked()=={'6'} and j.exists('1')
        row('7')
        with patch('panel.messagebox.askyesno',return_value=False):
            a.ops['forget'].invoke();assert a.marked()=={'6','7'} and len(m.items)==40
        with patch('panel.messagebox.askyesno',return_value=True):
            a.ops['forget'].invoke();pump()
        assert not a.marked() and len(m.items)==38 and '6' not in m.items and '7' not in m.items
        print('PASS: both headers, per-row checks, separate tab selections, off-screen rows, selected pause/resume, confirmation, completion')
        a.category_buttons['active'].invoke()
        header();header();assert not a.marked()
        for w,h in [(922,701),(1020,760),(1280,820)]:
            r.geometry(f'{a.x(w)}x{a.x(h)}+6000+5000');pump()
            assert sum(j.column(k,'width') for k in j['displaycolumns'])+a.checkwidth==j.winfo_width()
            for btn in a.ops.values():assert btn.winfo_width()>=btn.winfo_reqwidth()
        t=m.items['0'];a.select_job('0')
        t.state='queued';t.failures=3;t.retry_at=time.time()+100;t.limited=2;t.error='连接超时'
        a.redraw();pump()
        assert a.netbar.winfo_ismapped() and a.backup.winfo_ismapped() and '备用' in a.network_note['text']
        assert a.network_note.winfo_width()>=a.network_note.winfo_reqwidth()
        work=en.Work('701','示例',t.link,[dict(key='1',index=0)],[('old','原线路'),('new','备用')])
        src=en.Source('new','备用',(),'',['a','b'],[1,1],b'',720,1280,'h264')
        with patch.object(en,'load',return_value=work),patch.object(en,'inspect_line',return_value=[src]):
            a.backup.invoke();pump(.25)
            alt=a.alternatives
            assert '0' in m.held and len(alt.sources)==1
            alt.table.selection_set('0');pump()
            assert str(alt.choose['state'])=='normal'
            with patch('alternatives.messagebox.askyesno',return_value=False):
                alt.choose.invoke();assert t.line=='old' and t.count==41
            alt.close();pump()
            assert not m.held and t.line=='old' and m.waiting(t)
        print('PASS: widths, countdown and fallback prompt, cancel without replacing task')
    finally:a.quit()
if __name__=='__main__':test()

