"""Responsive search gallery. Keep the canvas alive when opening a film."""
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from PIL import Image,ImageTk,ImageDraw,ImageOps
import engine as en
import threading,queue
DARK='#101113';RED='#e73c35';SOFT='#a6a9af'
TYPES={'movie':'电影','tv':'电视剧','series':'电视剧','tv_series':'电视剧','drama':'电视剧','anime':'动漫','cartoon':'动漫','animation':'动漫','variety':'综艺','show':'综艺','variety_show':'综艺','documentary':'纪录片','doc':'纪录片','short_drama':'短剧','short':'短剧'}

def rounded(c,x,y,w,h,r,**opts):
    return c.create_polygon(x+r,y,x+w-r,y,x+w,y,x+w,y+r,x+w,y+h-r,x+w,y+h,x+w-r,y+h,x+r,y+h,x,y+h,x,y+h-r,x,y+r,x,y,smooth=True,splinesteps=20,**opts)

class Gallery:
    def init_gallery(self,top,head):
        self.nav=0;self.context=threading.local();self.saved_query=''
        self.records=[];self.images={};self.view_gallery=False;self.category='全部'
        self.rev=0;self.posters={};self.cover_size=(420,630)
        self.highlight=None;self.positions={};self.current_width=0
        self.top=top;self.filter_items={};self.grid_job=None
        self.back_btn=self.button(head,'‹  返回搜索结果',self.back_to_gallery,False)
        self.gallery=tk.Frame(self.discover,bg=DARK)
        self.chips=tk.Canvas(self.gallery,bg=DARK,height=self.x(62),highlightthickness=0)
        self.chips.pack(fill='x')
        self.chips.bind('<Configure>',lambda e:self.paint_filters())
        self.chips.bind('<Button-1>',self.click_filter)
        self.scroll=ttk.Scrollbar(self.gallery,orient='vertical')
        self.scroll.pack(side='right',fill='y')
        self.grid=tk.Canvas(self.gallery,bg=DARK,highlightthickness=0,yscrollcommand=self.scroll.set)
        self.grid.pack(side='left',fill='both',expand=True)
        self.scroll.configure(command=self.grid.yview)
        self.grid.bind('<Configure>',self.queue_grid)
        self.grid.bind('<Button-1>',self.click_card)
        self.grid.bind('<Motion>',self.hover)
        self.grid.bind('<Leave>',lambda e:self.grid.delete('outline'))
        self.r.bind('<MouseWheel>',self.wheel,add='+')
        self.r.bind('<Alt-Left>',self.back_to_gallery,add='+')
        self.r.bind('<Escape>',self.back_to_gallery,add='+')
        self.namefont=tkfont.Font(font=self.font(15,True))
        self.badgefont=tkfont.Font(font=self.font(12,True))
    def wheel(self,e):
        if not self.showing and self.view_gallery and e.widget in (self.grid,self.chips,self.gallery):
            self.grid.yview_scroll(-int(e.delta/120 or (1 if e.delta>0 else -1)),'units')
    def paint_filters(self):
        c=self.chips;c.delete('all');self.filter_items={}
        kinds={TYPES.get(row[-2],'其他') for row in self.records}
        left=self.x(20)
        for cat in ('全部','电影','电视剧','动漫','综艺','纪录片','短剧','其他'):
            if cat in ('短剧','其他') and cat not in kinds:continue
            w=self.x(68 if len(cat)==2 else 80)
            active=self.category==cat
            rounded(c,left,self.x(13),w,self.x(35),self.x(17),fill=RED if active else '#26272a',outline='')
            c.create_text(left+w//2,self.x(30),text=cat,font=self.font(14,active),fill='#ffffff' if active else '#d8d8da')
            self.filter_items[cat]=(left,left+w);left+=w+self.x(10)
        if c.winfo_width()>left+self.x(100):
            c.create_text(c.winfo_width()-self.x(24),self.x(30),anchor='e',text=f'{len(self.filtered())} 项结果',fill=SOFT,font=self.font(13))
    def filtered(self):
        return [i for i,row in enumerate(self.records) if self.category=='全部' or TYPES.get(row[-2],'其他')==self.category]
    def click_filter(self,e):
        if self.x(12)<=e.y<=self.x(49):
            for cat,(l,r) in self.filter_items.items():
                if l<=e.x<=r:
                    self.category=cat;self.highlight=None
                    self.paint_filters();self.draw_grid(reset=True);return
    def queue_grid(self,e=None):
        if not self.view_gallery:return
        if self.grid_job:self.r.after_cancel(self.grid_job)
        self.grid_job=self.r.after(70,self.draw_grid)
    def draw_grid(self,reset=False):
        if self.grid_job:self.r.after_cancel(self.grid_job);self.grid_job=None
        if not self.view_gallery:return
        c=self.grid;x=self.x;W=c.winfo_width()
        if W<x(300):return
        old=c.yview()[0];c.delete('all');self.images.clear();self.positions={}
        gap=x(14);pad=x(20)
        cols=max(3,min(6,(W-2*pad+gap)//x(193)))
        w=(W-2*pad-gap*(cols-1))//cols;h=round(w*1.5)
        self.tile_w=w;self.tile_h=h;self.columns_count=cols
        stride=h+x(76)
        indexes=self.filtered()
        for j,i in enumerate(indexes):
            left=pad+(j%cols)*(w+gap);y=(j//cols)*stride+x(3)
            self.positions[i]=(left,y)
            self.draw_cover(i)
            _,name,year,region,remark,kind,url=self.records[i]
            text=name
            if self.namefont.measure(text)>w:
                while text and self.namefont.measure(text+'…')>w:text=text[:-1]
                text+='…'
            c.create_text(left,y+h+x(9),anchor='nw',text=text,fill='#ffffff',font=self.namefont)
            meta=' · '.join(v for v in (year,region) if v) or remark or TYPES.get(kind,'其他')
            c.create_text(left,y+h+x(33),anchor='nw',text=meta[:17],fill=SOFT,font=self.font(13))
        if not indexes:
            c.create_text(W//2,x(88),fill='white',font=self.font(17,True),text='这个分类下没有结果' if self.records else '没有搜到匹配影片')
            c.create_text(W//2,x(124),fill=SOFT,font=self.font(13),text='可以选择其他分类，或换一个关键词。')
        height=max(c.winfo_height(),((len(indexes)+cols-1)//cols)*stride+x(8))
        c.configure(scrollregion=(0,0,W,height),yscrollincrement=max(1,x(40)))
        c.yview_moveto(0 if reset else old)
        if self.highlight in self.positions:self.mark(self.highlight)
    def draw_cover(self,i):
        c=self.grid;x=self.x;w=self.tile_w;h=self.tile_h
        left,y=self.positions[i];tag='tile'+str(i);c.delete(tag)
        image=self.posters.get(str(i))
        if image is None:
            rounded(c,left,y,w,h,x(9),fill='#22292e',outline='',tags=tag)
            c.create_text(left+w//2,y+h//2,text='映 存',font=self.font(17,True),fill='#66717b',tags=tag)
        else:
            thumb=ImageOps.fit(image,(w,h),method=Image.Resampling.LANCZOS)
            mask=Image.new('L',(w,h),0);ImageDraw.Draw(mask).rounded_rectangle((0,0,w-1,h-1),radius=x(9),fill=255)
            thumb.putalpha(mask)
            self.images[i]=ImageTk.PhotoImage(thumb)
            c.create_image(left,y,image=self.images[i],anchor='nw',tags=tag)
        cat=TYPES.get(self.records[i][-2],'其他')
        bw=self.badgefont.measure(cat)+x(14)
        rounded(c,left+x(9),y+x(9),bw,x(24),x(5),fill='#15171b',outline='',tags=tag)
        c.create_text(left+x(9)+bw//2,y+x(21),text=cat,font=self.badgefont,fill='#ffffff',tags=tag)
        if self.highlight==i:self.mark(i)
    def hit(self,e):
        y=self.grid.canvasy(e.y)
        return next((i for i,(l,t) in self.positions.items() if l<=e.x<l+self.tile_w and t<=y<t+self.tile_h+self.x(54)),None)
    def mark(self,i):
        self.grid.delete('outline')
        if i is not None:
            l,t=self.positions[i]
            rounded(self.grid,l-1,t-1,self.tile_w+2,self.tile_h+2,self.x(9),fill='',outline='#55dcbd',width=self.x(2),tags='outline')
    def hover(self,e):
        i=self.hit(e);self.grid.configure(cursor='hand2' if i is not None else '')
        self.mark(i)
    def click_card(self,e):
        i=self.hit(e)
        if i is not None:self.open_card(i)
    def show_gallery(self,rows=None):
        self.scan=False;self.work=None;self.sources={};self.view_gallery=True
        self.picker.load(None)
        self.settings.pack_forget();self.middle.pack_forget();self.bottom.pack_forget()
        self.back_btn.pack_forget()
        self.discover.configure(bg=DARK);self.gallery.pack(fill='both',expand=True)
        self.q.set(self.saved_query);self.controls()
        if rows is not None:
            self.rev+=1;self.posters.clear();self.images.clear()
            self.records=rows;self.category='全部';self.highlight=None;self.positions={}
            self.grid.delete('all');self.grid.yview_moveto(0)
            self.results={str(i):row[0] for i,row in enumerate(rows)}
            self.load_covers(rows)
        self.paint_filters();self.queue_grid()
    def show_details(self,can_back):
        self.gallery.pack_forget();self.view_gallery=False
        self.discover.configure(bg='#f0f4f7')
        self.bottom.pack(side='bottom',fill='x')
        self.settings.pack(side='bottom',fill='x',padx=self.x(20),pady=(0,self.x(12)))
        self.middle.pack(fill='both',expand=True,padx=self.x(20),pady=(0,self.x(12)))
        if can_back:self.back_btn.pack(side='left',before=self.title,padx=(0,self.x(10)))
        else:self.back_btn.pack_forget()
    def open_card(self,i):
        if self.scan or not self.view_gallery or self.showing:return
        self.highlight=i
        self.detail_url=en.BASE+'/play/'+self.records[i][0]
        self.submit(self.detail_url)
    def back_to_gallery(self,event=None):
        if self.showing or self.view_gallery or not self.back_btn.winfo_manager():return
        self.nav+=1;self.show_gallery()
        return 'break'
    def display_cover(self,v):
        rev,key,pic=v
        if rev!=self.rev:return
        self.posters[key]=pic
        if self.view_gallery and int(key) in self.positions:self.draw_cover(int(key))

