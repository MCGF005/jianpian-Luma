import os,time
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox
import engine as en
import tasks
from tuning import MAX_THREADS
from alternatives import Alternatives
WHITE='#ffffff';INK='#122d3d';SUB='#506a7b';TEAL='#087e72';NAVY='#102d40';MUTED='#9fb7c3';LINE='#dce6eb'
class Panel:
    def setup(self,store):
        self.qm=tasks.Queue(self.post,store)
        if self.qm.folder:self.dir.set(self.qm.folder)
        self.qpage=tk.Frame(self.r,bg='#f0f4f7')
        self.showing=False;self.dirty_ui=False
        x=self.x
        wrap=tk.Frame(self.qpage,bg=WHITE,padx=x(18),pady=x(16),highlightbackground=LINE,highlightthickness=1)
        wrap.pack(fill='both',expand=True,padx=x(20),pady=x(15))
        row=self.row(wrap)
        self.label(row,'下载队列',19,INK,True).pack(side='left')
        self.button(row,'＋ 添加影片',lambda:self.page_to(False)).pack(side='right')
        self.limit=self.combo(row,list('123456'),3)
        self.limit.set(str(self.qm.limit));self.limit.pack(side='right',padx=(x(10),x(18)))
        self.limit.bind('<<ComboboxSelected>>',self.set_limit)
        self.label(row,'同时下载部数',13,SUB).pack(side='right')
        tabs=self.row(wrap);tabs.pack_configure(pady=x(11))
        self.category_buttons={};self.last_selection={}
        self.checks={'active':set(),'done':set()}
        self.alternatives=None;self.next_tick=0
        self.queue_kind='done' if self.qm.items and all(t.state=='done' for t in self.qm.items.values()) else 'active'
        self.rendered_kind=None
        for kind in ('active','done'):
            b=self.button(tabs,'',lambda k=kind:self.show_queue_kind(k),False)
            b.configure(pady=x(4),padx=x(14),takefocus=True)
            b.pack(side='left',padx=(0,x(7)))
            self.category_buttons[kind]=b
        self.picked=self.label(tabs,'',13,TEAL,True)
        self.picked.pack(side='left',padx=x(8))
        self.summary=self.label(tabs,'',13,SUB)
        self.summary.pack(side='right')
        box=self.row(wrap);box.pack_configure(fill='both',expand=True)
        scroll=ttk.Scrollbar(box);scroll.pack(side='right',fill='y')
        style=ttk.Style()
        style.layout('Queue.Treeview.Item',[('Treeitem.padding',dict(sticky='nswe',
                     children=[('Treeitem.image',dict(sticky=''))]))])
        style.configure('Queue.Treeview',indent=0)
        self.jobs=ttk.Treeview(box,style='Queue.Treeview',show='tree headings',columns=tuple('abcdefgh'),displaycolumns=tuple('abcdefg'),
                   selectmode='browse',yscrollcommand=scroll.set,height=5)
        self.jobs.pack(fill='both',expand=True);scroll.configure(command=self.jobs.yview)
        self.checkwidth=x(64)
        self.jobs.column('#0',width=self.checkwidth,minwidth=self.checkwidth,stretch=False,anchor='center')
        self.jobs.heading('#0',text='全选',anchor='w')
        self.jobs.bind('<Button-1>',self.click_check)
        self.jobs.bind('<space>',self.keyboard_check)
        self.jobs.bind('<Control-a>',self.check_all)
        for col,name in zip('abcdefgh',['片名 / 集数','清晰度','状态','进度','已下载','速度','剩余时间','保存位置']):
            self.jobs.heading(col,text=name,anchor='w')
            self.jobs.column(col,width=x(115),minwidth=x(45),stretch=False,anchor='w')
        self.jobs.bind('<Configure>',self.fit_queue_columns)
        self.jobs.tag_configure('error',foreground='#ae472a')
        self.jobs.tag_configure('done',foreground=TEAL)
        self.jobs.tag_configure('paused',foreground=SUB)
        self.jobs.tag_configure('retry',foreground='#996411')
        self.jobs.bind('<<TreeviewSelect>>',lambda e:self.detail())
        self.jobs.bind('<Double-1>',self.double_job)
        self.netbar=tk.Frame(wrap,bg='#fff5e5',padx=x(10),pady=x(6))
        self.backup=self.button(self.netbar,'备用线路',self.choose_alternative)
        self.retry_now=self.button(self.netbar,'立即重试',lambda:self.op('retry'),False)
        self.network_note=self.label(self.netbar,'',13,'#80500d',True)
        self.network_note.pack(side='left',expand=True,fill='x')
        self.info=self.label(wrap,'',13,INK);self.info.configure(wraplength=x(840),justify='left')
        self.info.pack(fill='x',pady=(x(12),x(4)))
        self.location=self.label(wrap,'',12,SUB);self.location.pack(fill='x',pady=(0,x(13)))
        row=self.row(wrap);self.ops={}
        for key,label in [('toggle','暂停'),('play','边下边播'),('open','打开目录'),('forget','移出队列'),('resume','全部继续'),('pause','全部暂停')]:
            button=self.button(row,label,lambda k=key:self.op(k),key=='toggle')
            button.pack(side='right' if key in ('resume','pause') else 'left',padx=(0,x(7)))
            self.ops[key]=button
        footer=tk.Frame(self.qpage,bg=NAVY,padx=x(24),pady=x(16));footer.pack(fill='x')
        self.qmessage=self.label(footer,'',14,WHITE,True);self.qmessage.pack(fill='x')
        self.label(footer,'点 × 隐藏到托盘，下载继续。双击托盘图标恢复窗口，右键选择「退出映存」保存队列并退出。',13,MUTED).pack(anchor='w',pady=(x(6),0))
        self.qm.schedule()
        self.redraw()
        if self.qm.items:self.page_to(True)
    def page_to(self,toqueue):
        self.showing=toqueue
        (self.discover if toqueue else self.qpage).pack_forget()
        (self.qpage if toqueue else self.discover).pack(fill='both',expand=True)
        if not toqueue:
            self.entry.focus_set();self.entry.selection_range(0,'end')
        self.redraw()
    def set_limit(self,*_):
        self.qm.limit=int(self.limit.get())
        self.qm.save();self.qm.schedule();self.redraw()
        self.qmessage.configure(text='已设置同时下载 '+str(self.qm.limit)+' 部。降低上限后，进行中的任务会先完成。')
    def current(self):
        sel=self.jobs.selection()
        return self.qm.items.get(sel[0]) if sel else None
    def marked(self):
        return self.checks[self.queue_kind]
    def check_image(self,uid):
        return self.picker.icons['selectimage' if uid in self.marked() else 'image']
    def render_marks(self):
        count=len(self.marked());total=len(self.jobs.get_children())
        icon='image' if not count else 'selectimage' if count==total else 'tristateimage'
        self.jobs.heading('#0',image=self.picker.icons[icon])
        self.picked.configure(text=f'已选 {count} / {total} 项' if count else '')
    def toggle_one(self,uid):
        if not uid or not self.jobs.exists(uid):return
        self.marked().symmetric_difference_update([uid])
        self.jobs.item(uid,image=self.check_image(uid))
        self.jobs.focus_set();self.jobs.focus(uid);self.jobs.selection_set(uid)
        self.render_marks();self.detail()
    def click_check(self,event):
        if self.jobs.identify_column(event.x)!='#0':return
        region=self.jobs.identify_region(event.x,event.y)
        if region=='heading':
            self.jobs.focus_set()
            self.toggle_visible()
            return 'break'
        if region in ('tree','cell'):
            self.toggle_one(self.jobs.identify_row(event.y))
            return 'break'
    def double_job(self,event):
        if self.jobs.identify_column(event.x)=='#0':return self.click_check(event)
        if self.jobs.identify_row(event.y):self.op('play')
        return 'break'
    def keyboard_check(self,event):
        self.toggle_one(self.jobs.focus())
        return 'break'
    def check_all(self,event):
        self.toggle_visible(True)
        return 'break'
    def toggle_visible(self,force=False):
        ids=self.jobs.get_children()
        marked=self.marked()
        if force or len(marked)!=len(ids):marked.update(ids)
        else:marked.clear()
        for uid in ids:self.jobs.item(uid,image=self.check_image(uid))
        self.render_marks();self.detail()
    def choose_alternative(self):
        t=self.current()
        if self.alternatives or not t or t.uid in self.qm.active or t.state=='done':return
        self.alternatives=Alternatives(self,t)
    def network_status(self,t):
        m=self.qm
        if not t or t.state=='done' or t.uid in m.active or t.uid in m.held or not (
                m.waiting(t) or t.state=='error' or (t.state=='paused' and t.count<t.total)):
            self.netbar.pack_forget();return
        more=t.line!='direct' and (not t.total or t.count<t.total)
        if not more and not m.waiting(t):self.netbar.pack_forget();return
        if more:
            if not self.backup.winfo_manager():self.backup.pack(side='right')
        else:self.backup.pack_forget()
        if not m.waiting(t):self.retry_now.pack_forget()
        if m.waiting(t):
            if not self.retry_now.winfo_manager():self.retry_now.pack(side='right',padx=self.x(7))
            secs=m.seconds(t)
            msg=(f'{secs} 秒后检测原线路' if secs else '等待检测原线路')+'，恢复后自动续传。'
            if more and t.failures>=tasks.SUGGEST_AFTER:msg+='多次未恢复，可选备用线路。'
        elif t.state=='paused':msg='任务已暂停。可继续原线路，或查看其他线路。'
        else:msg='原线路暂不可用，可手动重试或查看其他线路。'
        self.network_note.configure(text=msg)
        if not self.netbar.winfo_manager():self.netbar.pack(before=self.info,fill='x',pady=(self.x(6),0))
    def show_queue_kind(self,kind):
        if kind==self.queue_kind:return
        t=self.current()
        if t:self.last_selection[self.queue_kind]=t.uid
        self.queue_kind=kind
        self.redraw()
    def fit_queue_columns(self,event=None):
        width=(event.width if event else self.jobs.winfo_width())-self.checkwidth
        if width<self.x(600):return
        weights=(300,95,120,400) if self.queue_kind=='done' else (250,88,104,88,106,119,106)
        left=0
        for i,col in enumerate(self.jobs['displaycolumns']):
            right=round(width*sum(weights[:i+1])/sum(weights))
            self.jobs.column(col,width=right-left)
            left=right
    def render_kind(self):
        finished=self.queue_kind=='done'
        self.rendered_kind=self.queue_kind
        self.jobs.configure(displaycolumns=tuple('abeh' if finished else 'abcdefg'))
        self.fit_queue_columns()
        self.jobs.heading('e',text='下载量' if finished else '已下载')
        for key,button in self.category_buttons.items():
            selected=key==self.queue_kind
            button.configure(bg=TEAL if selected else '#eaf1f4',fg=WHITE if selected else INK,
                             activebackground='#086e64' if selected else '#daeaef',
                             activeforeground=WHITE if selected else INK)
        for button in self.ops.values():button.pack_forget()
        for key,button in self.ops.items():
            if finished and key in ('toggle','pause','resume'):continue
            button.pack(side='right' if key in ('resume','pause') else 'left',padx=(0,self.x(7)))
        self.ops['play'].configure(bg=TEAL if finished else '#eaf1f4',fg=WHITE if finished else INK,
                                   activebackground='#086e64' if finished else '#daeaef',
                                   activeforeground=WHITE if finished else INK)
        self.qmessage.configure(text='双击记录播放 MP4，也可以打开保存目录。' if finished else
                                '选择任务可暂停、继续或预览。完成后会自动移到「已完成」。')
    def detail(self):
        t=self.current();m=self.qm
        self.network_status(t)
        for w in self.ops.values():w.configure(state='disabled')
        marked=self.marked()
        targets=[m.items[i] for i in marked if i in m.items] if marked else m.items.values()
        self.ops['pause'].configure(text='暂停所选' if marked else '全部暂停',
            state='normal' if any(v.state=='queued' for v in targets) else 'disabled')
        self.ops['resume'].configure(text='继续所选' if marked else '全部继续',
            state='normal' if any(v.state in ('paused','error') or m.waiting(v) for v in targets) else 'disabled')
        self.ops['forget'].configure(text='移出所选' if marked else '移出队列')
        if not t:
            finished=self.queue_kind=='done'
            self.info.configure(text='暂时没有已完成的任务。' if finished else '暂时没有进行中的任务。')
            self.location.configure(text='MP4 保存成功后会自动出现在这里。' if finished else
                                    '点击「添加影片」搜索影片或粘贴播放链接。')
            self.ops['play'].configure(text='播放文件' if finished else '边下边播')
            return
        uid=t.uid;active=uid in m.active;j=m.jobs.get(uid)
        msg=m.stats.get(uid,(0,None,''))[2] or t.error or m.state(t)
        pieces=f'    ·    {t.count}/{t.total} 片' if t.total else ''
        threads=f'    ·    自动 {t.concurrency} 线程' if active and j and not j.finishing else ''
        self.info.configure(text=f'{t.title}    /    {t.name}{threads}{pieces}    ·    {msg}')
        self.location.configure(text=t.output or t.directory)
        self.ops['toggle'].configure(text='重新合并' if t.total and t.count==t.total and t.state=='error' else {'paused':'继续','error':'重试'}.get(t.state,'暂停'),
          state='disabled' if t.state=='done' or (active and (m.active[uid].is_set() or (j and j.finishing))) else 'normal')
        self.ops['play'].configure(text='播放文件' if t.output else '边下边播',
          state='normal' if t.output or (active and j and 0 in j.ready and not j.stop.is_set()) else 'disabled')
        self.ops['open'].configure(state='normal')
        blocked=(marked or {uid}).intersection(set(m.active)|m.held)
        self.ops['forget'].configure(state='disabled' if blocked else 'normal')
    def redraw(self):
        self.dirty_ui=False
        m=self.qm;items=m.items
        count=len(items);done=sum(t.state=='done' for t in items.values())
        for kind,marked in self.checks.items():
            marked.intersection_update(k for k,t in items.items() if (t.state=='done')==(kind=='done'))
        speed=sum(v[0] for v in m.stats.values())
        self.category_buttons['active'].configure(text=f'进行中  {count-done}')
        self.category_buttons['done'].configure(text=f'已完成  {done}')
        self.summary.configure(text=f'共 {count} 项      总速度 {speed:.2f} MB/s')
        self.switch.configure(text='返回搜索' if self.showing else f'下载队列  {count-done} / {count}')
        if not self.showing:return
        if self.rendered_kind!=self.queue_kind:self.render_kind()
        items={uid:t for uid,t in items.items() if (t.state=='done')==(self.queue_kind=='done')}
        for i in self.jobs.get_children():
            if i not in items:self.jobs.delete(i)
        for uid,t in items.items():
            s,eta,_=m.stats.get(uid,(0,None,''))
            vals=(t.title,str(t.height)+'p' if t.height else '待检测',m.state(t),f'{t.count/t.total:.1%}' if t.total else '—',f'{t.size/1e6:.1f} MB',
                  f'{s:.2f} MB/s' if s else '—',en.fmt(eta) if eta else '—',t.directory)
            opts=dict(values=vals,tags=('retry' if m.waiting(t) else t.state,),image=self.check_image(uid))
            if self.jobs.exists(uid):self.jobs.item(uid,**opts)
            else:self.jobs.insert('','end',iid=uid,**opts)
        self.render_marks()
        if not self.current() and items:
            last=self.last_selection.get(self.queue_kind)
            self.select_job(last if last in items else next(iter(items)))
        self.detail()
    def select_job(self,uid):
        if uid not in self.qm.items:return
        self.show_queue_kind('done' if self.qm.items[uid].state=='done' else 'active')
        self.jobs.selection_set(uid);self.jobs.focus(uid);self.jobs.see(uid);self.detail()
    def job_completed(self,uid):
        if self.queue_kind=='active' and all(t.state=='done' for t in self.qm.items.values()):
            self.last_selection['done']=uid
            self.queue_kind='done'
        elif self.queue_kind=='active':
            self.qmessage.configure(text='已将「'+self.qm.items[uid].title[:38]+'」移到「已完成」。')
    def op(self,cmd):
        if self.closing:return
        t=self.current();m=self.qm
        try:
            if cmd in ('resume','pause'):
                ids=list(self.marked() or m.items)
                m.change(ids,cmd=='resume')
            elif not t:return
            elif cmd=='retry':m.change([t.uid],True)
            elif cmd=='toggle':m.change([t.uid],t.state!='queued')
            elif cmd=='play':
                if t.output:
                    if not Path(t.output).is_file():raise en.Issue('文件已移走，请检查保存目录')
                    os.startfile(t.output)
                elif t.uid in m.jobs:m.jobs[t.uid].preview()
                else:raise en.Issue('请等待第一个分片下载完成')
            elif cmd=='open':
                if not Path(t.directory).is_dir():raise en.Issue('目录还未创建或已移动')
                os.startfile(t.directory)
            elif cmd=='forget':
                ids=list(self.marked() or {t.uid})
                label=f'所选的 {len(ids)} 项' if len(ids)>1 else '「'+m.items[ids[0]].title+'」'
                if not messagebox.askyesno('移出队列',f'移出{label}的任务记录？视频和已缓存的分片都会保留。',parent=self.r,default='no'):return
                m.forget_many(ids)
            self.qmessage.configure(text='已更新队列' if cmd not in ('play','open') else '正在打开…')
        except Exception as e:self.qmessage.configure(text=en.friendly(e))
        self.redraw()
    def begin(self):
        if self.closing or not self.work:return
        try:
            if self.picker.tiles:
                indices=self.picker.selected()
                if not indices:raise en.Issue('请先勾选要下载的剧集')
                locked=None;preview=None
                if self.pin.get():
                    locked=self.selected()
                    if not locked:raise en.Issue('请先选择一条试读通过的线路')
                if self.picker.index in indices and self.sources and (not self.scan or locked):
                    try:preview=(self.picker.index,*self.choice())
                    except en.Issue:
                        if len(indices)==1:raise
                added,skipped=self.qm.add_many(self.work,indices,self.path(),MAX_THREADS,
                    0,0,locked,preview)
                self.page_to(True);self.select_job((added or skipped)[0].uid)
                msg=f'已加入 {len(added)} 集' if added else '所选剧集已在队列中'
                if skipped and added:msg+=f'，跳过 {len(skipped)} 集重复任务'
                self.qmessage.configure(text=msg+'。每集可单独暂停、继续或重试。')
                return
            if not self.sources or (self.scan and not self.pin.get()):return
            src,scale=self.choice();ep=self.work.episodes[0]
            title=self.work.title
            t,new=self.qm.add(self.work,ep,src,self.path(),title,MAX_THREADS,scale)
            self.page_to(True);self.select_job(t.uid)
            self.qmessage.configure(text=('已加入队列   ·   '+title) if new else '相同片源已在队列中，可选择继续或重试。')
        except Exception as e:self.status.set(en.friendly(e))
    def quit(self):
        if self.closing:return
        try:self.qm.shutdown()
        except Exception as e:
            self.qm.closing=False
            messagebox.showerror('保存队列失败',en.friendly(e));return
        self.closing=True
        self.r.withdraw()
        self.check_exit()
    def check_exit(self):
        if self.qm.active:
            self.r.after(120,self.check_exit);return
        self.stop_icon()
        self.leaving=True
        if self.qm.store:self.qm.store.close()
        self.r.destroy()

