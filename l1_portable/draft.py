"""A single-request copy proposer. Only the backend owns sampling and KV."""
from __future__ import annotations

from array import array
from collections.abc import Sized
from itertools import islice
from dataclasses import dataclass
from operator import index
import sys

from .policy import Capacity, window


@dataclass(frozen=True, repr=False)
class Proposal:
    ids: tuple[int, ...] = ()
    source: int = 0
    nearby: bool = False


_UINT32_MAX = (1 << 32) - 1


def _bucket(tokens):
    # Match the unsigned 32-bit recurrence in include/l1_lookup.hpp.
    v = 0
    for token in tokens:
        v = ((v * 65599) ^ token) & _UINT32_MAX
    return (v ^ (v >> 16)) & 65535


def _buckets(prompt):
    # Model adapters usually load NumPy already. Avoid importing it in the
    # first decoding step or requiring it for standalone use.
    np = sys.modules.get("numpy")
    if (len(prompt) < 4096 or not hasattr(np, "uint32")
            or max(prompt) > _UINT32_MAX):
        return (_bucket(prompt[end-8:end]) for end in range(8, len(prompt)))
    n = len(prompt) - 8
    tokens = np.asarray(prompt, dtype=np.uint32)
    v = tokens[:n].copy()
    for offset in range(1, 8):
        v *= 65599
        v ^= tokens[offset:offset+n]
    v ^= v >> 16
    return array("H", v.astype(np.uint16).tobytes())


def _ids(values):
    ids = tuple(index(i) for i in values)
    if any(i < 0 for i in ids):
        raise ValueError("text token IDs must be non-negative")
    return ids


class Lookup:
    """Construct once for each request. commit() always receives real tokens.

    For each nonempty propose(), supply accepted for the leading verified
    tokens on the next commit(). Cancel or abandon a draft with discard().
    No output is appended or cached by propose().
    """
    def __init__(self, prompt_ids, *, radius=64, fast_start=False):
        if type(radius) is not int or not 0 <= radius <= 512:
            raise ValueError("radius must be in 0..512")
        if isinstance(prompt_ids, Sized) and len(prompt_ids) > _UINT32_MAX:
            raise ValueError("prompt length exceeds uint32 offsets")
        self.prompt = _ids(islice(prompt_ids, _UINT32_MAX + 1))
        if len(self.prompt) > _UINT32_MAX:
            raise ValueError("prompt length exceeds uint32 offsets")
        self.radius = radius
        self.fast_start = fast_start
        self._exhaustive = False
        self._last_full = 0
        self._recovering = False
        self._heads = None
        self._prev = None
        self._tail = ()
        self.generated = 0
        self._streak = 0
        self._cursor = None
        self._age = 0
        self._pending = None

    def discard(self):
        self._pending = None

    def commit(self, ids, accepted=0):
        delta = _ids(ids)
        p = self._pending
        if type(accepted) is not int or not 0 <= accepted <= min(
                len(delta), len(p.ids) if p else 0):
            raise ValueError("invalid accepted length")
        if accepted and p.ids[:accepted] != delta[:accepted]:
            raise ValueError("verified prefix differs from the proposal")
        if not delta:
            raise ValueError("provide committed tokens, or discard the proposal")
        if accepted:
            continuation = (self._cursor == p.source and self._age == 0)
            self._cursor = p.source + len(delta)
            self._age = len(delta) - accepted
            # A target bonus may legitimately be the next source token.
            if self.prompt[p.source:self._cursor] == delta:
                self._age = 0
            complete = accepted == len(p.ids) and not self._age
            self._streak = (self._streak + 1 if continuation else 1) if complete else 0
        else:
            self._streak = 0
            if self._cursor is not None:
                self._cursor += len(delta)
                self._age += len(delta)
        if p is not None:
            self._last_full = accepted if accepted == len(p.ids) and not self._age else 0
            self._recovering = not self._last_full
        elif self._age:
            self._last_full = 0
            self._recovering = True
            self._streak = 0
        if self._age > self.radius:
            self._cursor = None
        self._tail = (self._tail + delta)[-48:]
        self.generated += len(delta)
        self.discard()

    def prepare_index(self):
        """Optionally build the index during setup, before the first proposal."""
        if self._heads is not None:
            return
        heads = array("I", [0]) * 65536
        prev = array("I", [0]) * len(self.prompt)
        for end, bucket in enumerate(_buckets(self.prompt), 8):
            prev[end] = heads[bucket]
            heads[bucket] = end
        self._prev, self._heads = prev, heads

    def _full_matches(self):
        if len(self._tail) < 8:
            return
        self.prepare_index()
        self._exhaustive = False
        sig = self._tail[-8:]
        end = self._heads[_bucket(sig)]
        for _ in range(128):
            if end == 0:
                self._exhaustive = True
                return
            if self.prompt[end-8:end] == sig:
                yield end
            end = self._prev[end]
        self._exhaustive = not end

    def _best(self, ends, minimum, grant, capacity, nearby):
        best = 0
        winner = Proposal()
        conflict = False
        unique = False
        for end in ends:
            if (end < minimum or end >= len(self.prompt) or
                    self.prompt[end-minimum:end] != self._tail[-minimum:]):
                continue
            match = minimum
            while (match < min(end, len(self._tail)) and
                   self.prompt[end-match-1] == self._tail[-match-1]):
                match += 1
            if match < best:
                continue
            stable = self._cursor == end and self._age == 0
            if self.fast_start:
                bound = 7
                if stable and not nearby and self._last_full:
                    bound = 63 if self._last_full >= 31 or self._streak >= 2 else 31
                k = capacity.fit(min(bound, grant, len(self.prompt)-end))
            else:
                k = window(capacity, generated=self.generated, streak=self._streak if stable else 0,
                           source_left=len(self.prompt)-end, grant=grant, nearby=nearby)
            candidate = Proposal(self.prompt[end:end+k], end, nearby) if k else Proposal()
            if match > best:
                winner, best, conflict = candidate, match, False
                unique = True
            else:
                unique = False
                if winner.ids != candidate.ids:
                    conflict = True
        if (self.fast_start and not nearby and unique and winner.ids
                and not self._recovering and not self._last_full and self._exhaustive
                and len(self.prompt) - winner.source >= 63):
            k = capacity.fit(min(63, grant))
            winner = Proposal(self.prompt[winner.source:winner.source+k], winner.source)
        return Proposal() if conflict else winner

    def propose(self, grant: int, capacity=Capacity()) -> Proposal:
        if self._pending is not None:
            raise RuntimeError("resolve the previous proposal first")
        if type(grant) is not int or grant < 0:
            raise ValueError("invalid grant")
        if not capacity.fit(grant) or self.generated < 8:
            return Proposal()
        cur = self._cursor
        choice = Proposal()
        if cur is not None and self._age == 0:
            choice = self._best((cur,), 8, grant, capacity, False)
        if not choice.ids and cur is not None and self.radius and self.generated >= 32:
            start = max(4, cur - self.radius)
            stop = min(len(self.prompt), cur + self.radius + 1)
            choice = self._best(range(start, stop), 4, grant, capacity, True)
        if not choice.ids:
            choice = self._best(self._full_matches(), 8, grant, capacity, False)
        self._pending = choice if choice.ids else None
        return choice
