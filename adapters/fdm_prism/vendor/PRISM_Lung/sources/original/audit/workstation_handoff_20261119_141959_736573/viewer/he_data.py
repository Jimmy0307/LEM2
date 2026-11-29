from pathlib import Path
import sys,json,csv,statistics,math
from collections import defaultdict
from csv_data import CSVError,Results,mean_sd,number,key,integer,load_results
from attribute_bins import parse_attribute
from simple_data import load_baseline as legacy_load,available_fractions as legacy_fractions
HERE=Path(__file__).resolve().parents[1];ROOT=HERE.parents[1]
METHODS={'equal_width':'原始等寬','histogram_equalization':'Histogram Equalization','difference':'差值：HE − 原始等寬'}
NAMES={'diabetic_retinopathy':'Diabetic Retinopathy Debrecen','cardiotocography':'Cardiotocography','spambase':'Spambase','dry_bean':'Dry Bean','magic_gamma':'MAGIC Gamma Telescope'}
RAW={'conf':'conflict_groups','shared':'shared_IF_groups','shared_ratio':'shared_IF_conflict_ratio','overall':'overall_test_coverage','accuracy':'global_accuracy','local_accuracy':'local_mean_accuracy','ba':'balanced_accuracy'}
_LEGACY={};_ATTR_CACHE={};_BASELINE_META={}
def extensions():
 p=HERE/'extension_sources.json'
 return json.loads(p.read_text()) if p.exists() else []
def scheduling_policy():
 p=HERE/'schedule_policy.json'
 return json.loads(p.read_text()) if p.exists() else {}
def extension_status(store,ds):
 if ds in scheduling_policy().get('deferred_datasets',[]):
  manifest=HERE/'MAGIC_deferred_manifest.json';m=json.loads(manifest.read_text()) if manifest.exists() else {}
  return f'MAGIC 暫緩；工作站已保存 {m.get("completed","待更新")} 個，待跑 {m.get("pending","待更新")} 個。本格僅顯示本機已驗證結果，未執行格不填0。'
 if ds in ['hayes_roth','car_evaluation','balance_scale']:return 'HE 不適用：完全離散資料集，不建立 HE 或配對差值模型。'
 count=sum(key[0]==ds for key in store.all_methods.get('histogram_equalization',store).model_rows)
 total=len(store.clients(ds))*len(store.bins(ds))*5
 label=f'本機可讀 HE：{count}/{total}；待補或待同步：{max(0,total-count)}。'
 for ext in extensions():
  if ds in ext['datasets']:
   p=Path(ext['local_root'])/'queue_progress.json'
   if p.exists() and count<total:
    try:
     state=json.loads(p.read_text());gate=state.get('gate',{})
     from datetime import datetime,timezone
     stamp=state.get('updated_at')
     stale=not stamp or (datetime.now(timezone.utc)-datetime.fromisoformat(stamp)).total_seconds()>180
     if stale:label+=' 佇列狀態尚待更新，請以進度入口核對。'
     elif gate.get('status')!='ADMITTED':label+=' 依更新排程等待四個優先資料集及 MAGIC 排空。'
    except (ValueError,OSError):label+=' 佇列狀態暫時無法讀取。'
   elif count<total:label+=' 已登錄後續補跑佇列。'
   if ds in ext.get('categorical_policy_difference',[]):label+=' 注意：舊等寬曾分箱類別碼；HE 保留原類別，此配對含類別處理政策差異。'
 return label


def read(path):
 with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def add_optional(store,method=None):
 store.model_rows={(*key(r),integer(r['seed'])):r for r in read(store.directory/'models.csv') if r['status']=='SUCCESS'};store.target_rows={}
 for r in store.model_rows.values():
  if method is not None and r.get('method')!=method:
   raise CSVError(f'模型 method 與目前方法不一致：{store.directory}，預期 {method}，收到 {r.get("method")}')
 tp=store.directory/'target_coverage_by_model.csv'
 if tp.exists():
  for r in read(tp):
   model=store.model_rows.get((*key(r),integer(r['seed'])))
   if model is None or r.get('backend')!=model.get('backend') or r.get('method')!=model.get('method') or number(r.get('train_fraction'))!=number(model.get('train_fraction')):
    raise CSVError(f'Target Coverage 與 dataset／backend／method／訓練比例／模型身分不一致：{tp}，{key(r)} seed={r["seed"]}')
   store.target_rows[(*key(r),integer(r['seed']),r['target_class'])]=r
 for rec in store.records:
  rows=[store.model_rows[(rec['dataset'],rec['c'],rec['b'],s)] for s in rec['seeds']]
  for metric,col in RAW.items():
   if metric in ['conf','shared','overall']:continue
   avg,sd,n=mean_sd([number(r.get(col,''),optional=True) for r in rows]);rec.update({metric:avg,metric+'_sd':sd,metric+'_n':n})
 return store

class Attrs:
 def __init__(self,store):self.store=store
 def __contains__(self,key):return self.get(key) is not None
 def __getitem__(self,key):return self.get(key)
 def get(self,key):
  ds,C,k,seed=key;folder=self.store.attribute_directories.get(ds)
  if not folder or self.store.method=='difference':return None
  p=Path(folder)/'attribute_bins_by_model.json'
  if not p.exists():return None
  cachekey=(str(p),p.stat().st_mtime_ns)
  if cachekey not in _ATTR_CACHE:
   # Keep one raw table in memory; interpret only the selected exact model.
   _ATTR_CACHE.clear();_ATTR_CACHE[cachekey]={(r['dataset'],r['clients'],r['bins'],r['seed']):r['attributes'] for r in json.loads(p.read_text(encoding='utf-8-sig'))}
  raw=_ATTR_CACHE[cachekey].get(key)
  if raw is None:return None
  attrs=[]
  for a in raw:
   parsed=parse_attribute(a);parsed['coordinate']=a.get('coordinate','original numeric');parsed['raw_labels']=None
   if a.get('coordinate','').startswith('CDF'):
    cdf=self.store.cdf_roots.get(ds,HERE/'bundle/mappings')/ds/'train_80'/f'cdf_seed{seed}.json.gz'
    if cdf.exists():
     import gzip,numpy as np
     with gzip.open(cdf,'rt') as f:m=json.load(f)['columns'][a['name']]
     if m['constant']:parsed['raw_labels']=['全部值：常數欄固定箱1']
     else:
      u=np.array(m['cumulative_counts'])/m['n'];cuts=[m['unique'][np.searchsorted(u,t,side='left')] for t in a['edges'][1:-1]]
      bounds=['−∞']+[f'{z:.8g}' for z in cuts]+['+∞'];parsed['raw_labels']=[f'[{l}, {r})' for l,r in zip(bounds,bounds[1:])]
   attrs.append(parsed)
  return attrs

class Store(Results):
 def __init__(self,directory,method):
  directory=Path(directory);self.method=method;self.train_fraction=.8;self.attribute_directories={};parts=[];self.model_rows={};self.target_rows={};self.all_methods={};self.cdf_roots={}
  legacy=ROOT/'audit/pima_binning_full_grid_20261112_125102_600555/views/train_80'
  if method=='equal_width' and legacy.exists():
   if str(legacy) not in _LEGACY:_LEGACY[str(legacy)]=legacy_load(legacy)
   old=_LEGACY[str(legacy)];parts.append(old);self.attribute_directories.update({d:legacy for d in old.datasets})
  roots=[(directory,HERE/'bundle')]+[(Path(e['views']),Path(e['bundle'])) for e in extensions()]
  for viewroot,inputroot in roots:
   for folder in sorted((viewroot/method/'train_80').glob('*')) if method!='difference' else []:
    if not (folder/'models.csv').exists():continue
    if not read(folder/'models.csv'):continue
    st=add_optional(load_results(folder),method);parts.append(st);self.attribute_directories.update({d:folder for d in st.datasets});self.cdf_roots.update({d:inputroot/'mappings' for d in st.datasets})
  records=[]
  for part in parts:records.extend(part.records);self.model_rows.update(part.model_rows);self.target_rows.update(part.target_rows)
  # Add independently recomputed saved-prediction BA only after exact baseline identity checks.
  if method=='equal_width':
   for ext in extensions():
    source=Path(ext['bundle'])/'baseline_models.json.gz'
    if not source.exists():continue
    if str(source) not in _BASELINE_META:
     import gzip
     with gzip.open(source,'rt') as f:_BASELINE_META[str(source)]={(r['dataset'],r['clients'],r['bins'],r['seed']):r for r in json.load(f)}
    for key,base in _BASELINE_META[str(source)].items():
     row=self.model_rows.get(key)
     if row is None:continue
     assert row['fingerprint']==base['fingerprint'] and row['CSV_sha256']==base['CSV_sha256'] and row['split_fingerprint']==base['split_fingerprint'] and row['test_fingerprint']==base['test_fingerprint'],('Baseline version mismatch',key)
     assert json.loads(row['features'])==base['features'] and json.loads(row['client_sizes'])==base['client_sizes']
     row['balanced_accuracy']=str(base['balanced_accuracy'])
   for rec in records:
    vv=[number(self.model_rows[(rec['dataset'],rec['c'],rec['b'],seed)].get('balanced_accuracy',''),optional=True) for seed in rec['seeds']];avg,sd,n=mean_sd(vv);rec.update(ba=avg,ba_sd=sd,ba_n=n)
  super().__init__(directory,records,dict(models=len(self.model_rows)));self.datasets=list(dict.fromkeys(list(__import__('csv_data').KNOWN_NAMES)+list(NAMES)));self.names.update(NAMES);self.names.update({d:__import__('csv_data').KNOWN_NAMES.get(d,d) for d in self.datasets if d not in NAMES});self.attributes=Attrs(self)
 def clients(self,ds):return list(range(2,21))
 def bins(self,ds):return [None] if ds in ['hayes_roth','car_evaluation','balance_scale'] else list(range(2,21))
 def target_classes(self,ds):
  labels=super().target_classes(ds)
  if not labels:
   # Saved model labels remain available even if the per-class detail is missing.
   saved=set()
   for identity,row in self.model_rows.items():
    if identity[0]!=ds:continue
    raw=row.get('labels') or row.get('test_class_counts')
    if raw:saved.update(map(str,json.loads(raw) if isinstance(raw,str) else raw))
   labels=sorted(saved)
  if not labels and ds in NAMES:
   p=HERE/'bundle/data'/ds/'metadata.json'
   if p.exists():labels=list(json.loads(p.read_text())['class_counts'])
  return labels
 def target_coverage_issue(self,ds,c,b,target):
  if self.method=='difference':
   return '\n'.join(f'{METHODS[m]}：{reason}' for m in ['equal_width','histogram_equalization'] if (reason:=self.all_methods[m].target_coverage_issue(ds,c,b,target)))
  rec=self.get(ds,c,b)
  if rec is None:return '目前設定沒有成功模型，無法評估逐類別 Target Coverage。'
  path=Path(self.attribute_directories.get(ds,self.directory))/'target_coverage_by_model.csv'
  if not path.exists():return f'缺少逐類別 Target Coverage 檔案：{path}；未以 Overall Coverage 代替。'
  if target is None:return f'沒有可辨識的保存 target 標籤；請核對 {path}。'
  missing=[];zero=[]
  for seed in rec['seeds']:
   row=self.target_rows.get((ds,c,b,seed,target))
   if row is None:missing.append(seed)
   elif integer(row.get('target_test_rows'),optional=True)==0:zero.append(seed)
  reasons=[]
  if missing:reasons.append(f'缺少類別 {target} 的逐模型紀錄，seeds={missing}；來源：{path}。')
  if zero:reasons.append(f'類別 {target} 的測試分母為0，seeds={zero}；這些值為N/A。')
  return '\n'.join(reasons)

def load_baseline(directory,method='equal_width'):
 stores={m:Store(directory,m) for m in ['equal_width','histogram_equalization']};diff=Store(directory,'difference');ew,he=stores.values();records=[]
 for rec in ew.records:
  ds,C,k=rec['dataset'],rec['c'],rec['b'];other=he.get(ds,C,k)
  if not other:continue
  common=sorted(set(rec['seeds'])&set(other['seeds']));rr=[]
  for seed in common:
   a=ew.model_rows[(ds,C,k,seed)];b=he.model_rows[(ds,C,k,seed)]
   for field in ['split_fingerprint','test_fingerprint','CSV_sha256','cleaned_data_sha256','client_sizes','features']:assert a[field]==b[field],('Unpaired model',field)
   row=dict(a)
   for col in RAW.values():
    av=number(a.get(col,''),optional=True);bv=number(b.get(col,''),optional=True);row[col]=bv-av if av is not None and bv is not None else None
   diff.model_rows[(ds,C,k,seed)]=row;rr.append(row)
  result=dict(rec);result['seeds']=common;result['n']=len(common);result['targets']={}
  for metric,col in RAW.items():
   avg,sd,n=mean_sd([r.get(col) for r in rr]);result.update({metric:avg,metric+'_sd':sd,metric+'_n':n})
  for label in sorted(set(ew.target_classes(ds))|set(he.target_classes(ds))):
   values=[]
   for seed in common:
    a=ew.target_rows.get((ds,C,k,seed,label));b=he.target_rows.get((ds,C,k,seed,label));av=number(a.get('target_test_coverage',''),optional=True) if a else None;bv=number(b.get('target_test_coverage',''),optional=True) if b else None
    val=bv-av if av is not None and bv is not None else None;values.append(val);diff.target_rows[(ds,C,k,seed,label)]={'target_test_coverage':val}
   avg,sd,n=mean_sd(values);result['targets'][label]={'value':avg,'sd':sd,'n':n}
  records.append(result)
 diff.records=records;diff.index={(r['dataset'],r['c'],r['b']):r for r in records};diff.metadata['models']=len(diff.model_rows);stores['difference']=diff
 for s in stores.values():s.all_methods=stores
 return stores[method]

def available_fractions(directory):return {'80%':Path(directory)}
def attribute_context(store,attributes,ds,c,b):
 rec=store.get(ds,c,b);seeds=rec['seeds'] if rec else [];directory=store.attribute_directories.get(ds,store.directory)
 return dict(directory=str(directory),dataset=ds,name=store.names[ds]+'｜'+METHODS[store.method],c=c,b=b,seeds=seeds,identity=(str(directory),store.method,ds,c,b,tuple(seeds)),records={s:attributes[(ds,c,b,s)] for s in seeds if (ds,c,b,s) in attributes})

def seed_values(store,ds,c,b,metric,target=None):
 rec=store.get(ds,c,b)
 if not rec:return []
 answer=[]
 for seed in rec['seeds']:
  if metric=='target':
   row=store.target_rows.get((ds,c,b,seed,target),{});value=number(row.get('target_test_coverage',''),optional=True)
  else:value=number(store.model_rows[(ds,c,b,seed)].get(RAW[metric],''),optional=True)
  answer.append((seed,value))
 return answer
