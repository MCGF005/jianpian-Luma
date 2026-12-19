import time,sys,tkinter as tk,ctypes
from Luma import Window
ctypes.windll.shcore.SetProcessDpiAwareness(1)
r=tk.Tk();r.geometry('+6000+5000')
a=Window(r)
def wait(t=70):
    deadline=time.time()+t
    while time.time()<deadline:
        r.update();time.sleep(.04)
        if not a.scan and not a.busy:r.update();return
    raise RuntimeError('timeout')
def screen():
    print('size',a.z,r.winfo_width(),r.winfo_height(),'table',a.tree.winfo_width(),a.tree.winfo_height(),flush=True)
    for item in [a.home_link,a.pinbutton,a.start,a.plan,a.note,a.title,a.go,a.browse]:
        print(item.winfo_class(),item.winfo_reqwidth(),item.winfo_width(),item.winfo_x(),item.winfo_y())
    print(a.status.get(),a.plan['text'],flush=True)
r.update();screen()
a.q.set('黑寡妇');a.submit();wait();print('search',len(a.results),flush=True)
id=next((i for i,x in a.results.items() if x=='19338'),None)
if id is None:
    a.q.set('https://www.jianpian.tv/play/19338?line=changzhangm3u8');a.submit()
else:
    a.open_card(int(id))
wait();screen()
print([a.tree.item(i,'values') for i in a.tree.get_children()],flush=True)
assert a.sources
assert a.choice()[0].height==max(src.height for src in a.sources.values())
print(a.plan['text'],flush=True)
r.destroy()
