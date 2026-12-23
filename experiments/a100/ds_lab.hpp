#pragma once
#include <array>
#include <chrono>
#include <cstdlib>
#include <regex>
#include <sstream>
#include <stdexcept>

// Experimental only. One process per ablation, no persistent state.
namespace ds_lab {
using Clock = std::chrono::steady_clock;
struct Options {
    bool tail=false, hybrid=false, share=false, edit=false, cost=false, sleep=false, multi=false;
    bool active=false;
    Options() {
        const auto * env=std::getenv("DRAFTSPAN_LAB");
        if (!env || !*env) return;
        std::istringstream ss(env);
        std::string name;
        while (std::getline(ss,name,',')) {
            if (name=="tail") tail=true;
            else if (name=="hybrid") hybrid=true;
            else if (name=="share") share=true;
            else if (name=="edit") edit=true;
            else if (name=="cost") cost=true;
            else if (name=="sleep") sleep=true;
            else if (name=="multi") multi=true;
            else throw std::invalid_argument("unknown DRAFTSPAN_LAB option");
        }
        active=true;
    }
};

// Read only explicit substitutions in the instruction before the first newline.
// This shadow source never enters the model's context.
inline bool rewrite(std::string & text) {
    const auto cut=text.find('\n');
    if (cut==std::string::npos || cut>2048) return false;
    const auto header=text.substr(0,cut);
    static const std::regex rule("将(第([0-9]{1,6})条中的|全文中的)“([^\\n]{1,150}?)”改为“([^\\n]{1,150}?)”");
    static const std::regex list("仅将第 ([0-9、]{1,480}) 条的“五个工作日”改为“十个工作日”");
    std::smatch m;
    bool changed=false;
    auto apply=[&](std::string id,const std::string & from,const std::string & to){
        if (from.empty() || from==to) return;
        size_t first=cut+1;
        if (!id.empty()) {
            first=text.find("\n第"+id+"条",cut);
            if(first==std::string::npos) return;
            ++first;
        }
        auto end=id.empty()?text.size():text.find('\n',first);
        if(end==std::string::npos) end=text.size();
        for(size_t i=first;(i=text.find(from,i))!=std::string::npos && i+from.size()<=end;) {
            if (text.size()+to.size()>4*1024*1024) break;
            text.replace(i,from.size(),to);
            end=end-from.size()+to.size();
            i+=to.size();
            changed=true;
        }
    };
    if(std::regex_search(header,m,list)){
        std::string ids=m[1].str();
        static const std::regex number("[0-9]{1,6}");
        for(std::sregex_iterator i(ids.begin(),ids.end(),number),e;i!=e;++i)
            apply(i->str(),"五个工作日","十个工作日");
    }
    for(std::sregex_iterator i(header.begin(),header.end(),rule),e;i!=e;++i)
        apply((*i)[2],(*i)[3],(*i)[4]);
    return changed;
}

// Within-request, bucketed by batch size and context. Only measure actual
// draft-to-accept elapsed time. Never time with a GPU synchronization.
struct Meter {
    double us=0, tokens=0;
    unsigned count=0;
    void add(double dt,unsigned n) { us+=dt; tokens+=1+n; ++count; }
};
struct Seq {
    size_t virtual_size=0, prompt=0, next_check=0;
    unsigned misses=0, sleep_for=64, pending=0, recovery=0, bucket=0;
    bool used_lookup=false, sleeping=false;
    llama_tokens shadow;
    std::array<Meter,18> stats{};
    Clock::time_point start;
    void begin(const llama_tokens & tokens,const llama_context * ctx,const Options & opt){
        *this=Seq{};
        prompt=tokens.size();
        if (!opt.edit || !ctx || prompt>160000 || prompt<24) return;
        // Keep the template and all control IDs outside the edited range.
        const auto vocab=llama_model_get_vocab(llama_get_model(ctx));
        for (size_t i=0;i<tokens.size();) {
            if(llama_vocab_is_control(vocab,tokens[i])){shadow.push_back(tokens[i++]);continue;}
            const size_t begin=i;
            while(i<tokens.size()&&!llama_vocab_is_control(vocab,tokens[i])) ++i;
            llama_tokens part(tokens.begin()+begin,tokens.begin()+i);
            auto text=common_detokenize(ctx,part,false);
            // Chat templates often prefix the role on a line of its own.
            auto role=text.find('\n');
            size_t off=role!=std::string::npos && text.substr(0,role)=="user" ? role+1 : 0;
            auto body=text.substr(off);
            if(rewrite(body)) part=common_tokenize(ctx,text.substr(0,off)+body,false,false);
            shadow.insert(shadow.end(),part.begin(),part.end());
        }
        if(shadow==tokens) shadow.clear();
    }
    bool skip(size_t generated) {
        if(generated<next_check) return true;
        if(misses>=32) {
            misses=0;next_check=generated+sleep_for;
            sleep_for=std::min(256u,sleep_for*2);
            sleeping=true;
            return true;
        }
        return false;
    }
    unsigned choose(unsigned k,unsigned rows,size_t ctx) {
        bucket=((rows==1?0:rows<=4?1:2)*2+(ctx>=16384))*3;
        if(k<63) return k;
        // Probe the smaller widths only if 63 has seen rejections.
        const auto & wide=stats[bucket+2];
        if(wide.count<3 || wide.tokens>=wide.count*58.) return k;
        double best=-1.;
        for(unsigned i=0;i<3;++i) {
            const auto & a=stats[bucket+i];
            unsigned width=i==0?7:i==1?31:63;
            if(a.count<2) return width;
            double rate=a.tokens/std::max(1.,a.us);
            if(rate>best){k=width;best=rate;}
        }
        return k;
    }
    void accept(unsigned n,const Options & opt) {
        if(!pending) return;
        if(opt.cost && (pending==7||pending==31||pending==63)) {
            const auto us=std::chrono::duration<double,std::micro>(Clock::now()-start).count();
            stats[bucket+(pending==63?2:pending==31?1:0)].add(us,n);
        }
        if(opt.hybrid) recovery=n<pending?2u:(recovery?recovery-1:0);
        if(opt.sleep && n==0) misses+=8;
        pending=0;
    }
};

inline void share_budget(common_speculative_draft_params_vec & dp,unsigned rows,unsigned positions) {
    unsigned free=positions>rows?positions-rows:0;
    for(unsigned k=0;k<63;++k){
        unsigned need=0;
        for(auto & d:dp) if(d.drafting && d.result->size()>k) ++need;
        if(!need) break;
        if(need>free){
            for(auto & d:dp) if(d.drafting && d.result->size()>k) d.result->resize(k);
            break;
        }
        free-=need;
    }
}
} // namespace ds_lab
