"""A conservative width controller. K counts draft tokens only."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Capacity:
    # Enumerate only supported draft lengths. A padded slot consumes the
    # same space as a live slot in the rectangular verifier model.
    widths: tuple[int, ...] = (2, 4, 7)
    rows: int = 1
    positions: int = 8
    anchor: int = 1
    other_positions: int = 0
    # Actual padded verifier cost per row. Empty means K + anchor.
    target_slots: tuple[int, ...] = ()

    def __post_init__(self):
        if (not self.widths or tuple(sorted(set(self.widths))) != self.widths
                or any(type(k) is not int or not 1 <= k <= 63 for k in self.widths)):
            raise ValueError("supply increasing supported draft sizes, 1..63")
        if self.target_slots and (len(self.target_slots) != len(self.widths)
                or any(type(w) is not int or w < k + self.anchor
                       for k, w in zip(self.widths, self.target_slots))):
            raise ValueError("declare physical slots for every draft size")
        vals = (self.rows, self.positions, self.anchor, self.other_positions)
        if any(type(x) is not int or x < 0 for x in vals) or self.rows == 0:
            raise ValueError("invalid physical verifier limits")

    def fit(self, limit: int) -> int:
        room = (self.positions - self.other_positions) // self.rows
        for i in range(len(self.widths) - 1, -1, -1):
            k = self.widths[i]
            cost = self.target_slots[i] if self.target_slots else k + self.anchor
            if k <= limit and cost <= room:
                return k
        return 0


def window(capacity: Capacity, *, generated: int, streak: int, source_left: int,
           grant: int, nearby: bool = False) -> int:
    """grant already excludes any reserved bonus, KV and scheduler margins."""
    if min(grant, source_left) <= 0 or generated < 4 or streak < 0:
        return 0
    if nearby:
        limit = 7
    elif generated < 8:
        return 0
    elif generated >= 192 and streak >= 5 and source_left >= 80:
        limit = 63
    elif generated >= 96 and streak >= 3 and source_left >= 48:
        limit = 31
    elif generated >= 32 and streak >= 2:
        limit = 15
    else:
        limit = 7
    return capacity.fit(min(limit, grant, source_left))
