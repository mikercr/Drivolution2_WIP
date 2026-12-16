"""Recompute manuscript tables from the supplied observations."""
import pandas as pd, numpy as np, os
from pathlib import Path
root=Path(os.environ['OUTPUT'])
def read(f):return pd.read_csv(root/f)
def interval(x):
    means=np.random.default_rng(2026).choice(x,(10000,len(x))).mean(axis=1)
    return np.round([np.mean(x),*np.quantile(means,[.025,.975])],5)
for length in [5,10]:
    a=read(f'matched{length}.csv')
    b=a[a.fault=='clean']
    print(length,'phases')
    print(b.groupby('mode')[['start_mae','end_mae','paired_duration_mae','wait_mae','state_accuracy','premature']].mean().round(5).to_string())
    wide=b.pivot(index='seed',columns='mode',values='state_accuracy')
    for m in 'RS': print('F minus',m,interval(wide.F-wide[m]))
    if length==5:print(a[a['mode']=='F'].groupby(['fault','level'])[['order_coverage','state_accuracy','reported_end']].mean().round(4).to_string())
for m in 'RSF':
    v=read(f'visits-{m}.csv')
    assert len(v)==500 and v.closed.all()
    print(m,len(v),v.has_start.sum(),v.has_end.sum())
b=pd.concat([read(f'load-{m}.csv') for m in 'RSF'])
assert len(b)==54 and (b.products==b.persisted).all() and (b.products==b.http200).all()
print('E2 total',b.products.sum())
print(b.groupby(['mode','rate'])[['p50_ms','p95_ms','p99_ms','effective_per_s','rss_peak_mb','cpu_pct','pending']].median().round(2).to_string())
print('E3',read('challenge.csv').groupby('fault').sum().to_string())
if (root/'e4-3.csv').exists():
    a=pd.concat([read(f'e4-{i}.csv').assign(run=i) for i in [1,2,3]])
    assert len(a)==270 and a.groupby(['run','product','station','kind']).size().eq(1).all()
    a['reload_ms']=a.visible_ms-a.confirmed_ms
    print(a.filter(regex='_ms$').quantile([.50,.95,.99,1]).round(2).to_string())
    print(a.groupby('run').visible_ms.agg(['median','max']))
    print('exceedances at 250,500,1000 ms',[(a.visible_ms>t).sum() for t in (250,500,1000)])
if (root/'sustained-F.csv').exists():print(read('sustained-F.csv').to_string(index=False))
