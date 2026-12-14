import datetime as dt
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from services.portfolio_service import compute_positions  # noqa: E402
from services.alert_engine import evaluate_rule, decide_transition  # noqa: E402


def tx(side, qty, price, fee=0, code="600519", market="A", date="2026-01-01", tid=1):
    return SimpleNamespace(
        id=tid, stock_code=code, market=market, side=side,
        quantity=qty, price=price, fee=fee, trade_date=date,
    )


class PortfolioMathTests(unittest.TestCase):
    def test_average_cost_and_realized_pnl(self):
        txs = [
            tx("buy", 100, 10, fee=5, tid=1),
            tx("buy", 100, 20, fee=5, tid=2),
        ]
        pos = compute_positions(txs)["600519"]
        self.assertAlmostEqual(pos["quantity"], 200)
        self.assertAlmostEqual(pos["avg_cost"], 15.05)
        self.assertAlmostEqual(pos["realized_pnl"], 0)

        pos = compute_positions(txs + [tx("sell", 50, 18, fee=2, tid=3)])["600519"]
        self.assertAlmostEqual(pos["quantity"], 150)
        self.assertAlmostEqual(pos["avg_cost"], 15.05)
        self.assertAlmostEqual(pos["realized_pnl"], (18 - 15.05) * 50 - 2)

    def test_oversell_rejected(self):
        with self.assertRaises(ValueError):
            compute_positions([tx("sell", 1, 10)])
        with self.assertRaises(ValueError):
            compute_positions([tx("buy", 10, 10), tx("sell", 11, 11, tid=2)])

    def test_full_sell_resets_cost(self):
        pos = compute_positions([
            tx("buy", 10, 10, tid=1),
            tx("sell", 10, 12, tid=2),
        ])["600519"]
        self.assertEqual(pos["quantity"], 0)
        self.assertEqual(pos["avg_cost"], 0)
        self.assertAlmostEqual(pos["realized_pnl"], 20)

    def test_negative_or_zero_quantity_rejected(self):
        with self.assertRaises(ValueError):
            compute_positions([tx("buy", 0, 10)])


class AlertRuleTests(unittest.TestCase):
    def rule(self, rt, threshold=None, params=None):
        import json
        return SimpleNamespace(
            rule_type=rt, threshold=threshold,
            params_json=json.dumps(params or {}), stock_code="600519",
        )

    def test_price_rules(self):
        r = self.rule("price_above", 100)
        ok, val, msg = evaluate_rule(r, {"price": 101})
        self.assertTrue(ok)
        self.assertEqual(val, 101)
        self.assertIn("突破", msg)
        ok, _, _ = evaluate_rule(r, {"price": 99})
        self.assertFalse(ok)

        r = self.rule("price_below", 100)
        self.assertTrue(evaluate_rule(r, {"price": 99})[0])

    def test_technical_and_quant_rules(self):
        r = self.rule("price_vs_ma", params={"ma": "ma20", "direction": "above"})
        self.assertTrue(evaluate_rule(r, {"price": 11, "tech": {"ma20": 10}})[0])
        self.assertFalse(evaluate_rule(r, {"price": 9, "tech": {"ma20": 10}})[0])

        r = self.rule("rsi_below", 30)
        self.assertTrue(evaluate_rule(r, {"tech": {"rsi14": 25}})[0])

        r = self.rule("score_above", 90, {"model": "factor"})
        self.assertTrue(evaluate_rule(r, {"score": 92})[0])

    def test_hmm_and_risk_rules(self):
        r = self.rule("hmm_signal", params={"signal": "buy"})
        self.assertTrue(evaluate_rule(r, {"hmm_signal": "buy"})[0])
        self.assertFalse(evaluate_rule(r, {"hmm_signal": "sell"})[0])

        r = self.rule("risk_score_above", 75)
        self.assertTrue(evaluate_rule(r, {"risk_score": 80})[0])

    def test_edge_and_cooldown(self):
        now = dt.datetime(2026, 1, 1, 12, 0)
        state, trig = decide_transition(0, True, None, now, 1800)
        self.assertEqual((state, trig), (1, True))
        # Still true -> no duplicate trigger
        state, trig = decide_transition(1, True, now, now, 1800)
        self.assertEqual((state, trig), (1, False))
        # False resets state
        state, trig = decide_transition(1, False, now, now, 1800)
        self.assertEqual((state, trig), (0, False))
        # Rising edge within cooldown is suppressed but state latches
        state, trig = decide_transition(0, True, now, now + dt.timedelta(seconds=60), 1800)
        self.assertEqual((state, trig), (1, False))
        # Rising edge after cooldown triggers
        state, trig = decide_transition(0, True, now, now + dt.timedelta(seconds=1801), 1800)
        self.assertEqual((state, trig), (1, True))


if __name__ == "__main__":
    unittest.main()
