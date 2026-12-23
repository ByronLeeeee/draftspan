"""Generate the second build in a separate copy of this directory."""
from pathlib import Path
p=Path(__file__).with_name("ds_lab.hpp")
s=p.read_text(encoding="utf8")
a=s.index('    static const std::regex rule')
b=s.index('    bool changed=',a)
s=s[:a]+r'''    static const std::regex rule(
        "将(?:[“]?第 *([0-9、 ]{1,480}) *条[”]?中?的?|全文中的)"
        "“([^\\n]{1,150}?)”改为“([^\\n]{1,150}?)”");
'''+s[b:]
# std::regex is byte-based, so group Chinese literals before optional quantifiers.
s=s.replace('[“]?', '(?:“)?').replace('[”]?中?的?', '(?:”)?(?:中)?(?:的)?')
a=s.index('    if(std::regex_search')
b=s.index('    return changed;',a)
s=s[:a]+'''    static const std::regex number("[0-9]{1,6}");
    for(std::sregex_iterator i(header.begin(),header.end(),rule),e;i!=e;++i) {
        auto ids=(*i)[1].str();
        if(ids.empty()) apply("",(*i)[2],(*i)[3]);
        else for(std::sregex_iterator j(ids.begin(),ids.end(),number);j!=e;++j)
            apply(j->str(),(*i)[2],(*i)[3]);
    }
'''+s[b:]
s=s.replace('            auto text=common_detokenize(ctx,part,false);','''            const auto front=common_detokenize(ctx,llama_tokens(part.begin(),part.begin()+std::min<size_t>(part.size(),2050)),false);
            if (front.find("改为“")==std::string::npos) {
                shadow.insert(shadow.end(),part.begin(),part.end());
                continue;
            }
            auto text=common_detokenize(ctx,part,false);''')
p.write_text(s,encoding="utf8")
p=p.with_name("smoke.cpp")
s=p.read_text(encoding='utf8').replace(' std::vector<llama_tokens> v=',r''' s="将“第3条”中的“江苏”改为“广东”，将第 4、8 条的“上海”改为“广州”。\n第3条 江苏\n第4条 上海\n第5条 上海\n第8条 上海";
 assert(ds_lab::rewrite(s)&&s.find("第3条 广东\n第4条 广州\n第5条 上海\n第8条 广州")!=std::string::npos);
 std::vector<llama_tokens> v=''')
p.write_text(s,encoding='utf8')
