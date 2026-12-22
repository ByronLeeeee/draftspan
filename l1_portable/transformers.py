"""Optional CPU example. Private HF hook pinned to transformers 4.46.3."""
from contextvars import ContextVar

from .draft import Lookup
from .llama import Stats
from .policy import Capacity


_ACTIVE = ContextVar("l1_active_generator", default=None)


class Candidates:
    def __init__(self, ids, max_new, max_k, eos):
        self.core = Lookup(ids)
        self.limit = len(ids) + max_new
        self.length = len(ids)
        self.cap = Capacity(tuple(k for k in (2, 4, 7, 15, 31, 63) if k <= max_k),
                            positions=max_k + 1)
        self.end = set(eos)
        self.stats = Stats()
        self.waiting = False

    def get_candidates(self, input_ids):
        import torch
        if self.waiting or tuple(input_ids.shape) != (1, self.length):
            raise RuntimeError("unexpected request shape or callback order")
        self.waiting = True
        self.stats.callbacks += 1
        p = self.core.propose(max(0, self.limit - self.length - 1), self.cap)
        if not p.ids or any(i in self.end for i in p.ids):
            self.core.discard()
            return input_ids, None
        k = len(p.ids)
        self.stats.drafts += 1
        self.stats.proposed += k
        self.stats.nearby += int(p.nearby)
        self.stats.histogram[k] = self.stats.histogram.get(k, 0) + 1
        # No draft logits. The original framework still selects each token.
        return torch.cat((input_ids, input_ids.new_tensor([p.ids])), dim=1), None

    def update_candidate_strategy(self, input_ids, scores, num_matches):
        delta = input_ids[0, self.length:].tolist()
        accepted = int(num_matches)
        if not self.waiting or len(delta) != accepted + 1:
            raise RuntimeError("unsupported verifier contract")
        self.core.commit(delta, accepted)
        self.stats.accepted_observed += accepted
        self.length += len(delta)
        self.waiting = False


class L1GenerationMixin:
    """Add before a standard HF decoder class in the method resolution order.

    Use the ordinary generate() for all untested configurations. This mixin
    leaves ordinary generation untouched and holds no permanent token state.
    """
    def _get_candidate_generator(self, *args, **kwargs):
        ctx = _ACTIVE.get()
        if ctx is not None and ctx[0] is self:
            return ctx[1]
        return super()._get_candidate_generator(*args, **kwargs)

    def generate_l1(self, input_ids, *, max_new_tokens, max_k=7):
        import torch
        import transformers
        if transformers.__version__ != "4.46.3":
            raise RuntimeError("private candidate hook tested only on transformers==4.46.3")
        if (self.training or self.config.is_encoder_decoder or self.device.type != "cpu"
                or input_ids.device.type != "cpu" or input_ids.dtype != torch.long
                or input_ids.ndim != 2 or input_ids.shape[0] != 1 or input_ids.shape[1] == 0):
            raise ValueError("single unpadded text sequence, decoder-only model, CPU eval required")
        if (type(max_new_tokens) is not int or max_new_tokens < 1
                or type(max_k) is not int or max_k not in (2, 4, 7, 15, 31, 63)):
            raise ValueError("provide valid output and draft limits")
        if input_ids.shape[1] + max_new_tokens > getattr(self.config, "max_position_embeddings", 0):
            raise ValueError("must fit the model context")
        if _ACTIVE.get() is not None:
            raise RuntimeError("nested requests are unsupported")
        eos = self.generation_config.eos_token_id
        ends = [] if eos is None else ([eos] if isinstance(eos, int) else list(eos))
        pad = self.generation_config.pad_token_id
        generator = Candidates(input_ids[0].tolist(), max_new_tokens, max_k, ends)
        cfg = transformers.GenerationConfig(
            max_new_tokens=max_new_tokens, prompt_lookup_num_tokens=max_k,
            eos_token_id=eos, pad_token_id=pad if pad is not None else (ends or [None])[0],
            do_sample=False, num_beams=1, num_return_sequences=1, use_cache=True)
        token = _ACTIVE.set((self, generator))
        try:
            result = self.generate(input_ids=input_ids, attention_mask=torch.ones_like(input_ids),
                                   generation_config=cfg)
            if not generator.stats.callbacks or generator.waiting:
                raise RuntimeError("candidate callback did not complete")
            return result, generator.stats
        finally:
            _ACTIVE.reset(token)
