"""Navigation and filtering regression test using an isolated window and synthetic titles."""
import threading,time,tkinter as tk
from types import SimpleNamespace
from Luma import Window
import engine as en
from PIL import Image
def test():
    root=tk.Tk();root.geometry('+6000+5000');app=Window(root)
    errors=[]
    root.report_callback_exception=lambda *e:errors.append(e)
    def pump(n=.18):
        t=time.monotonic()+n
        while time.monotonic()<t:root.update();time.sleep(.01)
    records=[(str(i),'测试影片'+str(i),'2026','中国','','movie' if i%2 else 'anime','') for i in range(44)]
    en.search=lambda q:records
    en.load=lambda link:en.Work('1','影片',link,[dict(key='1',index=0,name='第一集')],[('demo','测试线路')])
    released=threading.Event()
    def probe(*_):
        released.wait(4);raise en.Issue('stale')
    en.inspect_line=probe
    try:
        pump();app.q.set('测试');app.submit();pump(.45)
        assert app.view_gallery and app.columns_count>=4
        app.display_cover((app.rev,'1',Image.new('RGB',(420,630),'red')))
        assert app.images[1].height()>=app.x(235)
        low,high=app.filter_items['电影']
        app.click_filter(SimpleNamespace(x=(low+high)//2,y=app.x(25)))
        assert len(app.positions)==22 and 0 not in app.positions
        app.grid.yview_scroll(9,'units');pump()
        before=app.grid.yview()[0];assert before>0
        app.open_card(11);pump(.25)
        assert app.scan and app.back_btn.winfo_ismapped() and app.work
        app.back_btn.invoke();released.set();pump(.4)
        assert app.view_gallery and not app.scan and app.q.get()=='测试'
        assert app.category=='电影' and app.grid.yview()[0]==before and app.highlight==11
        assert app.images[1].height()>=app.x(235)
        app.page_to(True);pump();app.page_to(False);pump()
        assert app.view_gallery and app.grid.yview()[0]==before
        root.geometry(f'{app.x(1390)}x{app.x(710)}+5000+5000');pump(.5)
        assert app.columns_count==6
        app.open_card(1);app.back_to_gallery();pump(.4)
        assert app.view_gallery and app.work is None and not errors,errors
        print('PASS: covers, 6 columns, filter, queue, scroll, cancel, delayed events')
    finally:released.set();app.quit()
if __name__=='__main__':test()

