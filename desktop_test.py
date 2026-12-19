import time,sys,tempfile,tkinter as tk
from pathlib import Path
import tasks,engine as en
from Luma import Window,wake
r=tk.Tk();r.geometry('+6000+5000')
tmp=tempfile.TemporaryDirectory()
app=Window(r,tasks.Storage(Path(tmp.name)))
def wait(fn,n=12):
    t=time.monotonic()
    while not fn() and time.monotonic()-t<n:
        r.update();time.sleep(.04)
    assert fn()
try:
    wait(app.tray_ready.is_set)
    r.update()
    r.tk.call(r.protocol('WM_DELETE_WINDOW'))
    r.update();assert r.state()=='withdrawn'
    app.icon()
    wait(lambda:r.state()=='normal')
    app.hide();assert wake(True)
    wait(lambda:r.state()=='normal')
    print('tray, restore, reopen: PASS',flush=True)
    if '--offline' in sys.argv:
        app.icon.menu.items[1](app.icon)
        wait(lambda:app.leaving)
        print('tray exit: PASS',flush=True)
        sys.exit(0)
    app.q.set('黑寡妇');app.submit()
    wait(lambda:not app.scan,30)
    wait(lambda:len(app.posters)>=2,20)
    print('posters',len(app.posters),'of',len(app.results),flush=True)
    assert app.view_gallery and len(app.records)>1
    app.open_card(0);r.update()
    assert app.back_btn.winfo_manager()=='pack'
    app.back_btn.invoke();r.update()
    assert app.view_gallery and app.q.get()=='黑寡妇'
finally:
    app.quit()
    tmp.cleanup()
