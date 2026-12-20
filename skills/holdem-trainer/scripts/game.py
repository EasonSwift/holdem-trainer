"""No-limit betting and settlement. No I/O, no access to saved games."""

from table import cards, rank, SEATS, PACK
from players import Event, decide, features
from hashlib import sha256


def sha(b):
    return sha256(b).hexdigest()


def play(h, choices, trace=None):
    names = h["names"]
    events = []
    deck = h["deck"]
    if sorted(deck) != sorted(PACK):
        raise ValueError("牌组无效")
    hands = [[deck[i], deck[6 + i]] for i in range(6)]
    table = deck[13:16] + [deck[17], deck[19]]
    hero = names.index("你")
    log = [
        "你的底牌 " + cards(hands[hero]),
        names[0] + "小盲 1，" + names[1] + "大盲 " + str(min(2, h["stacks"][1])),
    ]
    stack = h["stacks"][:]
    spent = [0] * 6
    live = set(range(6))
    k = 0
    action_id = 0

    def pay(i, n):
        assert 0 <= n <= stack[i]
        stack[i] -= n
        spent[i] += n
        put[i] += n

    winners = []
    for street, nboard in enumerate([0, 3, 4, 5]):
        put = [0] * 6
        if street == 0:
            pay(0, 1)
            pay(1, min(stack[1], 2))
        board = table[:nboard]
        if nboard:
            log.append(["", "翻牌", "转牌", "河牌"][street] + " " + cards(board))
        pos = 2 if not street else 0
        minimum = 2
        acted = {}
        increases = 0
        pending = {i for i in live if stack[i]}
        while pending and len(live) > 1:
            i = pos % 6
            pos += 1
            if i not in pending:
                continue
            pending.remove(i)
            top = max(max(put), 0 if street else 2)
            due = top - put[i]
            rival = any(stack[j] for j in live if j != i)
            if not rival and not due:
                continue
            can_raise = (
                rival
                and stack[i] > due
                and (i not in acted or top - acted[i] >= minimum)
            )
            pot = sum(spent)
            before = put[i]
            if i == hero:
                if k == len(choices):
                    log.append(
                        "底池 %d，剩余 %d，需跟 %d"
                        % (sum(spent), stack[i], min(stack[i], due))
                    )
                    log.append("剩余筹码 " + str(dict(zip(names, stack))))
                    actions = ["fold", "call"] if due else ["check"]
                    ceiling = put[i] + stack[i]
                    if can_raise:
                        if ceiling >= top + minimum:
                            actions.append(
                                ("raise" if top else "bet")
                                + f" {top + minimum}..{ceiling}"
                            )
                        actions.append("allin")
                    effective = [
                        min(stack[i], max(0, stack[j] + put[j] - put[i]))
                        for j in live
                        if j != i
                    ]
                    return dict(
                        done=False,
                        hole=cards(hands[hero]),
                        board=cards(board),
                        log=log,
                        pot=sum(spent),
                        street=street,
                        in_hand=[names[j] for j in sorted(live)],
                        stacks=dict(zip(names, stack)),
                        contributed=dict(zip(names, put)),
                        to_call=min(stack[i], due),
                        effective=max(effective, default=0),
                        legal=actions,
                    )
                action = choices[k]
                if len(action) != (2 if action[0] in ("bet", "raise") else 1):
                    raise ValueError("请核对动作和金额")
                k += 1
                move = action[0]
                amount = int(action[1]) if len(action) > 1 else 0
                if move == "fold" and due == 0:
                    raise ValueError("可以过牌，当前无人下注")
                if move in ("raise", "bet") and (move == "bet") != (top == 0):
                    raise ValueError("请区分下注与加注")
                if move == "allin":
                    if not can_raise and stack[i] > due:
                        raise ValueError("当前不能再加注")
                    amount = stack[i] + put[i]
                    move = "call" if amount <= top else ("raise" if top else "bet")
            else:
                token = sha(
                    (h["bot_seed"] + "|" + str(i) + "|" + str(action_id)).encode()
                )
                public = (
                    due,
                    sum(spent),
                    top,
                    put[i],
                    stack[i],
                    minimum,
                    can_raise,
                    len(live),
                    i,
                )
                detail = {} if trace is not None else None
                move, amount = decide(
                    hands[i],
                    board,
                    names,
                    h["stats"],
                    tuple(events),
                    public,
                    tuple(sorted(live)),
                    tuple(stack),
                    tuple(put),
                    token,
                    detail,
                )
                if trace is not None:
                    trace.append((street, names[i], move, amount, detail))
            action_id += 1
            label = names[i] + " " + SEATS[i] + " "
            if move == "fold":
                live.remove(i)
                log.append(label + "弃牌")
            elif move == "check" and due == 0:
                log.append(label + "过牌")
            elif move == "call" and due:
                cost = min(due, stack[i])
                pay(i, cost)
                log.append(label + "跟注 " + str(cost))
            elif (
                move in ("bet", "raise")
                and can_raise
                and top < amount <= put[i] + stack[i]
            ):
                if amount - top < minimum and amount != stack[i] + put[i]:
                    raise ValueError("最低加注至 " + str(top + minimum))
                minimum = max(minimum, amount - top)
                pay(i, amount - put[i])
                log.append(label + ("加注至 " if top else "下注 ") + str(amount))
                pending = {j for j in live if j != i and stack[j] and put[j] < amount}
            else:
                raise ValueError("动作无效，请核对金额与当前行动")
            size = (
                (put[i] - top) / (pot + due)
                if move in ("raise", "bet")
                else (put[i] - before) / pot
            )
            events.append(Event(street, i, move, size, put[i], len(live), increases))
            increases += int(move in ("raise", "bet"))
            acted[i] = max(put)
        if len(live) == 1:
            break
    if k != len(choices):
        raise ValueError("牌局已经结束")
    if len(live) > 1:
        for i in sorted(live):
            log.append(names[i] + " 摊牌 " + cards(hands[i]))
    prev = 0
    for cap in sorted(set(spent) - {0}):
        players = [i for i, v in enumerate(spent) if v >= cap]
        total = (cap - prev) * len(players)
        prev = cap
        eligible = [i for i in players if i in live]
        if len(players) == 1:
            stack[players[0]] += total
            log.append("退回未跟注部分 " + names[players[0]] + " " + str(total))
            continue
        if len(eligible) > 1:
            ranks = {i: rank(hands[i] + table) for i in eligible}
            eligible = [i for i in eligible if ranks[i] == max(ranks.values())]
        if not eligible:
            raise ValueError("无玩家可领取底池")
        # Merge adjacent contribution levels contested by the same players.
        names_won = [names[j] for j in eligible]
        contest = [names[j] for j in players if j in live]
        if winners and winners[-1]["eligible"] == contest:
            winners[-1]["chips"] += total
        else:
            winners.append(dict(eligible=contest, won_by=names_won, chips=total))
    for pool in winners:
        # SB is seat zero. Award an odd chip clockwise from the button once per pot.
        count = len(pool["won_by"])
        for j, name in enumerate(pool["won_by"]):
            stack[names.index(name)] += pool["chips"] // count + int(
                j < pool["chips"] % count
            )
    if sum(stack) != sum(h["stacks"]) or min(stack) < 0:
        raise ValueError("筹码不平，终止结算")
    log.append("结算 " + str(dict(zip(names, stack))))
    return dict(
        done=True,
        hole=cards(hands[hero]),
        board=cards(board),
        log=log,
        pots=winners,
        stacks=dict(zip(names, stack)),
        net=stack[hero] - h["stacks"][hero],
        stats=observed(
            events, hero, hands[hero], table, len(live) > 1 and hero in live
        ),
    )


def observed(events, hero, hand, board, shown):
    """Count only public actions. Inspect cards for a revealed river bettor only."""
    pre = [e.action for e in events if e.who == hero and not e.street]
    post = [e for e in events if e.who == hero and e.street]
    aggr = [e for e in post if e.action in ("bet", "raise")]
    weak = (
        shown
        and any(e.street == 3 for e in aggr)
        and features(tuple(hand), tuple(board))[0] < 3
    )
    return [
        1,
        int(any(a in ("call", "raise") for a in pre)),
        int("raise" in pre),
        len(aggr),
        len(post),
        int(shown),
        int(weak),
    ]
