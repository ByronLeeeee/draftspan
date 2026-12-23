"""Additional MTP and concurrent comparisons, run AFTER extra.py."""
import extra as e
import bench as b
import json, sys, zipfile, traceback
old_work=b.workload
def cases(group,port):
    if group=="single":
        yield from e.cases(group,port)
    else:
        for name,spec in old_work(group,port):
            if group=="long" or name in ("mixed_8p","edit_8p","copy_8p","open_8p","one_copy_7_open"):
                yield name,spec
def pack():
    with zipfile.ZipFile(b.ROOT/"general.zip","w",zipfile.ZIP_DEFLATED) as z:
        for f in b.OUT.iterdir():
            if f.suffix in (".json",".jsonl",".csv"):z.write(f,f.name)
def main():
    b.verify_device()
    b.OUT=b.ROOT/'general'
    b.RECORD=b.OUT/'batches.jsonl'
    b.SERVER=b.ROOT/'llama-general'
    cfg=b.OUT/'config.json'
    data=json.loads(cfg.read_text())
    assert b.digest(b.SERVER)==data['server']=='fc0a97de973c1870554a3f91ab3d602540f46245034e5cb7d16fc0f78ced74b4'
    assert b.digest(b.__file__)==b.digest('bench.py')
    b.check_server()
    b.workload=cases
    b.edit_stats=e.stats
    b.MODES['both']=b.MODES['mixmtp']
    b.FLAGS['both']='hybrid,tail,share,edit'
    for k in ('both','mixmtp','combo','stock63','fast'):
        assert data['modes'].setdefault(k,b.MODES[k])==b.MODES[k]
        assert data['options'].setdefault(k,b.FLAGS[k])==b.FLAGS[k]
    data.update(bench_sha=b.digest(b.__file__),follow_sha=b.digest(__file__),extra_sha=b.digest(e.__file__))
    cfg.write_text(json.dumps(data,indent=2))
    plan=[('single',0,['mixmtp','both']),('multi',0,['stock63','fast','combo','mixmtp','both']),
          ('long',0,['stock63','fast','combo','mixmtp','both']),('multi',1,['both','mixmtp','combo','fast','stock63']),
          ('single',1,['both','mixmtp'])]
    for group,trial,modes in plan:
        for mode in modes:
            marker=b.OUT/f"{trial}_{group}_{mode}.done"
            if marker.exists():continue
            try:
                b.run_one(group,mode,trial)
                marker.touch()
            except Exception as err:
                traceback.print_exc()
                b.append(b.OUT/"servers.jsonl",dict(group=group,trial=trial,mode=mode,error=str(err)[:500]))
            finally:pack()
    print("FOLLOW DONE",len(b.read_rows(b.RECORD)))
if __name__=='__main__':main()
