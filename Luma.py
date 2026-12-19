import os, sys, ctypes, time, queue, threading, concurrent.futures as cf
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import engine as en
import tasks
from desktop import Desktop,wake
from gallery import Gallery
from panel import Panel
from episodes import EpisodePicker

BG='#f0f4f7';WHITE='#ffffff';INK='#122d3d';SUB='#506a7b';TEAL='#087e72';PALE='#e3f4f0';NAVY='#102d40';LINE='#dce6eb';MUTED='#9fb7c3'
class Window(Panel,Gallery,Desktop):
    def __init__(self,root,store=None):
        self.r=root
        root.title('映存   ·   Luma  1.0')
        self.z=min(root.winfo_fpixels('1i')/96,root.winfo_screenheight()/820,root.winfo_screenwidth()/1070)
        self.x=lambda n:round(n*self.z)
        x=self.x
        root.geometry(f'{x(1020)}x{x(760)}')
        root.minsize(x(922),x(701));root.configure(bg=BG)
        self.events=queue.Queue();self.work=None;self.sources={};self.busy=False
        self.closing=False;self.results={};self.scan=False;self.leaving=False
        self.resume_key=None
        self.dir=tk.StringVar(value=str(Path.home()/'Videos'/'映存'))
        self.q=tk.StringVar(); self.status=tk.StringVar(value='等待输入')
        self.font=lambda n=14,b=False:('Microsoft YaHei UI',-x(n),'bold' if b else 'normal')
        style=ttk.Style();style.theme_use('clam')
        root.option_add('*TCombobox*Listbox.font',self.font())
        style.configure('TCombobox',arrowsize=x(14),padding=x(6),fieldbackground=WHITE,foreground=INK,
                        bordercolor=LINE,lightcolor=WHITE,darkcolor=WHITE,arrowcolor=SUB)
        style.map('TCombobox',fieldbackground=[('readonly',WHITE)],selectbackground=[('readonly',WHITE)],selectforeground=[('readonly',INK)])
        style.configure('Treeview',font=self.font(13),foreground=INK,background=WHITE,fieldbackground=WHITE,
                        rowheight=x(30),borderwidth=0,relief='flat')
        style.configure('Treeview.Heading',font=self.font(12,True),foreground=SUB,background='#f3f7f9',padding=x(5),relief='flat')
        style.map('Treeview',background=[('selected',PALE)],foreground=[('selected',TEAL)])
        style.layout('Treeview',[('Treeview.treearea',{'sticky':'nswe'})])
        style.configure('Horizontal.TProgressbar',background='#39ccb3',troughcolor='#335163',borderwidth=0,thickness=x(7))
        header=tk.Frame(root,bg=NAVY);header.pack(fill='x')
        logo=tk.Canvas(header,width=x(32),height=x(32),bg=NAVY,highlightthickness=0)
        logo.pack(side='left',padx=(x(24),x(10)),pady=x(13))
        logo.create_oval(x(1),x(1),x(31),x(31),fill='#42d4b8',outline='')
        logo.create_polygon(x(12),x(8),x(24),x(16),x(12),x(24),fill=NAVY)
        self.label(header,'映存',21,WHITE,True).pack(side='left')
        self.label(header,'L U M A     /     视频下载',13,MUTED).pack(side='left',padx=x(15))
        self.switch=self.button(header,'下载队列',lambda:self.page_to(not self.showing),False)
        self.switch.pack(side='right',padx=x(24))
        self.home_link=tk.Button(header,text=en.BASE,font=(*self.font(13),'underline'),
            command=self.open_home,relief='flat',bd=0,highlightthickness=1,
            bg=NAVY,activebackground=NAVY,fg='#62e0c8',activeforeground=WHITE,
            cursor='hand2',highlightbackground=NAVY,highlightcolor=WHITE,takefocus=True)
        self.home_link.pack(side='right')
        self.home_link.bind('<Return>',lambda e:self.home_link.invoke())
        self.label(header,'荐片首页',13,MUTED).pack(side='right',padx=(0,x(6)))
        self.discover=tk.Frame(root,bg=BG);self.discover.pack(fill='both',expand=True)
        top=self.card(16);row=self.row(top)
        self.label(row,'片名或链接',14,INK,True).pack(side='left',padx=(0,x(14)))
        self.go=self.button(row,'搜索 / 解析',self.submit);self.go.pack(side='right')
        self.paste=self.button(row,'粘贴',self.clip,False);self.paste.pack(side='right',padx=x(9))
        self.entry=self.entrybox(row,self.q)
        self.entry.bind('<Return>',lambda e:self.submit())
        self.entry.focus_set()
        self.help_text=self.label(top,'输入片名搜索，或粘贴荐片播放页、公开 HTTPS M3U8 地址。点击海报查看线路，按 Alt + 左方向键返回。',12,SUB)
        self.help_text.pack(anchor='w',pady=(x(8),0))
        self.bottom=tk.Frame(self.discover,bg=NAVY,padx=x(25),pady=x(15));self.bottom.pack(side='bottom',fill='x')
        b=self.bottom
        bar=self.row(b)
        self.pct=self.label(bar,'0%',20,'#54e2c7',True);self.pct.pack(side='right')
        self.note=self.label(bar,'',14,WHITE,True);self.note.configure(textvariable=self.status,anchor='w')
        self.note.pack(fill='x',expand=True,side='left')
        self.progress=ttk.Progressbar(b,maximum=100)
        self.progress.pack(fill='x',pady=x(10))
        self.metrics=self.label(b,'下载可以在后台进行，添加后可继续搜索下一部影片。',13,MUTED)
        self.metrics.pack(anchor='w')
        settings=self.settings=self.card(0,True)
        row=self.row(settings)
        row.pack_configure(pady=(0,x(10)))
        self.plan=self.label(row,'',13,TEAL,True)
        self.pin=tk.BooleanVar()
        self.pinbutton=tk.Checkbutton(row,text='锁定选中线路',variable=self.pin,bg=WHITE,fg=INK,activebackground=WHITE,
                                      command=self.apply_pin,font=self.font(13),highlightthickness=0)
        self.pinbutton.pack(side='right')
        self.plan.pack(side='left',fill='x',expand=True)
        row=self.row(settings)
        self.label(row,'保存位置',14,INK,True).pack(side='left',padx=(0,x(14)))
        self.button(row,'打开目录',self.open_dir,False).pack(side='right')
        self.browse=self.button(row,'选择目录',self.choose_dir,False);self.browse.pack(side='right',padx=x(9))
        self.pathbox=self.entrybox(row,self.dir)
        row=self.row(settings);row.pack_configure(pady=(x(13),0))
        self.start=self.button(row,'加入下载队列',self.begin);self.start.pack(side='right')
        self.action_hint=self.label(row,'自动保存进度   ·   完成后输出 MP4',12,SUB)
        self.action_hint.pack(side='left')
        self.middle=self.card(0,False,True)
        head=self.row(self.middle)
        self.title=self.label(head,'播放线路',16,INK,True)
        self.refresh=self.button(head,'重新检测',self.rescan,False);self.refresh.pack(side='right')
        self.title.pack(side='left',expand=True,fill='x')
        box=self.lines_box=self.row(self.middle);box.pack_configure(expand=True,fill='both',pady=(x(10),0))
        self.picker=EpisodePicker(self,head)
        scroll=ttk.Scrollbar(box);scroll.pack(side='right',fill='y')
        self.tree=ttk.Treeview(box,show='headings',selectmode='browse',yscrollcommand=scroll.set,height=4)
        self.tree.pack(fill='both',expand=True);scroll.configure(command=self.tree.yview)
        self.tree.tag_configure('bad',foreground='#8a6b57')
        self.tree.tag_configure('ok',foreground=TEAL)
        self.tree.tag_configure('odd',background='#f8fafb')
        self.tree.bind('<Double-1>',self.activate);self.tree.bind('<Return>',self.activate)
        self.tree.bind('<<TreeviewSelect>>',self.tree_select)
        self.setup_desktop(store is not None)
        self.init_gallery(top,head)
        self.columns();self.update_choice()
        self.setup(store)
        root.after(100,self.poll);root.protocol('WM_DELETE_WINDOW',self.hide)
        root.bind('<Control-q>',lambda e:self.quit())
    def label(self,p,text,n=14,fg=INK,bold=False):
        return tk.Label(p,text=text,font=self.font(n,bold),fg=fg,bg=p['bg'],anchor='w',padx=0,pady=0)
    def button(self,p,title,fun,main=True):
        return tk.Button(p,text=title,command=fun,bg=TEAL if main else '#eaf1f4',fg=WHITE if main else INK,
            font=self.font(14,True),padx=self.x(15),pady=self.x(6),relief='flat',bd=0,disabledforeground='#a2b6ba',
            cursor='hand2',activebackground='#086e64' if main else '#daeaef',activeforeground=WHITE if main else INK)
    def combo(self,p,values,w):
        c=ttk.Combobox(p,state='readonly',font=self.font(13),width=w,values=values)
        c.current(0);return c
    def entrybox(self,p,var):
        box=tk.Frame(p,bg=WHITE,highlightbackground='#bdcdd6',highlightthickness=1)
        box.pack(side='left',fill='x',expand=True)
        e=tk.Entry(box,textvariable=var,font=self.font(14),bd=0,fg=INK,insertbackground=TEAL)
        e.pack(fill='x',padx=self.x(9),pady=self.x(7));return e
    def row(self,p):
        f=tk.Frame(p,bg=p['bg']);f.pack(fill='x');return f
    def card(self,top,bottom=False,expand=False):
        x=self.x
        c=tk.Frame(self.discover,bg=WHITE,padx=x(18),pady=x(14),highlightbackground=LINE,highlightthickness=1)
        c.pack(side='bottom' if bottom else 'top',fill='both' if expand else 'x',expand=expand,padx=x(20),pady=(x(top),x(12)))
        return c
    def columns(self):
        self.tree.delete(*self.tree.get_children())
        cols=[
            ('线路',87),('分辨率',116),('编码',70),('码率估算',102),('试读速度',105),('时长',92),('检测结果',249)]
        self.tree.configure(columns=[str(i) for i in range(len(cols))])
        for i,(t,w) in enumerate(cols):
            self.tree.heading(str(i),text=t,anchor='w');self.tree.column(str(i),width=self.x(w),anchor='w',minwidth=self.x(44))
    def controls(self):
        active=self.busy or (self.scan and self.work is None)
        for item in (self.go,self.paste,self.entry,self.browse,self.pathbox,self.pinbutton):
            item.configure(state='disabled' if active else 'normal')
        self.refresh.configure(state='normal' if self.work and not self.scan and not active else 'disabled')
        if self.picker.tiles:
            n=len(self.picker.selected())
            ready=n and (not self.pin.get() or self.selected())
            self.action_hint.configure(text='勾选要下载的剧集，加入队列后按集数顺序逐集检测。')
            self.start.configure(text=f'加入下载队列（{n} 集）' if n else '请先勾选剧集')
        else:
            waiting=self.scan and self.work and not self.pin.get()
            ready=self.selected() if self.pin.get() else (self.sources and not waiting)
            self.action_hint.configure(text='自动保存进度   ·   完成后输出 MP4')
            self.start.configure(text='正在比较线路' if waiting else '加入下载队列')
        self.start.configure(state='normal' if ready and not active else 'disabled')
    def clip(self):
        try:self.q.set(self.r.clipboard_get().strip())
        except tk.TclError:self.status.set('剪贴板中没有文本')
    def choose_dir(self):
        d=filedialog.askdirectory(title='保存 MP4 的文件夹')
        if d:self.dir.set(d)
    def path(self):
        p=Path(self.dir.get().strip())
        if not p.is_absolute():raise en.Issue('请选择完整的保存路径')
        return p
    def open_dir(self):
        try:
            p=self.path()
            if not p.is_dir():raise en.Issue('首次下载时会自动创建该文件夹')
            os.startfile(p)
        except Exception as e:self.status.set(en.friendly(e))
    def open_home(self):
        try:os.startfile(en.BASE+'/')
        except OSError:
            messagebox.showerror('打开荐片首页','无法启动默认浏览器，请检查 Windows 的默认浏览器设置。',parent=self.r)
    def tree_select(self,*_):
        if self.tree.focus() and self.tree.exists(self.tree.focus()):
            row=self.tree.item(self.tree.focus(),'values')
            if len(row)==7 and row[1]=='—':
                self.metrics.configure(text=str(row[0])+'    /    '+str(row[-1]))
            elif len(row)==7:
                self.metrics.configure(text=str(row[0])+'    /    '+str(row[-1])+'    ·    双击可锁定此线路')
        if self.pin.get():self.update_choice()
    def selected(self):
        return self.sources.get(self.tree.focus())
    def choice(self):
        if self.pin.get():
            if not self.selected():raise en.Issue('请先单击一条可用线路')
            return self.selected(),0
        return en.pick(list(self.sources.values()),0)
    def apply_pin(self):
        if not self.pin.get() and self.sources and not self.scan:
            best=self.choice()[0]
            key=next(i for i,s in self.sources.items() if s is best)
            self.tree.selection_set(key);self.tree.focus(key);self.tree.see(key)
        self.update_choice()
    def update_choice(self,*_):
        self.controls()
        if not self.sources:
            self.plan.configure(text='自动选择最高画质    ·    同分辨率优先选快线    ·    动态调整线程')
            return
        try:
            s,_=self.choice()
            prefix='已锁定' if self.pin.get() else '检测中' if self.scan else '自动最高画质'
            self.plan.configure(text=f'{prefix}    ·    {s.name}    {s.width} × {s.height}    {s.codec.upper()}    ·    动态调整线程')
        except en.Issue as e:self.plan.configure(text=str(e))
    def activate(self,event):
        if self.busy:return
        key=self.tree.focus()
        if key in self.sources:self.pin.set(True);self.update_choice()
    def post(self,k,v):
        token=getattr(self.context,'nav',None)
        if token is not None:self.events.put(('nav',(token,k,v)))
        else:self.events.put((k,v))
    def launch(self,fn):
        token=self.nav
        def run():
            self.context.nav=token
            try:fn()
            except en.Paused:self.post('paused',None)
            except Exception as e:self.post('error',en.friendly(e))
        threading.Thread(target=run,daemon=True).start()
    def reset(self):
        self.progress['value']=0;self.pct.configure(text='0%')
        self.metrics.configure(text='下载可以在后台进行，添加后可继续搜索下一部影片。')
    def submit(self,detail=None):
        if self.busy or (self.scan and not self.work):return
        q=detail or self.q.get().strip()
        if not q:self.status.set('先输入片名或播放链接');return
        self.nav+=1
        if not detail:
            self.saved_query=q;self.rev+=1;self.records=[];self.posters.clear();self.images.clear()
            self.grid.delete('all');self.positions={};self.results={}
        self.show_details(bool(detail))
        self.work=None;self.sources={};self.scan=True;self.pin.set(False)
        self.picker.load(None)
        self.columns();self.reset();self.update_choice()
        self.start.configure(text='加入下载队列')
        if q.lower().startswith(('https://','http://')):
            self.title.configure(text='正在读取影片');self.status.set('正在识别影片与可用线路…')
            self.launch(lambda:self.post('work',en.load(q)))
        else:
            self.title.configure(text='影片搜索');self.status.set('正在搜索荐片公开目录…')
            self.launch(lambda:self.post('results',en.search(q)))
    def rescan(self):
        if not self.work or self.busy:return
        self.nav+=1
        self.scan=True;self.pin.set(False);self.sources={}
        self.reset();self.columns();self.update_choice()
        work=self.work;ep=work.episodes[self.picker.index]
        if self.picker.tiles:
            title=work.title if len(work.title)<=16 else work.title[:15]+'…'
            self.title.configure(text=title+'    /    试读 '+self.picker.names[self.picker.index])
        else:self.title.configure(text=work.title[:30]+'   /   线路检测')
        self.status.set('正在试读片头和中段，比较各条线路的画质和速度。');self.checked=0
        for i,line in enumerate(work.lines):
            self.tree.insert('','end',iid=str(i),values=(line[1],'—','—','—','—','—','检测中…'))
        token=self.nav
        def scan():
            with cf.ThreadPoolExecutor(4) as ex:
                def examine(line):
                    if token!=self.nav or self.closing:return []
                    return en.inspect_line(work,ep,line)
                tasks={ex.submit(examine,line):i for i,line in enumerate(work.lines)}
                for task in cf.as_completed(tasks):
                    if token!=self.nav:
                        for pending in tasks:pending.cancel()
                        return
                    try:self.post('line',(tasks[task],task.result(),None))
                    except Exception as e:self.post('line',(tasks[task],[],en.friendly(e)))
            self.post('scanned',None)
        self.launch(scan)
    def handle(self,k,v):
        if k=='nav':
            if v[0]==self.nav:self.handle(v[1],v[2])
            return
        if k=='cover':self.display_cover(v)
        elif k=='show':self.restore_window()
        elif k=='exit':self.quit()
        elif k=='results':self.show_gallery(v)
        elif k=='work':
            self.work=v;self.picker.load(v)
            self.rescan()
        elif k=='line':
            i,items,err=v;key=str(i)
            self.checked+=1
            ratio=self.checked/len(self.work.lines)
            self.progress['value']=ratio*100;self.pct.configure(text=f'{ratio:.0%}')
            if err:self.tree.item(key,values=(self.work.lines[i][1],'—','—','—','—','—',err),tags=('bad',))
            for n,s in enumerate(items):
                rid=key if n==0 else f'{i}.{n}'
                if n:self.tree.insert('',self.tree.index(key)+n,iid=rid)
                self.sources[rid]=s
                verdict='试读通过 · AES-128' if s.ciphers else '试读通过 · HLS'
                self.tree.item(rid,values=(s.name,f'{s.width} × {s.height}',s.codec.upper(),f'{s.bitrate:.2f} Mb/s',f'{s.speed:.2f} MB/s',en.fmt(s.total),verdict),tags=('ok',))
            if self.sources:
                if self.tree.focus() not in self.sources and items:
                    self.tree.selection_set(key);self.tree.focus(key);self.tree.see(key)
                self.status.set(f'已有 {len(self.sources)} 个片源可用，正在比较其他线路。')
                self.update_choice()
        elif k=='scanned':
            self.scan=False
            if self.sources:
                keys=[i for i in self.tree.get_children() if i in self.sources]
                self.sources={i:self.sources[i] for i in keys}
                if self.tree.focus() not in keys:self.pin.set(False)
                self.status.set(f'{len(keys)} 个片源通过试读。默认选择最高画质，双击可锁定线路。')
            elif self.picker.tiles:self.status.set('试读集未找到可用线路。可改选其他集，或让队列分别检测所选各集。')
            else:self.status.set('当前版本没有通过试读的线路。可切换版本，单击任一行查看原因。')
            self.apply_pin()
        elif k=='error':
            self.scan=False;self.status.set(v);self.controls()
        elif k=='task':
            try:
                self.qm.event(*v)
                if v[1]=='complete':self.job_completed(v[0])
                if v[1]=='network':
                    t=self.qm.items[v[0]]
                    if self.qm.waiting(t) and t.failures==tasks.SUGGEST_AFTER and t.line!='direct':
                        self.qmessage.configure(text='「'+t.title[:30]+'」的原线路多次未恢复。可选中任务查看备用线路，或继续等待自动重试。')
            except OSError as exc:self.qmessage.configure(text='队列保存失败，请检查可用空间。'+en.friendly(exc))
            self.dirty_ui=True
    def poll(self):
        if self.wake and ctypes.windll.kernel32.WaitForSingleObject(ctypes.c_void_p(self.wake),0)==0:self.restore_window()
        try:
            while not self.leaving:self.handle(*self.events.get_nowait())
        except queue.Empty:pass
        if not self.closing and time.monotonic()>=self.next_tick:
            self.next_tick=time.monotonic()+.5
            if self.qm.tick():self.dirty_ui=True
        if self.dirty_ui and not self.leaving:self.redraw()
        if not self.leaving:self.r.after(100,self.poll)
if __name__=='__main__':
    try:ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:pass
    root=tk.Tk()
    try:root.iconbitmap(sys.executable if getattr(sys,'frozen',False) else str(Path(__file__).with_suffix('.ico')))
    except tk.TclError:pass
    if '--check' in sys.argv:root.withdraw()
    try:
        store=None if '--check' in sys.argv else tasks.Storage(Path(os.environ['LOCALAPPDATA'])/'Luma')
        app=Window(root,store)
    except Exception as exc:
        if '已经在运行' in str(exc) and wake(True):root.destroy();sys.exit(0)
        root.withdraw();messagebox.showerror('映存',en.friendly(exc));root.destroy();sys.exit(1)
    if '--check' in sys.argv:
        root.update_idletasks()
        assert en.FF.is_file()
        import subprocess
        subprocess.run([str(en.FF),'-version'],check=True,capture_output=True,creationflags=en.FLAGS)
        assert app.home_link.cget('text')==en.BASE and not hasattr(app,'threads')
        app.saved_query='搜索'
        app.show_gallery([('1','示例','2026','','','movie','')])
        from PIL import Image
        app.display_cover((app.rev,'0',Image.new('RGB',(60,90))))
        assert app.view_gallery and '0' in app.posters
        app.show_details(True)
        app.work=en.Work('1','示例','',[dict(key=str(i),index=i,name=str(i+1)) for i in range(28)],[])
        app.picker.load(app.work)
        app.picker.all_button.invoke()
        assert app.picker.selected()==list(range(28))
        app.picker.all_button.invoke()
        assert not app.picker.selected()
        app.page_to(True)
        app.category_buttons['done'].invoke()
        assert app.queue_kind=='done' and tuple(app.jobs['displaycolumns'])==tuple('abeh')
        app.category_buttons['active'].invoke()
        assert app.queue_kind=='active' and not app.current()
        assert app.jobs.heading('#0')['text']=='全选'
        app.toggle_visible()
        assert not app.marked()
        # Exercise the binary AES backend inside the Windows one-file package.
        import hls_vod
        from Crypto.Cipher import AES
        from Crypto.Util.Padding import pad
        crypto=hls_vod.Key('https://test.invalid/',None)
        crypto.read(lambda *a,**k:(bytes(16),None),'')
        encrypted=AES.new(bytes(16),AES.MODE_CBC,bytes(16)).encrypt(pad(b'Luma',16))
        assert crypto.decode(encrypted,0)==b'Luma'
        if '--online' in sys.argv:
            assert en.search('电影')
        if '--test-page' in sys.argv:
            try:
                work=en.load(sys.argv[sys.argv.index('--test-page')+1])
                sources=en.inspect_line(work,work.episodes[work.initial],work.lines[0])
                if not sources:sys.exit(3)
            except Exception:sys.exit(4)
        root.destroy()
    else:root.mainloop()

