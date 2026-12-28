from contrast import *
from scipy.stats import ttest_ind,ttest_rel
from math import isclose
d={'x':[['a',3],['b',5],['c',6]],'y':[['f',4],['g',7],['h',3],['i',9]],'design':'independent','unit':'mm','level':.95}
def verify(ref):
    r=contrast(d)
    for a,b in zip([r['t'],r['p_two_sided'],r['df'],*r['interval']],[ref.statistic,ref.pvalue,ref.df,*ref.confidence_interval()]):
        assert isclose(a,b,rel_tol=1e-10,abs_tol=1e-12)
verify(ttest_ind([3,5,6],[4,7,3,9],equal_var=False))
d['design']='paired'
try:contrast(d)
except ValueError:pass
else:raise AssertionError
d['y']=[['b',2],['c',4],['a',3]]
verify(ttest_rel([3,5,6],[3,2,4]))
print('PASS independent and shuffled pairs vs SciPy, two CI endpoints, df, statistic, p, unmatched IDs')
