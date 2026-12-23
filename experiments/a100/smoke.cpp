#include <cassert>
#include <vector>
#include <string>
#include <iostream>
using llama_tokens = std::vector<int>;
struct llama_context {};
using llama_token=int;
int llama_get_model(const llama_context*){return 0;}
int llama_model_get_vocab(int){return 0;}
bool llama_vocab_is_control(int,int){return false;}
std::string common_detokenize(const llama_context*, const llama_tokens &,bool){return {};}
llama_tokens common_tokenize(const llama_context*,const std::string&,bool,bool){return {};}
struct DP{bool drafting; llama_tokens * result;};
using common_speculative_draft_params_vec=std::vector<DP>;
#include "ds_lab.hpp"
#include "l1_lookup.hpp"
int main(){
 std::string s="请将第3条中的“五个工作日”改为“十个工作日”，将第8条中的“合格”改为“未定”。\n第3条 五个工作日\n第8条 合格";
 assert(ds_lab::rewrite(s)&&s.find("第3条 十个工作日\n第8条 未定")!=std::string::npos);
 s="仅将第 1、3 条的“五个工作日”改为“十个工作日”。\n第1条 五个工作日\n第2条 五个工作日\n第3条 五个工作日";
 assert(ds_lab::rewrite(s)&&s.find("第1条 十个工作日\n第2条 五个工作日\n第3条 十个工作日")!=std::string::npos);
 s="将全文中的“甲方”改为“买方”。\n甲方通知甲方";
 assert(ds_lab::rewrite(s)&&s.find("买方通知买方")!=std::string::npos);
 std::vector<llama_tokens> v(8,llama_tokens(63));common_speculative_draft_params_vec dp;
 for(auto &r:v) dp.push_back({true,&r});
 ds_lab::share_budget(dp,8,256);for(auto&r:v)assert(r.size()==31);
 v[0].resize(63);for(int i=1;i<8;++i)v[i].clear();
 ds_lab::share_budget(dp,8,256);assert(v[0].size()==63);
 l1_portable::Lookup l;l.begin(68,true);l.exact_tail=true;
 llama_tokens t;for(int i=0;i<68;++i)t.push_back(i);
 for(int i=0;i<7;++i)t.push_back(i);
 auto hit=l.next(t,7,63,{1,256,0});assert(hit.length==7);
 l.begin(80,true);l.exact_tail=true;t.clear();
 for(int i=0;i<80;++i)t.push_back(i);
 for(int i=0;i<7;++i)t.push_back(i);
 hit=l.next(t,7,60,{1,256,0});assert(hit.length==60);
 ds_lab::Seq a;for(int i=0;i<3;i++)a.stats[2].add(20000,14);
 assert(a.choose(63,1,1024)==7);
 std::cout<<"rules + share + tail + timing OK\n";
}