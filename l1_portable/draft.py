"""A single-request copy proposer. Only the backend owns sampling and KV."""
from __future__ import annotations

from array import array
from dataclasses import dataclass
from operator import index

from .policy import Capacity, window


@dataclass(frozen=True, repr=False)
class Proposal:
    ids: tuple[int, ...] = ()
    source: int = 0
    nearby: bool = False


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
    def __init__(self, prompt_ids, *, radius=64):
        if type(radius) is not int or not 0 <= radius <= 512:
            raise ValueError("radius must be in 0..512")
        self.prompt = _ids(prompt_ids)
        self.radius = radius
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
        if self._age > self.radius:
            self._cursor = None
        self._tail = (self._tail + delta)[-48:]
        self.generated += len(delta)
        self.discard()

    def _full_matches(self):
        if len(self._tail) < 8:
            return
        if self._heads is None:
            # Store offsets only. Hash collisions cannot authorize a draft.
            self._heads = array("I", [0]) * 65536
            self._prev = array("I", [0]) * len(self.prompt)
            for end in range(8, len(self.prompt)):
                bucket = hash(self.prompt[end-8:end]) & 65535
                self._prev[end] = self._heads[bucket]
                self._heads[bucket] = end
        sig = self._tail[-8:]
        end = self._heads[hash(sig) & 65535]
        for _ in range(128):
            if end == 0:
                return
            if self.prompt[end-8:end] == sig:
                yield end
            end = self._prev[end]

    def _best(self, ends, minimum, grant, capacity, nearby):
        best = 0
        winner = Proposal()
        conflict = False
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
            k = window(capacity, generated=self.generated, streak=self._streak if stable else 0,
                       source_left=len(self.prompt)-end, grant=grant, nearby=nearby)
            candidate = Proposal(self.prompt[end:end+k], end, nearby) if k else Proposal()
            if match > best:
                winner, best, conflict = candidate, match, False
            elif winner.ids != candidate.ids:
                conflict = True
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
