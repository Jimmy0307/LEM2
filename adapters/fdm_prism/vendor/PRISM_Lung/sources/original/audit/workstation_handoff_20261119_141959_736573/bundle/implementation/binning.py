from common import *
import numpy as np
import pandas as pd
from discretizer import GlobalDiscretizer
from fast_frame import ArrayFrame

class FrozenDiscretizer:
 """Apply a precomputed training-only mapping to the original row identities."""
 def __init__(self,matrix,features,nominal,boundaries):
  self.matrix=matrix;self.columns=features;self.nominal=nominal;self.boundaries={k:np.asarray(v) for k,v in boundaries.items()}
 def transform(self,X):
  assert list(X)==self.columns
  indices=np.asarray(X.index,dtype=int);sub=self.matrix[indices]
  return ArrayFrame({c:np.asarray(self.nominal[c],dtype=object)[sub[:,i]] if c in self.nominal else sub[:,i].astype(np.int64) for i,c in enumerate(self.columns)})

def cdf_fit(values):
 unique,counts=np.unique(np.asarray(values,float),return_counts=True)
 return dict(unique=unique.tolist(),cumulative_counts=np.cumsum(counts).tolist(),n=int(sum(counts)),constant=len(unique)==1)

def cdf_transform(values,mapping):
 positions=np.searchsorted(np.asarray(mapping['unique']),np.asarray(values,float),side='right')
 cumulative=np.r_[0,np.asarray(mapping['cumulative_counts'],dtype=np.int64)]
 return cumulative[positions]/mapping['n']

def he_codes(values,mapping,k):
 u=cdf_transform(values,mapping)
 return np.ones(len(u),dtype=np.int16) if mapping['constant'] else np.searchsorted(np.linspace(0,1,k+1)[1:-1],u,side='right').astype(np.int16)+1

def prepare_maps(batch,settings):
 batch=Path(batch)
 for name,info in load(batch/'data_manifest.json').items():
  with (batch/'data'/name/'prepared.pkl').open('rb') as f:data=pickle.load(f)
  X,y=data['X'],data['y'];features=list(X)
  nominal={c:([str(i) for i in [-1,0,1]] if c=='Tendency' else ['0','1']) for c in info['nominal_features']}
  for seed in settings['seeds']:
   for pct in settings['train_percentages']:
    ix=load(batch/'partitions'/name/f'train_{pct}'/f"c{settings['clients'][0]}_seed{seed}.json");train=ix['train'];test=ix['test']
    maps={c:cdf_fit(X.iloc[train][c]) for c in info['numeric_features']}
    cdfpath=batch/'mappings'/name/f'train_{pct}'/f'cdf_seed{seed}.json.gz'
    gzout(cdfpath,dict(dataset=name,seed=seed,train_percent=pct,fit_indices=train,fit_rows_sha=digest(train),fit_only='selected training rows',columns=maps))
    shared=GlobalDiscretizer(2)
    numeric=X.iloc[train].select_dtypes(include='number')
    statistics=dict(columns=features,minimum=numeric.min().to_dict(),maximum=numeric.max().to_dict())
    for k in settings['bins']:
     shared.bins=k;shared.fit_statistics([statistics]);official=shared.transform(X)
     for method in settings['methods']:
      folder=batch/'mappings'/name/f'train_{pct}'/f'{method}_k{k}_seed{seed}';folder.mkdir(parents=True,exist_ok=True)
      matrix=np.zeros((len(X),len(features)),dtype=np.int16);attrs=[];boundaries={}
      for j,c in enumerate(features):
       if c in nominal:
        cats=nominal[c];lookup={v:i for i,v in enumerate(cats)};matrix[:,j]=X[c].astype(str).map(lookup).to_numpy()
        counts=np.bincount(matrix[train,j],minlength=len(cats)).tolist();a=dict(name=c,kind='categorical',categories=cats,counts=counts,configured_bins=None,actual_bins=len(cats),coordinate='original categories',train_iqr=None)
       else:
        raw=X[c].to_numpy(float);iqr=float(np.quantile(raw[train],.75)-np.quantile(raw[train],.25))
        if method=='equal_width':
         edges=shared.boundaries[c];matrix[:,j]=official[c].to_numpy();coordinate='original numeric';train_iqr=iqr
        else:
         matrix[:,j]=he_codes(raw,maps[c],k);edges=np.array([0.,1.]) if maps[c]['constant'] else np.linspace(0,1,k+1);coordinate='CDF u=F_train(x)';train_iqr=None
        boundaries[c]=edges.tolist();n=len(edges)-1;counts=np.bincount(matrix[train,j],minlength=n+1)[1:n+1].tolist()
        assert sum(counts)==len(train) and matrix[:,j].min()>=1 and matrix[:,j].max()<=n
        a=dict(name=c,kind='numeric',edges=edges.tolist(),counts=counts,configured_bins=k,actual_bins=n,nonempty_bins=sum(v>0 for v in counts),empty_bins=sum(v==0 for v in counts),
          coordinate=coordinate,train_iqr=train_iqr,original_train_iqr=iqr,constant=maps[c]['constant'],
          relative_width_reason='Not comparable: displayed edges are CDF units, original-unit IQR definition is not applied' if method!='equal_width' else None)
       attrs.append(a)
      np.save(folder/'codes.npy',matrix)
      mapping=dict(dataset=name,method=method,seed=seed,train_percent=pct,bins=k,features=features,nominal_categories=nominal,boundaries=boundaries,
        fit_indices_sha=digest(train),test_indices_sha=digest(test),codes_sha=sha(folder/'codes.npy'),cdf_mapping=str(cdfpath),cdf_sha=sha(cdfpath),attributes=attrs,
        interval='[left,right); internal equality belongs to upper bin; u=1 included in last; constant maps to bin1; outside raw train range CDF=0/1')
      dump(folder/'mapping.json',mapping)
    print('MAPPINGS',name,pct,seed,flush=True)
