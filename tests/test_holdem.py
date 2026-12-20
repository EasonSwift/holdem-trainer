"""Run with python3 -B -m unittest discover -s tests -v."""

import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "holdem-trainer" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import game  # noqa: E402
import holdem as app  # noqa: E402
import table  # noqa: E402


def fixture(stacks, hero, special):
    names = table.NAMES.copy()
    names[5], names[hero] = names[hero], names[5]
    rest = iter(c for c in table.PACK if c not in special.values())
    deck = [special[i] if i in special else next(rest) for i in range(52)]
    return dict(
        names=names, deck=deck, stacks=stacks, bot_seed="fixture", stats=[0] * 7
    )


class Rules(unittest.TestCase):
    def test_rank(self):
        cases = [
            ("As Ks Qs Js Ts 5h 5c", (8, 14)),
            ("4s 4d 4c 4h 6s 9s 2c", (7, 4, 9)),
            ("Ah Ad As 8s 8c 8d 2c", (6, 14, 8)),
            ("Ac Qc 8c 5c 2c 5s 4s", (5, 14, 12, 8, 5, 2)),
            ("As 2c 3s 4c 5s Kh Qh", (4, 5)),
            ("7d 7s 7h 2d 4h Kh As", (3, 7, 14, 13)),
            ("Ah Ac 4s 4c 5d 5s 8c", (2, 14, 5, 8)),
            ("Ks Kc Qd 8d 7h 2h 4c", (1, 13, 12, 8, 7)),
            ("Ac 9c 4h 2c 6s 8s Ks", (0, 14, 13, 9, 8, 6)),
        ]
        for hand, expected in cases:
            self.assertEqual(table.rank(hand.split()), expected)

    def test_side_pot_and_uncalled(self):
        # Hero has AA, seat 3 has KK and seat 4 QQ. Folded blinds remain in the pot.
        h = fixture(
            [50, 50, 10, 30, 60, 50],
            2,
            {
                2: "As",
                8: "Ah",
                3: "Ks",
                9: "Kh",
                4: "Qs",
                10: "Qh",
                13: "2s",
                14: "4h",
                15: "6c",
                17: "8d",
                19: "Td",
            },
        )
        with patch.object(
            game,
            "decide",
            side_effect=[
                ("raise", 30),
                ("raise", 60),
                ("fold", 0),
                ("fold", 0),
                ("fold", 0),
            ],
        ):
            out = game.play(h, [["allin"]])
        self.assertEqual([x["chips"] for x in out["pots"]], [33, 40])
        self.assertEqual(out["stacks"][h["names"][2]], 33)
        self.assertEqual(out["stacks"][h["names"][3]], 40)
        self.assertEqual(out["stacks"][h["names"][4]], 30)

    def test_split_pot(self):
        h = fixture([30] * 6, 2, {13: "As", 14: "Ks", 15: "Qs", 17: "Js", 19: "Ts"})
        with patch.object(
            game, "decide", side_effect=[("call", 0)] + [("fold", 0)] * 4
        ):
            out = game.play(h, [["allin"]])
        self.assertEqual(out["stacks"]["你"], 32)
        self.assertEqual(out["stacks"][h["names"][3]], 31)

    def test_short_raise_does_not_reopen(self):
        h = fixture([100, 100, 100, 12, 100, 100], 2, {})
        with patch.object(
            game, "decide", side_effect=[("raise", 12), ("call", 0)] + [("fold", 0)] * 3
        ):
            out = game.play(h, [["raise", "10"]])
        self.assertEqual(out["legal"], ["fold", "call"])
        self.assertEqual(out["to_call"], 2)

    def test_public_view(self):
        h = fixture([90] * 6, 2, {})
        seen = []

        def passive(hole, board, *args):
            seen.append((tuple(hole), tuple(board), args[:-1]))
            return ("call" if args[3][0] else "check"), 0

        with patch.object(game, "decide", side_effect=passive):
            game.play(h, [["call"]])
            first = seen[:]
            seen.clear()
            for x, y in [(2, 31), (8, 32), (17, 33), (19, 34)]:
                h["deck"][x], h["deck"][y] = h["deck"][y], h["deck"][x]
            game.play(h, [["call"]])
        self.assertEqual(seen, first)


class Commands(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.room = Path(folder.name) / "练习 room"

    def cli(self, *args, error=False):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPTS / "holdem.py"),
                "--state-dir",
                str(self.room),
                *args,
            ],
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        return json.loads(result.stderr if error else result.stdout)

    def test_lifecycle(self):
        s = self.cli("start")
        self.assertEqual(s["board"], "")
        self.assertEqual(len(s["hole"].split()), 2)
        self.assertEqual(s, self.cli("start"))
        self.assertEqual(s, self.cli("show"))
        self.assertNotIn("proof", s)
        self.assertNotIn("deck", s)
        self.assertNotIn("bot_seed", s)
        self.assertEqual(s["hand"], 1)
        self.cli("act", s["turn"], "check", error=True)
        self.cli("act", s["turn"], "raise", "1", error=True)
        self.cli("act", s["turn"], "call", "20", error=True)
        self.assertEqual(s, self.cli("show"))
        first = s["turn"]
        while not s["done"]:
            s = self.cli("act", s["turn"], "call" if s["to_call"] else "check")
        self.cli("act", first, "call", error=True)
        self.assertEqual(sum(row["net"] for row in s["ledger"]), 0)
        self.assertEqual(self.cli("balance")["last_completed"], 1)
        self.assertFalse(self.cli("show")["active"])
        stored = (self.room / ".holdem-trainer" / "session.json").read_text(
            encoding="utf-8"
        )
        self.assertIsNone(json.loads(stored)["active"])
        self.assertNotIn(s["proof"].split("|")[2], stored)
        v = self.cli("verify", s["commitment"], s["proof"], s["moves"])
        self.assertTrue(v["verified"])
        self.assertEqual(s["log"], v["replay"]["log"])
        self.cli("verify", s["commitment"], s["proof"] + "x", error=True)
        if s["stacks"]["你"] == 0:
            self.cli("rebuy")
        second = self.cli("start")
        self.cli("act", first, "fold", error=True)
        self.assertEqual(second, self.cli("show"))
        self.assertEqual(second["hand"], 2)
        self.assertEqual(second["seats"][4]["name"], "你")

    def test_ten_hands(self):
        # Deterministic shoe generation is confined to this test.
        book = app.initial()
        rng = random.Random(407)
        with (
            patch.object(app.secrets, "SystemRandom", return_value=rng),
            patch.object(app.secrets, "token_hex", return_value="0" * 32),
        ):
            for n in range(1, 11):
                app.new_hand(book)
                out = app.play(book)
                for _ in range(32):
                    if out["done"]:
                        break
                    choice = "fold" if out["to_call"] else "check"
                    out = app.play(book, [choice], out["turn"])
                self.assertTrue(out["done"])
                self.assertEqual(sum(row["net"] for row in out["ledger"]), 0)
                self.assertEqual("last_ten" in out, n == 10)
        self.assertEqual(out["last_ten"]["stats"][0], 10)
        self.assertEqual(book["block"], [0] * 7)
        self.assertEqual(out["last_ten"]["net"], book["stacks"][-1] - 200)


if __name__ == "__main__":
    unittest.main()
