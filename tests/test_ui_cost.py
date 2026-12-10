import time
from datetime import date

from petorch.costs import CostSummary
from petorch.ui.cost_window import CostWindow

NOTE = "List-price estimate from ccusage, not the bill."


def test_lines(app):
    w = CostWindow()
    s = CostSummary(date(2026, 12, 10), 1_234_567, 3.2, (1000, 1.0), (1_233_567, 2.2),
                    {"claude-haiku-5-5": (1_000_000, 0.2), "claude-opus-5-5": (234_567, 3.0)}, None, 1_000_000.0)
    w.set_summary(s)
    assert w.lines() == ["Today: 1,234,567 tokens, $3.20", "Orchestrator: $1.00 · Workers: $2.20",
                         "claude-opus-5-5: 234,567 tokens, $3.00", "claude-haiku-5-5: 1,000,000 tokens, $0.20",
                         "Updated " + time.strftime("%H:%M", time.localtime(1_000_000.0)), NOTE]


def test_error_and_not_loaded(app):
    w = CostWindow()
    w.set_summary(CostSummary(date(2026, 12, 10), 0, 0.0, (0, 0.0), (0, 0.0), {}, "npx not found: install Node.js to see costs"))
    assert w.lines()[-3:] == ["Error: npx not found: install Node.js to see costs", "Not loaded yet", NOTE]
    w.set_summary(None)
    assert w.lines() == ["No cost data yet", NOTE]
