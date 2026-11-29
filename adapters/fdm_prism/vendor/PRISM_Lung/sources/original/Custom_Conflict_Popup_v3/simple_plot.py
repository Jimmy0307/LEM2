"""Baseline-only plots using the current V3 layout and saved seed statistics."""
import numpy as np
import matplotlib
from heatmap_layout import decorate_heatmap,display_footer,integer_ticks
from run_preview import configure_plot_font,metric_stats,METRICS as V3_METRICS

METRICS={k:V3_METRICS[k] for k in ['conf','shared','shared_ratio','overall','target','accuracy','local_accuracy']}
METRICS['target']=('Target Coverage',*V3_METRICS['target'][1:])


def populate_figure(fig,store,ds,c,b,metric,target=None):
    configure_plot_font();label,_,_,factor=METRICS[metric];percentage=factor==100
    positive=metric in {'overall','target','accuracy','local_accuracy'}
    cs,bs=store.clients(ds),store.bins(ds)
    def value(record,which=0):
        v=metric_stats(record,metric,target)[which]
        return np.nan if v is None else v*factor
    data=np.array([[value(store.get(ds,ci,bi)) for bi in bs] for ci in cs])
    counts=[[metric_stats(store.get(ds,ci,bi),metric,target)[2] for bi in bs] for ci in cs]
    finite=data[np.isfinite(data)];vmax=100 if percentage else max(.001,float(finite.max())) if finite.size else 1
    cmap=matplotlib.colormaps['RdYlGn' if positive else 'RdYlGn_r'].copy();cmap.set_bad('#dfe3e8')
    fig.clear();grid=fig.add_gridspec(2,2,height_ratios=[2,1],left=.09,right=.95,top=.84,bottom=.11,hspace=.5,wspace=.3)
    heat=fig.add_subplot(grid[0,:]);left=fig.add_subplot(grid[1,0]);right=fig.add_subplot(grid[1,1])
    image=heat.imshow(np.ma.masked_invalid(data),origin='lower',aspect='auto',cmap=cmap,vmin=0,vmax=vmax)
    heat.set(xlabel='設定 bins',ylabel='Client 數')
    title=store.names[ds]+('｜訓練量 '+f'{store.train_fraction:.0%}' if store.train_fraction is not None else '')+'｜'+label
    if metric=='target':title+=' ['+str(target if target is not None else '未提供類別')+']'
    annotations=decorate_heatmap(fig,heat,image,data,counts,cs,bs,c,b,'baseline',title)
    # The presentation view puts every seed count in the selected-cell details.
    annotations.base_subtitle=''
    fig.colorbar(image,ax=heat,label='%' if percentage else '組')
    for ax,options,current,fetch,title in [
        (left,cs,c,lambda ci:store.get(ds,ci,b),'固定 bins='+('N/A' if b is None else str(b))),
        (right,bs,b,lambda bi:store.get(ds,c,bi),'固定 Client 數='+str(c))]:
        if options==[None]:
            ax.axis('off');ax.text(.5,.5,'bins=N/A：保留原始類別／離散值',ha='center',transform=ax.transAxes);continue
        y=np.array([value(fetch(x)) for x in options])
        ax.plot(options,y,'o-',color='#1768ac',markersize=4)
        v=value(fetch(current))
        if np.isfinite(v):ax.scatter([current],[v],color='black',edgecolors='white',s=55,zorder=5,gid='selected-trend')
        ax.set(title=title,xlabel='Client 數' if ax is left else '設定 bins',ylabel='%' if percentage else '組')
        integer_ticks(ax,options);ax.grid(axis='y',alpha=.18);ax.set_ylim(bottom=0)
        if percentage:ax.set_ylim(0,100)
    display_footer(fig,'每格為有效 seeds 的平均。Coverage 只計明確規則命中，不含預設備援。')
    return heat
