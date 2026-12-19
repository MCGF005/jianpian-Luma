import sys,threading,ctypes,queue,io
from pathlib import Path
from urllib.parse import urljoin,quote
from PIL import Image,ImageOps,ImageTk,ImageDraw
from tkinter import ttk
import engine as en

def wake(existing=False):
    k=ctypes.windll.kernel32
    name='Local\\LumaV21Restore'
    if existing:
        k.OpenEventW.restype=ctypes.c_void_p
        h=k.OpenEventW(2,False,name)
        if h:
            k.SetEvent(ctypes.c_void_p(h));k.CloseHandle(ctypes.c_void_p(h));return True
        return False
    k.CreateEventW.restype=ctypes.c_void_p
    return k.CreateEventW(None,False,False,name)

class Desktop:
    def setup_desktop(self,enabled):
        self.icon=None;self.wake=None;self.tray_ready=threading.Event()
        if not enabled:return
        self.wake=wake()
        try:
            import pystray
            pic=Image.open(Path(__file__).with_name('Luma.ico')).convert('RGBA')
            self.icon=pystray.Icon('Luma22',pic,'映存 Luma · 双击显示窗口',
                pystray.Menu(pystray.MenuItem('显示映存',lambda:self.post('show',None),default=True),
                pystray.MenuItem('退出映存',lambda:self.post('exit',None))))
            def setup(icon):
                icon.visible=True
                self.tray_ready.set()
            threading.Thread(target=self.icon.run,args=(setup,),daemon=True).start()
        except Exception:self.icon=None
    def hide(self):
        if self.closing:return
        if self.tray_ready.is_set():
            self.last_zoom=self.r.state()=='zoomed'
            self.r.withdraw()
        elif self.icon and not getattr(self,'retried',False):
            self.retried=True;self.r.after(600,self.hide)
        else:self.r.iconify()
    def restore_window(self):
        if self.closing:return
        self.r.deiconify()
        if getattr(self,'last_zoom',False):self.r.state('zoomed')
        self.r.lift();self.r.focus_force()
    def stop_icon(self):
        if self.icon and self.tray_ready.is_set():
            try:self.icon.stop()
            except Exception:pass
        if self.wake:ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self.wake));self.wake=None
    def load_covers(self,rows):
        rev=self.rev
        jobs=queue.Queue()
        for i,row in enumerate(rows):
            if row[-1]:jobs.put((str(i),row[-1]))
        def worker():
            while rev==self.rev and not self.closing:
                try:key,url=jobs.get_nowait()
                except queue.Empty:break
                try:
                    picurl=urljoin(en.BASE,url)
                    if not picurl.startswith('https://'):continue
                    data=en.fetch(en.BASE+'/api/image?url='+quote(picurl,safe=''),cap=5000000)[0]
                    with Image.open(io.BytesIO(data),formats=['JPEG','PNG','WEBP','GIF']) as im:
                        if im.width*im.height>16000000:continue
                        pic=ImageOps.fit(im.convert('RGB'),self.cover_size,method=Image.Resampling.LANCZOS)
                    if rev==self.rev:self.post('cover',(rev,key,pic))
                except Exception:continue
        for i in range(min(4,jobs.qsize())):threading.Thread(target=worker,daemon=True).start()
