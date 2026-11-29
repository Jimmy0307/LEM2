"""Read-only EW / EF / same-seed difference heatmaps over the existing grid."""
import csv,json,statistics,math
from pathlib import Path
from functools import lru_cache
import numpy as np

MODES={'等寬':'equal_width','等頻':'equal_frequency','配對差值':'difference'}
FIELDS={'conf':'conflict_groups','shared':'shared_IF_groups','ratio':'conflict_ratio','shared_ratio':'shared_IF_conflict_ratio',
        'overall':'overall_test_coverage','accuracy':'global_accuracy','local_accuracy':'local_mean_accuracy'}

def rows(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def scalar(v):return None if str(v).lower() in {'','none','nan','n/a','na'} else float(v)
def bins(v):return None if str(v).lower() in {'','none','nan','n/a','na'} else int(float(v))

class Comparison:
    def __init__(self,directory):
        self.directory=Path(directory);link=json.loads((self.directory/'paired_binning_link.json').read_text());self.root=Path(link['pilot_root']);self.fraction=float(link['train_fraction'])
        self.ew={};self.ef={};self.targets={}
        for r in rows(self.directory/'models.csv'):
            if r['backend']=='custom' and r['status']=='SUCCESS':self.ew[(r['dataset'],int(r['clients']),bins(r['bins']),int(r['seed']))]=r
        self.failures={}
        if link.get('kind')=='full_grid':
            records=rows(self.root/'metrics_by_seed_method.csv');seen=set()
            for m in records:
                key=(m['dataset'],int(m['clients']),int(m['configured_bins']),int(m['seed']));method=m['method']
                assert (method,key) not in seen,'Duplicate method/model identity';seen.add((method,key))
                assert m['backend']=='custom' and float(m['train_fraction'])==self.fraction
                if method=='equal_width':
                    old=self.ew[key];assert old['split_fingerprint']==m['split_fingerprint']
                    for name in ['conflict_groups','shared_IF_groups','overall_test_coverage','global_accuracy','local_mean_accuracy']:
                        assert math.isclose(float(old[name]),float(m[name]),abs_tol=1e-12),(key,name)
                    for name in ['shared_IF_conflict_ratio']:
                        a,z=scalar(old.get(name,'')),scalar(m.get(name,''))
                        assert a is None and z is None or a is not None and z is not None and math.isclose(a,z,abs_tol=1e-12)
                    self.ew[key]=dict(old,**m)
                elif method=='equal_frequency':self.ef[key]=m
                else:raise ValueError('Unknown binning method: '+method)
            for key,m in self.ef.items():
                assert key in self.ew and m['pair_fingerprint']==self.ew[key]['pair_fingerprint']
                assert m['split_fingerprint']==self.ew[key]['split_fingerprint']
            for t in rows(self.root/'target_coverage_by_seed_method.csv'):
                self.targets[(t['method'],t['dataset'],int(t['clients']),int(t['bins']),int(t['seed']),t['target_class'])]=scalar(t['target_test_coverage'])
            for r in rows(self.root/'pair_status.csv'):
                if r['status']!='SUCCESS':self.failures[('pima',int(r['clients']),int(r['bins']),int(r['seed']))]=r.get('error','missing/failed pair')
        elif self.fraction==.8:
            for seed in [38,39,40,41,42]:
                for method in ['equal_width','equal_frequency']:
                    p=self.root/method/f'seed{seed}';m=json.loads((p/'metrics.json').read_text());key=(m['dataset'],m['clients'],m['configured_bins'],seed)
                    if method=='equal_width':
                        old=self.ew[key]
                        assert old['split_fingerprint']==m['split_fingerprint']
                        for name in ['conflict_groups','shared_IF_groups','shared_IF_conflict_ratio','overall_test_coverage','global_accuracy','local_mean_accuracy']:
                            assert math.isclose(float(old[name]),m[name],abs_tol=1e-12)
                        self.ew[key]=dict(old,**m)
                    else:self.ef[key]=m
                    for t in rows(p/'target_coverage.csv'):self.targets[(method,*key,t['target_class'])]=scalar(t['target_test_coverage'])
        # All old EW target coverage stays available.
        for r in rows(self.directory/'target_coverage_by_model.csv'):
            self.targets[('equal_width',r['dataset'],int(r['clients']),bins(r['bins']),int(r['seed']),r['target_class'])]=scalar(r.get('target_test_coverage',''))
        self.seeds={}
        for key in self.ew.keys()|self.ef.keys():self.seeds.setdefault(key[:3],set()).add(key[3])
    def value(self,method,key,metric,target):
        row=(self.ew if method=='equal_width' else self.ef).get(key)
        if row is None:return None
        if metric=='target':return self.targets.get((method,*key,target))
        field=FIELDS[metric]
        if field=='conflict_ratio':return float(row['conflict_groups'])/float(row['full_IF_groups']) if float(row['full_IF_groups']) else None
        return scalar(row.get(field,''))
    def cell(self,ds,c,b,metric,mode,target=None):
        seeds=sorted(self.seeds.get((ds,c,b),set()))
        detail=[];values=[];executed=False
        for seed in seeds:
            key=ds,c,b,seed;a=self.value('equal_width',key,metric,target);z=self.value('equal_frequency',key,metric,target)
            paired=key in self.ew and key in self.ef
            d=z-a if paired and a is not None and z is not None else None
            v=a if mode=='equal_width' else z if mode=='equal_frequency' else d
            executed|=key in (self.ew if mode=='equal_width' else self.ef)
            if v is not None:values.append(v)
            detail.append(dict(seed=seed,equal_width=a,equal_frequency=z,difference=d,paired=paired,
                reason=self.failures.get(key,'未執行／未提供等頻模型' if not paired else '分母為零或指標未提供' if d is None else '')))
        return dict(mean=statistics.mean(values) if values else None,sd=statistics.stdev(values) if len(values)>1 else None,n=len(values),
            status='VALID' if values else 'NO_VALID_DENOMINATOR' if executed else 'UNEXECUTED',details=detail,
            verified_pairs=sum(r['paired'] for r in detail),
            paired_n=sum(r['difference'] is not None for r in detail))

@lru_cache(maxsize=8)
def _load(directory,stamp):return Comparison(directory)
def load(directory):
    p=Path(directory)/'paired_binning_link.json'
    return _load(str(Path(directory)),(p.stat().st_mtime_ns,(Path(directory)/'models.csv').stat().st_mtime_ns)) if p.exists() else None

def display_missing_reason(comparison,ds,c,b,seed,metric,mode,target):
    """Explain a missing displayed value without changing any statistic."""
    key=ds,c,b,seed;methods=['equal_width','equal_frequency'] if mode=='difference' else [mode];messages=[]
    for method in methods:
        name='等寬' if method=='equal_width' else '等頻'
        if comparison.value(method,key,metric,target) is not None:continue
        row=(comparison.ew if method=='equal_width' else comparison.ef).get(key)
        if row is None:
            messages.append(name+'缺資料：'+comparison.failures[key] if key in comparison.failures else name+'未執行：此設定沒有保存模型')
        elif metric in {'shared_ratio','ratio'} and scalar(row.get('shared_IF_groups' if metric=='shared_ratio' else 'full_IF_groups',''))==0:
            messages.append(name+'不適用：'+('共用 IF' if metric=='shared_ratio' else '完整 IF')+'組數為 0，比例分母為零')
        else:messages.append(name+'缺資料／不適用：未提供此指標的有效值或有效分母')
    return '；'.join(messages)

def cell_text(comparison,ds,c,b,metric,mode,target=None):
    r=comparison.cell(ds,c,b,metric,mode,target);fractional=metric not in {'conf','shared'};scale=100 if fractional else 1
    reasons=[f"seed{x['seed']}：{why}" for x in r['details'] if (why:=display_missing_reason(comparison,ds,c,b,x['seed'],metric,mode,target))]
    def fmt(v):return 'N/A' if v is None else f'{v*scale:.3f}'
    if r['status']=='UNEXECUTED':return f'{ds}；C={c}；bins={"N/A" if b is None else b}\n未執行／缺資料：本設定沒有可用模型。\n'+'\n'.join(reasons)
    sample=f'此指標有效配對：{r["paired_n"]}' if mode=='difference' else f'有效 seeds：{r["n"]}'
    text=f'{ds}；train={comparison.fraction:.0%}；C={c}；bins={"N/A" if b is None else b}\n{sample}；已核對配對：{r["verified_pairs"]}\n'
    if r['status']=='NO_VALID_DENOMINATOR':text+='不適用／缺資料：本指標分母為零，或未提供可核對的指標值。\n'
    text+='seed｜等寬｜等頻｜等頻−等寬\n'+'\n'.join(f'{x["seed"]}｜{fmt(x["equal_width"])}｜{fmt(x["equal_frequency"])}｜{fmt(x["difference"])}' for x in r['details'])
    text+='\n目前格平均='+fmt(r['mean'])+'；sample SD='+fmt(r['sd'])
    text+='\n差值單位：'+('百分點' if fractional else '組')+'；負值＝等頻較低。'
    if reasons:text+='\n'+'\n'.join(reasons)
    return text

def render(fig,store,ds,c,b,metric,mode,target,label):
    import matplotlib
    from matplotlib.colors import TwoSlopeNorm
    from heatmap_layout import decorate_heatmap,integer_ticks,display_footer
    comparison=load(store.directory);cs=store.clients(ds);bs=store.bins(ds);fractional=metric not in {'conf','shared'};factor=100 if fractional else 1
    cells=[[comparison.cell(ds,ci,bi,metric,mode,target) for bi in bs] for ci in cs]
    arr=np.array([[np.nan if r['mean'] is None else r['mean']*factor for r in row] for row in cells])
    # Both method maps always use the combined method means for the SAME ds/fraction/metric.
    jointly=[]
    for method in ['equal_width','equal_frequency']:
        for ci in cs:
            for bi in bs:
                v=comparison.cell(ds,ci,bi,metric,method,target)['mean']
                if v is not None:jointly.append(v*factor)
    if mode=='difference':
        amplitude=float(np.nanmax(np.abs(arr))) if np.isfinite(arr).any() else 0
        if amplitude==0:amplitude=1  # All-zero/no-data map: keep a readable symmetric scale.
        norm=TwoSlopeNorm(vmin=-amplitude,vcenter=0,vmax=amplitude);cmap=matplotlib.colormaps['RdBu_r'].copy()
    else:
        from matplotlib.colors import Normalize
        norm=Normalize(vmin=0,vmax=100 if fractional else max(jointly+[.001]));cmap=matplotlib.colormaps['RdYlGn' if metric in {'overall','target','accuracy','local_accuracy'} else 'RdYlGn_r'].copy()
    cmap.set_bad('#dfe3e8');fig.clear();gs=fig.add_gridspec(2,2,height_ratios=[2,1],left=.09,right=.95,top=.84,bottom=.09,hspace=.5,wspace=.3)
    heat=fig.add_subplot(gs[0,:]);a=fig.add_subplot(gs[1,0]);z=fig.add_subplot(gs[1,1])
    im=heat.imshow(np.ma.masked_invalid(arr),origin='lower',aspect='auto',norm=norm,cmap=cmap)
    heat.set_xticks(range(len(bs)),['N/A' if v is None else str(v) for v in bs],fontsize=8);heat.set_yticks(range(len(cs)),cs,fontsize=8)
    heat.set(xlabel='設定 bins',ylabel='Client 數')
    decorate_heatmap(fig,heat,im,arr,[[r['n'] for r in row] for row in cells],cs,bs,c,b,mode,
        f'{ds}｜train={comparison.fraction:.0%}｜{label}｜'+next(k for k,v in MODES.items() if v==mode))
    fig.colorbar(im,ax=heat,label='百分點' if mode=='difference' and fractional else '%' if fractional else '組')
    for ax,options,fetch,title in [(a,cs,lambda v:comparison.cell(ds,v,b,metric,mode,target),'固定 bins='+('N/A' if b is None else str(b))),(z,bs,lambda v:comparison.cell(ds,c,v,metric,mode,target),'固定 C='+str(c))]:
        if options==[None]:
            ax.axis('off');ax.text(.5,.5,'bins=N/A：保留原始類別／離散值',ha='center',transform=ax.transAxes);continue
        y=[np.nan if fetch(v)['mean'] is None else fetch(v)['mean']*factor for v in options];ax.plot(options,y,'o-',markersize=4);ax.set_title(title);ax.set_xlabel('Clients' if ax==a else 'bins')
        integer_ticks(ax,options)
        current=c if ax==a else b
        value=fetch(current)['mean']
        if value is not None:ax.scatter([current],[value*factor],color='black',edgecolors='white',s=55,zorder=5,gid='selected-trend')
        if mode=='difference':ax.axhline(0,color='gray',linewidth=.8)
    display_footer(fig,'差值先同 seed 配對再平均；負值表示等頻較低。未做顯著性推論。')
    return heat


def client_accuracy_records(comparison,ds,c,b,seed):
    """Read saved per-client evaluations, never substitute global rules."""
    if comparison.fraction!=.8:return {'equal_width':[],'equal_frequency':[]}
    if not hasattr(comparison,'_client_rows'):
        index={}
        for r in rows(comparison.root/'local_accuracy_by_client.csv'):
            key=(r.get('dataset','pima'),int(r.get('clients',10)),int(r.get('bins',7)),int(r['seed']),r['method'])
            index.setdefault(key,[]).append(r)
        comparison._client_rows=index
    return {method:comparison._client_rows.get((ds,c,b,seed,method),[]) for method in ['equal_width','equal_frequency']}


def show_client_accuracy(parent,directory,ds,c,b):
    from tkinter import ttk
    import tkinter as tk
    comparison=load(directory)
    if comparison is None:return
    win=tk.Toplevel(parent);win.title(f'{ds} C={c} bins={b}：等寬／等頻逐 Client Accuracy');win.geometry('1050x650')
    ttk.Label(win,text='兩種方法使用同一 shared test set；Local 規則未命中時採各 Client 訓練多數類別。').pack(padx=12,pady=8)
    controls=ttk.Frame(win);controls.pack(fill='x',padx=12);ttk.Label(controls,text='Seed').pack(side='left')
    seeds=sorted(comparison.seeds.get((ds,c,b),set()));selected=tk.StringVar(value=str(seeds[0]) if seeds else '')
    box=ttk.Combobox(controls,textvariable=selected,values=seeds,state='readonly',width=10);box.pack(side='left',padx=8)
    info=tk.StringVar();ttk.Label(win,textvariable=info,wraplength=1000,justify='left').pack(fill='x',padx=12,pady=8)
    columns=['client','train','test','ew_correct','ew_acc','ew_default','ef_correct','ef_acc','ef_default','delta']
    tree=ttk.Treeview(win,columns=columns,show='headings',height=23)
    for key,label in zip(columns,['Client ID (0起)','訓練筆數','測試筆數','等寬正確','等寬Accuracy','等寬備援筆數','等頻正確','等頻Accuracy','等頻備援筆數','差值(pp)']):
        tree.heading(key,text=label);tree.column(key,width=100,anchor='center')
    tree.pack(fill='both',expand=True,padx=12,pady=8)
    def redraw(*_):
        tree.delete(*tree.get_children())
        if not selected.get():info.set('沒有可用的 seed');return
        seed=int(selected.get());all_rows=client_accuracy_records(comparison,ds,c,b,seed)
        ew={int(r['client_id']):r for r in all_rows['equal_width']};ef={int(r['client_id']):r for r in all_rows['equal_frequency']}
        for cid in range(c):
            a,z=ew.get(cid),ef.get(cid);r=a or z
            def value(row,key):return row.get(key,'N/A') if row else 'N/A'
            def acc(row):return f"{float(row['local_accuracy'])*100:.2f}%" if row else 'N/A'
            tree.insert('', 'end',values=[cid,value(r,'training_rows'),value(r,'test_rows'),value(a,'correct_rows'),acc(a),value(a,'fallback_rows'),value(z,'correct_rows'),acc(z),value(z,'fallback_rows'),f"{100*(float(z['local_accuracy'])-float(a['local_accuracy'])):.3f}" if a and z else 'N/A'])
        labels=[]
        for method,name in [('equal_width','等寬'),('equal_frequency','等頻')]:
            rr=all_rows[method];m=(comparison.ew if method=='equal_width' else comparison.ef).get((ds,c,b,seed))
            if rr and m:
                avg=sum(float(r['local_accuracy']) for r in rr)/len(rr);glob=float(m['global_accuracy'])
                labels.append(f'{name}：有效Client={len(rr)}/{c}，Local等權平均={avg:.2%}，Global={glob:.2%}，Global−Local={100*(glob-avg):.3f}pp')
            else:labels.append(name+'：此設定無逐Client評估，N/A')
        info.set('\n'.join(labels))
    box.bind('<<ComboboxSelected>>',redraw);redraw()
