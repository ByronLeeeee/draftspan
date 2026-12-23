"""Secondary A100 trial with general rule parsing, on a second binary."""
from pathlib import Path
import sys, os, gzip, hashlib, subprocess, json, zipfile, traceback
import bench as b

def cases(group,port):
    assert group=="single"
    yield "contract_edit",[b.TASKS["contract_edit"]]
    def item(header,lines,targets):
        return dict(prompt=b.chat("完整输出以下全部条款，不作解释。"+header+"\n"+"\n".join(lines)),
                    target="\n".join(targets),limit=1536,check=True)
    lines=[f"第{i}条 第{300+i}批货物应送达苏州市指定仓库，签收后应于当日通知承运人，运费为人民币4800元。" for i in range(1,25)]
    ids=[2,4,7,10,12,15,18,21,23]
    clause_ids="、".join(map(str,ids))
    def apply(rows,a,z):return [r.replace(a,z) if i in ids else r for i,r in enumerate(rows,1)]
    rule=f"仅将第 {clause_ids} 条的“苏州市”改为“广州市”。"
    target=apply(lines,"苏州市","广州市")
    yield "city",[item(rule,lines,target)]
    yield "amount",[item(f"仅将第 {clause_ids} 条的“4800元”改为“12500元”。",lines,apply(lines,"4800元","12500元"))]
    yield "three",[item(rule+"将全文中的“承运人”改为“物流服务商”，将全文中的“4800元”改为“5600元”。",lines,
                          [t.replace("承运人","物流服务商").replace("4800元","5600元") for t in target])]
    yield "free_edit",[item("把文中提到的苏州市统一替换成广州市。",lines,[r.replace("苏州市","广州市") for r in lines])]
    yield "edits_16",[b.contract(16)]
    yield "open",[b.TASKS["open"]]
    yield "prefix_long",[b.TASKS["prefix_long"]]
old=b.edit_stats
def stats(spec,text):
    if spec.get('check'):return dict(exact_target=text.strip()==spec['target'])
    return old(spec,text)

def main():
    b.verify_device()
    b.SERVER=b.ROOT/'llama-general'
    assert b.digest(b.SERVER)=='fc0a97de973c1870554a3f91ab3d602540f46245034e5cb7d16fc0f78ced74b4'
    b.OUT=b.ROOT/'general'
    b.OUT.mkdir(exist_ok=True)
    b.RECORD=b.OUT/'batches.jsonl'
    b.edit_stats=stats
    b.workload=cases
    b.FLAGS["assist"]="edit,share"
    b.MODES["assist"]=b.FAST
    b.CORE=['stock63','fast','assist','combo']
    b.GROUP_MODES['single']=b.CORE+['direct']
    def pack():
        with zipfile.ZipFile(b.ROOT/"general.zip","w",zipfile.ZIP_DEFLATED) as z:
            for f in b.OUT.iterdir():
                if f.suffix in (".json",".jsonl",".csv"):z.write(f,f.name)
    b.pack=pack
    b.main()
if __name__=='__main__':main()
