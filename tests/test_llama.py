import unittest
try:
    import numpy as np
except ImportError:
    np = None

from l1_portable.llama import LlamaLookup


@unittest.skipIf(np is None, "optional adapter requires numpy")
class Hook(unittest.TestCase):
    def test_idle_and_abort(self):
        h = LlamaLookup()
        p = list(range(40))
        ids = np.array(p, dtype=np.intc)
        self.assertFalse(h(ids).size)
        with self.assertRaises(KeyboardInterrupt):
            with h.request(p, max_new_tokens=24, context_size=128, n_batch=32):
                raise KeyboardInterrupt()
        self.assertFalse(h(ids).size)
        self.assertIsNone(h._previous)

    def test_request_mismatch(self):
        h = LlamaLookup()
        with h.request(range(16), max_new_tokens=32, context_size=128, n_batch=8) as st:
            with self.assertRaises(RuntimeError):
                with h.request(range(8), max_new_tokens=16, context_size=128, n_batch=32):
                    pass
            self.assertFalse(h(np.array(list(range(1, 18)))).size)
            self.assertTrue(st.bypassed)
            self.assertFalse(h(np.array([*range(16), 4])).size)
        with h.request(range(16), max_new_tokens=32, context_size=128, n_batch=8) as st:
            self.assertFalse(h(np.array([*range(16), 4])).size)
            self.assertFalse(st.bypassed)
            self.assertFalse(h(np.array([*range(16), 4])).size)
            self.assertTrue(st.bypassed)

    def test_grant_and_observation(self):
        for batch, remaining, size in [(4, 12, 2), (32, 14, 4), (1, 30, 0), (8, 17, 7), (32, 10, 0)]:
            h = LlamaLookup(max_k=63)
            src = list(range(64))
            with h.request(src, max_new_tokens=remaining, context_size=128, n_batch=batch) as st:
                for i in range(1, 9):
                    p = h(np.array([*src, *range(i)]))
                self.assertEqual(list(p), list(range(8, 8 + size)))
                h(np.array([*src, *range(8 + size), 999]))
                self.assertEqual(st.accepted_observed, size)
                self.assertFalse(st.bypassed)

    def test_wrong_delta_falls_back(self):
        h = LlamaLookup()
        with h.request(range(64), max_new_tokens=32, context_size=128, n_batch=32) as st:
            for n in range(1, 9):
                h(np.array([*range(64), *range(n)]))
            self.assertFalse(h(np.array([*range(64), *range(8), 999, 1000])).size)
            self.assertTrue(st.bypassed)
            self.assertEqual(st.accepted_observed, 0)
