"""Greedy, single-sequence adapter for llama-cpp-python's draft_model hook."""
from contextlib import contextmanager
from dataclasses import dataclass, field

from .draft import Lookup
from .policy import Capacity


@dataclass
class Stats:
    callbacks: int = 0
    drafts: int = 0
    proposed: int = 0
    accepted_observed: int = 0
    nearby: int = 0
    bypassed: bool = False
    histogram: dict[int, int] = field(default_factory=dict)


class LlamaLookup:
    """One instance per Llama object, one active request; never shares drafts."""
    def __init__(self, *, max_k=7, radius=64):
        if type(max_k) is not int or max_k not in (2, 4, 7, 15, 31, 63):
            raise ValueError("max_k must be 2, 4, 7, 15, 31 or 63")
        self._widths = tuple(k for k in (2, 4, 7, 15, 31, 63) if k <= max_k)
        self._radius = radius
        self._state = None

    @contextmanager
    def request(self, prompt_ids, *, max_new_tokens, context_size, n_batch):
        import numpy as np
        if self._state is not None:
            raise RuntimeError("one request per model instance")
        if any(type(i) is not int or i <= 0 for i in (max_new_tokens, context_size, n_batch)):
            raise ValueError("supply positive integer model and output limits")
        core = Lookup(prompt_ids, radius=self._radius)
        if not core.prompt or len(core.prompt) + max_new_tokens > context_size:
            raise ValueError("prompt and output budget must fit the context")
        if max(core.prompt) > 2**31 - 1:
            raise ValueError("expected llama token IDs")
        stats = Stats()
        self._previous = np.array(core.prompt, dtype=np.intc)
        self._planned = ()
        self._cap = Capacity(self._widths, positions=n_batch)
        self._max_tokens = max_new_tokens
        self._state = core, stats
        try:
            yield stats
        finally:
            self._state = self._previous = self._planned = None

    def __call__(self, input_ids, **_):
        import numpy as np
        empty = np.empty(0, dtype=np.intc)
        if self._state is None:
            return empty
        core, stats = self._state
        if stats.bypassed:
            return empty
        stats.callbacks += 1
        last = len(self._previous)
        # This hook follows verification. Between two calls llama.cpp
        # emits the accepted prefix and one replacement or bonus token.
        accepted = len(input_ids) - last - 1
        if (accepted < 0 or accepted > len(self._planned)
                or not np.array_equal(input_ids[:last], self._previous)
                or tuple(input_ids[last:-1]) != self._planned[:accepted]):
            stats.bypassed = True
            core.discard()
            return empty
        core.commit(input_ids[last:], accepted)
        stats.accepted_observed += accepted
        self._previous = np.array(input_ids, dtype=np.intc, copy=True)
        grant = max(0, self._max_tokens - core.generated - 1)
        p = core.propose(grant, self._cap)
        self._planned = p.ids
        if p.ids:
            k = len(p.ids)
            stats.proposed += k
            stats.drafts += 1
            stats.nearby += int(p.nearby)
            stats.histogram[k] = stats.histogram.get(k, 0) + 1
            return np.array(p.ids, dtype=np.intc)
        return empty
