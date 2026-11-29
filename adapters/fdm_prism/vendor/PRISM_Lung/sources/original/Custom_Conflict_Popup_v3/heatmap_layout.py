"""Display-only heatmap annotations. Values/norms/statistics are supplied by callers."""
import math,textwrap
import numpy as np
from matplotlib.artist import Artist
from matplotlib.text import Text
from matplotlib.patches import Patch,Rectangle
from matplotlib.ticker import MaxNLocator

GRAY='#dfe3e8'


def index_from_position(position,size):
    """Snap a slider/cell coordinate to a bounded discrete display index."""
    if size<1:raise ValueError('No selectable settings')
    return max(0,min(size-1,int(math.floor(float(position)+.5))))


def integer_ticks(ax,options):
    if not options or options==[None]:return
    if len(options)==1:ax.set_xticks(options)
    else:ax.xaxis.set_major_locator(MaxNLocator(nbins=8,integer=True))
    ax.set_xlim(min(options)-.4,max(options)+.4)


class AdaptiveLabels(Artist):
    """Draw readable single-line numbers only when their entire cell can fit them.

    Re-evaluated on EVERY draw, including native Tk resize and export. Font size
    never shrinks to fit a dense grid. If even the selected cell cannot contain
    its text, the selected value is displayed in the subtitle instead.
    """
    def __init__(self,ax,image,values,selected,subtitle,base_subtitle):
        super().__init__();self.axes=ax;self.set_figure(ax.figure);self.set_zorder(2.7)
        self.values=np.asarray(values);self.selected=selected;self.subtitle=subtitle;self.base_subtitle=base_subtitle
        self.labels=[];self.policy=None
        for y,x in zip(*np.where(np.isfinite(self.values))):
            value=float(self.values[y,x]);rgba=image.cmap(image.norm(value));lum=np.dot(rgba[:3],[.2126,.7152,.0722])
            text=Text(x=x,y=y,text=f'{value:.1f}',ha='center',va='center',fontsize=9,
                      color='white' if lum<.45 else '#16334a',transform=ax.transData)
            text.set_figure(ax.figure);text.axes=ax;text.set_clip_on(True)
            text.set_clip_path(Rectangle((x-.5,y-.5),1,1,transform=ax.transData))
            text.set_gid(f'cell-value-{x}-{y}');self.labels.append(text)
    def get_children(self):return self.labels
    def draw(self,renderer):
        if not self.get_visible():return
        rows,cols=self.values.shape;w=self.axes.bbox.width/cols;h=self.axes.bbox.height/rows
        padding=renderer.points_to_pixels(1.2)
        def fits(text):
            # Invisible Text returns an empty/unit bbox. Measure the actual
            # glyphs even when a previous small draw hid this annotation.
            visible=text.get_visible();text.set_visible(True)
            box=text.get_window_extent(renderer);text.set_visible(visible)
            return box.width+2*padding<=w and box.height+2*padding<=h
        all_fit=all(fits(t) for t in self.labels)
        selected=next((t for t in self.labels if tuple(t.get_position())==self.selected),None)
        self.policy='all' if all_fit else 'selected_only' if selected is not None and fits(selected) else 'selected_callout'
        for t in self.labels:
            show=all_fit or self.policy=='selected_only' and t is selected
            t.set_visible(show)
            if show:t.draw(renderer)
        extra=''
        if not all_fit:
            if self.policy=='selected_only':extra='視窗較小：只標示選中格'
            else:
                x,y=self.selected;v=self.values[y,x]
                extra='選中格數值：'+(f'{v:.1f}' if np.isfinite(v) else 'N/A')+'（其餘數值請放大）'
        self.subtitle.set_text(self.base_subtitle+('\n'+extra if extra else ''))
        self.stale=False


def decorate_heatmap(fig,ax,image,values,counts,cs,bs,c,b,mode,title):
    """Keep color mapping untouched; attach a responsive annotation layer."""
    values=np.asarray(values);counts=np.asarray(counts);valid_counts=set(int(n) for n in counts[np.isfinite(values)])
    noun='此指標有效配對' if mode=='difference' else '有效 seeds'
    if len(valid_counts)==1:subtitle=f'{noun}：{next(iter(valid_counts))}（每個有效格）'
    elif valid_counts:subtitle=f'各格{noun}不同，請看左側點選明細'
    else:subtitle='沒有有效格；請點選查看未執行／缺資料／不適用的原因'
    ax.set_title(title,loc='left',fontsize=12,pad=42)
    sub=ax.text(0,1.025,subtitle,transform=ax.transAxes,ha='left',va='bottom',fontsize=9,zorder=3)
    sub.set_gid('heatmap-sample-subtitle')
    fig.legend(handles=[Patch(facecolor=GRAY,edgecolor='#a7afb7',label='灰色：未執行／缺資料／不適用')],
               loc='lower left',bbox_to_anchor=(.09,.005),frameon=False,fontsize=8,borderaxespad=0)
    selected=(bs.index(b),cs.index(c))
    layer=AdaptiveLabels(ax,image,values,selected,sub,subtitle);ax.add_artist(layer)
    for color,width in [('#111111',2),('#ffffff',.7)]:
        p=Rectangle((selected[0]-.5,selected[1]-.5),1,1,fill=False,edgecolor=color,linewidth=width,zorder=4)
        p.set_gid('selected-cell');ax.add_patch(p)
    ax._heatmap_labels=layer;ax._selected_setting=(c,b)
    # Resize before drawing (Tk emits resize_event before draw_idle). Reserve
    # physical space for the heading/footer instead of squeezing every label.
    previous=getattr(fig,'_heatmap_resize_cid',None)
    if previous is not None:fig.canvas.mpl_disconnect(previous)
    grid=ax.get_subplotspec().get_gridspec()
    heat_spec=ax.get_subplotspec()
    other_specs=[(item,item.get_subplotspec()) for item in fig.axes if item is not ax and item.get_subplotspec() is not None]
    def resize(_event=None):
        height=fig.get_figheight()*72
        grid.update(top=min(.84,1-78/height),bottom=max(.11,62/height),hspace=.95 if height<400 else .5)
        # Colorbar creates a nested GridSpec whose old bounds otherwise survive
        # parent updates. Position both heatmap and colorbar from the same box.
        for item,spec in other_specs:
            item.set_position(spec.get_position(fig))
            item.xaxis.set_major_locator(MaxNLocator(nbins=4 if fig.get_figwidth()<8 else 8,integer=True))
        box=heat_spec.get_position(fig);bar=image.colorbar
        if bar is not None:
            ax.set_position([box.x0,box.y0,box.width*.83,box.height])
            bar.ax.set_position([box.x0+box.width*.90,box.y0,box.width*.04,box.height])
        else:ax.set_position(box)
        def ticks(options,pixels,points):
            budget=max(2,int(pixels/(fig.dpi*points/72)))
            ids=list(range(len(options))) if len(options)<=budget else sorted(set(np.linspace(0,len(options)-1,budget).round().astype(int)))
            return ids,['N/A' if options[i] is None else str(options[i]) for i in ids]
        ax.set_yticks(*ticks(cs,ax.bbox.height,12),fontsize=8)
        ax.set_xticks(*ticks(bs,ax.bbox.width,18),fontsize=8)
        for item in fig.axes:
            if item is not ax:
                item.tick_params(labelsize=8)
                item.xaxis.label.set_fontsize(9);item.yaxis.label.set_fontsize(9)
                item.title.set_fontsize(10 if height<460 else 12)
        ax.title.set_fontsize(10 if height<460 else 12)
        footer=getattr(fig,'_heatmap_footer',None)
        if footer:footer[0].set_text(textwrap.fill(footer[1],width=max(26,int(fig.get_figwidth()*7))))
    fig._heatmap_resize_cid=fig.canvas.mpl_connect('resize_event',resize)
    fig._heatmap_resize=resize;resize()
    return layer


def display_footer(fig,text):
    artist=fig.text(.09,.05,'',fontsize=8,color='#496171',va='bottom')
    fig._heatmap_footer=(artist,text)
    fig._heatmap_resize()
