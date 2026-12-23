import random
import unittest

from l1_portable.policy import Capacity, window
from l1_portable.draft import Lookup


WIDTHS = (2, 4, 7, 15, 31, 63)


class Limits(unittest.TestCase):
    def test_padded_batch(self):
        for rows, expected in [(1, 63), (4, 63), (5, 31), (8, 31), (9, 15), (17, 7)]:
            cap = Capacity(WIDTHS, rows, 256)
            self.assertEqual(cap.fit(63), expected)
        self.assertEqual(Capacity(WIDTHS, 4, 256, other_positions=1).fit(63), 31)
        self.assertEqual(Capacity((2, 4), 2, 10, target_slots=(4, 6)).fit(4), 2)
        self.assertEqual(Capacity((2, 4), 2, 10).fit(4), 4)
        self.assertEqual(Capacity(WIDTHS, 3, 5).fit(4), 0)
        self.assertEqual(Capacity(WIDTHS, 3, 6, anchor=0).fit(4), 2)

    def test_evidence(self):
        def k(g, s, left, grant=63, near=False):
            return window(Capacity(WIDTHS, 1, 256), generated=g, streak=s,
                          source_left=left, grant=grant, nearby=near)
        self.assertEqual(k(7, 5, 100), 0)
        self.assertEqual(k(31, 4, 150), 7)
        self.assertEqual(k(95, 5, 100), 15)
        self.assertEqual(k(96, 3, 48), 31)
        self.assertEqual(k(192, 5, 79), 31)
        self.assertEqual(k(192, 5, 80), 63)
        self.assertEqual(k(300, 5, 80, 62), 31)
        self.assertEqual(k(300, 5, 80, 63, True), 7)
        self.assertEqual(k(300, 5, 2, 1), 0)

    def test_invalid(self):
        for args in [((2, 2), 1, 4), ((7, 3),), ((0,),), ((),), (WIDTHS, 0, 0)]:
            with self.assertRaises(ValueError):
                Capacity(*args)
        with self.assertRaises(ValueError):
            Capacity((1, 3), target_slots=(2, 3))

    def test_capacity_property(self):
        rng = random.Random(151)
        for _ in range(1500):
            rows, pos, fixed = rng.randint(1, 64), rng.randrange(1024), rng.randrange(300)
            widths = tuple(k+1+rng.randrange(5) for k in WIDTHS)
            cap = Capacity(WIDTHS, rows, pos, other_positions=fixed, target_slots=widths)
            g = rng.randrange(90)
            valid = [k for k, slots in zip(WIDTHS, widths) if k <= g and slots*rows+fixed <= pos]
            self.assertEqual(cap.fit(g), max(valid, default=0))


class Draft(unittest.TestCase):
    def test_recovery(self):
        lookup = Lookup(range(200))
        lookup.commit(range(36))
        p = lookup.propose(7)
        self.assertEqual(p.ids, tuple(range(36, 43)))
        lookup.commit([36, 37, 500], 2)
        self.assertFalse(lookup.propose(7).ids)
        lookup.commit([38, 39, 40, 41])
        near = lookup.propose(7)
        self.assertTrue(near.nearby)
        self.assertEqual(near.ids, tuple(range(42, 49)))
        self.assertEqual(lookup.generated, 43)
        lookup.discard()
        self.assertEqual(lookup.propose(4).ids, tuple(range(42, 46)))

    def test_no_recovery_without_evidence(self):
        core = Lookup(range(200))
        core.commit(list(range(36)) + [900, 37, 38, 39, 40])
        self.assertEqual(core.propose(7).ids, ())

    def test_ambiguous(self):
        prompt = [*range(40), *range(100, 110), *range(36, 40), 999, 998, 997, 996]
        core = Lookup(prompt)
        core.commit(range(32))
        p = core.propose(7)
        core.commit([*p.ids[:4], 501], 4)
        core.commit(range(36, 40))
        self.assertFalse(core.propose(7).ids)

    def test_every_rejection(self):
        for i in range(8):
            s = Lookup(range(128))
            s.commit(range(12))
            p = s.propose(7)
            self.assertEqual(len(p.ids), 7)
            s.commit(list(p.ids[:i])+[900], accepted=i)
            self.assertEqual(s.generated, 13+i)
            self.assertEqual(s.propose(7).ids, ())

    def test_commit_guard(self):
        s = Lookup(range(256))
        s.commit(range(16))
        p = s.propose(7)
        with self.assertRaises(RuntimeError):
            s.propose(7)
        for ids, accepted in [([88], 1), ([0], 2), ([], 0), ([0], -1)]:
            with self.assertRaises(ValueError):
                s.commit(ids, accepted)
        self.assertEqual(s.generated, 16)
        s.commit(p.ids, len(p.ids))
        self.assertEqual(s.generated, 23)

    def test_promotion(self):
        core = Lookup(range(600))
        cap = Capacity(WIDTHS, rows=1, positions=64)
        core.commit(range(8))
        sizes = []
        while core.generated < 270:
            p = core.propose(63, cap)
            self.assertTrue(p.ids)
            self.assertEqual(p.source, core.generated)
            sizes.append(len(p.ids))
            core.commit([*p.ids, p.ids[-1]+1], len(p.ids))
        self.assertEqual(set(sizes), {7, 15, 31, 63})

    def test_hash_collision(self):
        a = tuple(range(8))
        from l1_portable.draft import _bucket
        b = (*a[:-1], a[-1] ^ 0x10001)
        self.assertEqual(_bucket(a), _bucket(b))
        core = Lookup([*b, 2001, 2002, 2003, 2004])
        core.commit(a)
        self.assertEqual(core.propose(4).ids, ())


class FastStart(unittest.TestCase):
    cap = Capacity(WIDTHS, 1, 64)

    def test_recovery(self):
        d = Lookup(range(500), fast_start=True)
        d.commit(range(40))
        self.assertEqual(len(d.propose(63, self.cap).ids), 63)
        d.commit([*range(40, 50), 999], accepted=10)
        d.commit(range(50, 54))
        hit = d.propose(63, self.cap)
        self.assertTrue(hit.nearby)
        self.assertEqual(len(hit.ids), 7)
        d.commit(range(54, 62), accepted=7)
        self.assertEqual(len(d.propose(63, self.cap).ids), 31)
        d.commit(range(62, 94), accepted=31)
        self.assertEqual(len(d.propose(63, self.cap).ids), 63)
        d.commit([999], accepted=0)
        d.commit(range(120, 128))
        self.assertEqual(len(d.propose(63, self.cap).ids), 7)

    def test_entry(self):
        for prompt, rows, grant, length in [
                (list(range(100))*2, 1, 63, 7), (range(70), 1, 63, 7),
                (range(100), 1, 63, 63), (range(100), 8, 63, 31),
                (range(100), 1, 13, 7)]:
            d = Lookup(prompt, fast_start=True)
            d.commit(range(8))
            self.assertEqual(len(d.propose(grant, Capacity(WIDTHS, rows, 256)).ids), length)

    def test_mismatched_bonus(self):
        d = Lookup(range(300), fast_start=True)
        d.commit(range(8))
        hit = d.propose(63, self.cap)
        d.commit((*hit.ids, 999), accepted=63)
        d.commit(range(72, 80))
        self.assertEqual(len(d.propose(63, self.cap).ids), 7)
