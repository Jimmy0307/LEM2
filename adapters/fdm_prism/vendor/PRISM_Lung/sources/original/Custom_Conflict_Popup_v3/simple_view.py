"""Standalone presentation UI over the current V3 baseline data and attributes."""
from pathlib import Path
import math
from csv_data import CSVError
from attribute_bins import load_attribute_bins,show_attribute_bins
from run_preview import configure_plot_font,configure_tk_font,metric_stats,fmt
from heatmap_layout import index_from_position
from simple_data import load_baseline,available_fractions,seed_values,attribute_context
from simple_plot import METRICS,populate_figure

CONTROL_LABELS={'dataset':'Dataset','fraction':'訓練比例','metric':'顯示指標','target':'Target 類別','clients':'Client 數','bins':'設定 bins'}
BUTTON_LABELS={'choose':'選擇資料夾','reload':'重新載入','export':'匯出目前圖表','attributes':'Attribute 分箱明細'}


class Presentation:
    """Same model selection drives sliders, details, figure and Attribute context."""
    def __init__(self,dataset='pima',clients=10,bins=7):
        self.ds=dataset;self.c=clients;self.b=bins;self.metric='conf';self.target=None;self.store=None;self.revision=0
    def load(self,directory):
        new=load_baseline(directory);attributes=load_attribute_bins(new.directory,new)
        self.store=new;self.attributes=attributes;self.fractions=available_fractions(new.directory);self.revision+=1
        self.select(self.ds if self.ds in new.datasets else new.datasets[0],self.c,self.b,self.metric,self.target)
    def select(self,ds,c,b,metric,target=None):
        if ds not in self.store.datasets:raise ValueError('未知Dataset：'+str(ds))
        if metric not in METRICS:raise ValueError('未知指標：'+str(metric))
        self.ds=ds;self.c,self.b=self.store.nearest(ds,c,b);self.metric=metric
        classes=self.store.target_classes(ds);self.target=target if target in classes else classes[0] if classes else None
    def select_indices(self,c_position,b_position,metric=None,target=None):
        cs,bs=self.store.clients(self.ds),self.store.bins(self.ds)
        self.select(self.ds,cs[index_from_position(c_position,len(cs))],bs[index_from_position(b_position,len(bs))],metric or self.metric,target if target is not None else self.target)
    @property
    def signature(self):return self.revision,self.ds,self.c,self.b,self.metric,self.target
    @property
    def fraction_label(self):return f'{self.store.train_fraction:.0%}' if self.store.train_fraction is not None else '未標示'
    def render(self,fig):return populate_figure(fig,self.store,self.ds,self.c,self.b,self.metric,self.target)
    def context(self):return attribute_context(self.store,self.attributes,self.ds,self.c,self.b)
    def details(self):
        rec=self.store.get(self.ds,self.c,self.b);label,_,_,factor=METRICS[self.metric]
        header=f'{self.store.names[self.ds]}｜訓練量 {self.fraction_label}\nC={self.c}；bins={"N/A" if self.b is None else self.b}\n'
        if rec is None:return header+'缺資料：目前設定沒有成功模型。'
        value,sd,n=metric_stats(rec,self.metric,self.target);unit='%' if factor==100 else ' 組'
        display=lambda v:'N/A' if v is None else f'{v*factor:.2f}'+unit
        text=header+f'有效 seeds：{n}\n{label}：{display(value)}\nsample SD：'+('N/A' if sd is None else f'{sd*factor:.3f}'+(' 百分點' if factor==100 else ' 組'))
        if value is None:
            text+='\n不適用／缺資料：沒有有效指標值或有效分母。'
            if self.metric=='shared_ratio':text+='共用 IF 為0時，比例不計為0%。'
        if self.metric=='target':text+=f'\nTarget 類別：{self.target or "未提供"}'
        text+='\n\n逐 seed：\n'+'\n'.join(f'{seed}：{display(v)}' for seed,v in seed_values(self.store,self.ds,self.c,self.b,self.metric,self.target))
        text+='\n\n'
        for metric in ['overall','accuracy','local_accuracy']:
            mean,_,valid=metric_stats(rec,metric)
            text+=METRICS[metric][0]+'：'+('N/A' if mean is None else f'{mean:.2%}')+f'（有效{valid} seeds）\n'
        return text+f'訓練／測試筆數：{rec["train"]}／{rec["test"]}\n逐 Client 訓練筆數與 Local Accuracy 請看 Attribute 分箱明細。'


def export_figure(fig,path):
    path=Path(path)
    if path.suffix.lower() not in {'.png','.svg'}:raise ValueError('請使用 PNG 或 SVG 副檔名。')
    fig.savefig(path,dpi=180,facecolor='white')


def launch(directory,dataset='pima',clients=10,bins=7,show_attribute_scope_note=False):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    try:root=tk.Tk()
    except tk.TclError as e:raise SystemExit('需要桌面顯示環境才能開啟展示版。\n'+str(e))
    family=configure_tk_font(root);configure_plot_font()
    root.title('Federated PRISM｜規則展示');root.geometry('1360x940');root.minsize(900,640)
    root.rowconfigure(0,weight=1);root.columnconfigure(1,weight=1)
    style=ttk.Style(root)
    if 'clam' in style.theme_names():style.theme_use('clam')
    style.configure('TFrame',background='#f5f8fb');style.configure('TLabel',background='#f5f8fb',foreground='#19364b',font=(family,10))
    style.configure('TButton',font=(family,10));style.configure('Simple.Title.TLabel',font=(family,17,'bold'))
    outer=ttk.Frame(root,width=325);outer.grid(row=0,column=0,sticky='ns');outer.grid_propagate(False);outer.rowconfigure(0,weight=1);outer.columnconfigure(0,weight=1)
    scroll=tk.Canvas(outer,width=305,highlightthickness=0,bg='#f5f8fb');scroll.grid(row=0,column=0,sticky='nsew')
    scrollbar=ttk.Scrollbar(outer,orient='vertical',command=scroll.yview);scrollbar.grid(row=0,column=1,sticky='ns');scroll.configure(yscrollcommand=scrollbar.set)
    left=ttk.Frame(scroll,padding=(16,15));window=scroll.create_window((0,0),window=left,anchor='nw');left.columnconfigure(0,weight=1)
    left.bind('<Configure>',lambda e:scroll.configure(scrollregion=scroll.bbox('all')));scroll.bind('<Configure>',lambda e:scroll.itemconfigure(window,width=e.width))
    def wheel(event):
        if outer.winfo_rootx()<=event.x_root<outer.winfo_rootx()+outer.winfo_width():
            delta=-1 if getattr(event,'num',None)==4 else 1 if getattr(event,'num',None)==5 else -int(event.delta/120)
            if delta:scroll.yview_scroll(delta,'units')
    for event in ['<MouseWheel>','<Button-4>','<Button-5>']:root.bind_all(event,wheel,add='+')
    right=ttk.Frame(root);right.grid(row=0,column=1,sticky='nsew');right.rowconfigure(0,weight=1);right.columnconfigure(0,weight=1)
    ttk.Label(left,text='PRISM 規則展示',style='Simple.Title.TLabel').grid(row=0,column=0,sticky='w')
    source_var=tk.StringVar(value='讀取已保存結果…');ttk.Label(left,textvariable=source_var,wraplength=275).grid(row=1,column=0,sticky='w',pady=(5,8))
    buttons=ttk.Frame(left);buttons.grid(row=2,column=0,sticky='ew')
    ds_var=tk.StringVar();fraction_var=tk.StringVar();metric_var=tk.StringVar(value=METRICS['conf'][0]);target_var=tk.StringVar()
    def combo(row,key,variable):
        ttk.Label(left,text=CONTROL_LABELS[key]).grid(row=row,column=0,sticky='w',pady=(9,3))
        box=ttk.Combobox(left,textvariable=variable,state='readonly',width=26);box.grid(row=row+1,column=0,sticky='ew');return box
    ds_box=combo(3,'dataset',ds_var);fraction_box=combo(5,'fraction',fraction_var);metric_box=combo(7,'metric',metric_var);metric_box.configure(values=[v[0] for v in METRICS.values()])
    target_box=combo(9,'target',target_var)
    cv=tk.DoubleVar(value=0);bv=tk.DoubleVar(value=0)
    c_label=ttk.Label(left,text=CONTROL_LABELS['clients']);c_label.grid(row=11,column=0,sticky='w',pady=(9,3))
    c_scale=ttk.Scale(left,variable=cv,from_=0,to=1);c_scale.grid(row=12,column=0,sticky='ew')
    b_label=ttk.Label(left,text=CONTROL_LABELS['bins']);b_label.grid(row=13,column=0,sticky='w',pady=(9,3))
    b_scale=ttk.Scale(left,variable=bv,from_=0,to=1);b_scale.grid(row=14,column=0,sticky='ew')
    ttk.Separator(left).grid(row=15,column=0,sticky='ew',pady=10)
    info=tk.StringVar();ttk.Label(left,textvariable=info,wraplength=275,justify='left').grid(row=16,column=0,sticky='nw')
    fig=Figure(figsize=(9.5,8),dpi=100,facecolor='white');canvas=FigureCanvasTkAgg(fig,master=right);canvas.get_tk_widget().grid(row=0,column=0,sticky='nsew')
    model=Presentation(dataset,clients,bins);state={'updating':False,'signature':None,'heat':None}
    def redraw(*_):
        if state['updating'] or model.store is None:return
        state['updating']=True
        try:
            metric=next(k for k,v in METRICS.items() if v[0]==metric_var.get())
            model.select_indices(cv.get(),bv.get(),metric,target_var.get())
            cv.set(model.store.clients(model.ds).index(model.c));bv.set(model.store.bins(model.ds).index(model.b))
            if state['signature']==model.signature:return
            c_label.configure(text=f'Client 數：{model.c}');b_label.configure(text='設定 bins：N/A（不分箱）' if model.b is None else f'設定 bins：{model.b}')
            target_box.configure(state='readonly' if metric=='target' and model.target else 'disabled')
            info.set(model.details());state['heat']=model.render(fig);canvas.draw();state['signature']=model.signature
        finally:state['updating']=False
    def configure_controls():
        state['updating']=True
        try:
            names=[model.store.names[d] for d in model.store.datasets];ds_box.configure(values=names);ds_box.current(model.store.datasets.index(model.ds))
            fraction_box.configure(values=list(model.fractions),state='readonly' if len(model.fractions)>1 else 'disabled');fraction_var.set(model.fraction_label)
            cs,bs=model.store.clients(model.ds),model.store.bins(model.ds)
            c_scale.configure(to=max(1,len(cs)-1),state='normal' if len(cs)>1 else 'disabled');cv.set(cs.index(model.c))
            b_scale.configure(to=max(1,len(bs)-1),state='normal' if len(bs)>1 else 'disabled');bv.set(bs.index(model.b))
            target_box.configure(values=model.store.target_classes(model.ds));target_var.set(model.target or '')
            source_var.set(f'{len(model.store.datasets)} 個資料集｜{model.store.metadata["models"]:,} 個保存模型\n訓練比例 {model.fraction_label}')
        finally:state['updating']=False
        redraw()
    def load(directory):
        try:model.load(directory)
        except (CSVError,OSError,ValueError) as e:messagebox.showerror('資料載入失敗',str(e),parent=root);return
        state['signature']=None;configure_controls()
    def dataset_changed(*_):
        if model.store is None:return
        model.select(model.store.datasets[ds_box.current()],model.c,model.b,model.metric,model.target);configure_controls()
    def fraction_changed(*_):
        if fraction_var.get() in model.fractions:load(model.fractions[fraction_var.get()])
    def select_cell(event):
        if event.inaxes is not state['heat'] or event.xdata is None or event.ydata is None:return
        state['updating']=True
        try:cv.set(index_from_position(event.ydata,len(model.store.clients(model.ds))));bv.set(index_from_position(event.xdata,len(model.store.bins(model.ds))))
        finally:state['updating']=False
        redraw()
    def choose():
        path=filedialog.askdirectory(parent=root,title='選擇已保存的基準結果資料夾',initialdir=str(model.store.directory if model.store else directory))
        if path:load(path)
    def export():
        if model.store is None:return
        path=filedialog.asksaveasfilename(parent=root,defaultextension='.png',filetypes=[('PNG','*.png'),('SVG','*.svg')])
        if path:
            try:export_figure(fig,path)
            except (OSError,ValueError) as e:messagebox.showerror('匯出失敗',str(e),parent=root)
    def open_attributes():
        if model.store is None:return
        if (model.store.directory/'client_bins_index.json').exists():
            from attribute_client_view import show
            show(root,model.context(),model.context,show_scope_note=show_attribute_scope_note)
        else:
            ctx=model.context();show_attribute_bins(root,ctx['name'],ctx['c'],ctx['b'],ctx['seeds'],ctx['records'])
    ttk.Button(buttons,text=BUTTON_LABELS['choose'],command=choose).pack(side='left',expand=True,fill='x',padx=(0,5))
    ttk.Button(buttons,text=BUTTON_LABELS['reload'],command=lambda:load(model.store.directory if model.store else directory)).pack(side='left',expand=True,fill='x')
    ttk.Button(left,text=BUTTON_LABELS['export'],command=export).grid(row=17,column=0,sticky='ew',pady=(10,7))
    ttk.Button(left,text=BUTTON_LABELS['attributes'],command=open_attributes).grid(row=18,column=0,sticky='ew',pady=(0,10))
    ttk.Label(left,text='Coverage 不含預設備援。\nLocal Accuracy 為共同測試集評估。',wraplength=275).grid(row=19,column=0,sticky='w')
    ds_box.bind('<<ComboboxSelected>>',dataset_changed);fraction_box.bind('<<ComboboxSelected>>',fraction_changed)
    metric_box.bind('<<ComboboxSelected>>',redraw);target_box.bind('<<ComboboxSelected>>',redraw)
    cv.trace_add('write',redraw);bv.trace_add('write',redraw);canvas.mpl_connect('button_press_event',select_cell)
    root.after(100,lambda:load(directory));root.mainloop()
