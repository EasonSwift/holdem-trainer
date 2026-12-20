"""Decision model. Receives only the actor's cards and public information."""

from collections import Counter
from functools import lru_cache
from itertools import combinations
from random import Random
from typing import NamedTuple
from table import PACK, FACES, rank


class Event(NamedTuple):
    street: int
    who: int
    action: str
    size: float  # fraction of pot, raises measured after matching
    total: int  # street contribution
    players: int
    raises: int  # bets/raises before this action on this street


class Profile(NamedTuple):
    width: float
    aggression: float
    chase: float
    bluff: float
    trap: float
    awareness: float


STYLE = {
    "老李": Profile(-1.4, 0.41, -0.045, 0.035, 0.15, 0.52),
    "老王": Profile(-0.45, 0.84, -0.015, 0.17, 0.13, 0.94),
    "阿强": Profile(0.0, 0.63, 0.0, 0.11, 0.17, 0.70),
    "阿杰": Profile(1.15, 0.96, 0.028, 0.34, 0.10, 0.80),
    "小陈": Profile(1.8, 0.24, 0.095, 0.045, 0.12, 0.27),
}
CLASSES = [
    "AA KK",
    "QQ AKs AKo JJ",
    "TT AQs AQo AJs KQs",
    "99 88 ATs KJs QJs AJo KQo JTs",
    "77 66 A9s A8s A5s A4s KTs QTs T9s 98s KJo QJo ATo",
    "55 44 33 22 A7s A6s A3s A2s K9s Q9s J9s T8s 87s 76s 65s KTo QTo JTo A9o",
    "K8s K7s K6s K5s Q8s J8s 97s 86s 75s 54s A8o A7o A6o A5o K9o T9o 98o",
    "K4s K3s K2s Q7s Q6s Q5s J7s T7s 96s 85s 64s 53s 43s A4o A3o A2o Q9o J9o 87o 76o",
]
TIERS = {name: i for i, row in enumerate(CLASSES) for name in row.split()}
VALUE = {c: FACES.index(c[0]) + 2 for c in PACK}


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(x, hi))


@lru_cache(maxsize=2704)
def pre(h):
    x, y = sorted(h, key=VALUE.get, reverse=True)
    tag = x[0] + y[0] + ("" if x[0] == y[0] else "s" if x[1] == y[1] else "o")
    return TIERS.get(tag, 8 if tag.endswith("s") or VALUE[y] >= 7 else 9), tag


def image(stats):
    # Shrink observations towards a neutral prior. No folded cards are recorded.
    n, v, r, ag, op, shown, thin = stats
    return (
        (v - 0.27 * n) / (n + 42) * 5,
        (r - 0.18 * n) / (n + 42) * 7,
        clamp(
            (ag - 0.38 * op) / (op + 35) * 1.5 + (thin - 0.22 * shown) / (shown + 16),
            -0.25,
            0.25,
        ),
    )


def preflop(h, p, public, hist, stats, names, rng):
    due, pot, top, put, stack, minimum, can, live, i = public
    tier, tag = pre(h)
    raises = [e for e in hist if e.action == "raise"]
    callers = sum(e.action == "call" and e.total == top for e in hist)
    seat = [0.55, 0, -0.65, -0.2, 0.65, 1.45][i]
    late = bool(raises and raises[-1].who >= 4)
    read = (
        image(stats)[1] * p.awareness if raises and names[raises[-1].who] == "你" else 0
    )
    adj = p.width + rng.uniform(-0.63, 0.63)

    def bump(x):
        if not can:
            return ("call" if due else "check"), 0
        t = max(top + minimum, round(x))
        if t >= 0.62 * (put + stack):
            t = put + stack
        return "raise", min(t, put + stack)

    if not raises:
        if due and tier > 4.95 + seat + adj + 0.18 * callers and tier > 1:
            return "fold", 0
        if stack + put <= 18 and tier <= 4.7 + adj * 0.55 + seat * 0.5:
            return bump(stack + put)
        freq = clamp(
            0.26 + p.aggression + 0.1 * (3 - tier) - 0.09 * callers, 0.08, 0.98
        )
        if not due and tier >= 4:
            freq *= 0.30
        if tier <= 1 or rng.random() < freq:
            return bump(
                rng.choice([5, 6, 6]) + 2 * callers + (2 if i < 2 and callers else 0)
            )
        return ("call" if due else "check"), 0
    size = top / 2
    short = top <= 18 and stack + put <= 24
    squeeze = callers > 0 and len(raises) == 1
    if len(raises) == 1:
        limit = 3.35 + adj + (0.55 if late else 0) + 0.38 * seat + read
        limit += 1.95 if i == 1 else -0.36 if i == 0 else 0
        limit += clamp((3 - size) * 0.8, -2.5, 0.85)
        if callers and size <= 4 and (tag.endswith("s") or tier == 5 and len(tag) == 2):
            limit += 0.63
    else:
        discount = clamp((0.24 - due / (pot + due)) * 8, -1.4, 1.4)
        limit = (
            (2.4 if len(raises) == 2 else 0.85)
            + adj * 0.67
            + discount
            + 0.36 * seat
            + read
        )
        if not put or put <= 2:
            limit -= 0.85
        if top >= 40 and due >= 0.4 * stack:
            limit -= 0.5
    if short:
        limit = max(1.3, limit - 0.3)
    if tier > limit and tier > 0 and not (tier == 1 and len(raises) <= 2):
        return "fold", 0
    premium = tier == 0 or (tier == 1 and len(raises) < 3)
    light = tag in ("A5s", "A4s", "A3s", "KTs") and late and not callers
    prob = (
        0.95
        if tier == 0
        else p.aggression + 0.12
        if premium
        else p.aggression * 0.65
        if tier == 2 and len(raises) == 1
        else p.bluff * 0.84
        if light
        else 0.07 * p.aggression
        if len(raises) == 1 and tier < 5
        else 0
    )
    if can and (short or rng.random() < prob):
        multiple = (
            (3.9 if i < 2 else 3.1) if len(raises) == 1 else (2.55 if i < 2 else 2.25)
        )
        return bump(top * (multiple + (callers if squeeze else 0)))
    return "call", 0


@lru_cache(maxsize=30000)
def features(h, board):
    """Relative made hand, live draw potential, and high flush blockers."""
    vals = [VALUE[c] for c in h]
    bv = [VALUE[c] for c in board]
    high = max(bv)
    groups = Counter(bv)
    made = rank(h + board)
    cat = made[0]
    sharing = len(board) == 5 and made == rank(board)
    hits = [v for v in vals if v in groups]
    pair = vals[0] == vals[1]
    if sharing:
        level = 0
    elif cat >= 6:
        level = 9
    elif cat == 5:
        level = 8
    elif cat == 4:
        level = 7
    elif cat == 3 and any(groups[v] == 3 for v in groups):
        level = 0
    elif cat == 3:
        level = 6
    elif len(set(hits)) >= 2:
        level = 5
    elif pair or hits:
        v = vals[0] if pair else max(hits)
        if v > high:
            level = 4
        elif v == high:
            level = 4 if max(x for x in vals if x != v) >= 12 else 3
        else:
            level = 2 if len(set(x for x in bv if x > v)) == 1 else 1
    else:
        level = 0
    suits = Counter(c[1] for c in h + board)
    bs = Counter(c[1] for c in board)
    block = any(c[0] in "AK" and bs[c[1]] >= 3 for c in h)
    outs = set()
    if len(board) < 5 and level < 7:
        for suit, n in suits.items():
            if n == 4 and bs[suit] < 4:
                outs.update(c for c in PACK if c[1] == suit and c not in h + board)
        ranks = set(vals + bv)
        for end in range(5, 15):
            seq = set(range(end - 4, end + 1)) if end > 5 else {14, 2, 3, 4, 5}
            missing = seq - ranks
            if len(missing) == 1 and seq.intersection(set(vals) - set(bv)):
                outs.update(c for c in PACK if VALUE[c] in missing)
    return level, len(outs), block


def likelihood(hand, ev, board, width, heat):
    """Likelihood factors for observed actions. No future board card is used."""
    a = ev.action
    if not ev.street:
        tier, tag = pre(hand)
        pos = [0.3, 1.4, -0.55, -0.2, 0.65, 1.1][ev.who]
        if a == "check":
            return 0.19 if tier <= 2 else 0.93
        if a == "raise":
            bound = (
                [4.25, 1.72, 0.88, 0.4][min(3, ev.raises)] + width * 0.65 + pos * 0.42
            )
            if ev.total > 24 and ev.raises == 0:
                bound -= 1.35
            return clamp(0.88 + 0.29 * (bound - tier), 0.012, 0.98)
        if ev.total <= 2:
            return (
                0.10
                if tier <= 1
                else clamp(0.64 + 0.28 * (5 + width + pos - tier), 0.025, 0.90)
            )
        bound = (
            (4.15 if ev.raises <= 1 else 2.12 if ev.raises == 2 else 0.9)
            + width * 0.7
            + pos * 0.55
        )
        return (
            0.16
            if tier == 0
            else 0.52
            if tier == 1
            else clamp(
                0.63 + 0.285 * (bound - tier) - 0.4 * max(ev.size - 0.55, 0),
                0.008,
                0.92,
            )
        )
    lv, outs, block = features(hand, board[: ev.street + 2])
    draw = min(1, outs / 9)
    if a == "check":
        return 0.85 if lv < 2 else 0.65 if lv <= 3 else 0.46 if lv <= 5 else 0.34
    big = clamp(ev.size, 0.12, 1.8)
    if a == "call":
        call = (0.035, 0.26, 0.49, 0.75, 0.86, 0.87, 0.78, 0.72, 0.66, 0.44)[lv]
        call += (
            0.48 * draw + 0.052 * width - 0.30 * (big - 0.35) - 0.11 * (ev.raises >= 2)
        )
        if lv == 0 and not outs:
            call = min(call, 0.062)
        return clamp(call, 0.009, 0.97)
    aggression = (0.04, 0.06, 0.14, 0.34, 0.60, 0.84, 0.92, 0.96, 0.97, 0.98)[lv]
    if ev.players >= 3 and lv < 4:
        aggression *= 0.63
    if a == "raise" and lv < 5:
        aggression *= 0.23 if lv < 4 else 0.45
    aggression += draw * (0.18 if a == "raise" else 0.26)
    if lv < 5:
        aggression *= clamp(1.28 - 0.6 * big, 0.21, 1.1) * (1 + heat)
        if block and lv <= 1:
            aggression *= 1.45
    return clamp(aggression, 0.005, 0.99)


def pool_for(hole, board, who, hist, names, stats, p):
    from itertools import accumulate

    unseen = [c for c in PACK if c not in hole + board]
    rng_hands = list(combinations(unseen, 2))
    events = [e for e in hist if e.who == who]
    if names[who] == "你":
        wide, raising, heat = image(stats)
        width = (
            raising
            if any(e.street == 0 and e.action == "raise" for e in events)
            else wide
        ) * p.awareness
        heat *= p.awareness
    else:
        profile = STYLE[names[who]]
        width = profile.width
        heat = profile.bluff - 0.13
    weights = []
    for hand in rng_hands:
        w = 1.0
        for ev in events:
            w *= likelihood(hand, ev, board, width, heat)
        weights.append(w)
    return rng_hands, list(accumulate(weights))


def estimate(hole, board, opponents, hist, names, stats, p, rng):
    """Sample non-overlapping hole cards. Compare showdown and called equity separately."""
    pools = [pool_for(hole, board, j, hist, names, stats, p) for j in opponents]
    candidates = [c for c in PACK if c not in hole + board]
    n = 380 if len(board) == 5 else 280
    equity = called = continues = 0.0
    for _ in range(n):
        others = []
        taken = set()
        for pool, cumulative in pools:
            while True:
                h = rng.choices(pool, cum_weights=cumulative, k=1)[0]
                if taken.isdisjoint(h):
                    break
            others.append(h)
            taken.update(h)
        future = board + tuple(
            rng.sample([c for c in candidates if c not in taken], 5 - len(board))
        )
        mine = rank(hole + future)
        scores = [rank(h + future) for h in others]
        if mine >= max(scores):
            equity += 1 / (1 + scores.count(mine))
        callers = []
        for j, h, score in zip(opponents, others, scores):
            lv, outs, _ = features(h, board)
            width = image(stats)[0] if names[j] == "你" else STYLE[names[j]].width
            chance = (0.028, 0.17, 0.34, 0.65, 0.79, 0.90, 0.96, 0.97, 0.99, 1.0)[lv]
            if rng.random() < clamp(chance + 0.052 * width + 0.38 * min(1, outs / 9)):
                callers.append(score)
        if callers:
            continues += 1
            if mine >= max(callers):
                called += 1 / (1 + callers.count(mine))
    return equity / n, called / max(1, continues), 1 - continues / n


def decide(
    hole, board, names, stats, hist, public, active, stacks, puts, token, trace=None
):
    # Do not pass the actual deck, opponent cards, or later streets to this function.
    hole, board = tuple(hole), tuple(board)
    due, pot, top, put, stack, minimum, can, live, i = public
    p = STYLE[names[i]]
    rng = Random(token)
    if not board:
        return preflop(hole, p, public, hist, stats, names, rng)
    opp = [j for j in active if j != i]
    street = len(board) - 2
    river = street == 3
    level, outs, block = features(hole, board)
    equity, value, folds = estimate(
        hole, board, opp, hist, names, stats, p, Random(token + "est")
    )
    multi = len(opp) > 1
    leads = [e for e in hist if e.action in ("bet", "raise")]
    prior = next((e for e in reversed(leads) if e.street < street), None)
    aggressor = prior is not None and prior.who == i
    out = any(j > i and stacks[j] for j in opp)
    leading = (
        not due
        and prior
        and prior.who in opp
        and prior.who > i
        and stacks[prior.who] > 0
    )
    challenge = any(e.street > 0 and e.action == "raise" and e.who in opp for e in hist)
    facing_raise = bool(due and leads and leads[-1].action == "raise")
    overcall = bool(due and hist[-1].action == "call" and hist[-1].street == street)
    opponent_allin = any(stacks[j] == 0 for j in opp)
    effective = min(put + stack, max(puts[j] + stacks[j] for j in opp))
    cost = min(due, stack)
    eligible = pot - sum(max(0, n - put - cost) for n in puts) if due else pot
    price = cost / (eligible + cost)
    pressure = due / max(1, pot - due)
    high = Counter(c[1] for c in board)
    ranks = set(VALUE[c] for c in board)
    wet = max(high.values()) >= 2 or any(
        len(ranks & set(range(k, k + 5))) >= 3 for k in range(2, 11)
    )
    danger = max(high.values()) >= 3 or any(
        len(ranks & set(range(k, k + 5))) >= 4 for k in range(2, 11)
    )
    jam = stack <= due or not can
    heat = image(stats)[2] * p.awareness if "你" in [names[j] for j in opp] else 0
    if trace is not None:
        trace.update(
            equity=equity,
            when_called=value,
            fold_estimate=folds,
            price=price,
            level=level,
            draw=outs,
        )

    def wager(fraction):
        target = top + max(minimum, round((pot + due) * fraction))
        if target - top > 0.78 * (effective - top):
            target = effective
        target = min(put + stack, max(top + minimum, target))
        return ("raise" if top else "bet"), target

    # A private, seeded tolerance models small errors, not a new coin flip on every street.
    read = clamp(equity + heat * 0.16 + rng.uniform(-0.025, 0.025))
    if due:
        margin = (
            (0.025 if not river and not jam else 0)
            + 0.025 * multi
            + 0.035 * facing_raise
        )
        margin += (
            0.06 * overcall + 0.04 * (pressure > 0.72) + 0.03 * (out and not river)
        )
        if outs >= 8 and not river:
            margin -= 0.045 if not jam else 0.012
        if river and level <= 2:
            margin += 0.065
        if level == 0 and outs < 4:
            margin += 0.09
        if river and level < 3 and (challenge or facing_raise or overcall):
            margin += 0.095
        if level < 3 and river and danger:
            margin += 0.08
        if not river and level == 0 and not outs and pressure > 0.3:
            margin += 0.12
        gate = price + margin - p.chase * (0.42 if jam or overcall else 1)
        if trace is not None:
            trace["continue_threshold"] = gate
        strong = level >= 5 and value > 0.59 and read > 0.62
        if (
            can
            and strong
            and rng.random()
            < (0.94 if river else 0.52 + 0.4 * p.aggression + 0.12 * wet)
        ):
            return wager(0.72 if wet else 0.55)
        if (
            can
            and not opponent_allin
            and not multi
            and not facing_raise
            and outs >= 8
            and folds > 0.29
            and read > 0.25
            and rng.random() < p.bluff * 0.83
        ):
            return wager(0.65)
        if level == 0 and not outs and not river and (jam or pressure > 0.64):
            return "fold", 0
        if (
            river
            and level <= 1
            and (overcall or (pressure > 0.65 and not block and (multi or challenge)))
        ):
            return "fold", 0
        return ("call" if read >= gate else "fold"), 0
    if not can:
        return "check", 0
    # Preserve initiative: usually check to the prior aggressor, especially multiway.
    if (
        leading
        and rng.random() < (0.90 if level <= 4 else 0.64)
        and not (river and level >= 6)
    ):
        return "check", 0
    if level >= 5 and not river and not wet and rng.random() < p.trap:
        return "check", 0
    # A river lead with a lone pair needs worse callers, particularly after a raise.
    if river and level <= 4 and (multi and challenge or (danger and value < 0.73)):
        return "check", 0
    need = (
        0.54 + 0.04 * multi + 0.035 * challenge + 0.03 * danger - 0.025 * p.aggression
    )
    if level >= 2 and value > need and read > 0.49:
        if level < 5 and rng.random() > 0.55 + 0.38 * p.aggression + 0.08 * aggressor:
            return "check", 0
        frac = (
            (0.78 if wet else 0.62)
            if level >= 5
            else (0.48 if wet and not river else 0.35)
        )
        if river and level >= 7 and value > 0.88:
            frac = rng.choice([0.70, 0.82, 1.02])
        if level >= 5 and not river and 1.3 < (effective - put) / pot < 2.7:
            frac = clamp(
                (((1 + 2 * (effective - put) / pot) ** (1 / (4 - street))) - 1) / 2,
                0.5,
                0.90,
            )
        return wager(frac * rng.uniform(0.89, 1.10))
    if not river and not multi and level >= 3 and read > 0.59 and wet and not danger:
        return wager(0.45)
    missed = river and features(hole, board[:-1])[1] >= 4
    draw = outs >= 4
    if (
        not opponent_allin
        and level <= 1
        and (draw or missed or block or aggressor or not out)
    ):
        station = any(names[j] == "小陈" for j in opp)
        freq = p.bluff * (0.31 if multi else 1) * (0.45 if station else 1)
        freq *= (
            1 + 0.7 * block + 0.7 * aggressor + 0.65 * (outs >= 8) + 0.32 * (not out)
        )
        if challenge:
            freq *= 0.45
        if river and not block and not missed:
            freq *= 0.32
        if folds > 0.30 and rng.random() < freq:
            return wager(0.67 if river or draw else 0.36)
    return "check", 0
