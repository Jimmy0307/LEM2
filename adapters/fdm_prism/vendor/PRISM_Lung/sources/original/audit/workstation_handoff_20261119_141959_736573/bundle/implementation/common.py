import os
for _n in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:os.environ[_n]='1'
import sys,csv,json,hashlib,gzip,pickle,time,math,statistics,platform
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
PROJECT=ROOT/'project';GUI=ROOT/'Custom_Conflict_Popup_v3'
sys.dont_write_bytecode=True
sys.path.insert(0,str(PROJECT))
TZ=ZoneInfo('Asia/Taipei')
def now():return datetime.now(TZ).isoformat(timespec='seconds')
def stamp():return datetime.now(TZ).strftime('%Y%m%d_%H%M%S_%f')
def js(x):
 def scalar(v):
  if hasattr(v,'item'):return v.item()
  if isinstance(v,Path):return str(v)
  raise TypeError(str(type(v)))
 return json.dumps(x,ensure_ascii=False,sort_keys=True,allow_nan=False,default=scalar)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def digest(x):return hashlib.sha256(js(x).encode()).hexdigest()
def dump(p,x):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.tmp');tmp.write_text(js(x),encoding='utf-8');tmp.replace(p)
def gzout(p,x):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 with gzip.open(p,'wt',encoding='utf-8') as f:f.write(js(x))
def load(p):
 p=Path(p)
 if p.suffix=='.gz':
  with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)
 return json.loads(p.read_text(encoding='utf-8-sig'))
def csvout(p,rows,fields=None):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 fields=fields or list(dict.fromkeys(k for r in rows for k in r)) or ['status']
 tmp=p.with_name(p.name+'.tmp')
 with tmp.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
  for r in rows:w.writerow({k:js(v) if isinstance(v,(dict,list,tuple)) else v for k,v in r.items()})
 tmp.replace(p)
def csvread(p):
 with Path(p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def mean(v):return statistics.mean(v) if v else None
def sd(v):return statistics.stdev(v) if len(v)>1 else None
def cv(v):return statistics.pstdev(v)/statistics.mean(v) if len(v)>1 and statistics.mean(v)>0 else None
def near(a,b):
 assert math.isclose(float(a),float(b),rel_tol=1e-10,abs_tol=1e-12),(a,b)
