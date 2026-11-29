"""Standalone presentation UI over the current V3 baseline data and attributes."""
from pathlib import Path
import math
from csv_data import CSVError
from attribute_bins import load_attribute_bins,show_attribute_bins
from run_preview import configure_plot_font,configure_tk_font,metric_stats,fmt
from heatmap_layout import index_from_position
from he_data import METHODS,load_baseline,available_fractions,seed_values,attribute_context
from he_plot import METRICS,populate_figure

CONTROL_LABELS={'dataset':'Dataset','fraction':'訓練比例','metric':'顯示指標','target':'Target 類別','clients':'Client 數','bins':'設定 bins','method':'方法'}
BUTTON_LABELS={'choose':'選擇資料夾','reload':'重新載入','export':'匯出目前圖表','attributes':'Attribute 分箱明細'}


class Presentation:
    """Same model selection drives sliders, details, figure and Attribute context."""
    def __init__(self,dataset='pima',clients=10,bins=7):
        self.method='equal_width';self.ds=dataset;self.c=clients;self.b=bins;self.metric='conf';self.target=None;self.store=None;self.revision=0
    def load(self,directory):
        new=load_baseline(directory,self.method);attributes=new.attributes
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
    def signature(self):return self.revision,self.method,self.ds,self.c,self.b,self.metric,self.target
    @property
    def fraction_label(self):return f'{self.store.train_fraction:.0%}' if self.store.train_fraction is not None else '未標示'
    def render(self,fig):return populate_figure(fig,self.store,self.ds,self.c,self.b,self.metric,self.target)
    def context(self):return attribute_context(self.store,self.attributes,self.ds,self.c,self.b)
    def details(self):
        rec=self.store.get(self.ds,self.c,self.b);label,_,_,factor=METRICS[self.metric]
        header=f'{__import__("he_data").METHODS[self.method]}\n{self.store.names[self.ds]}｜訓練量 {self.fraction_label}\nC={self.c}；bins={"N/A" if self.b is None else self.b}\n'
        if rec is None:
            from he_data import scheduling_policy,extension_status
            if self.ds in scheduling_policy().get('deferred_datasets',[]):return header+extension_status(self.store,self.ds)+'\n本格尚無有效保存結果，狀態為暫緩。'
            if self.ds in ['hayes_roth','car_evaluation','balance_scale'] and self.method!='equal_width':return header+'HE 不適用：此資料集完全離散；不建立 HE 或配對差值，不以原始模型代用。'
            import json
            failures=self.store.directory.parent/'failure_status.json'
            bad=[r for r in json.loads(failures.read_text()) if r['dataset']==self.ds and r['clients']==self.c and r['bins']==self.b and (self.method=='difference' or r['method']==self.method)] if failures.exists() else []
            if bad:return header+'失敗／缺配對：\n'+'\n'.join(f"seed {r['seed']}：{r.get('error','未提供原因')}" for r in bad)
            from he_data import extension_status
            return header+extension_status(self.store,self.ds)+'\n未執行／尚未完成：目前設定沒有可核對的成功模型；不顯示為 0。'
        value,sd,n=metric_stats(rec,self.metric,self.target);unit=(' 百分點' if self.method=='difference' else '%') if factor==100 else ' 組'
        display=lambda v:'N/A' if v is None else f'{v*factor:.2f}'+unit
        from he_data import extension_status
        text=header+extension_status(self.store,self.ds)+'\n'+f'{"此指標有效配對" if self.method=="difference" else "有效 seeds"}：{n}\n{label}：{display(value)}\nsample SD：'+('N/A' if sd is None else f'{sd*factor:.3f}'+(' 百分點' if factor==100 else ' 組'))
        if value is None:
            text+='\n不適用／缺資料：沒有有效指標值或有效分母。'
            if self.metric=='shared_ratio':text+='共用 IF 為0時，比例不計為0%。'
        if self.metric=='target':
            text+=f'\nTarget 類別：{self.target or "未提供"}'
            issue=self.store.target_coverage_issue(self.ds,self.c,self.b,self.target)
            if issue:text+='\n'+issue
        text+='\n\n逐 seed：\n'+'\n'.join(f'{seed}：{display(v)}' for seed,v in seed_values(self.store,self.ds,self.c,self.b,self.metric,self.target))
        text+='\n\n'
        for metric in ['overall','accuracy','local_accuracy']:
            mean,_,valid=metric_stats(rec,metric)
            text+=METRICS[metric][0]+'：'+('N/A' if mean is None else (f'{mean*100:+.2f} 百分點' if self.method=='difference' else f'{mean:.2%}'))+f'（有效{valid} seeds）\n'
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
    method_var=tk.StringVar(value=METHODS['equal_width']);ds_var=tk.StringVar();fraction_var=tk.StringVar();metric_var=tk.StringVar(value=METRICS['conf'][0]);target_var=tk.StringVar()
    def combo(row,key,variable):
        ttk.Label(left,text=CONTROL_LABELS[key]).grid(row=row,column=0,sticky='w',pady=(9,3))
        box=ttk.Combobox(left,textvariable=variable,state='readonly',width=26);box.grid(row=row+1,column=0,sticky='ew');return box
    ds_box=combo(3,'dataset',ds_var);fraction_box=combo(5,'fraction',fraction_var);metric_box=combo(9,'metric',metric_var);metric_box.configure(values=[v[0] for v in METRICS.values()])
    target_box=combo(11,'target',target_var)
    method_box=combo(7,'method',method_var);method_box.configure(values=list(METHODS.values()))
    cv=tk.DoubleVar(value=0);bv=tk.DoubleVar(value=0)
    c_label=ttk.Label(left,text=CONTROL_LABELS['clients']);c_label.grid(row=13,column=0,sticky='w',pady=(9,3))
    c_scale=ttk.Scale(left,variable=cv,from_=0,to=1);c_scale.grid(row=14,column=0,sticky='ew')
    b_label=ttk.Label(left,text=CONTROL_LABELS['bins']);b_label.grid(row=15,column=0,sticky='w',pady=(9,3))
    b_scale=ttk.Scale(left,variable=bv,from_=0,to=1);b_scale.grid(row=16,column=0,sticky='ew')
    ttk.Separator(left).grid(row=17,column=0,sticky='ew',pady=10)
    info=tk.StringVar();ttk.Label(left,textvariable=info,wraplength=275,justify='left').grid(row=18,column=0,sticky='nw')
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
            classes=model.store.target_classes(model.ds)
            target_box.configure(values=classes,state='readonly' if classes else 'disabled')
            target_var.set(model.target or '')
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
        if model.method=='difference':messagebox.showinfo('Attribute 明細','請先選擇原始等寬或 Histogram Equalization，查看該方法的單一模型分箱。差值不是一套分箱邊界。',parent=root);return
        if (Path(model.context()['directory'])/'client_bins_index.json').exists():
            from attribute_client_view import show
            show(root,model.context(),model.context,show_scope_note=show_attribute_scope_note)
        else:
            ctx=model.context();show_attribute_bins(root,ctx['name'],ctx['c'],ctx['b'],ctx['seeds'],ctx['records'])
    ttk.Button(buttons,text=BUTTON_LABELS['choose'],command=choose).pack(side='left',expand=True,fill='x',padx=(0,5))
    ttk.Button(buttons,text=BUTTON_LABELS['reload'],command=lambda:load(model.store.directory if model.store else directory)).pack(side='left',expand=True,fill='x')
    ttk.Button(left,text=BUTTON_LABELS['export'],command=export).grid(row=19,column=0,sticky='ew',pady=(10,7))
    ttk.Button(left,text=BUTTON_LABELS['attributes'],command=open_attributes).grid(row=20,column=0,sticky='ew',pady=(0,10))
    ttk.Label(left,text='Coverage 不含預設備援。\nLocal Accuracy 為共同測試集評估。',wraplength=275).grid(row=21,column=0,sticky='w')
    def method_changed(*_):
        model.method=next(k for k,v in METHODS.items() if v==method_var.get());load(model.store.directory if model.store else directory)
    def target_changed(*_):
        # Picking a class is a request to display that class's Target Coverage.
        # It is available directly from the initial conflict-count view as well.
        metric_var.set(METRICS['target'][0]);redraw()
    method_box.bind('<<ComboboxSelected>>',method_changed)
    ds_box.bind('<<ComboboxSelected>>',dataset_changed);fraction_box.bind('<<ComboboxSelected>>',fraction_changed)
    metric_box.bind('<<ComboboxSelected>>',redraw);target_box.bind('<<ComboboxSelected>>',target_changed)
    cv.trace_add('write',redraw);bv.trace_add('write',redraw);canvas.mpl_connect('button_press_event',select_cell)
    root.after(100,lambda:load(directory));root.mainloop()
