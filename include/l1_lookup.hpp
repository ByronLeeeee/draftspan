#pragma once

// Independent text-token proposer. The caller owns all source and output IDs.
// One Lookup per sequence. Call begin() on EVERY new request and end() on
// release/cancel. No logits, KV, sampler, model or runtime dependency.
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <vector>

namespace l1_portable {

struct Width {
    std::uint32_t k;
    std::uint32_t slots;   // includes anchors and padding
};

struct Capacity {
    std::uint32_t rows;
    std::uint32_t positions;
    std::uint32_t other_positions;

    std::uint32_t fit(std::uint32_t ceiling, const Width * widths, std::size_t n) const {
        if (!rows || other_positions >= positions || !widths) return 0;
        const auto room = (positions - other_positions) / rows;
        std::uint32_t result = 0;
        for (std::size_t i = 0; i < n; ++i) {
            const auto & w = widths[i];
            if (w.k <= 63 && w.k <= ceiling && w.slots >= w.k && w.slots <= room) {
                result = std::max(result, w.k);
            }
        }
        return result;
    }
};

inline std::uint32_t ceiling(std::size_t generated, unsigned streak, std::size_t left, bool near_hit) {
    if (generated < 4) return 0;
    if (near_hit) return 7;
    if (generated < 8) return 0;
    if (generated >= 192 && streak >= 5 && left >= 80) return 63;
    if (generated >= 96 && streak >= 3 && left >= 48) return 31;
    if (generated >= 32 && streak >= 2) return 15;
    return 7;
}

struct Proposal {
    std::size_t offset;
    std::uint32_t length;
    bool nearby;
};

class Lookup {
    static constexpr std::size_t radius = 64;
    std::size_t source_size = 0;
    std::size_t generated = 0;
    std::size_t confirmed_end = 0;
    std::size_t confirmed_count = 0;
    unsigned streak = 0;
    Proposal pending = {};
    bool continues = false;
    bool fast = false;
    bool recovering = false;
    std::uint32_t last_full = 0;
    std::vector<std::uint32_t> heads, previous;

    template<class Read>
    static std::uint32_t bucket(const Read & at, std::size_t end) {
        std::uint32_t v = 0;
        for (auto i = end - 8; i < end; ++i)
            v = (v * 65599u) ^ static_cast<std::uint32_t>(at(i));
        return (v ^ (v >> 16)) & 65535u;
    }

public:
    void begin(std::size_t source_tokens, bool fast_start = false) {
        end();
        fast = fast_start;
        if (source_tokens <= (std::numeric_limits<std::uint32_t>::max)()) {
            source_size = source_tokens;
        }
    }

    void end() {
        *this = Lookup{};
    }

    // Called after the backend verifies ONE proposal. The count excludes
    // the target replacement or bonus. Pass zero if another drafter won.
    void accept(std::size_t n) {
        if (n && n <= pending.length) {
            confirmed_end = pending.offset + n;
            confirmed_count = generated + n;
            streak = n == pending.length ? (continues ? std::min(streak + 1, 6u) : 1u) : 0u;
        } else {
            streak = 0;
        }
        if (pending.length) {
            last_full = n == pending.length ? pending.length : 0;
            recovering = !last_full;
        }
        pending = {};
    }

    // prefix = immutable prompt then committed output except last.
    // last = most recent target token.  grant = backend's remaining K.
    // A zero-length result is an ordinary miss, never a forced token.
    template<class Tokens, class Token>
    Proposal next(const Tokens & prefix, Token last, std::uint32_t grant, Capacity cap,
                  const Width * widths, std::size_t n_widths) {
        const auto size = prefix.size();
        if (source_size < 8 || size < source_size ||
            (generated && size - source_size + 1 <= generated)) {
            end(); // Context shift, replay or stale request: fail closed.
            return {};
        }
        if (pending.length) accept(0);
        generated = size - source_size + 1;
        if (!cap.fit(grant, widths, n_widths) || generated < 8) return {};
        const auto at = [&](std::size_t i) -> Token { return i == size ? last : prefix[i]; };
        if (confirmed_count > generated) {
            end();
            return {};
        }
        const auto gap = generated - confirmed_count;
        const bool tracking = confirmed_count && gap <= radius;
        const std::size_t cursor = tracking ? confirmed_end + gap : 0;
        const bool aligned = tracking && gap <= 1 && cursor <= source_size &&
                             (!gap || at(cursor-1) == last);
        if (!aligned) {
            if (last_full) recovering = true; // bonus or later token left the source
            last_full = streak = 0;
        }

        std::size_t best = 0;
        bool conflict = false;
        bool unique = false;
        bool exhaustive = false;
        Proposal winner = {};
        auto consider = [&](std::size_t pos, bool nearby) {
            if (pos >= source_size) return;
            const auto limit = std::min(std::min(generated, pos), std::size_t(48));
            std::size_t m = 0;
            while (m < limit && at(pos-m-1) == at(size-m)) ++m;
            if (m < (nearby ? 4u : 8u) || m < best) return;
            const auto left = source_size - pos;
            const bool stable = aligned && cursor == pos;
            auto bound = ceiling(generated, stable ? streak : 0u, left, nearby);
            if (fast) {
                bound = 7;
                if (!nearby && stable && last_full) {
                    bound = last_full >= 31 || streak >= 2 ? 63 : 31;
                }
            }
            const auto k = cap.fit(std::min(grant, std::min(bound, std::uint32_t(left))),
                                   widths, n_widths);
            if (m > best) {
                best = m;
                unique = true;
                conflict = false;
                winner = {pos, k, nearby};
            } else {
                unique = false;
                if (k != winner.length ||
                    !std::equal(prefix.begin() + pos, prefix.begin() + pos + k,
                                prefix.begin() + winner.offset)) conflict = true;
            }
        };
        if (aligned) consider(cursor, false);
        if (!winner.length && tracking && generated >= 32) {
            best = 0;
            const auto lo = cursor > radius ? cursor - radius : std::size_t(4);
            const auto hi = std::min(source_size, cursor + radius + 1);
            for (auto pos = lo; pos < hi; ++pos) consider(pos, true);
        }
        if (!winner.length || conflict) {
            best = 0;
            conflict = false;
            winner = {};
            if (heads.empty()) {
                heads.resize(65536, 0);
                previous.resize(source_size, 0);
                for (std::size_t end_pos = 8; end_pos < source_size; ++end_pos) {
                    auto & head = heads[bucket(at, end_pos)];
                    previous[end_pos] = head;
                    head = static_cast<std::uint32_t>(end_pos);
                }
            }
            auto pos = heads[bucket(at, size + 1)];
            for (int i = 0; i < 128 && pos; ++i) {
                consider(pos, false); // rechecks the exact IDs even on a hash hit
                pos = previous[pos];
            }
            exhaustive = !pos;
        }
        if (conflict || !winner.length) return {};
        // A truncated bucket cannot establish uniqueness. Never widen the
        // first re-entry after a miss, even when it has a unique suffix.
        if (fast && exhaustive && unique && !recovering && !last_full &&
            !winner.nearby && best >= 8 && source_size - winner.offset >= 63) {
            winner.length = cap.fit(std::min(grant, 63u), widths, n_widths);
        }
        continues = aligned && winner.offset == cursor;
        pending = winner;
        return pending;
    }

    template<class Tokens, class Token>
    Proposal next(const Tokens & prefix, Token last, std::uint32_t grant, Capacity cap) {
        static constexpr Width one_anchor[] = {
            {2, 3}, {4, 5}, {7, 8}, {15, 16}, {31, 32}, {63, 64}
        };
        return next(prefix, last, grant, cap, one_anchor, 6);
    }
};

} // namespace l1_portable
