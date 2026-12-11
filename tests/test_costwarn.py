from datetime import date
from types import SimpleNamespace

import pytest

from petorch.costwarn import CostWatch


def test_warns_once_per_day():
    day, sent, warned = [date(2026, 12, 11)], [], []
    alerts = SimpleNamespace(send_async=lambda k, t, r=None: sent.append((k, t)))
    w = CostWatch(lambda: 10.0, lambda: 12.5, alerts, lambda t, th: warned.append((t, th)), today=lambda: day[0])
    assert w.check() and sent == [("cost", "Today's estimated cost $12.50 passed your $10.00 warning (list-price estimate)")]
    assert not w.check() and warned == [(12.5, 10.0)]
    day[0] = date(2026, 12, 12); assert w.check() and len(sent) == 2


def test_below_none_and_errors():
    alerts = SimpleNamespace(send_async=lambda *a: pytest.fail("sent"))
    assert not CostWatch(lambda: 10.0, lambda: 9.99, alerts, lambda *a: None).check()
    assert not CostWatch(lambda: None, lambda: pytest.fail("called"), alerts, lambda *a: None).check()
    w = CostWatch(lambda: 1.0, lambda: 1 / 0, alerts, lambda *a: None)
    assert not w.check() and w.last_error == "ZeroDivisionError"


def test_error_passed_through():
    errs, alerts = [], SimpleNamespace(send_async=lambda *a: pytest.fail("sent"))

    def total():
        raise RuntimeError("ccusage exit 1")
    assert not CostWatch(lambda: 1.0, total, alerts, lambda *a: None, on_error=errs.append).check()
    assert not CostWatch(lambda: None, total, alerts, lambda *a: None, on_error=errs.append).check()
    assert errs == ["ccusage exit 1"]
