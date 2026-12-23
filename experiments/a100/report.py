"""Summarize timed batches. Requires only Python's standard library."""
import csv,json,sys,zipfile
from pathlib import Path
from collections import defaultdict
def report(file):
    path=Path(file)
    if path.is_dir():
        raw=(path/'batches.jsonl').read_bytes()
        cfg=json.loads((path/'config.json').read_bytes())
    else:
        with zipfile.ZipFile(file) as data:
            raw=data.read('batches.jsonl')
            cfg=json.loads(data.read('config.json'))
    rows=[json.loads(x) for x in raw.splitlines()]
    print(len(rows),'batches',sum(x['clients'] for x in rows),'requests')
    index={}
    hashes={}
    for b in rows:
        task=b['task']
        key=(task,b['mode'],b['trial'])
        assert key not in index,key
        assert hashes.setdefault(task,b['input_hash'])==b['input_hash']
        assert len(b['rows'])==b['clients'] and all(not r['cache_n'] and r['predicted_n'] for r in b['rows'])
        index[key]=b
    def metric(xs):
        rs=[r for b in xs for r in b['rows']]
        ms=sum(b['batch_ms'] for b in xs)
        total=sum(r['predicted_n'] for r in rs)
        tp=total*1000/(ms if xs[0]['clients']>1 else sum(r['predicted_ms'] for r in rs))
        return tp,ms/len(xs),rs,total
    table=[]
    for task in hashes:
        for m in cfg['modes']:
            ids=sorted(i for t,n,i in index if t==task and m==n and all((t,q,i) in index for q in ('stock63','fast')))
            if not ids:continue
            def get(mode):return metric([index[task,mode,i] for i in ids])
            tp,ms,rs,total=get(m)
            rec=dict(task=task,mode=m,pairs=len(ids),tps=round(tp,2),batch_s=round(ms/1000,3),tokens=total,
                requests=len(rs),draft=sum(r['draft_n'] for r in rs),accepted=sum(r['accepted'] for r in rs),
                max_launch_ms=round(max(r['launch_ms'] for r in rs),2))
            for k in ['applied','requested_edits','extra_edits','exact_target','recognized']:
                if any(k in r for r in rs):rec[k]=sum(r[k] for r in rs if k in r)
            for ref in ('stock63','fast','stockmtp','fastmtp','direct'):
                if not all((task,ref,i) in index for i in ids):continue
                t,w,rr,nt=get(ref)
                rec.update({ref+'_gain_pct':round((tp/t-1)*100,2),ref+'_time_saved_pct':round((1-ms/w)*100,2),
                    ref+'_matched':sum(r['stream_hash']==q['stream_hash'] for r,q in zip(rs,rr)),
                    ref+'_tokens':nt})
            table.append(rec)
    with Path(file).with_suffix('.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for item in table for k in item)))
        writer.writeheader()
        writer.writerows(table)
    for task in hashes:
        print(task,' '.join(str(x['mode'])+'='+str(x['tps']) for x in table if x['task']==task))
    return table
if __name__=='__main__':report(sys.argv[1])
