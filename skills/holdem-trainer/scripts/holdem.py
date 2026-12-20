"""Local six-max practice CLI. Only the current hand lives in the private save."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import sys
import tempfile
from contextlib import contextmanager
import game
import table
import players

VERSION = 1
HERO = "你"
BUYIN = 200
NAMES = table.NAMES
STYLES = ["岩石型", "常规型", "紧凶型", "松凶型", "跟注站", "玩家"]


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def engine():
    parts = [
        Path(m.__file__).read_text(encoding="utf-8") for m in (table, players, game)
    ]
    parts.append(Path(__file__).read_text(encoding="utf-8"))
    return digest("\n".join(parts))


def runtime():
    return platform.python_implementation() + "-" + platform.python_version()


def initial():
    return dict(
        version=VERSION,
        hand_no=0,
        stacks=[BUYIN] * 6,
        extra=[0] * 6,
        stats=[0] * 7,
        block=[0] * 7,
        net_block=0,
        active=None,
    )


def report(book):
    return [
        {"player": name, "chips": chips, "rebuy": extra, "net": chips - extra - BUYIN}
        for name, chips, extra in zip(NAMES, book["stacks"], book["extra"])
    ]


def summary(book):
    return dict(
        last_completed=book["hand_no"],
        ledger=report(book),
        active=book["active"] is not None,
        stats=book["stats"],
    )


def new_hand(book):
    if book["active"] is not None:
        return
    if not book["stacks"][-1]:
        raise ValueError("虚拟筹码已用完。若要重新买入 200 枚，请使用 rebuy。")
    for i, chips in enumerate(book["stacks"][:-1]):
        if chips == 0:
            book["stacks"][i] = BUYIN
            book["extra"][i] += BUYIN
    deck = table.PACK.copy()
    secrets.SystemRandom().shuffle(deck)
    # The posted commitment binds seats, stacks, public model state and decision seed.
    number = book["hand_no"] + 1
    proof = "|".join(
        [
            str(VERSION),
            str(number),
            "".join(deck),
            secrets.token_hex(16),
            ",".join(map(str, book["stacks"])),
            ",".join(map(str, book["stats"])),
            engine(),
            runtime(),
        ]
    )
    book["active"] = dict(proof=proof, commitment=digest(proof), choices=[])


def decode(proof, commitment):
    if digest(proof) != commitment:
        raise ValueError("校验码不匹配，不能继续")
    version, number, deck, seed, stacks, stats, code, python = proof.split("|")
    if version != str(VERSION):
        raise ValueError("封牌版本不匹配")
    cards = [deck[i : i + 2] for i in range(0, len(deck), 2)]
    if sorted(cards) != sorted(table.PACK):
        raise ValueError("牌组不完整")
    num = int(number)
    r = (num - 1) % 6
    stacks = list(map(int, stacks.split(",")))
    stats = list(map(int, stats.split(",")))
    if len(stacks) != 6 or min(stacks) < 1 or len(stats) != 7:
        raise ValueError("筹码或统计错误")
    return dict(
        number=num,
        names=NAMES[r:] + NAMES[:r],
        deck=cards,
        bot_seed=seed,
        stacks=stacks[r:] + stacks[:r],
        stats=stats,
        engine=code,
        runtime=python,
    )


def seat_list(hand):
    return [
        dict(position=seat, name=name, style=STYLES[NAMES.index(name)], start=chips)
        for seat, name, chips in zip(table.SEATS, hand["names"], hand["stacks"])
    ]


def play(book, choice=None, expected=None):
    active = book["active"]
    if active is None:
        raise ValueError("当前没有进行中的牌局，使用 start 开始")
    h = decode(active["proof"], active["commitment"])
    if h["engine"] != engine() or h["runtime"] != runtime():
        raise ValueError(
            "牌局已暂停。请用开局时的程序和 Python 版本 " + h["runtime"] + " 继续。"
        )
    if (
        h["number"] != book["hand_no"] + 1
        or h["stats"] != book["stats"]
        or dict(zip(h["names"], h["stacks"])) != dict(zip(NAMES, book["stacks"]))
    ):
        raise ValueError("账本与封牌记录不符")
    choices = active["choices"][:]

    def turn():
        return digest(active["commitment"] + encode(choices))[:16]

    if choice is not None:
        if expected != turn():
            raise ValueError("回合已变化，请先 show，避免重复执行")
        choices.append(choice)
    outcome = game.play(h, choices)
    outcome.update(
        hand=h["number"], commitment=active["commitment"], seats=seat_list(h)
    )
    if not outcome["done"]:
        active["choices"] = choices
        outcome["turn"] = turn()
        outcome["rebuy_totals"] = dict(zip(NAMES, book["extra"]))
        return outcome
    final = [outcome["stacks"][name] for name in NAMES]
    if sum(final) != 6 * BUYIN + sum(book["extra"]):
        raise ValueError("账本不平，停止结算")
    book["stacks"] = final
    book["hand_no"] = h["number"]
    for field in ("stats", "block"):
        book[field] = [a + b for a, b in zip(book[field], outcome["stats"])]
    book["net_block"] += outcome["net"]
    if book["block"][0] == 10:
        outcome["last_ten"] = dict(stats=book["block"], net=book["net_block"])
        book["block"] = [0] * 7
        book["net_block"] = 0
    outcome["ledger"] = report(book)
    outcome["proof"] = active["proof"]
    outcome["moves"] = ",".join("-".join(a) for a in choices) or "none"
    book["active"] = None
    return outcome


def parse_action(parts):
    if not parts:
        raise ValueError("需要具体动作")
    move = parts[0].lower()
    if move in ("check", "call", "fold", "allin") and len(parts) == 1:
        return [move]
    if (
        move in ("bet", "raise")
        and len(parts) == 2
        and parts[1].isascii()
        and parts[1].isdecimal()
        and int(parts[1]) > 0
    ):
        return [move, str(int(parts[1]))]
    raise ValueError("可用动作包括 check, call, fold, allin, bet N, raise N")


def verify(commitment, proof, moves=None):
    h = decode(proof, commitment)
    result = dict(
        verified=True,
        hand=h["number"],
        seats=seat_list(h),
        deck=h["deck"],
        same_engine=h["engine"] == engine(),
        same_runtime=h["runtime"] == runtime(),
    )
    if moves is not None:
        if not result["same_engine"] or not result["same_runtime"]:
            result["replay"] = "已核对封牌。完整重放需使用相同程序和 Python 版本。"
        else:
            actions = (
                []
                if moves == "none"
                else [parse_action(s.split("-")) for s in moves.split(",")]
            )
            result["replay"] = game.play(h, actions)
    return result


@contextmanager
def locked(folder):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    marker = folder / "busy"
    try:
        marker.mkdir()
    except FileExistsError:
        raise ValueError(
            "该桌正忙。若上次异常退出，确认没有其他进程使用后再移除空的 busy 目录。"
        )
    try:
        yield
    finally:
        marker.rmdir()


def save(path, book):
    # Replace a single snapshot so the hand and its ledger always advance together.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(encode(book).encode())
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def run(args):
    if args.op == "verify":
        return verify(args.commitment, args.proof, args.moves)
    folder = (args.state_dir or Path.cwd()) / ".holdem-trainer"
    if Path(__file__).resolve().parent.parent in folder.resolve().parents:
        raise ValueError("请在 Skill 安装目录之外指定练习目录")
    path = folder / "session.json"
    with locked(folder):
        book = json.loads(path.read_bytes()) if path.exists() else initial()
        if book.get("version") != VERSION:
            raise ValueError("存档版本无法识别")
        if args.op == "balance":
            return summary(book)
        if args.op == "show" and book["active"] is None:
            return summary(book)
        if args.op == "rebuy":
            if book["active"] or book["stacks"][-1]:
                raise ValueError("仅在本手结束且玩家筹码为零时允许补码")
            book["extra"][-1] += BUYIN
            book["stacks"][-1] = BUYIN
            result = summary(book)
        else:
            if args.op == "start":
                new_hand(book)
            choice = parse_action(args.action) if args.op == "act" else None
            result = play(book, choice, getattr(args, "turn", None))
        if args.op != "show":
            save(path, book)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, help="练习目录，默认当前工作目录")
    sub = parser.add_subparsers(dest="op", required=True)
    for op in ("start", "show", "balance", "rebuy"):
        sub.add_parser(op)
    act = sub.add_parser("act")
    act.add_argument("turn", help="最新回合编号")
    act.add_argument("action", nargs="+")
    check = sub.add_parser("verify")
    check.add_argument("commitment")
    check.add_argument("proof")
    check.add_argument("moves", nargs="?")
    try:
        print(encode(run(parser.parse_args())))
    except (OSError, ValueError, TypeError, KeyError, IndexError) as e:
        print(encode({"error": str(e)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
