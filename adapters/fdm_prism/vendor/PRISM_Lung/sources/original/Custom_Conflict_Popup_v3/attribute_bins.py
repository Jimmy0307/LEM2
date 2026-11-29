"""Inspect saved training-bin statistics without fitting or rebinning data."""
import json
import math
import statistics
from pathlib import Path

from csv_data import CSVError

FILENAME = 'attribute_bins_by_model.json'


def cv(values):
    """Population CV across the included attributes, expressed as a ratio."""
    if len(values) < 2 or statistics.mean(values) <= 0:
        return None
    return statistics.pstdev(values) / statistics.mean(values)


def integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f'預期整數 ≥ {minimum}，收到 {value!r}')
    return value


def numeric(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f'預期有限數值，收到 {value!r}')
    return value


def parse_attribute(attr):
    name, kind = attr['name'], attr['kind']
    if not isinstance(name, str) or not name.strip():
        raise ValueError('attribute 名稱不可為空')
    counts = attr['counts']
    if not isinstance(counts, list) or not counts:
        raise ValueError(f'{name} 的 counts 必須是非空陣列')
    counts = [integer(n) for n in counts]
    common = {'name': name, 'kind': kind, 'counts': counts,
              'occupied': sum(n > 0 for n in counts)}
    if kind == 'categorical':
        labels = attr['categories']
        if (not isinstance(labels, list) or len(labels) != len(counts)
                or any(not isinstance(v, str) or not v for v in labels)
                or len(set(labels)) != len(labels)):
            raise ValueError(f'{name} 的 categories 必須是互異的字串，且與 counts 等長')
        return dict(common, labels=labels, widths=None, relative_width=None)
    if kind != 'numeric':
        raise ValueError(f'{name} 的 kind 必須是 numeric 或 categorical')
    edges = attr['edges']
    if not isinstance(edges, list) or len(edges) != len(counts) + 1:
        raise ValueError(f'{name} 的 edges 數量必須比 counts 多 1')
    edges = [numeric(x) for x in edges]
    widths = [right-left for left, right in zip(edges, edges[1:])]
    if any(w < 0 or not math.isfinite(w) for w in widths):
        raise ValueError(f'{name} 的分箱邊界必須遞增或持平，且箱寬有限')
    iqr = attr.get('train_iqr')
    if iqr is not None and numeric(iqr) < 0:
        raise ValueError(f'{name} 的 train_iqr 不可為負')
    occupied_widths = [w for w, n in zip(widths, counts) if n]
    relative = (statistics.mean(occupied_widths) / iqr
                if iqr and occupied_widths and any(occupied_widths) else None)
    labels = [f'{left:.12g} ～ {right:.12g}' for left, right in zip(edges, edges[1:])]
    return dict(common, labels=labels, widths=widths, relative_width=relative)


def summarize(attributes):
    numeric_attrs = [a for a in attributes if a['kind'] == 'numeric']
    counts = [a['occupied'] for a in numeric_attrs]
    relative = [a['relative_width'] for a in numeric_attrs if a['relative_width'] is not None]
    return {'numeric_n': len(counts), 'mean_occupied': statistics.mean(counts) if counts else None,
            'occupied_cv': cv(counts), 'relative_width_n': len(relative),
            'relative_width_cv': cv(relative) if len(relative) == len(counts) else None}


def load_attribute_bins(directory, store):
    path = Path(directory) / FILENAME
    if not path.exists():
        return {}
    try:
        rows = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(rows, list):
            raise ValueError('最外層須為模型陣列')
        result = {}
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('模型資料必須是物件')
            if row['backend'] != 'custom':
                continue
            ds, c, b = row['dataset'], integer(row['clients'], 1), row['bins']
            if not isinstance(ds, str):
                raise ValueError('dataset 必須是字串')
            if b is not None:
                integer(b, 1)
            seed = integer(row['seed'])
            key = (ds, c, b, seed)
            model = store.get(ds, c, b)
            if model is None or seed not in model['seeds']:
                raise ValueError(f'找不到成功模型 {key}')
            if key in result:
                raise ValueError(f'重複模型 {key}')
            attrs = [parse_attribute(a) for a in row['attributes']]
            if not attrs or len({a['name'] for a in attrs}) != len(attrs):
                raise ValueError(f'{key} 的 attributes 不可為空或重複')
            result[key] = attrs
        return result
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        raise CSVError(f'{FILENAME}：{exc}') from exc


def show_attribute_bins(root, dataset_name, c, b, seeds, records):
    import tkinter as tk
    from tkinter import ttk

    win = tk.Toplevel(root)
    win.title('Attribute 分箱明細')
    win.geometry('1120x690')
    win.minsize(730, 460)
    body = ttk.Frame(win, padding=14)
    body.pack(fill='both', expand=True)
    ttk.Label(body, text=f'{dataset_name}  ·  Clients={c}  ·  設定 bins={b if b is not None else "N/A"}',
              style='Title.TLabel').pack(anchor='w')
    if not records:
        ttk.Label(body, text=f'這個設定未提供分箱明細。請將 {FILENAME} 放在同一個結果資料夾，再重新載入。\n既有的模型摘要無法反推出每個 attribute 的分箱邊界或筆數。',
                  wraplength=690, justify='left').pack(anchor='w', pady=12)
        return

    bar = ttk.Frame(body)
    bar.pack(fill='x', pady=(8, 4))
    ttk.Label(bar, text='Seed').pack(side='left')
    picker = ttk.Combobox(bar, values=seeds, state='readonly', width=9)
    picker.pack(side='left', padx=8)
    picker.current(next(i for i, s in enumerate(seeds) if s in records))
    summary = tk.StringVar(win)
    ttk.Label(body, textvariable=summary, wraplength=690, justify='left').pack(anchor='w', pady=4)

    def table(parent, headings, widths, height):
        box = ttk.Frame(parent)
        box.pack(fill='both', expand=True)
        columns = tuple(str(i) for i in range(len(headings)))
        tree = ttk.Treeview(box, columns=columns, show='headings', height=height, selectmode='browse')
        for col, title, width in zip(columns, headings, widths):
            tree.heading(col, text=title)
            tree.column(col, width=width, minwidth=65)
        ybar = ttk.Scrollbar(box, orient='vertical', command=tree.yview)
        xbar = ttk.Scrollbar(box, orient='horizontal', command=tree.xview)
        tree.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        tree.grid(row=0, column=0, sticky='nsew')
        ybar.grid(row=0, column=1, sticky='ns')
        xbar.grid(row=1, column=0, sticky='ew')
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        return tree

    top = table(body, ('Attribute', '類型', '實際區間／類別數', '非空數', '箱寬最小～最大', '相對箱寬'),
                (205, 72, 132, 70, 190, 100), 9)
    ttk.Label(body, text='點選 attribute 查看區間端點與訓練筆數（含空箱）').pack(anchor='w', pady=(10, 3))
    bottom = table(body, ('箱序', '端點／類別值', '原單位箱寬', '訓練筆數'), (75, 350, 145, 100), 7)
    attrs = []

    def fmt(value):
        return 'N/A' if value is None else f'{value:.5g}'

    def details(_event=None):
        bottom.delete(*bottom.get_children())
        selected = top.selection()
        if not selected:
            return
        a = attrs[int(selected[0])]
        for i, (label, count) in enumerate(zip(a['labels'], a['counts'])):
            width = a['widths'][i] if a['widths'] is not None else None
            bottom.insert('', 'end', values=(i+1, label, fmt(width), count))

    def update(_event=None):
        attrs[:] = records.get(int(picker.get()), [])
        top.delete(*top.get_children())
        bottom.delete(*bottom.get_children())
        if not attrs:
            summary.set('此 seed 未提供 attribute 明細。')
            return
        m = summarize(attrs)
        summary.set(f'數值欄位：{m["numeric_n"]}　平均非空箱數：{fmt(m["mean_occupied"])}　'
                    f'箱數差異 CV：{fmt(m["occupied_cv"])}\n'
                    f'相對箱寬 CV：{fmt(m["relative_width_cv"])}'
                    f'（有效 IQR：{m["relative_width_n"]}/{m["numeric_n"]} 個數值欄位）')
        for i, a in enumerate(attrs):
            w = a['widths']
            bounds = f'{fmt(min(w))} ～ {fmt(max(w))}' if w else 'N/A'
            top.insert('', 'end', iid=str(i), values=(a['name'], '數值' if w else '類別',
                       len(a['counts']), a['occupied'], bounds, fmt(a['relative_width'])))
        top.selection_set('0')
        details()

    top.bind('<<TreeviewSelect>>', details)
    picker.bind('<<ComboboxSelected>>', update)
    update()
