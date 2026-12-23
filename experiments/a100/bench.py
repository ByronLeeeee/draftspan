import os, sys, subprocess, shutil, time, json, hashlib, pathlib, concurrent.futures, gzip
from pathlib import Path
ROOT = Path("/content/draftspan-a100-b46adaf")
ROOT.mkdir(exist_ok=True, parents=True)
UPSTREAM = "5c9cd370bbf6c9fa4aaf4a73fd28c89df47d6098"
DRAFTSPAN = "b46adaf813205b154908f8e80fc1f4813e3180c4"
PATCH_SHA = "13fe40d7ac79205fd969285360d4c857ff07bd974f17c4af7c5c91a052bbb584"
HF_REPO = "ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF"
REV = "5b8788d17dd22efd7ba0b78c05ac2d02ce35a121"
FILES = {
    "Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf": (16614736160, "9dfb9b4696d471f16497e8053fd209550858f3dd64ebee7e2572a6e76cfc54f5"),
    "ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf": (21760487616, "537fac733dd303202d4d13e517fd27eb0726b4e6452a45ae6540fa5db067ba0e"),
}
SERVER = ROOT / "llama-server"
MODEL = ROOT / "model" / next(iter(FILES))

def gpu_info():
    return subprocess.check_output(["nvidia-smi","--query-gpu=name,memory.total,memory.used,driver_version,temperature.gpu,clocks.sm","--format=csv,noheader,nounits"],text=True).strip()

def verify_device():
    info=gpu_info()
    print("GPU, total MiB, used MiB, driver, °C, MHz:",info,flush=True)
    if "A100" not in info or "\n" in info:
        raise RuntimeError("Select a single A100 runtime before running this notebook.")
    print("disk free GiB",round(shutil.disk_usage(ROOT).free/2**30,1),flush=True)

def digest(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(8*1024**2),b""):
            h.update(chunk)
    return h.hexdigest()

def download_model():
    from huggingface_hub import hf_hub_download
    required=sum(n for name,(n,h) in FILES.items() if not (MODEL.parent/name).exists())
    if shutil.disk_usage(ROOT).free < required+3*2**30:
        raise OSError("Insufficient disk space for GGUF files")
    def get(name):
        size,sha=FILES[name]
        for attempt in range(3):
            try:
                f=Path(hf_hub_download(repo_id=HF_REPO,filename=name,revision=REV,
                        local_dir=str(MODEL.parent),token=False))
                break
            except Exception as exc:
                print(name, type(exc).__name__,flush=True)
                if attempt==2:raise RuntimeError("GGUF download failed") from None
                time.sleep(5)
        print("checking",name,f.stat().st_size,flush=True)
        if f.stat().st_size!=size or digest(f)!=sha:raise RuntimeError("GGUF hash mismatch")
        print("verified",name,flush=True)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        list(pool.map(get,FILES))
    link=MODEL.with_name(MODEL.name.replace("00001-of","00002-of"))
    target=MODEL.parent/list(FILES)[1]
    if not link.is_symlink() and not link.exists():link.symlink_to(target)
    if link.resolve()!=target.resolve():raise RuntimeError("unexpected shard path")

def libraries():
    import glob
    env={k:v for k,v in os.environ.items() if not k.startswith(("HF_","LLAMA_ARG_"))}
    paths=glob.glob("/usr/local/cuda*/targets/x86_64-linux/lib")+glob.glob("/usr/local/lib/python*/dist-packages/nvidia/*/lib")+glob.glob(str(ROOT/"runtime/nvidia/*/lib"))
    env["LD_LIBRARY_PATH"]=":".join(paths+[env.get("LD_LIBRARY_PATH","")])
    return env

def check_server():
    libs=subprocess.check_output(["ldd",str(SERVER)],text=True,env=libraries())
    missing=[l for l in libs.splitlines() if "not found" in l]
    if missing:raise RuntimeError(missing)
    help_text=subprocess.check_output([str(SERVER),"--help"],env=libraries(),text=True,stderr=subprocess.STDOUT)
    if "--spec-l1-fast" not in help_text:raise RuntimeError("missing fast policy")
    print("llama-server",digest(SERVER),flush=True)

# 先做一次完整筛查。正式对照默认反转顺序再做一轮。
ROUNDS = 2
GROUPS = ["single","long","multi"]
LONG = [(32768,8192)]  # 显存充足时可追加 (65536,16384) 或 (131072,16384)
DENSITIES = [0,1,4,8,16]
CLIENTS = [2,4,8]
KV_FLAGS = []  # 显存不足时统一改为 ["-ctk","q8_0","-ctv","q8_0"]，另起实验
TRACE = True
RUN_ID = "screen01"
OUT = ROOT / ("results-"+RUN_ID)
def numbers(n, gaps=False):
    return " ".join("XX" if gaps and i in (21, 41) else str(i) for i in range(1, n + 1))

def chat(q):
    return "<|im_start|>user\n" + q + "<|im_end|>\n<|im_start|>assistant\n"

CONTRACT_TEXT = "\n".join([
    f"第{i}条 交付与验收：甲方应于本协议生效后第{i*3}个工作日内向乙方提供第{i}批技术资料与样品清单，"
    f"乙方应在收到后五个工作日内完成书面签收并出具验收回执，逾期未提出书面异议的视为验收合格。"
    for i in range(1, 16)
])

TASKS = {
    "copy": {
        "label": "原文复述（短）",
        "prompt": chat("Copy these numbers exactly, without additional text:\n" + numbers(106)),
        "limit": 320,
    },
    "prefix_long": {
        "label": "高复制续写（长）",
        "prompt": numbers(420) + "\n" + numbers(16),
        "limit": 512,
    },
    "contract_edit": {
        "label": "长文档局部修订（合同）",
        "prompt": chat(
            "请完整保留以下合同条款原文，仅做两处修订：将“第3条”中的“五个工作日”改为“十个工作日”，"
            "将“第8条”中的“视为验收合格”改为“需由双方书面确认”。不要省略其余条款：\n" + CONTRACT_TEXT
        ),
        "limit": 768,
    },
    "gap": {
        "label": "缺口插入后恢复",
        "prompt": numbers(108, True) + "\n" + numbers(8),
        "limit": 192,
    },
    "open": {
        "label": "开放问答（负对照）",
        "prompt": chat("Explain how mountains form and what causes them to erode."),
        "limit": 128,
    },
}

import http.client as http_client, socket, re, random, math, statistics, threading, tempfile
from contextlib import contextmanager
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

STOCK = ["--spec-type","ngram-simple","--spec-ngram-simple-size-n","8","--spec-ngram-simple-size-m","63"]
MODES = {"plain":[], "stock63":STOCK, "ramp":STOCK+["--spec-l1-positions","256"],
         "fast":STOCK+["--spec-l1-positions","256","--spec-l1-fast"]}
def http(port, endpoint, params=None, timeout=600):
    con=http_client.HTTPConnection("127.0.0.1",port,timeout=timeout)
    try:
        con.request("GET" if params is None else "POST",endpoint,
                    None if params is None else json.dumps(params,ensure_ascii=False).encode(),
                    {"Content-Type":"application/json"})
        with con.getresponse() as resp:
            data=json.load(resp)
            if resp.status!=200: raise RuntimeError((endpoint,resp.status,str(data)[:220]))
            return data
    finally:con.close()

@contextmanager
def serve(mode,slots,ctx,*,trace=False):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    args=[str(SERVER),"-m",str(MODEL),"--alias","demo","--host","127.0.0.1","--port",str(port),
          "-ngl","99","-np",str(slots),"-c",str(ctx),"--offline","--no-webui","--no-mmproj",
          "--cache-ram","0","--no-cache-prompt","--no-context-shift","--no-kv-unified",
          "--cont-batching","-fa","on","-lv","5" if trace else "4",*KV_FLAGS,*MODES[mode]]
    with tempfile.TemporaryDirectory(dir=ROOT) as td:
        path=Path(td)/"server.log"
        with path.open("wb",buffering=0) as log:
            proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=log,stderr=log,env=libraries())
            try:
                deadline=time.monotonic()+360
                while proc.poll() is None and time.monotonic()<deadline:
                    try:
                        if http(port,"/health",timeout=2).get("status")=="ok":break
                    except (RuntimeError,OSError,http_client.HTTPException,ValueError):pass
                    time.sleep(.4)
                else:raise RuntimeError("server startup failed")
                startup=path.read_text(errors="replace")
                stats=re.findall(r'offloaded (\d+)/(\d+) layers to GPU',startup)
                if not stats or any(int(a)<int(b) for a,b in stats):
                    raise RuntimeError("Cannot confirm full layer offload. Check startup log.")
                info={"startup":[line[:180] for line in startup.splitlines() if "mtp" in line.lower() or "model buffer" in line][-14:],"layers":stats,"gpu":gpu_info(),"args":args[3:]}
                print("ready",mode,slots,ctx,stats,info["gpu"],flush=True)
                yield port,path,info
            except Exception:
                print(path.read_text(errors="replace")[-1700:],flush=True)
                raise
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()

def contract(n_edits,client=0,lines=32):
    selected={1+int((j+.5)*lines/n_edits) for j in range(n_edits)}
    def line(i,change):
        days="十" if change else "五"
        return f"第{i}条 编号{client+101}-{1000+i*17}，甲方收到第{i}批资料后，应在{days}个工作日内交付验收回执。"
    doc="\n".join(line(i,False) for i in range(1,lines+1))
    target="\n".join(line(i,i in selected) for i in range(1,lines+1))
    ids="、".join(map(str,sorted(selected)))
    rule=f"仅将第 {ids} 条的“五个工作日”改为“十个工作日”。" if selected else "保持每条原文完全不变。"
    q="请逐字输出以下全部条款，不要解释、改编号或省略。"+rule+"\n"+doc
    return dict(prompt=chat(q),limit=lines*52,edits=n_edits,lines=lines,selected=sorted(selected),target=target)

def edit_stats(spec,output):
    if spec.get("rename"):return dict(exact_target=output.strip()==spec["target"],applied=output.count("买方"))
    if "edits" not in spec:return {}
    found={}
    for m in re.finditer(r"第(\d+)条[^\n]*?([五十])个工作日",output):
        found.setdefault(int(m[1]),[]).append(m[2])
    wanted=set(spec["selected"])
    return {"requested_edits":len(wanted),"clauses":spec["lines"],
            "recognized":sum(i in found for i in range(1,spec["lines"]+1)),
            "applied":sum(found.get(i)==["十"] for i in wanted),
            "extra_edits":sum(i not in wanted and "十" in v for i,v in found.items()),
            "exact_target":output.strip()==spec["target"]}

def cases(group,port):
    if group=="single":
        for name,t in TASKS.items(): yield name,[t]
        for edits in DENSITIES:yield f"edits_{edits:02d}",[contract(edits)]
    if group=="long":
        for source_len,budget in LONG:
            token_ids=http(port,"/tokenize",dict(content=numbers(source_len//2),add_special=False))["tokens"]
            assert len(token_ids)>=source_len
            prefix=token_ids[:source_len]
            sep=http(port,"/tokenize",dict(content="\n",add_special=False))["tokens"]
            yield f"copy_{source_len}_{budget}",[dict(prompt=prefix+sep+prefix[:48],limit=budget,
                expected=prefix[48:48+budget])]
    if group=="multi":
        for n in CLIENTS:
            for kind in ["copy","edit","open","mixed"]:
                slots=[]
                for i in range(n):
                    if kind=="copy":
                        start=1001+i*1000
                        text=" ".join(map(str,range(start,start+320)))
                        t=dict(prompt=text+"\n"+" ".join(map(str,range(start,start+12))),limit=768)
                    elif kind=="edit" or (kind=="mixed" and i%2==0):t=contract(2,i,16)
                    else:t=dict(prompt=chat(f"Question {i+1}. Explain the causes of erosion in region {i+1}."),limit=192)
                    slots.append(t)
                yield f"{kind}_{n}p",slots

def run_batch(port,specs):
    gate=threading.Barrier(len(specs)+1,timeout=60)
    def worker(spec):
        body=dict(prompt=spec["prompt"],n_predict=spec["limit"],seed=1,temperature=0,
            repeat_penalty=1.0,stream=False,cache_prompt=False,return_tokens=True)
        gate.wait()
        begin=time.perf_counter()
        data=http(port,"/completion",body)
        ended=time.perf_counter()
        return data,begin,ended
    with ThreadPoolExecutor(len(specs)) as pool:
        jobs=[pool.submit(worker,s) for s in specs]
        gate.wait()
        responses=[j.result() for j in jobs]
    t0=min(r[1] for r in responses)
    batch_ms=1000*(max(r[2] for r in responses)-t0)
    rows=[]
    for i,((data,start,end),spec) in enumerate(zip(responses,specs)):
        t=data["timings"]
        n=t["predicted_n"]
        if not n or t["predicted_ms"]<=0 or t.get("cache_n",0) or data.get("truncated"):
            raise ValueError(("empty/truncated/cached",t))
        tokens=data.get("tokens") or []
        text=data.get("content") or ""
        if not (tokens or text): raise ValueError("missing output")
        stream=json.dumps(tokens or text,ensure_ascii=False,separators=(",",":")).encode()
        draft=t.get("draft_n",0)
        acc=t.get("draft_n_accepted",0)
        row=dict(client=i,limit=spec["limit"],prompt_n=t["prompt_n"],prompt_ms=t["prompt_ms"],
                 predicted_n=n,predicted_ms=t["predicted_ms"],decode_tps=n*1000/t["predicted_ms"],
                 draft_n=draft,accepted=acc,wasted=draft-acc,accept_pct=100*acc/draft if draft else None,
                 cache_n=t.get("cache_n"),stop=data.get("stop_type"),wall_ms=(end-start)*1000,
                 launch_ms=(start-t0)*1000,stream_hash=hashlib.sha256(stream).hexdigest(),
                 stream_type="ids" if tokens else "text",**edit_stats(spec,text))
        if spec.get("expected") is not None:
            expected=spec["expected"]
            row["copy_aligned_pct"]=100*sum(a==b for a,b in zip(tokens,expected))/len(expected) if tokens else None
        rows.append(row)
    return dict(batch_ms=batch_ms,throughput=sum(r["predicted_n"] for r in rows)*1000/batch_ms,rows=rows)

def read_rows(file):
    return [json.loads(l) for l in file.read_text().splitlines() if l.strip()] if file.exists() else []

def append(file,obj):
    with file.open("a",encoding="utf-8") as f:
        print(json.dumps(obj,ensure_ascii=False,allow_nan=False),file=f,flush=True)


import zipfile, traceback
FAST=MODES["fast"]
MTP=["--spec-type","draft-mtp","--spec-draft-n-max","2"]
FLAGS={"stock63":"","fast":"","tail":"tail","hybrid":"hybrid","share":"share","edit":"edit",
       "cost":"cost","sleep":"sleep","multi":"multi","combo":"hybrid,tail,share,edit",
       "direct":"tail,share,edit","mtp":"","mixmtp":"tail,share,edit"}
MODES={k:FAST for k in FLAGS}
MODES.update(stock63=STOCK,mtp=MTP,mixmtp=["--spec-type","ngram-simple,draft-mtp",*FAST[2:],"--spec-draft-n-max","2"])
OUT=ROOT/"policy2"
RECORD=OUT/"batches.jsonl"
CORE=["stock63","fast","combo","direct"]
GROUP_MODES={"single":["stock63","fast","tail","hybrid","edit","cost","sleep","multi","combo","direct","mtp","mixmtp"],
             "multi":["stock63","fast","share","combo","direct","sleep"],"long":CORE}
def long_contract(port,n):
    # Choose whole clauses to within one clause of target token count.
    clauses=[]
    kinds=["设备交付","软件验收","资料保密","权利担保","费用结算","争议处理","技术支持","违约责任"]
    for i in range(1,1801):
        clauses.append(f"第{i}条 {kinds[(i*5)%8]} 编号{4000+i*17}。甲方应在收到乙方第{i}批书面通知后五个工作日内核对附件{7000+i*19}并出具回执，异议应说明具体理由。")
    def count(t):return len(http(port,"/tokenize",dict(content=t,add_special=False))["tokens"])
    per=count("\n".join(clauses[:500]))/500
    m=int(n/per)
    for _ in range(5):
        t="\n".join(clauses[:m])
        delta=n-count(t)
        if abs(delta)<65:break
        m+=round(delta/per)
    assert abs(n-count(t))<100
    ids=[3,9,15,21,27,33]
    rule="请完整输出下述合同的前36条，保留原文，不要解释。仅将第 "+"、".join(map(str,ids))+" 条的“五个工作日”改为“十个工作日”。"
    return dict(prompt=chat(rule+"\n"+t),limit=2400,edits=6,lines=36,selected=ids,
        target="\n".join(c.replace("五个工作日","十个工作日") if i+1 in ids else c for i,c in enumerate(clauses[:36])))
def workload(group,port):
    if group=="long":
        yield from cases("long",port)
        for n in [32768,65536]:yield "law"+str(n),[long_contract(port,n)]
    elif group=="multi":
        jobs=dict(cases("multi",port))
        for k in ["copy_8p","edit_8p","open_4p","mixed_2p","mixed_4p","mixed_8p","open_8p"]:
            yield k,jobs[k]
        yield "one_copy_7_open",jobs["copy_8p"][:1]+jobs["open_8p"][1:]
    else:
        yield from cases("single",port)
        # Same opening in multiple sources, followed by diverging continuations.
        s1=numbers(100);s2=numbers(90)+" "+ " ".join(map(str,range(701,761)))
        yield "duplicates",[dict(prompt=s1+"\n"+s2+"\n"+numbers(11),limit=320)]
        doc="\n".join(f"第{i}条 甲方应在交付第{i}期设备前，向乙方提交编号为{1345+i}的检验说明书。" for i in range(1,25))
        yield "rename",[dict(prompt=chat("仅将全文中的“甲方”改为“买方”，完整输出原文，不要解释。\n"+doc),limit=1152,target=doc.replace("甲方","买方"),rename=True)]
def run_one(group,mode,trial):
    slots,ctx={"single":(1,8192),"multi":(8,24576),"long":(1,69632)}[group]
    os.environ["DRAFTSPAN_LAB"]=FLAGS[mode]
    done={(b["group"],b["mode"],b["trial"],b["task"]) for b in read_rows(RECORD)}
    print("BEGIN",trial,group,mode,flush=True)
    with serve(mode,slots,ctx) as (port,path,info):
        append(OUT/"servers.jsonl",dict(group=group,mode=mode,trial=trial,**info))
        run_batch(port,[dict(prompt=f"Warmup {j}. Continue: 1 2 3 4 5 6",limit=12) for j in range(slots)])
        tasks=list(workload(group,port))
        if trial%2:tasks.reverse()
        for name,items in tasks:
            if (group,mode,trial,name) in done:continue
            h=hashlib.sha256(json.dumps(items,sort_keys=True).encode()).hexdigest()
            result=run_batch(port,items)
            result.update(task=name,trial=trial,mode=mode,group=group,clients=len(items),input_hash=h,gpu=gpu_info())
            append(RECORD,result)
            rs=result["rows"]
            print("OK",trial,mode,name,round(rs[0]["decode_tps"] if slots==1 else result["throughput"],2),
                  sum(r["predicted_n"] for r in rs),sum(r["draft_n"] for r in rs),sum(r.get("applied",0) for r in rs),flush=True)
def pack():
    with zipfile.ZipFile(ROOT/"policy2.zip","w",zipfile.ZIP_DEFLATED) as z:
        for f in OUT.iterdir():
            if f.suffix in (".json",".jsonl",".csv"):z.write(f,f.name)
def main():
    verify_device(); check_server()
    OUT.mkdir(exist_ok=True)
    cfg=dict(modes=MODES,options=FLAGS,server=digest(SERVER),device=gpu_info().split(",")[0],
             revision=REV,files=FILES,upstream=UPSTREAM,base=DRAFTSPAN,script=digest(__file__))
    file=OUT/"config.json"
    if file.exists():assert json.loads(file.read_text())==json.loads(json.dumps(cfg))
    file.write_text(json.dumps(cfg,indent=2))
    groups=sys.argv[1:] or ["single","multi","long","long:1","multi:1","single:1"]
    for entry in groups:
        group,_,idx=entry.partition(":")
        trial=int(idx or 0)
        if group=="probe":
            probe()
            continue
        modes=GROUP_MODES[group] if not trial else list(reversed(CORE))
        for mode in modes:
            marker=OUT/f"{trial}_{group}_{mode}.done"
            if marker.exists():continue
            try:
                run_one(group,mode,trial)
                marker.touch()
            except Exception as exc:
                traceback.print_exc()
                append(OUT/"servers.jsonl",dict(error=str(exc)[:500],trial=trial,mode=mode,group=group))
                if mode in CORE and group=="single":raise
            finally:pack()
    print("DONE",len(read_rows(RECORD)),flush=True)
def probe():
    for mode in ["combo","direct","cost","multi","sleep","share"]:
        os.environ["DRAFTSPAN_LAB"]=FLAGS[mode]
        with serve(mode,1,8192,trace=True) as (port,path,info):
            for name,items in workload("single",port):
                if name not in ("copy","edits_08","contract_edit","rename","duplicates","open"):continue
                off=path.stat().st_size
                row=run_batch(port,items)["rows"][0]
                text=path.read_bytes()[off:].decode(errors="replace")
                ks=[int(i) for i in re.findall(r'LAB draft k=(\d+)',text)]
                append(OUT/"trace.jsonl",dict(mode=mode,task=name,shadow="LAB begin shadow=1" in text,
                    native=text.count('lookup=0'),lookup=text.count('lookup=1'),widths=ks,verified=sum(ks)==row['draft_n']))
        pack()
if __name__=="__main__":main()
