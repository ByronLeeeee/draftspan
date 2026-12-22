#include "l1_lookup.hpp"
#include <cassert>
#include <iostream>
#include <numeric>
#include <vector>

using namespace l1_portable;
using Tokens = std::vector<int>;

static constexpr Width widths[] = {{2, 3}, {4, 5}, {7, 8}, {15, 16}, {31, 32}, {63, 64}};
Tokens source(int n) {
    Tokens a(n);
    std::iota(a.begin(), a.end(), 0);
    return a;
}

int main() {
    for (unsigned rows = 1; rows <= 128; ++rows) {
        for (unsigned grant = 0; grant < 90; ++grant) {
            const Capacity cap{rows, 256, 0};
            const auto k = cap.fit(grant, widths, 6);
            assert(k <= grant && (k == 0 || (k+1)*rows <= 256));
            for (auto w : widths) assert(w.k > grant || w.slots * rows > 256 || w.k <= k);
        }
    }
    const Width padded[] = {{2, 4}, {4, 6}};
    const Capacity two{2, 10, 0};
    assert(two.fit(4, padded, 2) == 2);
    assert((Capacity{4, 256, 1}.fit(63, widths, 6) == 31));
    assert((Capacity{8, 256, 0}.fit(63, widths, 6) == 31));
    assert((Capacity{4, 256, 0}.fit(63, widths, 6) == 63));
    const Capacity cap{1, 64, 0};
    Lookup d;
    auto p = source(600);
    d.begin(p.size());
    unsigned long_count = 0;
    for (int n = 1; n < 450;) {
        const auto hit = d.next(p, n-1, 63, cap);
        p.push_back(n-1);
        if (n < 8) {
            assert(!hit.length);
        } else {
            assert(hit.length && hit.offset == std::size_t(n));
            assert(!hit.nearby && hit.offset + hit.length <= 600);
            if (hit.length == 63) ++long_count;
            for (unsigned i = 0; i < hit.length; ++i) p.push_back(n + int(i));
            d.accept(hit.length);
        }
        n += 1 + int(hit.length);
    }
    assert(long_count >= 2);
    // Each possible rejection point and an inserted token.
    for (int accepted = 0; accepted <= 7; ++accepted) {
        auto a = source(200);
        d.begin(a.size());
        for (int i = 0; i < 35; ++i) a.push_back(i);
        auto hit = d.next(a, 35, 7, cap);
        assert(hit.length == 7 && hit.offset == 36);
        d.accept(accepted);
        for (int i = 35; i < 36 + accepted; ++i) a.push_back(i);
        a.push_back(999);
        for (int i = 0; i < 3; ++i) a.push_back(36 + accepted + i);
        hit = d.next(a, 39 + accepted, 7, cap);
        if (!accepted) assert(!hit.length);
        else assert(hit.length == 7 && hit.nearby && hit.offset == std::size_t(40 + accepted));
        d.end();
        assert(!d.next(a, 99, 7, cap).length);
    }
    auto ambiguous = source(40);
    ambiguous.insert(ambiguous.end(), {55, 56, 57, 58, 59, 60, 61, 36, 37, 38, 39, 82, 83, 84, 85, 86, 87, 88});
    d.begin(ambiguous.size());
    for (int i = 0; i < 31; ++i) ambiguous.push_back(i);
    assert(d.next(ambiguous, 31, 7, cap).length == 7);
    d.accept(4);
    ambiguous.insert(ambiguous.end(), {31, 32, 33, 34, 35, 555, 36, 37, 38});
    assert(!d.next(ambiguous, 39, 7, cap).length);
    auto a = source(80);
    d.begin(a.size());
    for (int i = 0; i < 12; ++i) a.push_back(i);
    assert(d.next(a, 12, 4, cap).length == 4);
    assert(!d.next(a, 12, 4, cap).length); // stale callback
    d.end();
    std::cout << "native policy OK, windows of 63: " << long_count << '\n';
}
