"""PRISM conflict explorer: reads external saved-result CSVs, never trains models."""
from __future__ import annotations
import argparse
import sys
from functools import lru_cache
from pathlib import Path

from csv_data import CSVError, load_results
from attribute_bins import load_attribute_bins, show_attribute_bins

DEFAULT_DATA_DIR=Path(__file__).resolve().parent/'data'
METRICS={'conf':('平均衝突組數','Conflicting IF groups','Groups',1),
         'ratio':('平均衝突占比','Conflicting IF / all IF','Percent',100),
         'shared':('平均共用 IF 組數','IF shared across clients','Groups',1),
         'overall':('Overall Coverage','Overall Coverage','Percent',100),
         'target':('Target covarage','Target covarage','Percent',100)}
METRICS.update(shared_ratio=('共用 IF 衝突比例','Conflicting IF / shared IF','Percent',100),
               accuracy=('Global Accuracy','Global Accuracy','Percent',100),
               local_accuracy=('平均 Local Accuracy','Mean Local Accuracy','Percent',100))

CJK_FAMILIES = (
    'Noto Sans CJK TC', 'Noto Sans TC', 'Source Han Sans TC',
    'Microsoft JhengHei', 'Microsoft JhengHei UI', 'PingFang TC',
    'Heiti TC', 'WenQuanYi Micro Hei', 'WenQuanYi Zen Hei',
    'Noto Sans CJK SC', 'Noto Sans CJK JP', 'Noto Sans SC', 'SimHei', 'SimSun',
)

def choose_cjk_family(families):
    """Choose a real installed family; TkDefaultFont is a named font, not a family."""
    available={name.casefold():name for name in families}
    for name in CJK_FAMILIES:
        if name.casefold() in available:
            return available[name.casefold()]
    return None

@lru_cache(maxsize=1)
def configure_plot_font():
    """Rescan system fonts so newly installed fonts work without deleting caches."""
    import matplotlib
    from matplotlib import font_manager, ft2font
    required=set(map(ord,'衝突分析資料訓練測試數量平均組類別選擇範圍共用分箱低高'))
    def usable(path):
        try:
            return required.issubset(ft2font.FT2Font(path).get_charmap())
        except (OSError,RuntimeError):
            return False
    def activate(entry):
        matplotlib.rcParams['font.family']=[entry.name,'DejaVu Sans']
        matplotlib.rcParams['axes.unicode_minus']=False
        matplotlib.rcParams['svg.fonttype']='path'
        return entry.name
    entries=list(font_manager.fontManager.ttflist)
    for family in CJK_FAMILIES:
        for entry in entries:
            if entry.name.casefold()==family.casefold() and usable(entry.fname):
                return activate(entry)
    # A font installed after Matplotlib's cache was created may not be listed yet.
    for path in sorted(font_manager.findSystemFonts(fontext='ttf')):
        try:
            name=font_manager.FontProperties(fname=path).get_name()
            if choose_cjk_family([name]) and usable(path):
                font_manager.fontManager.addfont(path)
                return activate(font_manager.fontManager.ttflist[-1])
        except (OSError,RuntimeError):
            continue
    return None

def configure_tk_font(root):
    from tkinter import font as tkfont
    family=choose_cjk_family(tkfont.families(root=root))
    if family:
        for name in tkfont.names(root=root):
            tkfont.nametofont(name,root=root).configure(family=family)
        tkfont.nametofont('TkDefaultFont',root=root).configure(size=10)
        root.option_add('*Font','TkDefaultFont')
        root.option_add('*TCombobox*Listbox.font',(family,10))
    else:
        family=tkfont.nametofont('TkDefaultFont',root=root).actual('family')
        print('Chinese UI font not found. Ubuntu/WSL: sudo apt install fonts-noto-cjk ; fc-cache -f ; restart the app.',file=sys.stderr)
    return family


def fmt(value,digits=0):
    if value is None:return '未提供'
    if isinstance(value,str):return value
    return f'{value:.{digits}f}'

def metric_stats(record,metric,target_class=None):
    if record is None:return None,None,0
    if metric=='target':
        result=record['targets'].get(target_class,{})
        return result.get('value'),result.get('sd'),result.get('n',0)
    return record.get(metric),record.get(metric+'_sd'),record.get(metric+'_n',0)

def populate_figure(fig,store,ds,c,b,metric,target_class=None,binning_mode='equal_width'):
    from paired_binning_view import load as load_pair,render
    if load_pair(store.directory) is not None:
        return render(fig,store,ds,c,b,metric,binning_mode,target_class,METRICS[metric][0])
    import numpy as np
    from heatmap_layout import decorate_heatmap,display_footer
    chinese=bool(configure_plot_font())
    label,title,unit,factor=METRICS[metric]
    is_coverage=metric in {'overall','target'}
    if chinese:title=label;unit='百分比（%）' if factor==100 else '組數'
    if metric=='target':title+=' ['+str(target_class if target_class is not None else 'class not provided')+']'
    xl='分箱數' if chinese else 'Bins';yl='Client 數量' if chinese else 'Clients'
    cs,bs=store.clients(ds),store.bins(ds)
    def value(record):
        v=metric_stats(record,metric,target_class)[0]
        return np.nan if v is None else v*factor
    def sd(record):
        v=metric_stats(record,metric,target_class)[1]
        return np.nan if v is None else v*factor
    arr=np.array([[value(store.get(ds,ci,bi)) for bi in bs] for ci in cs])
    finite=arr[np.isfinite(arr)];vmax=100 if is_coverage else max(.001,float(finite.max())) if finite.size else 1
    fig.clear()
    gs=fig.add_gridspec(2,2,height_ratios=[1.8,1],left=.09,right=.96,bottom=.09,top=.84,wspace=.30,hspace=.48)
    heat=fig.add_subplot(gs[0,:]);axc=fig.add_subplot(gs[1,0]);axb=fig.add_subplot(gs[1,1])
    import matplotlib
    cmap=matplotlib.colormaps['RdYlGn' if is_coverage else 'RdYlGn_r'].copy();cmap.set_bad('#dfe3e8')
    im=heat.imshow(np.ma.masked_invalid(arr),origin='lower',aspect='auto',vmin=0,vmax=vmax,cmap=cmap)
    def ticks(values,maximum=20):
        indices=list(range(len(values))) if len(values)<=maximum else sorted(set(np.linspace(0,len(values)-1,maximum).round().astype(int)))
        return indices,['N/A' if values[i] is None else str(values[i]) for i in indices]
    heat.set_xticks(*ticks(bs),fontsize=9);heat.set_yticks(*ticks(cs));heat.set_xlabel(xl);heat.set_ylabel(yl)
    counts=[[metric_stats(store.get(ds,ci,bi),metric,target_class)[2] for bi in bs] for ci in cs]
    decorate_heatmap(fig,heat,im,arr,counts,cs,bs,c,b,'equal_width',store.names[ds]+' | '+title)
    fig.colorbar(im,ax=heat,pad=.015,fraction=.025,label=unit)
    def trend(ax,options,fetch,current,xlabel,title):
        rows=[fetch(x) for x in options];x=np.array(options,dtype=float)
        y=np.array([value(q) for q in rows]);s=np.array([sd(q) for q in rows])
        ax.plot(x,y,'o-',color='#1768ac',markersize=3.5,linewidth=1.8)
        ax.fill_between(x,np.maximum(0,y-s),np.minimum(100,y+s) if is_coverage else y+s,color='#1768ac',alpha=.10,linewidth=0)
        selected_row=fetch(current)
        if np.isfinite(value(selected_row)):ax.scatter([current],[value(selected_row)],color='#111111',edgecolor='white',linewidth=1,s=60,zorder=5)
        ax.set_title(title,loc='left',fontsize=11);ax.set_xlabel(xlabel);ax.set_ylabel(unit)
        ax.set_xticks([options[i] for i in ticks(options,10)[0]]);ax.set_ylim(bottom=0);ax.grid(axis='y',alpha=.18)
        if is_coverage:ax.set_ylim(0,100)
    trend(axc,cs,lambda ci:store.get(ds,ci,b),c,yl,('固定分箱數 = ' if chinese else 'Fixed bins = ')+('N/A' if b is None else str(b)))
    if bs==[None]:
        axb.axis('off');axb.text(.5,.6,'不進行額外分箱' if chinese else 'Bins are not applied',ha='center',transform=axb.transAxes,fontsize=13)
        axb.text(.5,.35,'保留原始類別／離散值。' if chinese else 'Original discrete features are preserved.',ha='center',transform=axb.transAxes,fontsize=10)
    else:trend(axb,bs,lambda bi:store.get(ds,c,bi),b,xl,('固定 Client 數量 = ' if chinese else 'Fixed clients = ')+str(c))
    for ax in [heat,axc,axb]:ax.spines['top'].set_visible(False);ax.spines['right'].set_visible(False)
    footer='灰格為缺資料／無有效分母｜綠色低值、紅色高值｜陰影為樣本標準差，非信賴區間' if chinese else 'Gray = missing / undefined | Green = low; red = high | Band = sample SD, not CI'
    if is_coverage:
        footer='灰格為未提供／無有效分母｜紅色低值、綠色高值；固定 0–100%｜陰影為樣本 SD（截至 0–100%）' if chinese else 'Gray = not provided / undefined | Red = low; green = high (0–100%) | SD band clipped to 0–100%'
    display_footer(fig,footer)
    return heat

def launch(directory,initial_binning_mode='equal_width'):
    try:
        import tkinter as tk
        from tkinter import ttk,filedialog,messagebox
    except ImportError:raise SystemExit('Tkinter is missing. Ubuntu/WSL: install the matching python3-tk package.')
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    try:root=tk.Tk()
    except tk.TclError as e:raise SystemExit('A desktop display is required (Windows Python or WSLg).\n'+str(e))
    family=configure_tk_font(root);plotfont=configure_plot_font()
    print('Tkinter font:',family,'| Matplotlib Chinese font:',plotfont or 'not found; English chart fallback')
    root.title('PRISM 衝突與 Coverage 分析');root.geometry('1360x940');root.minsize(900,640);root.configure(bg='#edf2f6')
    root.rowconfigure(0,weight=1);root.columnconfigure(1,weight=1)
    style=ttk.Style(root)
    if 'clam' in style.theme_names():style.theme_use('clam')
    style.configure('TFrame',background='#f5f8fb');style.configure('TLabel',background='#f5f8fb',foreground='#19364b',font=(family,10))
    style.configure('Title.TLabel',font=(family,17,'bold'));style.configure('Sub.TLabel',foreground='#536b7b',font=(family,9))
    style.configure('TButton',font=(family,10))
    outer=ttk.Frame(root,width=325);outer.grid(row=0,column=0,sticky='ns');outer.grid_propagate(False)
    outer.rowconfigure(0,weight=1);outer.columnconfigure(0,weight=1)
    scroll=tk.Canvas(outer,width=305,highlightthickness=0,bg='#f5f8fb');scroll.grid(row=0,column=0,sticky='nsew')
    scrollbar=ttk.Scrollbar(outer,orient='vertical',command=scroll.yview);scrollbar.grid(row=0,column=1,sticky='ns');scroll.configure(yscrollcommand=scrollbar.set)
    left=ttk.Frame(scroll,padding=(18,18));window=scroll.create_window((0,0),window=left,anchor='nw');left.columnconfigure(0,weight=1)
    left.bind('<Configure>',lambda e:scroll.configure(scrollregion=scroll.bbox('all')))
    scroll.bind('<Configure>',lambda e:scroll.itemconfigure(window,width=e.width))
    def wheel(event):
        if outer.winfo_rootx()<=event.x_root<outer.winfo_rootx()+outer.winfo_width():
            delta=-1 if getattr(event,'num',None)==4 else 1 if getattr(event,'num',None)==5 else -int(event.delta/120)
            if delta:scroll.yview_scroll(delta,'units')
    root.bind_all('<MouseWheel>',wheel,add='+');root.bind_all('<Button-4>',wheel,add='+');root.bind_all('<Button-5>',wheel,add='+')
    right=ttk.Frame(root);right.grid(row=0,column=1,sticky='nsew');right.rowconfigure(0,weight=1);right.columnconfigure(0,weight=1)
    ttk.Label(left,text='衝突與 Coverage',style='Title.TLabel').grid(row=0,column=0,sticky='w')
    source_var=tk.StringVar(value='尚未載入 CSV')
    ttk.Label(left,textvariable=source_var,style='Sub.TLabel',wraplength=270,justify='left').grid(row=1,column=0,sticky='w',pady=(5,8))
    buttons=ttk.Frame(left);buttons.grid(row=2,column=0,sticky='ew')
    ds_var=tk.StringVar();metric_var=tk.StringVar(value=METRICS['conf'][0]);cv=tk.DoubleVar(value=0);bv=tk.DoubleVar(value=0)
    ttk.Label(left,text='資料集').grid(row=3,column=0,sticky='w',pady=(12,4))
    ds_box=ttk.Combobox(left,textvariable=ds_var,state='readonly',font=(family,10),width=26);ds_box.grid(row=4,column=0,sticky='ew')
    ttk.Label(left,text='顯示指標').grid(row=5,column=0,sticky='w',pady=(10,4))
    metric_box=ttk.Combobox(left,textvariable=metric_var,values=[v[0] for v in METRICS.values()],state='readonly',font=(family,10));metric_box.grid(row=6,column=0,sticky='ew')
    target_var=tk.StringVar()
    ttk.Label(left,text='Target 類別（Target covarage 使用）').grid(row=7,column=0,sticky='w',pady=(10,4))
    target_box=ttk.Combobox(left,textvariable=target_var,state='disabled',font=(family,10));target_box.grid(row=8,column=0,sticky='ew')
    c_label=ttk.Label(left,text='Client 數量');c_label.grid(row=9,column=0,sticky='w',pady=(12,2))
    c_scale=ttk.Scale(left,variable=cv,from_=0,to=1);c_scale.grid(row=10,column=0,sticky='ew')
    b_label=ttk.Label(left,text='分箱數');b_label.grid(row=11,column=0,sticky='w',pady=(12,2))
    b_scale=ttk.Scale(left,variable=bv,from_=0,to=1);b_scale.grid(row=12,column=0,sticky='ew')
    ttk.Separator(left).grid(row=13,column=0,sticky='ew',pady=12)
    info=tk.StringVar(value='選擇包含兩份 CSV 的資料夾。')
    ttk.Label(left,textvariable=info,justify='left',wraplength=270).grid(row=14,column=0,sticky='nw')
    ttk.Label(left,text='Coverage 只計明確規則命中，不含預設備援。\nTarget 使用 THEN 為所選類別的規則。\n灰格表示未提供／無有效分母。\nLocal 為摘要，非逐 client ID 明細。',style='Sub.TLabel',wraplength=270,justify='left').grid(row=15,column=0,sticky='w',pady=12)
    fig=Figure(figsize=(9.5,8),dpi=100,facecolor='white');canvas=FigureCanvasTkAgg(fig,master=right);canvas.get_tk_widget().grid(row=0,column=0,sticky='nsew')
    state={'store':None,'directory':Path(directory),'dataset':None,'c':5,'b':7,'heat':None,'pending':None,'updating':False}
    from paired_binning_view import MODES
    binning_var=tk.StringVar(value=next((label for label,mode in MODES.items() if mode==initial_binning_mode),'等寬'))
    binning_label=ttk.Label(left,text='分箱比較');binning_label.grid(row=19,column=0,sticky='w',pady=(8,3))
    binning_box=ttk.Combobox(left,textvariable=binning_var,values=['等寬','等頻','配對差值'],state='disabled')
    binning_box.grid(row=20,column=0,sticky='ew')
    fraction_var=tk.StringVar()
    fraction_label=ttk.Label(left,text='訓練比例');fraction_label.grid(row=21,column=0,sticky='w',pady=(8,3))
    fraction_box=ttk.Combobox(left,textvariable=fraction_var,values=['50%','60%','70%','80%'],state='disabled')
    fraction_box.grid(row=22,column=0,sticky='ew')
    def dataset():
        store=state['store']
        return store.datasets[ds_box.current()] if store and ds_box.current()>=0 else None
    def selection():
        from heatmap_layout import index_from_position
        ds=dataset();store=state['store'];cs=store.clients(ds);bs=store.bins(ds)
        return ds,cs[index_from_position(cv.get(),len(cs))],bs[index_from_position(bv.get(),len(bs))]
    def redraw():
        if state['store'] is None or state['updating']:return
        state['updating']=True
        try:
            ds,c,b=selection();store=state['store'];r=store.get(ds,c,b)
            cv.set(store.clients(ds).index(c));bv.set(store.bins(ds).index(b))
            metric=next(k for k,v in METRICS.items() if v[0]==metric_var.get())
            from paired_binning_view import load as load_pair,MODES,cell_text
            comparison=load_pair(state['directory']);mode=MODES[binning_var.get()] if comparison else 'equal_width'
            signature=(str(state['directory']),ds,c,b,metric,target_var.get(),mode)
            if state.get('render_signature')==signature:return
            classes=store.target_classes(ds)
            target_box.configure(state='readonly' if metric=='target' and classes else 'disabled')
            c_label.config(text=f'Client 數量：{c}');b_label.config(text='分箱數：N/A（不分箱）' if b is None else f'分箱數：{b}')
            if r is None:info.set(f'C={c}，bins={"N/A" if b is None else b}\n\n尚無此組合的成功模型資料。\n\n請先跑完實驗、更新兩份 CSV，\n再按「重新載入」。')
            else:
                conflict_text=f'{fmt(r["conf"],2)} ± {fmt(r["conf_sd"],2)} 組' if r['conf_sd'] is not None else f'{fmt(r["conf"],2)} 組（SD 不適用）'
                ratio_text='不適用' if r['ratio'] is None else f'{r["ratio"]*100:.2f}%'
                def coverage_text(kind):
                    avg,sd,n=metric_stats(r,kind,target_var.get())
                    if avg is None:return '未提供／無有效分母'
                    return f'{avg*100:.2f}%'+(f' ± {sd*100:.2f} pp' if sd is not None else '')+f'（{n}/{r["n"]} seeds）'
                info.set(f'設定：C={c}，bins={"N/A" if b is None else b}\n有效 seeds：{metric_stats(r,metric,target_var.get())[2]}\n\n'
                    f'平均衝突：{conflict_text}\n'
                    f'平均衝突占比：{ratio_text}\n'
                    f'平均共用 IF：{fmt(r["shared"],2)} 組\n\n'
                    f'Overall Coverage：\n{coverage_text("overall")}\n'
                    f'Target covarage [{target_var.get() or "未提供類別"}]：\n{coverage_text("target")}\n\n'
                    f'原始／清理後：{fmt(r["orig"])}／{fmt(r["clean"])}\n'
                    f'訓練／測試：{fmt(r["train"])}／{fmt(r["test"])}\n'
                    f'Local 筆數：{fmt(r["localmin"])}～{fmt(r["localmax"])}\n'
                    f'Local 平均：{fmt(r["localmean"],2)} 筆\n'
                    f'Local 類別數：{fmt(r["classesmin"])}～{fmt(r["classesmax"])}')
            if comparison:info.set(cell_text(comparison,ds,c,b,metric,mode,target_var.get() or None)+'\n\nAttribute／Client明細仍為等寬原模型；等頻逐Client數據見此批次Local Accuracy表。')
            state.update(dataset=ds,c=c,b=b,heat=populate_figure(fig,store,ds,c,b,metric,target_var.get() or None,mode));canvas.draw()
            state['render_signature']=signature
        finally:state['updating']=False
    def schedule(*_):
        # One event commits labels, details, frame, curves and the discrete thumb together.
        if not state['updating'] and state['store'] is not None:redraw()
    def configure_controls():
        ds=dataset()
        if ds is None:return
        state['updating']=True
        cs=state['store'].clients(ds);bs=state['store'].bins(ds)
        classes=state['store'].target_classes(ds);old_target=target_var.get()
        target_box.configure(values=classes)
        target_var.set(old_target if old_target in classes else classes[0] if classes else '')
        c,b=state['store'].nearest(ds,state['c'],state['b'])
        c_scale.configure(to=max(1,len(cs)-1),state='normal' if len(cs)>1 else 'disabled');cv.set(cs.index(c))
        b_scale.configure(to=max(1,len(bs)-1),state='normal' if len(bs)>1 else 'disabled');bv.set(bs.index(b))
        state['updating']=False;schedule()
    def load(directory):
        try:
            new=load_results(directory)
            attribute_data=load_attribute_bins(new.directory, new)
        except (CSVError,OSError) as e:
            messagebox.showerror('CSV 載入失敗',str(e)+'\n\n目前已載入的資料不會被替換。',parent=root)
            return
        # Replace the active state only after both complete CSVs pass validation.
        old=state['dataset'];state.update(store=new,directory=new.directory,attribute_data=attribute_data,render_signature=None)
        from paired_binning_view import load as load_pair
        comparison=load_pair(new.directory)
        if comparison and old is None:
            state.update(c=10,b=7)
        binning_box.configure(state='readonly' if comparison else 'disabled')
        if not comparison:binning_var.set('等寬')
        fraction_box.configure(state='readonly' if comparison else 'disabled')
        if comparison:fraction_var.set(f'{comparison.fraction:.0%}')
        labels=[new.names[ds]+(' ['+ds+']' if list(new.names.values()).count(new.names[ds])>1 else '') for ds in new.datasets]
        ds_box.configure(values=labels);ds_box.current(new.datasets.index(old) if old in new.datasets else new.datasets.index('pima') if 'pima' in new.datasets else 0)
        source_var.set(f'{len(new.index)} 個設定／{new.metadata["models"]} 個成功模型\n來源：{new.directory.name}')
        root.title('PRISM 衝突與 Coverage 分析 — '+str(new.directory))
        print('CSV folder:',new.directory,'| models SHA:',new.metadata['models_sha256'],'| summary SHA:',new.metadata['summary_sha256'])
        configure_controls()
    def choose():
        path=filedialog.askdirectory(parent=root,title='選擇含 models.csv 與 summary_by_configuration.csv 的資料夾',initialdir=str(state['directory']))
        if path:load(path)
    def select_cell(event):
        if event.inaxes is not state['heat'] or event.xdata is None or event.ydata is None:return
        ds=dataset();cs=state['store'].clients(ds);bs=state['store'].bins(ds)
        from heatmap_layout import index_from_position
        state['updating']=True
        try:
            cv.set(index_from_position(event.ydata,len(cs)));bv.set(index_from_position(event.xdata,len(bs)))
        finally:state['updating']=False
        schedule()
    def export():
        if state['store'] is None:return
        path=filedialog.asksaveasfilename(parent=root,defaultextension='.png',filetypes=[('PNG','*.png'),('SVG','*.svg')])
        if path:
            try:fig.savefig(path,dpi=300,facecolor='white')
            except Exception as e:messagebox.showerror('無法匯出',str(e),parent=root)
    def open_attributes():
        if state['store'] is None:
            return
        if (state['directory']/'client_bins_index.json').exists() or (state['directory']/'multivariate_link.json').exists():
            from attribute_client_view import show
            def context():
                ds,c,b=selection();store=state['store'];model=store.get(ds,c,b);seeds=model['seeds'] if model else []
                return dict(directory=str(state['directory']),dataset=ds,name=store.names[ds],c=c,b=b,seeds=seeds,
                    identity=(str(state['directory']),ds,c,b,tuple(seeds)),
                    records={s:state['attribute_data'][(ds,c,b,s)] for s in seeds if (ds,c,b,s) in state['attribute_data']})
            show(root,context(),context)
            return
        ds,c,b=selection()
        store=state['store']
        model=store.get(ds,c,b)
        seeds=model['seeds'] if model else []
        data=state['attribute_data']
        records={seed:data[(ds,c,b,seed)] for seed in seeds if (ds,c,b,seed) in data}
        show_attribute_bins(root,store.names[ds],c,b,seeds,records)
    ttk.Button(buttons,text='選擇資料夾',command=choose).pack(side='left',expand=True,fill='x',padx=(0,5))
    ttk.Button(buttons,text='重新載入',command=lambda:load(state['directory'])).pack(side='left',expand=True,fill='x')
    ttk.Button(left,text='匯出目前圖表',command=export).grid(row=16,column=0,sticky='ew',pady=(0,10))
    ttk.Button(left,text='Attribute 分箱明細',command=open_attributes).grid(row=17,column=0,sticky='ew',pady=(0,10))
    def open_regression():
        if state['store'] is not None:
            from regression_view import show_regression
            show_regression(root,state['directory'],dataset())
    ttk.Button(left,text='迴歸分析',command=open_regression).grid(row=18,column=0,sticky='ew',pady=(0,10))
    ds_box.bind('<<ComboboxSelected>>',lambda e:configure_controls());metric_box.bind('<<ComboboxSelected>>',schedule)
    target_box.bind('<<ComboboxSelected>>',schedule)
    binning_box.bind('<<ComboboxSelected>>',schedule)
    def fraction_change(*_):
        percent=int(fraction_var.get().rstrip('%'));load(state['directory'].parent/f'train_{percent}')
    fraction_box.bind('<<ComboboxSelected>>',fraction_change)
    # Put the two new controls immediately after Dataset; retain the old controls.
    new_controls={binning_label,binning_box,fraction_label,fraction_box}
    for widget in left.winfo_children():
        grid=widget.grid_info()
        if grid and widget not in new_controls and int(grid['row'])>=5:widget.grid_configure(row=int(grid['row'])+4)
    for row,widget in enumerate([binning_label,binning_box,fraction_label,fraction_box],5):widget.grid_configure(row=row)
    def open_paired_clients():
        if state['store'] is not None:
            from paired_binning_view import show_client_accuracy
            ds,c,b=selection();show_client_accuracy(root,state['directory'],ds,c,b)
    ttk.Button(left,text='等寬／等頻逐 Client Accuracy',command=open_paired_clients).grid(row=23,column=0,sticky='ew',pady=(0,10))
    cv.trace_add('write',schedule);bv.trace_add('write',schedule)
    canvas.mpl_connect('button_press_event',select_cell)
    root.after(100,lambda:load(directory))
    root.mainloop()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir',type=Path,default=DEFAULT_DATA_DIR)
    parser.add_argument('--self-check',action='store_true');parser.add_argument('--font-check',action='store_true')
    parser.add_argument('--preview',type=Path);parser.add_argument('--dataset');parser.add_argument('--clients',type=int);parser.add_argument('--bins',type=int)
    parser.add_argument('--metric',choices=list(METRICS),default='conf');parser.add_argument('--target-class')
    args=parser.parse_args()
    if args.font_check:
        print('Matplotlib Chinese font:',configure_plot_font() or 'NOT FOUND. Install fonts-noto-cjk and restart.');return
    if args.self_check or args.preview:
        try:store=load_results(args.data_dir)
        except CSVError as e:raise SystemExit(str(e))
        if args.self_check:
            print(f'PASS: {len(store.datasets)} datasets, {len(store.index)} configurations, {store.metadata["models"]} successful models. CSV means, SD, seed counts and data volumes reconciled.')
            for ds in store.datasets:print(ds,'clients=',store.clients(ds),'bins=',store.bins(ds))
            print('Overall Coverage models:',store.metadata['overall_models'],'| Target covarage models:',store.metadata['target_models'])
        if args.preview:
            import matplotlib
            matplotlib.use('Agg')
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            ds=args.dataset or ('pima' if 'pima' in store.datasets else store.datasets[0])
            if ds not in store.datasets:raise SystemExit('Unknown dataset: '+ds)
            c,b=store.nearest(ds,args.clients if args.clients is not None else 5,args.bins if args.bins is not None else 7)
            classes=store.target_classes(ds);target=args.target_class or (classes[0] if classes else None)
            if args.target_class and args.target_class not in classes:raise SystemExit('Unknown target class: '+args.target_class)
            fig=Figure(figsize=(11,8),dpi=160,facecolor='white');FigureCanvasAgg(fig);populate_figure(fig,store,ds,c,b,args.metric,target)
            fig.savefig(args.preview,dpi=160);print(args.preview)
    else:launch(args.data_dir)

if __name__=='__main__':main()
