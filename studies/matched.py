"""E1 and E3: seeded, discrete-time observation model, independent of server code.
Run with Python 3 and numpy. Times in seconds. No physical or live API measurements.
"""
import numpy as np, csv,os
from pathlib import Path
out=Path(os.environ['OUTPUT'])
length=int(os.getenv('PHASES',5))
assert length in (5,10)
n=100*length
scenarios={'clean':[0],'lossA':[.01,.05,.10,.20],'dupA':[.05,.10,.20],'lossS':[.01,.05,.10],'lossC':[.01,.05,.10],'swapSC':[.01,.05,.10],'lateA':[.1,.5,1,2,5]}
def mean(x):return np.mean(x) if x.size else float('nan')
with (out/f'matched{length}.csv').open('w') as stream:
 w=csv.writer(stream)
 w.writerow('seed mode fault level visit_coverage reported_start reported_end order_coverage start_mae end_mae processing_mae wait_mae state_accuracy premature blocked_visits paired_duration_mae paired_n duplicate_reads'.split())
 for seed in range(30):
    g=np.random.default_rng(seed)
    wait=g.uniform(1,10,n); process=g.uniform(10,60,n); transfer=g.uniform(1,8,n)
    truth_start=wait; truth_end=wait+process; interval=truth_end+transfer
    # Notification transport for arrivals. Workstation clock errors are independent.
    lag=g.uniform(.02,.20,n); start=truth_start+g.uniform(-.05,.05,n); end=truth_end+g.uniform(-.05,.05,n)
    # A sampled instant per physical visit, identical for all scenarios and modes.
    t=g.uniform(0,interval); truth=(t>=truth_start).astype(int)+(t>=truth_end)
    ranks=g.permutation(n)
    for fault,levels in scenarios.items():
     for level in levels:
        hit=ranks<round(level*n)
        a=lag+(level if fault=='lateA' else 0)
        available=~(hit & (fault=='lossA'))
        for m in 'RSF':
            # Within a product, an open visit without a required signal blocks the next arrival.
            # Missing whole visits leave a gap and do not prevent observing later visits.
            s=available & (a<=start) & ~(hit & (fault=='lossS'))
            c=s & ~(hit & (fault in ('lossC','swapSC')))
            valid={'R':available,'S':s,'F':c}[m]
            blocked=(available & ~valid).reshape(100,length)
            allowed=np.cumsum(blocked,axis=1)-blocked==0
            seen=available & allowed.ravel()
            active=seen if m=='R' else seen & s
            done=active if m!='F' else seen & c
            # R and S use next recorded arrival as a proxy on adjacent, non-final visits only.
            adjacent=done & np.roll(seen,-1) & (np.arange(n)%length!=length-1)
            paired=adjacent
            last=done if m=='F' else adjacent
            left=a if m=='R' else start
            right=end if m=='F' else interval+np.roll(a,-1)
            # Implicit R baseline treats a registered visit as processing. Unknown is scored wrong.
            pred=np.full(n,-1)
            pred[seen & (t>=a)]=0
            pred[active & (t>=np.maximum(left,a))]=1
            if m=='F':pred[done & (t>=end)]=2
            # Conservative proxy: models R/S would mark every phase complete by next visit/manual close
            # only if all required arrival/start records exist. No inferred end is scored as reported.
            complete=done.reshape(100,length).all(axis=1)
            w.writerow([seed,m,fault,level,seen.mean(),active.mean() if m!='R' else 0,done.mean() if m=='F' else 0,complete.mean(),
             mean(abs(left-truth_start)[active]),mean(abs(right-truth_end)[last]),mean(abs(right-left-process)[last]),
             mean(abs(start-a-wait)[active]) if m!='R' else '',np.mean(pred==truth),
             np.mean((pred==1)&(truth==0)),int((seen & ~valid).sum()),mean(abs(right-left-process)[paired]),paired.sum(),int(hit.sum()) if fault=="dupA" else 0])
