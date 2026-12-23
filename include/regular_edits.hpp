#pragma once

#include <algorithm>
#include <cstddef>
#include <initializer_list>
#include <limits>
#include <string_view>

namespace l1_portable {

// Inspect only the already decoded head of the most recent user message.
inline bool regular_edit(std::string_view front) {
    if (front.substr(0, 5) != "user\n") return false;
    front.remove_prefix(5);
    auto cut = front.find('\n');
    if (cut == front.npos || cut > 1024) return false;
    const auto instruction = front.substr(0, cut);
    auto any = [](std::string_view s, std::initializer_list<std::string_view> words) {
        for (auto w : words)
            if (s.find(w) != s.npos) return true;
        return false;
    };
    if (any(instruction, {"改写", "重写", "润色", "自行", "自拟", "自由发挥", "优化措辞", "扩写",
                          "缩写", "解释一下", "不要修改", "不得修改", "不要替换", "无需修改",
                          "禁止修改", "仅将第", "仅修改第"}))
        return false;
    bool intent = false;
    for (auto rest = instruction; !rest.empty();) {
        auto end = std::min(rest.find("。"), rest.find("；"));
        const auto s = rest.substr(0, end);
        if (any(s,
                {"每条",     "每一条",   "每个条", "每个段",   "每段",     "每一段",    "每行",
                 "每一行",   "逐条",     "逐行",   "所有条款", "各条款",   "统一替换",  "批量替换",
                 "全部替换", "全文替换", "一律",   "均改",     "全部改为", "全部修改为"}) &&
            any(s, {"替换",   "改成", "改为", "修改为", "换成", "调整为", "调整成",
                    "改至",   "插入", "增加", "加上",   "添加", "追加",   "加注",
                    "加一个", "补上", "删除", "去掉",   "移除", "加前缀", "加后缀"})) {
            intent = true;
            break;
        }
        if (end == rest.npos) break;
        rest.remove_prefix(end + 3);
    }
    if (!intent) return false;
    // Require at least six comparable rows sharing a nonnumeric UTF-8 fragment.
    auto body = front.substr(cut + 1);
    std::string_view rows[16];
    unsigned n = 0;
    while (n < 16) {
        auto e = body.find('\n');
        if (e == body.npos) break;
        if (e >= 24) rows[n++] = body.substr(0, e);
        body.remove_prefix(e + 1);
    }
    if (n < 6) return false;
    for (unsigned a = 0; a < 3; ++a) {
        auto row = rows[a];
        for (std::size_t j = 0; j + 12 <= std::min<std::size_t>(row.size(), 144); ++j) {
            auto fragment = row.substr(j, 12);
            if ((static_cast<unsigned char>(fragment.front()) & 192) == 128 ||
                fragment.find_first_of("0123456789") != fragment.npos)
                continue;
            unsigned hits = 0;
            for (unsigned i = 0; i < n; ++i)
                if (rows[i].size() * 4 >= row.size() * 3 && rows[i].size() * 3 <= row.size() * 4 &&
                    rows[i].find(fragment) != rows[i].npos)
                    ++hits;
            if (hits >= 6 && hits * 3 >= 2 * n) return true;
        }
    }
    return false;
}

// Construct one instance per sequence. Discard it on cancellation or context shift.
class RegularEdits {
    bool dense;
    double us[4] = {};
    std::size_t last = 0, gap = 0, period = 0;

    static unsigned index(unsigned k) { return k == 7 ? 0 : k == 15 ? 1 : k == 31 ? 2 : 3; }

  public:
    explicit RegularEdits(std::string_view head) : dense(regular_edit(head)) {}
    bool eligible() const { return dense; }

    // Single-lane verified copies only. pos is the output length before this round.
    // used excludes the target replacement or bonus. Supply elapsed host microseconds.
    void observe(std::size_t pos, unsigned k, unsigned used, double elapsed) {
        if (!dense || used > k || (k != 7 && k != 15 && k != 31 && k != 63)) return;
        if (pos > (std::numeric_limits<std::size_t>::max)() - used) return;
        if (elapsed > 0 && elapsed < 100000) {
            auto &v = us[index(k)];
            v = v ? 0.75 * v + 0.25 * std::clamp(elapsed, 0.6 * v, 1.6 * v) : elapsed;
        }
        const auto at = pos + used;
        if (last && (at <= last || at - last > 192)) last = gap = period = 0;
        if (used == k) {
            if (period && at - last > period + 4) last = gap = period = 0;
            return;
        }
        if (last && at - last < 8) return;
        const auto delta = last ? at - last : 0;
        period = gap && delta >= 12 && delta <= 160 && delta + 3 >= gap && gap + 3 >= delta
                     ? (delta + gap + 1) / 2
                     : 0;
        gap = delta;
        last = at;
    }

    // For a sustained single-lane copy. All measured smaller widths must still fit.
    unsigned choose(std::size_t count, unsigned maximum) const {
        if (!period || count <= last || count - last >= period ||
            (maximum != 15 && maximum != 31 && maximum != 63) || !us[index(maximum)])
            return maximum;
        const auto remaining = static_cast<unsigned>(period - (count - last));
        unsigned best = maximum;
        double score = 0;
        for (unsigned k : {7U, 15U, 31U, 63U}) {
            if (k > maximum) break;
            const auto cost = us[index(k)];
            if (!cost) continue;
            const double rate = (1 + std::min(k, remaining)) / cost;
            if (rate > score * 1.02) {
                best = k;
                score = rate;
            }
        }
        return best;
    }

    enum class Action { normal, generate, resume };
    struct Decision {
        Action action = Action::normal;
        std::size_t offset = 0;
        unsigned length = 0;
    };

    // Call after a sustained copy misses. center is the projected source cursor.
    // fallback is the length offered by the host's normal suffix index.
    template <class Source, class Output>
    Decision recover(const Source &src, const Output &out, std::size_t miss, std::size_t center,
                     unsigned grant, unsigned fallback) const {
        const auto count = out.size();
        if (!period || !miss || miss > count || count - miss > 1536 || !center || grant < 7)
            return {};
        const auto age = count - miss;
        const std::size_t radius = age <= 8 ? 96 : 1536;
        const std::size_t minimum = age < 4 ? 3 : age <= 64 ? 4 : 6;
        std::size_t pos = 0, best = minimum - 1;
        bool ambiguous = false;
        if (age >= minimum && src.size() > 7) {
            const auto lo = center > radius + minimum ? center - radius : minimum;
            const auto limit = src.size() - 7;
            const auto hi = center >= limit ? limit : center + std::min(radius, limit - center);
            for (auto i = lo; i <= hi; ++i) {
                if (src[i - 1] != out[count - 1] || src[i - 2] != out[count - 2]) continue;
                std::size_t n = 2;
                while (n < age && n < i && n < 32 && src[i - 1 - n] == out[count - 1 - n])
                    ++n;
                if (n > best) {
                    pos = i;
                    best = n;
                    ambiguous = false;
                } else if (pos && n == best) {
                    ambiguous = true;
                }
            }
        }
        if (pos && !ambiguous) {
            const unsigned width = best >= 4 && grant >= 31 && src.size() - pos >= 31 ? 31 : 7;
            return {Action::resume, pos, choose(count, width)};
        }
        if (age < 8 || fallback <= 5) return {Action::generate, 0, 0};
        return {};
    }
};

} // namespace l1_portable
