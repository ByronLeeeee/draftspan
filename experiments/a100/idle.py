"""Evaluate lookup backoff only in concurrent workloads. Run after follow.py."""
import follow as f
import bench as b
import json, traceback
def main():
    b.verify_device()
    b.OUT=b.ROOT/'general'
    b.RECORD=b.OUT/'batches.jsonl'
    b.SERVER=b.ROOT/'llama-general'
    cfg=b.OUT/'config.json'
    data=json.loads(cfg.read_text())
    assert b.digest(b.SERVER)==data['server']=='fc0a97de973c1870554a3f91ab3d602540f46245034e5cb7d16fc0f78ced74b4'
    b.check_server()
    b.workload=f.cases
    mode='idle'
    b.MODES[mode]=b.FAST
    b.FLAGS[mode]='tail,share,edit,sleep'
    data['modes'][mode]=b.MODES[mode]
    data['options'][mode]=b.FLAGS[mode]
    data['idle_sha']=b.digest(__file__)
    cfg.write_text(json.dumps(data,indent=2))
    for i in range(2):
        try:b.run_one("multi",mode,i)
        finally:f.pack()
    print("IDLE DONE",len(b.read_rows(b.RECORD)))
if __name__=='__main__':main()
