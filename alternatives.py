"""Only an explicit user choice can replace the source of an episode."""
import concurrent.futures as cf
import queue,threading
import tkinter as tk
from tkinter import ttk,messagebox
import engine as en

def inspect_backups(t,stop,post):
    try:
        work=en.load(t.link)
        ep=next((e for e in work.episodes if str(e['key'])==t.episode),None)
        if not ep or f'{work.ident}_{t.episode}'!=t.ident:raise en.Issue('找不到原影片的这一集')
        lines=[l for l in work.lines if l[0] not in ('direct',t.line)]
        if not lines:raise en.Issue('这一集没有其他公开线路')
        def probe(line):
            if stop.is_set():return []
            return [s for s in en.inspect_line(work,ep,line) if s.key==line[0] and s.parts]
        with cf.ThreadPoolExecutor(max_workers=3) as pool:
            jobs={pool.submit(probe,line):line for line in lines}
            for f in cf.as_completed(jobs):
                if stop.is_set():
                    for other in jobs:other.cancel()
                    return
                try:
                    for src in f.result():post(('source',src))
                except Exception as exc:post(('problem',jobs[f][1]+' · '+en.friendly(exc)))
        post(('end',''))
    except Exception as exc:post(('end',en.friendly(exc)))

class Alternatives:
    def __init__(self,app,t):
        self.app=app;self.uid=t.uid;self.events=queue.Queue()
        self.stop=threading.Event();self.sources={};self.problems=[]
        self.previous={r['signature']:r for r in t.previous}
        x=app.x
        self.win=w=tk.Toplevel(app.r)
        w.title('备用线路 · 映存');w.transient(app.r)
        w.configure(bg='#ffffff',padx=x(20),pady=x(17))
        w.geometry(f'{x(720)}x{x(435)}+{max(0,app.r.winfo_rootx()+x(90))}+{max(0,app.r.winfo_rooty()+x(50))}')
        w.minsize(x(620),x(375))
        w.protocol('WM_DELETE_WINDOW',self.close)
        w.bind('<Escape>',lambda e:self.close())
        app.label(w,'备用线路    /    '+t.title,17,'#122d3d',True).pack(fill='x')
        app.label(w,f'当前为 {t.name}，已下载 {t.size/1e6:.1f} MB。换线会保留原有分片，取消后维持原任务。',13,'#506a7b').pack(fill='x',pady=x(9))
        actions=app.row(w);actions.pack_configure(side='bottom',pady=(x(12),0))
        self.choose=app.button(actions,'确认换线',self.apply)
        self.choose.pack(side='right');self.choose.configure(state='disabled')
        app.button(actions,'取消',self.close,False).pack(side='right',padx=x(8))
        self.note=app.label(w,'正在检测同一集的其他线路…',13,'#087e72',True)
        self.note.configure(wraplength=x(565),justify='left')
        self.note.pack(side='bottom',fill='x',pady=(x(10),0))
        box=app.row(w);box.pack_configure(fill='both',expand=True)
        sb=ttk.Scrollbar(box);sb.pack(side='right',fill='y')
        self.table=ttk.Treeview(box,show='headings',columns=tuple('abcde'),selectmode='browse',
                                yscrollcommand=sb.set,height=5)
        self.table.pack(fill='both',expand=True);sb.configure(command=self.table.yview)
        for col,name,width in zip('abcde',['线路','分辨率','编码','试读速度','下载方式'],[96,114,72,102,145]):
            self.table.heading(col,text=name,anchor='w')
            self.table.column(col,width=x(width),minwidth=x(50),anchor='w')
        self.table.bind('<<TreeviewSelect>>',self.select)
        app.qm.held.add(t.uid)
        app.redraw()
        w.grab_set()
        threading.Thread(target=inspect_backups,args=(t,self.stop,self.events.put),daemon=True).start()
        w.after(80,self.poll)
    def poll(self):
        if self.stop.is_set() or self.app.closing:return
        while True:
            try:k,v=self.events.get_nowait()
            except queue.Empty:break
            if k=='source':
                uid=str(len(self.sources));self.sources[uid]=v
                old=self.previous.get(v.signature())
                method=f'校验 {old["count"]} 个分片' if old and old['count'] else '从头下载'
                self.table.insert('','end',iid=uid,values=(v.name,f'{v.width} × {v.height}',v.codec.upper(),
                                    f'{v.speed:.2f} MB/s',method))
                if not self.table.selection():self.note.configure(text='请选择一条试读通过的线路。')
            elif k=='problem':self.problems.append(v)
            elif k=='end':
                if not self.sources:
                    self.note.configure(text=v or '未找到试读通过的其他线路。'+(self.problems[0] if self.problems else ''))
                return
        self.win.after(80,self.poll)
    def select(self,*_):
        rows=self.table.selection()
        if not rows:return
        src=self.sources[rows[0]]
        old=self.previous.get(src.signature())
        cached=bool(old and old['count'])
        self.note.configure(text='将核对该线路以前的分片，匹配后续传。' if cached else '该线路需要从头下载。原线路的分片会保留，不能与新线路混合。')
        self.choose.configure(state='normal',text='换线并校验' if cached else '换线并重新下载')
    def apply(self):
        rows=self.table.selection()
        if not rows:return
        src=self.sources[rows[0]]
        old=self.previous.get(src.signature())
        msg='切回后将检查已有分片。' if old and old['count'] else '这条线路将从头下载。'
        if not messagebox.askyesno('确认切换线路',f'切换到 {src.name}（{src.height}p）？\n{msg}原线路的缓存会保留。',
                                   parent=self.win,default='no'):return
        try:self.app.qm.switch_source(self.uid,src)
        except Exception as exc:self.note.configure(text=en.friendly(exc));return
        self.close()
        self.app.qmessage.configure(text='已切换到 '+src.name+'，原线路的分片已保留。')
    def close(self):
        if self.stop.is_set():return
        self.stop.set()
        self.app.qm.held.discard(self.uid)
        self.app.alternatives=None
        self.win.grab_release();self.win.destroy()
        self.app.qm.schedule();self.app.redraw()

