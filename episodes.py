"""A wrapping, keyboard-accessible set of independent episode checkboxes."""
import re
import tkinter as tk
from tkinter import ttk
from tkinter import font as tkfont
from PIL import Image,ImageDraw,ImageTk

WHITE='#ffffff'; INK='#122d3d'; SUB='#506a7b'; TEAL='#087e72'
PALE='#e3f4f0'; LINE='#dce6eb'; LIGHT='#f6f9fb'

def checkbox_icon(x,state):
    # Tk's native indeterminate checkmark looks fully checked on some Windows themes.
    im=Image.new('RGBA',(88,64))
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((2,2,61,61),radius=11,fill=TEAL if state else WHITE,
                        outline=TEAL if state else '#869daa',width=5)
    if state==1:d.line([(15,31),(27,43),(49,20)],fill=WHITE,width=7,joint='curve')
    if state==-1:d.rounded_rectangle((15,29,48,35),radius=3,fill=WHITE)
    return ImageTk.PhotoImage(im.resize((x(22),x(16)),Image.Resampling.LANCZOS))

def episode_name(ep):
    name=str(ep.get('name') or '').strip()
    if not name:return f"第{int(ep['index'])+1:02d}集"
    number=re.fullmatch(r'(?:第)?(\d{1,4})(?:集)?',name)
    return f'第{int(number[1]):02d}集' if number else name

class EpisodePicker:
    def __init__(self,app,head):
        self.app=app;self.x=x=app.x
        self.head=head;self.index=0
        self.flags=[];self.tiles=[];self.names=[];self.layout_key=None
        self.label_font=tkfont.Font(font=app.font(13))
        self.all_value=tk.IntVar(value=0)
        self.icons=dict(image=checkbox_icon(x,0),selectimage=checkbox_icon(x,1),
                        tristateimage=checkbox_icon(x,-1),indicatoron=False,compound='left',
                        offrelief='flat',relief='flat',bd=0)
        self.tools=tk.Frame(head,bg=WHITE)
        self.all_button=tk.Checkbutton(self.tools,text='全选',variable=self.all_value,tristatevalue=-1,
            command=self.toggle_all,bg=WHITE,activebackground=WHITE,fg=INK,activeforeground=TEAL,
            font=app.font(14,True),cursor='hand2',highlightthickness=1,highlightbackground=WHITE,
            selectcolor=WHITE,**self.icons)
        self.all_button.pack(side='left')
        self.count=app.label(self.tools,'',13,TEAL,True)
        self.count.pack(side='left',padx=(x(9),x(15)))
        self.frame=tk.Frame(app.middle,bg=WHITE)
        self.scroll=ttk.Scrollbar(self.frame,orient='vertical')
        self.canvas=tk.Canvas(self.frame,highlightthickness=0,bg=WHITE,height=x(30),
                              yscrollcommand=self.scroll.set,takefocus=False)
        self.canvas.pack(side='left',fill='x',expand=True)
        self.scroll.configure(command=self.canvas.yview)
        self.canvas.bind('<MouseWheel>',self.wheel)
        app.middle.bind('<Configure>',self.layout,add='+')
        self.frame.bind('<Configure>',self.layout,add='+')

    def load(self,work):
        for button in self.tiles:button.destroy()
        self.canvas.delete('all');self.canvas.yview_moveto(0)
        self.tiles=[];self.flags=[];self.layout_key=None
        self.names=[episode_name(ep) for ep in work.episodes] if work else []
        self.index=work.initial if work else 0
        self.all_value.set(0)
        if len(self.names)<2:
            self.frame.pack_forget();self.tools.pack_forget()
            self.app.help_text.pack(anchor='w',pady=(self.x(8),0))
            return
        self.app.help_text.pack_forget()
        self.tools.pack(side='right',before=self.app.title)
        self.frame.pack(fill='x',before=self.app.lines_box,pady=(self.x(7),0))
        self.min_width=max(self.x(86),min(self.x(170),max(map(self.label_font.measure,self.names))+self.x(37)))
        for i,name in enumerate(self.names):
            flag=tk.BooleanVar(value=False)
            btn=tk.Checkbutton(self.canvas,variable=flag,command=lambda n=i:self.toggled(n),
                font=self.label_font,bg=LIGHT,fg=INK,activebackground=PALE,activeforeground=TEAL,
                selectcolor=PALE,padx=0,pady=0,cursor='hand2',**self.icons,
                highlightbackground=LINE,highlightcolor=TEAL,highlightthickness=max(1,self.x(1)))
            btn.bind('<MouseWheel>',self.wheel)
            btn.bind('<FocusIn>',lambda ev,n=i:self.see(n))
            self.flags.append(flag);self.tiles.append(btn)
            self.canvas.create_window(0,0,window=btn,tags=(f'e{i}',),anchor='nw')
        self.layout()
        self.sync()
        self.see(self.index)

    def layout(self,event=None):
        if not self.tiles:return
        x=self.x
        width=self.frame.winfo_width()
        if width<=1:width=self.app.middle.winfo_width()-x(36)-2
        if width<=1:return
        # Leave room for the route headings and at least one complete result.
        available=self.app.middle.winfo_height()-self.head.winfo_reqheight()-x(28+7+10+68)-2
        gap=x(5);step=x(33)
        lines=max(1,(available+gap)//step)
        cols=max(1,(width+gap)//(self.min_width+gap))
        scroll=len(self.tiles)>cols*lines
        if scroll:
            width-=self.scroll.winfo_reqwidth()+gap
            cols=max(1,(width+gap)//(self.min_width+gap))
        rows=(len(self.tiles)+cols-1)//cols
        height=min(rows,lines)*step-gap
        key=width,height,cols,scroll
        if key==self.layout_key:return
        first=(round(self.canvas.canvasy(0)/step)*getattr(self,'cols',cols)) if self.layout_key else self.index
        self.layout_key=key;self.cols=cols;self.step=step;self.rows=rows
        self.view_height=height
        if scroll:self.scroll.pack(side='right',fill='y',padx=(gap,0))
        else:self.scroll.pack_forget()
        self.canvas.configure(height=height,scrollregion=(0,0,width,rows*step-gap),yscrollincrement=step)
        col_width=(width+gap)/cols
        for i,name in enumerate(self.names):
            row,col=divmod(i,cols)
            left=round(col*col_width)
            w=round((col+1)*col_width)-left-gap
            text=name
            if self.label_font.measure(text)>w-x(33):
                while text and self.label_font.measure(text+'…')>w-x(33):text=text[:-1]
                text+='…'
            self.tiles[i].configure(text=text)
            self.canvas.coords(f'e{i}',left,row*step)
            self.canvas.itemconfigure(f'e{i}',width=w,height=step-gap)
        self.canvas.yview_moveto((first//cols*step)/max(1,rows*step-gap))
        self.see(min(first,len(self.tiles)-1))

    def wheel(self,event):
        self.canvas.yview_scroll(-int(event.delta/120 or (1 if event.delta>0 else -1)),'units')
        return 'break'

    def see(self,i):
        if not self.layout_key:return
        y=i//self.cols*self.step
        top=self.canvas.canvasy(0)
        if y<top or y+self.step-self.x(5)>top+self.view_height:
            start=y if y<top else y+self.step-self.x(5)-self.view_height
            self.canvas.yview_moveto(start/max(1,self.rows*self.step-self.x(5)))

    def selected(self):
        return [i for i,f in enumerate(self.flags) if f.get()]

    def style(self,i):
        on=self.flags[i].get()
        self.tiles[i].configure(bg=PALE if on else LIGHT,fg=TEAL if on else INK,
            highlightbackground='#57bbae' if on else LINE)

    def toggle_all(self):
        on=self.all_value.get()==1
        for i,f in enumerate(self.flags):
            f.set(on);self.style(i)
        self.sync()

    def toggled(self,i):
        self.style(i)
        selected=self.selected()
        # Keep the current preview while adding more episodes, even during a scan.
        if selected and self.index not in selected and not self.app.pin.get():
            self.index=selected[0]
            self.app.rescan()
        self.sync()

    def sync(self):
        n=len(self.selected());total=len(self.flags)
        self.all_value.set(1 if n==total else -1 if n else 0)
        self.count.configure(text=f'已选 {n} / {total} 集')
        self.app.controls()

