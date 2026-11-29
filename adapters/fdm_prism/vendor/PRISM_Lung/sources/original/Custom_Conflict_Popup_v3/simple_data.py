"""Read existing baseline viewer tables only; no comparison links, fits or writes."""
import csv
from collections import defaultdict
from pathlib import Path
from csv_data import (CSVError,load_results,number,integer,key,mean_sd,check_equal,
                      overall_fraction)

OPTIONAL={'shared_ratio':'shared_IF_conflict_ratio','accuracy':'global_accuracy','local_accuracy':'local_mean_accuracy'}
RAW={'conf':'conflict_groups','shared':'shared_IF_groups',**OPTIONAL}


def read_rows(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))


def load_baseline(directory):
    """Retain the strict V3 validation; add already saved optional metrics.

    Directory must contain baseline models.csv and its matching summary. No
    paired-binning link or alternate method result is opened or evaluated.
    Optional metrics are averaged over valid seeds; missing values stay N/A.
    """
    store=load_results(directory)
    raw={};groups=defaultdict(list);fractions=set()
    for row in read_rows(store.directory/'models.csv'):
        if row['backend'].strip().lower()!='custom' or row['status']!='SUCCESS':continue
        if row.get('method','equal_width')!='equal_width':raise CSVError('展示版只接受已保存的基準模型，不能混合其他方法。')
        ident=(*key(row),integer(row['seed']));raw[ident]=row;groups[ident[:3]].append(row)
        if row.get('train_fraction'):fractions.add(number(row['train_fraction']))
        for metric,col in OPTIONAL.items():
            value=number(row.get(col,''),optional=True)
            if value is not None and not 0<=value<=1:raise CSVError(f'{ident} 的 {col} 必須介於0和1。')
        if 'shared_IF_conflict_ratio' in row:
            den=integer(row['shared_IF_groups']);num=integer(row['conflict_groups'])
            if num>den or row.get('conflicts_subset_shared','true').lower()=='false':
                raise CSVError(f'{ident} 衝突不是共用IF的子集，不能顯示該比例。')
            check_equal(num/den if den else None,row['shared_IF_conflict_ratio'],f'{ident} shared_IF_conflict_ratio')
    if len(fractions)>1:raise CSVError('請選擇單一訓練比例的資料夾。')
    store.train_fraction=next(iter(fractions)) if fractions else None
    store.model_rows=raw;store.target_rows={}
    p=store.directory/'target_coverage_by_model.csv'
    if p.exists():
        for row in read_rows(p):
            if row['backend'].strip().lower()=='custom':store.target_rows[(*key(row),integer(row['seed']),row['target_class'])]=row
    for ident,rows in groups.items():
        rec=store.get(*ident)
        for metric,col in OPTIONAL.items():
            avg,sd,n=mean_sd([number(r.get(col,''),optional=True) for r in rows])
            rec.update({metric:avg,metric+'_sd':sd,metric+'_n':n})
    return store


def available_fractions(directory):
    """Only offer existing sibling viewer folders; never construct new data."""
    directory=Path(directory);found={}
    for p in sorted(directory.parent.glob('train_*')):
        if (p/'models.csv').is_file() and (p/'summary_by_configuration.csv').is_file():
            try:percent=int(p.name.split('_',1)[1])
            except ValueError:continue
            found[f'{percent}%']=p
    return found


def seed_values(store,ds,c,b,metric,target=None):
    rec=store.get(ds,c,b)
    if rec is None:return []
    result=[]
    for seed in rec['seeds']:
        row=store.model_rows[(ds,c,b,seed)]
        if metric=='target':
            t=store.target_rows.get((ds,c,b,seed,target));value=number(t.get('target_test_coverage',''),optional=True) if t else None
            if t and value is None:
                den=integer(t['target_test_rows']);value=integer(t['target_test_covered_rows'])/den if den else None
        elif metric=='overall':value=overall_fraction(row)
        else:value=number(row.get(RAW[metric],''),optional=True)
        result.append((seed,value))
    return result


def attribute_context(store,attributes,ds,c,b):
    rec=store.get(ds,c,b);seeds=rec['seeds'] if rec else []
    return dict(directory=str(store.directory),dataset=ds,name=store.names[ds],c=c,b=b,seeds=seeds,
        identity=(str(store.directory),ds,c,b,tuple(seeds)),
        records={s:attributes[(ds,c,b,s)] for s in seeds if (ds,c,b,s) in attributes})
