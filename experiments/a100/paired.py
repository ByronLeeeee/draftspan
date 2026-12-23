"""Paired native, fast and edit lookup tests with MTP off/on."""
import hashlib, json, os, sys, zipfile
import bench as b
import extra as e

BASE = ('stock63','fast','direct')
ARMS = ('stock63','stockmtp','fast','fastmtp','direct','mixmtp')
DEFAULT_SERVER = 'fc0a97de973c1870554a3f91ab3d602540f46245034e5cb7d16fc0f78ced74b4'
original = b.workload

def cases(group, port):
    if group == 'single':
        yield from e.cases(group, port)
    else:
        for name, specs in original(group, port):
            if group == 'long' or name in ('copy_8p','edit_8p','mixed_8p','open_8p','one_copy_7_open'):
                yield name, specs

def pack():
    path = b.ROOT/'paired.zip'
    with zipfile.ZipFile(path.with_suffix('.tmp'),'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(b.OUT.iterdir()):
            if f.suffix in ('.json','.jsonl'):
                z.write(f, f.name)
    path.with_suffix('.tmp').replace(path)

def run(groups):
    b.verify_device()
    b.SERVER = b.ROOT/'llama-general'
    assert b.digest(b.SERVER) == os.getenv('DS_VERIFIED_SERVER',DEFAULT_SERVER)
    b.check_server()
    b.OUT = b.ROOT/'paired'
    b.OUT.mkdir(exist_ok=True)
    b.RECORD = b.OUT/'batches.jsonl'
    b.workload = cases
    b.edit_stats = e.stats
    for mode, ref in zip(ARMS[1::2],BASE):
        b.MODES[mode] = ['--spec-type','ngram-simple,draft-mtp',*b.MODES[ref][2:],'--spec-draft-n-max','2']
        b.FLAGS[mode] = b.FLAGS[ref]
    config = dict(modes={k:b.MODES[k] for k in ARMS},options={k:b.FLAGS[k] for k in ARMS},
        revision=b.REV,files=b.FILES,server=b.digest(b.SERVER),upstream=b.UPSTREAM,base=b.DRAFTSPAN,
        device=b.gpu_info().split(',')[0],scripts={b.Path(p).name:b.digest(p) for p in [__file__,b.__file__,e.__file__]})
    cfg = b.OUT/'config.json'
    if cfg.exists():assert json.loads(cfg.read_text()) == json.loads(json.dumps(config))
    cfg.write_text(json.dumps(config,indent=2))
    for group in groups:
        assert group in ('single','multi','long')
        for trial in (0,1):
            for mode in (ARMS if not trial else ARMS[::-1]):
                marker = b.OUT/f'{trial}_{group}_{mode}.done'
                if marker.exists():continue
                try:
                    b.run_one(group,mode,trial)
                    info = b.read_rows(b.OUT/'servers.jsonl')[-1]
                    if mode.endswith('mtp'):
                        assert any("adding speculative implementation 'draft-mtp'" in s for s in info['startup']),info['startup']
                    marker.touch()
                finally:pack()
    print('FINISHED',len(b.read_rows(b.RECORD)),flush=True)
if __name__ == '__main__':
    run(sys.argv[1:] or ['single','multi','long'])
