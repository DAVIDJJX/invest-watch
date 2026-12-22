#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_analyze.py — scripts/analyze.py 的離線測試（完全不連網）

釘住的事（把 analyze.py 的判準改壞，這裡一定要紅；對照組見 docs/CHANGELOG.md 分析系列 A1-1）：
  1. Yahoo 週線只收「宣告 1wk、實際間距 6～8 天、已完成」的 K 棒；range=max 那種月線回應整批不收。
  2. 匯率週線每個 ISO 週只取最後一個營業日；FinMind 的 -1 哨兵列不進來。
  3. 補抓規則：沒有檔案→整段；最後一根早於最近一個完成週的週一→從它往前 21 天補；否則這週不發請求（每週只抓一次）。
  4. 波動、最大回檔、目前回檔、相關矩陣的算法；視窗不夠就「資料不足」；對角線不是 1 要喊出來。
  5. 拆解：盎司→公克用 31.1035；同一天／前一日兩個口徑；00646 = S&P × 匯率 + 殘差。
  6. 主機白名單：台銀連線都不發；不在名單的主機也不發。
  7. status.json：錯誤要寫進去、不含本機路徑；結束碼 0／2；dry-run 不寫檔。
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, time as dtime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import analyze as A       # noqa: E402
import fetch_data as fd   # noqa: E402
import net_policy         # noqa: E402

DAY = 86400
NOW = datetime(2026, 9, 24, 15, 35, tzinfo=A.TPE)          # 測試裡的「現在」：2026-09-24（四）15:35
NOW_EPOCH = NOW.timestamp()


def monday(dstr):
    return A.monday_of(dstr).strftime("%Y-%m-%d")


def weekly_body(n=60, start="2025-07-07", gran="1wk", step_days=7, closes=None, gmtoffset=-14400,
                include_open_week=False, dup_tail=False, null_at=(), first_trade=None, currency="USD", name=None):
    """假的 Yahoo chart 回應：n 根週棒，從 start（星期一）起、每 step_days 一根，時間戳＝當地 09:30。"""
    t0 = A.epoch_of_day(start) + 9 * 3600 + 1800 - gmtoffset
    ts = [t0 + i * step_days * DAY for i in range(n)]
    cs = list(closes) if closes else [100.0 + i for i in range(n)]
    for i in null_at:
        cs[i] = None
    if include_open_week:                      # 最後補一根「起始＋7 天 > 現在」的
        ts.append(int(NOW_EPOCH) - 2 * DAY)
        cs.append(999.0)
    if dup_tail:                               # 尾端多一個跟前一根同值、只差兩天的即時點
        ts.append(ts[-1] + 2 * DAY)
        cs.append(cs[-1])
    return {"chart": {"error": None, "result": [{
        "meta": {"dataGranularity": gran, "gmtoffset": gmtoffset, "currency": currency, "exchangeName": "SNP",
                 "firstTradeDate": first_trade, "longName": name},
        "timestamp": ts, "indicators": {"quote": [{"close": cs}]}}]}}


def pts(start="2016-01-04", n=200, closes=None):
    """合成的週線 [{d, c}]，從 start 起每 7 天一根。"""
    d0 = A.parse_day(start)
    cs = list(closes) if closes else [100.0 * (1.001 ** i) for i in range(n)]
    return [{"d": (d0 + timedelta(days=7 * i)).strftime("%Y-%m-%d"), "c": cs[i], "dateSource": "yahoo-week"}
            for i in range(len(cs))]


def fx_rows(days):
    """FinMind 每日列（已解析格式）。"""
    return [{"date": d, "spotBuy": 31.4, "spotSell": 31.5, "cashBuy": 31.2, "cashSell": 31.7} for d in days]


# --------------------------------------------------------------------------
# 1. Yahoo 週線的三道檢查
# --------------------------------------------------------------------------

class TestYahooWeekly(unittest.TestCase):
    def test_good_weekly_bars_are_accepted_with_exchange_local_dates(self):
        pts_, info = A.parse_yahoo_weekly(weekly_body(n=60), NOW_EPOCH)
        self.assertEqual(len(pts_), 60)
        self.assertEqual(pts_[0]["d"], "2025-07-07")                        # 週一、交易所當地日期
        self.assertEqual(pts_[-1]["dateSource"], "yahoo-week")
        self.assertEqual(info["granularity"], "1wk")

    def test_monthly_response_is_rejected_even_with_http_200(self):
        with self.assertRaises(A.AnalyzeError) as cm:
            A.parse_yahoo_weekly(weekly_body(n=60, gran="1mo", step_days=30), NOW_EPOCH)
        self.assertIn("1mo", str(cm.exception))

    def test_declared_weekly_but_monthly_spacing_is_rejected(self):
        with self.assertRaises(A.AnalyzeError) as cm:
            A.parse_yahoo_weekly(weekly_body(n=60, gran="1wk", step_days=30), NOW_EPOCH)
        self.assertIn("間距", str(cm.exception))

    def test_in_progress_week_is_dropped(self):
        pts_, info = A.parse_yahoo_weekly(weekly_body(n=60, include_open_week=True), NOW_EPOCH)
        self.assertEqual(len(pts_), 60)
        self.assertEqual(info["droppedInProgress"], 1)
        self.assertNotIn(999.0, [p["c"] for p in pts_])

    def test_completed_week_boundary_is_start_plus_seven_days(self):
        # 起始＋7 天 == 現在 → 算完成；起始＋7 天 == 現在＋1 秒 → 進行中
        body = weekly_body(n=1, start="2025-07-07")
        t = body["chart"]["result"][0]["timestamp"][0]
        body["chart"]["result"][0]["timestamp"] = [t - 7 * DAY, t]      # 兩根：前一根一定完成
        body["chart"]["result"][0]["indicators"]["quote"][0]["close"] = [1.0, 2.0]
        done, _ = A.parse_yahoo_weekly(body, now_epoch=t + 7 * DAY)
        self.assertEqual(len(done), 2)
        open_, _ = A.parse_yahoo_weekly(body, now_epoch=t + 7 * DAY - 1)
        self.assertEqual(len(open_), 1)

    def test_null_closes_are_skipped_and_duplicate_tail_removed(self):
        pts_, _ = A.parse_yahoo_weekly(weekly_body(n=60, null_at=(3, 4), dup_tail=True), NOW_EPOCH)
        self.assertEqual(len(pts_), 58)

    def test_error_body_and_empty_result_are_rejected(self):
        with self.assertRaises(A.AnalyzeError):
            A.parse_yahoo_weekly({"chart": {"result": None, "error": {"code": "Not Found"}}}, NOW_EPOCH)
        with self.assertRaises(A.AnalyzeError):
            A.parse_yahoo_weekly({"chart": {"result": [], "error": None}}, NOW_EPOCH)

    def test_dates_before_1970_do_not_crash(self):
        self.assertEqual(A.local_day(-1325583000), "1927-12-30")
        _, info = A.parse_yahoo_weekly(weekly_body(n=60, first_trade=-1325583000), NOW_EPOCH)
        self.assertEqual(info["firstTradeDate"], "1927-12-30")

    def test_symbol_comes_from_assets_json_rules(self):
        self.assertEqual(A.yahoo_symbol({"type": "yahoo", "symbol": "GC=F"}), "GC=F")
        self.assertEqual(A.yahoo_symbol({"type": "twse_stock", "symbol": "00679B", "yahooSymbol": "00679B.TWO"}), "00679B.TWO")
        self.assertIsNone(A.yahoo_symbol({"type": "finmind_fx", "symbol": "USD"}))

    def test_weekly_url_uses_period1_period2_not_range_max(self):
        seen = {}

        class F(object):
            def get(self, url, **kw):
                seen["url"] = url
                return weekly_body(n=60)

        A.fetch_yahoo_weekly(F(), "GC=F", 0, int(NOW_EPOCH), NOW_EPOCH)
        self.assertIn("period1=0&period2=%d&interval=1wk" % int(NOW_EPOCH), seen["url"])
        self.assertNotIn("range=", seen["url"])
        self.assertIn("GC%3DF", seen["url"])


# --------------------------------------------------------------------------
# 2. 匯率週線、3. 補抓規則、合併
# --------------------------------------------------------------------------

class TestFxWeeklyAndPlan(unittest.TestCase):
    def test_one_row_per_iso_week_last_business_day(self):
        days = ["2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17", "2026-09-18",      # W38
                "2026-09-21", "2026-09-22"]                                                # W39（週二為止）
        wk = A.weekly_from_daily_fx(fx_rows(days))
        self.assertEqual([p["d"] for p in wk], ["2026-09-18", "2026-09-22"])
        self.assertEqual(wk[0]["dateSource"], "finmind")
        self.assertEqual(wk[0]["c"], 31.5)

    def test_current_week_is_not_stored_for_fx(self):
        days = ["2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17", "2026-09-18", "2026-09-21", "2026-09-22", "2026-09-23"]
        wk = A.weekly_from_daily_fx(fx_rows(days), today=NOW.date())         # NOW 是 9/24（四），那一週還沒走完
        self.assertEqual([p["d"] for p in wk], ["2026-09-18"])
        wk2 = A.weekly_from_daily_fx(fx_rows(days), today=A.parse_day("2026-09-28"))
        self.assertEqual([p["d"] for p in wk2], ["2026-09-18", "2026-09-23"])

    def test_sentinel_rows_never_get_in(self):
        rows = fx_rows(["2026-09-14", "2026-09-15"])
        rows[1]["spotSell"] = None                       # parse_finmind_fx 對 -1 就是給 None
        wk = A.weekly_from_daily_fx(rows)
        self.assertEqual([p["d"] for p in wk], ["2026-09-14"])
        # 真的 -1 走 fetch_data 的解析器：整列被丟掉
        j = {"msg": "success", "status": 200, "data": [
            {"date": "2006-01-02", "currency": "USD", "spot_buy": -1, "spot_sell": -1, "cash_buy": -1, "cash_sell": -1},
            {"date": "2006-01-03", "currency": "USD", "spot_buy": 32.7, "spot_sell": 32.8, "cash_buy": 32.5, "cash_sell": 33.0}]}
        parsed = fd.parse_finmind_fx(j, "USD")
        self.assertEqual([r["date"] for r in parsed], ["2006-01-03"])

    def test_refetch_plan(self):
        today = NOW.date()                                                                     # 2026-09-24 星期四
        self.assertEqual(A.last_completed_week_monday(today), A.parse_day("2026-09-14"))
        self.assertEqual(A.last_completed_week_monday(A.parse_day("2026-09-21")), A.parse_day("2026-09-14"))   # 週一當天
        self.assertEqual(A.last_completed_week_monday(A.parse_day("2026-09-27")), A.parse_day("2026-09-14"))   # 週日還是同一週
        self.assertEqual(A.refetch_plan([], today)[0], "full")
        have_last_week = [{"d": "2026-09-14", "c": 1}]                                         # 上週的週棒已經在 → 這週不抓
        self.assertEqual(A.refetch_plan(have_last_week, today)[0], "skip")
        tuesday_bar = [{"d": "2026-09-15", "c": 1}]                                            # 週一休市、週棒落在週二也算有
        self.assertEqual(A.refetch_plan(tuesday_bar, today)[0], "skip")
        fx_friday = [{"d": "2026-09-18", "c": 1}]                                              # 匯率是該週最後一個營業日
        self.assertEqual(A.refetch_plan(fx_friday, today)[0], "skip")
        two_weeks_old = [{"d": "2026-09-07", "c": 1}]
        mode, start, _ = A.refetch_plan(two_weeks_old, today)
        self.assertEqual(mode, "incremental")
        self.assertEqual(start, "2026-08-17")                                                  # 往前 21 天
        eight_days = [{"d": (today - timedelta(days=8)).strftime("%Y-%m-%d"), "c": 1}]        # 舊規則會抓的情況，現在不抓
        self.assertEqual(A.refetch_plan(eight_days, today)[0], "skip")

    def test_fourteen_daily_reviews_fetch_exactly_twice(self):
        """對照組：把判斷改壞成每天抓 → 這一條會紅。連續 14 天每天 15:30 跑一次 review，只有兩個週一該發請求。"""
        w = World()
        try:
            w.write("assets.json", ASSETS)
            d0 = A.parse_day("2026-09-07")                                                     # 星期一；存檔停在兩週前
            w.write("history-long/gspc.json", {"id": "gspc", "points": [{"d": (d0 - timedelta(days=14)).strftime("%Y-%m-%d"), "c": 1.0, "dateSource": "x"}]})
            calls = []

            def fake_fetch(f, symbol, p1, p2, now_epoch=None):
                now_day = datetime.fromtimestamp(now_epoch, tz=A.TPE).date()
                due = A.last_completed_week_monday(now_day)
                calls.append(now_day.strftime("%Y-%m-%d"))
                out = [{"d": (due - timedelta(days=7 * k)).strftime("%Y-%m-%d"), "c": 2.0, "dateSource": "x"} for k in (3, 2, 1, 0)]
                return out, {"droppedInProgress": 1, "dominantWeekday": "Mon", "firstTradeDate": None}
            target = {"id": "gspc", "kind": "yahoo", "symbol": "^GSPC", "asset": {"id": "gspc", "name": "S&P 500", "currency": "USD", "unit": "點"}}
            orig = A.fetch_yahoo_weekly
            A.fetch_yahoo_weekly = fake_fetch
            try:
                for i in range(14):
                    now = datetime.combine(d0 + timedelta(days=i), dtime(15, 30), tzinfo=A.TPE)
                    status = {"longHistory": {}, "warnings": []}
                    A.update_long_history(target, None, now, status, paths=w.paths)
            finally:
                A.fetch_yahoo_weekly = orig
            self.assertEqual(calls, ["2026-09-07", "2026-09-14"])                             # 只有兩個週一
            last = json.load(io.open(os.path.join(w.data, "history-long", "gspc.json"), encoding="utf-8"))["points"][-1]["d"]
            self.assertEqual(last, "2026-09-07")                                               # 第二次抓到的是 9/7 那一週
        finally:
            w.close()

    def test_merge_keeps_one_point_per_week_and_prefers_new(self):
        old = [{"d": "2026-09-07", "c": 1}, {"d": "2026-09-14", "c": 2}]
        new = [{"d": "2026-09-14", "c": 2.5}, {"d": "2026-09-21", "c": 3}]
        m = A.merge_weekly(old, new)
        self.assertEqual([(p["d"], p["c"]) for p in m], [("2026-09-07", 1), ("2026-09-14", 2.5), ("2026-09-21", 3)])
        # 匯率用 ISO 週當鍵：同一週不同日子只留新的
        old = [{"d": "2026-09-17", "c": 31.4}]
        new = [{"d": "2026-09-18", "c": 31.5}]
        m = A.merge_weekly(old, new, key=lambda p: A.iso_week(p["d"]))
        self.assertEqual([(p["d"], p["c"]) for p in m], [("2026-09-18", 31.5)])

    def test_long_targets_from_real_assets_json(self):
        assets = A.load_assets()
        ids = sorted(t["id"] for t in A.long_targets(assets))
        self.assertEqual(ids, ["btc", "fx_cny", "fx_usd", "gold_intl", "gspc", "nvda", "sp500tr", "tw00646", "tw00679b", "tw2330", "twii", "usdcny", "wti"])
        self.assertEqual(kinds_of(assets)["fx_cny"], "finmind")                               # A1-6：人民幣跟美元同等級
        self.assertEqual(kinds_of(assets)["usdcny"], "yahoo")
        extra = [t for t in A.long_targets(assets) if t["id"] == "sp500tr"][0]
        self.assertEqual((extra["kind"], extra["symbol"]), ("yahoo", "^SP500TR"))          # 只是基準序列，不在 assets.json
        kinds = {t["id"]: t["kind"] for t in A.long_targets(assets)}
        self.assertEqual(kinds["fx_usd"], "finmind")
        self.assertEqual(kinds["gold_intl"], "yahoo")
        syms = {t["id"]: t["symbol"] for t in A.long_targets(assets)}
        self.assertEqual(syms["tw00679b"], "00679B.TWO")
        self.assertEqual(syms["gold_intl"], "GC=F")

    def test_dump_long_is_one_point_per_line(self):
        text = A.dump_long({"id": "x", "interval": "1wk"}, [{"d": "2026-09-14", "c": 1.5}, {"d": "2026-09-21", "c": 2}])
        self.assertEqual(text.count('{"d":'), 2)
        self.assertTrue(json.loads(text)["points"][1]["c"] == 2)


# --------------------------------------------------------------------------
# 4. 風險
# --------------------------------------------------------------------------

class TestRisk(unittest.TestCase):
    def test_weekly_returns(self):
        r = A.weekly_returns([{"d": "2026-09-07", "c": 100}, {"d": "2026-09-14", "c": 110}, {"d": "2026-09-21", "c": 99}])
        self.assertEqual([d for d, _ in r], ["2026-09-14", "2026-09-21"])
        self.assertAlmostEqual(r[0][1], 0.10)
        self.assertAlmostEqual(r[1][1], -0.10)

    def test_annualized_vol_known_value(self):
        # 週報酬 +1%／−1% 交替 52 週：樣本標準差 = sqrt(52·0.0001/51)
        rets = [("d%d" % i, 0.01 if i % 2 else -0.01) for i in range(52)]
        v = A.annualized_vol(rets, 52)
        expected = (52 * 0.0001 / 51) ** 0.5 * (52 ** 0.5) * 100
        self.assertAlmostEqual(v["pct"], round(expected, 2), places=2)
        self.assertEqual(v["weeks"], 52)

    def test_constant_growth_has_zero_vol(self):
        rets = [("d", 0.002)] * 60
        self.assertEqual(A.annualized_vol(rets, 52)["pct"], 0.0)

    def test_short_window_is_insufficient_not_computed(self):
        rets = [("d", 0.01)] * 40                          # 52 週視窗要 ≥47
        v = A.annualized_vol(rets, 52)
        self.assertIsNone(v["pct"])
        self.assertIn("資料不足", v["reason"])
        ok = A.annualized_vol([("d", 0.01), ("d", -0.01)] * 24, 52)      # 48 ≥ 47：夠
        self.assertIsNotNone(ok["pct"])

    def test_max_drawdown(self):
        series = pts(closes=[100, 120, 60, 90, 130, 125])
        dd = A.max_drawdown(series)
        self.assertEqual(dd["pct"], -50.0)
        self.assertEqual((dd["peakValue"], dd["troughValue"]), (120, 60))
        self.assertEqual(dd["peakDate"], series[1]["d"])
        self.assertEqual(dd["troughDate"], series[2]["d"])
        self.assertEqual(dd["recoveredDate"], series[4]["d"])

    def test_max_drawdown_not_recovered(self):
        dd = A.max_drawdown(pts(closes=[100, 80, 90]))
        self.assertEqual(dd["pct"], -20.0)
        self.assertIsNone(dd["recoveredDate"])

    def test_current_drawdown(self):
        cd = A.current_drawdown(pts(closes=[100, 200, 150]))
        self.assertEqual(cd["pct"], -25.0)
        self.assertEqual(cd["highValue"], 200)

    def test_correlation_matrix_identity_inverse_and_insufficient(self):
        rets = [0.02 if i % 2 else -0.01 for i in range(199)]              # 有起伏的報酬（常數報酬的相關係數沒有定義）
        ca, ci = [100.0], [100.0]
        for r in rets:
            ca.append(ca[-1] * (1 + r))
            ci.append(ci[-1] * (1 - r))                                       # 每週報酬剛好反號 → 相關係數 −1
        a = pts(n=200, closes=ca)
        b = [dict(p) for p in a]                          # 一模一樣
        inv = pts(n=200, closes=ci)
        short = pts(n=50, closes=ca[:50])
        res, problems = A.correlation_matrix({"a": a, "b": b, "inv": inv, "short": short})
        self.assertEqual(problems, [])
        m = res["matrix"]
        self.assertEqual(m["a"]["a"]["r"], 1.0)
        self.assertEqual(m["a"]["b"]["r"], 1.0)
        self.assertEqual(m["a"]["b"]["n"], 156)
        self.assertLess(m["a"]["inv"]["r"], -0.99)
        self.assertIsNone(m["a"]["short"]["r"])
        self.assertIn("資料不足", m["a"]["short"]["reason"])

    def test_diagonal_not_one_is_shouted(self):
        """對照組：把「對角線必須是 1」的檢查拿掉 → 這一條會紅。"""
        orig = A.pearson
        A.pearson = lambda xs, ys: 0.5
        try:
            _, problems = A.correlation_matrix({"a": pts(n=200)})
        finally:
            A.pearson = orig
        self.assertTrue(problems and "對角線" in problems[0])

    def test_ten_year_window(self):
        self.assertTrue(A.ten_year_window(pts(start="2016-01-04", n=530))["available"])     # 2016-01 → 2026-02，滿 10 年
        self.assertFalse(A.ten_year_window(pts(start="2016-01-04", n=520))["available"])    # 520 週只有 9.97 年
        w = A.ten_year_window(pts(start="2017-01-09", n=508))
        self.assertFalse(w["available"])
        self.assertIn("2027-01", w["reason"])

    def test_build_risk_structure_and_labels(self):
        series = {"gspc": pts(n=300), "fx_usd": pts(n=300), "tw00679b": pts(start="2017-01-09", n=508)}
        by_id = {"gspc": {"name": "S&P", "assetClass": "index", "currency": "USD"},
                 "fx_usd": {"name": "USD/TWD", "assetClass": "fx", "currency": "TWD"},
                 "tw00679b": {"name": "00679B", "assetClass": "bond_etf", "currency": "TWD"}}
        risk, problems = A.build_risk(series, by_id, NOW)
        self.assertEqual(problems, [])
        g = risk["assets"]["gspc"]
        self.assertEqual(g["dataLabel"], "單一來源")
        self.assertEqual(risk["assets"]["fx_usd"]["dataLabel"], "有對照")
        self.assertIn("volatility", g)
        self.assertIsNotNone(g["volatility"]["1y"]["pct"])
        self.assertIsNotNone(g["volatility"]["5y"]["pct"])
        self.assertEqual(g["volatility"]["1y"]["label"], "單一來源")
        self.assertEqual(g["lastBar"], series["gspc"][-1]["d"])
        self.assertTrue(g["lastWeek"].startswith("20"))
        self.assertFalse(risk["assets"]["tw00679b"]["tenYearWindow"]["available"])
        self.assertIn("2027-01", risk["assets"]["tw00679b"]["tenYearWindow"]["reason"])
        self.assertEqual(risk["correlation"]["matrix"]["gspc"]["gspc"]["r"], 1.0)
        self.assertIn("labels", risk)


# --------------------------------------------------------------------------
# 4b. 趨勢（A2a）：日線的 200 日均線與 12 個月價格報酬，放在 risk.json 的 trend；門檻只在 analyze.py 一份
# --------------------------------------------------------------------------


def daily(values, start="2025-01-01", provisional_last=False):
    """假的日線：一天一點，數字一看就是假的（10／20／30）。"""
    d0 = A.parse_day(start)
    out = [{"d": (d0 + timedelta(days=i)).strftime("%Y-%m-%d"), "c": float(v), "dateSource": "x"} for i, v in enumerate(values)]
    if provisional_last and out:
        out[-1]["provisional"] = True
    return out


class TestTrend(unittest.TestCase):
    def test_constants_are_the_only_copy(self):
        self.assertEqual((A.TREND_MA_DAYS, A.TREND_RET_DAYS), (200, 252))
        for rel in ("js/plain.js", "js/card-analysis.js"):
            with io.open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("TREND_MA_DAYS", src, rel)                                           # 前端不另寫一份門檻
            self.assertNotIn("changeOver", src, rel)                                              # 也不自己算報酬

    def test_up_down_and_flat_facts(self):
        """對照組：均線用 199 天、或報酬少算一天 → 這一條會紅。"""
        up = A.trend_of(daily([10] * 252 + [20]))
        self.assertEqual((up["ma200"], up["above"], up["ret12mPct"], up["dist200Pct"]), (10.05, True, 100.0, round((20 / 10.05 - 1) * 100, 4)))
        self.assertEqual((up["days"], up["maDays"], up["retDays"], up["label"]), (253, 200, 252, "單一來源"))
        self.assertEqual(up["from12"], "2025-01-01")
        self.assertEqual(up["from200"], daily([0] * 253)[53]["d"])
        self.assertEqual(up["through"], daily([0] * 253)[-1]["d"])
        self.assertNotIn("reason", up)
        down = A.trend_of(daily([20] * 252 + [10]))
        self.assertEqual((down["ma200"], down["above"], down["ret12mPct"]), (19.95, False, -50.0))
        mixed = A.trend_of(daily([30] + [10] * 251 + [20]))
        self.assertEqual((mixed["above"], round(mixed["ret12mPct"], 2)), (True, -33.33))
        even = A.trend_of(daily([10] * 253))
        self.assertEqual((even["above"], even["dist200Pct"], even["ret12mPct"]), (False, 0.0, 0.0))

    def test_199_and_200_points(self):
        """對照組：門檻 200 改成 199 → 這一條會紅。"""
        t199 = A.trend_of(daily([10] * 199))
        self.assertIsNone(t199["ma200"])
        self.assertEqual(t199["reason"], "資料不足：只有 199 天（200 日均線至少要 200 天、12 個月報酬至少要 253 天）")
        t200 = A.trend_of(daily([10] * 200))
        self.assertEqual(t200["ma200"], 10.0)
        self.assertIsNone(t200["ret12mPct"])
        self.assertIn("只有 200 天", t200["reason"])

    def test_252_and_253_points(self):
        """對照組：12 個月報酬少算一天（253 → 252）→ 這一條會紅。"""
        t252 = A.trend_of(daily([10] * 251 + [20]))
        self.assertIsNone(t252["ret12mPct"])
        self.assertIsNone(t252["from12"])
        self.assertEqual(t252["ma200"], 10.05)
        self.assertIn("只有 252 天", t252["reason"])
        t253 = A.trend_of(daily([10] * 252 + [20]))
        self.assertEqual(t253["ret12mPct"], 100.0)

    def test_provisional_points_are_left_out(self):
        """盤中的暫定點不算：最後一點是 provisional 時，用前一個收盤。對照組：不排除暫定點 → 這一條會紅。"""
        t = A.trend_of(daily([10] * 253 + [99], provisional_last=True))
        self.assertEqual(t["days"], 253)
        self.assertEqual(t["ret12mPct"], 0.0)
        self.assertEqual(t["through"], daily([0] * 253)[-1]["d"])

    def test_bar_is_fixed_insufficient_and_missing_history_says_so(self):
        """對照組：條塊拿自己累積的點去算 → 這一條會紅。"""
        w = World()
        try:
            w.write("history/gold_bar.json", {"points": daily([20] * 300)})
            w.write("history/gold_twd.json", {"points": daily([10] * 252 + [20])})
            out = A.build_trend([{"id": "gold_bar", "type": "bot_gold_bar"}, {"id": "gold_twd", "type": "bot_gold"}, {"id": "nothing", "type": "yahoo"}],
                                w.paths)
        finally:
            w.close()
        self.assertIsNone(out["gold_bar"]["dist200Pct"])
        self.assertEqual(out["gold_bar"]["reason"], "台銀不公布條塊的歷史牌價；本站自己累積的只有 300 個交易日，不夠算 200 日均線與 12 個月報酬")
        self.assertEqual(out["gold_twd"]["ret12mPct"], 100.0)
        self.assertEqual(out["nothing"]["reason"], "資料不足：只有 0 天（200 日均線至少要 200 天、12 個月報酬至少要 253 天）")

    def test_broken_history_is_an_error_not_insufficient(self):
        """Codex 第 3 輪 4501075687：日線檔損毀＝讀不到（第三種狀態），記進錯誤清單；檔不存在照舊是資料不足；點數不足是資料不足。
        對照組：讀不到寫成「只有 0 天」、或沒記進錯誤清單 → 這一條會紅。"""
        w = World()
        try:
            p = os.path.join(w.data, "history", "broken.json")
            with io.open(p, "w", encoding="utf-8") as fh:
                fh.write("{ 這不是 JSON")
            w.write("history/odd.json", {"points": "不是清單"})
            w.write("history/short.json", {"points": daily([10] * 30)})
            problems = []
            out = A.build_trend([{"id": "broken", "type": "yahoo"}, {"id": "odd", "type": "yahoo"},
                                 {"id": "short", "type": "yahoo"}, {"id": "missing", "type": "yahoo"}], w.paths, problems)
        finally:
            w.close()
        b = out["broken"]
        self.assertEqual(b["error"], "日線檔 data/history/broken.json 讀不懂（JSONDecodeError），這一輪算不出趨勢")
        self.assertNotIn("reason", b)
        self.assertIsNone(b["days"])
        for k in ("ma200", "dist200Pct", "above", "ret12mPct", "through"):
            self.assertIsNone(b[k], k)
        self.assertEqual(out["odd"]["error"], "日線檔 data/history/odd.json 格式不對（沒有 points 清單），這一輪算不出趨勢")
        self.assertEqual(problems, ["趨勢 broken：日線檔 讀不懂（JSONDecodeError），這一輪算不出趨勢",
                                    "趨勢 odd：日線檔 格式不對（沒有 points 清單），這一輪算不出趨勢"])
        self.assertNotIn("error", out["short"])
        self.assertIn("只有 30 天", out["short"]["reason"])
        self.assertNotIn("error", out["missing"])                                      # 沒有這個檔：照既有定義是資料不足
        self.assertIn("只有 0 天", out["missing"]["reason"])

    def test_broken_history_reaches_risk_and_status_errors(self):
        """讀不到的日線檔要進 risk.json 的 problems 與 status.json 的 errors；別的面向讀日線的方式不變（load_history_daily 照舊回空清單）。"""
        w = World()
        try:
            fill_world(w)
            with io.open(os.path.join(w.data, "history", "gspc.json"), "w", encoding="utf-8") as fh:
                fh.write("{ 壞掉")
            with redirect_stdout(io.StringIO()):
                status, code = A.run("review", offline=True, now=NOW)
            risk = w.read("analysis/risk.json")
            self.assertEqual(A.load_history_daily("gspc", w.paths), [])
        finally:
            w.close()
        self.assertIn("error", risk["trend"]["gspc"])
        self.assertIn("趨勢 gspc：日線檔 讀不懂（JSONDecodeError），這一輪算不出趨勢", risk["problems"])
        self.assertTrue(any("趨勢 gspc" in e for e in status["errors"]))
        self.assertEqual(code, 2)
        self.assertNotIn("error", risk["trend"]["fx_usd"])

    def test_trend_keys_stay_clear_of_forbidden_names(self):
        from test_analysis_guards import FORBIDDEN_JSON_KEYS
        t = A.trend_of(daily([10] * 253))
        self.assertEqual([k for k in t if k.lower() in FORBIDDEN_JSON_KEYS], [])
        self.assertIn("不含息", A.TREND_NOTE)


class TestTrendDocsMatchConstants(unittest.TestCase):
    """docs/ANALYSIS.md 與名詞解釋寫的天數，跟 analyze.py 的常數相等（Codex 第 1 輪 4500259973）。對照組：文件寫錯一個數字 → 紅。"""

    def read(self, rel):
        with io.open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            return fh.read()

    def test_analysis_md_trend_section(self):
        doc = self.read("docs/ANALYSIS.md")
        sec = doc[doc.index("### 5.12 趨勢"):doc.index("## 6. 呈現原則")]
        ma, ret = A.TREND_MA_DAYS, A.TREND_RET_DAYS
        self.assertIn("%d 日均線＝最近 %d 個收盤的簡單平均" % (ma, ma), sec)
        self.assertIn("現價相對 %d 個交易日前的收盤" % ret, sec)
        self.assertIn("序列不到 %d 點算不出均線、不到 %d 點算不出 12 個月報酬" % (ma, ret + 1), sec)
        self.assertIn("資料不足：只有 N 天（%d 日均線至少要 %d 天、12 個月報酬至少要 %d 天）" % (ma, ma, ret + 1), sec)
        row = [l for l in doc.split("\n") if l.strip().startswith("| 趨勢 | 向上／持平／向下 |")]
        self.assertEqual(len(row), 1)
        self.assertIn("%d 日均線至少 %d 天、12 個月報酬至少 %d 天" % (ma, ma, ret + 1), row[0])
        nums = set(int(x) for x in re.findall(r"(?<![0-9.])(\d{3})(?= ?(?:日|天|點|個))", sec))
        self.assertLessEqual(nums, {ma, ret, ret + 1}, "5.12 裡出現了跟常數對不上的天數：%s" % sorted(nums))

    def test_glossary_numbers(self):
        g = self.read("js/glossary.js")
        self.assertIn("'%d 日均線': '最近 %d 個交易日收盤價的平均。" % (A.TREND_MA_DAYS, A.TREND_MA_DAYS), g)
        self.assertIn("'12 個月報酬': '現價跟 %d 個交易日（大約 12 個月）前的收盤價比" % A.TREND_RET_DAYS, g)


# --------------------------------------------------------------------------
# 5. 拆解
# --------------------------------------------------------------------------

class TestDecompose(unittest.TestCase):
    def test_troy_ounce_conversion(self):
        self.assertAlmostEqual(A.implied_gold_twd_per_gram(3000.0, 32.0), 3000.0 * 32.0 / 31.1035, places=6)
        self.assertEqual(A.GRAMS_PER_TROY_OUNCE, 31.1035)

    def test_gold_same_day_and_previous_day(self):
        gold = [{"d": "2026-09-22", "buy": 4300.0, "sell": 4350.0, "c": 4350.0},
                {"d": "2026-09-23", "buy": 4310.0, "sell": 4360.0, "c": 4360.0}]
        gc = [{"d": "2026-09-21", "c": 4000.0}, {"d": "2026-09-22", "c": 4100.0},
              {"d": "2026-09-23", "c": 4200.0, "provisional": True}]                  # 進行中的不算
        fx = [{"d": "2026-09-22", "spotBuy": 31.4, "spotSell": 31.6, "c": 31.6},
              {"d": "2026-09-23", "spotBuy": 31.5, "spotSell": 31.7, "c": 31.7}]
        out = A.decompose_gold(gold, gc, fx)
        rows = {r["d"]: r for r in out["daily"]}
        r22 = rows["2026-09-22"]
        imp = 4100.0 * 31.5 / 31.1035
        self.assertAlmostEqual(r22["impliedSameDay"], round(imp, 2), places=2)
        self.assertAlmostEqual(r22["residualSameDayPct"], round((4350.0 / imp - 1) * 100, 3), places=3)
        self.assertEqual(r22["gcPrevDate"], "2026-09-21")
        r23 = rows["2026-09-23"]
        self.assertNotIn("impliedSameDay", r23)                                        # 當天的 GC 是進行中，沒有
        self.assertEqual(r23["gcPrevDate"], "2026-09-22")
        self.assertEqual(out["label"], "估算")
        self.assertEqual(out["gramsPerTroyOunce"], 31.1035)

    def test_gold_without_matching_fx_is_skipped(self):
        out = A.decompose_gold([{"d": "2026-09-22", "sell": 4350.0, "buy": 4300.0}], [{"d": "2026-09-22", "c": 4100.0}], [])
        self.assertEqual(out["daily"], [])
        self.assertIn("資料不足", out["summarySameDay"]["reason"])

    def test_live_row_uses_latest_json(self):
        latest = {"assets": {
            "gold_twd": {"status": "ok", "sell": 4400.0, "date": "2026-09-24", "quoteTime": "15:05"},
            "gold_intl": {"status": "ok", "price": 4150.0, "date": "2026-09-24", "fetchedAt": "x"},
            "fx_usd": {"status": "ok", "spotBuy": 31.5, "spotSell": 31.7, "date": "2026-09-23"}}}
        row = A.live_gold_row(latest)
        self.assertAlmostEqual(row["implied"], round(4150.0 * 31.6 / 31.1035, 2), places=2)
        self.assertEqual(row["fxDate"], "2026-09-23")                                   # 匯率是前一天的，照實寫
        self.assertEqual(row["label"], "估算")
        latest["assets"]["fx_usd"]["status"] = "error"
        self.assertIn("reason", A.live_gold_row(latest))

    def test_00646_monthly_decomposition(self):
        # 三個序列各 3 個月：00646 漲 10%、S&P 漲 5%、匯率漲 2%  → combined = 1.05*1.02−1 = 7.1%，殘差 2.9%
        def s(vals):
            return [{"d": d, "c": c} for d, c in vals]
        p646 = s([("2026-06-29", 100.0), ("2026-07-27", 110.0), ("2026-08-31", 110.0)])
        pg = s([("2026-06-29", 1000.0), ("2026-07-27", 1050.0), ("2026-08-31", 1050.0)])
        pf = s([("2026-06-26", 30.0), ("2026-07-31", 30.6), ("2026-08-28", 30.6)])
        out = A.decompose_00646(p646, pg, pf, current_month="2026-09")
        row = out["monthly"][0]
        self.assertEqual(row["month"], "2026-07")
        self.assertAlmostEqual(row["combinedPct"], 7.1, places=3)
        self.assertAlmostEqual(row["residualPct"], 2.9, places=3)
        self.assertEqual(out["monthly"][1]["residualPct"], 0.0)
        self.assertEqual(out["summaryAll"]["months"], 2)
        self.assertEqual(out["label"], "估算")

    def test_current_month_is_excluded_from_00646(self):
        def s(vals):
            return [{"d": d, "c": c} for d, c in vals]
        p = s([("2026-06-29", 100.0), ("2026-07-27", 110.0), ("2026-08-31", 120.0), ("2026-09-14", 130.0)])
        out = A.decompose_00646(p, p, p, current_month="2026-09")
        self.assertEqual([r["month"] for r in out["monthly"]], ["2026-07", "2026-08"])
        out2 = A.decompose_00646(p, p, p)                                   # 沒給當月就全算（測試用）
        self.assertEqual([r["month"] for r in out2["monthly"]], ["2026-07", "2026-08", "2026-09"])

    def test_month_end_uses_last_bar_in_month(self):
        m = A.month_end_closes([{"d": "2026-08-03", "c": 1}, {"d": "2026-08-24", "c": 2}, {"d": "2026-08-31", "c": 3}])
        self.assertEqual(m["2026-08"], ("2026-08-31", 3))


# --------------------------------------------------------------------------
# 6. 白名單、7. status／結束碼／dry-run
# --------------------------------------------------------------------------

class TestPolicy(unittest.TestCase):
    def test_bank_of_taiwan_is_refused_before_any_connection(self):
        f = A.PolicedFetcher(verbose=False)
        with self.assertRaises(net_policy.HostNotAllowed):
            f.get("https://rate.bot.com.tw/xrt")
        with self.assertRaises(net_policy.HostNotAllowed):
            f.get("https://example.com/x.json")
        self.assertEqual(f.count, 0)

    def test_bank_of_taiwan_is_refused_even_if_added_to_the_allowlist(self):
        """第二道保險：就算哪天有人把台銀加進白名單，FORBIDDEN_HOST_PARTS 照樣擋。對照組：把那一條清空 → 這一條紅。"""
        orig = net_policy.ALLOWED_HOSTS
        net_policy.ALLOWED_HOSTS = orig + ("rate.bot.com.tw",)
        try:
            with self.assertRaises(net_policy.HostNotAllowed):
                net_policy.assert_host_allowed("https://rate.bot.com.tw/xrt")
            with self.assertRaises(net_policy.HostNotAllowed):
                A.PolicedFetcher(verbose=False).get("https://rate.bot.com.tw/gold")
        finally:
            net_policy.ALLOWED_HOSTS = orig

    def test_response_hook_refuses_redirect_to_bank_of_taiwan(self):
        class R(object):
            url = "https://rate.bot.com.tw/gold"
            history = []
        with self.assertRaises(net_policy.HostNotAllowed):
            net_policy.response_hook(R())

    def test_sanitize_removes_paths(self):
        s = A.sanitize("讀不到 %s\\data\\x.json 與 C:\\Users\\someone\\secret.txt" % A.ROOT)
        self.assertNotIn(A.ROOT, s)
        self.assertNotIn("someone", s)


class World(object):
    """暫存目錄裡的一個假倉庫。patch=True：把 analyze.py 的路徑常數指過去（跑完指回來）；
    patch=False：常數不動，測試自己把 self.paths 傳給 run(paths=…)（A1-3 的 --out 就是這個用法）。"""

    def __init__(self, patch=True):
        self.tmp = tempfile.mkdtemp(prefix="iw-analyze-")
        self.data = os.path.join(self.tmp, "data")
        for sub in ("history", "history-long", "analysis"):
            os.makedirs(os.path.join(self.data, sub), exist_ok=True)
        self.paths = {"long": os.path.join(self.data, "history-long"), "analysis": os.path.join(self.data, "analysis"),
                      "assets": os.path.join(self.data, "assets.json"), "latest": os.path.join(self.data, "latest.json"),
                      "history": os.path.join(self.data, "history")}
        self.patched = patch
        if patch:
            self.saved = (A.LONG_DIR, A.ANALYSIS_DIR, A.ASSETS_FILE, A.LATEST_FILE, fd.HIST_DIR)
            A.LONG_DIR, A.ANALYSIS_DIR, A.ASSETS_FILE, A.LATEST_FILE, fd.HIST_DIR = (
                self.paths["long"], self.paths["analysis"], self.paths["assets"], self.paths["latest"], self.paths["history"])

    def close(self):
        if self.patched:
            A.LONG_DIR, A.ANALYSIS_DIR, A.ASSETS_FILE, A.LATEST_FILE, fd.HIST_DIR = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, rel, obj):
        p = os.path.join(self.data, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with io.open(p, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False)

    def read(self, rel):
        with io.open(os.path.join(self.data, rel), encoding="utf-8") as fh:
            return json.load(fh)


def kinds_of(assets):
    return dict((t["id"], t["kind"]) for t in A.long_targets(assets))


ASSETS = {"assets": [
    {"id": "gold_cny", "name": "黃金存摺（人民幣）", "group": "貴金屬", "assetClass": "gold_tw", "owner": "local", "type": "bot_gold", "symbol": "CNY", "currency": "CNY"},
    {"id": "fx_cny", "name": "CNY/TWD", "group": "匯率", "assetClass": "fx", "owner": "cloud", "type": "finmind_fx", "cadence": "full", "symbol": "CNY", "currency": "TWD"},
    {"id": "gold_twd", "name": "黃金存摺", "group": "貴金屬", "assetClass": "gold_tw", "owner": "local", "type": "bot_gold", "symbol": "TWD", "currency": "TWD"},
    {"id": "gold_intl", "name": "國際金價", "group": "貴金屬", "assetClass": "commodity", "owner": "cloud", "type": "yahoo", "cadence": "full", "symbol": "GC=F", "currency": "USD"},
    {"id": "gspc", "name": "S&P 500", "group": "海外", "assetClass": "index", "owner": "cloud", "type": "yahoo", "symbol": "^GSPC", "currency": "USD"},
    {"id": "tw00646", "name": "00646", "group": "台股", "assetClass": "index_etf", "owner": "cloud", "type": "twse_stock", "symbol": "00646", "yahooSymbol": "00646.TW", "currency": "TWD"},
    {"id": "fx_usd", "name": "USD/TWD", "group": "匯率", "assetClass": "fx", "owner": "cloud", "type": "finmind_fx", "cadence": "full", "symbol": "USD", "currency": "TWD"},
]}


def fill_world(w, with_gold_intl_daily=True):
    w.write("assets.json", ASSETS)
    for aid in ("gold_intl", "gspc", "tw00646", "fx_usd", "sp500tr", "fx_cny", "usdcny"):
        w.write("history-long/%s.json" % aid, {"id": aid, "points": pts(start="2019-01-07", n=400)})
    bar_days = [(A.parse_day("2026-09-01") + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(0, 12)]
    w.write("history/gold_bar.json", {"points": [{"d": d, "g1000": 4441200.0, "g500": 2224353.0, "g250": 1114313.0, "g100": 447022.0,
                                                   "tael": 167822.0, "c": 4441.2, "dateSource": "quote"} for d in bar_days]})
    days = [(A.parse_day("2026-03-02") + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(0, 200)]
    w.write("history/gold_twd.json", {"points": [{"d": d, "buy": 4300.0, "sell": 4350.0, "c": 4350.0, "dateSource": "quote"} for d in days]})
    if with_gold_intl_daily:
        w.write("history/gold_intl.json", {"points": [{"d": d, "c": 4000.0, "dateSource": "yahoo"} for d in days]})
    w.write("history/fx_usd.json", {"points": [{"d": d, "spotBuy": 31.4, "spotSell": 31.6, "c": 31.6, "dateSource": "finmind"} for d in days]})
    w.write("history/fx_cny.json", {"points": [{"d": d, "spotBuy": 4.708, "spotSell": 4.758, "c": 4.758, "dateSource": "finmind"} for d in days]})
    w.write("history/gold_cny.json", {"points": [{"d": d, "buy": 920.5, "sell": 930.35, "c": 930.35, "dateSource": "chart"} for d in days]})
    w.write("latest.json", {"assets": {
        "gold_twd": {"status": "ok", "sell": 4350.0, "date": days[-1]},
        "gold_intl": {"status": "ok", "price": 4000.0, "date": days[-1]},
        "fx_usd": {"status": "ok", "spotBuy": 31.4, "spotSell": 31.6, "cashBuy": 31.05, "cashSell": 31.95, "date": days[-2]},
        "fx_cny": {"status": "ok", "price": 4.758, "cashBuy": 4.636, "cashSell": 4.798, "date": days[-1]}}})


class TestRunOffline(unittest.TestCase):
    def setUp(self):
        self.w = World()

    def tearDown(self):
        self.w.close()

    def test_offline_run_produces_all_files_and_exit_zero(self):
        fill_world(self.w)
        with redirect_stdout(io.StringIO()):
            status, code = A.run("review", offline=True, now=NOW)
        self.assertEqual(code, 0)
        self.assertTrue(status["ok"])
        self.assertEqual(status["requests"], 0)
        st = self.w.read("analysis/status.json")
        self.assertEqual(st["errors"], [])
        risk = self.w.read("analysis/risk.json")
        self.assertIn("gspc", risk["assets"])
        self.assertEqual(risk["correlation"]["matrix"]["gspc"]["tw00646"]["r"], 1.0)     # 合成序列一模一樣
        dec = self.w.read("analysis/decompose.json")
        self.assertTrue(dec["gold"]["daily"])
        self.assertEqual(dec["gold"]["live"]["fxDate"], dec["gold"]["daily"][-2]["d"])
        self.assertTrue(dec["tw00646"]["monthly"])
        self.assertTrue(any("融資成本" in n for n in dec["gold"]["notes"]))                 # 期貨基差的解釋
        for aid, e in status["longHistory"].items():
            self.assertIn("offline", e["action"])
        self.assertEqual(sorted(risk["trend"]), sorted(a["id"] for a in ASSETS["assets"]))         # A2a：每個標的一筆趨勢
        self.assertEqual(risk["trend"]["gold_twd"]["days"], 200)                                     # 沒有週線長歷史的也有
        self.assertIn("只有 200 天", risk["trend"]["gold_twd"]["reason"])
        self.assertIn("不含息", risk["method"]["trend"])
        self.assertIn("fx_cny", risk["assets"])                                              # A1-6：人民幣有風險列
        self.assertEqual(risk["assets"]["fx_cny"]["dataLabel"], "有對照")
        self.assertNotIn("usdcny", risk["assets"])                                           # 基準序列不進風險表與矩陣
        self.assertNotIn("usdcny", risk["correlation"]["ids"])
        self.assertIn("windows", dec["cny"])
        fx = self.w.read("analysis/fx.json")
        self.assertIn("data/analysis/fx.json", status["produced"])
        self.assertEqual(sorted(fx["currencies"]), ["CNY", "USD"])
        self.assertIn("資料不足", fx["currencies"]["CNY"]["percentiles"]["1y"]["reason"])        # 日線只有 200 點，不到 227
        self.assertIsNotNone(fx["currencies"]["CNY"]["percentiles"]["5y"]["pct"])
        self.assertIn("資料不足", fx["currencies"]["CNY"]["percentiles"]["10y"]["reason"])
        self.assertEqual(fx["backtest"]["label"], "歷史模擬")
        self.assertGreaterEqual(fx["backtest"]["main"]["n"], 1)
        cost = self.w.read("analysis/cost.json")
        self.assertAlmostEqual(cost["goldSpreadCny"]["latest"]["spreadPct"], round(9.85 / 925.425 * 100, 3), places=3)
        self.assertIn("data/analysis/cost.json", status["produced"])
        self.assertTrue(cost["trackingDifference"]["primary"]["available"])
        self.assertEqual(cost["trackingDifference"]["primary"]["benchmark"], "^SP500TR")
        w1 = cost["trackingDifference"]["primary"]["windows"]["1y"]
        self.assertIn("from", w1)
        self.assertIn("through", w1)
        self.assertEqual(cost["premium"]["tw00646"]["status"][:7], "offline")
        self.assertIn("reason", cost["premium"]["tw00646"]["estimated"])                      # 沒累積 → 不顯示中位數
        self.assertEqual(cost["goldSpread"]["summary"]["n"], 200)
        self.assertEqual(cost["barPremium"]["n"], 12)
        self.assertAlmostEqual(cost["barPremium"]["latest"]["rows"][0]["premiumPct"], round((4441.2 / 4350.0 - 1) * 100, 3), places=3)

    def test_missing_gold_intl_daily_is_exit_two_with_error_recorded(self):
        fill_world(self.w, with_gold_intl_daily=False)
        with redirect_stdout(io.StringIO()):
            status, code = A.run("review", offline=True, now=NOW)
        self.assertEqual(code, 2)
        self.assertFalse(status["ok"])
        self.assertTrue(any("gold_intl" in e for e in status["errors"]))
        st = self.w.read("analysis/status.json")
        self.assertFalse(st["ok"])
        self.assertTrue(os.path.exists(os.path.join(self.w.data, "analysis", "risk.json")))       # 風險照樣產出
        dec = self.w.read("analysis/decompose.json")
        self.assertIn("reason", dec["gold"])
        self.assertTrue(dec["tw00646"]["monthly"])

    def test_no_long_history_at_all_is_exit_two_not_a_crash(self):
        self.w.write("assets.json", ASSETS)
        with redirect_stdout(io.StringIO()):
            status, code = A.run("review", offline=True, now=NOW)
        self.assertEqual(code, 2)
        self.assertTrue(any("長歷史" in e for e in status["errors"]))
        self.assertTrue(os.path.exists(os.path.join(self.w.data, "analysis", "status.json")))

    def test_status_has_no_local_paths(self):
        fill_world(self.w, with_gold_intl_daily=False)
        with redirect_stdout(io.StringIO()):
            A.run("review", offline=True, now=NOW)
        with io.open(os.path.join(self.w.data, "analysis", "status.json"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn(self.w.tmp.replace("\\", "/"), text.replace("\\", "/"))
        self.assertNotIn(os.environ.get("USERNAME", "<none>"), text)

    def test_dry_run_writes_nothing_and_sends_nothing(self):
        self.w.write("assets.json", ASSETS)
        with redirect_stdout(io.StringIO()):
            status, code = A.run("review", dry_run=True, now=NOW)
        self.assertEqual(code, 0)
        self.assertEqual(status["requests"], 0)
        self.assertEqual(os.listdir(os.path.join(self.w.data, "analysis")), [])
        self.assertTrue(all("dry-run" in e["action"] for e in status["longHistory"].values()))
        self.assertTrue(any("full" in e["action"] or "整段" in e["action"] for e in status["longHistory"].values()))

    def test_full_backfill_and_incremental_fetch_start_on_a_monday(self):
        """對照組：period1 改回 0 → 這一條會紅（Yahoo 會把週對齊到星期四）。"""
        self.w.write("assets.json", ASSETS)
        stale = pts(start="2019-01-07", n=300)                                  # 最後一根很久以前 → incremental
        self.w.write("history-long/gspc.json", {"id": "gspc", "points": stale})
        with redirect_stdout(io.StringIO()):
            status, _ = A.run("review", dry_run=True, now=NOW)
        full = status["longHistory"]["tw00646"]["action"]
        self.assertIn("period1=345600", full)                                    # 1970-01-05 星期一
        inc = status["longHistory"]["gspc"]["action"]
        p1 = int(inc.split("period1=")[1].split("）")[0].split(";")[0].split("；")[0])
        self.assertEqual(A.parse_day(A.local_day(p1)).weekday(), 0, inc)         # 補抓的起點也是星期一
        self.assertEqual(A.YAHOO_PERIOD1_MONDAY, 345600)
        self.assertEqual(A.local_day(A.YAHOO_PERIOD1_MONDAY), "1970-01-05")

    def test_parse_reports_which_weekday_bars_start_on(self):
        _, info = A.parse_yahoo_weekly(weekly_body(n=60, start="2025-07-07"), NOW_EPOCH)      # 週一
        self.assertEqual(info["dominantWeekday"], "Mon")
        _, info = A.parse_yahoo_weekly(weekly_body(n=60, start="2025-07-10"), NOW_EPOCH)      # 週四
        self.assertEqual(info["dominantWeekday"], "Thu")

    def test_recent_long_history_is_not_refetched(self):
        self.w.write("assets.json", ASSETS)
        recent = pts(start=(NOW.date() - timedelta(days=7 * 9 + 2)).strftime("%Y-%m-%d"), n=10)      # 最後一根 2 天前
        self.w.write("history-long/gspc.json", {"id": "gspc", "points": recent})
        with redirect_stdout(io.StringIO()):
            status, _ = A.run("review", dry_run=True, now=NOW)
        self.assertIn("這週不必抓", status["longHistory"]["gspc"]["action"])


class TestCost(unittest.TestCase):
    """成本：追蹤差（含幣別換算）、折溢價（分母是淨值、預估／確定分開、確定回填前一交易日）、黃金價差、條塊溢價。"""

    def weekly(self, start_v, end_v, n=53, base="2025-09-15", fx=False):
        out = []
        for i in range(n):
            d = (A.parse_day(base) + timedelta(days=7 * i)).strftime("%Y-%m-%d")
            v = start_v + (end_v - start_v) * i / (n - 1.0)
            out.append({"d": d, "spotBuy": v - 0.1, "spotSell": v + 0.1, "c": v + 0.1} if fx else {"d": d, "c": v})
        return out

    def test_tracking_difference_math_with_fx_conversion(self):
        """對照組：把匯率換算拿掉（基準只用美元報酬）→ 這一條會紅。"""
        r = A.tracking_difference(self.weekly(100, 110), self.weekly(1000, 1050), self.weekly(30.0, 30.6, fx=True), 52)
        self.assertEqual(r["weeks"], 52)
        self.assertAlmostEqual(r["r646Pct"], 10.0, places=3)
        self.assertAlmostEqual(r["rFxPct"], 2.0, places=3)                                    # 用的是中價
        self.assertAlmostEqual(r["rBenchTwdPct"], 7.1, places=3)                              # 1.05 × 1.02 − 1
        self.assertAlmostEqual(r["diffPct"], 2.9, places=3)
        self.assertAlmostEqual(r["annualizedDiffPct"], (1.10 / 1.071 - 1) * 100, places=3)
        self.assertEqual(r["from"], "2025-09-15")
        self.assertEqual(r["through"], "2026-09-14")

    def test_tracking_difference_walks_back_up_to_three_weeks_for_the_start(self):
        p646 = self.weekly(100, 110)
        pb = self.weekly(1000, 1050)
        pfx = self.weekly(30.0, 30.6, fx=True)
        del pb[0]                                                                             # 基準少了起點那一週
        r = A.tracking_difference(p646, pb, pfx, 51)
        self.assertNotIn("reason", r)
        self.assertEqual(r["from"], "2025-09-22")

    def test_tracking_difference_insufficient(self):
        r = A.tracking_difference(self.weekly(100, 110, n=10), self.weekly(1000, 1050, n=10), self.weekly(30.0, 30.6, n=10, fx=True), 52)
        self.assertIn("資料不足", r["reason"])

    def test_build_tracking_marks_missing_benchmark(self):
        series = {"tw00646": self.weekly(100, 110), "gspc": self.weekly(1000, 1050), "fx_usd": self.weekly(30.0, 30.6, fx=True)}
        t = A.build_tracking(series)
        self.assertFalse(t["primary"]["available"])
        self.assertIn("sp500tr", t["primary"]["reason"])
        self.assertTrue(t["reference"]["available"])
        self.assertEqual(t["reference"]["label"], "估算")

    def test_parse_all_etf_and_backfill_official_nav_to_previous_trading_day(self):
        """對照組：預估／確定的標籤對調、或官方淨值填到今天而不是前一交易日 → 這一條會紅。"""
        j = {"a1": [{"msgArray": [
            {"a": "00646", "c": 1234, "d": 10, "e": 76.8, "f": 76.42, "g": 0.5, "h": "76.5400", "i": "20260924", "j": "17:00:00"},
            {"a": "00679B", "c": 1, "d": 0, "e": 25.64, "f": 25.6565, "g": -0.06, "h": "未結出", "i": "20260924", "j": "17:00:00"}]}]}
        rec = A.parse_all_etf(j, {"00646", "00679B"})
        self.assertEqual(rec["00646"]["d"], "2026-09-24")
        self.assertEqual(rec["00646"]["prevOfficialNav"], 76.54)
        self.assertIsNone(rec["00679B"]["prevOfficialNav"])                                  # 未結出 → 沒有
        closes = [{"d": "2026-09-22", "c": 76.3, "dateSource": "official"}, {"d": "2026-09-23", "c": 76.6, "dateSource": "official"},
                  {"d": "2026-09-24", "c": 76.8, "dateSource": "intraday", "provisional": True}]
        rows = A.update_nav_rows([], rec["00646"], closes)
        by = dict((r["d"], r) for r in rows)
        self.assertAlmostEqual(by["2026-09-24"]["estPremiumPct"], round((76.8 / 76.42 - 1) * 100, 3), places=3)
        self.assertEqual(by["2026-09-24"]["estTag"], "預估")
        self.assertEqual(by["2026-09-23"]["officialNav"], 76.54)                             # 回填到前一個交易日，不是今天
        self.assertEqual(by["2026-09-23"]["officialClose"], 76.6)
        self.assertAlmostEqual(by["2026-09-23"]["officialPremiumPct"], round((76.6 / 76.54 - 1) * 100, 3), places=3)
        self.assertEqual(by["2026-09-23"]["officialTag"], "確定")
        self.assertNotIn("officialNav", by["2026-09-24"])
        rec2 = dict(rec["00646"], d="2026-09-25", prevOfficialNav=76.7)
        closes2 = closes[:-1] + [{"d": "2026-09-24", "c": 76.8, "dateSource": "official"}]
        rows2 = A.update_nav_rows(rows, rec2, closes2)
        by2 = dict((r["d"], r) for r in rows2)
        self.assertEqual(by2["2026-09-24"]["officialNav"], 76.7)                              # 隔天回填昨天
        self.assertEqual(by2["2026-09-24"]["estTag"], "預估")                                 # 昨天的預估還在
        self.assertEqual(len(rows2), 3)                                                    # 09-23、09-24、09-25
        latest = A.latest_premium_rows(rows2)
        self.assertEqual([x["tag"] for x in latest], ["預估", "確定"])
        self.assertEqual(latest[1]["nav"], 76.7)

    def test_premium_denominator_is_nav(self):
        """對照組：分母改成價格 → 這一條會紅。"""
        self.assertEqual(A.premium_pct(101.0, 100.0), 1.0)
        self.assertEqual(A.premium_pct(99.0, 100.0), -1.0)
        self.assertEqual(A.premium_pct(103.0, 100.0), 3.0)                                    # 用價格當分母會是 2.913
        self.assertIsNone(A.premium_pct(None, 100.0))

    def test_premium_summary_needs_twenty_days(self):
        rows = [{"d": "2026-09-%02d" % (i + 1), "estPremiumPct": 0.5} for i in range(19)]
        self.assertIn("reason", A.premium_summary(rows, "estPremiumPct"))
        rows.append({"d": "2026-09-20", "estPremiumPct": 0.7})
        s = A.premium_summary(rows, "estPremiumPct")
        self.assertEqual(s["n"], 20)
        self.assertEqual(s["medianPct"], 0.5)

    def test_premium_summary_has_quartiles_only_after_twenty_days(self):
        """A1-7：頁面的折溢價狀態要跟自己歷史的第 25／75 百分位比。對照組：兩個百分位對調、或改成取最小最大 → 這一條會紅。"""
        rows = [{"d": "2026-09-%02d" % (i + 1), "officialPremiumPct": round(0.1 * (i + 1), 3)} for i in range(19)]
        short = A.premium_summary(rows, "officialPremiumPct")
        self.assertNotIn("p25Pct", short)                                                     # 不滿 20 天：沒有百分位，頁面顯示「累積中 n/20」
        self.assertNotIn("p75Pct", short)
        rows.append({"d": "2026-09-20", "officialPremiumPct": 2.0})
        s = A.premium_summary(rows, "officialPremiumPct")                                      # 0.1、0.2 … 2.0 共 20 筆
        self.assertEqual(s["p25Pct"], 0.575)                                                   # 位置 19×0.25＝4.75 → 0.5＋0.75×0.1
        self.assertEqual(s["p75Pct"], 1.525)                                                   # 位置 19×0.75＝14.25 → 1.5＋0.25×0.1
        self.assertLess(s["minPct"], s["p25Pct"])
        self.assertLess(s["p25Pct"], s["medianPct"])
        self.assertLess(s["medianPct"], s["p75Pct"])
        self.assertLess(s["p75Pct"], s["maxPct"])
        neg = A.premium_summary([{"d": "2026-09-%02d" % (i + 1), "officialPremiumPct": -0.4 + 0.02 * i} for i in range(21)], "officialPremiumPct")
        self.assertEqual((neg["p25Pct"], neg["medianPct"], neg["p75Pct"]), (-0.3, -0.2, -0.1))  # 折價（負的）一樣由小到大排

    def test_quantile_interpolates_and_handles_edges(self):
        self.assertIsNone(A.quantile([], 0.25))
        self.assertEqual(A.quantile([7.0], 0.25), 7.0)
        self.assertEqual(A.quantile([1.0, 2.0, 3.0, 4.0], 0.5), 2.5)
        self.assertEqual(A.quantile([4.0, 1.0, 3.0, 2.0], 0.0), 1.0)                           # 先排序
        self.assertEqual(A.quantile([4.0, 1.0, 3.0, 2.0], 1.0), 4.0)
        self.assertAlmostEqual(A.quantile([1.0, 2.0, 3.0, 4.0], 0.25), 1.75)

    def test_gold_spread_math(self):
        out = A.gold_spread([{"d": "2026-09-24", "buy": 4330.0, "sell": 4382.0}])
        self.assertAlmostEqual(out["latest"]["spreadPct"], round(52.0 / 4356.0 * 100, 3), places=3)
        self.assertEqual(out["label"], "單一來源")

    def test_bar_premium_math_including_tael(self):
        """對照組：台兩的公克數改壞 → 這一條會紅。"""
        out = A.bar_premium([{"d": "2026-09-24", "g1000": 4441200.0, "tael": 167822.0}], [{"d": "2026-09-24", "sell": 4382.0}])
        rows = dict((r["spec"], r) for r in out["latest"]["rows"])
        self.assertAlmostEqual(rows["1 公斤"]["premiumPct"], round((4441.2 / 4382.0 - 1) * 100, 3), places=3)
        self.assertAlmostEqual(rows["金鑽 1 台兩"]["perGram"], round(167822.0 / 37.5, 2), places=2)
        self.assertAlmostEqual(rows["金鑽 1 台兩"]["premiumPct"], round((167822.0 / 37.5 / 4382.0 - 1) * 100, 3), places=3)
        self.assertEqual(out["n"], 1)

    def test_tpex_dates_get_a_year(self):
        today = A.parse_day("2026-09-25")
        self.assertEqual(A.tpex_dates_with_year(["08/11", "09/25", "12/30", "x"], today), ["2026-08-11", "2026-09-25", "2025-12-30", None])

    def test_all_etf_fetch_uses_production_headers_and_records_status(self):
        seen = {}

        class F(object):
            count = 1
            def get(self, url, **kw):
                seen["url"], seen["headers"] = url, kw.get("headers")
                return {"a1": [{"msgArray": [{"a": "00646", "e": 76.8, "f": 76.42, "h": "76.54", "i": "20260924", "j": "17:00"},
                                             {"a": "00679B", "e": 25.64, "f": 25.6565, "h": "25.5407", "i": "20260924", "j": "17:00"}]}]}
        w = World()
        try:
            w.write("assets.json", ASSETS)
            problems = []
            out = A.build_premium(F(), False, w.paths, problems, NOW)
            self.assertEqual(seen["headers"]["Referer"], "https://mis.twse.com.tw/stock/index.jsp")
            self.assertEqual(out["tw00646"]["status"][:2], "接了")
            self.assertTrue(os.path.exists(os.path.join(w.data, "analysis", "nav", "tw00646.json")))
            self.assertEqual(out["tw00646"]["latest"][0]["tag"], "預估")
            self.assertEqual(problems, [])
        finally:
            w.close()

    def test_blocked_all_etf_is_reported_not_faked(self):
        class F(object):
            count = 1
            session = None
            def get(self, url, **kw):
                raise fd.FetchError("HTTP 502")
            def _wait(self, host, delay):
                pass
        w = World()
        try:
            w.write("assets.json", ASSETS)
            problems = []
            orig = A.fetch_tpex_30d
            A.fetch_tpex_30d = lambda f, today: {"title": "櫃買 30 日（僅 30 日）", "n": 30, "medianPct": -0.4}
            try:
                out = A.build_premium(F(), False, w.paths, problems, NOW)
            finally:
                A.fetch_tpex_30d = orig
            self.assertEqual(out["tw00646"]["status"], "未接（來源在雲端被擋）")
            self.assertEqual(out["tw00679b"]["status"], "僅 30 日")
            self.assertTrue(problems)
        finally:
            w.close()


class TestPathsDict(unittest.TestCase):
    """A1-3 預留：run(paths=…) 把所有讀寫指到別的地方，模組常數不動（--out <倉庫外> 就是這樣用）。"""

    def test_run_with_explicit_paths_writes_only_there(self):
        w = World(patch=False)
        try:
            fill_world(w)
            with redirect_stdout(io.StringIO()):
                status, code = A.run("review", offline=True, now=NOW, paths=w.paths)
            self.assertEqual(code, 0)
            for name in ("status.json", "risk.json", "decompose.json", "cost.json"):
                self.assertTrue(os.path.exists(os.path.join(w.data, "analysis", name)), name)
            self.assertEqual(A.ANALYSIS_DIR, os.path.join(A.DATA_DIR, "analysis"))           # 模組常數沒被動
            risk = w.read("analysis/risk.json")
            self.assertEqual(risk["generatedAt"], A.iso(NOW))
        finally:
            w.close()


def fx_weekly(values, start="2013-01-04"):
    d0 = A.parse_day(start)
    return [{"d": (d0 + timedelta(days=7 * i)).strftime("%Y-%m-%d"), "c": v, "spotSell": v, "spotBuy": round(v - 0.05, 4), "dateSource": "finmind"}
            for i, v in enumerate(values)]


class TestFx(unittest.TestCase):
    """A1-6：位置、成本、規則表、回測（不偷看未來、保底、裁決）、人民幣拆解。"""

    def test_percentile_is_share_of_window_not_above_the_value(self):
        self.assertEqual(A.percentile_of(5, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), 50.0)
        self.assertEqual(A.percentile_of(11, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), 100.0)
        self.assertEqual(A.percentile_of(0.5, [1, 2, 3]), 0.0)
        self.assertIsNone(A.percentile_of(None, [1, 2, 3]))
        self.assertIsNone(A.percentile_of(1, []))

    def test_rule_table_and_its_boundaries(self):
        """對照組：規則表對應改壞（< 20% 給 60%）→ 這一條會紅。"""
        got = [(x, A.fx_rule(x)["ratioPct"]) for x in (0, 19.9, 20, 39.9, 40, 59.9, 60, 80, 80.1, 100)]
        self.assertEqual(got, [(0, 100), (19.9, 100), (20, 60), (39.9, 60), (40, 40), (59.9, 40), (60, 20), (80, 20), (80.1, 0), (100, 0)])
        self.assertIsNone(A.fx_rule(None))
        self.assertEqual([(r["bucket"], r["ratioPct"]) for r in A.FX_RULE_TABLE],
                         [("< 20%", 100), ("20–40%", 60), ("40–60%", 40), ("60–80%", 20), ("> 80%", 0)])
        for x in (5, 25, 45, 65, 95):
            self.assertIn(A.fx_rule(x)["bucket"], [r["bucket"] for r in A.FX_RULE_TABLE])

    def test_one_year_position_needs_227_points(self):
        mk = lambda n: [{"d": "2025-%03d" % i, "c": 4.0 + i * 0.001} for i in range(n)]        # noqa: E731
        self.assertIn("資料不足", A.fx_position(mk(226), A.FX_DAILY_WINDOW, A.FX_MIN_DAILY)["reason"])
        ok = A.fx_position(mk(227), A.FX_DAILY_WINDOW, A.FX_MIN_DAILY)
        self.assertEqual(ok["pct"], 100.0)
        self.assertEqual((ok["low"], ok["high"]), (4.0, 4.226))
        self.assertEqual(A.FX_MIN_DAILY, 227)                                                # 跟 js/indicators.js 同一個數字

    def test_weekly_position_compares_the_latest_daily_value(self):
        weekly = fx_weekly([4.0 + 0.001 * i for i in range(300)])
        pos = A.fx_position(weekly, 260, 234, current={"d": "2026-09-24", "c": 4.1})
        self.assertEqual(pos["valueDate"], "2026-09-24")
        self.assertEqual(pos["value"], 4.1)
        self.assertEqual(pos["n"], 260)
        self.assertEqual(pos["through"], weekly[-1]["d"])
        self.assertAlmostEqual(pos["pct"], round(62 / 261.0 * 100, 1), places=1)              # 視窗 4.040～4.299，≤4.1 的有 61 根，加上自己

    def test_costs_keep_cash_and_spot_apart(self):
        """對照組：現鈔與即期欄位對調 → 這一條會紅。"""
        daily = [{"d": "2026-09-%02d" % (i + 1), "spotBuy": 4.708, "spotSell": 4.758, "c": 4.758} for i in range(24)]
        c = A.fx_costs(daily, {"cashBuy": 4.636, "cashSell": 4.798, "date": "2026-09-24"})
        self.assertAlmostEqual(c["spot"]["spreadPct"], round(0.05 / 4.733 * 100, 3), places=3)
        self.assertAlmostEqual(c["cash"]["spreadPct"], round(0.162 / 4.717 * 100, 3), places=3)
        self.assertAlmostEqual(c["cashVsSpot"]["pct"], round((4.798 / 4.758 - 1) * 100, 3), places=3)
        self.assertEqual((c["spot"]["d"], c["cash"]["d"]), ("2026-09-24", "2026-09-24"))
        self.assertIn("資料不足", c["spotSpread1y"]["reason"])                                  # 只有 24 天
        self.assertEqual(c["note"], "網銀或大額換匯的優惠不在計算內")
        stale = A.fx_costs(daily, {"cashBuy": 4.636, "cashSell": 4.798, "date": "2026-09-23"})
        self.assertIn("不是同一天", stale["cashVsSpot"]["reason"])                              # 日期對不上就不硬算
        self.assertIn("資料不足", A.fx_costs(daily, {})["cash"]["reason"])

    def test_gold_cny_spread_formula(self):
        """對照組：人民幣價差公式改壞 → 這一條會紅。"""
        out = A.gold_spread([{"d": "2026-09-24", "buy": 920.5, "sell": 930.35}], source="gold_cny")
        self.assertAlmostEqual(out["latest"]["spreadPct"], round(9.85 / 925.425 * 100, 3), places=3)
        self.assertIn("gold_cny.json", out["notes"][0])

    def test_backtest_percentile_never_looks_ahead(self):
        """對照組：用決策日之後的資料算百分位 → 這一條會紅。"""
        past = [4.0 + 0.002 * (i % 50) for i in range(300)]                                  # 過去：4.000～4.098 來回
        future = [9.0] * 120                                                                 # 未來：整段跳到 9
        ws = fx_weekly(past + future)
        i = 299
        ws[i]["c"] = 4.099                                                                   # 決策日是到當時為止的最高價
        self.assertEqual(A.decision_percentile(ws, i), 100.0)                                # 只看過去：第 100 百分位
        self.assertEqual(A.fx_rule(A.decision_percentile(ws, i))["ratioPct"], 0)             # 偷看未來的話會變成低百分位、整月額度
        self.assertIsNone(A.decision_percentile(ws, 232))                                    # 不夠 234 根不當決策日
        self.assertIsNotNone(A.decision_percentile(ws, 233))
        self.assertEqual(A.decision_percentile(ws, 260), A.percentile_of(ws[260]["c"], [p["c"] for p in ws[1:261]]))

    def test_monthly_decisions_take_the_first_bar_of_each_month(self):
        ws = fx_weekly([4.0] * 12, start="2026-01-02")
        self.assertEqual([ws[i]["d"] for i in A.monthly_decisions(ws)], ["2026-01-02", "2026-02-06", "2026-03-06"])

    def cyc(self, n=560):
        import math as _m
        return fx_weekly([round(4.5 + 0.4 * _m.sin(i / 20.0), 4) for i in range(n)])

    def test_pool_quota_is_the_larger_of_rule_and_floor_but_never_more_than_the_pool(self):
        """對照組：本月額度可以超過池子（把上限拿掉）→ 這一條會紅。"""
        self.assertEqual(A.fx_pool_quota(0.6, 10.0, 2.0), 6.0)                                # 規則額度比較大
        self.assertEqual(A.fx_pool_quota(0.2, 10.0, 5.0), 5.0)                                # 保底比較大
        self.assertEqual(A.fx_pool_quota(0.0, 10.0, 0.0), 0.0)                                # 觀望、沒有保底
        self.assertEqual(A.fx_pool_quota(1.0, 10.0, 0.0), 10.0)
        self.assertEqual(A.fx_pool_quota(0.5, 10.0, 50.0), 10.0)                              # 保底比池子大：最多就是整個池子
        self.assertEqual(A.fx_pool_quota(1.0, 0.0, 3.0), 0.0)                                 # 池子是空的就沒得換
        self.assertEqual(A.fx_pool_quota(0.6, -5.0, 3.0), 0.0)

    def test_pool_carries_unspent_budget_to_later_months(self):
        """預算池的意思：貴的時候少換，沒換的錢留著，便宜的時候一次多換。對照組：規則比例乘月預算而不是乘池子 → 這一條會紅。"""
        self.assertEqual(A.fx_pool_plan([1.0, 1.0, 1.0]), [1.0, 1.0, 1.0])                     # 每個月都在最低那一檔：跟固定分批一樣
        self.assertEqual(A.fx_pool_plan([0.0, 0.0, 1.0, 0.0], with_floor=False), [0.0, 0.0, 3.0, 0.0])   # 觀望兩個月，第三個月把累積的一次換掉
        self.assertEqual(A.fx_pool_plan([0.0, 0.0, 0.0], with_floor=False), [0.0, 0.0, 0.0])
        half = A.fx_pool_plan([0.5, 0.5, 0.5], with_floor=False)
        self.assertEqual([round(x, 4) for x in half], [0.5, 0.75, 0.875])                      # 池子依序是一個、一個半、一又四分之三個月預算，各換一半
        self.assertEqual(A.fx_pool_plan([0.4, 0.4], with_floor=False, budget=10.0), [4.0, 6.4])

    def test_floor_is_pool_over_remaining_months_and_empties_the_pool_by_the_deadline(self):
        """對照組：期限保底拿掉 → 這一條會紅。規則比例一路是 0（觀望）時，保底要讓池子在期限前換完。"""
        plan = A.fx_pool_plan([0.0, 0.0, 0.0, 0.0])
        self.assertEqual([round(x, 5) for x in plan], [0.25, 0.58333, 1.08333, 2.08333])       # 1÷4、1.75÷3、2.16667÷2、2.08333÷1
        self.assertAlmostEqual(sum(plan), 4.0, places=9)
        mixed = A.fx_pool_plan([0.2, 1.0, 0.0, 0.6, 0.0, 0.4])
        self.assertEqual([round(x, 5) for x in mixed], [0.2, 1.8, 0.25, 1.05, 0.85, 1.85])
        self.assertAlmostEqual(sum(mixed), 6.0, places=9)                                     # 不管規則怎麼說，期限到了一定換完

    def test_backtest_b_always_finishes_and_ties_when_prices_never_move(self):
        r = A.fx_backtest(fx_weekly([4.5] * 560))
        self.assertGreater(r["n"], 10)
        self.assertEqual(r["model"], "預算池")
        self.assertEqual(r["finishedSharePct"], 100.0)                                        # B 加保底：每個視窗都在期限前換完
        self.assertEqual((r["winSharePct"], r["tieSharePct"], r["medianImprovePct"]), (0.0, 100.0, 0.0))   # 價格不動，怎麼換都一樣
        self.assertEqual(r["medianRateA"], r["medianRateB"])

    def test_backtest_b_has_room_to_move_and_can_lose(self):
        """預算池讓 B 真的跟 A 不一樣：來回震盪時有機會換得比較便宜；一路上漲時把錢拖到後面，反而換得比較貴。"""
        r = A.fx_backtest(self.cyc())
        self.assertGreater(r["n"], 10)
        self.assertEqual(r["finishedSharePct"], 100.0)
        self.assertLess(r["tieSharePct"], 100.0)
        self.assertGreater(r["bestImprovePct"], 0.0)
        up = A.fx_backtest(fx_weekly([4.0 + 0.001 * i for i in range(560)]))                  # 一路創新高：每個決策日都是第 100 百分位（觀望）
        self.assertEqual(up["finishedSharePct"], 100.0)
        self.assertEqual(up["winSharePct"], 0.0)
        self.assertLess(up["worstImprovePct"], 0.0)                                           # 只靠保底，越換越後面、越換越貴
        self.assertEqual(up["pure"]["notDoneSharePct"], 100.0)                                # 純 B 一毛都沒換
        self.assertEqual(up["pure"]["medianSpentSharePct"], 0.0)
        self.assertIsNone(up["pure"]["medianRate"])
        down = A.fx_backtest(fx_weekly([6.0 - 0.001 * i for i in range(560)]))                # 一路創新低：每個決策日都在最低那一檔（池子全換）
        self.assertEqual(down["tieSharePct"], 100.0)                                          # 每個月把池子換光＝每月換一個月預算，跟 A 一樣
        self.assertEqual(down["pure"]["notDoneSharePct"], 0.0)

    def test_big_wins_are_grouped_by_the_day_of_their_biggest_conversion(self):
        """對照組：不管資料、一律說是同一次事件；或門檻用錯 → 這一條會紅。"""
        mk = lambda start, imp, day: {"from": start, "improvePct": imp, "bigDay": day}          # noqa: E731
        same = A.fx_big_wins([mk("2022-07", 0.6, "2025-05-02"), mk("2022-08", 1.2, "2025-05-02"), mk("2022-09", 0.49, "2024-01-05"),
                              mk("2022-10", 0.5, "2025-05-02"), mk("2022-11", -0.1, "2023-06-02")])
        self.assertEqual((same["n"], same["sameEvent"], same["thresholdPct"]), (3, True, 0.5))   # 剛好 0.5 也算；0.49 不算
        self.assertEqual(same["events"], [{"d": "2025-05-02", "month": "2025-05", "windows": 3}])
        self.assertEqual((same["firstWindow"], same["lastWindow"]), ("2022-07", "2022-10"))
        two = A.fx_big_wins([mk("2019-01", 0.9, "2020-03-06"), mk("2022-07", 0.6, "2025-05-02"), mk("2022-08", 0.7, "2025-05-02")])
        self.assertEqual((two["n"], two["sameEvent"]), (3, False))
        self.assertEqual([(e["month"], e["windows"]) for e in two["events"]], [("2025-05", 2), ("2020-03", 1)])   # 視窗多的排前面
        none = A.fx_big_wins([mk("2019-01", 0.1, "2020-03-06"), mk("2019-02", None, "2020-03-06")])
        self.assertEqual((none["n"], none["events"], none["sameEvent"]), (0, [], False))
        self.assertNotIn("firstWindow", none)
        self.assertEqual(A.fx_biggest_index([0.2, 1.8, 0.25, 1.8]), 1)                             # 一樣多取最早的
        self.assertEqual(A.fx_biggest_index([3.0, 1.0]), 0)
        self.assertIsNone(A.fx_biggest_index([]))

    def test_backtest_reports_where_the_big_wins_come_from(self):
        r = A.fx_backtest(self.cyc())
        b = r["bigWins"]
        self.assertEqual(b["thresholdPct"], A.FX_DECISION_MEDIAN)
        self.assertEqual(sum(e["windows"] for e in b["events"]), b["n"])
        self.assertLessEqual(b["n"], r["n"])
        self.assertEqual(b["sameEvent"], len(b["events"]) == 1)
        flat = A.fx_backtest(fx_weekly([4.5] * 560))
        self.assertEqual((flat["bigWins"]["n"], flat["bigWins"]["events"]), (0, []))               # 價格不動：沒有任何一個視窗贏得多

    def test_pure_b_is_listed_apart_and_often_does_not_finish(self):
        r = A.fx_backtest(self.cyc())
        self.assertGreater(r["pure"]["notDoneSharePct"], 0.0)                                 # 純 B 常常換不完
        self.assertLess(r["pure"]["medianSpentSharePct"], 100.0)
        self.assertIn("不能直接比", r["pure"]["note"])
        short = A.fx_backtest(fx_weekly([4.5] * 250))
        self.assertEqual(short["n"], 0)
        self.assertIn("資料不足", short["reason"])

    def test_decision_thresholds_are_fixed(self):
        self.assertEqual(A.fx_decide({"n": 10, "winSharePct": 55.0, "medianImprovePct": 0.5})["default"], "B")
        self.assertEqual(A.fx_decide({"n": 10, "winSharePct": 54.9, "medianImprovePct": 3.0})["default"], "A")
        self.assertEqual(A.fx_decide({"n": 10, "winSharePct": 90.0, "medianImprovePct": 0.49})["default"], "A")
        self.assertEqual(A.fx_decide({"n": 0})["default"], "A")
        self.assertEqual(A.fx_decide(None)["word"], "固定分批")

    def test_backtest_block_says_the_windows_overlap(self):
        b = A.build_backtest(self.cyc(), NOW)
        self.assertEqual(b["label"], "歷史模擬")
        self.assertEqual(b["model"], "預算池")
        self.assertTrue(any("重疊" in n and "不是獨立樣本" in n for n in b["notes"]))
        self.assertNotIn("sensitivity", b)                                                    # 舊模型的對照列已經拿掉
        self.assertNotIn("pace", b["main"])
        self.assertIn("池子", b["method"]["B"])
        self.assertIn("池子", b["method"]["pool"])
        self.assertEqual(b["decision"], A.fx_decide(b["main"]))                               # 裁決只看主要比較
        flat = A.build_backtest(fx_weekly([4.5] * 560), NOW)
        self.assertEqual(flat["decision"]["default"], "A")                                    # 全部平手 → 沒過門檻 → 預設固定分批

    def test_backtest_recomputed_on_monday_and_reused_otherwise(self):
        w = World()
        try:
            fill_world(w)
            monday = datetime(2026, 9, 21, 15, 35, tzinfo=A.TPE)
            tuesday = datetime(2026, 9, 22, 15, 35, tzinfo=A.TPE)
            series = {"fx_usd": self.cyc(), "fx_cny": self.cyc()}
            fx1 = A.build_fx(series, monday, [], w.paths)
            self.assertEqual(fx1["backtest"]["computedOn"], "2026-09-21")
            self.assertNotIn("reused", fx1["backtest"])
            A.write_json(os.path.join(w.paths["analysis"], "fx.json"), fx1)
            fx2 = A.build_fx(series, tuesday, [], w.paths)
            self.assertTrue(fx2["backtest"]["reused"])
            self.assertEqual(fx2["backtest"]["computedOn"], "2026-09-21")                    # 算的日期照實寫
            self.assertEqual(fx2["backtest"]["reusedOn"], "2026-09-22")
            self.assertEqual(fx2["backtest"]["main"], fx1["backtest"]["main"])
        finally:
            w.close()

    def test_results_from_an_older_model_are_never_reused(self):
        """對照組：不核對模型就沿用上一次的結果 → 這一條會紅。"""
        w = World()
        try:
            fill_world(w)
            tuesday = datetime(2026, 9, 22, 15, 35, tzinfo=A.TPE)
            series = {"fx_usd": self.cyc(), "fx_cny": self.cyc()}
            stale = {"backtest": {"computedOn": "2026-09-21", "main": {"n": 76, "winSharePct": 0.0, "medianImprovePct": 0.0}}}   # 沒有 model：舊模型算的
            A.write_json(os.path.join(w.paths["analysis"], "fx.json"), stale)
            fx = A.build_fx(series, tuesday, [], w.paths)
            self.assertNotIn("reused", fx["backtest"])
            self.assertEqual(fx["backtest"]["model"], "預算池")
            self.assertEqual(fx["backtest"]["computedOn"], "2026-09-22")
            self.assertEqual(fx["rules"]["appliesTo"][:3], "預算池")
            # 模型一樣、但格式是舊的（沒有「贏得多的視窗來自哪裡」那一段）：一樣不沿用
            older = {"backtest": {"computedOn": "2026-09-21", "model": "預算池", "main": {"n": 76, "winSharePct": 89.5, "medianImprovePct": 0.089}}}
            A.write_json(os.path.join(w.paths["analysis"], "fx.json"), older)
            fx2 = A.build_fx(series, tuesday, [], w.paths)
            self.assertNotIn("reused", fx2["backtest"])
            self.assertEqual(fx2["backtest"]["schema"], A.FX_BACKTEST_SCHEMA)
            self.assertIn("bigWins", fx2["backtest"]["main"])
            A.write_json(os.path.join(w.paths["analysis"], "fx.json"), fx2)
            fx3 = A.build_fx(series, tuesday, [], w.paths)
            self.assertTrue(fx3["backtest"]["reused"])                                        # 模型與格式都對得上才沿用
        finally:
            w.close()

    def test_decompose_cny_math(self):
        n = 200
        usd = fx_weekly([30.0 + 3.0 * i / (n - 1.0) for i in range(n)], start="2022-01-07")     # 美元對台幣 +10%
        x = [{"d": p["d"], "c": 7.0 + 0.7 * i / (n - 1.0)} for i, p in enumerate(usd)]        # 美元對人民幣 +10%
        cny = [dict(p, c=round(u["c"] / xx["c"], 6), spotSell=round(u["c"] / xx["c"], 6), spotBuy=None)
               for p, u, xx in zip(fx_weekly([0] * n, start="2022-01-07"), usd, x)]
        for p in usd:
            p["spotBuy"] = None                                                              # 讓中價＝c，數字好算
        out = A.decompose_cny(cny, usd, x)
        self.assertEqual(out["label"], "估算")
        self.assertAlmostEqual(out["summary52"]["medianPct"], 0.0, places=2)
        w3 = out["windows"]["3y"]
        self.assertAlmostEqual(w3["rCnyTwdPct"], w3["combinedPct"], places=2)
        self.assertAlmostEqual(w3["residualPct"], 0.0, places=2)
        with self.assertRaises(A.AnalyzeError):
            A.decompose_cny(cny[:30], usd[:30], x[:30])

    def test_fx_json_carries_the_fixed_notes_and_no_personal_fields(self):
        w = World()
        try:
            fill_world(w)
            fx = A.build_fx({"fx_usd": self.cyc(), "fx_cny": self.cyc()}, NOW, [], w.paths)
            text = json.dumps(fx, ensure_ascii=False)
            for note in ("網銀或大額換匯的優惠不在計算內", "人民銀行每日中間價", "未經實盤驗證"):
                self.assertIn(note, text)
            plain = text
            for phrase in ("預算池", "月預算", "累積的預算"):                                     # 方法說明會講到這幾個詞，但沒有任何金額
                plain = plain.replace(phrase, "")
            for word in ("budget", "Budget", "target", "conver" + "ted", "start" + "Month", "預算", "已換"):
                self.assertNotIn(word, plain.replace("已經換掉的台幣", ""))
            self.assertIsNone(re.search(r"(預算|池子|已換|目標)[^，。；）」]{0,6}?\d", text.replace("預算池（到", "")))   # 這幾個詞後面不會緊接著數字
            self.assertEqual(fx["rules"]["table"], A.FX_RULE_TABLE)
        finally:
            w.close()


class FakeFetcher(object):
    """給 adhoc 用的假連線：回固定的 Yahoo 回應或丟 FetchError；只數請求。"""

    def __init__(self, body=None, error=None):
        self.body, self.error, self.count, self.urls = body, error, 0, []

    def get(self, url, **kw):
        self.count += 1
        self.urls.append(url)
        if self.error:
            raise fd.FetchError(self.error)
        return self.body


def adhoc_body(n=300, currency="GBp", base=8000.0, name="Fake Tracker"):
    start = monday((NOW - timedelta(weeks=n + 1)).strftime("%Y-%m-%d"))
    return weekly_body(n=n, start=start, closes=[base + i for i in range(n)], currency=currency, name=name)


class TestAdhoc(unittest.TestCase):
    """A1-3 試算：代號與結果只寫到 --out（倉庫外）；便士 ÷100；查無就明確失敗；index.json；status 也在 out。
    fixture 代號一律 FAKE 開頭。"""

    def setUp(self):
        self.w = World(patch=False)
        fill_world(self.w)
        self.out = tempfile.mkdtemp(prefix="iw-adhoc-out-")

    def tearDown(self):
        A.WRITE_ROOTS = None
        self.w.close()
        shutil.rmtree(self.out, ignore_errors=True)

    def run_adhoc(self, symbol="FAKE.L", currency="GBp", n=300, error=None, cls="index_etf", er="0.07", out=None, now=NOW):
        f = FakeFetcher(body=adhoc_body(n=n, currency=currency), error=error)
        with redirect_stdout(io.StringIO()):
            status, code = A.adhoc_run(symbol, cls, er, out or self.out, now=now, fetcher=f, paths=self.w.paths)
        return status, code, f

    def result(self, symbol="FAKE.L", day=None):
        p = os.path.join(self.out, symbol, (day or NOW.strftime("%Y-%m-%d")) + ".json")
        with io.open(p, encoding="utf-8") as fh:
            return json.load(fh)

    def test_pence_divided_files_written_index_updated(self):
        """對照組：便士 ÷100 拿掉 → 這一條會紅。"""
        status, code, f = self.run_adhoc()
        self.assertEqual(code, 0, status)
        self.assertEqual(f.count, 1)
        self.assertIn("FAKE.L", f.urls[0])
        self.assertIn("period1=345600", f.urls[0])
        day = NOW.strftime("%Y-%m-%d")
        r = self.result()
        self.assertEqual(r["currency"], "GBP")
        self.assertIn("便士", r["priceUnitNote"])
        self.assertAlmostEqual(r["risk"]["currentDrawdown"]["lastValue"], 82.99, places=4)          # 8299 便士 → 82.99 英鎊
        self.assertEqual(r["expenseRatio"], {"pct": 0.07, "label": "使用者輸入"})
        self.assertEqual(r["runDate"], day)
        self.assertEqual(r["dataThrough"], r["risk"]["currentDrawdown"]["dataThrough"])
        self.assertIsNotNone(r["risk"]["volatility"]["1y"]["pct"])
        self.assertLessEqual(len(r["correlation"]["top"]), 3)
        rs = [x["r"] for x in r["correlation"]["all"]]
        self.assertEqual(rs, sorted(rs, reverse=True))
        self.assertIn("資料不足", r["valuation"]["reason"])
        self.assertIn("資料不足", r["premium"]["reason"])
        self.assertIn("稅務", r["notes"][0])
        self.assertEqual(r["name"], "Fake Tracker")
        with io.open(os.path.join(self.out, "index.json"), encoding="utf-8") as fh:
            idx = json.load(fh)
        self.assertEqual(idx["symbols"]["FAKE.L"]["latest"], "FAKE.L/%s.json" % day)
        self.assertEqual(idx["symbols"]["FAKE.L"]["currency"], "GBP")
        self.assertEqual(idx["symbols"]["FAKE.L"]["dataThrough"], r["dataThrough"])
        with io.open(os.path.join(self.out, "status.json"), encoding="utf-8") as fh:
            st = json.load(fh)
        self.assertTrue(st["ok"])
        self.assertEqual(st["requests"], 1)
        self.assertEqual(st["mode"], "adhoc")

    def test_usd_and_pounds_are_not_divided(self):
        """對照組：把 GBP（英鎊）也當成便士 → 這一條會紅。"""
        for cur in ("USD", "GBP"):
            status, code, _ = self.run_adhoc(symbol="FAKE2", currency=cur)
            self.assertEqual(code, 0, status)
            r = self.result("FAKE2")
            self.assertEqual(r["currency"], cur)
            self.assertIsNone(r["priceUnitNote"])
            self.assertAlmostEqual(r["risk"]["currentDrawdown"]["lastValue"], 8299.0, places=4)

    def test_out_inside_repo_is_refused_before_any_network(self):
        """對照組：拿掉「--out 不可以在倉庫裡」的檢查 → 這一條會紅。"""
        inside = os.path.join(A.ROOT, "data", "adhoc-should-never-exist")
        status, code, f = self.run_adhoc(out=inside)
        self.assertEqual(code, 2)
        self.assertEqual(f.count, 0)                                                         # 連網之前就擋
        self.assertFalse(os.path.exists(inside))
        self.assertTrue(any("--out" in e for e in status["errors"]), status["errors"])
        self.assertIsNone(A.WRITE_ROOTS)

    def test_write_guard_refuses_anything_outside_out(self):
        """對照組：讓寫檔函式略過允許清單 → 這一條會紅。"""
        A.WRITE_ROOTS = [self.out]
        try:
            with self.assertRaises(A.WriteRefused):
                A.write_json(os.path.join(A.ANALYSIS_DIR, "adhoc-guard-test.json"), {"x": 1})
            with self.assertRaises(A.WriteRefused):
                A.save_long("adhocguard", {"id": "adhocguard"}, [{"d": "2026-09-14", "c": 1.0}], paths=A.default_paths())
            with self.assertRaises(A.WriteRefused):
                A.save_nav("adhocguard", "X", [], paths=A.default_paths())
            A.write_json(os.path.join(self.out, "ok.json"), {"x": 1})                        # out 底下可以
            self.assertFalse(os.path.exists(os.path.join(A.ANALYSIS_DIR, "adhoc-guard-test.json")))
            self.assertFalse(os.path.exists(os.path.join(A.LONG_DIR, "adhocguard.json")))
        finally:
            A.WRITE_ROOTS = None

    def test_unknown_symbol_fails_loudly_without_any_result_file(self):
        """對照組：查無代號也產一個空檔 → 這一條會紅。"""
        status, code, f = self.run_adhoc(symbol="FAKE404", error="HTTP 404")
        self.assertEqual(code, 2)
        self.assertEqual(f.count, 1)
        self.assertTrue(any("查無" in e for e in status["errors"]), status["errors"])
        self.assertEqual(sorted(os.listdir(self.out)), ["status.json"])                       # 只有狀態，沒有結果、沒有 index

    def test_young_listing_marks_correlation_and_5y_vol_insufficient(self):
        """對照組：上市未滿 3 年也硬算相關 → 這一條會紅。"""
        status, code, _ = self.run_adhoc(symbol="FAKE3", n=60, currency="USD")
        self.assertEqual(code, 0, status)
        r = self.result("FAKE3")
        self.assertIn("未滿 3 年", r["correlation"]["reason"])
        self.assertEqual(r["correlation"]["top"], [])
        self.assertIsNone(r["risk"]["volatility"]["5y"]["pct"])
        self.assertIn("資料不足", r["risk"]["volatility"]["5y"]["reason"])
        self.assertIsNotNone(r["risk"]["volatility"]["1y"]["pct"])

    def test_same_day_rerun_overwrites_the_same_file(self):
        """對照組：檔名多帶時間、同一天產兩份 → 這一條會紅。"""
        self.run_adhoc()
        self.run_adhoc()
        self.assertEqual(os.listdir(os.path.join(self.out, "FAKE.L")), [NOW.strftime("%Y-%m-%d") + ".json"])
        with io.open(os.path.join(self.out, "index.json"), encoding="utf-8") as fh:
            self.assertEqual(sorted(json.load(fh)["symbols"]), ["FAKE.L"])

    def test_status_goes_to_out_and_repo_tree_is_untouched(self):
        """對照組：adhoc 的 status.json 寫回 data/analysis → 這一條會紅（第二層保險會擋、結果檔也不會產）。"""
        repo_status = os.path.join(A.ANALYSIS_DIR, "status.json")

        def snap():
            if not os.path.exists(repo_status):
                return None
            with io.open(repo_status, encoding="utf-8") as fh:
                return (fh.read(), os.path.getmtime(repo_status))

        def porcelain():
            try:
                return subprocess.run(["git", "status", "--porcelain"], cwd=A.ROOT, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, timeout=60).stdout
            except Exception:                             # noqa: B902
                return None
        before, git_before = snap(), porcelain()
        status, code, _ = self.run_adhoc()
        self.assertEqual(code, 0, status)
        self.run_adhoc(symbol="FAKE404", error="HTTP 404")
        self.assertTrue(os.path.exists(os.path.join(self.out, "status.json")))
        self.assertEqual(snap(), before)                                                     # 倉庫的 status.json 一個位元組沒動
        if git_before is not None:
            self.assertEqual(porcelain(), git_before)                                        # 跑前跑後 git status 一樣

    def test_same_symbol_as_a_public_asset_is_skipped_in_correlation(self):
        assets = self.w.read("assets.json")
        assets["assets"].append({"id": "fakepub", "name": "假的公開標的", "type": "yahoo", "symbol": "FAKE.PUB", "owner": "cloud",
                                 "assetClass": "index_etf", "currency": "USD", "enabled": True})
        self.w.write("assets.json", assets)
        self.w.write("history-long/fakepub.json", {"id": "fakepub", "points": pts(start="2019-01-07", n=400)})
        status, code, _ = self.run_adhoc(symbol="FAKE.PUB", currency="USD")
        self.assertEqual(code, 0, status)
        r = self.result("FAKE.PUB")
        self.assertEqual(r["correlation"]["skippedSameSymbol"], ["fakepub"])
        self.assertFalse(any(x["id"] == "fakepub" for x in r["correlation"]["all"]))

    def test_bad_class_or_expense_ratio_or_symbol_is_refused_before_network(self):
        for kw in (dict(cls="gold_tw"), dict(cls="other"), dict(er="abc"), dict(er="55"), dict(symbol="../x"), dict(symbol=""), dict(symbol="..")):
            status, code, f = self.run_adhoc(**kw)
            self.assertEqual(code, 2, kw)
            self.assertEqual(f.count, 0, kw)
            self.assertTrue(status["errors"], kw)

    def test_cli_interface_is_pinned_and_matches_the_private_workflow_example(self):
        """私人倉庫的 workflow 依賴這些參數名；改了要同時改範本並在 CHANGELOG 標「私人 workflow 需更新」。"""
        opts = set()
        for a in A.build_parser()._actions:
            opts.update(a.option_strings)
        for flag in ("--adhoc", "--asset-class", "--expense-ratio", "--out", "--now", "--slot"):
            self.assertIn(flag, opts)
        self.assertEqual(A.ADHOC_CLASSES, ("stock", "index_etf", "bond_etf", "commodity", "crypto", "fx", "index"))
        with io.open(os.path.join(ROOT, "docs", "adhoc-workflow.example.yml"), encoding="utf-8") as fh:
            text = fh.read()
        for flag in ("--adhoc", "--asset-class", "--expense-ratio", "--out"):
            self.assertIn(flag, text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("contents: write", text)
        self.assertIn("repository: davidjjx/invest-watch", text)
        self.assertIn("SYMBOL: ${{ inputs.symbol }}", text)                                  # 代號經 env 傳、不直接拼進指令
        for cls in A.ADHOC_CLASSES:
            self.assertIn("- " + cls + "\n", text)                                            # 下拉七類跟程式一致
        self.assertNotIn("gold_tw", text)

    def test_normal_mode_still_requires_slot_and_adhoc_requires_class(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(A.main(["--offline"]), 2)
            self.assertEqual(A.main(["--adhoc", "FAKE.L", "--out", self.out]), 2)             # 沒給類別，連網之前就結束
        self.assertFalse(os.path.exists(os.path.join(self.out, "status.json")))


# --------------------------------------------------------------------------
# WK1：Yahoo 週線同一個交易週只留一根（星期日的棒算隔天開始的那一週）
# --------------------------------------------------------------------------

def sunday_dup_points():
    """照 2026-09～10 檔案裡的樣子做的合成序列：前面四根星期一；接著四個星期各有「星期日＋隔天星期一」兩根同值；
    再一根只有星期日（隔天那一根沒有進檔）；最後兩根又回到星期一。一共 15 根、代表 11 個交易週。"""
    rows = [("2026-08-31", 100.0), ("2026-09-07", 102.0), ("2026-09-14", 101.0), ("2026-09-21", 104.0),
            ("2026-09-27", 103.0), ("2026-09-28", 103.0), ("2026-10-04", 106.0), ("2026-10-05", 106.0),
            ("2026-10-11", 105.0), ("2026-10-12", 105.0), ("2026-10-18", 108.0), ("2026-10-19", 108.0),
            ("2026-10-25", 107.0), ("2026-11-02", 110.0), ("2026-11-09", 109.0)]
    return [{"d": d, "c": c, "dateSource": "yahoo-week"} for d, c in rows]


WK1_CLEAN_DAYS = ["2026-08-31", "2026-09-07", "2026-09-14", "2026-09-21", "2026-09-28", "2026-10-05",
                  "2026-10-12", "2026-10-19", "2026-10-25", "2026-11-02", "2026-11-09"]
WK1_TARGET = {"id": "gspc", "kind": "yahoo", "symbol": "^GSPC", "asset": {"id": "gspc", "name": "S&P 500", "currency": "USD", "unit": "點"}}


class TestTradingWeek(unittest.TestCase):
    def test_sunday_bar_belongs_to_the_week_that_starts_next_day(self):
        self.assertEqual(A.parse_day("2026-10-04").weekday(), 6)                               # 真的是星期日
        self.assertNotEqual(A.iso_week("2026-10-04"), A.iso_week("2026-10-05"))                # ISO 週把它算成前一週
        self.assertEqual(A.trading_week_key("2026-10-04"), A.trading_week_key("2026-10-05"))   # 交易週是同一週
        self.assertEqual(A.trading_week_key("2026-10-04"), "2026-W41")
        self.assertEqual(A.trading_week_key("2026-10-03"), "2026-W40")                         # 星期六不動
        self.assertEqual(A.trading_week_key("2026-10-09"), "2026-W41")                         # 星期五不動
        self.assertEqual(A.trading_week_key("2025-12-28"), "2026-W01")                         # 跨年：星期日跟隔天同一週
        self.assertEqual(A.trading_week_monday("2026-10-25"), A.parse_day("2026-10-26"))
        self.assertEqual(A.trading_week_monday("2026-10-26"), A.parse_day("2026-10-26"))
        self.assertEqual(A.trading_week_monday("2026-10-30"), A.parse_day("2026-10-26"))
        self.assertEqual(A.yahoo_week_key({"d": "2026-10-04", "c": 1}), "2026-W41")

    def test_yahoo_merge_keeps_one_bar_per_trading_week_and_prefers_new(self):
        old = [{"d": "2026-09-28", "c": 103.0}, {"d": "2026-10-05", "c": 106.0}]
        new = [{"d": "2026-10-04", "c": 206.0}, {"d": "2026-10-11", "c": 205.0}]                # 新抓到的標在星期日
        m = A.merge_weekly(old, new, key=A.yahoo_week_key)
        self.assertEqual([(p["d"], p["c"]) for p in m], [("2026-09-28", 103.0), ("2026-10-04", 206.0), ("2026-10-11", 205.0)])
        old = [{"d": "2026-10-04", "c": 106.0}]                                                # 反過來：舊的是星期日、新的是星期一
        new = [{"d": "2026-10-05", "c": 206.0}]
        m = A.merge_weekly(old, new, key=A.yahoo_week_key)
        self.assertEqual([(p["d"], p["c"]) for p in m], [("2026-10-05", 206.0)])
        new = [{"d": "2026-10-04", "c": 206.0}, {"d": "2026-10-05", "c": 207.0}]                # 同一批裡兩根都有：留日期晚的
        m = A.merge_weekly([], new, key=A.yahoo_week_key)
        self.assertEqual([(p["d"], p["c"]) for p in m], [("2026-10-05", 207.0)])
        # 不給 key 的舊行為不變：以日期為鍵，兩根都留
        self.assertEqual(len(A.merge_weekly([{"d": "2026-10-04", "c": 1}], [{"d": "2026-10-05", "c": 2}])), 2)

    def test_dedupe_keeps_monday_of_each_pair_and_keeps_lone_sunday(self):
        raw = sunday_dup_points()
        out = A.dedupe_yahoo_weeks(raw)
        self.assertEqual([p["d"] for p in out], WK1_CLEAN_DAYS)                                # 四對各留星期一；10-25 只有星期日，照留
        self.assertEqual(len(raw) - len(out), 4)
        keys = [A.trading_week_key(p["d"]) for p in out]
        self.assertEqual(len(keys), len(set(keys)))                                            # 每個交易週一根
        self.assertEqual(A.dedupe_yahoo_weeks(out), out)                                       # 再跑一次不變
        self.assertEqual(A.dedupe_yahoo_weeks(list(reversed(raw))), out)                       # 輸入順序亂了也一樣
        self.assertEqual(A.dedupe_yahoo_weeks(None), [])
        self.assertEqual(len(raw), 15)                                                         # 不改到傳進來的那一份

    def test_long_points_dedupes_yahoo_only(self):
        raw = sunday_dup_points()
        got, dropped = A.long_points("yahoo", {"points": raw})
        self.assertEqual(([p["d"] for p in got], dropped), (WK1_CLEAN_DAYS, 4))
        got, dropped = A.long_points("finmind", {"points": raw})                               # 匯率是台銀營業日，不走這一條
        self.assertEqual((len(got), dropped), (15, 0))
        self.assertEqual(A.long_points("yahoo", None), ([], 0))
        self.assertEqual(A.long_points("yahoo", {"points": []}), ([], 0))

    def test_skip_and_offline_paths_return_deduped_series_and_leave_file_alone(self):
        """「這週不必抓」與 offline 都是提早回傳的路：回的要是每週一根，status 記下去掉幾根，檔案不重寫。"""
        w = World()
        try:
            w.write("history-long/gspc.json", {"id": "gspc", "barsStartOn": "Mon", "points": sunday_dup_points()})
            path = os.path.join(w.data, "history-long", "gspc.json")
            with io.open(path, "rb") as fh:
                before = fh.read()
            status = {"longHistory": {}, "warnings": []}
            now = datetime(2026, 11, 17, 15, 30, tzinfo=A.TPE)                                 # 星期二；最後一根 11-09 就是最近一個完成週
            got = A.update_long_history(WK1_TARGET, None, now, status, paths=w.paths)
            self.assertEqual([p["d"] for p in got], WK1_CLEAN_DAYS)
            entry = status["longHistory"]["gspc"]
            self.assertIn("這週不必抓", entry["action"])
            self.assertEqual(entry["points"], 11)
            self.assertEqual(entry["duplicateWeeksDropped"], 4)
            status = {"longHistory": {}, "warnings": []}
            later = datetime(2026, 12, 1, 15, 30, tzinfo=A.TPE)                                # 該補抓的日子，但 offline
            got = A.update_long_history(WK1_TARGET, None, later, status, offline=True, paths=w.paths)
            self.assertEqual([p["d"] for p in got], WK1_CLEAN_DAYS)
            self.assertIn("offline", status["longHistory"]["gspc"]["action"])
            self.assertEqual(status["longHistory"]["gspc"]["duplicateWeeksDropped"], 4)
            status = {"longHistory": {}, "warnings": []}
            got = A.update_long_history(WK1_TARGET, None, later, status, dry_run=True, paths=w.paths)
            self.assertEqual([p["d"] for p in got], WK1_CLEAN_DAYS)
            with io.open(path, "rb") as fh:
                self.assertEqual(fh.read(), before)                                            # 三條路都沒有寫檔
            # 乾淨的檔案不會多出那一欄
            w.write("history-long/gspc.json", {"id": "gspc", "points": pts(start="2026-08-31", n=11)})
            status = {"longHistory": {}, "warnings": []}
            A.update_long_history(WK1_TARGET, None, now, status, paths=w.paths)
            self.assertNotIn("duplicateWeeksDropped", status["longHistory"]["gspc"])
        finally:
            w.close()

    def test_refetch_writes_one_bar_per_week_and_describes_real_weekdays(self):
        """每週重抓那一條路：新抓到的棒標在星期日，舊檔同一週標在星期一 → 合併後每週一根、留新的；檔頭寫實際的星期幾分佈。"""
        w = World()
        try:
            old = [p for p in sunday_dup_points() if p["d"] <= "2026-10-19"]                   # 舊檔還帶著四根重複
            w.write("history-long/gspc.json", {"id": "gspc", "barsStartOn": "Mon", "points": old})
            asked = []

            def fake_fetch(f, symbol, p1, p2, now_epoch=None):
                asked.append(p1)
                out = [{"d": "2026-10-11", "c": 205.0, "dateSource": "yahoo-week"},             # 跟舊檔 10-12 同一週
                       {"d": "2026-10-18", "c": 208.5, "dateSource": "yahoo-week"},             # 跟舊檔 10-19 同一週
                       {"d": "2026-10-25", "c": 207.0, "dateSource": "yahoo-week"}]             # 新的一週
                return out, {"droppedInProgress": 1, "dominantWeekday": "Sun", "firstTradeDate": None}
            orig = A.fetch_yahoo_weekly
            A.fetch_yahoo_weekly = fake_fetch
            try:
                status = {"longHistory": {}, "warnings": []}
                now = datetime(2026, 11, 2, 15, 30, tzinfo=A.TPE)                              # 星期一；最近一個完成週是 10-26 那一週
                got = A.update_long_history(WK1_TARGET, None, now, status, paths=w.paths)
            finally:
                A.fetch_yahoo_weekly = orig
            self.assertEqual(len(asked), 1)
            want = [("2026-08-31", 100.0), ("2026-09-07", 102.0), ("2026-09-14", 101.0), ("2026-09-21", 104.0), ("2026-09-28", 103.0),
                    ("2026-10-05", 106.0), ("2026-10-11", 205.0), ("2026-10-18", 208.5), ("2026-10-25", 207.0)]
            self.assertEqual([(p["d"], p["c"]) for p in got], want)
            saved = w.read("history-long/gspc.json")
            self.assertEqual([(p["d"], p["c"]) for p in saved["points"]], want)                # 寫進檔案的也是每週一根
            keys = [A.trading_week_key(p["d"]) for p in saved["points"]]
            self.assertEqual(len(keys), len(set(keys)))
            self.assertEqual(saved["barsStartOn"], "Mon（～2026-10-05）→ Sun（2026-10-11～）")    # 不是只寫這一批的「Sun」
            self.assertEqual(status["longHistory"]["gspc"]["points"], 9)
            self.assertEqual(status["longHistory"]["gspc"]["duplicateWeeksDropped"], 4)        # 這一次進來時舊檔還有 4 根
            self.assertEqual(A.long_points("yahoo", saved)[1], 0)                              # 寫完之後就沒有了
        finally:
            w.close()

    def test_no_zero_weekly_return_left_after_dedupe(self):
        raw = sunday_dup_points()
        self.assertEqual(sum(1 for _, r in A.weekly_returns(raw) if r == 0), 4)                # 對照：重複的那四根就是四個 0 報酬
        clean, _ = A.long_points("yahoo", {"points": raw})
        rets = A.weekly_returns(clean)
        self.assertEqual(len(rets), 10)
        self.assertFalse([d for d, r in rets if r == 0])
        with_zeros = A.annualized_vol(A.weekly_returns(raw), 10)["pct"]                        # 同一個 10 週視窗
        without = A.annualized_vol(rets, 10)["pct"]
        self.assertIsNotNone(without)
        self.assertNotEqual(with_zeros, without)                                               # 多出來的 0 會改變波動的數字

    def test_correlation_alignment_puts_sunday_bar_in_next_weeks_slot(self):
        clean, _ = A.long_points("yahoo", {"points": sunday_dup_points()})
        by_week = A.returns_by_week(clean)
        self.assertEqual(len(by_week), 10)                                                     # 10 個報酬各占一週，沒有互相蓋掉
        self.assertIn(A.parse_day("2026-10-26"), by_week)                                      # 10-25（日）那一根算 10-26 那一週
        self.assertAlmostEqual(by_week[A.parse_day("2026-10-26")], 107.0 / 108.0 - 1, places=12)
        self.assertAlmostEqual(by_week[A.parse_day("2026-10-19")], 108.0 / 105.0 - 1, places=12)
        other = pts(start="2026-08-31", n=11, closes=[100.0, 102.0, 101.0, 104.0, 103.0, 106.0, 105.0, 108.0, 107.0, 110.0, 109.0])
        self.assertEqual(sorted(by_week), sorted(A.returns_by_week(other)))                    # 跟全部標星期一的另一檔逐週對得上

    def test_decompose_alignment_puts_sunday_bar_in_next_weeks_slot(self):
        usdcny = [{"d": "2026-10-05", "c": 7.10}, {"d": "2026-10-12", "c": 7.11}, {"d": "2026-10-18", "c": 7.12}, {"d": "2026-10-26", "c": 7.13}]
        wm = A.week_map(usdcny)
        self.assertEqual(wm[A.parse_day("2026-10-12")], ("2026-10-12", 7.11))                  # 沒有被星期日那一根蓋掉
        self.assertEqual(wm[A.parse_day("2026-10-19")], ("2026-10-18", 7.12))                  # 10-18（日）算 10-19 那一週
        self.assertEqual(sorted(wm), [A.parse_day(d) for d in ("2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26")])
        friday = [{"d": "2026-10-23", "c": 4.5}]                                               # 匯率是星期五，照舊落在同一個 ISO 週
        self.assertEqual(list(A.week_map(friday)), [A.parse_day("2026-10-19")])

    def test_sunday_dated_last_bar_is_not_refetched_every_day(self):
        """最後一根標 10-25（日）＝ 10-26 那一週。11-02～11-08 那一週它就是最近一個完成週，不該每天重抓。"""
        last_sunday = [{"d": "2026-10-19", "c": 1}, {"d": "2026-10-25", "c": 2}]
        for day in ("2026-11-02", "2026-11-03", "2026-11-06", "2026-11-08"):
            self.assertEqual(A.refetch_plan(last_sunday, A.parse_day(day))[0], "skip", day)
        mode, start, _ = A.refetch_plan(last_sunday, A.parse_day("2026-11-09"))                # 下一個星期一才抓
        self.assertEqual((mode, start), ("incremental", "2026-10-04"))                         # 往前 21 天，從實際的最後一根算
        self.assertEqual(A.refetch_plan(last_sunday, A.parse_day("2026-10-27"))[0], "skip")    # 那一週自己還沒走完之前也不抓
        self.assertEqual(A.refetch_plan([{"d": "2026-10-19", "c": 1}], A.parse_day("2026-11-03"))[0], "incremental")   # 星期一的照舊

    def test_describe_bar_weekdays(self):
        self.assertIsNone(A.describe_bar_weekdays([]))
        self.assertIsNone(A.describe_bar_weekdays(None))
        self.assertEqual(A.describe_bar_weekdays(pts(start="2026-08-31", n=5)), "Mon")
        clean, _ = A.long_points("yahoo", {"points": sunday_dup_points()})
        self.assertEqual(A.describe_bar_weekdays(clean), "Mon（～2026-10-19）→ Sun（2026-10-25）→ Mon（2026-11-02～）")
        two_sundays = [{"d": d} for d in ("2026-10-05", "2026-10-11", "2026-10-18", "2026-10-26")]
        self.assertEqual(A.describe_bar_weekdays(two_sundays), "Mon（～2026-10-05）→ Sun（2026-10-11～2026-10-18）→ Mon（2026-10-26～）")
        flip = []                                                                              # 換太多次：只寫各幾根
        d0 = A.parse_day("2026-01-05")
        for i in range(8):
            flip.append({"d": (d0 + timedelta(days=7 * i + (1 if i % 2 else 0))).strftime("%Y-%m-%d")})
        self.assertEqual(A.describe_bar_weekdays(flip), "Mon 4 根、Tue 4 根")

    def _alternating_runs(self, n):
        """n 根週棒、每一根都跟前一根標在不同的星期幾（星期一、星期二輪流）：剛好 n 段。"""
        d0 = A.parse_day("2026-01-05")
        return [{"d": (d0 + timedelta(days=7 * i + (i % 2))).strftime("%Y-%m-%d")} for i in range(n)]

    def test_bar_weekday_runs_at_and_over_the_limit(self):
        """段數的門檻只有 BAR_WEEKDAY_MAX_RUNS 一份（Codex 第 1 輪 4903243050）：剛好到門檻還是逐段寫，多一段才改寫各幾根。
        對照組：比較改成「到門檻就改寫」→ 紅。"""
        n = A.BAR_WEEKDAY_MAX_RUNS
        self.assertGreaterEqual(n, 2)
        at = A.describe_bar_weekdays(self._alternating_runs(n))
        parts = at.split("→")
        self.assertEqual(len(parts), n)                                                        # 剛好到門檻：一段一段寫
        self.assertEqual(parts[0], "Mon（～2026-01-05）")
        self.assertTrue(parts[-1].endswith("～）"))
        self.assertNotIn("根", at)
        under = A.describe_bar_weekdays(self._alternating_runs(n - 1))
        self.assertEqual(len(under.split("→")), n - 1)
        over = A.describe_bar_weekdays(self._alternating_runs(n + 1))                          # 多一段：只寫各幾根
        self.assertNotIn("→", over)
        self.assertEqual(over, "Mon %d 根、Tue %d 根" % ((n + 2) // 2, (n + 1) // 2))             # n+1 根輪流：星期一不會比星期二少

    def test_analysis_md_states_the_same_run_limit(self):
        """docs/ANALYSIS.md 寫的段數跟 analyze.py 的常數相等（同一個門檻只有一份；文件有測試釘住）。對照組：常數改成別的數字 → 紅。"""
        with io.open(os.path.join(ROOT, "docs", "ANALYSIS.md"), encoding="utf-8") as fh:
            doc = fh.read()
        rows = [l for l in doc.split("\n") if l.startswith("- 同一個交易週只留一根（WK1")]
        self.assertEqual(len(rows), 1)
        n = A.BAR_WEEKDAY_MAX_RUNS
        self.assertIn("分佈最多寫 %d 段，超過 %d 段就只寫每個星期幾各幾根" % (n, n), rows[0])
        self.assertEqual([int(x) for x in re.findall(r"(\d+) 段", rows[0])], [n, n])

    def _world_with_duplicated_gspc(self, w):
        fill_world(w)
        base = pts(start="2019-01-07", n=400)
        dup = []
        for i, p in enumerate(base):
            if i in (380, 385, 390):                                                           # 三個星期各多一根「前一天星期日、同值」
                sunday = (A.parse_day(p["d"]) - timedelta(days=1)).strftime("%Y-%m-%d")
                dup.append({"d": sunday, "c": p["c"], "dateSource": "yahoo-week"})
            dup.append(p)
        w.write("history-long/gspc.json", {"id": "gspc", "points": dup})

    def test_offline_run_uses_deduped_series_and_says_so_in_notes(self):
        w = World()
        try:
            self._world_with_duplicated_gspc(w)
            with redirect_stdout(io.StringIO()):
                status, code = A.run("review", offline=True, now=NOW)
            self.assertEqual(code, 0)
            self.assertEqual(status["longHistory"]["gspc"]["duplicateWeeksDropped"], 3)
            self.assertEqual(status["longHistory"]["gspc"]["points"], 400)
            self.assertNotIn("duplicateWeeksDropped", status["longHistory"]["tw00646"])
            risk = w.read("analysis/risk.json")
            self.assertIn(A.WEEK_DEDUPE_NOTE, risk["notes"])
            self.assertIn("重複週", A.WEEK_DEDUPE_NOTE)
            self.assertIn("星期日", risk["method"]["weekDate"])
            self.assertEqual(risk["correlation"]["matrix"]["gspc"]["tw00646"]["r"], 1.0)        # 去重之後跟沒重複的那一檔一模一樣
            self.assertEqual(risk["assets"]["gspc"]["volatility"]["1y"]["pct"], risk["assets"]["tw00646"]["volatility"]["1y"]["pct"])
            self.assertEqual(len(w.read("history-long/gspc.json")["points"]), 403)             # offline 不重寫檔案
        finally:
            w.close()

    def test_fetch_failure_fallback_also_uses_deduped_old_file(self):
        w = World()
        try:
            self._world_with_duplicated_gspc(w)
            orig = A.update_long_history

            def flaky(target, f, now, status, **kw):
                if target["id"] == "gspc":
                    status["longHistory"]["gspc"] = {"points": 0, "lastDate": None, "action": None}
                    raise A.AnalyzeError("假的失敗")
                return orig(target, f, now, status, **kw)
            A.update_long_history = flaky
            try:
                with redirect_stdout(io.StringIO()):
                    status, code = A.run("review", offline=True, now=NOW)
            finally:
                A.update_long_history = orig
            self.assertTrue(any("gspc" in x and "舊檔" in x for x in status["warnings"]))
            risk = w.read("analysis/risk.json")
            self.assertEqual(risk["correlation"]["matrix"]["gspc"]["tw00646"]["r"], 1.0)
        finally:
            w.close()


# --------------------------------------------------------------------------
# FS1：個股財報事實＋EPS 推算（risk.json 的 fundamentals）
#
# 假資料一看就是假的：代號 9999、營收 300／400／500、淨利 100／200／300、股本 1000（股數 100）、本益比 10／20／30。
# 釘住的事（對照組在 scripts/mutations_feature/FS1.json）：
#   百分位只算「比現在低」的日子、視窗的起點那一天不算、涵蓋不到九成寫資料不足；三態門檻 20／80、剛好等於門檻算中間；
#   季報只收季末日、已結束的季；ROE 用期初期末平均權益；月營收的月份只認 revenue_year／revenue_month（date 欄是次月 1 日）；
#   還沒結束的月份不收（不偷看未來）；推算的三種情境（0／1／2 個月已公布）與全年合計；股數對不上公布的 EPS 就不推算；
#   推算對帳只增不改；抓不到＝暫時讀不到（不是資料不足，也不沿用舊數字）；美股個股＝未接來源；ETF、黃金、匯率、指數＝不適用；
#   離線與 dry-run 不發請求；輸出沒有擋字串、沒有會裝個人資料的鍵名；文件寫的數字跟常數一樣。
# --------------------------------------------------------------------------

FS_CODE = "9999"
FS_QUARTERS = [("2024-09-30", 100), ("2024-12-31", 200), ("2025-03-31", 300), ("2025-06-30", 200),
               ("2025-09-30", 100), ("2025-12-31", 200), ("2026-03-31", 300), ("2026-06-30", 200)]   # (季末日, 歸屬母公司淨利)；營收一律 1000
FS_EQUITY = {"2025-06-30": 3000, "2026-06-30": 5000}                                                   # 其餘季末 4000
FS_MONTHS = {"2026-07": 400, "2026-08": 500}                                                           # 其餘月份 300


def fs_body(rows):
    return {"msg": "success", "status": 200, "data": rows}


def fs_long(day, typ, value, code=FS_CODE, name="假的"):
    return {"date": day, "stock_id": code, "type": typ, "value": value, "origin_name": name}


FS_NAME_PARENT_NET = "淨利（淨損）歸屬於母公司業主"
FS_NAME_COMPREHENSIVE = "綜合損益總額歸屬於母公司業主"
FS_OCI = 50                                   # 假的其他綜合損益：綜合損益總額一律比淨利多 50，誰拿它當淨利，數字就會差一截


def fs_statement_rows(quarters=None, minority=0, direct=None):
    """照來源實際的樣子（Codex 第 1 輪 4992091947）：type 叫 EquityAttributableToOwnersOfParent 的那一列是「綜合損益總額歸屬於母公司業主」，
    不是淨利；「本期淨利（淨損）」含非控制權益（minority）。direct 給一個 type 名稱時，多一列來源直接給的「淨利（淨損）歸屬於母公司業主」。"""
    out = []
    for day, ni in (quarters or FS_QUARTERS):
        out += [fs_long(day, "EPS", ni / 100.0, name="基本每股盈餘（元）"), fs_long(day, "Revenue", 1000, name="營業收入"),
                fs_long(day, "IncomeAfterTaxes", ni + minority, name="本期淨利（淨損）"),
                fs_long(day, "EquityAttributableToOwnersOfParent", ni + FS_OCI, name=FS_NAME_COMPREHENSIVE)]
        if direct:
            out.append(fs_long(day, direct, ni, name=FS_NAME_PARENT_NET))
    return out


def fs_balance_rows(quarters=None, capital=1000, equity=None):
    eq = FS_EQUITY if equity is None else equity
    out = []
    for day, _ni in (quarters or FS_QUARTERS):
        out += [fs_long(day, "OrdinaryShare", capital, name="普通股股本"),
                fs_long(day, A.FS_EQUITY_PARENT, eq.get(day, 4000), name="歸屬於母公司業主之權益合計")]
    return out


def fs_revenue_rows(first="2024-01", last="2026-08", months=None, extra=()):
    """一個月一列；date 欄照來源的寫法是「次月 1 日」，所屬月份在 revenue_year／revenue_month。"""
    vals = FS_MONTHS if months is None else months
    out = []
    for i in range(A.fs_mindex(first), A.fs_mindex(last) + 1):
        m = A.fs_mname(i)
        out.append({"date": A.fs_mname(i + 1) + "-01", "stock_id": FS_CODE, "country": "Taiwan", "revenue": vals.get(m, 300),
                    "revenue_month": int(m[5:7]), "revenue_year": int(m[:4]), "create_time": A.fs_mname(i + 1) + "-10"})
    return out + list(extra)


def fs_per_row(day, per=20, pbr=3.0, dy=2.0):
    return {"date": day, "stock_id": FS_CODE, "dividend_yield": dy, "PER": per, "PBR": pbr}


FS_PER_ROWS = [fs_per_row("2016-09-23", 10), fs_per_row("2016-09-24", 10), fs_per_row("2018-01-01", 10), fs_per_row("2020-01-01", 30),
               fs_per_row("2021-09-23", 10), fs_per_row("2021-09-24", 30), fs_per_row("2024-01-01", 10), fs_per_row("2025-01-01", 20),
               fs_per_row("2026-09-23", 20)]


def fs_bodies(**over):
    b = {"TaiwanStockPER": fs_body(FS_PER_ROWS), "TaiwanStockFinancialStatements": fs_body(fs_statement_rows()),
         "TaiwanStockMonthRevenue": fs_body(fs_revenue_rows()), "TaiwanStockBalanceSheet": fs_body(fs_balance_rows())}
    b.update(over)
    return b


class FsFetcher(object):
    """假的 FinMind：照網址裡的 dataset 回對應的假回應；fail 裡的 dataset 丟 FetchError。白名單照查、只數請求、記網址。"""

    def __init__(self, bodies=None, fail=()):
        self.bodies, self.fail, self.count, self.urls = bodies or fs_bodies(), set(fail), 0, []

    def get(self, url, **kw):
        net_policy.assert_host_allowed(url)
        self.count += 1
        self.urls.append(url)
        ds = re.search(r"dataset=([A-Za-z]+)", url).group(1)
        if ds in self.fail:
            raise fd.FetchError("假的失敗 HTTP 500")
        return self.bodies[ds]


FS_ASSETS = [{"id": "tw9999", "assetClass": "stock", "type": "twse_stock", "symbol": FS_CODE},
             {"id": "fakeus", "assetClass": "stock", "type": "yahoo", "symbol": "FAKE"},
             {"id": "tw0001", "assetClass": "index_etf", "type": "twse_stock", "symbol": "0001"},
             {"id": "gold_twd", "assetClass": "gold_tw", "type": "bot_gold"},
             {"id": "fx_usd", "assetClass": "fx", "type": "finmind_fx"},
             {"id": "twii", "assetClass": "index", "type": "twse_index"},
             {"id": "gold_twd_est", "assetClass": "gold_tw", "type": "gold_est", "estimateOf": "gold_twd"}]


def fs_at(day):
    y, m, d = [int(x) for x in day.split("-")]
    return datetime(y, m, d, 15, 35, tzinfo=A.TPE)


def fs_entry(now=NOW, bodies=None, prev=None):
    return A.fs_asset(FS_CODE, FsFetcher(bodies), now, prev)


def fs_parsed(now=NOW, revenue=None, quarters=None, capital=1000, minority=0, direct=None):
    """→ (季, 月營收, 資產負債表)：給 fs_forecast 直接吃。"""
    today = now.date()
    bal = A.fs_pivot(fs_balance_rows(quarters, capital=capital))
    q = A.fs_quarters(fs_statement_rows(quarters, minority=minority, direct=direct), today, bal)
    rev, _dropped = A.fs_monthly_revenue(fs_revenue_rows() if revenue is None else revenue, today)
    return q, rev, bal


class TestFundamentalsValuation(unittest.TestCase):
    def test_thresholds_are_the_only_copy(self):
        """對照組：門檻 20 改成 25、或 80 改成 75 → 這一條會紅。前端不另寫一份，三態在 Python 判好、前端只照 key 換字。"""
        self.assertEqual((A.FS_PER_LOW_PCT, A.FS_PER_HIGH_PCT, A.FS_STATE_WINDOW, dict(A.FS_WINDOW_YEARS)), (20.0, 80.0, "10y", {"5y": 5, "10y": 10}))
        for rel in ("js/plain.js", "js/card-analysis.js", "js/analysis.js"):
            with io.open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("FS_PER", src, rel)
            self.assertIsNone(re.search(r"pct\s*[<>]=?\s*(20|80)\b", src), "%s 裡不可以自己拿百分位比 20／80" % rel)

    def test_percentile_counts_only_days_below_inside_the_window(self):
        """對照組：跟現在一樣的也算進去（< 改成 <=）、或視窗起點那一天也算 → 這一條會紅。"""
        self.assertEqual(A.fs_days_below_pct(20, [10, 20, 30, 20]), 25.0)
        self.assertIsNone(A.fs_days_below_pct(20, []))
        v = A.fs_valuation(A.fs_per_rows(FS_PER_ROWS))
        per = v["per"]
        self.assertEqual((per["value"], per["date"], per["label"]), (20.0, "2026-09-23", "單一來源"))
        w10, w5 = per["windows"]["10y"], per["windows"]["5y"]
        self.assertEqual((w10["pct"], w10["n"], w10["from"], w10["through"], w10["years"]), (50.0, 8, "2016-09-24", "2026-09-23", 10))
        self.assertEqual((w5["pct"], w5["n"], w5["from"]), (25.0, 4, "2021-09-24"))
        self.assertEqual(v["pbr"]["windows"]["10y"]["pct"], 0.0)                                     # 每天都一樣：沒有任何一天比現在低
        self.assertEqual(v["dividendYield"]["value"], 2.0)
        self.assertEqual(v["date"], "2026-09-23")

    def test_window_without_enough_history_is_insufficient(self):
        """對照組：涵蓋不到九成也硬算 → 這一條會紅。"""
        rows = [r for r in FS_PER_ROWS if r["date"] >= "2018-01-01"]
        per = A.fs_valuation(A.fs_per_rows(rows))["per"]
        self.assertIsNone(per["windows"]["10y"]["pct"])
        self.assertEqual(per["windows"]["10y"]["reason"], "資料不足：近 10 年的視窗裡，資料從 2018-01-01 才開始（不到視窗的 90%）")
        self.assertEqual(per["windows"]["5y"]["pct"], 25.0)
        st = A.fs_state({"per": per})
        self.assertEqual(st, {"key": "na", "reason": "資料不足：近 10 年的視窗裡，資料從 2018-01-01 才開始（不到視窗的 90%）"})

    def test_zero_or_blank_ratio_is_not_a_value(self):
        """虧損時來源把本益比寫成 0：那一天不算；最新一筆就是 0 → 資料不足，不拿 0 去排名。殖利率的 0 是真的 0。"""
        rows = [dict(r) for r in FS_PER_ROWS]
        rows[2]["PER"] = 0
        per = A.fs_valuation(A.fs_per_rows(rows))["per"]
        self.assertEqual((per["windows"]["10y"]["n"], per["windows"]["10y"]["pct"]), (7, round(3 / 7.0 * 100, 1)))
        rows[-1]["PER"] = 0
        rows[-1]["dividend_yield"] = 0
        v = A.fs_valuation(A.fs_per_rows(rows))
        self.assertIsNone(v["per"]["value"])
        self.assertEqual(v["per"]["reason"], "資料不足：本益比 最新一筆（2026-09-23）來源沒有給數字")
        self.assertEqual(v["dividendYield"]["value"], 0.0)
        self.assertEqual(A.fs_state(v)["key"], "na")
        self.assertEqual(A.fs_valuation([]), {"reason": "資料不足：來源這段期間沒有本益比資料"})
        self.assertEqual(A.fs_state(A.fs_valuation([])), {"key": "na", "reason": "資料不足：來源這段期間沒有本益比資料"})

    def test_state_boundaries(self):
        """對照組：剛好 20 也算偏低（< 改成 <=）、或三態判反 → 這一條會紅。"""
        def state(pct):
            return A.fs_state({"per": {"windows": {"10y": {"pct": pct}, "5y": {"pct": 50.0}}}})
        self.assertEqual(state(19.9), {"key": "low", "pct": 19.9, "window": "10y"})
        self.assertEqual(state(20.0)["key"], "mid")
        self.assertEqual(state(80.0)["key"], "mid")
        self.assertEqual(state(80.1)["key"], "high")
        self.assertEqual(state(0.0)["key"], "low")
        only5 = A.fs_state({"per": {"windows": {"5y": {"pct": 5.0}}}})                              # 狀態只看 10 年那一個視窗
        self.assertEqual(only5["key"], "na")


class TestFundamentalsStatements(unittest.TestCase):
    def test_only_finished_quarter_ends_with_eps_are_kept(self):
        """對照組：不是季末日的列也收、或還沒結束的季也收 → 這一條會紅。"""
        rows = fs_statement_rows() + [fs_long("2026-07-15", "EPS", 9.0), fs_long("2026-09-30", "EPS", 9.0),
                                      fs_long("2024-06-30", "Revenue", 1000)]                    # 期中的日期／還沒結束的季／沒有 EPS 的季
        q = A.fs_quarters(rows, NOW.date(), A.fs_pivot(fs_balance_rows()))
        self.assertEqual([q[i]["q"] for i in sorted(q)], ["2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1", "2026Q2"])
        last = q[max(q)]
        self.assertEqual((last["date"], last["eps"], last["revenue"], last["netIncomeParent"], last["netIncome"], last["netIncomeSource"]),
                         ("2026-06-30", 2.0, 1000, 200, 200, A.FS_NET_CHECKED))
        self.assertEqual(A.fs_quarter_of("2026-06-30"), (2026, 2))
        self.assertIsNone(A.fs_quarter_of("2026-06-29"))
        self.assertEqual((A.fs_quarter_end((2025, 4)), A.fs_quarter_months((2026, 3)), A.fs_qname(A.fs_qof(A.fs_qindex((2026, 4)) + 1))),
                         ("2025-12-31", ["2026-07", "2026-08", "2026-09"], "2027Q1"))

    def test_quarter_table_and_trailing_four(self):
        e = fs_entry()
        self.assertEqual(len(e["quarters"]), A.FS_QUARTERS)
        self.assertEqual([r["eps"] for r in e["quarters"]], [1.0, 2.0, 3.0, 2.0, 1.0, 2.0, 3.0, 2.0])
        self.assertEqual(e["quarters"][-1], {"q": "2026Q2", "date": "2026-06-30", "eps": 2.0, "revenue": 1000, "netIncomeParent": 200, "marginPct": 20.0,
                                             "netIncomeSource": A.FS_NET_CHECKED})
        t = e["ttm"]
        self.assertEqual((t["eps"], t["quarters"], t["through"]), (8.0, ["2025Q3", "2025Q4", "2026Q1", "2026Q2"], "2026-06-30"))

    def test_roe_uses_the_average_of_opening_and_closing_equity(self):
        """近四季淨利 800 ÷（期初 3000＋期末 5000）÷ 2＝20%。對照組：只除以期末權益（會變 16%）→ 這一條會紅。"""
        t = fs_entry()["ttm"]
        self.assertEqual((t["roePct"], t["equityFrom"], t["equityThrough"]), (20.0, "2025-06-30", "2026-06-30"))
        q, _rev, bal = fs_parsed()
        del bal["2025-06-30"]
        short = A.fs_ttm(q, bal)
        self.assertIsNone(short["roePct"])
        self.assertEqual(short["roeReason"], "資料不足：缺 2025-06-30 或 2026-06-30 的權益（期初、期末）")
        self.assertEqual(short["eps"], 8.0)                                                         # 近四季 EPS 不受影響

    def test_missing_quarter_is_not_filled_in(self):
        """對照組：缺一季照樣把剩下三季加起來 → 這一條會紅。"""
        q, _rev, bal = fs_parsed(quarters=[x for x in FS_QUARTERS if x[0] != "2025-12-31"])
        t = A.fs_ttm(q, bal)
        self.assertIsNone(t["eps"])
        self.assertIsNone(t["roePct"])
        self.assertEqual(t["reason"], "資料不足：近 4 季缺 2025Q4")
        self.assertEqual(A.fs_ttm({}, {})["reason"], "資料不足：來源沒有季報")


class TestFundamentalsNetIncome(unittest.TestCase):
    """Codex 第 1 輪 4992091947：綜合損益表裡 type 叫 EquityAttributableToOwnersOfParent 的那一項是「綜合損益總額歸屬於母公司業主」，不是淨利。
    假資料裡它一律比淨利多 FS_OCI（50）；誰拿它算，淨利率、ROE、推算都會差一截。"""

    def without(self, typ):
        return [r for r in fs_statement_rows() if r["type"] != typ]

    def test_comprehensive_income_is_never_used_as_profit(self):
        """對照組：拿綜合損益總額當淨利（淨利率 25%、ROE 25%）→ 這一條會紅。"""
        e = fs_entry()
        last = e["quarters"][-1]
        self.assertEqual((last["netIncomeParent"], last["marginPct"], last["netIncomeSource"]), (200, 20.0, A.FS_NET_CHECKED))     # 不是 250、25%
        self.assertEqual([r["marginPct"] for r in e["quarters"]], [10.0, 20.0, 30.0, 20.0, 10.0, 20.0, 30.0, 20.0])
        self.assertEqual(e["ttm"]["roePct"], 20.0)                                                                                # 不是 (800＋200) ÷ 4000＝25%
        b = e["forecast"]["basis"]
        self.assertEqual((b["marginLowPct"], b["marginMidPct"], b["marginHighPct"], b["impliedEps"], b["reportedEps"]), (10.0, 20.0, 30.0, 2.0, 2.0))
        self.assertEqual((e["forecast"]["nextQuarter"]["epsLow"], e["forecast"]["nextQuarter"]["epsHigh"]), (1.3, 3.9))

    def test_without_net_income_the_numbers_are_insufficient_not_borrowed(self):
        """來源沒有本期淨利、也沒有直接給的那一列：就算綜合損益總額在，也寫資料不足。對照組：拿綜合損益總額頂替 → 這一條會紅。"""
        e = fs_entry(bodies=fs_bodies(TaiwanStockFinancialStatements=fs_body(self.without("IncomeAfterTaxes"))))
        why = "來源沒有歸屬母公司淨利，也沒有本期淨利"
        last = e["quarters"][-1]
        self.assertEqual((last["netIncomeParent"], last["marginPct"], last["netIncomeReason"]), (None, None, why))
        self.assertNotIn("netIncomeSource", last)
        self.assertEqual((e["ttm"]["eps"], e["ttm"]["roePct"]), (8.0, None))                                                      # EPS 是來源公布的，不受影響
        self.assertEqual(e["ttm"]["roeReason"], "資料不足：近 4 季裡有一季沒有歸屬母公司淨利（2025Q3：%s）" % why)
        self.assertEqual(e["forecast"], {"reason": "資料不足：近 4 季的營收或歸屬母公司淨利不齊，算不出淨利率（2025Q3：%s）" % why})
        self.assertEqual(e["state"]["key"], "mid")                                                                                # 估值的三態只看本益比，不受影響
        self.assertEqual(e["pendingForecasts"], {})                                                                               # 沒有推算，就沒有等公布的那一筆

    def test_direct_parent_row_is_found_by_its_name_not_its_type(self):
        """來源直接給「淨利（淨損）歸屬於母公司業主」時用它（非控制權益 30：本期淨利對不上 EPS）。type 跟綜合損益那一列同名也分得出來。
        對照組：不看直接給的那一列、或把綜合損益那一列也當成它 → 這一條會紅。"""
        for typ in ("EquityAttributableToOwnersOfParent", "NetIncomeParent"):
            rows = fs_statement_rows(minority=30, direct=typ)
            for order in (rows, list(reversed(rows))):
                e = fs_entry(bodies=fs_bodies(TaiwanStockFinancialStatements=fs_body(order)))
                last = e["quarters"][-1]
                self.assertEqual((last["netIncomeParent"], last["marginPct"], last["netIncomeSource"]), (200, 20.0, A.FS_NET_DIRECT), typ)
                self.assertEqual((e["ttm"]["roePct"], e["forecast"]["nextQuarter"]["epsMid"]), (20.0, 2.6), typ)
        d = A.fs_direct_parent_net
        self.assertEqual(d([fs_long("2026-06-30", "X", 200, name=FS_NAME_PARENT_NET), fs_long("2026-06-30", "X", 250, name=FS_NAME_COMPREHENSIVE)]), {"2026-06-30": 200})
        self.assertEqual(d([fs_long("2026-06-30", "X", 200, name="淨利（損）歸屬於母公司業主")]), {"2026-06-30": 200})
        self.assertEqual(d([fs_long("2026-06-30", "EquityAttributableToOwnersOfParent", 250, name=FS_NAME_COMPREHENSIVE)]), {})
        self.assertEqual(d([fs_long("2026-06-30", "IncomeAfterTaxes", 230, name="本期淨利（淨損）"), fs_long("2026-06-30", "X", 5, name="淨利（淨損）歸屬於非控制權益")]), {})
        self.assertEqual(d([fs_long("2026-06-30", "X", 200, name="假的")]), {})
        self.assertEqual(d([fs_long("2026-06-30", "X", 250, name="本期淨利及其他綜合損益歸屬於母公司業主")]), {})        # 名稱裡有「綜合損益」就不是淨利

    def test_two_different_direct_rows_on_one_day_are_not_trusted(self):
        d = A.fs_direct_parent_net
        two = [fs_long("2026-06-30", "A", 200, name=FS_NAME_PARENT_NET), fs_long("2026-06-30", "B", 190, name=FS_NAME_PARENT_NET),
               fs_long("2026-03-31", "A", 300, name=FS_NAME_PARENT_NET), fs_long("2026-03-31", "B", 300, name=FS_NAME_PARENT_NET)]
        self.assertEqual(d(two), {"2026-03-31": 300})

    def test_consolidated_income_is_used_only_when_it_reproduces_the_reported_eps(self):
        """來源只有本期淨利（含非控制權益）時：除以那一季的股數，跟公布的 EPS 差不超過 5% 才當歸屬母公司淨利。對照組：不核對就用 → 這一條會紅。"""
        f = A.fs_parent_net
        self.assertEqual(f({"IncomeAfterTaxes": 208}, None, 2.0, 1000), (208, A.FS_NET_CHECKED, None))                            # 差 4%
        v, src, why = f({"IncomeAfterTaxes": 212}, None, 2.0, 1000)                                                               # 差 6%
        self.assertEqual((v, src), (None, None))
        self.assertEqual(why, "來源沒有歸屬母公司淨利；本期淨利（含非控制權益）÷ 股數是 2.12，跟公布的 EPS 2.00 差超過 5%，不拿它當歸屬母公司淨利")
        self.assertEqual(f({"IncomeAfterTaxes": 212}, 200, 2.0, 1000), (200, A.FS_NET_DIRECT, None))                              # 有直接給的就用它、不必核對
        self.assertEqual(f({"IncomeAfterTaxes": 200}, None, 2.0, None)[2], "來源沒有歸屬母公司淨利；那一季的資產負債表沒有股本，沒辦法用公布的 EPS 核對本期淨利")
        self.assertIsNone(f({"IncomeAfterTaxes": 200}, None, 0, 1000)[0])                                                         # EPS 是 0：沒得核對
        self.assertEqual(f({"IncomeAfterTaxes": -200}, None, -2.0, 1000), (-200, A.FS_NET_CHECKED, None))                         # 虧損的季一樣核對
        self.assertEqual(f({"EquityAttributableToOwnersOfParent": 250}, None, 2.0, 1000)[2], "來源沒有歸屬母公司淨利，也沒有本期淨利")
        e = fs_entry(bodies=fs_bodies(TaiwanStockFinancialStatements=fs_body(fs_statement_rows(minority=30))))                    # 非控制權益 30：每一季都對不上
        last = e["quarters"][-1]
        self.assertEqual((last["netIncomeParent"], last["marginPct"]), (None, None))
        self.assertEqual(last["netIncomeReason"], "來源沒有歸屬母公司淨利；本期淨利（含非控制權益）÷ 股數是 2.30，跟公布的 EPS 2.00 差超過 5%，不拿它當歸屬母公司淨利")
        self.assertIsNone(e["ttm"]["roePct"])
        self.assertNotIn("nextQuarter", e["forecast"])
        self.assertIn("2025Q3：來源沒有歸屬母公司淨利；本期淨利（含非控制權益）÷ 股數是 1.30，跟公布的 EPS 1.00 差超過 5%", e["forecast"]["reason"])

    def test_equity_comes_from_the_balance_sheet_only(self):
        """權益只從資產負債表拿；綜合損益表裡同名的那一列（綜合損益總額）不會被當成權益。"""
        q, _rev, bal = fs_parsed()
        self.assertEqual((bal["2026-06-30"][A.FS_EQUITY_PARENT], bal["2025-06-30"][A.FS_EQUITY_PARENT]), (5000, 3000))
        t = fs_entry()["ttm"]                                                                       # 綜合損益表那一列是 250、350…，拿它當權益 ROE 會是好幾百 %
        self.assertEqual((t["roePct"], t["equityFrom"], t["equityThrough"]), (20.0, "2025-06-30", "2026-06-30"))
        self.assertEqual(A.fs_ttm(q, {})["roeReason"], "資料不足：缺 2025-06-30 或 2026-06-30 的權益（期初、期末）")

    def test_block_carries_the_words_the_page_prints_for_each_kind(self):
        """2026-12-22 裁決丙：畫面逐季標出用的是哪一種。字只有一份（FS_NET_LABELS），寫進 JSON 給前端照印。
        對照組：兩種的字對調、或 JSON 沒帶這份標籤 → 這一條會紅。"""
        blk = A.build_fundamentals(FS_ASSETS, FsFetcher(), False, None, [], NOW)
        self.assertEqual(blk["netIncomeLabels"], {"direct": "來源直接給", "checked": "本期淨利，EPS 核對過"})
        self.assertEqual(set(blk["netIncomeLabels"]), {A.FS_NET_DIRECT, A.FS_NET_CHECKED})
        self.assertIsNot(blk["netIncomeLabels"], A.FS_NET_LABELS)                                  # 給出去的是副本
        why = blk["method"]["netIncome"]
        self.assertIn("「來源直接給」＝來源的綜合損益表直接有那一列", why)
        self.assertIn("「本期淨利，EPS 核對過」＝來源沒有那一列，用的是本期淨利（含非控制權益）", why)
        self.assertIn("跟公布的 EPS 差不超過 5%", why)
        self.assertEqual(A.FS_SHARE_CHECK_PCT, 5.0)                                                 # 門檻沒有因為這一包而動

    def test_roe_and_margins_say_which_kind_each_quarter_used(self):
        """ROE 與推算的淨利率各帶一份清單：用到的那四季，各是哪一種。對照組：清單漏季、或一律寫成同一種 → 這一條會紅。"""
        four = ["2025Q3", "2025Q4", "2026Q1", "2026Q2"]
        e = fs_entry()                                                                              # 假資料沒有直接給的那一列：四季都是核對過的本期淨利
        want = [{"q": q, "source": A.FS_NET_CHECKED} for q in four]
        self.assertEqual(e["ttm"]["netIncomeSources"], want)
        self.assertEqual(e["forecast"]["basis"]["netIncomeSources"], want)
        self.assertEqual([m["q"] for m in e["forecast"]["basis"]["margins"]], four)                 # 跟淨利率那一份是同樣的四季、同樣的順序
        d = fs_entry(bodies=fs_bodies(TaiwanStockFinancialStatements=fs_body(fs_statement_rows(minority=30, direct="NetIncomeParent"))))
        self.assertEqual(d["ttm"]["netIncomeSources"], [{"q": q, "source": A.FS_NET_DIRECT} for q in four])
        self.assertEqual(d["forecast"]["basis"]["netIncomeSources"], [{"q": q, "source": A.FS_NET_DIRECT} for q in four])
        # 只有最新一季有直接給的那一列（196，跟本期淨利 200 不一樣）：那一季用它、標 direct，其他三季照舊
        mixed = fs_statement_rows() + [fs_long("2026-06-30", "NetIncomeParent", 196, name=FS_NAME_PARENT_NET)]
        m = fs_entry(bodies=fs_bodies(TaiwanStockFinancialStatements=fs_body(mixed)))
        self.assertEqual([x["source"] for x in m["ttm"]["netIncomeSources"]], [A.FS_NET_CHECKED, A.FS_NET_CHECKED, A.FS_NET_CHECKED, A.FS_NET_DIRECT])
        self.assertEqual(m["forecast"]["basis"]["netIncomeSources"], m["ttm"]["netIncomeSources"])
        self.assertEqual([r.get("netIncomeSource") for r in m["quarters"][-4:]], [x["source"] for x in m["ttm"]["netIncomeSources"]])   # 跟季表每一季寫的一樣
        self.assertEqual((m["quarters"][-1]["netIncomeParent"], m["quarters"][-1]["marginPct"]), (196, 19.6))
        self.assertEqual(m["ttm"]["roePct"], 19.9)                # (100＋200＋300＋196) ÷ 4000；算法沒變：有直接給的就用它

    def test_no_kind_list_when_the_number_itself_is_missing(self):
        """ROE 或淨利率算不出來時不帶這份清單（原因已經寫在資料不足那一句）。對照組：算不出來也硬給一份 → 這一條會紅。"""
        e = fs_entry(bodies=fs_bodies(TaiwanStockFinancialStatements=fs_body(self.without("IncomeAfterTaxes"))))
        self.assertNotIn("netIncomeSources", e["ttm"])
        self.assertEqual(list(e["forecast"]), ["reason"])
        q, _rev, bal = fs_parsed()
        del bal["2025-06-30"]                                                                       # 淨利都在、少的是期初權益
        self.assertNotIn("netIncomeSources", A.fs_ttm(q, bal))
        self.assertEqual(A.fs_net_sources([]), [])

    def test_block_says_where_the_profit_number_comes_from(self):
        blk = A.build_fundamentals(FS_ASSETS, FsFetcher(), False, None, [], NOW)
        self.assertEqual(blk["notes"][-1], A.FS_NET_NOTE)
        for piece in ("淨利（淨損）歸屬於母公司業主", "本期淨利（淨損）", "差不超過 5% 時才用", "綜合損益總額歸屬於母公司業主", "不拿來算任何獲利數字"):
            self.assertIn(piece, A.FS_NET_NOTE)
        self.assertIn("資產負債表的歸屬於母公司業主之權益", blk["method"]["ttm"])
        self.assertEqual((A.FS_NET_INCOME, A.FS_EQUITY_PARENT), ("IncomeAfterTaxes", "EquityAttributableToOwnersOfParent"))


class TestFundamentalsRevenue(unittest.TestCase):
    def test_month_comes_from_revenue_year_and_month_not_from_date(self):
        """來源的 date 欄是次月 1 日：2026-09-01 那一列是 8 月的營收。對照組：拿 date 欄當月份 → 這一條會紅。"""
        rev, dropped = A.fs_monthly_revenue(fs_revenue_rows(), NOW.date())
        self.assertEqual(max(rev), "2026-08")
        self.assertEqual(rev["2026-08"], {"month": "2026-08", "revenue": 500, "sourceDate": "2026-09-01", "created": "2026-09-10"})
        self.assertEqual(rev["2026-07"]["revenue"], 400)
        self.assertEqual(dropped, 0)
        self.assertNotIn("2026-09", rev)

    def test_rows_without_a_month_are_dropped_not_guessed(self):
        bad = [{"date": "2026-09-01", "stock_id": FS_CODE, "revenue": 700},                       # 沒有所屬月份：不拿 date 去猜
               {"date": "2026-09-01", "stock_id": FS_CODE, "revenue": 0, "revenue_year": 2026, "revenue_month": 8},
               {"date": "2026-09-01", "stock_id": FS_CODE, "revenue": 700, "revenue_year": 2026, "revenue_month": 13}]
        rev, dropped = A.fs_monthly_revenue(bad, NOW.date())
        self.assertEqual((rev, dropped), ({}, 3))

    def test_unfinished_months_are_never_used(self):
        """不偷看未來：今天所在的月份與之後的月份，就算來源給了也不收。對照組：拿掉這一條 → 推算會吃到 9000，這一條會紅。"""
        extra = [{"date": "2026-10-01", "stock_id": FS_CODE, "revenue": 9000, "revenue_year": 2026, "revenue_month": 9},
                 {"date": "2026-11-01", "stock_id": FS_CODE, "revenue": 9000, "revenue_year": 2026, "revenue_month": 10}]
        rev, dropped = A.fs_monthly_revenue(fs_revenue_rows(extra=extra), NOW.date())
        self.assertEqual((max(rev), dropped), ("2026-08", 2))
        e = fs_entry(bodies=fs_bodies(TaiwanStockMonthRevenue=fs_body(fs_revenue_rows(extra=extra))))
        self.assertEqual(e["forecast"]["nextQuarter"]["months"][2], {"month": "2026-09", "revenue": 400, "kind": "代入"})
        self.assertEqual(e["revenue"]["droppedRows"], 2)
        self.assertEqual(e["revenue"]["through"], "2026-08")

    def test_thirteen_months_with_year_on_year(self):
        """對照組：年增率拿前一個月比（不是去年同月）→ 這一條會紅。"""
        r = fs_entry()["revenue"]
        self.assertEqual(len(r["months"]), A.FS_REVENUE_MONTHS)
        self.assertEqual((r["months"][0]["month"], r["months"][-1]["month"], r["through"], r["label"]), ("2025-08", "2026-08", "2026-08", "單一來源"))
        self.assertEqual(r["months"][-1], {"month": "2026-08", "revenue": 500, "yoyPct": 66.67, "created": "2026-09-10"})
        self.assertEqual(r["months"][-2]["yoyPct"], 33.33)
        short, _d = A.fs_monthly_revenue(fs_revenue_rows(first="2026-01"), NOW.date())
        t = A.fs_revenue_table(short)
        self.assertEqual(len(t["months"]), 8)
        self.assertIsNone(t["months"][-1]["yoyPct"])
        self.assertEqual(t["months"][-1]["yoyReason"], "資料不足：沒有去年同月（2025-08）的營收")
        self.assertEqual(A.fs_revenue_table({}), {"months": [], "reason": "資料不足：來源這段期間沒有月營收"})


class TestFundamentalsForecast(unittest.TestCase):
    def test_two_months_published(self):
        """9/24：7、8 月已公布（400、500），9 月用 6～8 月的平均 400 代入 → 季營收 1300；淨利率 10／20／30%、股數 100 → EPS 1.3／2.6／3.9。
        對照組：淨利率取錯季數、或代入用錯月數 → 這一條會紅。"""
        f = fs_entry()["forecast"]
        nq = f["nextQuarter"]
        self.assertEqual((f["label"], f["madeOn"]), ("推算", "2026-09-24"))
        self.assertEqual(nq["months"], [{"month": "2026-07", "revenue": 400, "kind": "已公布"}, {"month": "2026-08", "revenue": 500, "kind": "已公布"},
                                        {"month": "2026-09", "revenue": 400, "kind": "代入"}])
        self.assertEqual((nq["q"], nq["monthsActual"], nq["revenue"], nq["epsLow"], nq["epsMid"], nq["epsHigh"]), ("2026Q3", 2, 1300, 1.3, 2.6, 3.9))
        b = f["basis"]
        self.assertEqual((b["statementsThrough"], b["revenueThrough"], b["fillMonths"], b["fillRevenue"]), ("2026Q2", "2026-08", ["2026-06", "2026-07", "2026-08"], 400))
        self.assertEqual(b["margins"], [{"q": "2025Q3", "pct": 10.0}, {"q": "2025Q4", "pct": 20.0}, {"q": "2026Q1", "pct": 30.0}, {"q": "2026Q2", "pct": 20.0}])
        self.assertEqual((b["marginLowPct"], b["marginMidPct"], b["marginHighPct"]), (10.0, 20.0, 30.0))
        self.assertEqual((b["shareCount"], b["shareDate"], b["parValue"], b["impliedEps"], b["reportedEps"]), (100, "2026-06-30", 10.0, 2.0, 2.0))

    def test_one_month_published(self):
        """8/20：只有 7 月已公布；8、9 月各用 5～7 月的平均（300＋300＋400）÷ 3 代入。"""
        q, rev, bal = fs_parsed(now=fs_at("2026-08-20"))
        nq = A.fs_forecast(q, rev, bal, "2026-08-20")["nextQuarter"]
        self.assertEqual([(m["revenue"], m["kind"]) for m in nq["months"]], [(400, "已公布"), (333, "代入"), (333, "代入")])
        self.assertEqual((nq["monthsActual"], nq["revenue"], nq["epsLow"], nq["epsMid"], nq["epsHigh"]), (1, 1066, 1.07, 2.13, 3.2))

    def test_no_month_published(self):
        """7/20：下一季一個月都還沒公布，三個月都用 4～6 月的平均 300 代入。"""
        q, rev, bal = fs_parsed(now=fs_at("2026-07-20"))
        f = A.fs_forecast(q, rev, bal, "2026-07-20")
        nq = f["nextQuarter"]
        self.assertEqual((f["basis"]["fillMonths"], nq["monthsActual"], nq["revenue"]), (["2026-04", "2026-05", "2026-06"], 0, 900))
        self.assertEqual((nq["epsLow"], nq["epsMid"], nq["epsHigh"]), (0.9, 1.8, 2.7))
        self.assertTrue(all(m["kind"] == "代入" for m in nq["months"]))

    def test_all_three_months_published(self):
        """10/20：季報還沒出、三個月的營收都公布了 → 整季都是實際營收。"""
        q, rev, bal = fs_parsed(now=fs_at("2026-10-20"), revenue=fs_revenue_rows(last="2026-09", months={"2026-07": 400, "2026-08": 500, "2026-09": 600}))
        nq = A.fs_forecast(q, rev, bal, "2026-10-20")["nextQuarter"]
        self.assertEqual((nq["monthsActual"], nq["revenue"], nq["epsLow"], nq["epsMid"], nq["epsHigh"]), (3, 1500, 1.5, 3.0, 4.5))

    def test_full_year_adds_published_quarters_and_forecast_quarters(self):
        """全年＝已公布的 Q1、Q2（3＋2）＋推算的 Q3（1.3／2.6／3.9）與 Q4（三個月都代入 400：1.2／2.4／3.6）。
        對照組：全年只加已公布的季、或漏掉一季 → 這一條會紅。"""
        fy = fs_entry()["forecast"]["fullYear"]
        self.assertEqual((fy["year"], fy["actual"]), (2026, [{"q": "2026Q1", "eps": 3.0}, {"q": "2026Q2", "eps": 2.0}]))
        self.assertEqual(fy["forecast"], [{"q": "2026Q3", "monthsActual": 2, "epsLow": 1.3, "epsMid": 2.6, "epsHigh": 3.9},
                                          {"q": "2026Q4", "monthsActual": 0, "epsLow": 1.2, "epsMid": 2.4, "epsHigh": 3.6}])
        self.assertEqual((fy["monthsActual"], fy["epsLow"], fy["epsMid"], fy["epsHigh"]), (8, 7.5, 10.0, 12.5))

    def test_first_quarter_of_a_new_year_forecasts_all_four_quarters(self):
        """最新一季是 Q4 時，下一季是隔年 Q1：全年四季都是推算。"""
        quarters = FS_QUARTERS[2:] + [("2026-09-30", 100), ("2026-12-31", 200)]
        q, rev, bal = fs_parsed(now=fs_at("2027-02-20"), quarters=quarters, revenue=fs_revenue_rows(last="2027-01", months={}))
        f = A.fs_forecast(q, rev, bal, "2027-02-20")
        self.assertEqual((f["nextQuarter"]["q"], f["nextQuarter"]["monthsActual"]), ("2027Q1", 1))
        fy = f["fullYear"]
        self.assertEqual((fy["year"], fy["actual"], [x["q"] for x in fy["forecast"]], fy["monthsActual"]), (2027, [], ["2027Q1", "2027Q2", "2027Q3", "2027Q4"], 1))
        self.assertEqual((fy["epsLow"], fy["epsMid"], fy["epsHigh"]), (3.6, 7.2, 10.8))                # 每季 900 × 10／20／30% ÷ 100

    def test_gap_in_the_year_means_no_full_year(self):
        q, rev, bal = fs_parsed()
        q.pop(A.fs_qindex((2026, 1)))
        f = A.fs_forecast(q, rev, bal, "2026-09-24")
        self.assertIn("reason", f)                                                                  # 近四季不齊，淨利率也算不出來
        self.assertEqual(f["reason"], "資料不足：近 4 季的營收或歸屬母公司淨利不齊，算不出淨利率")

    def test_share_count_that_does_not_reproduce_the_reported_eps_stops_the_forecast(self):
        """股本 2000（股數 200）回算最新一季 EPS＝1.00，公布的是 2.00 → 不推算。對照組：拿掉這個檢查 → 這一條會紅。
        （來源直接給歸屬母公司淨利的情況才走得到這一關；來源只有本期淨利時，同樣的不合在更前面就被擋下，見 TestFundamentalsNetIncome。）"""
        q, rev, bal = fs_parsed(capital=2000, direct="NetIncomeParent")
        f = A.fs_forecast(q, rev, bal, "2026-09-24")
        self.assertEqual(f, {"reason": "資料不足：股本 ÷ 10 算出的股數對不上公布的 EPS（2026Q2 回算 1.00、公布 2.00，差超過 5%），不推算"})
        q0, rev0, bal0 = fs_parsed(capital=2000)                                                    # 來源只有本期淨利：每一季都對不上公布的 EPS
        self.assertEqual(A.fs_forecast(q0, rev0, bal0, "2026-09-24"), {"reason": (
            "資料不足：近 4 季的營收或歸屬母公司淨利不齊，算不出淨利率（2025Q3：來源沒有歸屬母公司淨利；"
            "本期淨利（含非控制權益）÷ 股數是 0.50，跟公布的 EPS 1.00 差超過 5%，不拿它當歸屬母公司淨利）")})
        ok, rev2, bal2 = fs_parsed(capital=1040)                                                    # 差 3.8%：在 5% 以內，照算
        self.assertIn("nextQuarter", A.fs_forecast(ok, rev2, bal2, "2026-09-24"))
        q3, rev3, bal3 = fs_parsed()
        del bal3["2026-06-30"]
        self.assertEqual(A.fs_forecast(q3, rev3, bal3, "2026-09-24"), {"reason": "資料不足：2026-06-30 的資產負債表沒有股本，算不出股數"})
        self.assertEqual(A.fs_forecast({}, {}, {}, "2026-09-24"), {"reason": "資料不足：來源沒有季報"})
        q4, _r, bal4 = fs_parsed()
        few, _d = A.fs_monthly_revenue(fs_revenue_rows(first="2026-07"), NOW.date())
        self.assertEqual(A.fs_forecast(q4, few, bal4, "2026-09-24"), {"reason": "資料不足：已公布的月營收不到 3 個月"})

    def test_forecast_always_carries_its_label(self):
        """對照組：把「推算」的標示拿掉 → 這一條會紅。"""
        e = fs_entry()
        self.assertEqual(A.LABEL_FORECAST, "推算")
        self.assertEqual(e["forecast"]["label"], "推算")
        blk = A.build_fundamentals(FS_ASSETS, FsFetcher(), False, None, [], NOW)
        self.assertEqual(blk["forecastLabel"], "推算")
        self.assertIn("標「推算」的數字是照上面的規則算出來的", blk["notes"][1])
        self.assertIn("一律標「推算」", A.FS_NOTE)


class TestFundamentalsLog(unittest.TestCase):
    def test_pending_forecast_is_logged_once_the_quarter_is_published(self):
        """9/24 推算 2026Q3 是 1.3～3.9；11/20 那一季的季報出來（EPS 1.0）→ 記一筆「公布前最後一次推算 vs 實際」。"""
        first = fs_entry()
        self.assertEqual(first["forecastLog"], [])
        self.assertEqual(first["pendingForecasts"], {"2026Q3": {"madeOn": "2026-09-24", "monthsActual": 2, "epsLow": 1.3, "epsMid": 2.6, "epsHigh": 3.9}})
        later = fs_bodies(TaiwanStockFinancialStatements=fs_body(fs_statement_rows(FS_QUARTERS + [("2026-09-30", 100)])),
                          TaiwanStockBalanceSheet=fs_body(fs_balance_rows(FS_QUARTERS + [("2026-09-30", 100)])),
                          TaiwanStockMonthRevenue=fs_body(fs_revenue_rows(last="2026-10")))
        second = fs_entry(now=fs_at("2026-11-20"), bodies=later, prev=first)
        self.assertEqual(second["forecastLog"], [{"q": "2026Q3", "label": "推算", "madeOn": "2026-09-24", "monthsActual": 2,
                                                  "epsLow": 1.3, "epsMid": 2.6, "epsHigh": 3.9, "actualEps": 1.0, "actualDate": "2026-09-30",
                                                  "inRange": False, "loggedOn": "2026-11-20"}])
        self.assertEqual(sorted(second["pendingForecasts"]), ["2026Q4"])                             # 換成下一季的推算在等

    def test_log_is_append_only(self):
        """對照組：重寫舊的那幾筆、或同一季記兩次 → 這一條會紅。"""
        old = [{"q": "2025Q4", "label": "推算", "madeOn": "2026-01-05", "monthsActual": 3, "epsLow": 1.0, "epsMid": 2.0, "epsHigh": 3.0,
                "actualEps": 2.0, "actualDate": "2025-12-31", "inRange": True, "loggedOn": "2026-03-01", "note": "舊紀錄多一個欄位也原樣留著"}]
        prev = {"status": "ok", "forecastLog": json.loads(json.dumps(old)),
                "pendingForecasts": {"2026Q2": {"madeOn": "2026-07-30", "monthsActual": 3, "epsLow": 1.5, "epsMid": 2.5, "epsHigh": 3.5},
                                     "2025Q4": {"madeOn": "2026-02-01", "monthsActual": 3, "epsLow": 9.0, "epsMid": 9.0, "epsHigh": 9.0}}}
        e = fs_entry(prev=prev)
        self.assertEqual(e["forecastLog"][0], old[0])                                               # 舊的那一筆一個字都沒動
        self.assertEqual(len(e["forecastLog"]), 2)                                                  # 2025Q4 已經記過，不記第二次
        new = e["forecastLog"][1]
        self.assertEqual((new["q"], new["actualEps"], new["inRange"], new["madeOn"], new["loggedOn"]), ("2026Q2", 2.0, True, "2026-07-30", "2026-09-24"))
        again = fs_entry(prev=e)
        self.assertEqual(again["forecastLog"], e["forecastLog"])                                    # 再跑一輪：不多、不少、不變
        self.assertEqual(again["pendingForecasts"], e["pendingForecasts"])

    def test_pending_keeps_the_last_forecast_before_publication(self):
        """同一季還沒公布時，等著的那一筆換成最新的推算（公布時記下的就是「公布前最後一次」）。"""
        q, rev, bal = fs_parsed(now=fs_at("2026-08-20"))
        early = A.fs_forecast(q, rev, bal, "2026-08-20")
        pending, log = A.fs_update_log(None, q, early, "2026-08-20")
        self.assertEqual((pending["2026Q3"]["epsMid"], pending["2026Q3"]["monthsActual"], log), (2.13, 1, []))
        e = fs_entry(prev={"pendingForecasts": pending, "forecastLog": log})
        self.assertEqual(e["pendingForecasts"]["2026Q3"], {"madeOn": "2026-09-24", "monthsActual": 2, "epsLow": 1.3, "epsMid": 2.6, "epsHigh": 3.9})

    def test_broken_pending_rows_are_not_logged(self):
        q, _rev, _bal = fs_parsed()
        pending, log = A.fs_update_log({"pendingForecasts": {"2026Q2": {"madeOn": "x"}, "2026Q1": "不是物件"}, "forecastLog": ["不是物件"]}, q, None, "2026-09-24")
        self.assertEqual((pending, log), ({}, []))


class TestFundamentalsBlock(unittest.TestCase):
    def setUp(self):
        self.w = World(patch=False)

    def tearDown(self):
        self.w.close()

    def build(self, f, offline=False, now=NOW):
        problems = []
        return A.build_fundamentals(FS_ASSETS, f, offline, self.w.paths, problems, now), problems

    def test_every_asset_gets_one_of_the_four_statuses(self):
        """美股個股＝未接來源（資料不足那一類），不是不適用；ETF、黃金、匯率、指數＝不適用；國際換算估算不自成一筆。
        對照組：美股個股寫成不適用 → 這一條會紅。"""
        f = FsFetcher()
        blk, problems = self.build(f)
        self.assertEqual(problems, [])
        self.assertEqual(sorted(blk["assets"]), ["fakeus", "fx_usd", "gold_twd", "tw0001", "tw9999", "twii"])
        self.assertEqual(blk["assets"]["fakeus"], {"status": "noSource", "reason": "未接來源（這一版只有台股財報）"})
        for aid in ("tw0001", "gold_twd", "fx_usd", "twii"):
            self.assertEqual(blk["assets"][aid], {"status": "notApplicable", "reason": "這一類標的沒有財報（本益比、EPS 這些數字只有個股才有）"})
        self.assertEqual(blk["assets"]["tw9999"]["status"], "ok")
        self.assertEqual(blk["assets"]["tw9999"]["state"], {"key": "mid", "pct": 50.0, "window": "10y"})
        self.assertEqual(blk["thresholds"], {"window": "10y", "windowYears": 10, "lowPct": 20.0, "highPct": 80.0})
        self.assertEqual((blk["label"], blk["forecastLabel"]), ("單一來源", "推算"))
        self.assertEqual((A.fs_stock_code(FS_ASSETS[0]), A.fs_stock_code(FS_ASSETS[1]), A.fs_stock_code(FS_ASSETS[2])), (FS_CODE, "", None))

    def test_four_requests_all_to_finmind_for_the_one_stock(self):
        f = FsFetcher()
        self.build(f)
        self.assertEqual(f.count, 4)
        self.assertEqual([re.search(r"dataset=([A-Za-z]+)", u).group(1) for u in f.urls], [d for _k, d in A.FS_DATASETS])
        for u in f.urls:
            self.assertTrue(u.startswith("https://api.finmindtrade.com/api/v4/data?dataset="), u)
            self.assertIn("&data_id=9999&start_date=", u)
        self.assertIn("start_date=2016-08-24", f.urls[0])                                           # 10 年多一個月
        self.assertEqual(sorted(A.FS_FETCH_DAYS), sorted(k for k, _d in A.FS_DATASETS))

    def test_failed_source_is_unavailable_not_insufficient_and_keeps_no_old_numbers(self):
        """任何一個資料集抓不到：那個標的這一輪是「暫時讀不到」，記進錯誤；不換來源、不沿用上一輪的數字，只把推算對帳的紀錄原樣帶著。
        對照組：抓不到寫成資料不足、或悄悄沿用上一輪 → 這一條會紅。"""
        good, _p = self.build(FsFetcher())
        prev = good["assets"]["tw9999"]
        prev["forecastLog"] = [{"q": "2025Q4", "epsLow": 1.0, "epsMid": 2.0, "epsHigh": 3.0, "actualEps": 2.0}]
        self.w.write("analysis/risk.json", {"fundamentals": good})
        for ds in [d for _k, d in A.FS_DATASETS]:
            blk, problems = self.build(FsFetcher(fail=[ds]))
            e = blk["assets"]["tw9999"]
            self.assertEqual(sorted(e), ["forecastLog", "pendingForecasts", "reason", "status", "symbol"], ds)
            self.assertEqual((e["status"], e["reason"]), ("unavailable", "這一輪抓不到財報（假的失敗 HTTP 500）；不換來源、不沿用舊數字"))
            self.assertEqual(e["forecastLog"], prev["forecastLog"])
            self.assertEqual(e["pendingForecasts"], prev["pendingForecasts"])
            self.assertEqual(problems, ["財報 tw9999：這一輪抓不到（假的失敗 HTTP 500）"])
            self.assertEqual(blk["assets"]["fakeus"]["status"], "noSource")                         # 別的標的不受影響

    def test_finmind_error_inside_http_200_is_a_failure(self):
        """FinMind 超過用量時 HTTP 照樣回 200，錯誤只寫在 msg 裡：一樣是暫時讀不到。"""
        over = fs_bodies(TaiwanStockPER={"msg": "Requests reach the upper limit.", "status": 402})
        blk, problems = self.build(FsFetcher(over))
        self.assertEqual(blk["assets"]["tw9999"]["status"], "unavailable")
        self.assertIn("FinMind 回報失敗", problems[0])
        with self.assertRaises(fd.FetchError):
            A.fs_rows({"msg": "success", "status": 200, "data": "不是陣列"}, FS_CODE)
        with self.assertRaises(fd.FetchError):
            A.fs_rows(["不是物件"], FS_CODE)
        self.assertEqual(A.fs_rows(fs_body([fs_long("2026-06-30", "EPS", 1, code="1111"), "雜訊"]), FS_CODE), [])   # 別的代號的列不收

    def test_host_outside_the_allowlist_is_never_contacted(self):
        saved = fd.FINMIND_URL
        fd.FINMIND_URL = "https://rate.bot.com.tw/fake"
        try:
            f = FsFetcher()
            blk, problems = self.build(f)
        finally:
            fd.FINMIND_URL = saved
        self.assertEqual(f.count, 0)
        self.assertEqual(blk["assets"]["tw9999"]["status"], "unavailable")
        self.assertIn("台銀", problems[0])

    def test_offline_makes_no_request_and_reuses_the_last_good_entry(self):
        """對照組：離線也去抓 → 這一條會紅。"""
        f = FsFetcher()
        blk, problems = self.build(f, offline=True)
        self.assertEqual((f.count, problems), (0, []))
        self.assertEqual(blk["assets"]["tw9999"], {"status": "unavailable", "symbol": FS_CODE, "reason": "offline：沒有連網，這一輪沒有抓財報",
                                                   "pendingForecasts": {}, "forecastLog": []})
        good, _p = self.build(FsFetcher())
        self.w.write("analysis/risk.json", {"fundamentals": good})
        again, problems = self.build(f, offline=True)
        self.assertEqual((f.count, problems), (0, []))
        self.assertEqual(again["assets"]["tw9999"], good["assets"]["tw9999"])
        none, _p = A.build_fundamentals(FS_ASSETS, None, False, self.w.paths, [], NOW), None
        self.assertEqual(none["assets"]["tw9999"], good["assets"]["tw9999"])                        # 沒有連線物件也一樣不抓

    def test_unreadable_previous_file_is_reported(self):
        """上一輪的 risk.json 在、卻讀不懂：第三種狀態，記成錯誤；沒有這個檔、或檔裡還沒有這一塊不算錯。"""
        self.assertEqual(A.fs_load_previous(self.w.paths), ({}, None))
        self.w.write("analysis/risk.json", {"assets": {}})
        self.assertEqual(A.fs_load_previous(self.w.paths), ({}, None))
        self.w.write("analysis/risk.json", {"fundamentals": {"assets": "不是物件"}})
        self.assertEqual(A.fs_load_previous(self.w.paths), ({}, "格式不對（fundamentals 沒有 assets）"))
        with io.open(os.path.join(self.w.data, "analysis", "risk.json"), "w", encoding="utf-8") as fh:
            fh.write("{ 壞掉")
        blk, problems = self.build(FsFetcher())
        self.assertEqual(problems, ["財報：上一輪的 risk.json 讀不懂（JSONDecodeError），推算對帳的舊紀錄接不上，這一輪從空的記起"])
        self.assertEqual(blk["assets"]["tw9999"]["status"], "ok")

    def test_output_has_no_forbidden_keys_or_words(self):
        """公開輸出：沒有會裝個人資料的鍵名、沒有擋字串、沒有隱私樣式。"""
        from test_analysis_guards import json_key_hits, judgement_hits, privacy_hits
        blk, _p = self.build(FsFetcher())
        bad, _p2 = self.build(FsFetcher(fail=["TaiwanStockPER"]))
        for obj in (blk, bad, A.fs_forecast({}, {}, {}, "2026-09-24")):
            text = json.dumps(obj, ensure_ascii=False)
            self.assertEqual(json_key_hits(obj), [])
            self.assertEqual(judgement_hits(text), [])
            self.assertEqual(privacy_hits(text), [])
        self.assertEqual(judgement_hits(A.FS_NOTE), [])


class TestFundamentalsRun(unittest.TestCase):
    """接進 run()：財報住在 risk.json（不多任何新檔）；只在正式那一輪抓；讀上一輪的紀錄要在覆寫之前。"""

    def setUp(self):
        self.w = World()
        fill_world(self.w)
        self.assets = json.loads(json.dumps(ASSETS))
        self.assets["assets"].append({"id": "tw9999", "name": "假個股", "group": "台股", "assetClass": "stock", "owner": "cloud",
                                      "type": "twse_stock", "symbol": FS_CODE, "currency": "TWD"})
        self.w.write("assets.json", self.assets)

    def tearDown(self):
        self.w.close()

    def test_offline_run_writes_the_block_into_risk_json_and_no_new_file(self):
        before = sorted(os.listdir(self.w.paths["analysis"]))
        with redirect_stdout(io.StringIO()):
            status, code = A.run("review", offline=True, now=NOW)
        risk = self.w.read("analysis/risk.json")
        self.assertEqual((code, status["requests"]), (0, 0))
        self.assertEqual(sorted(risk["fundamentals"]["assets"]), sorted(a["id"] for a in self.assets["assets"]))
        self.assertEqual(risk["fundamentals"]["assets"]["tw9999"]["status"], "unavailable")
        self.assertEqual(risk["fundamentals"]["assets"]["gspc"]["status"], "notApplicable")
        self.assertEqual(risk["method"]["fundamentals"], A.FS_NOTE)
        self.assertEqual(sorted(set(os.listdir(self.w.paths["analysis"])) - set(before)), ["cost.json", "decompose.json", "fx.json", "risk.json", "status.json"])
        self.assertNotIn("data/analysis/fundamentals.json", status["produced"])
        import publish
        for p in status["produced"]:
            self.assertIn(p, publish.ANALYSIS_PATHS)                                                # 寫出來的每個分析檔，雲端都會提交

    def test_previous_log_survives_the_rewrite_of_risk_json(self):
        """run() 每一輪整個重寫 risk.json：上一輪的推算對帳要先讀出來再寫回去。對照組：先寫檔才讀 → 紀錄會不見，這一條會紅。"""
        good = A.build_fundamentals(self.assets["assets"], FsFetcher(), False, self.w.paths, [], NOW)
        good["assets"]["tw9999"]["forecastLog"] = [{"q": "2025Q4", "epsLow": 1.0, "epsMid": 2.0, "epsHigh": 3.0, "actualEps": 2.0}]
        self.w.write("analysis/risk.json", {"fundamentals": good})
        with redirect_stdout(io.StringIO()):
            A.run("review", offline=True, now=NOW)
        e = self.w.read("analysis/risk.json")["fundamentals"]["assets"]["tw9999"]
        self.assertEqual(e["forecastLog"], good["assets"]["tw9999"]["forecastLog"])
        self.assertEqual(e["forecast"]["nextQuarter"]["epsMid"], 2.6)

    def test_failed_fetch_reaches_risk_problems_and_status_errors(self):
        orig = A.build_fundamentals

        def live(assets, f, offline, paths, problems, now):
            return orig(assets, FsFetcher(fail=["TaiwanStockBalanceSheet"]), False, paths, problems, now)
        A.build_fundamentals = live
        try:
            with redirect_stdout(io.StringIO()):
                status, code = A.run("review", offline=True, now=NOW)
        finally:
            A.build_fundamentals = orig
        risk = self.w.read("analysis/risk.json")
        self.assertEqual(code, 2)
        self.assertIn("財報 tw9999：這一輪抓不到（假的失敗 HTTP 500）", risk["problems"])
        self.assertIn("財報 tw9999：這一輪抓不到（假的失敗 HTTP 500）", status["errors"])
        self.assertEqual(risk["fundamentals"]["assets"]["tw9999"]["status"], "unavailable")
        self.assertIn("gspc", risk["assets"])                                                       # 風險照樣產出

    def test_dry_run_lists_the_requests_and_sends_none(self):
        with redirect_stdout(io.StringIO()) as out:
            status, code = A.run("review", dry_run=True, now=NOW)
        self.assertEqual((code, status["requests"]), (0, 0))
        self.assertIn("[tw9999] 財報：會抓 FinMind 的 TaiwanStockPER、TaiwanStockFinancialStatements、TaiwanStockMonthRevenue、TaiwanStockBalanceSheet", out.getvalue())
        self.assertNotIn("[gspc] 財報", out.getvalue())
        self.assertFalse(os.path.exists(os.path.join(self.w.paths["analysis"], "risk.json")))

    def test_only_the_review_slot_ever_runs_it(self):
        """輕量更新不碰分析：別的時段連程式都不往下跑。對照組：別的時段也照跑 → 這一條會紅。
        run 先換成假的：就算擋時段的那一行被改壞，這一條也只會紅，不會真的去連網、寫資料檔。"""
        called = []
        orig = A.run
        A.run = lambda *a, **k: (called.append(a[0] if a else k.get("slot")), ({"produced": [], "errors": [], "requests": 0}, 0))[1]
        try:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(A.main(["--slot", "midday"]), 2)
                self.assertEqual(A.main(["--slot", "light"]), 2)
                self.assertEqual(called, [])
                self.assertEqual(A.main(["--slot", "review"]), 0)
        finally:
            A.run = orig
        self.assertEqual(called, ["review"])


class TestFundamentalsDocsMatchConstants(unittest.TestCase):
    """docs/ANALYSIS.md 5.14、第 6 節的表格與名詞解釋寫的數字，跟 analyze.py 的常數相等（同一個門檻只有一份）。對照組：文件寫錯一個數字 → 紅。"""

    def read(self, rel):
        with io.open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            return fh.read()

    def section(self):
        doc = self.read("docs/ANALYSIS.md")
        return doc[doc.index("### 5.14 財報事實與 EPS 推算"):doc.index("## 6. 呈現原則")]

    def test_state_thresholds(self):
        sec, doc = self.section(), self.read("docs/ANALYSIS.md")
        years = dict(A.FS_WINDOW_YEARS)[A.FS_STATE_WINDOW]
        lo, hi = A.FS_PER_LOW_PCT, A.FS_PER_HIGH_PCT
        self.assertIn("只看本益比的近 %d 年百分位，低於 %g%%＝**本益比偏低**、高於 %g%%＝**本益比偏高**、其餘（含剛好 %g%%、%g%%）＝**中間**" % (years, lo, hi, lo, hi), sec)
        self.assertIn("各自列現值與%s的百分位" % "、".join("近 %d 年" % y for _, y in A.FS_WINDOW_YEARS), sec)
        row = [l for l in doc.split("\n") if l.strip().startswith("| 估值 | 本益比偏低／中間／本益比偏高 |")]
        self.assertEqual(len(row), 1)
        self.assertIn("本益比在自己近 %d 年的百分位低於 %g%%／%g%%～%g%%／高於 %g%%" % (years, lo, lo, hi, hi), row[0])
        self.assertIn("涵蓋不到九成", sec)
        self.assertEqual(A.MIN_COVERAGE, 0.9)

    def test_statement_revenue_and_forecast_numbers(self):
        sec = self.section()
        self.assertIn("最近 %d 季的單季 EPS" % A.FS_QUARTERS, sec)
        self.assertIn("近四季 EPS＝最近 %d 季單季 EPS 相加" % A.FS_TTM_QUARTERS, sec)
        self.assertIn("最近 %d 個月的營收與年增率" % A.FS_REVENUE_MONTHS, sec)
        self.assertIn("已公布的最近 %d 個月平均" % A.FS_FILL_MONTHS, sec)
        self.assertIn("淨利率取最近 %d 季的最低／平均／最高" % A.FS_MARGIN_QUARTERS, sec)
        self.assertIn("區間只反映過去 %d 季淨利率的高低" % A.FS_MARGIN_QUARTERS, sec)
        self.assertIn("股本 ÷ 面額 %g 元" % A.FS_PAR_VALUE, sec)
        self.assertIn("差超過 %g%% 就不推算" % A.FS_SHARE_CHECK_PCT, sec)
        self.assertIn("每個個股每輪 %d 個請求" % len(A.FS_DATASETS), sec)
        for _, dataset in A.FS_DATASETS:
            self.assertIn("`%s`" % dataset, sec)
        self.assertIn("一律標「%s」" % A.LABEL_FORECAST, sec)
        self.assertIn(A.FS_NO_SOURCE, sec)

    def test_net_income_rule(self):
        """Codex 第 1 輪 4992091947：文件寫的欄位與核對的門檻，跟程式一樣。"""
        sec = self.section()
        self.assertIn("沒有的話用 `%s`（本期淨利，含非控制權益）" % A.FS_NET_INCOME, sec)
        self.assertIn("跟公布的 EPS 差不超過 %g%% 時才用" % A.FS_SHARE_CHECK_PCT, sec)
        self.assertIn("綜合損益表裡 type 叫 `%s` 的那一項是「綜合損益總額歸屬於母公司業主」" % A.FS_EQUITY_PARENT, sec)
        self.assertIn("權益只從資產負債表拿", sec)

    def test_net_income_kind_words_live_in_one_place(self):
        """2026-12-22 裁決丙：文件寫的那兩種字跟 FS_NET_LABELS 一樣；前端三個檔都不另寫一份，只照 JSON 的 netIncomeLabels 印。"""
        sec = self.section()
        self.assertIn("寫「%s」或「%s」" % (A.FS_NET_LABELS[A.FS_NET_DIRECT], A.FS_NET_LABELS[A.FS_NET_CHECKED]), sec)
        for field in ("`FS_NET_LABELS`", "`fundamentals.netIncomeLabels`", "`ttm.netIncomeSources`", "`forecast.basis.netIncomeSources`", "`netIncomeReason`"):
            self.assertIn(field, sec)
        plain = self.read("js/plain.js")
        self.assertIn("「%s」" % re.search(r"var NET_UNLABELLED = '([^']+)';", plain).group(1), sec)
        for rel in ("js/plain.js", "js/analysis.js", "js/card-analysis.js"):
            src = self.read(rel)
            for word in A.FS_NET_LABELS.values():
                self.assertNotIn(word, src, rel)
        self.assertIn("fsNetCell(q, fs.netIncomeLabels)", self.read("js/analysis.js"))
        self.assertIn("roeNetNote(t, fs.netIncomeLabels)", self.read("js/card-analysis.js"))

    def test_card_and_page_wording_use_the_same_numbers(self):
        """卡片細節那一行與分析頁標題裡寫死的「8 季」「13 個月」，跟常數相等。"""
        ca = self.read("js/card-analysis.js")
        self.assertIn("'%d 季的 EPS、%d 個月的營收、推算的算法與「推算對實際」的紀錄'" % (A.FS_QUARTERS, A.FS_REVENUE_MONTHS), ca)
        sec = self.section()
        self.assertIn("%d 個名詞（本益比、股價淨值比、殖利率、EPS、ROE、月營收年增、推算）" % 7, sec)
        gl = self.read("js/glossary.js")
        for term in ("本益比", "股價淨值比", "殖利率", "EPS", "ROE", "月營收年增", "推算"):
            self.assertIn("'%s': '" % term, gl)


class TestMain(unittest.TestCase):
    def test_wrong_slot_does_nothing_and_returns_two(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(A.main(["--slot", "light"]), 2)
        self.assertIn("review", out.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
