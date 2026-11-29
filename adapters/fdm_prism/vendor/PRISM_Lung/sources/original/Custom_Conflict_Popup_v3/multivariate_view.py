"""Actual model scatter + descriptive OLS; saved count models in separate tabs."""
import json
from pathlib import Path
from functools import lru_cache
import numpy as np
import pandas as pd

PAGES={'Client 數':'clients','設定 bins':'bins','訓練量':'train_fraction','分箱特徵':'features'}
FEATURES={'平均非空箱數':'B_add_mean_nonempty_bins','非空箱數變異係數':'B_add_nonempty_bins_cv','相對箱寬變異係數':'B_add_relative_bin_width_cv'}
FEATURE_FIELDS={'B_add_mean_nonempty_bins':'mean_nonempty_bins','B_add_nonempty_bins_cv':'nonempty_bins_cv','B_add_relative_bin_width_cv':'relative_bin_width_cv'}
LABELS={'clients':'Client 數','bins':'設定 bins','train_fraction':'訓練量（占全部清理後資料比例）','mean_nonempty_bins':'平均非空箱數','nonempty_bins_cv':'非空箱數變異係數','relative_bin_width_cv':'相對箱寬變異係數',
        'conflict_groups':'實測衝突組數','shared_IF_groups':'實測共用 IF 組數','shared_IF_conflict_ratio':'共用 IF 衝突比例（%）'}
LABELS.update(client_linear='Client 數一次項',client_quadratic='Client 數二次項',bin_linear='設定 bins 一次項',bin_quadratic='設定 bins 二次項')

def load(directory):
    link=Path(directory)/'multivariate_link.json'
    if not link.exists():return None
    meta=json.loads(link.read_text());root=Path(meta['analysis_root'])
    return dict(root=root,default_fraction=meta['train_fraction'],results=json.loads((root/'regression/results.json').read_text()),effects=pd.read_csv(root/'regression/conditional_effects.csv'),datasets=sorted(p.stem for p in (root/'datasets').glob('*.csv')))

@lru_cache(maxsize=16)
def _frame(path,mtime):return pd.read_csv(path)

def frame_for(data,dataset):
    path=data['root']/'datasets'/f'{dataset}.csv'
    return _frame(str(path),path.stat().st_mtime_ns)

def select_points(data,dataset,page,fraction,C,k,feature='B_add_nonempty_bins_cv',metric='conflict_groups'):
    f=frame_for(data,dataset);variable=PAGES.get(page,page);reason=None
    if variable=='features':
        x=FEATURE_FIELDS.get(feature,'nonempty_bins_cv');selected=f.loc[f.train_fraction==float(fraction)]
        fixed=f'dataset={dataset}；訓練量={float(fraction):.0%}；C與bins保留所有實際設定（未控制）'
        if f.bins.isna().all():reason='不適用：此資料集保留離散值，沒有數值分箱特徵。'
    else:
        x=variable;selected=f
        if variable!='train_fraction':selected=selected.loc[selected.train_fraction==float(fraction)]
        if variable!='clients':selected=selected.loc[selected.clients==int(C)]
        if variable!='bins' and k is not None:selected=selected.loc[selected.bins==float(k)]
        fixed=f'dataset={dataset}；'+('' if variable=='clients' else f'C={C}；')+('' if variable=='bins' else f'bins={k if k is not None else "N/A"}；')+('' if variable=='train_fraction' else f'訓練量={float(fraction):.0%}；')
        if variable=='bins' and f.bins.isna().all():reason='不適用：完全離散資料集沒有設定 bins；Client 數與訓練量頁仍可用。'
    finite=np.isfinite(pd.to_numeric(selected[x],errors='coerce')) & np.isfinite(pd.to_numeric(selected[metric],errors='coerce'))
    points=selected.loc[finite].copy()
    if reason:points=points.iloc[:0]
    return points,x,fixed,reason,len(selected)-len(points)

def linear_reference(x,y):
    x=np.asarray(x,float);y=np.asarray(y,float)
    result=dict(n=len(x),slope=None,intercept=None,r_squared=None,reason=None)
    if len(x)<2:result['reason']='實測有效點不足2筆，不能估計直線。';return result
    if np.ptp(x)==0:result['reason']='橫軸沒有變化，不能估計斜率。';return result
    centered=x-x.mean();slope=float(centered@(y-y.mean())/(centered@centered));intercept=float(y.mean()-slope*x.mean())
    residual=y-(intercept+slope*x);sst=float(np.sum((y-y.mean())**2))
    result.update(slope=slope,intercept=intercept,r_squared=1-float(residual@residual)/sst if sst>0 else None)
    if sst==0:result['reason']='縱軸全相同；R²因總變異為0而不適用。'
    return result

def draw(fig,data,dataset,page,fraction,C,k,feature='B_add_nonempty_bins_cv',metric='conflict_groups'):
    points,x,fixed,reason,excluded=select_points(data,dataset,page,fraction,C,k,feature,metric)
    factor=100 if metric=='shared_IF_conflict_ratio' else 1
    xx=points[x].to_numpy(float);yy=points[metric].to_numpy(float)*factor;fit=linear_reference(xx,yy)
    fig.clear();ax=fig.add_subplot(121);info=fig.add_subplot(122);info.axis('off')
    if len(points):ax.scatter(xx,yy,s=28,facecolors='none',edgecolors='#17699a',alpha=.4,linewidths=.8,label='實測值（每 seed × 設定一點）')
    if fit['slope'] is not None:
        observed=np.array([xx.min(),xx.max()]);ax.plot(observed,fit['intercept']+fit['slope']*observed,color='#cf4a25',linewidth=2,label='線性趨勢參考')
    if x=='train_fraction':
        from matplotlib.ticker import PercentFormatter
        ax.xaxis.set_major_formatter(PercentFormatter(1))
    if x in {'clients','bins','train_fraction'} and len(points):ax.set_xticks(np.unique(xx))
    ax.set(xlabel=LABELS.get(x,x),ylabel=LABELS.get(metric,metric),title=f'{dataset}｜實測散點與線性趨勢參考')
    if len(points):ax.legend(fontsize=8)
    text=f'固定條件：{fixed}\n實測點數：{len(points)}；有效 seeds：{points.seed.nunique()}\n排除無效值：{excluded}；沒有平均 seeds、沒有移動點座標。'
    if fit['slope'] is not None:
        text+=f'\n斜率：{fit["slope"]:.6f}；截距：{fit["intercept"]:.6f}'
        unit='組衝突' if metric=='conflict_groups' else '組共用 IF' if metric=='shared_IF_groups' else '百分點'
        step=.1 if x in {'train_fraction','nonempty_bins_cv','relative_bin_width_cv'} else 1
        item='訓練量增加10個百分點' if x=='train_fraction' else f'{LABELS.get(x,x)}增加{step:g}'
        text+=f'\n{item}，線性趨勢平均改變約 {fit["slope"]*step:+.4f} {unit}。'
        text+='\nR²（這批資料的配適程度）：'+('N/A' if fit['r_squared'] is None else f'{fit["r_squared"]:.6f}')
    if reason or fit['reason']:text+='\n'+str(reason or fit['reason'])
    text+='\n\n這條線只使用圖上同一批實測點，未控制其他變量。\n不是顯著性或因果證據，不代表實際關係必然線性。\n既有控制模型與四比例平均估計另在獨立頁籤。'
    info.text(0,.98,text,va='top',wrap=True,fontsize=10,linespacing=1.5)
    fig.tight_layout();return text

def draw_models(fig,data,dataset,page):
    variable=PAGES.get(page,page);fig.clear();ax=fig.add_subplot(111)
    if variable=='features':ax.text(.5,.5,'分箱特徵的既有條件模型見「控制其他變量」頁籤。',ha='center',transform=ax.transAxes);return
    e=data['effects'];e=e.loc[(e.dataset==dataset)&(e.variable==variable)]
    for (case,model),g in e.groupby(['comparison','model']):
        g=g.sort_values('level');categorical=case=='A_settings_vs_interactions';base=model=='baseline'
        ax.plot(g.level,g.expected_conflicts,marker='o' if categorical else '^',linestyle='-' if base else '--',
            markersize=(9 if categorical else 10) if base else (4 if categorical else 5),
            markerfacecolor='none' if base else ('#17699a' if categorical else '#ad5530'),markeredgewidth=1.3,
            color='#17699a' if categorical else '#ad5530',zorder=2 if base else 3,
            label=('逐設定' if categorical else '二次')+('基準' if base else '交互作用'))
    if len(e):ax.legend()
    else:ax.text(.5,.5,'此變量沒有可估計的既有模型結果。',ha='center',transform=ax.transAxes)
    ax.set(xlabel=LABELS.get(variable,variable),ylabel='計數模型預期衝突組數',title=f'{dataset}｜既有模型資料範圍：50/60/70/80%四種訓練比例\n各點對其餘設定與seeds標準化平均；不是目前篩選散點的擬合')
    fig.tight_layout()

def controlled_text(data,dataset,feature):
    cases=[feature,'B_CV_given_mean','B_CV_given_settings'];lines=['此區是已保存的條件計數模型，不是主圖未調整直線。模型範圍為全部四比例；沒有重新擬合。']
    for case in dict.fromkeys(cases):
        r=next((r for r in data['results'] if r['dataset']==dataset and r['comparison']==case),None)
        if not r:lines.append(case+'：不適用，沒有數值分箱比較。');continue
        lines.append('\n'+case+'：'+r['status']+f'；有效模型={r["effective_models"]}，seeds={r["seed_count"]}')
        if r.get('baseline_spec'):
            def spec(s):return '類別項：'+('、'.join(LABELS.get(n,n) for n in s[0]) or '無')+'；數值項：'+('、'.join(LABELS.get(n,n) for n in s[1]) or '無')
            lines.append('基準模型：'+spec(r['baseline_spec'])+'\n擴充模型：'+spec(r['extended_spec']))
        if r.get('reason'):lines.append('原因：'+r['reason'])
        effect=r.get('feature_effect')
        if effect:lines.append(f'控制條件：'+ '、'.join(LABELS.get(n,n) for n in effect['controlled_variables'])+f'；{LABELS.get(effect["variable"],effect["variable"])}每增加{effect["step"]}，預期衝突數變化{effect["percent_change"]:+.3f}%；觀測範圍[{effect["observed_min"]:.4f}, {effect["observed_max"]:.4f}]')
        mae=r.get('LOSO',{}).get('MAE')
        if mae:lines.append(f'整seed留出 MAE：基準{mae["baseline"]:.6f} → 擴充{mae["extended"]:.6f}；改善{mae["improved_seeds"]}/{mae["valid_seeds"]} seeds')
        if r['status']=='DISPERSION_BOUNDARY':lines.append('NB2離散參數碰到最佳化邊界，不給穩定效果解讀。')
    return '\n'.join(lines)

def show(root,directory,initial_dataset=None):
    import tkinter as tk
    from tkinter import ttk
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    data=load(directory);win=tk.Toplevel(root);win.title('多變量衝突分析：實測散點');win.geometry('1380x960')
    bar=ttk.Frame(win);bar.pack(fill='x',padx=8,pady=8);boxes={}
    options={'dataset':('資料集',data['datasets']),'page':('分析變量',list(PAGES)),'fraction':('訓練比例',[.5,.6,.7,.8]),'clients':('Clients',[2]),'bins':('設定bins',[2]),'feature':('分箱特徵',list(FEATURES)),'metric':('縱軸',['conflict_groups','shared_IF_groups','shared_IF_conflict_ratio'])}
    for key,(label,values) in options.items():
        cell=ttk.Frame(bar);cell.pack(side='left',padx=3);ttk.Label(cell,text=label).pack(anchor='w')
        box=ttk.Combobox(cell,values=values,state='readonly',width=20 if key in {'dataset','feature','metric'} else 10);box.pack();box.current(0);boxes[key]=box
    boxes['dataset'].set(initial_dataset if initial_dataset in data['datasets'] else data['datasets'][0]);boxes['fraction'].set(str(data['default_fraction']))
    tabs=ttk.Notebook(win);tabs.pack(fill='both',expand=True)
    main=ttk.Frame(tabs);control=ttk.Frame(tabs);advanced=ttk.Frame(tabs)
    tabs.add(main,text='實測散點＋線性趨勢參考');tabs.add(control,text='控制其他變量');tabs.add(advanced,text='模型比較（既有四比例平均）')
    fig=Figure(figsize=(12,6));canvas=FigureCanvasTkAgg(fig,master=main);canvas.get_tk_widget().pack(fill='both',expand=True)
    advfig=Figure(figsize=(12,6));advcanvas=FigureCanvasTkAgg(advfig,master=advanced);advcanvas.get_tk_widget().pack(fill='both',expand=True)
    text=tk.Text(control,wrap='word');text.pack(fill='both',expand=True,padx=12,pady=12)
    def update(*_):
        ds=boxes['dataset'].get();f=frame_for(data,ds);variable=PAGES[boxes['page'].get()]
        cs=sorted(f.clients.unique());bs=sorted(f.bins.dropna().unique());fractions=sorted(f.train_fraction.unique())
        boxes['clients'].configure(values=[int(c) for c in cs]);boxes['bins'].configure(values=[int(b) for b in bs] if bs else ['N/A']);boxes['fraction'].configure(values=fractions)
        if boxes['clients'].get() not in {str(int(c)) for c in cs}:boxes['clients'].set(str(int(min(cs,key=lambda c:abs(c-5)))))
        if not bs:boxes['bins'].set('N/A')
        elif boxes['bins'].get() not in {str(int(b)) for b in bs}:boxes['bins'].set(str(int(bs[0])))
        if boxes['fraction'].get() not in {str(p) for p in fractions}:boxes['fraction'].set(str(fractions[-1]))
        for key,disabled in [('clients',variable in {'clients','features'}),('bins',not bs or variable in {'bins','features'}),('fraction',variable=='train_fraction'),('feature',variable!='features')]:boxes[key].configure(state='disabled' if disabled else 'readonly')
        k=None if not bs else int(boxes['bins'].get());feature=FEATURES[boxes['feature'].get()]
        draw(fig,data,ds,boxes['page'].get(),float(boxes['fraction'].get()),int(boxes['clients'].get()),k,feature,boxes['metric'].get());canvas.draw_idle()
        draw_models(advfig,data,ds,boxes['page'].get());advcanvas.draw_idle()
        text.configure(state='normal');text.delete('1.0','end');text.insert('1.0',controlled_text(data,ds,feature));text.configure(state='disabled')
    for box in boxes.values():box.bind('<<ComboboxSelected>>',update)
    update();return win
