"""Read-only CSV loader for saved custom experiment results."""
from __future__ import annotations
import csv
import hashlib
import math
import statistics
from collections import defaultdict
from pathlib import Path

KNOWN_NAMES={'breast_cancer':'Breast Cancer','cleveland':'Cleveland','ckd':'CKD',
             'parkinsons':'Parkinsons','pima':'Pima','hayes_roth':'Hayes-Roth',
             'car_evaluation':'Car Evaluation','balance_scale':'Balance Scale'}
MODEL_COLUMNS={'dataset','backend','clients','bins','seed','status','conflict_groups',
 'conflict_ratio','shared_IF_groups','full_IF_groups','global_rules',
 'original_rows','cleaned_rows','train_rows','test_rows'}
SUMMARY_COLUMNS={'dataset','backend','clients','bins','successful_models',
 'conflict_groups_mean','conflict_groups_sample_SD_ddof1',
 'conflict_ratio_mean','conflict_ratio_sample_SD_ddof1',
 'shared_IF_groups_mean','shared_IF_groups_sample_SD_ddof1'}
TARGET_COLUMNS={'dataset','backend','clients','bins','seed','target_class',
 'target_test_rows','target_test_covered_rows'}

def coverage_fraction(covered,total,label,value=''):
    if covered<0 or total<0 or covered>total:
        raise CSVError(f'{label} 覆蓋筆數必須介於 0 與分母之間。')
    fraction=covered/total if total else None
    if str(value).strip().casefold() not in {'','n/a','na','nan','none','null'}:
        check_equal(fraction,value,label)
    return fraction

def overall_fraction(row):
    covered=integer(row.get('overall_test_covered_rows',''),optional=True)
    value=number(row.get('overall_test_coverage',''),optional=True)
    if covered is None:
        if value is not None:raise CSVError('overall_test_coverage 須同時提供 overall_test_covered_rows，供核對分子與分母。')
        return None
    return coverage_fraction(covered,integer(row['test_rows']),'Overall Coverage',row.get('overall_test_coverage',''))

class CSVError(ValueError):
    pass

def number(value, *, optional=False):
    s=str(value).strip()
    if s.casefold() in {'','n/a','na','nan','none','null'}:
        if optional:return None
        raise CSVError('必要數值為空或 N/A。')
    try:x=float(s)
    except ValueError:raise CSVError(f'無法辨識數值：{s!r}') from None
    if not math.isfinite(x):raise CSVError(f'數值必須為有限值：{s!r}')
    return x

def integer(value, *, optional=False):
    x=number(value,optional=optional)
    if x is None:return None
    if not x.is_integer():raise CSVError(f'需要整數，收到 {value!r}')
    return int(x)

def read_rows(path, required):
    if not path.is_file():raise CSVError(f'找不到 {path.name}：\n{path}')
    try:
        blob=path.read_bytes()
        text=blob.decode('utf-8-sig')
        import io
        reader=csv.DictReader(io.StringIO(text,newline=''))
        missing=required-set(reader.fieldnames or [])
        if missing:raise CSVError(f'{path.name} 缺少欄位：'+', '.join(sorted(missing)))
        rows=list(reader)
        if any(None in r for r in rows):raise CSVError(f'{path.name} 有欄位數不符的資料列。')
        return rows,hashlib.sha256(blob).hexdigest()
    except (OSError,UnicodeError,csv.Error) as e:raise CSVError(f'無法讀取 {path.name}：{e}') from e

def key(row):
    dataset=row['dataset'].strip()
    if not dataset:raise CSVError('dataset 不可為空。')
    c=integer(row['clients']);b=integer(row['bins'],optional=True)
    if c<1 or (b is not None and b<1):raise CSVError('clients 與有效 bins 必須為正整數。')
    return dataset,c,b

def mean_sd(values):
    values=[x for x in values if x is not None]
    if not values:return None,None,0
    return statistics.mean(values),statistics.stdev(values) if len(values)>1 else None,len(values)

def check_equal(actual, value, label):
    expected=number(value,optional=True)
    if (actual is None)!=(expected is None):raise CSVError(f'兩份 CSV 不一致：{label}（N/A 狀態不同）。')
    if actual is not None and not math.isclose(actual,expected,rel_tol=1e-7,abs_tol=1e-10):
        raise CSVError(f'兩份 CSV 不一致：{label}，逐模型重算={actual}，摘要={expected}。請更新同一批次的兩份 CSV。')

def range_value(rows, name):
    values=[integer(r[name]) for r in rows]
    lo,hi=min(values),max(values)
    return lo if lo==hi else f'{lo}～{hi}'

def load_results(directory):
    directory=Path(directory).expanduser().resolve()
    all_models,model_sha=read_rows(directory/'models.csv',MODEL_COLUMNS)
    all_summary,summary_sha=read_rows(directory/'summary_by_configuration.csv',SUMMARY_COLUMNS)
    models=[r for r in all_models if r['backend'].strip().casefold()=='custom']
    summaries=[r for r in all_summary if r['backend'].strip().casefold()=='custom']
    if not models:raise CSVError('models.csv 沒有 backend=custom 的資料。')
    summary_index={}
    for row in summaries:
        k=key(row)
        if k in summary_index:raise CSVError(f'摘要出現重複設定：{k}')
        summary_index[k]=row
    grouped=defaultdict(list);identities=set();fingerprints=defaultdict(set);successful={}
    unsuccessful=0
    for row in models:
        k=key(row);seed=integer(row['seed']);identity=(*k,seed)
        if identity in identities:raise CSVError(f'逐模型 CSV 出現重複 dataset/client/bin/seed：{identity}')
        identities.add(identity)
        if row['status'].strip().upper()!='SUCCESS':
            unsuccessful+=1
            continue
        for col in ['original_rows','cleaned_rows','train_rows','test_rows','full_IF_groups','shared_IF_groups','conflict_groups','global_rules']:
            if integer(row[col])<0:raise CSVError(f'{identity} 的 {col} 不可為負值。')
        unused=integer(row.get('unused_rows','0'))
        if unused<0 or integer(row['train_rows'])+integer(row['test_rows'])+unused!=integer(row['cleaned_rows']):
            raise CSVError(f'{identity} 訓練＋測試＋未使用筆數不等於清理後總量，或未使用筆數為負。')
        groups=integer(row['full_IF_groups']);conf=integer(row['conflict_groups']);shared=integer(row['shared_IF_groups'])
        if conf>groups or shared>groups:raise CSVError(f'{identity} 的衝突／共用 IF 組數超過總組數。')
        ratio=number(row['conflict_ratio'],optional=True)
        check_equal(conf/groups if groups else None,row['conflict_ratio'],f'{identity} conflict_ratio')
        for col in ['CSV_sha256','cleaned_data_sha256']:
            if row.get(col):fingerprints[(k[0],col)].add(row[col])
        if row.get('split_fingerprint'):fingerprints[(k[0],k[1],seed,'split_and_clients')].add(row['split_fingerprint'])
        grouped[k].append(row)
        overall_fraction(row)
        successful[identity]=row
    for fingerprint,values in fingerprints.items():
        if len(values)>1:raise CSVError(f'同一資料集含不一致的資料／切分指紋：{fingerprint}。請確認 CSV 來源。')
    if not grouped:raise CSVError('沒有可顯示的成功模型。')
    targets=defaultdict(dict);target_sha=None
    target_path=directory/'target_coverage_by_model.csv'
    if target_path.exists():
        target_rows,target_sha=read_rows(target_path,TARGET_COLUMNS)
        for row in target_rows:
            if row['backend'].strip().casefold()!='custom':continue
            identity=(*key(row),integer(row['seed']))
            if identity not in successful:raise CSVError(f'Target covarage 找不到對應的成功模型：{identity}')
            label=row['target_class'].strip()
            if not label:raise CSVError('target_class 不可為空。')
            if label in targets[identity]:raise CSVError(f'Target covarage 出現重複模型／類別：{identity} {label}')
            total=integer(row['target_test_rows']);covered=integer(row['target_test_covered_rows'])
            fraction=coverage_fraction(covered,total,f'{identity} Target covarage {label}',row.get('target_test_coverage',''))
            targets[identity][label]={'value':fraction,'total':total,'covered':covered}
        for identity,classes in targets.items():
            model=successful[identity]
            if sum(x['total'] for x in classes.values())!=integer(model['test_rows']):
                raise CSVError(f'{identity} 的各類別分母加總不等於 test_rows。請保存該模型全部測試類別。')
            overall=integer(model.get('overall_test_covered_rows',''),optional=True)
            if overall is not None and sum(x['covered'] for x in classes.values())>overall:
                raise CSVError(f'{identity} 的 Target 覆蓋加總超過 Overall 覆蓋筆數。')
    for k,row in summary_index.items():
        if integer(row['successful_models'])>0 and k not in grouped:
            raise CSVError(f'摘要有成功設定，但 models.csv 找不到：{k}')
    records=[]
    for k,rows in grouped.items():
        ds,c,b=k
        if k not in summary_index:raise CSVError(f'models.csv 有設定，但摘要未更新：{k}')
        s=summary_index[k]
        if integer(s['successful_models'])!=len(rows):raise CSVError(f'{k} 的成功模型數不一致。')
        record={'dataset':ds,'c':c,'b':b,'n':len(rows),'seeds':sorted(integer(r['seed']) for r in rows)}
        avg,sd,n=mean_sd([overall_fraction(r) for r in rows])
        record.update(overall=avg,overall_sd=sd,overall_n=n,targets={})
        for suffix,value in [('mean',avg),('sample_SD_ddof1',sd)]:
            col='overall_test_coverage_'+suffix
            if col in s:check_equal(value,s[col],f'{k} {col}')
        labels=sorted({label for r in rows for label in targets.get((*k,integer(r['seed'])),{})})
        for label in labels:
            values=[targets.get((*k,integer(r['seed'])),{}).get(label,{}).get('value') for r in rows]
            avg,sd,n=mean_sd(values)
            record['targets'][label]={'value':avg,'sd':sd,'n':n}
        for short,raw,prefix in [('conf','conflict_groups','conflict_groups'),('ratio','conflict_ratio','conflict_ratio'),('shared','shared_IF_groups','shared_IF_groups')]:
            avg,sd,n=mean_sd([number(r[raw],optional=True) for r in rows])
            check_equal(avg,s[prefix+'_mean'],f'{k} {prefix}_mean')
            check_equal(sd,s[prefix+'_sample_SD_ddof1'],f'{k} {prefix}_SD')
            record[short]=avg;record[short+'_sd']=sd;record[short+'_n']=n
        for short,col in [('orig','original_rows'),('clean','cleaned_rows'),('train','train_rows'),('test','test_rows')]:
            record[short]=range_value(rows,col)
        for short,col in [('localmin','local_training_rows_min'),('localmax','local_training_rows_max'),
                          ('localmean','local_training_rows_mean'),('classesmin','local_actual_classes_min'),('classesmax','local_actual_classes_max')]:
            record[short]=number(s.get(col,''),optional=True)
        lo,hi=record['localmin'],record['localmax']
        if lo is not None and hi is not None and lo>hi:raise CSVError(f'{k} 的 local 最小／最大值順序錯誤。')
        instances=number(s.get('client_records',''),optional=True)
        if instances is not None:
            if instances!=c*len(rows):raise CSVError(f'{k} 的 client_records 不一致。')
            if record['localmean'] is not None and not math.isclose(record['localmean']*instances,sum(integer(r['train_rows']) for r in rows),rel_tol=1e-8):
                raise CSVError(f'{k} 的 local 平均與總訓練量不一致。')
        record['inc']=sum(integer(r['conflict_groups'])>0 for r in rows)/len(rows)
        records.append(record)
    return Results(directory,records,{'models':sum(len(x) for x in grouped.values()),'unsuccessful_models':unsuccessful,
       'models_sha256':model_sha,'summary_sha256':summary_sha,'target_sha256':target_sha,
       'overall_models':sum(overall_fraction(r) is not None for r in successful.values()),
       'target_models':len(targets)})

class Results:
    def __init__(self,directory,records,metadata):
        self.directory=directory;self.records=records;self.metadata=metadata
        self.index={(r['dataset'],r['c'],r['b']):r for r in records}
        self.datasets=sorted({r['dataset'] for r in records},key=lambda s:(list(KNOWN_NAMES).index(s) if s in KNOWN_NAMES else len(KNOWN_NAMES),s.casefold()))
        self.names={ds:KNOWN_NAMES.get(ds,ds) for ds in self.datasets}
        for ds in self.datasets:
            bs=self.bins(ds)
            if None in bs and len(bs)>1:raise CSVError(f'{ds} 同時含 N/A 與數值 bins，請將不同前處理實驗分開。')
    def clients(self,ds):return sorted({r['c'] for r in self.records if r['dataset']==ds})
    def bins(self,ds):return sorted({r['b'] for r in self.records if r['dataset']==ds},key=lambda x:-1 if x is None else x)
    def get(self,ds,c,b):return self.index.get((ds,c,b))
    def target_classes(self,ds):
        return sorted({label for r in self.records if r['dataset']==ds for label in r['targets']})
    def nearest(self,ds,c=None,b=None):
        cs=self.clients(ds);bs=self.bins(ds)
        c=min(cs,key=lambda v:abs(v-(c if c is not None else cs[0])))
        b=None if bs==[None] else min(bs,key=lambda v:abs(v-(b if b is not None else bs[0])))
        return c,b
