"""Run only with the actual pinned LEM2 checkout and ARM64 dependencies."""
import numpy as np
import pandas as pd
import pytest
from roughset.reduct import select_minimum_reduct
from phase3.fast.reduct import select_minimum_reduct_fast
from phase3.fast.wide_exact import select_minimum_reduct_wide
from phase3.fast.greedy import greedy_pos_iter
from phase3.fast.greedy_compressed import greedy_pos_compressed

@pytest.mark.parametrize('seed', range(36))
def test_real_repository_adapter(seed):
    rng=np.random.default_rng(seed)
    m=seed%6+1
    n=seed%30+2
    f=[f'f{j:02}' for j in range(m)][::-1]
    df=pd.DataFrame(rng.integers(0,4,(n,m)),columns=f)
    if seed%3==0:
        df[f[0]]=df[f[0]].astype(float)
        df.loc[::5,f[0]]=np.nan
    df['d']=rng.integers(0,3,n)
    ref=select_minimum_reduct(df,f,'d')
    for core in (True,False):
        assert select_minimum_reduct_wide(df,f,'d',core_pruning=core)==ref
    assert select_minimum_reduct_fast(df,f,'d')==ref
    a,b=greedy_pos_iter(df,f,'d'),greedy_pos_compressed(df,f,'d')
    for name in ('selected','positive_region','full_positive_region','reduct_size',
                 'is_minimum_cardinality','candidate_count'):
        assert getattr(a,name)==getattr(b,name)


def test_wide_real_repository_result_type_and_lex_ties():
    rng=np.random.default_rng(124)
    x=rng.integers(0,3,(300,54))
    x[:,-1]=x[:,0]
    f=[f'f{j:02}' for j in range(54)][::-1]
    df=pd.DataFrame(x,columns=f)
    df['d']=x[:,0]
    result=select_minimum_reduct_wide(df,f,'d')
    assert result.candidate_reducts == (('f00',), ('f53',))
    assert result.selected_reduct == ('f00',)
    assert result.candidate_count==2 and result.selected_dependency==1.0
