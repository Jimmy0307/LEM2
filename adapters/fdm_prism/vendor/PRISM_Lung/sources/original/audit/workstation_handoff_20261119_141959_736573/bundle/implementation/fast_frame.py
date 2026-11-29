"""Read-only table protocol for the UNMODIFIED project.PRISM.fit.
Only replaces pandas indexing overhead; no candidate, score or stopping code.
"""
import numpy as np
import pandas as pd
class Missing:
 def __init__(self,value):self.value=bool(value)
 def any(self):return self
 def __bool__(self):return self.value
class Column:
 def __init__(self,values):self.values=values
 def to_numpy(self):return self.values
class Location:
 def __init__(self,table):self.table=table
 def __getitem__(self,index):
  mask,name=index;return self.table._columns[name].values[mask]
class ArrayFrame:
 def __init__(self,columns):
  self.columns=list(columns);self._columns={n:Column(np.asarray(v)) for n,v in columns.items()}
  self.n=len(next(iter(self._columns.values())).values) if self.columns else 0
  assert all(len(c.values)==self.n for c in self._columns.values())
  self.missing=any(pd.isna(c.values).any() for c in self._columns.values());self.loc=Location(self)
 def __len__(self):return self.n
 def __getitem__(self,name):return self._columns[name]
 def isna(self):return Missing(self.missing)
 @classmethod
 def from_frame(cls,frame):return cls({c:frame[c].to_numpy() for c in frame})
