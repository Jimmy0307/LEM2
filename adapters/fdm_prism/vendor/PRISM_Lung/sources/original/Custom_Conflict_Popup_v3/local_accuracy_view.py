"""Read-only local accuracy evidence for one exact selected saved model."""
import gzip,json,hashlib
from pathlib import Path
from functools import lru_cache

@lru_cache(maxsize=8)
def index(path,mtime):
    return {(r['dataset'],int(r['clients']),None if r['bins']=='NA' else int(r['bins']),int(r['seed'])):r for r in json.loads(Path(path).read_text())}

def load(directory,dataset,C,bins,seed):
    p=Path(directory)/'local_accuracy_index.json'
    if not p.exists():return None
    r=index(str(p),p.stat().st_mtime_ns).get((dataset,C,bins,seed))
    if r is None:return None
    assert hashlib.sha256(Path(r['path']).read_bytes()).hexdigest()==r['sha256'],'Local Accuracy evidence hash mismatch'
    with gzip.open(r['path'],'rt',encoding='utf-8') as f:value=json.load(f)
    assert value['dataset']==dataset and int(value['clients'])==C and int(value['seed'])==seed
    assert value['train_fraction']==r['train_fraction']
    for m in value['local_metrics']:
        if m['local_accuracy'] is not None:
            assert 0<=m['correct_rows']<=m['test_rows']
            assert abs(m['local_accuracy']-m['correct_rows']/m['test_rows'])<1e-12
    return value

def summary(value,C):
    if not value:return f'Local Accuracy：N/A（未提供本地評估證據；有效0/{C}）'
    n=value.get('valid_clients',0);avg=value.get('local_mean_accuracy');glob=value.get('global_accuracy');gap=value.get('global_minus_local_mean_pp')
    def pct(x):return 'N/A' if x is None else f'{x:.2%}'
    label='全Client等權平均' if n==C else '有效Client平均（部分，不是全Client平均）'
    return f'Shared-test evaluation；有效 {n}/{C}；{label} Local Accuracy：{pct(avg)}；Global Accuracy：{pct(glob)}；Global−Local：'+('N/A' if gap is None else f'{gap:+.3f} 百分點')+('；'+value['reason'] if value.get('reason') else '')
