"""Card representation, display and five-of-seven hand comparison."""

from collections import Counter

FACES = "23456789TJQKA"
PACK = [r + s for s in "shdc" for r in FACES]
SEATS = ["SB", "BB", "UTG", "HJ", "CO", "BTN"]
NAMES = ["老李", "阿强", "老王", "阿杰", "小陈", "你"]


def cards(cs):
    return " ".join(c[0].replace("T", "10") + "♠♥♦♣"["shdc".index(c[1])] for c in cs)


def rank(cs):
    v = sorted([FACES.index(c[0]) + 2 for c in cs], reverse=True)
    cnt = Counter(v)

    def straight(rs):
        s = set(rs)
        if 14 in s:
            s.add(1)
        return next(
            (r for r in range(14, 4, -1) if all(r - j in s for j in range(5))), 0
        )

    flush = []
    for suit, n in Counter(c[1] for c in cs).items():
        if n >= 5:
            flush = sorted(
                [FACES.index(c[0]) + 2 for c in cs if c[1] == suit], reverse=True
            )
            x = straight(flush)
            if x:
                return (8, x)
    four = [r for r in cnt if cnt[r] == 4]
    if four:
        return (7, four[0], max(r for r in v if r != four[0]))
    trips = [r for r in cnt if cnt[r] >= 3]
    pairs = [r for r in cnt if cnt[r] >= 2]
    if trips and len(pairs) >= 2:
        return (6, trips[0], max(r for r in pairs if r != trips[0]))
    if flush:
        return (5, *flush[:5])
    x = straight(v)
    if x:
        return (4, x)
    if trips:
        return (3, trips[0], *[r for r in v if r != trips[0]][:2])
    if len(pairs) >= 2:
        return (2, *pairs[:2], max(r for r in v if r not in pairs[:2]))
    if pairs:
        return (1, pairs[0], *[r for r in v if r != pairs[0]][:3])
    return (0, *v[:5])
