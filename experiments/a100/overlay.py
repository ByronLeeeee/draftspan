"""Apply once to a clean 5c9cd370 + DraftSpan b46adaf checkout."""
from pathlib import Path
import shutil,sys,hashlib
root=Path(sys.argv[1])
common=root/'common'
lab=Path(__file__).resolve().parent
def edit(name,fn):
    p=root/name
    s=p.read_text(encoding='utf8')
    if 'DRAFTSPAN_LAB' in s or 'ds_lab::' in s:raise RuntimeError('already patched')
    t=fn(s)
    assert s!=t
    p.write_text(t,encoding='utf8')
def rep(s,old,new):
    assert s.count(old)==1,old
    return s.replace(old,new)
def lookup(s):
    s=rep(s,'    void begin(std::size_t source_tokens', '''    bool exact_tail=false, consensus=false;
    void trim(std::size_t k) { if (pending.length>k) pending.length=uint32_t(k); }
    void begin(std::size_t source_tokens''')
    s=rep(s,'bool exhaustive = false;', 'bool exhaustive = false;\n        uint32_t shared = 0;')
    s=rep(s,'winner = {pos, k, nearby};','winner = {pos, k, nearby};\n                shared=k;')
    s=rep(s,'unique = false;\n                if (k', '''unique = false;
                if (consensus) {
                    shared=std::min(shared,k);
                    uint32_t j=0;
                    while(j<shared && prefix[pos+j]==prefix[winner.offset+j]) ++j;
                    shared=j;
                }
                if (k''')
    s=rep(s,'if (conflict || !winner.length) return {};','''if (consensus && conflict && exhaustive && shared>=2) {
            winner.length=shared;
            conflict=false;
        }
        if (conflict || !winner.length) return {};''')
    return rep(s,'        return next(prefix, last, grant, cap, one_anchor, 6);','''        if (exact_tail) {
            static const auto dense=[](){
                std::array<Width,62> w{};
                for (uint32_t k=2;k<=63;++k) w[k-2]={k,k+1};
                return w;
            }();
            return next(prefix,last,grant,cap,dense.data(),dense.size());
        }
        return next(prefix, last, grant, cap, one_anchor, 6);''').replace('#include <algorithm>','#include <algorithm>\n#include <array>')
def impl(s):
    pos=s.index('struct common_speculative_impl_ngram_simple :')
    head=s[:pos]
    body=s[pos:]
    body=rep(body,'    const bool l1_fast;', '''    const ds_lab::Options opt;
    const llama_context * target;
    std::vector<ds_lab::Seq> lab;
    const bool l1_fast;''')
    body=rep(body,'        , l1_fast(params.l1_fast)','''        , target(params.draft.ctx_tgt)
        , lab(opt.active && params.l1_positions ? n_seq : 0)
        , l1_fast(params.l1_fast)''')
    body=rep(body,'if (l1_positions) lookups[seq_id].begin(prompt.size(), l1_fast);','''if (!l1_positions) return;
        auto & l=lookups[seq_id];
        if(!opt.active){ l.begin(prompt.size(),l1_fast); return; }
        auto & x=lab[seq_id];
        x.begin(prompt,target,opt);
        l.begin(x.shadow.empty()?prompt.size():x.shadow.size(),l1_fast);
        l.exact_tail=opt.tail;
        l.consensus=opt.multi;
        SPC_DBG("LAB begin shadow=%d\\n", int(!x.shadow.empty()));''')
    body=rep(body,'if (l1_positions) lookups[seq_id].end();','''if (l1_positions) lookups[seq_id].end();
        if (!lab.empty()) lab[seq_id]={};''')
    body=rep(body,'            const auto hit = lookups[seq_id].next', '''            if(opt.active){
                auto & x=lab[seq_id];
                auto & l=lookups[seq_id];
                if(dp.prompt->size()<x.prompt) continue;
                size_t gen=dp.prompt->size()-x.prompt+1;
                if(opt.sleep && x.skip(gen)) continue;
                auto cap=l1_portable::Capacity{opt.share?1u:rows,l1_positions,0};
                const uint32_t room=l1_positions/cap.rows;
                uint32_t maxk=std::min(grant,room?room-1:0u);
                if(!maxk) continue;
                if(opt.cost)x.start=ds_lab::Clock::now();
                const llama_tokens * src=dp.prompt;
                if(!x.shadow.empty()){
                    if(!x.virtual_size)x.virtual_size=x.shadow.size();
                    x.shadow.resize(x.virtual_size);
                    x.shadow.insert(x.shadow.end(),dp.prompt->begin()+x.prompt,dp.prompt->end());
                    src=&x.shadow;
                }
                if(opt.hybrid && !x.recovery){
                    *dp.result=common_ngram_simple_draft(config,*src,dp.id_last);
                    if(dp.result->size()>maxk) dp.result->resize(maxk);
                }
                x.used_lookup=dp.result->empty();
                if(x.used_lookup){
                    auto hit=l.next(*src,dp.id_last,maxk,cap);
                    if(hit.length) dp.result->assign(src->begin()+hit.offset,src->begin()+hit.offset+hit.length);
                }
                if(dp.result->empty()){ ++x.misses;continue; }
                if(opt.sleep && x.sleeping && gen>64 && !x.recovery){
                    if(dp.result->size()<15){l.trim(0);++x.misses;continue;}
                }
                x.misses=0;x.sleep_for=64;x.sleeping=false;
                if(opt.cost)dp.result->resize(x.choose(dp.result->size(),rows,dp.prompt->size()));
                continue;
            }
            const auto hit = lookups[seq_id].next''')
    body=rep(body,'        }\n    }\n\n    void accept(llama_seq_id seq_id, uint16_t n_accepted, bool is_other) override {\n        if (l1_positions) lookups', '''        }
        if(!lab.empty()){
            if(opt.share)ds_lab::share_budget(dparams,rows,l1_positions);
            for(size_t i=0;i<dparams.size();++i){
                auto & dp=dparams[i];
                if(!dp.drafting) continue;
                lab[i].pending=dp.result->size();
                lookups[i].trim(lab[i].pending);
                if(lab[i].pending)SPC_DBG("LAB draft k=%u rows=%u lookup=%d\\n",lab[i].pending,rows,int(lab[i].used_lookup));
            }
        }
    }

    void accept(llama_seq_id seq_id, uint16_t n_accepted, bool is_other) override {
        if(!lab.empty()){
            lab[seq_id].accept(is_other?0:n_accepted,opt);
            if(!lab[seq_id].used_lookup)return;
        }
        if (l1_positions) lookups''')
    return head+'#include "ds_lab.hpp"\n'+body
edit('common/l1_lookup.hpp',lookup)
edit('common/speculative.cpp',impl)
edit('tools/server/server-context.cpp',lambda s:rep(s,'                spec.reset(common_speculative_init(params_base.speculative, params_base.n_parallel));','''                if (params_base.speculative.l1_positions && std::getenv("DRAFTSPAN_LAB"))
                    params_base.speculative.draft.ctx_tgt=ctx_tgt;
                spec.reset(common_speculative_init(params_base.speculative, params_base.n_parallel));'''))
shutil.copyfile(lab/'ds_lab.hpp',common/'ds_lab.hpp')
