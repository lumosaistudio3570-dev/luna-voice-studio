"""Developer-only one-button build; automatically prepares tools on startup."""
import datetime,os,queue,threading,tkinter as tk
from tkinter import ttk,messagebox
from pathlib import Path
from build_center import ROOT,build,version
from auto_prepare import prepare

class Center:
    def __init__(self,root,autostart=True):
        self.root=root;root.title('LUNA BUILD CENTER · Galaxy Premium');root.geometry('900x720');root.minsize(680,560);root.configure(bg='#0c1024')
        style=ttk.Style();style.theme_use('clam')
        style.configure('TFrame',background='#0c1024');style.configure('TLabel',background='#0c1024',foreground='#dce2ff',font=('Segoe UI',10));style.configure('Muted.TLabel',foreground='#a1aed0');style.configure('TButton',background='#293453',foreground='#e2e8ff',padding=9,borderwidth=0);style.map('TButton',background=[('active','#39486f')]);style.configure('Build.TButton',background='#5269c6',foreground='#ffffff',font=('Segoe UI',13,'bold'),padding=13);style.map('Build.TButton',background=[('disabled','#26304d'),('active','#627bdb')],foreground=[('disabled','#8391b6')]);style.configure('Card.TFrame',background='#171e36');style.configure('Card.TLabel',background='#171e36',foreground='#dce2ff');style.configure('TProgressbar',background='#9a94ee',troughcolor='#283451',borderwidth=0)
        self.events=queue.Queue();self.busy=False;self.result=None;self.ready=False;self.vals=None
        self.log_dir=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'LUNA/BuildCenter'
        frame=ttk.Frame(root,padding=20);frame.pack(fill='both',expand=True);frame.columnconfigure(0,weight=1);frame.rowconfigure(7,weight=1)
        ttk.Label(frame,text='LUNA  BUILD CENTER',font=('Segoe UI',23,'bold')).grid(row=0,column=0,sticky='w')
        self.info=ttk.Label(frame,style='Muted.TLabel');self.info.grid(row=1,column=0,sticky='w',pady=(4,14))
        card=ttk.Frame(frame,style='Card.TFrame',padding=12);card.grid(row=2,column=0,sticky='ew');card.columnconfigure(1,weight=1);self.rows={}
        for i,(k,name) in enumerate([('python','Python x64 · Build Runtime'),('iscc','Inno Setup · Compiler'),('webview','WebView2 · Evergreen bootstrapper'),('bundle','Danh mục giọng / FFmpeg · tải theo nhu cầu')]):
            ttk.Label(card,text=name,style='Card.TLabel').grid(row=i,column=0,sticky='w',pady=5)
            label=ttk.Label(card,text='Chờ kiểm tra',style='Card.TLabel');label.grid(row=i,column=1,sticky='e',padx=8);self.rows[k]=label
        self.status=ttk.Label(frame,text='Tự động chuẩn bị khi mở · Windows x64',wraplength=640);self.status.grid(row=3,column=0,sticky='ew',pady=(12,4));self.bar=ttk.Progressbar(frame,mode='indeterminate');self.bar.grid(row=4,column=0,sticky='ew',pady=(0,8))
        self.btn=ttk.Button(frame,text='BUILD EXE  ·  QA CANDIDATE',style='Build.TButton',command=lambda:self.start(True),state='disabled');self.btn.grid(row=5,column=0,sticky='ew')
        actions=ttk.Frame(frame);actions.grid(row=6,column=0,sticky='ew',pady=8);actions.columnconfigure((0,1),weight=1)
        self.retry=ttk.Button(actions,text='Kiểm tra / tự sửa lại',command=lambda:self.start(False));self.retry.grid(row=0,column=0,sticky='ew',padx=(0,5));ttk.Button(actions,text='Mở thư mục EXE',command=self.open).grid(row=0,column=1,sticky='ew',padx=(5,0))
        self.log=tk.Text(frame,bg='#080e20',fg='#b9c8ef',font=('Consolas',10),wrap='word',state='disabled',height=8,relief='flat',padx=10,pady=8);self.log.grid(row=7,column=0,sticky='nsew')
        ttk.Label(frame,text='Developer Edition  •  Chỉ tạo bản QA, không tự cấp phép phát hành.',style='Muted.TLabel').grid(row=8,column=0,sticky='w',pady=(6,0))
        self.refresh();root.protocol('WM_DELETE_WINDOW',self.close);root.after(100,self.poll)
        if autostart:root.after(200,lambda:self.start(False))
    def refresh(self):
        try:v,p=version(ROOT);self.info.configure(text=f'V{v} · PATCH {p:03d} · Windows x64 · Voice On-Demand')
        except Exception as e:self.info.configure(text=str(e))
    def start(self,do_build=False):
        if self.busy:return
        self.refresh();self.result=None;self.busy=True;self.ready=False;self.btn.configure(state='disabled');self.retry.configure(state='disabled');self.status.configure(text='Đang chuẩn bị tự động…');self.bar.start(12)
        for label in self.rows.values():label.configure(text='Chờ kiểm tra',foreground='#a1aed0')
        def work():
            path=self.log_dir/('auto-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.log')
            def record(s):
                self.events.put(('log',str(s)))
                try:
                    path.parent.mkdir(parents=True,exist_ok=True)
                    with path.open('a',encoding='utf-8') as f:f.write(str(s)+'\n')
                except OSError:pass
            try:
                vals=prepare(ROOT,log=record,status=lambda k,v:self.events.put(('row',(k,v))))
                if do_build:
                    self.events.put(('status','Đang build phiên bản hiện tại…'));result=build(ROOT,**vals,log=record);self.events.put(('built',result))
                else:self.events.put(('ready',vals))
            except Exception as e:record('BLOCKED: '+str(e));self.events.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:
            for _ in range(100):
                kind,v=self.events.get_nowait()
                if kind=='row':
                    k,t=v;self.rows[k].configure(text=t,foreground='#8cdbb8' if t=='Đã kiểm tra' else '#ffb6aa' if t=='Bị chặn' else '#c1c4ff');continue
                if kind=='status':self.status.configure(text=v);continue
                self.log.configure(state='normal');self.log.insert('end',str(v)+'\n');self.log.see('end');self.log.configure(state='disabled')
                if kind=='log':continue
                self.busy=False;self.bar.stop();self.retry.configure(state='normal')
                if kind=='ready':self.vals=v;self.ready=True;self.btn.configure(state='normal');self.status.configure(text='Đã chuẩn bị công cụ và payload khai báo · có thể BUILD EXE (QA)')
                elif kind=='built':self.result=v;self.ready=True;self.btn.configure(state='normal');self.status.configure(text='Đã xuất bộ cài QA · chưa được phát hành thương mại');self.open()
                else:self.ready=False;self.status.configure(text='Chưa sẵn sàng · xem lý do trong nhật ký và nhấn Kiểm tra / tự sửa lại')
        except queue.Empty:pass
        self.root.after(100,self.poll)
    def open(self):
        p=Path(self.result or ROOT/'RELEASE_EXE'/'LIGHTWEIGHT'/('V'+version(ROOT)[0]))
        if p.is_dir() and hasattr(os,'startfile'):os.startfile(str(p))
        else:messagebox.showinfo('LUNA','Chưa có thư mục xuất EXE.')
    def close(self):
        if self.busy:messagebox.showinfo('LUNA','Đang chuẩn bị hoặc build. Đóng sau khi tác vụ kết thúc.');return
        self.root.destroy()
if __name__=='__main__':r=tk.Tk();Center(r);r.mainloop()
