#include "regular_edits.hpp"
#include <cassert>
#include <string>
#include <vector>

using Policy = l1_portable::RegularEdits;

int main() {
    std::string rows;
    for (int i = 1; i <= 10; ++i)
        rows += "项目" + std::to_string(i) + "，材料核验后由经办人签字归档。\n";
    Policy dense("user\n每行末尾追加说明。\n" + rows);
    Policy local("user\n仅修改第七行，其余逐字保留。\n" + rows);
    assert(dense.eligible() && !local.eligible());
    assert(!Policy("user\n逐条润色并添加说明。\n" + rows).eligible());
    assert(!Policy("user\n每行末尾追加说明。\n短文本\n").eligible());
    assert(!Policy("system\n每行末尾追加说明。\n" + rows).eligible());
    for (auto *p : {&dense, &local}) {
        p->observe(10, 7, 7, 10);
        p->observe(30, 31, 2, 30);
        p->observe(62, 31, 2, 30);
        assert(p->choose(90, 31) == 31);
        p->observe(94, 31, 2, 30);
    }
    assert(local.choose(122, 31) == 31);
    assert(dense.choose(122, 31) == 7);
    assert(dense.choose(122, 63) == 63); // unmeasured width
    assert(dense.choose(98, 31) == 31);

    using Action = Policy::Action;
    std::vector<int> src(80, 0), out(104, 0);
    for (int j = 0; j < 4; ++j)
        src[6 + j] = out[100 + j] = j + 1;
    auto r = dense.recover(src, out, 96, 10, 31, 0);
    assert(r.action == Action::resume && r.offset == 10 && r.length == 31);
    assert(dense.recover(src, out, 96, 10, 7, 0).length == 7);
    assert(dense.recover(src, out, 96, 10, 6, 0).action == Action::normal);
    assert(local.recover(src, out, 96, 10, 31, 0).action == Action::normal);
    for (int j = 0; j < 4; ++j)
        src[46 + j] = j + 1;
    assert(dense.recover(src, out, 96, 10, 31, 0).action == Action::generate);
    assert(dense.recover(src, out, 96, 10, 31, 12).action == Action::normal);
    dense.observe(104, 63, 63, 40);
    assert(dense.recover(src, out, 96, 10, 31, 0).action == Action::normal);
}
