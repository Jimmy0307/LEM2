"""Display immutable postprocessed regression evidence; never fit in the viewer."""
import csv,json,math
from pathlib import Path
import numpy as np
from csv_data import CSVError

def read_json(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def load_regression(directory):
    directory=Path(directory);link=directory/'regression_link.json'
    if not link.exists():return None
    meta=read_json(link);root=Path(meta['analysis_root'])
    manifest=read_json(root/'regression_manifest.json')
    import hashlib
    for filename,h in manifest['files'].items():
        if hashlib.sha256((root/filename).read_bytes()).hexdigest()!=h:raise CSVError('迴歸檔案指紋不符：'+filename)
    results=read_json(root/'regression/regression_results.json')
    with (root/'model_analysis.csv').open(encoding='utf-8-sig') as f:
        rows=[r for r in csv.DictReader(f) if r['batch_id']==meta['batch_id']]
    return dict(root=root,batch_id=meta['batch_id'],default_fraction=meta['train_fraction'],rows=rows,
                results=[r for r in results if r['batch_id']==meta['batch_id']])

def select_result(data,dataset,fraction):
    return next((r for r in data['results'] if r['dataset']==dataset and str(r['train_fraction'])==str(fraction)
                 and r['extension']=='nonempty_bins_cv'),None)

def populate_regression_figure(fig,data,dataset,fraction):
    fig.clear();ax=fig.add_subplot(121);other=fig.add_subplot(122)
    result=select_result(data,dataset,fraction)
    selected=[r for r in data['rows'] if r['dataset']==dataset and (str(fraction)=='ALL' or str(r['train_fraction'])==str(fraction))]
    points=[]
    for r in selected:
        try:x=float(r['nonempty_bins_cv']);y=float(r['conflict_groups']);c=int(r['clients'])
        except (ValueError,KeyError,TypeError):continue
        if math.isfinite(x) and math.isfinite(y):points.append((x,y,c))
    if points:
        a=np.asarray(points);sc=ax.scatter(a[:,0],a[:,1],c=a[:,2],s=8,alpha=.25,cmap='viridis')
        fig.colorbar(sc,ax=ax,label='Clients')
    else:ax.text(.5,.5,'No numeric-bin CV available',ha='center',transform=ax.transAxes)
    ax.set(xlabel='Occupied numeric-bin count CV',ylabel='Conflicting complete IF groups',title=f'{dataset} | train={fraction} | raw model rows')
    if result and result.get('leave_seed_out_summary'):
        score=result['leave_seed_out_summary']['MAE'];a=score['baseline_seed_mean'];b=score['extended_seed_mean']
        other.bar(['Baseline','+ bin-count CV'],[a,b],color=['#64748b','#0e7490'])
        other.set(ylabel='MAE (conflict groups)',title=f'Whole-seed holdout: {score["valid_seeds"]} seeds')
        for j,v in enumerate([a,b]):other.text(j,v,f'{v:.4f}',ha='center',va='bottom')
    else:other.text(.5,.5,(result or {}).get('status','No verified regression evidence'),ha='center',va='center',wrap=True,transform=other.transAxes)
    fig.suptitle('Descriptive association; repeated settings are not independent patients',fontsize=10)
    fig.tight_layout(rect=[0,0,1,.95]);return result

def describe(result):
    if not result:return '此設定沒有已驗證的迴歸結果。'
    r=result;lines=[f'狀態：{r["status"]}',f'有效模型：{r["effective_models"]}／{r["input_models"]}；seed 數：{r["seed_count"]}',
        f'缺資料排除：{r["excluded_models"]}；原因：{r.get("exclusions_by_reason",{})}',
        'Coverage 缺失不排除主迴歸；IQR 缺失不排除箱數 CV 迴歸。']
    if r.get('family'):
        lines.extend([f'計數模型：{r["family"]}；固定控制：{r.get("constant_controls",{})}',
            f'箱數 CV 增加 0.1，估計預期衝突數乘以 {r["cv_increase_0_1_ratio"]:.4f}（{r["cv_increase_0_1_percent"]:+.2f}%）',
            f'基準／擴充 Pearson 離散：{r["baseline"]["pearson_dispersion"]:.3f}／{r["extended"]["pearson_dispersion"]:.3f}',
            f'AIC 擴充減基準：{r["AIC_extended_minus_baseline"]:.2f}（描述性）'])
        if r.get('leave_seed_out_summary'):
            s=r['leave_seed_out_summary']['MAE'];lines.append(f'留出 seed MAE：{s["baseline_seed_mean"]:.4f} → {s["extended_seed_mean"]:.4f}；改善 {s["improved_seeds"]}/{s["valid_seeds"]} seeds')
    lines.extend(['只有五個 seed 區塊；不提供將設定列當獨立重複的顯著性結論。',
                  '散點是未調整原始模型列；迴歸另控制 client 數、訓練量、平均非空箱數及已見 seed。'])
    return '\n'.join(lines)

def show_regression(root,directory,initial_dataset=None):
    if (Path(directory)/'multivariate_link.json').exists():
        from multivariate_view import show
        return show(root,directory,initial_dataset)
    import tkinter as tk
    from tkinter import ttk,messagebox
    try:data=load_regression(directory)
    except (OSError,ValueError,KeyError) as e:messagebox.showerror('迴歸分析',str(e),parent=root);return
    if data is None:
        messagebox.showinfo('迴歸分析','這個舊資料夾沒有 regression_link.json。請選擇本次補算結果中的 views／批次／train_XX 資料夾。原熱力圖與 Coverage 仍可使用。',parent=root);return
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    win=tk.Toplevel(root);win.title('衝突迴歸分析');win.geometry('1200x850')
    bar=ttk.Frame(win,padding=10);bar.pack(fill='x')
    ds=tk.StringVar();fraction=tk.StringVar();datasets=sorted({r['dataset'] for r in data['results']})
    ttk.Label(bar,text='Dataset').pack(side='left');db=ttk.Combobox(bar,textvariable=ds,values=datasets,state='readonly',width=20);db.pack(side='left',padx=8)
    ttk.Label(bar,text='訓練比例（ALL＝同批次四比例）').pack(side='left');fb=ttk.Combobox(bar,textvariable=fraction,state='readonly',width=10);fb.pack(side='left',padx=8)
    ds.set(initial_dataset if initial_dataset in datasets else datasets[0])
    fig=Figure(figsize=(10,5),dpi=100);canvas=FigureCanvasTkAgg(fig,master=win);canvas.get_tk_widget().pack(fill='both',expand=True)
    text=tk.Text(win,height=13,wrap='word');text.pack(fill='x',padx=12,pady=10)
    def draw(*_):
        result=populate_regression_figure(fig,data,ds.get(),fraction.get());canvas.draw_idle()
        text.configure(state='normal');text.delete('1.0','end');text.insert('1.0',describe(result));text.configure(state='disabled')
    def choices(*_):
        values=list(dict.fromkeys(str(r['train_fraction']) for r in data['results'] if r['dataset']==ds.get()))
        fb.configure(values=values);preferred=str(data['default_fraction']);fraction.set(preferred if preferred in values else values[0]);draw()
    db.bind('<<ComboboxSelected>>',choices);fb.bind('<<ComboboxSelected>>',draw);choices()
