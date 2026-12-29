"""Forward paper-trading log: completeness of sessions, append-only behaviour, no look-ahead."""
import datetime as dt

import numpy as np
import pandas as pd

from quantpair.config import BacktestConfig, StrategyConfig
from quantpair.data.demo import demo_prices
from quantpair.research.paper import NEW_YORK, completed_sessions, is_on_time, new_rows

PX = demo_prices(700)
Y, X = PX.columns[:2]
FIT = 600
PERIOD = {"fit": [str(PX.index[FIT - 504].date()), str(PX.index[FIT - 1].date())],
          "pairs": [{"arm": "fdr", "sector": "Demo", "y": Y, "x": X}]}
NOW = dt.datetime(2030, 1, 1, tzinfo=dt.UTC)


def _rows(prices, log=None, test_days=126):
    log = pd.DataFrame(columns=["session", "arm", "pair"]) if log is None else log
    return new_rows(prices, PERIOD, log, StrategyConfig(), BacktestConfig(), NOW, test_days)


def test_todays_bar_is_dropped_until_after_the_close():
    px = pd.DataFrame({"A": [1.0, 2.0], "B": [1.0, 2.0]}, index=pd.to_datetime(["2026-12-28", "2026-12-29"]))
    noon, evening = (dt.datetime(2026, 12, 29, h, tzinfo=NEW_YORK) for h in (12, 17))
    assert len(completed_sessions(px, noon)) == 1
    assert len(completed_sessions(px, evening)) == 2
    px.iloc[-1] = np.nan
    assert len(completed_sessions(px, evening)) == 1


def test_on_time_means_before_the_next_close():
    friday = pd.Timestamp("2026-12-18")
    assert is_on_time(friday, dt.datetime(2026, 12, 21, 9, tzinfo=NEW_YORK))
    assert not is_on_time(friday, dt.datetime(2026, 12, 21, 17, tzinfo=NEW_YORK))


def test_daily_updates_equal_one_backfill_and_never_repeat_a_session():
    cols = ["session", "z", "position", "event", "net_return"]
    log = _rows(PX.iloc[:FIT])
    assert len(log) == 1 and log["net_return"].eq(0).all()
    for n in range(FIT + 1, FIT + 81):
        log = pd.concat([log, _rows(PX.iloc[:n], log)], ignore_index=True)
    whole = _rows(PX.iloc[: FIT + 80])
    assert not log.duplicated(["session", "pair"]).any()
    assert log["position"].ne(0).any()
    pd.testing.assert_frame_equal(log[cols], whole[cols], check_dtype=False)


def test_period_stops_after_its_test_window_and_ends_flat():
    log = _rows(PX, test_days=40)
    assert len(log) == 41
    assert _rows(PX, log, test_days=40).empty
