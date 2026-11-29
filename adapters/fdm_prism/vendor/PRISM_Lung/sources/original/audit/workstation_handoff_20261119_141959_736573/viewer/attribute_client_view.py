"""Read saved, independently validated per-client counts; no bin fitting in UI."""
import csv,gzip,hashlib,json
from functools import lru_cache
from pathlib import Path
from csv_data import CSVError

@lru_cache(maxsize=8)
def index(path,mtime):
    rows=json.loads(Path(path).read_text())
    return {(r['dataset'],int(r['clients']),None if str(r['bins']) in {'NA','N/A',''} else int(r['bins']),int(r['seed'])):r for r in rows}

def load_client_record(directory,dataset,c,b,seed):
    file=Path(directory)/'client_bins_index.json'
    rec=index(str(file),file.stat().st_mtime_ns).get((dataset,c,b,seed)) if file.exists() else None
    if rec is None:
        models=Path(directory)/'models.csv'
        if not models.exists():return None
        with models.open(encoding='utf-8-sig') as f:
            row=next((r for r in csv.DictReader(f) if r['dataset']==dataset and int(r['clients'])==c and int(r['seed'])==seed and (None if r['bins'] in {'','NA','N/A'} else int(r['bins']))==b),None)
        if not row:return None
        sizes=json.loads(row['client_sizes']) if row.get('client_sizes') else None
        saved=Path(row.get('source_run','MISSING'))/'clients.json'
        records=json.loads(saved.read_text()) if saved.is_file() else None
        if records:
            sizes=[r['training_rows'] for r in records];ids=[r['client_id'] for r in records]
        elif sizes:ids=list(range(len(sizes)))
        else:return None
        assert len(sizes)==c and sum(sizes)==int(row['train_rows'])
        return dict(client_ids=ids,client_sizes=sizes,train_rows=sum(sizes),client_id_verified=bool(records),counts={},missing_counts={})
    p=Path(rec['path'])
    if hashlib.sha256(p.read_bytes()).hexdigest()!=rec['sha256']:raise CSVError('Client 明細檔 hash 不一致：'+str(p))
    with gzip.open(p,'rt',encoding='utf-8') as f:value=json.load(f)
    assert len(value['client_ids'])==len(value['client_sizes'])==c
    assert sum(value['client_sizes'])==value['train_rows']
    for name,counts in value['counts'].items():
        assert len(counts)==c
        for j,row in enumerate(counts):assert sum(row)+value['missing_counts'][name][j]==value['client_sizes'][j]
    return value

def selected_counts(record,attribute,client_id=None):
    """Shared by UI and headless tests. Global/client bins have identical order."""
    matrix=record['counts'][attribute]
    if client_id is None:return [sum(v) for v in zip(*matrix)],sum(record['missing_counts'][attribute])
    j=record['client_ids'].index(client_id);return matrix[j],record['missing_counts'][attribute][j]

def show(root,initial,provider=None,show_scope_note=True):
    import tkinter as tk
    from tkinter import ttk,messagebox
    from attribute_bins import summarize
    win=tk.Toplevel(root);win.title('Attribute 分箱明細／逐 Client');win.geometry('1220x900')
    header=tk.StringVar();summary=tk.StringVar();info=tk.StringVar()
    ttk.Label(win,textvariable=header,font=('TkDefaultFont',13,'bold')).pack(anchor='w',padx=12,pady=10)
    bar=ttk.Frame(win);bar.pack(fill='x',padx=12)
    ttk.Label(bar,text='Seed').pack(side='left');seed=ttk.Combobox(bar,state='readonly',width=8);seed.pack(side='left',padx=8)
    ttk.Label(bar,text='統計範圍').pack(side='left');scope=ttk.Combobox(bar,state='readonly',width=25);scope.pack(side='left',padx=8)
    def tree(headings,height):
        t=ttk.Treeview(win,columns=list(range(len(headings))),show='headings',height=height)
        for j,name in enumerate(headings):t.heading(j,text=name);t.column(j,width=190,stretch=True)
        t.pack(fill='both',expand=True,padx=12,pady=4);return t
    allocations=tree(['Client ID（0起算）／分配順序','實際訓練筆數','占本次訓練集比例','測試正確／測試總筆數','Local Accuracy'],5)
    ttk.Label(win,textvariable=info).pack(anchor='w',padx=12)
    local_summary=tk.StringVar();ttk.Label(win,textvariable=local_summary,wraplength=1150).pack(anchor='w',padx=12,pady=3)
    ttk.Label(win,textvariable=summary,wraplength=1150).pack(anchor='w',padx=12,pady=5)
    top=tree(['Attribute（全域邊界固定）','類型','區間／類別數','所選範圍非空數'],8)
    bottom=tree(['箱序','全域端點／類別','箱寬（依座標）','所選範圍筆數','原始數值對應區間（HE）'],8)
    state={'context':initial,'attrs':[],'record':None}
    def details(*_):
        bottom.delete(*bottom.get_children());sel=top.selection()
        if not sel:return
        a=state['attrs'][int(sel[0])];rec=state['record'];cid=None if scope.current()==0 else rec['client_ids'][scope.current()-1] if rec else None
        if rec and a['name'] in rec['counts']:counts,miss=selected_counts(rec,a['name'],cid)
        elif scope.current()==0:counts,miss=a['counts'],0
        else:info.set('逐 Client 索引／分箱未提供');return
        if rec:
            if a['name'] in rec['counts']:assert [sum(v) for v in zip(*rec['counts'][a['name']])]==a['counts']
            total=rec['train_rows'] if cid is None else rec['client_sizes'][rec['client_ids'].index(cid)]
            info.set(f'本次訓練總筆數：{rec["train_rows"]}；目前範圍有效筆數：{sum(counts)}；缺值：{miss}；資料量：{total}')
            if not rec['counts']:info.set(info.get()+'；逐 Client 分箱未提供，沒有分攤全域筆數。')
        is_cdf=a.get('coordinate','').startswith('CDF')
        bottom.heading(1,text='CDF 區間 u=F_train(x)' if is_cdf else '原始數值端點／類別')
        bottom.heading(2,text='CDF 單位箱寬' if is_cdf else '原始單位箱寬')
        if is_cdf:info.set(info.get()+'；CDF 僅由訓練列估計。原始值完整 unique／累積比例已保存；相對箱寬 CV 不適用。')
        for j,(label,n) in enumerate(zip(a['labels'],counts)):
            width='N/A' if a['widths'] is None else f'{a["widths"][j]:.6g}'
            bottom.insert('','end',values=(j+1,label,width,n,a['raw_labels'][j] if a.get('raw_labels') else 'N/A'))
    def distribution(*_):
        selected=top.selection();keep=selected[0] if selected else '0';top.delete(*top.get_children())
        for j,a in enumerate(state['attrs']):
            rec=state['record'];cid=None if scope.current()==0 or rec is None else rec['client_ids'][scope.current()-1]
            counts=selected_counts(rec,a['name'],cid)[0] if rec and a['name'] in rec['counts'] else a['counts']
            top.insert('','end',iid=str(j),values=(a['name'],'數值' if a['widths'] is not None else '類別',len(counts),sum(v>0 for v in counts)))
        if state['attrs']:top.selection_set(keep if top.exists(keep) else '0')
        details()
    def update(*_):
        ctx=state['context'];s=int(seed.get());state['attrs']=ctx['records'].get(s,[])
        try:state['record']=load_client_record(ctx['directory'],ctx['dataset'],ctx['c'],ctx['b'],s)
        except (OSError,ValueError,AssertionError) as e:messagebox.showerror('Client 明細驗證失敗',str(e),parent=win);state['record']=None
        allocations.delete(*allocations.get_children());rec=state['record']
        from local_accuracy_view import load as load_accuracy,summary as accuracy_summary
        try:
            accuracy=load_accuracy(ctx['directory'],ctx['dataset'],ctx['c'],ctx['b'],s)
            if accuracy and rec and accuracy.get('test_sha256'):
                assert accuracy['test_sha256']==rec['test_sha256'],'Local Accuracy與分箱使用不同測試集'
                assert accuracy['train_fraction']==rec['train_fraction'],'Local Accuracy與分箱使用不同訓練比例'
                sizes=dict(zip(rec['client_ids'],rec['client_sizes']))
                assert all(m['client_id'] in sizes and m['training_rows']==sizes[m['client_id']] for m in accuracy['local_metrics']),'Local Accuracy的Client ID／訓練筆數不符'
        except (OSError,ValueError,AssertionError) as e:
            accuracy=None;local_summary.set('Local Accuracy：N/A，證據核對失敗：'+str(e))
        else:local_summary.set(accuracy_summary(accuracy,ctx['c']))
        metrics={m['client_id']:m for m in accuracy.get('local_metrics',[])} if accuracy else {}
        if rec:
            for j,(cid,n) in enumerate(zip(rec['client_ids'],rec['client_sizes'])):
                label=cid if rec.get('client_id_verified') else f'分配順序 {j}'
                m=metrics.get(cid,{}) if rec.get('client_id_verified') else {};acc=m.get('local_accuracy')
                allocations.insert('','end',values=(label,n,f'{n/rec["train_rows"]:.2%}' if rec['train_rows'] else 'N/A',
                    f'{m["correct_rows"]}/{m["test_rows"]}' if acc is not None else 'N/A',f'{acc:.2%}' if acc is not None else 'N/A'))
            scope.configure(values=['全部 clients 合計']+([f'Client {i}' for i in rec['client_ids']] if rec['counts'] else []))
        else:scope.configure(values=['全部 clients 合計']);info.set('逐 Client 明細未提供；保留原全域分箱。')
        scope.current(0)
        if state['attrs']:
            m=summarize(state['attrs'])
            format_stat=lambda v:'N/A' if v is None else f'{v:.6g}'
            statistics=f'平均非空箱數={format_stat(m["mean_occupied"])}；非空箱數 CV={format_stat(m["occupied_cv"])}；相對箱寬 CV={format_stat(m["relative_width_cv"])}'
            scope_note='以下邊界與 IQR／CV 均為「全部 clients 合計」，指定 Client 只改顯示筆數，不重切分箱。'
            summary.set(scope_note+'\n'+statistics if show_scope_note else statistics)
        else:summary.set('目前設定未提供 Attribute 分箱明細。')
        distribution()
    def context(ctx):
        state['context']=ctx;header.set(f'{ctx["name"]}  C={ctx["c"]}  bins={ctx["b"]}  {Path(ctx["directory"]).name}  全部 clients 合計／指定 Client')
        old=seed.get();values=[s for s in ctx['seeds'] if s in ctx['records']];seed.configure(values=values)
        if not values:
            state['attrs']=[];state['record']=None
            for t in [top,bottom,allocations]:t.delete(*t.get_children())
            info.set('目前設定沒有可對應的成功 seed／Attribute 明細。');summary.set('未提供，不沿用前一設定。');local_summary.set('Local Accuracy：N/A（目前設定無對應模型）');return
        seed.set(old if old and int(old) in values else values[0]);update()
    def tick():
        if not win.winfo_exists():return
        if provider:
            ctx=provider()
            if ctx and ctx['identity']!=state['context']['identity']:context(ctx)
        win.after(350,tick)
    seed.bind('<<ComboboxSelected>>',update);scope.bind('<<ComboboxSelected>>',distribution);top.bind('<<TreeviewSelect>>',details)
    context(initial);win.after(350,tick);return win
