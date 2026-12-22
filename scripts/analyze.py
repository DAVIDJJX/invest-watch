#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
analyze.py — InvestWatch 分析系列：每天 15:30 review 那一輪算一次的「風險」與「拆解」（A1-1）

這支程式只在雲端 review（15:30）那一次完整更新裡跑（.github/workflows/update-data.yml 只在
slot=review 呼叫它），做三件事：

  1. 維護 data/history-long/<id>.json：Yahoo 週線全歷史（雲端負責、有 Yahoo 代號的標的）
     ＋ USD/TWD 週線（FinMind 轉載的台銀每日牌價，每週取最後一個營業日）。
     一週只補抓一次：存檔最後一根早於「最近一個已完成週」的週一（今天所在 ISO 週的週一減 7 天）才發請求；
     只有週一那次 review 會抓，週一沒跑到週二會自動補。
  2. 算 data/analysis/risk.json：年化波動（1 年／5 年）、最大回檔、目前距歷史高點的回檔、
     相關係數矩陣（3 年、週報酬、ISO 週對齊、成對可用）。
  3. 算 data/analysis/decompose.json：台銀台幣金價 ≈ 國際金價 × USD/TWD ÷ 31.1035 ＋ 殘差；
     00646 月報酬 ≈ S&P 500 月報酬 ＋ 匯率效果 ＋ 殘差。
  4. （A1-2）算 data/analysis/cost.json：00646 追蹤差（主口徑 ^SP500TR 總報酬指數、對照口徑 ^GSPC，各 1 年／3 年）、
     ETF 折溢價（證交所 all_etf.txt 每個交易日存一筆到 data/analysis/nav/<id>.json：預估／確定分開、確定晚一天回填）、
     黃金存摺價差、實體條塊相對存摺的溢價；靜態成本表 data/analysis/static-costs.json 是手寫的、這裡只引用。
     ^SP500TR 只是基準序列（EXTRA_LONG_SERIES），不進 assets.json、不做卡片。

每一次都寫 data/analysis/status.json（上次執行時間、有沒有全部產出、錯誤清單）——
分析壞掉時頁面要看得出來，不能讓人以為數字是新的。

誠實規則（測試釘住）：
  * 每個日期都來自來源的時間戳（Yahoo K 棒的時間戳、FinMind 的 date 欄），絕不用「現在」充當資料日期。
  * Yahoo 週線用 period1=345600（1970-01-05，星期一）&period2=<現在>&interval=1wk，並檢查回應宣告的粒度
    【與】實際時間間距（range=max 會無聲地變成月線）；進行中的當週 K 棒（起始＋7 天 > 現在）不收。
    period1 一定要是星期一：Yahoo 把「一週」的起點對齊 period1 那一天的星期幾——用 0（1970-01-01 是星期四）
    會讓歷史夠長的 ^GSPC 變成「週四起」的週，跟其他標的差半週（2026-09-24 實跑發現）。
  * 視窗內資料不夠（缺 >10%）就寫「資料不足」，不硬算；00679B 的 10 年視窗一律「資料不足，2027-01 起才滿 10 年」。
  * 每個數字帶資料截止（哪一週／哪一天）、視窗長度、資料標籤（估算／單一來源／有對照／多來源一致）。
  * 主機白名單（scripts/net_policy.py）：不在名單上的主機連線都不發；台銀永遠拒絕。
  * 這支程式與它的輸出永遠不出現任何投資判斷用語；輸出只有事實與標籤。

結束碼：0 全部產出；2 有東西沒產出（status.json 的 errors 有內容）；1 程式本身壞掉。
workflow 對這一步 continue-on-error：分析壞掉絕不卡住行情與報告。

用法：
    python scripts/analyze.py --slot review               # 正式
    python scripts/analyze.py --slot review --offline     # 不連網：只用倉庫裡已有的 history-long 重算
    python scripts/analyze.py --slot review --dry-run     # 只列出這一輪會發哪些請求
    python scripts/analyze.py --adhoc FAKE.L --asset-class index_etf --out /tmp/adhoc
        # A1-3 試算：一支不在清單上的代號；結果只寫到 --out（必須在倉庫外），只在私人倉庫的 Actions 裡跑
"""
import argparse
import json
import math
import os
import re
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from urllib.parse import quote as url_quote

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import fetch_data as fd          # noqa: E402  共用 Fetcher、BROWSER_HEADERS、FinMind 解析、日線歷史讀取
import net_policy                # noqa: E402  主機白名單（台銀永遠拒絕）

DATA_DIR = os.path.join(ROOT, "data")
LONG_DIR = os.path.join(DATA_DIR, "history-long")
ANALYSIS_DIR = os.path.join(DATA_DIR, "analysis")
ASSETS_FILE = os.path.join(DATA_DIR, "assets.json")
LATEST_FILE = os.path.join(DATA_DIR, "latest.json")

TPE = timezone(timedelta(hours=8))
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
DAY = 86400
WEEK = 7 * DAY

GRAMS_PER_TROY_OUNCE = 31.1035          # 1 金衡盎司 = 31.1035 公克（台銀黃金存摺以公克計價）
FX_LONG_ID = "fx_usd"
FX_LONG_START = "2006-01-01"            # FinMind TaiwanExchangeRate 的起點（A0 實測：USD 自 2006-01-03 有效）
YAHOO_PERIOD1_MONDAY = 345600           # 1970-01-05 00:00 UTC（星期一）：Yahoo 的週會對齊 period1 的星期幾，所以不能用 0
INCREMENTAL_LOOKBACK_DAYS = 21          # 補抓時往前多要三週，讓合併有重疊、不會漏
WEEK_DEDUPE_NOTE = "2026-12 修正 Yahoo 週起點改變造成的重複週；之前的波動略為低估，相關係數也有小幅出入。"      # WK1：寫進 risk.json 的 notes
WINDOWS_WEEKS = {"1y": 52, "5y": 260}
MIN_COVERAGE = 0.9                      # 視窗內缺超過 10% 就資料不足
CORR_WEEKS = 156                        # 3 年
CORR_MIN_OVERLAP = 100
TEN_YEARS_WEEKS = 520

# ---- A1-2：成本 ----
# 不在 assets.json 裡、只當基準用的長歷史序列（2026-09-25 A1-2 探測：^SP500TR 週線 1988-01 起可用）
EXTRA_LONG_SERIES = [
    {"id": "sp500tr", "kind": "yahoo", "symbol": "^SP500TR", "name": "S&P 500 總報酬指數（含股息再投資）",
     "currency": "USD", "unit": "點", "assetClass": "index",
     "note": "只是 00646 追蹤差的基準序列，不進 assets.json、不做卡片"},
    # A1-6：人民幣拆解的基準（2026-09-27 探測 Y-17：CNY=X 週線 2001-06 起可用，currency=CNY）
    {"id": "usdcny", "kind": "yahoo", "symbol": "CNY=X", "name": "美元兌人民幣（一美元換幾元人民幣）",
     "currency": "CNY", "unit": "人民幣 / 1 美元", "assetClass": "fx", "riskExclude": True,
     "note": "只是人民幣拆解的基準序列，不進 assets.json、不做卡片、不進風險表與相關矩陣"},
]

# ---- A2a：趨勢（日線；全站只有這一份門檻，前端與文件都從這裡來，文件的數字有測試釘住）----
TREND_MA_DAYS = 200                                      # 200 日均線：最近 200 個收盤的簡單平均
TREND_RET_DAYS = 252                                     # 12 個月＝252 個交易日；算報酬要再多一點（起算那天），所以至少 253 點
TREND_NOTE = ("趨勢（trend）：日線（data/history，排除盤中的暫定點）最近 %d 個收盤的簡單平均，現價（最後一個收盤）相對它高或低幾 %%；"
              "12 個月報酬＝最後一個收盤相對 %d 個交易日前的收盤，價格報酬、不含息。只描述狀態，這裡沒有任何判斷。" % (TREND_MA_DAYS, TREND_RET_DAYS))

# ---- A1-6：匯率與換匯助手 ----
FX_CURRENCIES = (("fx_usd", "USD"), ("fx_cny", "CNY"))
FX_DAILY_WINDOW = 252                                    # 1 年（日線）
FX_MIN_DAILY = 227                                       # 1 年視窗至少要這麼多點——跟 js/indicators.js 同一個數字（252 × 0.9 進位）
FX_WEEK_WINDOWS = {"5y": 260, "10y": 520}
FX_BACKTEST_MONTHS = 36
FX_BACKTEST_LOOKBACK = 260
FX_BACKTEST_MIN_LOOKBACK = 234
FX_DECISION_WIN_SHARE = 55.0                             # 裁決門檻：B 贏的視窗比例（%）
FX_DECISION_MEDIAN = 0.5                                 # 裁決門檻：平均匯率改善的中位數（%），約一次即期價差
FX_BACKTEST_MODEL = "預算池"                             # 回測與本月試算用的模型；沿用上一次的結果之前先核對，模型換了就重算
FX_BACKTEST_SCHEMA = 2                                   # 回測結果的格式版本（2＝多了「贏得多的視窗來自哪一次事件」）；格式換了也重算
LABEL_SIMULATED = "歷史模擬"
FX_BANK_NOTE = "網銀或大額換匯的優惠不在計算內"
FX_CNY_NOTE = "人民幣匯率受人民銀行每日中間價管理，政策影響大，依歷史資料訂的規則可靠度低於股票"
FX_FOOT_NOTE = "以上為量化整理與歷史模擬，未經實盤驗證，不構成投資建議"
FX_OVERLAP_NOTE = "這些視窗逐月往後移、彼此大量重疊，不是獨立樣本；勝率的參考價值要打折"
# 證交所 all_etf.txt：正式抓法＝fetch_data 的標頭＋這個 Referer（2026-09-25 A1-2 探測：runner 上 200；沒有 Referer 會回 502「安全性考量」頁）
ALL_ETF_URL = "https://mis.twse.com.tw/stock/data/all_etf.txt"
ALL_ETF_HEADERS = {"Accept": "application/json, text/plain, */*", "Referer": "https://mis.twse.com.tw/stock/index.jsp"}
NAV_ASSETS = (("tw00646", "00646"), ("tw00679b", "00679B"))      # (assets.json 的 id, 證交所代號)
NAV_MIN_DAYS = 20                                                # 累積滿 20 個交易日才顯示中位數
NAV_MAX_ROWS = 800                                               # A1-4：回補三年（約 730 個交易日）之後還放得下；docs/ANALYSIS.md 5.5 寫的是同一個數字（有測試釘住）
NAV_BACKFILL_SUFFIX = ".backfill.json"                           # A1-4：回補的列放在 nav/<id>.backfill.json，每天這一輪只增不改地併進 nav/<id>.json
LABEL_BACKFILL = "回補"                                          # 回補的那些列的 officialLabel（scripts/backfill_nav.py 用同一個）
# 櫃買 30 日（all_etf 被擋時 00679B 的退路；只回最近 30 個交易日、日期沒有年份）
TPEX_URL = "https://info.tpex.org.tw/api/etfProduct?lang=zh-tw&query=00679B"
TPEX_HEADERS = {"Accept": "application/json, text/plain, */*", "Referer": "https://info.tpex.org.tw/ETF/zh/detail.html?query=00679B",
                "X-Requested-With": "XMLHttpRequest"}
TD_WINDOWS = {"1y": 52, "3y": 156}                                # 追蹤差視窗（週）
TD_MAX_BACK_WEEKS = 3                                            # 視窗起點那一週缺資料時，往前最多找幾週
GOLD_SPOT_NOTE = ("黃金現貨口徑暫缺：Yahoo 的 XAUUSD=X 與 XAU=X 在 2026-09-25 的探測都回 404（查無），"
                  "所以只能用 GC=F 期貨。GC=F 通常是兩三個月後到期的合約，價格比現貨高出大約融資成本"
                  "（年化幾 %，換成兩三個月就是零點幾 %）：公式值本身就比現貨高，台銀本行賣出低於公式值不代表台銀賣得比現貨便宜。")

# 資料標籤（David 的裁決：星星只給「方法」，資料的等級用文字）
LABEL_ESTIMATE, LABEL_SINGLE, LABEL_CROSSCHECKED, LABEL_MULTI = "估算", "單一來源", "有對照", "多來源一致"
LABEL_NOTES = {
    LABEL_ESTIMATE: "由公式或不同時點的資料推算出來的值，不是任何來源直接給的數字",
    LABEL_SINGLE: "只有一個來源，沒有拿別的來源對過",
    LABEL_CROSSCHECKED: "有拿別的來源核對過（核對的方法與日期寫在旁邊）",
    LABEL_MULTI: "兩個以上獨立來源給出一致的值",
}
LABEL_USER_INPUT = "使用者輸入"                        # A1-3：費用率由使用者輸入，不是任何來源給的
ADHOC_CLASSES = ("stock", "index_etf", "bond_etf", "commodity", "crypto", "fx", "index")   # 裁決：七類，不含 gold_tw（台銀黃金沒有 Yahoo 代號）
ADHOC_PENCE = "GBp"                                    # Yahoo 對倫敦掛牌的報價單位：便士。完全等於這個字串才 ÷100；GBP（英鎊）不動
ADHOC_TAX_NOTE = "註冊地造成的稅務差異（股息預扣稅、遺產稅）本系統不計算，需另查最新規定"
ADHOC_MAX_SYMBOL_LEN = 24
WRITE_ROOTS = None                                     # adhoc 模式設成 [--out]：之後任何寫檔不在裡面就拒絕（第二層保險）；正式模式 None＝不限制
FX_ORIGIN_NOTE = "原始出處：臺灣銀行牌告匯率（每日一筆，經 FinMind TaiwanExchangeRate 取得）"
FX_LABEL_NOTE = "有對照（2026-09-18 逐日稽核 136 天，FinMind 轉載值與台銀 CSV 完全一致）"
DATE_SOURCE_NOTES = {
    "yahoo-week": "Yahoo 週線 K 棒自己的時間戳（該週第一個交易日、交易所當地日期）；只收已完成的週",
    "finmind": "FinMind TaiwanExchangeRate 回應自己的 date 欄（台銀每日牌價）；每週取最後一個營業日",
}


class AnalyzeError(Exception):
    """這一項算不出來／抓不到（原因寫在訊息裡）；其他項照樣繼續。"""


# ==========================================================================
# 小工具
# ==========================================================================

def now_tpe():
    return datetime.now(TPE)


def iso(dt):
    return dt.isoformat(timespec="seconds")


def local_day(epoch_seconds, gmtoffset=0):
    """epoch → 交易所當地日期。不用 datetime.fromtimestamp：Windows 對 1970 以前的負數會出錯。"""
    return (EPOCH + timedelta(seconds=int(epoch_seconds) + int(gmtoffset or 0))).strftime("%Y-%m-%d")


def parse_day(s):
    return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()


def epoch_of_day(s):
    d = parse_day(s)
    return int((datetime(d.year, d.month, d.day, tzinfo=timezone.utc) - EPOCH).total_seconds())


def monday_of(s):
    d = parse_day(s)
    return d - timedelta(days=d.weekday())


def iso_week(s):
    y, w, _ = parse_day(s).isocalendar()
    return "%04d-W%02d" % (y, w)


def trading_week_day(s):
    """這一根週棒代表的那個交易週裡的一天：標星期日的往後挪一天，其他照舊。
    Yahoo 在 2026-09～10 把幾個標的的週起點標成星期日；星期日的 ISO 週是「前一週」，但那一根代表的是隔天開始的那一週（WK1）。
    匯率是台銀的營業日，沒有星期日，不受影響。"""
    d = parse_day(s)
    return d + timedelta(days=1) if d.weekday() == 6 else d


def trading_week_key(s):
    """交易週的鍵（"2026-W41"）：星期日先加一天再取 ISO 週，所以 10-04（日）與 10-05（一）是同一週。"""
    y, w, _ = trading_week_day(s).isocalendar()
    return "%04d-W%02d" % (y, w)


def trading_week_monday(s):
    """交易週的星期一（date）：給相關矩陣與拆解的週對齊用；星期日的棒算隔天那一週。"""
    d = trading_week_day(s)
    return d - timedelta(days=d.weekday())


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def quantile(xs, q):
    """分位數（線性內插，跟試算表的 PERCENTILE.INC 同一種算法）：q 介於 0～1。沒有資料回 None。"""
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def std_sample(xs):
    n = len(xs)
    if n < 2:
        return None
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def pearson(xs, ys):
    n = len(xs)
    if n < 2 or n != len(ys):
        return None
    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


def pct(x, nd=2):
    return None if x is None else round(x * 100.0, nd)


def sanitize(msg):
    """錯誤訊息進公開的 status.json 之前，把本機路徑洗掉（隱私鐵則：輸出不帶機器名與路徑）。"""
    s = str(msg)
    for root in (ROOT, ROOT.replace("\\", "/"), ROOT.replace("/", "\\")):
        if root:
            s = s.replace(root, "<repo>")
    return re.sub(r"[A-Za-z]:\\[^\s'\"]+", "<path>", s)[:400]


class WriteRefused(AnalyzeError):
    """adhoc 模式下寫到 --out 以外的地方：不是資料問題，是程式想寫進倉庫，一律擋。"""


def _norm_path(p):
    return os.path.normcase(os.path.realpath(os.path.abspath(p)))


def path_inside(path, root):
    """path 是否落在 root 底下（含 root 本身）；不同磁碟機算不在。"""
    a, b = _norm_path(path), _norm_path(root)
    try:
        return os.path.commonpath([a, b]) == b
    except ValueError:
        return False


def assert_write_allowed(path):
    """第二層保險：adhoc 模式下，不管路徑怎麼組出來，不在 --out 底下就拒寫（正式模式 WRITE_ROOTS 是 None、不限制）。"""
    if WRITE_ROOTS is None:
        return
    if not any(path_inside(path, r) for r in WRITE_ROOTS):
        raise WriteRefused("拒絕寫入 %s：adhoc 模式只准寫到 --out 目錄" % sanitize(path))


def write_json(path, obj):
    assert_write_allowed(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def default_paths():
    """所有讀寫的位置都從這一個字典來（A1-3 的 --out <倉庫外> 只要換掉它）。呼叫時才讀模組常數，測試可以改常數。"""
    return {"long": LONG_DIR, "analysis": ANALYSIS_DIR, "assets": ASSETS_FILE, "latest": LATEST_FILE, "history": fd.HIST_DIR}


def load_history_daily(aid, paths=None):
    """data/history/<id>.json 的 points（日線）；沒有就空清單。"""
    paths = paths or default_paths()
    p = os.path.join(paths["history"], "%s.json" % aid)
    if not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8") as fh:
            return (json.load(fh) or {}).get("points") or []
    except Exception:
        return []


def load_history_daily_checked(aid, paths=None):
    """趨勢用（A2a，Codex 第 3 輪）：跟 load_history_daily 讀同一個檔，但讀不到要說出來 → (points, 讀不到的原因)。
    沒有這個檔：([], None)，照舊算資料不足。檔在、但讀不到、讀不懂或格式不對：([], 原因)——第三種狀態，
    呼叫的那一邊要記成錯誤（同 A1-4 回補檔的做法）。load_history_daily 本身不動，別的面向照舊。"""
    paths = paths or default_paths()
    p = os.path.join(paths["history"], "%s.json" % aid)
    if not os.path.exists(p):
        return [], None
    try:
        with open(p, encoding="utf-8") as fh:
            j = json.load(fh)
    except Exception as e:                                       # noqa: B902
        return [], "讀不懂（%s）" % e.__class__.__name__
    if not isinstance(j, dict) or not isinstance(j.get("points"), list):
        return [], "格式不對（沒有 points 清單）"
    return j["points"], None


# ==========================================================================
# 連線：正式的 Fetcher ＋ 主機白名單
# ==========================================================================

class PolicedFetcher(fd.Fetcher):
    """fetch_data 的 Fetcher（同站禮貌間隔、429 等 10 秒重試一次），外加白名單：
    送出前先查主機；轉址的每一跳也查（requests 的 response hook）。"""

    def __init__(self, verbose=True):
        fd.Fetcher.__init__(self, verbose=verbose)
        self.session.hooks["response"].append(net_policy.response_hook)

    def get(self, url, **kw):
        net_policy.assert_host_allowed(url)
        return fd.Fetcher.get(self, url, **kw)


# ==========================================================================
# Yahoo 週線
# ==========================================================================

YAHOO_WEEKLY = "https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=%d&period2=%d&interval=1wk"


def yahoo_symbol(asset):
    """有 Yahoo 代號的標的：type=yahoo 用 symbol；台股用 yahooSymbol（00679B 是 .TWO）。"""
    if asset.get("type") == "yahoo":
        return asset.get("symbol")
    return asset.get("yahooSymbol")


def parse_yahoo_weekly(j, now_epoch=None):
    """Yahoo chart 回應 → 已完成的週線 K 棒 [{d, c, dateSource:"yahoo-week"}]。

    三道檢查，任何一道不過就丟 AnalyzeError、一根都不收：
      1. 回應宣告的粒度必須是 1wk（range=max 那種寫法會被無聲地換成 1mo，HTTP 照樣 200）。
      2. K 棒時間戳的中位間距必須是 6～8 天（宣告週線、實際月線也擋得住）。
      3. 進行中的當週不收：起始時間＋7 天 > 現在的那根還沒走完。
    另外：收盤價 null 的（整週休市）直接略過；尾端跟前一根同值、間距不到 6.5 天的即時點去掉。
    """
    chart = (j or {}).get("chart") or {}
    if chart.get("error"):
        raise AnalyzeError("Yahoo 回應錯誤：%s" % chart["error"])
    results = chart.get("result") or []
    if not results:
        raise AnalyzeError("Yahoo 沒有回傳 result")
    res = results[0]
    meta = res.get("meta") or {}
    gran = meta.get("dataGranularity")
    if gran != "1wk":
        raise AnalyzeError("要的是週線（1wk），Yahoo 回的是 %s——這種回應不收（range=max 會無聲地變成月線）" % gran)
    ts = res.get("timestamp") or []
    closes = ((((res.get("indicators") or {}).get("quote")) or [{}])[0] or {}).get("close") or []
    off = meta.get("gmtoffset")
    off = int(off) if isinstance(off, (int, float)) else 0
    pairs = [(int(t), float(c)) for t, c in zip(ts, closes) if c is not None and float(c) > 0]
    if len(pairs) < 2:
        raise AnalyzeError("有效的週線 K 棒不到 2 根")
    gaps = [(b[0] - a[0]) / float(DAY) for a, b in zip(pairs, pairs[1:])]
    med = median(gaps)
    if not (6.0 <= med <= 8.0):
        raise AnalyzeError("宣告是週線，但 K 棒的中位間距是 %.1f 天——不是真的週線，不收" % med)
    now_epoch = time.time() if now_epoch is None else now_epoch
    complete = [(t, c) for t, c in pairs if t + WEEK <= now_epoch]
    dropped = len(pairs) - len(complete)
    if len(complete) >= 2 and complete[-1][1] == complete[-2][1] and complete[-1][0] - complete[-2][0] < 6.5 * DAY:
        complete.pop()
    pts, seen = [], set()
    for t, c in complete:
        d = local_day(t, off)
        if d in seen:
            continue
        seen.add(d)
        pts.append({"d": d, "c": round(c, 6), "dateSource": "yahoo-week"})
    ftd = meta.get("firstTradeDate")
    weekdays = {}
    for p in pts:
        wd = parse_day(p["d"]).strftime("%a")
        weekdays[wd] = weekdays.get(wd, 0) + 1
    info = {"granularity": gran, "droppedInProgress": dropped, "currency": meta.get("currency"),
            "exchange": meta.get("exchangeName"), "name": meta.get("longName") or meta.get("shortName"),
            "firstTradeDate": local_day(ftd, off) if isinstance(ftd, (int, float)) else None,
            "dominantWeekday": max(weekdays, key=weekdays.get) if weekdays else None}
    return pts, info


def fetch_yahoo_weekly(f, symbol, period1, period2, now_epoch=None):
    url = YAHOO_WEEKLY % (url_quote(symbol, safe=""), int(period1), int(period2))
    j = f.get(url, delay=2.0, expect_json=True,
              headers={"Accept": "application/json, text/plain, */*"})
    return parse_yahoo_weekly(j, now_epoch)


# ==========================================================================
# FinMind 匯率 → 週線
# ==========================================================================

def weekly_from_daily_fx(rows, today=None):
    """FinMind 的每日列 → 每個 ISO 週取最後一個營業日那一列。回傳 [{d, c, spotBuy, spotSell, dateSource:"finmind"}]。
    d 是那個營業日自己的日期（不是週一）；對齊時用 ISO 週。
    today 有給的話，today 所在的那一週還沒走完，不收（跟 Yahoo 週棒「進行中不收」同一個道理）。"""
    by_week = {}
    skip_week = iso_week(today.strftime("%Y-%m-%d")) if today else None
    for r in rows:
        if r.get("spotSell") is None:
            continue
        wk = iso_week(r["date"])
        if wk == skip_week:
            continue
        if wk not in by_week or r["date"] > by_week[wk]["date"]:
            by_week[wk] = r
    out = []
    for wk in sorted(by_week, key=lambda k: by_week[k]["date"]):
        r = by_week[wk]
        out.append({"d": r["date"], "c": r["spotSell"], "spotBuy": r.get("spotBuy"), "spotSell": r["spotSell"],
                    "dateSource": "finmind"})
    return out


def fetch_fx_weekly(f, code, start_date, today=None, stats=None):
    """stats 有給的話，把來源總列數、有效列數、第一筆有效日期記進去（人民幣 2013 以前都是 -1 哨兵，要在檔頭交代丟了幾列）。"""
    if stats is None:
        rows = fd.fetch_finmind_fx(f, code, start_date)
        return weekly_from_daily_fx(rows, today)
    url = "%s?dataset=TaiwanExchangeRate&data_id=%s&start_date=%s" % (fd.FINMIND_URL, code, start_date)
    j = f.get(url, delay=1.0, expect_json=True, headers={"Accept": "application/json, text/plain, */*"})
    rows = fd.parse_finmind_fx(j, code)
    raw = [r for r in (j.get("data") or []) if isinstance(r, dict) and r.get("currency") == code]
    stats.update({"sourceRows": len(raw), "validRows": len(rows), "droppedRows": len(raw) - len(rows),
                  "firstValidDate": rows[0]["date"] if rows else None})
    return weekly_from_daily_fx(rows, today)


# ==========================================================================
# history-long 的讀寫與更新規則
# ==========================================================================

def long_path(aid, paths=None):
    return os.path.join((paths or default_paths())["long"], "%s.json" % aid)


def load_long(aid, paths=None):
    p = long_path(aid, paths)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def dump_long(head, points):
    """跟 data/history 一樣一點一行，在 GitHub 上看得出每週差了什麼。"""
    lines = ["{"]
    for k, v in head.items():
        lines.append("  %s: %s," % (json.dumps(k, ensure_ascii=False), json.dumps(v, ensure_ascii=False)))
    lines.append('  "points": [')
    for i, p in enumerate(points):
        lines.append("    " + json.dumps(p, ensure_ascii=False, separators=(",", ":")) + ("," if i < len(points) - 1 else ""))
    lines.append("  ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def save_long(aid, head, points, paths=None):
    paths = paths or default_paths()
    assert_write_allowed(long_path(aid, paths))
    os.makedirs(paths["long"], exist_ok=True)
    head = dict(head)
    head["count"] = len(points)
    head["firstDate"] = points[0]["d"] if points else None
    head["lastDate"] = points[-1]["d"] if points else None
    head["updatedAt"] = iso(now_tpe())
    with open(long_path(aid, paths), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(dump_long(head, points))


def merge_weekly(old, new, key=None):
    """以「哪一週」為鍵合併（Yahoo 用交易週 yahoo_week_key；匯率用 ISO 週；不給就用 d 本身），新的蓋舊的、依日期排序。
    同一邊裡同一個鍵有兩根時，留排在後面（日期較晚）的那一根。"""
    key = key or (lambda p: p["d"])
    table = {}
    for p in old or []:
        table[key(p)] = dict(p)
    for p in new or []:
        table[key(p)] = dict(p)
    return sorted(table.values(), key=lambda p: p["d"])


def yahoo_week_key(p):
    return trading_week_key(p["d"])


def dedupe_yahoo_weeks(points):
    """Yahoo 週線自我修復（WK1）：同一個交易週只留一根，留日期較晚的那一根（星期日與隔天星期一各一根時留星期一）。
    只有星期日、沒有隔天那一根的棒不是重複，照留。"""
    return merge_weekly(sorted(points or [], key=lambda p: p["d"]), None, key=yahoo_week_key)


def long_points(kind, existing):
    """存檔裡的 points；Yahoo 的先去重。回傳 (points, 去掉幾根)。分析一律從這裡拿舊檔，不直接讀 existing["points"]。"""
    raw = (existing or {}).get("points") or []
    if kind != "yahoo":
        return raw, 0
    pts = dedupe_yahoo_weeks(raw)
    return pts, len(raw) - len(pts)


BAR_WEEKDAY_MAX_RUNS = 6                 # 檔頭 barsStartOn 最多寫幾段；超過就只寫每個星期幾各幾根


def describe_bar_weekdays(points):
    """檔案裡的週棒實際標在星期幾（WK1：不再只寫抓到的那一批多半是星期幾）。
    全部同一天 → "Mon"；中間換過 → "Mon（～2026-10-19）→ Sun（2026-10-25）→ Mon（2026-11-02～）"；
    換太多次（超過 BAR_WEEKDAY_MAX_RUNS 段）→ 只寫各幾根，例如 "Mon 1400 根、Tue 5 根"。沒有棒 → None。"""
    runs = []
    for p in points or []:
        wd = parse_day(p["d"]).strftime("%a")
        if runs and runs[-1][0] == wd:
            runs[-1][2] = p["d"]
        else:
            runs.append([wd, p["d"], p["d"]])
    if not runs:
        return None
    if len(runs) == 1:
        return runs[0][0]
    if len(runs) > BAR_WEEKDAY_MAX_RUNS:
        counts = {}
        for p in points:
            wd = parse_day(p["d"]).strftime("%a")
            counts[wd] = counts.get(wd, 0) + 1
        return "、".join("%s %d 根" % (wd, n) for wd, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    parts = []
    for i, (wd, first, last) in enumerate(runs):
        if i == 0:
            parts.append("%s（～%s）" % (wd, last))
        elif i == len(runs) - 1:
            parts.append("%s（%s～）" % (wd, first))
        else:
            parts.append("%s（%s）" % (wd, first) if first == last else "%s（%s～%s）" % (wd, first, last))
    return "→ ".join(parts)


def last_completed_week_monday(today):
    """最近一個已完成 ISO 週的週一＝今天所在 ISO 週的週一減 7 天（週一當天，上一週剛走完）。"""
    return today - timedelta(days=today.weekday() + 7)


def refetch_plan(existing_points, today):
    """要不要補抓、從哪裡開始。回傳 (mode, start_date_or_None, reason)。
    mode：full（整段）／incremental（從最後一根往前 21 天）／skip（存檔已經有最近一個完成週）。
    判斷是確定性的、不用年齡門檻：存檔最後一根的日期早於「最近一個已完成週的週一」才補抓——
    每週只在週一那次 review 抓一次，週一沒跑到，週二會自動補上。（A1-1 原本用「超過 7 天」，
    結果週二到下週一每天都補抓：最後一根永遠是上週一，年齡 8～13 天。）
    週棒日期不一定是週一（週一休市會是週二；匯率是該週最後一個營業日），所以比的是「早於週一」而不是「等於週一」。"""
    if not existing_points:
        return "full", None, "沒有長歷史，整段回補"
    last = parse_day(existing_points[-1]["d"])
    due = last_completed_week_monday(today)
    if trading_week_day(existing_points[-1]["d"]) < due:      # WK1：標星期日的最後一根代表隔天那一週，不然那一週會每天重抓
        start = last - timedelta(days=INCREMENTAL_LOOKBACK_DAYS)
        return "incremental", start.strftime("%Y-%m-%d"), "最後一根 %s 早於最近一個完成週的週一 %s，補抓 %s 起" % (last, due, start)
    return "skip", None, "最後一根 %s 已是最近一個完成週（週一 %s），這週不必抓" % (last, due)


def long_targets(assets):
    """要維護長歷史的標的：雲端負責且有 Yahoo 代號的，加上 USD/TWD（FinMind），再加 EXTRA_LONG_SERIES（純基準序列）。
    「讀清單」跟「算一檔」是分開的：update_long_history 吃的是這裡回的一個 target 字典，A1-3 的試算可以自己組一個。"""
    out = []
    for a in assets:
        if not a.get("enabled", True) or (a.get("owner") or "cloud") != "cloud":
            continue
        sym = yahoo_symbol(a)
        if sym:
            out.append({"id": a["id"], "kind": "yahoo", "symbol": sym, "asset": a})
        elif a.get("type") == "finmind_fx":                # A1-6：匯率全部都要長歷史（美元、人民幣）
            out.append({"id": a["id"], "kind": "finmind", "symbol": a.get("symbol") or "USD", "asset": a})
    for e in EXTRA_LONG_SERIES:
        out.append({"id": e["id"], "kind": e["kind"], "symbol": e["symbol"], "asset": e})
    return out


def update_long_history(target, f, now, status, only=None, offline=False, dry_run=False, paths=None):
    """維護一個標的的 history-long。回傳這一項最後的 points（可能是舊的）。"""
    aid, a = target["id"], target["asset"]
    existing = load_long(aid, paths)
    # WK1：先去重再往下走——「這週不必抓」、offline、dry-run 這幾條提早回傳的路，回的也要是每週一根的序列
    old_pts, dropped = long_points(target["kind"], existing)
    entry = {"points": len(old_pts), "lastDate": old_pts[-1]["d"] if old_pts else None, "action": None}
    if dropped:
        entry["duplicateWeeksDropped"] = dropped      # 檔案裡還有幾根重複的（下一次每週重抓寫檔之後就是 0、這一欄不再出現）
    status["longHistory"][aid] = entry
    if only and aid not in only:
        entry["action"] = "略過（--only）"
        return old_pts
    mode, start, reason = refetch_plan(old_pts, now.date())
    if offline:
        entry["action"] = "offline：不連網，沿用檔案（%s）" % reason
        return old_pts
    if mode == "skip":
        entry["action"] = reason
        return old_pts
    if target["kind"] == "yahoo":
        # period1 一律落在星期一（整段用 1970-01-05；補抓用起點那一週的星期一），週的起點才會對齊
        p1 = YAHOO_PERIOD1_MONDAY if mode == "full" else epoch_of_day(monday_of(start).strftime("%Y-%m-%d"))
        url_desc = "Yahoo %s 週線 period1=%d" % (target["symbol"], p1)
    else:
        p1 = FX_LONG_START if mode == "full" else start
        url_desc = "FinMind TaiwanExchangeRate %s 自 %s" % (target["symbol"], p1)
    if dry_run:
        entry["action"] = "dry-run：會發請求（%s；%s）" % (reason, url_desc)
        return old_pts
    if target["kind"] == "yahoo":
        new_pts, info = fetch_yahoo_weekly(f, target["symbol"], p1, int(now.timestamp()), now_epoch=now.timestamp())
        merged = merge_weekly(old_pts, new_pts, key=yahoo_week_key)
        head = {"id": aid, "name": a["name"], "symbol": target["symbol"], "interval": "1wk", "source": "yahoo",
                "sourceLabel": "Yahoo Finance chart API（週線）", "currency": a.get("currency"), "unit": a.get("unit"),
                "dateSourceNote": DATE_SOURCE_NOTES["yahoo-week"],
                "note": "只收已完成的週（起始＋7 天 ≤ 抓取當下）；存檔最後一根早於最近一個完成週的週一才補抓（每週一次）。"
                        "period1 用 1970-01-05（星期一）：Yahoo 把週的起點對齊 period1 的星期幾，用 0 會讓 ^GSPC 變成週四起的週；"
                        "所以只回 1970 以後（Yahoo 對 ^GSPC 其實從 1927 就有，分析用不到更早）。",
                "barsStartOn": describe_bar_weekdays(merged),
                "firstTradeDateAtYahoo": info.get("firstTradeDate")}
        if a["id"] == "tw00679b":
            head["note"] += " 00679B 只有 2017-01 起，10 年視窗要到 2027-01 才夠。"
        save_long(aid, head, merged, paths)
        entry.update({"action": "%s：抓到 %d 根（略過進行中 %d 根），合併後 %d 根" % (mode, len(new_pts), info["droppedInProgress"], len(merged)),
                      "points": len(merged), "lastDate": merged[-1]["d"] if merged else None,
                      "barsStartOn": info.get("dominantWeekday")})
        if info.get("dominantWeekday") not in (None, "Mon"):
            status["warnings"].append("history-long %s 的週棒多半從 %s 開始，不是星期一——跟其他標的的 ISO 週對齊會差幾天"
                                      % (aid, info["dominantWeekday"]))
        return merged
    stats = {}
    new_pts = fetch_fx_weekly(f, target["symbol"], p1, today=now.date(), stats=stats)
    merged = merge_weekly(old_pts, new_pts, key=lambda p: iso_week(p["d"]))
    head = {"id": aid, "name": a["name"], "symbol": target["symbol"], "interval": "1wk", "source": "finmind",
            "sourceLabel": fd.FINMIND_FX_LABEL, "originNote": FX_ORIGIN_NOTE, "currency": a.get("currency"), "unit": a.get("unit"),
            "dateSourceNote": DATE_SOURCE_NOTES["finmind"], "crossCheck": FX_LABEL_NOTE,
            "note": "c 是即期賣出；每個 ISO 週取最後一個營業日那一筆，抓取當週還沒走完所以不收。FinMind 用 -1 代表沒有牌價，那些列在解析時就丟掉了。"}
    if mode == "full":                                    # 整段回補時才知道來源一共給了幾列、丟了幾列哨兵
        head["fullFetch"] = dict(stats, startDate=p1)
    elif existing and existing.get("fullFetch"):
        head["fullFetch"] = existing["fullFetch"]
    save_long(aid, head, merged, paths)
    entry.update({"action": "%s：抓到 %d 週，合併後 %d 週" % (mode, len(new_pts), len(merged)),
                  "points": len(merged), "lastDate": merged[-1]["d"] if merged else None})
    return merged


# ==========================================================================
# 風險：波動、回檔、相關矩陣（全部是純函式，輸入 [{d, c}]）
# ==========================================================================

def weekly_returns(points):
    """[(d, r)]：r = 這一根 ÷ 前一根 − 1。相鄰兩根中間若缺一週（休市），這個報酬就跨了兩週，照算不補。"""
    out = []
    for a, b in zip(points, points[1:]):
        if a.get("c") and b.get("c") and a["c"] > 0:
            out.append((b["d"], b["c"] / a["c"] - 1.0))
    return out


def annualized_vol(returns, weeks):
    """最近 weeks 個週報酬的樣本標準差 × √52。不夠 90% 就資料不足。"""
    need = int(math.ceil(weeks * MIN_COVERAGE))
    tail = returns[-weeks:]
    if len(tail) < need:
        return {"pct": None, "weeks": len(tail), "window": "%d 週" % weeks,
                "reason": "資料不足：只有 %d 週（至少要 %d 週）" % (len(tail), need)}
    sd = std_sample([r for _d, r in tail])
    return {"pct": round(sd * math.sqrt(52) * 100.0, 2), "weeks": len(tail), "window": "%d 週" % weeks,
            "from": tail[0][0], "through": tail[-1][0]}


def max_drawdown(points):
    """整段可用區間的最大回檔：從歷史高點到之後最低點，最多跌掉幾 %。"""
    peak, peak_d, best = None, None, None
    for p in points:
        c = p.get("c")
        if c is None:
            continue
        if peak is None or c > peak:
            peak, peak_d = c, p["d"]
        dd = c / peak - 1.0
        if best is None or dd < best["dd"]:
            best = {"dd": dd, "peakDate": peak_d, "peakValue": peak, "troughDate": p["d"], "troughValue": c}
    if best is None:
        return None
    recovered = None
    for p in points:
        if p["d"] > best["troughDate"] and p.get("c") is not None and p["c"] >= best["peakValue"]:
            recovered = p["d"]
            break
    return {"pct": round(best["dd"] * 100.0, 2), "peakDate": best["peakDate"], "peakValue": best["peakValue"],
            "troughDate": best["troughDate"], "troughValue": best["troughValue"], "recoveredDate": recovered,
            "range": "%s～%s" % (points[0]["d"], points[-1]["d"]), "bars": len(points)}


def current_drawdown(points):
    """最後一根距整段歷史高點的回檔。"""
    if not points:
        return None
    hi = max(points, key=lambda p: p.get("c") or -1)
    last = points[-1]
    return {"pct": round((last["c"] / hi["c"] - 1.0) * 100.0, 2), "highDate": hi["d"], "highValue": hi["c"],
            "dataThrough": last["d"], "lastValue": last["c"]}


def returns_by_week(points):
    """{該週的星期一: r}，給相關矩陣用的 ISO 週對齊；標星期日的棒算隔天那一週（WK1）。"""
    return {trading_week_monday(d): r for d, r in weekly_returns(points)}


def correlation_matrix(series, weeks=CORR_WEEKS, min_overlap=CORR_MIN_OVERLAP):
    """成對可用：每一對各自取兩邊都有的最近 weeks 週；重疊不到 min_overlap 週就寫資料不足。
    對角線一定要是 1（算出來不是 1 就是程式壞了，寫進 errors）。"""
    rbw = {aid: returns_by_week(pts) for aid, pts in series.items()}
    ids = sorted(rbw)
    matrix, problems = {}, []
    for a in ids:
        matrix[a] = {}
        for b in ids:
            ra, rb = rbw[a], rbw[b]
            if not ra or not rb:
                matrix[a][b] = {"r": None, "n": 0, "reason": "資料不足"}
                continue
            end = min(max(ra), max(rb))
            start = end - timedelta(weeks=weeks - 1)
            common = sorted(k for k in ra if k in rb and start <= k <= end)
            if len(common) < min_overlap:
                matrix[a][b] = {"r": None, "n": len(common), "reason": "資料不足：重疊只有 %d 週（至少要 %d 週）" % (len(common), min_overlap)}
                continue
            r = pearson([ra[k] for k in common], [rb[k] for k in common])
            cell = {"r": None if r is None else round(r, 3), "n": len(common),
                    "from": common[0].strftime("%Y-%m-%d"), "through": common[-1].strftime("%Y-%m-%d")}
            if a == b:
                if r is None or abs(r - 1.0) > 1e-9:
                    problems.append("相關矩陣的對角線 %s 不是 1（算出 %s）——計算有誤，這張矩陣不可信" % (a, r))
                else:
                    cell["r"] = 1.0
            matrix[a][b] = cell
    return {"ids": ids, "matrix": matrix}, problems


def ten_year_window(points):
    """10 年視窗夠不夠：第一根到最後一根要滿 10 個曆年。不夠就講清楚幾時才夠（00679B：2027-01）。"""
    if not points:
        return {"available": False, "bars": 0, "reason": "資料不足"}
    first, last = parse_day(points[0]["d"]), parse_day(points[-1]["d"])
    try:
        ready = first.replace(year=first.year + 10)
    except ValueError:                                   # 2 月 29 日
        ready = first.replace(year=first.year + 10, day=28)
    if last >= ready:
        return {"available": True, "bars": len(points), "from": points[0]["d"], "through": points[-1]["d"]}
    return {"available": False, "bars": len(points), "from": points[0]["d"],
            "reason": "資料不足，%s 起才滿 10 年" % ready.strftime("%Y-%m")}


def trend_short(days):
    return "資料不足：只有 %d 天（%d 日均線至少要 %d 天、12 個月報酬至少要 %d 天）" % (days, TREND_MA_DAYS, TREND_MA_DAYS, TREND_RET_DAYS + 1)


def trend_of(points):
    """一個標的的日線（data/history/<id>.json 的 points）→ 趨勢的事實。盤中的暫定點（provisional）不算；不夠就照實寫資料不足，不硬算。"""
    rows = [p for p in (points or []) if not p.get("provisional") and isinstance(p.get("c"), (int, float)) and p.get("c") > 0 and p.get("d")]
    days = len(rows)
    out = {"maDays": TREND_MA_DAYS, "retDays": TREND_RET_DAYS, "days": days, "through": rows[-1]["d"] if rows else None,
           "ma200": None, "dist200Pct": None, "above": None, "ret12mPct": None, "from200": None, "from12": None, "label": LABEL_SINGLE}
    if not rows:
        out["reason"] = trend_short(0)
        return out
    last = float(rows[-1]["c"])
    if days >= TREND_MA_DAYS:
        win = rows[-TREND_MA_DAYS:]
        ma = sum(float(p["c"]) for p in win) / TREND_MA_DAYS
        out.update({"ma200": round(ma, 6), "dist200Pct": round((last / ma - 1.0) * 100.0, 4), "above": last > ma, "from200": win[0]["d"]})
    if days >= TREND_RET_DAYS + 1:
        base = rows[-1 - TREND_RET_DAYS]
        out.update({"ret12mPct": round((last / float(base["c"]) - 1.0) * 100.0, 4), "from12": base["d"]})
    if out["dist200Pct"] is None or out["ret12mPct"] is None:
        out["reason"] = trend_short(days)
    return out


def trading_days_behind(last_day, today):
    """last_day（YYYY-MM-DD）之後、到 today（含）為止有幾個週一～五（G8B：台銀最後一筆牌告落後幾個交易日）。
    國定假日不另外判斷。前端 js/freshness.js 的 tradingDaysBehind 是同一條規則（測試餵同一組日期釘住兩邊一樣）。"""
    if not last_day or today is None:
        return None
    d, n = parse_day(last_day) + timedelta(days=1), 0
    while d <= today:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


def load_gold_estimate(paths=None):
    """assets.json 頂層的 goldEstimate（估算的共用設定，只有這一份）；沒有就是空的。"""
    try:
        with open((paths or default_paths())["assets"], encoding="utf-8") as fh:
            return json.load(fh).get("goldEstimate") or {}
    except (OSError, ValueError):
        return {}


def build_trend(assets, paths=None, problems=None, now=None):
    """每個 assets.json 的標的一筆（有沒有週線長歷史都算；台銀黃金這一輪更新失敗時，用日線最後一天，through 照實寫）。
    日線檔在、卻讀不到：那一筆寫 error（數字全是 null、沒有 reason，不寫成「只有 0 天」），並記進 problems（→ risk.json 與 status.json 的錯誤）。
    G8B：國際換算估算（estimateOf 有值）不自成一筆（Cowork 裁決 5(a)）；它估算的那一項台銀黃金，牌告落後超過
    goldEstimate.switchAfterTradingDays 個交易日時，趨勢改用估算序列算，並標 series=estimate、label、seriesNote（照實寫算在哪條序列）。"""
    out = {}
    estimates = {a.get("estimateOf"): a for a in assets if a.get("estimateOf")}
    gold_est = load_gold_estimate(paths) if estimates else {}
    today = (now or now_tpe()).date() if estimates else None
    for a in assets:
        aid = a.get("id")
        if a.get("estimateOf"):
            continue
        pts, err = load_history_daily_checked(aid, paths)
        if err:
            t = trend_of([])
            t.pop("reason", None)
            t.update({"days": None, "error": "日線檔 data/history/%s.json %s，這一輪算不出趨勢" % (aid, err)})
            out[aid] = t
            if problems is not None:
                problems.append("趨勢 %s：日線檔 %s，這一輪算不出趨勢" % (aid, err))
            continue
        if a.get("type") == "bot_gold_bar":
            t = trend_of([])
            t.update({"days": len(pts), "through": pts[-1].get("d") if pts else None,
                      "reason": "台銀不公布條塊的歷史牌價；本站自己累積的只有 %d 個交易日，不夠算 %d 日均線與 12 個月報酬" % (len(pts), TREND_MA_DAYS)})
            out[aid] = t
            continue
        out[aid] = trend_on_estimate(a, pts, estimates.get(aid), gold_est, today, paths, problems) or trend_of(pts)
    return out


def trend_on_estimate(a, pts, est, gold_est, today, paths, problems=None):
    """台銀黃金的牌告落後超過門檻、而且有它的估算序列時：用估算序列算趨勢，標明算在哪條序列；不符合就回 None（照舊用台銀的日線）。
    兩種情況分開（Codex 第 1 輪）：估算還沒有資料（檔案不存在或是空的）＝回 None，照舊用台銀的日線（through 照實寫台銀的最後一天）；
    估算的檔在、卻讀不到或讀不懂＝這一筆寫 error、記進 problems（→ risk.json 與 status.json 的錯誤），不悄悄退回台銀的舊序列。"""
    if not est or a.get("type") != "bot_gold" or not pts:
        return None
    last = pts[-1].get("d")
    behind = trading_days_behind(last, today)
    if behind is None or behind <= int(gold_est.get("switchAfterTradingDays", 1)):
        return None
    est_pts, est_err = load_history_daily_checked(est.get("id"), paths)
    if est_err:
        t = trend_of([])
        t.pop("reason", None)
        t.update({"days": None, "series": "estimate", "seriesId": est.get("id"), "label": "國際換算估算", "botThrough": last,
                  "error": "國際換算估算的日線檔 data/history/%s.json %s，這一輪算不出趨勢（台銀 %s 之後沒有新牌告，不退回台銀的舊序列）"
                           % (est.get("id"), est_err, last)})
        if problems is not None:
            problems.append("趨勢 %s：國際換算估算的日線檔 %s，這一輪算不出趨勢" % (a.get("id"), est_err))
        return t
    if not est_pts:
        return None
    t = trend_of(est_pts)
    t.update({"series": "estimate", "seriesId": est.get("id"), "label": "國際換算估算", "botThrough": last,
              "seriesNote": "台銀 %s 之後沒有新牌告（落後 %d 個交易日），趨勢改用國際換算估算的序列算；估算＝國際金價換算，不是台銀牌告"
                            % (last, behind)})
    return t


def build_risk(series, assets_by_id, now, trend_assets=None, paths=None):
    out = {"generatedAt": iso(now), "slot": "review",
           "method": {
               "returns": "週報酬＝該週完成週棒收盤 ÷ 前一週 − 1；相鄰兩根中間缺週（休市）的報酬跨週照算",
               "volatility": "最近 52／260 個週報酬的樣本標準差 × √52，以 % 表示；視窗內缺超過 10% 就寫資料不足",
               "maxDrawdown": "整段可用區間（各檔起點不同）從歷史高點到之後最低點的跌幅；recoveredDate 是之後首次回到高點的那一週",
               "currentDrawdown": "最後一根完成週棒距整段歷史高點的跌幅",
               "correlation": "皮爾森相關，週報酬、ISO 週對齊、成對可用（每一對各自取兩邊都有的最近 156 週），重疊不到 100 週寫資料不足",
               "weekDate": "週棒的日期是該週第一個交易日（Yahoo）或該週最後一個營業日（匯率）；對齊一律用 ISO 週，Yahoo 標星期日的週棒算隔天開始的那一週",
               "trend": TREND_NOTE,
           },
           "labels": LABEL_NOTES,
           "notes": [
               "所有數字都來自公開市場資料（Yahoo 週線、FinMind 轉載的台銀匯率），資料標籤寫在每個數字旁邊。",
               "幣別混用：台股與匯率是台幣、美股與商品是美元、比特幣是美元計價；相關係數是各自幣別的報酬，不含匯率換算。",
               "這裡只有事實與資料標籤，沒有任何判斷。",
               "趨勢（trend）用的是日線，不是週線；價格報酬、不含息。每個標的都有一筆，跟有沒有週線長歷史無關。",
               WEEK_DEDUPE_NOTE,
           ],
           "assets": {}, "correlation": None, "problems": []}
    trend_problems = []
    if trend_assets is not None:
        out["trend"] = build_trend(trend_assets, paths, trend_problems, now=now)
    for aid, pts in sorted(series.items()):
        a = assets_by_id.get(aid, {})
        rets = weekly_returns(pts)
        is_fx = a.get("type") == "finmind_fx" or aid == FX_LONG_ID
        label = LABEL_CROSSCHECKED if is_fx else LABEL_SINGLE
        entry = {"name": a.get("name"), "assetClass": a.get("assetClass"), "currency": a.get("currency"),
                 "bars": len(pts), "firstBar": pts[0]["d"] if pts else None, "lastBar": pts[-1]["d"] if pts else None,
                 "lastWeek": iso_week(pts[-1]["d"]) if pts else None, "dataLabel": label,
                 "volatility": {k: dict(annualized_vol(rets, w), label=label) for k, w in WINDOWS_WEEKS.items()},
                 "maxDrawdown": dict(max_drawdown(pts) or {}, label=label) if pts else None,
                 "currentDrawdown": dict(current_drawdown(pts) or {}, label=label) if pts else None,
                 "tenYearWindow": ten_year_window(pts)}
        if is_fx:
            entry["originNote"] = FX_ORIGIN_NOTE
            entry["crossCheck"] = FX_LABEL_NOTE
        out["assets"][aid] = entry
    corr, problems = correlation_matrix(series)
    corr.update({"window": "3 年（156 週）", "minOverlap": CORR_MIN_OVERLAP, "label": LABEL_SINGLE,
                 "note": "每一格的 n 是實際重疊的週數，from／through 是那一對的實際區間"})
    out["correlation"] = corr
    problems = problems + trend_problems
    out["problems"] = problems
    return out, problems


# ==========================================================================
# 拆解：台銀金價、00646
# ==========================================================================

def implied_gold_twd_per_gram(gc_usd_per_oz, usdtwd):
    return gc_usd_per_oz * usdtwd / GRAMS_PER_TROY_OUNCE


def fx_mid(p):
    b, s = p.get("spotBuy"), p.get("spotSell")
    if b and s:
        return (b + s) / 2.0
    return s or p.get("c")


def decompose_gold(gold_pts, gc_pts, fx_pts, live=None):
    """台銀台幣金價（每公克，本行賣出）≈ 國際金價（美元／盎司）× USD/TWD ÷ 31.1035 ＋ 殘差。
    兩個口徑都算：同一天的 GC=F 收盤（事後才知道；美國那天收盤時台北已是隔天早上）、前一個交易日的 GC=F 收盤
    （台銀 15:00 掛牌時實際看得到的最新收盤）。殘差＝台銀價差＋期貨與現貨的基差＋時間差。"""
    gc = {p["d"]: p["c"] for p in gc_pts if p.get("c") and not p.get("provisional")}
    gc_days = sorted(gc)
    fx = {p["d"]: p for p in fx_pts if p.get("spotSell")}
    daily = []
    for g in gold_pts:
        d = g.get("d")
        sell, buy = g.get("sell"), g.get("buy")
        if not d or not sell or d not in fx:
            continue
        mid = fx_mid(fx[d])
        row = {"d": d, "goldSell": sell, "goldBuy": buy, "fxDate": d, "fxMid": round(mid, 4)}
        if d in gc:
            imp = implied_gold_twd_per_gram(gc[d], mid)
            row.update({"gcDate": d, "gc": gc[d], "impliedSameDay": round(imp, 2),
                        "residualSameDayPct": round((sell / imp - 1.0) * 100.0, 3)})
        prev = [x for x in gc_days if x < d]
        if prev:
            pd_ = prev[-1]
            imp2 = implied_gold_twd_per_gram(gc[pd_], mid)
            row.update({"gcPrevDate": pd_, "gcPrev": gc[pd_], "impliedPrevDay": round(imp2, 2),
                        "residualPrevDayPct": round((sell / imp2 - 1.0) * 100.0, 3)})
        if "residualSameDayPct" in row or "residualPrevDayPct" in row:
            daily.append(row)
    daily = daily[-400:]

    def summary(key):
        xs = [r[key] for r in daily if key in r]
        tail = xs[-60:]
        if not tail:
            return {"n": 0, "reason": "資料不足"}
        return {"n": len(tail), "medianPct": round(median(tail), 3), "meanPct": round(mean(tail), 3),
                "minPct": round(min(tail), 3), "maxPct": round(max(tail), 3), "window": "最近 %d 個有資料的日子" % len(tail),
                "from": [r["d"] for r in daily if key in r][-len(tail)], "through": [r["d"] for r in daily if key in r][-1]}

    out = {"formula": "台銀黃金存摺的本行賣出價（台幣／公克）≈ 國際金價（美元／盎司）× USD/TWD ÷ 31.1035 ＋ 殘差",
           "gramsPerTroyOunce": GRAMS_PER_TROY_OUNCE,
           "label": LABEL_ESTIMATE,
           "notes": [
               "國際金價用 COMEX 近月期貨（GC=F），不是倫敦現貨：殘差裡含期貨與現貨的基差。",
               "匯率用台銀即期買入與即期賣出的中價（FinMind 轉載的每日牌價，一天一筆）。",
               "同一天口徑：台銀當天牌價 vs GC=F 當天收盤——美國收盤時台北已是隔天早上，這是事後對照。",
               "前一日口徑：台銀當天牌價 vs GC=F 前一個交易日收盤——台銀 15:00 掛牌時實際看得到的最新收盤。",
               "殘差（%）＝台銀的隱含價差 ＋ 基差 ＋ 時間差 ＋ 四捨五入；正值表示台銀價格高於公式值。",
               "15:30 算分析時，匯率一定是前一個交易日的（FinMind 當天那一筆晚上才出現）：fxDate 照實寫。",
               "為什麼殘差常常是負的：" + GOLD_SPOT_NOTE,
               "拆開來看的話，「GC=F 口徑的殘差 − 現貨口徑的殘差」才是期貨基差、剩下的才是台銀價差；現貨代號查無，這一步暫時做不到。",
           ],
           "daily": daily,
           "summarySameDay": summary("residualSameDayPct"),
           "summaryPrevDay": summary("residualPrevDayPct"),
           "live": None}
    if live:
        out["live"] = live
    return out


def live_gold_row(latest):
    """用 latest.json 裡「現在」的三個數字算一次：國際金價的最新價（盤中、可能是進行中的）× 最新匯率。"""
    assets = (latest or {}).get("assets") or {}
    g, gc, fx = assets.get("gold_twd") or {}, assets.get("gold_intl") or {}, assets.get("fx_usd") or {}
    if not (g.get("status") == "ok" and gc.get("status") == "ok" and fx.get("status") == "ok"):
        return {"reason": "latest.json 裡黃金存摺、國際金價、匯率有一項不是 ok，這一格不算", "label": LABEL_ESTIMATE}
    if not (g.get("sell") and gc.get("price") and fx.get("spotSell")):
        return {"reason": "latest.json 缺欄位（sell／price／spotSell），這一格不算", "label": LABEL_ESTIMATE}
    mid = fx_mid(fx)
    imp = implied_gold_twd_per_gram(gc["price"], mid)
    return {"goldSell": g["sell"], "goldDate": g.get("date"), "goldQuoteTime": g.get("quoteTime"),
            "gcPrice": gc["price"], "gcDate": gc.get("date"), "gcFetchedAt": gc.get("fetchedAt"),
            "gcNote": "Yahoo 的最新價，可能是進行中的盤中價",
            "fxMid": round(mid, 4), "fxDate": fx.get("date"),
            "implied": round(imp, 2), "residualPct": round((g["sell"] / imp - 1.0) * 100.0, 3),
            "label": LABEL_ESTIMATE}


def month_end_closes(points):
    """每個月取最後一根（週線的最後一根起始日落在該月），近似月底收盤：跟真正的月底最多差 4 天。"""
    out = {}
    for p in points:
        ym = p["d"][:7]
        out[ym] = (p["d"], p["c"])
    return out


def decompose_00646(p646, pgspc, pfx, current_month=None):
    """00646 月報酬 ≈ (1＋S&P 500 月報酬)(1＋USD/TWD 月變動) − 1 ＋ 殘差。
    current_month（"YYYY-MM"）有給的話，那個月還沒走完，不算進去。"""
    m646, mg, mf = month_end_closes(p646), month_end_closes(pgspc), month_end_closes(pfx)
    months = sorted(m for m in set(m646) & set(mg) & set(mf) if not current_month or m < current_month)
    rows = []
    for prev, cur in zip(months, months[1:]):
        r646 = m646[cur][1] / m646[prev][1] - 1.0
        rg = mg[cur][1] / mg[prev][1] - 1.0
        rf = mf[cur][1] / mf[prev][1] - 1.0
        combined = (1 + rg) * (1 + rf) - 1.0
        rows.append({"month": cur, "d646": m646[cur][0], "r646Pct": pct(r646, 3), "dGspc": mg[cur][0], "rGspcPct": pct(rg, 3),
                     "dFx": mf[cur][0], "rFxPct": pct(rf, 3), "combinedPct": pct(combined, 3),
                     "residualPct": pct(r646 - combined, 3)})

    def summary(sub):
        if not sub:
            return {"months": 0, "reason": "資料不足"}
        res = [r["residualPct"] for r in sub]
        return {"months": len(sub), "from": sub[0]["month"], "through": sub[-1]["month"],
                "residualSumPct": round(sum(res), 3), "residualMeanPct": round(mean(res), 3),
                "residualStdPct": round(std_sample(res), 3) if len(res) >= 2 else None}

    return {"formula": "00646 月報酬 ≈ (1＋S&P 500 月報酬)(1＋USD/TWD 月變動) − 1 ＋ 殘差",
            "label": LABEL_ESTIMATE,
            "notes": [
                "月收盤用週線長歷史裡「起始日落在該月的最後一根週棒」近似，跟真正月底最多差 4 天；三個序列各自取，所以 d646／dGspc／dFx 可能不同天。",
                "還沒走完的當月不算。",
                "S&P 500 用價格指數（不含股息），00646 不配息（股息留在淨值裡）：殘差裡含股息效果（約每年 +1%）、費用、期貨替代、匯率時點差。",
                "殘差的累計（residualSumPct）是追蹤差距的近似值；標準差（residualStdPct）是追蹤誤差的近似值。",
            ],
            "monthly": rows, "summaryLast12": summary(rows[-12:]), "summaryAll": summary(rows)}


def build_decompose(series, now, problems, paths=None):
    paths = paths or default_paths()
    out = {"generatedAt": iso(now), "slot": "review", "labels": LABEL_NOTES,
           "notes": ["拆解全部是估算：公式與殘差的意義寫在各自的 notes；這裡只有事實與資料標籤，沒有任何判斷。"],
           "gold": None, "tw00646": None, "cny": None}
    try:
        gold_pts = load_history_daily("gold_twd", paths)
        gc_pts = load_history_daily("gold_intl", paths)
        fx_pts = load_history_daily("fx_usd", paths)
        if not gold_pts:
            raise AnalyzeError("沒有 gold_twd 的日線歷史（data/history/gold_twd.json）")
        if not gc_pts:
            raise AnalyzeError("沒有 gold_intl 的日線歷史（第一次完整更新之後才會有 data/history/gold_intl.json）")
        if not fx_pts:
            raise AnalyzeError("沒有 fx_usd 的日線歷史")
        latest = None
        if os.path.exists(paths["latest"]):
            with open(paths["latest"], encoding="utf-8") as fh:
                latest = json.load(fh)
        out["gold"] = decompose_gold(gold_pts, gc_pts, fx_pts, live=live_gold_row(latest))
        out["gold"]["inputs"] = {"gold_twd": {"points": len(gold_pts), "lastDate": gold_pts[-1]["d"]},
                                 "gold_intl": {"points": len(gc_pts), "lastDate": gc_pts[-1]["d"]},
                                 "fx_usd": {"points": len(fx_pts), "lastDate": fx_pts[-1]["d"], "originNote": FX_ORIGIN_NOTE}}
    except AnalyzeError as e:
        problems.append("拆解（黃金）：%s" % e)
        out["gold"] = {"reason": str(e)}
    try:
        need = ("tw00646", "gspc", FX_LONG_ID)
        missing = [k for k in need if not series.get(k)]
        if missing:
            raise AnalyzeError("缺長歷史：%s" % "、".join(missing))
        out["tw00646"] = decompose_00646(series["tw00646"], series["gspc"], series[FX_LONG_ID], current_month=now.strftime("%Y-%m"))
        out["tw00646"]["inputs"] = {k: {"bars": len(series[k]), "lastBar": series[k][-1]["d"]} for k in need}
    except AnalyzeError as e:
        problems.append("拆解（00646）：%s" % e)
        out["tw00646"] = {"reason": str(e)}
    try:                                                  # A1-6：人民幣 ＝ 美元對台幣 ÷ 美元對人民幣 ＋ 殘差
        need = ("fx_cny", FX_LONG_ID, "usdcny")
        missing = [k for k in need if not series.get(k)]
        if missing:
            raise AnalyzeError("缺長歷史：%s" % "、".join(missing))
        out["cny"] = decompose_cny(series["fx_cny"], series[FX_LONG_ID], series["usdcny"])
        out["cny"]["inputs"] = {k: {"bars": len(series[k]), "lastBar": series[k][-1]["d"]} for k in need}
    except AnalyzeError as e:
        problems.append("拆解（人民幣）：%s" % e)
        out["cny"] = {"reason": str(e)}
    return out


def decompose_cny(p_cny, p_usd, p_usdcny):
    """台幣兌人民幣 ≈ 台幣兌美元 ÷ 美元兌人民幣 ＋ 殘差（週線、ISO 週對齊；台銀的兩條用即期中價）。
    視窗報酬：人民幣對台幣的變動 ≈ (1＋美元對台幣的變動) ÷ (1＋美元對人民幣的變動) − 1。"""
    m_cny, m_usd, m_x = week_map(p_cny, value=fx_mid), week_map(p_usd, value=fx_mid), week_map(p_usdcny)
    common = sorted(set(m_cny) & set(m_usd) & set(m_x))
    if len(common) < 60:
        raise AnalyzeError("資料不足：三條序列重疊只有 %d 週（至少要 60 週）" % len(common))
    rows = []
    for k in common:
        implied = m_usd[k][1] / m_x[k][1]
        rows.append({"week": k.strftime("%Y-%m-%d"), "dCny": m_cny[k][0], "cnyTwdMid": round(m_cny[k][1], 4),
                     "dUsd": m_usd[k][0], "usdTwdMid": round(m_usd[k][1], 4), "dUsdCny": m_x[k][0], "usdCny": round(m_x[k][1], 4),
                     "implied": round(implied, 4), "residualPct": round((m_cny[k][1] / implied - 1.0) * 100.0, 3)})
    windows = {}
    for name, w in (("1y", 52), ("3y", 156)):
        if len(common) <= w:
            windows[name] = {"reason": "資料不足：重疊只有 %d 週（至少要 %d 週）" % (len(common), w + 1)}
            continue
        a, b = common[-1 - w], common[-1]
        r_cny = m_cny[b][1] / m_cny[a][1] - 1.0
        r_usd = m_usd[b][1] / m_usd[a][1] - 1.0
        r_x = m_x[b][1] / m_x[a][1] - 1.0
        combined = (1.0 + r_usd) / (1.0 + r_x) - 1.0
        windows[name] = {"weeks": w, "from": m_cny[a][0], "through": m_cny[b][0],
                         "rCnyTwdPct": round(r_cny * 100.0, 3), "rUsdTwdPct": round(r_usd * 100.0, 3),
                         "rUsdCnyPct": round(r_x * 100.0, 3), "combinedPct": round(combined * 100.0, 3),
                         "residualPct": round((r_cny - combined) * 100.0, 3)}
    tail = [r["residualPct"] for r in rows[-52:]]
    return {"formula": "台幣兌人民幣 ≈ 台幣兌美元 ÷ 美元兌人民幣 ＋ 殘差", "label": LABEL_ESTIMATE,
            "notes": ["人民幣對台幣的變動，可以拆成兩塊：美元對台幣怎麼動、美元對人民幣怎麼動。美元對人民幣漲（人民幣貶），人民幣對台幣就跌。",
                      "台幣兌美元、台幣兌人民幣是台銀牌告的即期中價（每週最後一個營業日）；美元兌人民幣是 Yahoo 的 CNY=X 週線收盤。",
                      "殘差＝台銀兩個幣別的價差不同 ＋ 兩個來源的報價時點不同 ＋ 在岸與離岸人民幣的差；全部是估算。"],
            "windows": windows,
            "summary52": {"n": len(tail), "from": rows[-len(tail)]["dCny"], "through": rows[-1]["dCny"],
                          "medianPct": round(median(tail), 3), "minPct": round(min(tail), 3), "maxPct": round(max(tail), 3)},
            "weekly": rows[-26:]}


# ==========================================================================
# 成本（A1-2）：追蹤差、折溢價、黃金價差、條塊溢價
# ==========================================================================

def week_map(points, value=None):
    """{該週星期一(date): (d, value)}；value 預設取 c（匯率給 fx_mid 才會用中價）。標星期日的棒算隔天那一週（WK1）。"""
    out = {}
    for p in points:
        if p.get("c") is None:
            continue
        v = value(p) if value else p["c"]
        if v is None:
            continue
        out[trading_week_monday(p["d"])] = (p["d"], v)
    return out


def tracking_difference(p646, pbench, pfx, weeks):
    """00646 報酬 − 基準換算台幣的報酬，視窗 weeks 週（ISO 週對齊）。
    基準換台幣：(1＋基準美元報酬)(1＋USD/TWD 中價變動) − 1。年化用幾何：((1＋r646)/(1＋r基準台幣))^(52/實際週數) − 1。
    起點那一週三個序列要齊；缺就往前最多找 3 週，還是不齊就資料不足。"""
    m1, m2, m3 = week_map(p646), week_map(pbench), week_map(pfx, value=fx_mid)
    common = set(m1) & set(m2) & set(m3)
    if not common:
        return {"weeks": weeks, "reason": "資料不足：三個序列沒有共同的週"}
    end = max(common)
    target = end - timedelta(weeks=weeks)
    start = None
    for k in range(TD_MAX_BACK_WEEKS + 1):
        key = target - timedelta(weeks=k)
        if key in common:
            start = key
            break
    if start is None:
        return {"weeks": weeks, "reason": "資料不足：視窗起點 %s 前後 %d 週內三個序列不齊" % (target, TD_MAX_BACK_WEEKS)}
    r646 = m1[end][1] / m1[start][1] - 1.0
    rb = m2[end][1] / m2[start][1] - 1.0
    rfx = m3[end][1] / m3[start][1] - 1.0
    rbt = (1.0 + rb) * (1.0 + rfx) - 1.0
    actual = (end - start).days / 7.0
    ann = ((1.0 + r646) / (1.0 + rbt)) ** (52.0 / actual) - 1.0 if actual > 0 else None
    return {"weeks": int(round(actual)), "from": m1[start][0], "through": m1[end][0],
            "fromWeek": start.strftime("%Y-%m-%d"), "throughWeek": end.strftime("%Y-%m-%d"),
            "r646Pct": pct(r646, 3), "rBenchPct": pct(rb, 3), "rFxPct": pct(rfx, 3), "rBenchTwdPct": pct(rbt, 3),
            "diffPct": pct(r646 - rbt, 3), "annualizedDiffPct": pct(ann, 3)}


def build_tracking(series):
    p646, pfx = series.get("tw00646"), series.get(FX_LONG_ID)
    out = {"asset": "tw00646",
           "method": "追蹤差＝00646 報酬 − [(1＋基準美元報酬)(1＋USD/TWD 中價變動) − 1]；週線、ISO 週對齊；年化用幾何；每個視窗附起訖日期",
           "primary": None, "reference": None}
    for key, bench_id, label, notes in (
            ("primary", "sp500tr", "^SP500TR", [
                "基準是含股息再投資的總報酬指數：差額裡沒有股息效果，剩下的是費用、期貨替代、匯率時點差（00646 換匯的時點跟台銀那一週的中價不完全一樣）。",
                "資料標籤「估算」：兩邊的週棒日期不一定同一天（台股週一起、美股週一起但時區不同），視窗起訖照實列出。"]),
            ("reference", "gspc", "^GSPC", [
                "基準是價格指數（不含股息）而 00646 不配息：差額裡含股息效果（約每年 +1%）、費用、期貨替代、匯率時點差；留著當對照。"])):
        pb = series.get(bench_id)
        o = {"benchmark": label, "benchmarkId": bench_id, "label": LABEL_ESTIMATE, "available": False, "windows": {}, "notes": notes}
        missing = [n for n, v in (("tw00646", p646), (bench_id, pb), (FX_LONG_ID, pfx)) if not v]
        if missing:
            o["reason"] = "缺長歷史：%s" % "、".join(missing)
        else:
            o["available"] = True
            for name, w in TD_WINDOWS.items():
                o["windows"][name] = tracking_difference(p646, pb, pfx, w)
        out[key] = o
    return out


def parse_all_etf(j, codes):
    """證交所 all_etf.txt（副檔名 .txt、內容 JSON）→ {代號: {...}}。h 是【前一營業日】的官方淨值，未結出時是文字。"""
    out = {}
    for grp in ((j or {}).get("a1") or []):
        for e in (grp.get("msgArray") or []):
            code = str(e.get("a"))
            if code not in codes:
                continue
            i = str(e.get("i") or "")
            h = fd.to_float(e.get("h"))
            out[code] = {"d": "%s-%s-%s" % (i[:4], i[4:6], i[6:]) if len(i) == 8 else None, "time": e.get("j"),
                         "price": fd.to_float(e.get("e")), "estNav": fd.to_float(e.get("f")),
                         "prevOfficialNav": h if (h and h > 0) else None,
                         "units": fd.to_float(e.get("c")), "unitsChange": fd.to_float(e.get("d"))}
    return out


def nav_path(aid, paths=None):
    return os.path.join((paths or default_paths())["analysis"], "nav", "%s.json" % aid)


def load_nav(aid, paths=None):
    p = nav_path(aid, paths)
    if not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8") as fh:
            return (json.load(fh) or {}).get("rows") or []
    except Exception:
        return []


def nav_backfill_path(aid, paths=None):
    return os.path.join((paths or default_paths())["analysis"], "nav", aid + NAV_BACKFILL_SUFFIX)


def load_nav_head_backfill(aid, paths=None):
    """nav/<id>.json 檔頭的 backfill（A1-4：記這個檔併進了哪一份回補）。沒有就 None。"""
    p = nav_path(aid, paths)
    try:
        with open(p, encoding="utf-8") as fh:
            v = (json.load(fh) or {}).get("backfill")
        return v if isinstance(v, dict) else None
    except Exception:
        return None


def load_nav_backfill(aid, paths=None):
    """nav/<id>.backfill.json（A1-4 的一次性回補，scripts/backfill_nav.py 寫的）→ (列, 檔頭的出處, 讀不到的原因)。
    沒有這個檔：([], None, None)，照舊只用每天累積的列。
    檔在、但讀不到、讀不懂或格式不對：([], None, 原因)。這是第三種狀態，跟「沒有這個檔」分開：呼叫的那一邊要記成錯誤（A1-4 Codex 第 1 輪）。"""
    p = nav_backfill_path(aid, paths)
    if not os.path.exists(p):
        return [], None, None
    try:
        with open(p, encoding="utf-8") as fh:
            j = json.load(fh)
    except Exception as e:                                       # noqa: B902
        return [], None, "讀不懂（%s）" % e.__class__.__name__
    if not isinstance(j, dict) or not isinstance(j.get("rows"), list):
        return [], None, "格式不對（沒有 rows 清單）"
    rows = [r for r in j["rows"] if isinstance(r, dict) and r.get("d") and r.get("officialTag") == "確定"
            and r.get("officialLabel") == LABEL_BACKFILL]
    if j["rows"] and not rows:
        return [], None, "格式不對（%d 列裡沒有一列是確定口徑的回補列）" % len(j["rows"])
    info = {"file": "data/analysis/nav/%s%s" % (aid, NAV_BACKFILL_SUFFIX), "backfilledOn": j.get("backfilledOn"),
            "rows": len(rows), "firstDate": rows[0]["d"] if rows else None, "lastDate": rows[-1]["d"] if rows else None}
    return rows, info, None


def merge_backfill(rows, backfill_rows):
    """只增不改：回補的列只補 rows 裡沒有的日期，rows 既有的列一個欄位都不動。照日期排好、最多留 NAV_MAX_ROWS 列（留最新的）。
    同一份回補併兩次，結果跟併一次一樣。"""
    by_d = dict((r["d"], r) for r in rows if r.get("d"))
    for r in backfill_rows:
        d = r.get("d")
        if d and d not in by_d:
            by_d[d] = dict(r)
    return [by_d[k] for k in sorted(by_d)][-NAV_MAX_ROWS:]


def save_nav(aid, symbol, rows, paths=None, backfill=None):
    paths = paths or default_paths()
    p = nav_path(aid, paths)
    assert_write_allowed(p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    head = {"id": aid, "symbol": symbol, "source": "證交所 all_etf.txt（15:30 那一輪抓一次）",
            "note": "estNav／estPremiumPct 是投信的盤中預估（標「預估」）；officialNav 是前一營業日的官方淨值、隔天才拿得到、回填到那一天（標「確定」）；"
                    "折溢價＝(價格 − 淨值) ÷ 淨值。最多留 %d 列。" % NAV_MAX_ROWS,
            "count": len(rows), "firstDate": rows[0]["d"] if rows else None, "lastDate": rows[-1]["d"] if rows else None,
            "updatedAt": iso(now_tpe())}
    if backfill:                                                 # A1-4：併進過回補就記下出處；之後每天重寫檔頭時照樣保留
        head["backfill"] = backfill
    lines = ["{"]
    for k, v in head.items():
        lines.append("  %s: %s," % (json.dumps(k, ensure_ascii=False), json.dumps(v, ensure_ascii=False)))
    lines.append('  "rows": [')
    for i, r in enumerate(rows):
        lines.append("    " + json.dumps(r, ensure_ascii=False, separators=(",", ":")) + ("," if i < len(rows) - 1 else ""))
    lines.append("  ]")
    lines.append("}")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def premium_pct(price, nav):
    """折溢價＝(價格 − 淨值) ÷ 淨值 × 100。分母一定是淨值。"""
    if not price or not nav:
        return None
    return round((price - nav) / nav * 100.0, 3)


def update_nav_rows(rows, rec, closes):
    """把今天 all_etf 的一筆併進累積列：今天這列寫預估（標「預估」）；rec 帶來的前一營業日官方淨值回填到上一個交易日那列（標「確定」）。
    上一個交易日＝data/history 裡最後一個早於今天、已定案的收盤日；那天的收盤價拿來算確定口徑的折溢價。"""
    by_d = dict((r["d"], dict(r)) for r in rows if r.get("d"))
    d = rec.get("d")
    if d and rec.get("price") and rec.get("estNav"):
        row = by_d.setdefault(d, {"d": d})
        row.update({"time": rec.get("time"), "price": rec["price"], "estNav": rec["estNav"],
                    "estPremiumPct": premium_pct(rec["price"], rec["estNav"]), "estTag": "預估", "estLabel": LABEL_ESTIMATE,
                    "units": rec.get("units"), "unitsChange": rec.get("unitsChange")})
    h = rec.get("prevOfficialNav")
    if h and d:
        prev = [p for p in closes if p.get("d") and p["d"] < d and p.get("c") and not p.get("provisional")]
        if prev:
            pp = max(prev, key=lambda p: p["d"])
            row = by_d.setdefault(pp["d"], {"d": pp["d"]})
            row.update({"officialNav": h, "officialClose": pp["c"], "officialPremiumPct": premium_pct(pp["c"], h),
                        "officialTag": "確定", "officialLabel": LABEL_SINGLE, "officialNavSeenOn": d})
    return [by_d[k] for k in sorted(by_d)][-NAV_MAX_ROWS:]


def premium_summary(rows, key, window=None):
    """window：只取最後這麼多列（A1-4 的近一年＝FX_DAILY_WINDOW，跟匯率價差的「自己一年」同一個常數）；None＝可用的全部。"""
    vals = [(r["d"], r[key]) for r in rows if isinstance(r.get(key), (int, float))]
    if window:
        vals = vals[-window:]
    n = len(vals)
    if n < NAV_MIN_DAYS:
        return {"n": n, "reason": "累積不到 %d 個交易日（目前 %d），先不顯示中位數" % (NAV_MIN_DAYS, n)}
    xs = [v for _d, v in vals]
    # p25Pct／p75Pct（A1-7）：頁面拿最新一筆跟自己歷史的第 25／75 百分位比（折溢價會是負的，不能用「比中位數高一成」那種比法）
    return {"n": n, "from": vals[0][0], "through": vals[-1][0], "medianPct": round(median(xs), 3),
            "meanPct": round(mean(xs), 3), "minPct": round(min(xs), 3), "maxPct": round(max(xs), 3),
            "p25Pct": round(quantile(xs, 0.25), 3), "p75Pct": round(quantile(xs, 0.75), 3)}


def latest_premium_rows(rows):
    out = []
    est = [r for r in rows if isinstance(r.get("estPremiumPct"), (int, float))]
    off = [r for r in rows if isinstance(r.get("officialPremiumPct"), (int, float))]
    if est:
        r = est[-1]
        out.append({"d": r["d"], "price": r["price"], "nav": r["estNav"], "premiumPct": r["estPremiumPct"], "tag": "預估"})
    if off:
        r = off[-1]
        out.append({"d": r["d"], "price": r["officialClose"], "nav": r["officialNav"], "premiumPct": r["officialPremiumPct"], "tag": "確定"})
    return out


def policed_post(f, url, headers, data=None):
    """PolicedFetcher 只有 get；櫃買的端點要 POST。一樣先查白名單、一樣守同站間隔。"""
    net_policy.assert_host_allowed(url)
    host = re.sub(r"^https?://([^/]+).*$", r"\1", url)
    f._wait(host, 3.0)
    f.count += 1
    hdrs = dict(fd.BROWSER_HEADERS)
    hdrs.update(headers or {})
    r = f.session.post(url, headers=hdrs, data=data, timeout=30)
    if r.status_code != 200:
        raise fd.FetchError("HTTP %d" % r.status_code)
    try:
        return r.json()
    except Exception:
        raise fd.FetchError("回應不是合法 JSON")


def tpex_dates_with_year(md_list, today):
    """櫃買的日期只有 MM/DD：晚於今天的月日就是去年。"""
    out = []
    for md in md_list:
        try:
            m, d = [int(x) for x in str(md).split("/")]
        except ValueError:
            out.append(None)
            continue
        y = today.year
        if (m, d) > (today.month, today.day):
            y -= 1
        out.append("%04d-%02d-%02d" % (y, m, d))
    return out


def fetch_tpex_30d(f, today):
    """all_etf 被擋時 00679B 的退路：櫃買最近 30 個交易日的官方折溢價（atmps，%）。"""
    j = policed_post(f, TPEX_URL, TPEX_HEADERS)
    at = j.get("atmps") or []
    dates = tpex_dates_with_year([x.get("date") for x in at], today)
    vals = [(d, fd.to_float(x.get("count"))) for d, x in zip(dates, at) if d and fd.to_float(x.get("count")) is not None]
    if not vals:
        raise AnalyzeError("櫃買回應裡沒有折溢價")
    xs = [v for _d, v in vals]
    return {"title": "櫃買 30 日（僅 30 日）", "n": len(vals), "from": vals[0][0], "through": vals[-1][0],
            "medianPct": round(median(xs), 3), "minPct": round(min(xs), 3), "maxPct": round(max(xs), 3),
            "label": LABEL_SINGLE, "note": "只有最近 30 個交易日、日期沒有年份（年份是推的）；長期百分位得靠每天累積"}


def build_premium(f, offline, paths, problems, now):
    out = {}
    codes = dict((sym, aid) for aid, sym in NAV_ASSETS)
    fetched, err = None, None
    if not offline and f is not None:
        try:
            j = f.get(ALL_ETF_URL, delay=3.0, expect_json=True, headers=ALL_ETF_HEADERS)
            fetched = parse_all_etf(j, set(codes))
        except (fd.FetchError, net_policy.HostNotAllowed) as e:
            err = sanitize(e)
            problems.append("折溢價：all_etf.txt 抓不到（%s）" % err)
    for aid, sym in NAV_ASSETS:
        rows = load_nav(aid, paths)
        bf_rows, bf_info, bf_err = load_nav_backfill(aid, paths)
        backfill = load_nav_head_backfill(aid, paths)
        if bf_rows:                                              # A1-4：回補的列只補沒有的日期；離線也併（只是不寫檔）
            rows = merge_backfill(rows, bf_rows)
            backfill = backfill or bf_info
        entry = {"file": "data/analysis/nav/%s.json" % aid, "symbol": sym,
                 "notes": ["預估口徑＝(all_etf.txt 那一筆的成交價 − 投信盤中預估淨值) ÷ 預估淨值，檔內的日期與時間照抄，標「預估」；確定口徑＝(前一營業日收盤 − 官方淨值) ÷ 官方淨值，官方淨值隔天才拿得到、回填到那一天，標「確定」。",
                           "累積滿 %d 個交易日才顯示中位數。" % NAV_MIN_DAYS]}
        n_bf = sum(1 for r in rows if r.get("officialLabel") == LABEL_BACKFILL)
        if n_bf:
            entry["notes"].append("確定口徑裡有 %d 列是 %s 從證交所 ETF e添富回補的官方淨值（同一天的收盤價對官方淨值；%s）。"
                                  % (n_bf, (backfill or {}).get("backfilledOn") or "?", (backfill or {}).get("file") or ""))
        if backfill:
            entry["backfill"] = backfill
        if bf_err:                                               # 回補檔在、卻讀不到：不是「沒有回補」，照實記成錯誤；這一輪只用既有的列
            where = "data/analysis/nav/%s%s" % (aid, NAV_BACKFILL_SUFFIX)
            entry["backfillError"] = "%s %s" % (where, bf_err)
            entry["notes"].append("回補檔 %s %s，這一輪沒有併回補的列，只用既有的列。" % (where, bf_err))
            problems.append("折溢價 %s：回補檔 %s %s，這一輪沒有併回補的列" % (aid, where, bf_err))
        if offline:
            entry["status"] = "offline：沒有連網，只列既有累積"
        elif fetched is None:
            blocked = bool(err and ("HTTP" in err or "安全性" in err))
            entry["status"] = "未接（來源在雲端被擋）" if blocked else "未接（抓取失敗）"
            entry["reason"] = err
            if aid == "tw00679b" and f is not None:
                try:
                    entry["short"] = fetch_tpex_30d(f, now.date())
                    entry["status"] = "僅 30 日"
                except (fd.FetchError, net_policy.HostNotAllowed, AnalyzeError) as e:
                    entry["short"] = {"title": "櫃買 30 日", "reason": sanitize(e)}
                    problems.append("折溢價 00679B：櫃買退路也抓不到（%s）" % sanitize(e))
        elif sym not in fetched:
            entry["status"] = "未接（all_etf.txt 裡沒有 %s）" % sym
            problems.append("折溢價 %s：all_etf.txt 裡沒有這一檔" % aid)
        else:
            rec = fetched[sym]
            rows = update_nav_rows(rows, rec, load_history_daily(aid, paths))
            save_nav(aid, sym, rows, paths, backfill=backfill)
            entry["status"] = "接了（每個交易日存一筆）"
            entry["today"] = {"d": rec["d"], "time": rec["time"], "price": rec["price"], "estNav": rec["estNav"], "prevOfficialNav": rec["prevOfficialNav"]}
        entry["rows"] = len(rows)
        entry["latest"] = latest_premium_rows(rows)
        entry["estimated"] = dict(premium_summary(rows, "estPremiumPct"), label=LABEL_ESTIMATE)
        entry["official"] = dict(premium_summary(rows, "officialPremiumPct"), label=LABEL_SINGLE)
        # A1-4：近一年＝最後 FX_DAILY_WINDOW 列「確定」（跟匯率價差的「自己一年」同一個常數）；頁面的成本圖示看這一組，上面那組（可用的全部）並列在細節
        entry["officialYear"] = dict(premium_summary(rows, "officialPremiumPct", window=FX_DAILY_WINDOW), label=LABEL_SINGLE,
                                     window=FX_DAILY_WINDOW)
        entry["label"] = "預估口徑「估算」；確定口徑「單一來源」"
        out[aid] = entry
    return out


def gold_spread(gold_pts, source="gold_twd"):
    """黃金存摺價差＝(本行賣出 − 本行買入) ÷ 中價，每日一筆。台幣與人民幣兩本存摺同一個算法。"""
    rows = []
    for p in gold_pts:
        b, s_ = p.get("buy"), p.get("sell")
        if p.get("d") and b and s_:
            mid = (b + s_) / 2.0
            rows.append({"d": p["d"], "buy": b, "sell": s_, "spreadPct": round((s_ - b) / mid * 100.0, 3)})
    rows = rows[-NAV_MAX_ROWS:]
    if not rows:
        return {"reason": "沒有黃金存摺的本行買入／本行賣出資料"}
    xs = [r["spreadPct"] for r in rows]
    return {"label": LABEL_SINGLE, "latest": rows[-1], "daily": rows,
            "summary": {"n": len(rows), "from": rows[0]["d"], "through": rows[-1]["d"], "medianPct": round(median(xs), 3),
                        "meanPct": round(mean(xs), 3), "minPct": round(min(xs), 3), "maxPct": round(max(xs), 3)},
            "notes": ["台銀黃金存摺沒有手續費，成本就是這個價差；資料來自家用電腦抓的台銀牌價（data/history/%s.json）。" % source]}


def bar_premium(bar_pts, gold_pts):
    """實體條塊相對存摺的溢價＝(整條價 ÷ 公克) ÷ 存摺本行賣出 − 1，各規格每日一筆。跟卡片上的 premiumPct 同一個定義。"""
    sell_by_d = dict((p["d"], p["sell"]) for p in gold_pts if p.get("d") and p.get("sell"))
    daily, latest = [], None
    for p in bar_pts:
        d = p.get("d")
        gold = sell_by_d.get(d)
        if not d or not gold:
            continue
        row, specs = {"d": d, "goldSell": gold}, []
        for label, key, grams in fd.BAR_SPECS:
            price = p.get(key)
            if price and grams:
                per_gram = price / grams
                prem = round((per_gram / gold - 1.0) * 100.0, 3)
                row[key + "Pct"] = prem
                specs.append({"spec": label, "grams": grams, "price": price, "perGram": round(per_gram, 2), "premiumPct": prem})
        daily.append(row)
        latest = {"d": d, "goldSell": gold, "rows": specs}
    daily = daily[-NAV_MAX_ROWS:]
    if not daily:
        return {"reason": "條塊與存摺沒有同一天的資料"}
    return {"label": LABEL_SINGLE, "n": len(daily), "from": daily[0]["d"], "through": daily[-1]["d"], "latest": latest, "daily": daily,
            "notes": ["台銀不公布條塊的歷史牌價，本站自 2026-08-31 起自己每天記；天數少的時候照實標。",
                      "1 台兩＝37.5 公克（跟 fetch_data 的 BAR_SPECS 同一份）。"]}


def build_cost(series, now, problems, paths=None, f=None, offline=False):
    paths = paths or default_paths()
    cost = {"generatedAt": iso(now), "slot": "review", "labels": LABEL_NOTES,
            "notes": ["成本全部是事實或估算，資料標籤寫在各段；這裡只有事實與資料標籤，沒有任何判斷。"],
            "trackingDifference": None, "premium": {}, "goldSpread": None, "barPremium": None, "staticCosts": None}
    try:
        cost["trackingDifference"] = build_tracking(series)
    except Exception as e:                                # noqa: B902
        problems.append("成本（追蹤差）：%s：%s" % (e.__class__.__name__, sanitize(e)))
        cost["trackingDifference"] = {"reason": sanitize(e)}
    cost["premium"] = build_premium(f, offline, paths, problems, now)
    gold_pts = load_history_daily("gold_twd", paths)
    try:
        if not gold_pts:
            raise AnalyzeError("沒有 gold_twd 的日線歷史")
        cost["goldSpread"] = gold_spread(gold_pts)
    except AnalyzeError as e:
        problems.append("成本（黃金價差）：%s" % e)
        cost["goldSpread"] = {"reason": str(e)}
    try:                                                  # A1-6：人民幣那一本存摺
        cny_pts = load_history_daily("gold_cny", paths)
        if not cny_pts:
            raise AnalyzeError("沒有 gold_cny 的日線歷史")
        cost["goldSpreadCny"] = gold_spread(cny_pts, source="gold_cny")
    except AnalyzeError as e:
        problems.append("成本（黃金價差，人民幣）：%s" % e)
        cost["goldSpreadCny"] = {"reason": str(e)}
    try:
        bars = load_history_daily("gold_bar", paths)
        if not bars:
            raise AnalyzeError("沒有 gold_bar 的日線歷史")
        cost["barPremium"] = bar_premium(bars, gold_pts)
    except AnalyzeError as e:
        problems.append("成本（條塊溢價）：%s" % e)
        cost["barPremium"] = {"reason": str(e)}
    sc = os.path.join(paths["analysis"], "static-costs.json")
    info = {"file": "data/analysis/static-costs.json", "present": os.path.exists(sc)}
    if info["present"]:
        try:
            with open(sc, encoding="utf-8") as fh:
                entries = (json.load(fh) or {}).get("entries") or []
            info["entries"] = len(entries)
            info["checkedOn"] = max([e.get("checkedOn") or "" for e in entries] or [""]) or None
        except Exception as e:                            # noqa: B902
            info["reason"] = "讀不到：%s" % sanitize(e)
    cost["staticCosts"] = info
    return cost


# ==========================================================================
# 主流程
# ==========================================================================

# ==========================================================================
# A1-3 試算：一支不在清單上的代號。計算程式公開；代號與結果只寫到 --out（倉庫外），只在私人倉庫的 Actions 裡跑
# ==========================================================================

def adhoc_out_check(out):
    """第一層：--out 必須在倉庫目錄之外，連網之前就擋。回傳絕對路徑。"""
    if not out:
        raise AnalyzeError("adhoc 需要 --out <倉庫外的目錄>")
    out_abs = os.path.abspath(out)
    if path_inside(out_abs, ROOT):
        raise AnalyzeError("--out 不可以在倉庫目錄裡面：試算的代號與結果不進公開倉庫")
    return out_abs


def adhoc_paths(out_abs, base=None):
    """adhoc 的讀寫位置：長歷史與 assets 從公開倉庫讀（唯讀），所有輸出寫到 out。"""
    base = base or default_paths()
    return {"long": base["long"], "assets": base["assets"], "latest": base["latest"], "history": base["history"],
            "analysis": out_abs, "out": out_abs}


def pence_to_pounds(points, info):
    """Yahoo 對倫敦掛牌的報價常是便士：meta.currency 完全等於 GBp 才 ÷100 換成英鎊並記錄；GBP（英鎊）與其他幣別一律不動。"""
    cur = info.get("currency")
    if cur == ADHOC_PENCE:
        pts = [dict(p, c=round(p["c"] / 100.0, 6)) for p in points]
        return pts, "GBP", "Yahoo 的報價單位是便士（GBp），已 ÷100 換成英鎊（GBP）"
    return points, cur, None


def adhoc_correlations(sym_points, public_series, by_id):
    """試算標的對每一個公開標的的 3 年週報酬相關（每一對各自算，跟 risk.json 同一套規則）；依 r 由高到低。"""
    rows, insufficient = [], []
    for aid in sorted(public_series):
        corr, _problems = correlation_matrix({"adhoc": sym_points, aid: public_series[aid]})
        cell = corr["matrix"]["adhoc"][aid]
        a = by_id.get(aid, {})
        row = {"id": aid, "name": a.get("name"), "assetClass": a.get("assetClass"), "currency": a.get("currency")}
        row.update(cell)
        (rows if isinstance(cell.get("r"), (int, float)) else insufficient).append(row)
    rows.sort(key=lambda r: r["r"], reverse=True)
    return rows, insufficient


def build_adhoc(symbol, asset_class, expense_ratio, pts, info, currency, unit_note, now, paths):
    assets = load_assets(paths)
    by_id = {a["id"]: a for a in assets}
    by_id.update({e["id"]: e for e in EXTRA_LONG_SERIES})
    public, same = {}, []
    for t in long_targets(assets):
        if (t.get("symbol") or "").upper() == symbol.upper():
            same.append(t["id"])
            continue
        old_pts, _dropped = long_points(t["kind"], load_long(t["id"], paths))
        if old_pts:
            public[t["id"]] = old_pts
    rets = weekly_returns(pts)
    first, last = pts[0]["d"], pts[-1]["d"]
    young = parse_day(first) > now.date() - timedelta(days=3 * 365)
    if young:
        corr = {"window": "3 年（156 週）", "label": LABEL_SINGLE, "top": [], "all": [],
                "reason": "資料不足：上市未滿 3 年（第一根週棒 %s）" % first}
    else:
        rows, insufficient = adhoc_correlations(pts, public, by_id)
        corr = {"window": "3 年（156 週）", "label": LABEL_SINGLE, "top": rows[:3], "all": rows, "insufficient": insufficient,
                "note": "皮爾森相關，週報酬、ISO 週對齊、成對可用（每一對各自取兩邊都有的最近 156 週），重疊不到 %d 週寫資料不足；各自幣別、不含匯率換算" % CORR_MIN_OVERLAP}
    if same:
        corr["skippedSameSymbol"] = same
    label = LABEL_SINGLE
    return {
        "symbol": symbol, "assetClass": asset_class, "name": info.get("name"), "exchange": info.get("exchange"),
        "currency": currency, "priceUnitNote": unit_note,
        "runDate": now.astimezone(TPE).strftime("%Y-%m-%d"), "generatedAt": iso(now), "dataThrough": last,
        "firstBar": first, "bars": len(pts), "dataLabel": label, "source": "Yahoo Finance chart API（週線，跟正式清單同一套抓法與檢查）",
        "dateSourceNote": DATE_SOURCE_NOTES["yahoo-week"],
        "expenseRatio": ({"pct": expense_ratio, "label": LABEL_USER_INPUT} if expense_ratio is not None
                         else {"pct": None, "label": LABEL_USER_INPUT, "reason": "沒有輸入"}),
        "risk": {"volatility": {k: dict(annualized_vol(rets, w), label=label) for k, w in WINDOWS_WEEKS.items()},
                 "maxDrawdown": dict(max_drawdown(pts) or {}, label=label),
                 "currentDrawdown": dict(current_drawdown(pts) or {}, label=label),
                 "tenYearWindow": ten_year_window(pts)},
        "correlation": corr,
        "valuation": {"reason": "資料不足：試算不做估值"},
        "premium": {"reason": "資料不足：試算不做折溢價"},
        "trend": {"reason": "A2 完成後才有趨勢面"},
        "notes": [ADHOC_TAX_NOTE, "相關係數是各自幣別的週報酬，不含匯率換算。", "這裡只有事實與資料標籤，沒有任何判斷。"],
        "footer": "以上為量化整理，未經回測驗證，不構成投資建議。",
    }


def update_adhoc_index(out_abs, symbol, rel, result):
    """每跑完一次就更新 index.json：每個代號的最新檔、資料截止日與幾個摘要數字；網站先讀它（1 個請求）。"""
    p = os.path.join(out_abs, "index.json")
    idx = {"version": 1, "note": "每個代號的最新一筆；網站先讀這一檔再點進各檔。同一天重跑覆蓋同一檔、舊檔全部保留。", "symbols": {}}
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as fh:
                old = json.load(fh) or {}
            if isinstance(old.get("symbols"), dict):
                idx["symbols"] = old["symbols"]
        except Exception:                                 # noqa: B902
            pass
    top = (result.get("correlation") or {}).get("top") or []
    vol = result["risk"]["volatility"]
    idx["symbols"][symbol] = {"latest": rel, "runDate": result["runDate"], "dataThrough": result["dataThrough"],
                              "assetClass": result["assetClass"], "currency": result["currency"], "bars": result["bars"],
                              "vol1yPct": vol["1y"].get("pct"), "vol5yPct": vol["5y"].get("pct"),
                              "maxDrawdownPct": (result["risk"]["maxDrawdown"] or {}).get("pct"),
                              "currentDrawdownPct": (result["risk"]["currentDrawdown"] or {}).get("pct"),
                              "top1": {"id": top[0]["id"], "r": top[0]["r"]} if top else None,
                              "priceUnitNote": result.get("priceUnitNote")}
    idx["updatedAt"] = iso(now_tpe())
    write_json(p, idx)


def adhoc_run(symbol, asset_class, expense_ratio, out, now=None, fetcher=None, paths=None):
    """試算入口。回傳 (status, 結束碼)：0 成功、2 使用者輸入或來源的問題（查無代號、--out 在倉庫裡…）、1 程式壞掉。
    代號查無就明確失敗、不產生結果檔；status.json 也只寫到 out。"""
    global WRITE_ROOTS
    now = now or now_tpe()
    symbol = (symbol or "").strip()
    status = {"generatedAt": iso(now), "mode": "adhoc", "ok": False, "errors": [], "requests": 0, "produced": []}
    code = 0
    out_abs = None
    try:
        if (not symbol or len(symbol) > ADHOC_MAX_SYMBOL_LEN or not re.match(r"^[A-Za-z0-9.^=\-]+$", symbol)
                or not re.search(r"[A-Za-z0-9]", symbol)):
            raise AnalyzeError("代號格式不對：只接受英數字與 . ^ = -，最長 %d 字" % ADHOC_MAX_SYMBOL_LEN)
        if asset_class not in ADHOC_CLASSES:
            raise AnalyzeError("類別必須是 %s 之一" % "／".join(ADHOC_CLASSES))
        er = None
        if expense_ratio not in (None, ""):
            try:
                er = float(expense_ratio)
            except (TypeError, ValueError):
                raise AnalyzeError("費用率要是數字（百分比／年）")
            if not (0.0 <= er <= 20.0):
                raise AnalyzeError("費用率超出合理範圍（0～20，百分比／年）")
        out_abs = adhoc_out_check(out)                    # 第一層：連網之前
        paths = adhoc_paths(out_abs, paths)
        WRITE_ROOTS = [out_abs]                           # 第二層：從這裡起任何寫檔都要在 out 底下
        f = fetcher or PolicedFetcher(verbose=True)
        try:
            pts, info = fetch_yahoo_weekly(f, symbol, YAHOO_PERIOD1_MONDAY, int(now.timestamp()), now_epoch=now.timestamp())
        except fd.FetchError as e:
            if "404" in str(e):
                raise AnalyzeError("查無此代號：%s（Yahoo 回 404）" % symbol)
            raise
        finally:
            status["requests"] = getattr(f, "count", 0)
        pts, currency, unit_note = pence_to_pounds(pts, info)
        result = build_adhoc(symbol, asset_class, er, pts, info, currency, unit_note, now, paths)
        rel = "%s/%s.json" % (symbol, result["runDate"])
        write_json(os.path.join(out_abs, symbol, result["runDate"] + ".json"), result)
        status["produced"].append(rel)
        update_adhoc_index(out_abs, symbol, rel, result)
        status["produced"].append("index.json")
        status["dataThrough"] = result["dataThrough"]
    except (AnalyzeError, fd.FetchError, net_policy.HostNotAllowed) as e:
        status["errors"].append(sanitize(e))
        code = 2
    except Exception as e:                                # noqa: B902
        status["errors"].append("程式壞掉：%s：%s" % (e.__class__.__name__, sanitize(e)))
        traceback.print_exc(limit=3)
        code = 1
    status["ok"] = not status["errors"]
    status["finishedAt"] = iso(now_tpe())
    if out_abs is not None:
        write_json(os.path.join(out_abs, "status.json"), status)     # 裁決：adhoc 的 status.json 也寫到 out，不碰 data/analysis
    WRITE_ROOTS = None
    return status, code


# ==========================================================================
# A1-6：匯率與換匯助手（fx.json 是公開的，只有市場資料算出來的東西；個人的預算與紀錄只在私人倉庫與瀏覽器）
# ==========================================================================

def percentile_of(value, window_values):
    """value 在視窗裡排第幾：視窗內小於等於它的比例（%）。"""
    xs = [x for x in window_values if isinstance(x, (int, float))]
    if not xs or not isinstance(value, (int, float)):
        return None
    return round(sum(1 for x in xs if x <= value) / float(len(xs)) * 100.0, 1)


def fx_rule(percentile):
    """分批規則表：5 年百分位 → 本月額度比例（%）。邊界：20、40、60 屬於較高的那一檔；80 屬於 60–80%。"""
    if not isinstance(percentile, (int, float)):
        return None
    if percentile < 20:
        return {"bucket": "< 20%", "ratioPct": 100}
    if percentile < 40:
        return {"bucket": "20–40%", "ratioPct": 60}
    if percentile < 60:
        return {"bucket": "40–60%", "ratioPct": 40}
    if percentile <= 80:
        return {"bucket": "60–80%", "ratioPct": 20}
    return {"bucket": "> 80%", "ratioPct": 0}


FX_RULE_TABLE = [{"bucket": "< 20%", "ratioPct": 100}, {"bucket": "20–40%", "ratioPct": 60}, {"bucket": "40–60%", "ratioPct": 40},
                 {"bucket": "60–80%", "ratioPct": 20}, {"bucket": "> 80%", "ratioPct": 0, "word": "觀望"}]


def fx_position(points, window, min_points, current=None):
    """最後 window 點裡的位置。current 有給（{d, c}）就拿它當「現在」去比這個視窗；沒給就用視窗最後一點。
    不夠 min_points 就資料不足。回傳百分位、最低最高與日期。"""
    tail = [p for p in points if isinstance(p.get("c"), (int, float))][-window:]
    if len(tail) < min_points:
        return {"pct": None, "n": len(tail), "reason": "資料不足：只有 %d 點（至少要 %d 點）" % (len(tail), min_points)}
    cur = current if current and isinstance(current.get("c"), (int, float)) else tail[-1]
    values = [p["c"] for p in tail] + ([cur["c"]] if cur is not tail[-1] else [])
    lo, hi = min(tail, key=lambda p: p["c"]), max(tail, key=lambda p: p["c"])
    return {"pct": percentile_of(cur["c"], values), "n": len(tail), "from": tail[0]["d"], "through": tail[-1]["d"],
            "value": cur["c"], "valueDate": cur["d"],
            "low": lo["c"], "lowDate": lo["d"], "high": hi["c"], "highDate": hi["d"]}


def spread_pct(buy, sell):
    if not (isinstance(buy, (int, float)) and isinstance(sell, (int, float))) or buy <= 0 or sell <= 0:
        return None
    return round((sell - buy) / ((buy + sell) / 2.0) * 100.0, 3)


def fx_costs(daily, latest_asset):
    """即期價差、現鈔價差、現金賣出比即期賣出貴多少——各附資料日期。即期取日線最後一點，現鈔只有 latest.json 當天那一筆。"""
    out = {"note": FX_BANK_NOTE, "label": LABEL_CROSSCHECKED}
    spot = [p for p in daily if p.get("spotBuy") and p.get("spotSell")]
    if spot:
        last = spot[-1]
        out["spot"] = {"d": last["d"], "buy": last["spotBuy"], "sell": last["spotSell"], "spreadPct": spread_pct(last["spotBuy"], last["spotSell"])}
        xs = [spread_pct(p["spotBuy"], p["spotSell"]) for p in spot[-FX_DAILY_WINDOW:]]
        xs = [x for x in xs if x is not None]
        if len(xs) >= FX_MIN_DAILY:
            out["spotSpread1y"] = {"n": len(xs), "from": spot[-len(xs)]["d"], "through": last["d"], "medianPct": round(median(xs), 3),
                                   "minPct": round(min(xs), 3), "maxPct": round(max(xs), 3)}
        else:
            out["spotSpread1y"] = {"n": len(xs), "reason": "資料不足：只有 %d 點（至少要 %d 點）" % (len(xs), FX_MIN_DAILY)}
    else:
        out["spot"] = {"reason": "資料不足：日線沒有即期買入與即期賣出"}
    a = latest_asset or {}
    cb, cs = a.get("cashBuy"), a.get("cashSell")
    if isinstance(cb, (int, float)) and isinstance(cs, (int, float)) and a.get("date"):
        out["cash"] = {"d": a["date"], "buy": cb, "sell": cs, "spreadPct": spread_pct(cb, cs)}
        ss = (out.get("spot") or {}).get("sell")
        if isinstance(ss, (int, float)) and (out["spot"].get("d") == a["date"]):
            out["cashVsSpot"] = {"d": a["date"], "cashSell": cs, "spotSell": ss, "pct": round((cs / ss - 1.0) * 100.0, 3)}
        else:
            out["cashVsSpot"] = {"reason": "資料不足：現鈔與即期不是同一天的牌價"}
    else:
        out["cash"] = {"reason": "資料不足：latest.json 沒有現鈔牌價"}
        out["cashVsSpot"] = {"reason": "資料不足：沒有現鈔牌價"}
    return out


def monthly_decisions(weekly):
    """每個月第一根週棒的索引（日期落在該月的第一根）。"""
    out, seen = [], set()
    for i, p in enumerate(weekly):
        m = p["d"][:7]
        if m not in seen:
            seen.add(m)
            out.append(i)
    return out


def decision_percentile(weekly, i, lookback=FX_BACKTEST_LOOKBACK, min_lookback=FX_BACKTEST_MIN_LOOKBACK):
    """第 i 根週棒當天看到的 5 年百分位：只用第 i 根（含）之前的 lookback 根，絕不看之後的資料。不夠 min_lookback 根回 None。"""
    window = weekly[max(0, i - lookback + 1): i + 1]
    if len(window) < min_lookback:
        return None
    return percentile_of(weekly[i]["c"], [p["c"] for p in window])


def fx_pool_quota(ratio, pool, floor=0.0):
    """預算池模型的本月額度＝max(規則比例 × 池子, 保底)，但不得超過池子——手上沒有的錢不能換。"""
    if pool <= 0:
        return 0.0
    return min(max(ratio * pool, floor, 0.0), pool)


def fx_pool_plan(ratios, with_floor=True, budget=1.0):
    """預算池照月走一遍：每個月先把月預算放進池子，再換掉本月額度；沒換的留在池子裡，之後便宜時可以一次多換。
    with_floor：保底＝池子 ÷ 剩餘月數，期限＝最後一個月（那個月保底等於整個池子，所以一定清空）。
    ratios 是每個月的規則比例（0～1）；回傳每個月換掉的金額，單位是月預算。"""
    pool, out, n = 0.0, [], len(ratios)
    for t, ratio in enumerate(ratios):
        pool += budget
        floor = pool / float(n - t) if with_floor else 0.0
        quota = fx_pool_quota(ratio, pool, floor)
        out.append(quota)
        pool -= quota
    return out


def fx_biggest_index(plan):
    """這個視窗裡單月換最多的是第幾個月（一樣多就取最早的那一個）。"""
    return plan.index(max(plan)) if plan else None


def fx_big_wins(wins, threshold=FX_DECISION_MEDIAN):
    """改善達到門檻的視窗，各自找出「單月換最多」的那個決策日，再按日期歸戶。
    日期都一樣，就表示這些視窗贏的是同一次事件——視窗重疊，同一件事被重複計算。"""
    big = [w for w in wins if w.get("improvePct") is not None and w["improvePct"] >= threshold]
    count = {}
    for w in big:
        count[w["bigDay"]] = count.get(w["bigDay"], 0) + 1
    events = sorted(({"d": d, "month": d[:7], "windows": k} for d, k in count.items()), key=lambda e: (-e["windows"], e["d"]))
    out = {"thresholdPct": threshold, "n": len(big), "events": events, "sameEvent": len(events) == 1,
           "note": "改善達到門檻的視窗，各自找出單月換最多的那個決策日；日期都一樣，就是同一次事件被重複計算"}
    if big:
        out["firstWindow"], out["lastWindow"] = big[0]["from"], big[-1]["from"]
    return out


def fx_backtest(weekly, months=FX_BACKTEST_MONTHS):
    """分批規則的歷史回測（歷史模擬）。weekly：[{d, c}]，c 是即期賣出（換外幣時付的價）。月預算當 1 單位。
      A：每月固定換 1 單位。
      B（預算池＋期限保底）：每月換 max(規則比例 × 池子, 池子 ÷ 剩餘月數)，不超過池子；期限＝視窗結束，
        最後一個月把池子清空，所以總額跟 A 一樣，才比得公平。
      純 B：每月換 規則比例 × 池子，不保底；視窗結束時池子裡常常還有錢沒換，不能直接跟 A 比。"""
    ws = [p for p in weekly if isinstance(p.get("c"), (int, float)) and p["c"] > 0]
    decisions = []
    for i in monthly_decisions(ws):
        pct_ = decision_percentile(ws, i)
        if pct_ is not None:
            decisions.append({"d": ws[i]["d"], "rate": ws[i]["c"], "pct": pct_, "ratio": fx_rule(pct_)["ratioPct"] / 100.0})
    wins = []
    for k in range(0, len(decisions) - months + 1):
        seq = decisions[k:k + months]
        rates = [x["rate"] for x in seq]
        ratios = [x["ratio"] for x in seq]
        plan_b = fx_pool_plan(ratios, with_floor=True)
        plan_p = fx_pool_plan(ratios, with_floor=False)
        cny_a = sum(1.0 / r for r in rates)
        spent_b, cny_b = sum(plan_b), sum(q / r for q, r in zip(plan_b, rates))
        spent_p, cny_p = sum(plan_p), sum(q / r for q, r in zip(plan_p, rates))
        rate_a = months / cny_a
        rate_b = spent_b / cny_b if cny_b > 0 else None
        wins.append({"from": seq[0]["d"][:7], "through": seq[-1]["d"][:7], "rateA": round(rate_a, 5),
                     "rateB": round(rate_b, 5) if rate_b else None,
                     "improvePct": round((rate_a - rate_b) / rate_a * 100.0, 4) if rate_b else None,
                     "finished": abs(spent_b - months) < 1e-6,
                     "bigDay": seq[fx_biggest_index(plan_b)]["d"],
                     "pureSpentShare": round(spent_p / float(months) * 100.0, 1),
                     "pureRate": round(spent_p / cny_p, 5) if cny_p > 0 else None,
                     "pureDone": spent_p + 1e-6 >= months})
    wins = [w for w in wins if w["improvePct"] is not None]
    if not wins:
        return {"model": FX_BACKTEST_MODEL, "n": 0,
                "reason": "資料不足：湊不出任何一個 %d 個月的視窗（決策點 %d 個）" % (months, len(decisions))}
    imp = [w["improvePct"] for w in wins]
    ties = sum(1 for x in imp if abs(x) < 1e-9)
    pure_rates = [w["pureRate"] for w in wins if w["pureRate"] is not None]
    return {"model": FX_BACKTEST_MODEL, "n": len(wins), "firstWindow": wins[0]["from"], "lastWindow": wins[-1]["from"],
            "decisions": len(decisions), "firstDecision": decisions[0]["d"], "lastDecision": decisions[-1]["d"],
            "winSharePct": round(sum(1 for x in imp if x > 1e-9) / float(len(imp)) * 100.0, 1),
            "tieSharePct": round(ties / float(len(imp)) * 100.0, 1),
            "medianImprovePct": round(median(imp), 3), "worstImprovePct": round(min(imp), 3), "bestImprovePct": round(max(imp), 3),
            "finishedSharePct": round(sum(1 for w in wins if w["finished"]) / float(len(wins)) * 100.0, 1),
            "medianRateA": round(median([w["rateA"] for w in wins]), 5),
            "medianRateB": round(median([w["rateB"] for w in wins]), 5),
            "bigWins": fx_big_wins(wins),
            "pure": {"notDoneSharePct": round(sum(1 for w in wins if not w["pureDone"]) / float(len(wins)) * 100.0, 1),
                     "medianSpentSharePct": round(median([w["pureSpentShare"] for w in wins]), 1),
                     "medianRate": round(median(pure_rates), 5) if pure_rates else None,
                     "medianRateA": round(median([w["rateA"] for w in wins]), 5),
                     "note": "純 B 花的錢比較少，不能直接比"}}


def fx_decide(main):
    """裁決寫死：B 贏的比例 ≥ 55% 且中位數改善 ≥ 0.5% 才預設顯示 B；否則預設顯示 A（固定分批）。只看主要比較。"""
    if not main or not main.get("n"):
        return {"default": "A", "word": "固定分批", "reason": "回測資料不足，預設顯示固定分批"}
    ok = main["winSharePct"] >= FX_DECISION_WIN_SHARE and main["medianImprovePct"] >= FX_DECISION_MEDIAN
    return {"default": "B" if ok else "A", "word": "依位置調整" if ok else "固定分批",
            "thresholds": {"winSharePct": FX_DECISION_WIN_SHARE, "medianImprovePct": FX_DECISION_MEDIAN},
            "reason": ("B 贏的視窗比例 %.1f%%、中位數改善 %.3f%%：" % (main["winSharePct"], main["medianImprovePct"])) +
                      ("兩個門檻都過" if ok else "沒有同時過兩個門檻（≥ %.0f%% 且 ≥ %.1f%%）" % (FX_DECISION_WIN_SHARE, FX_DECISION_MEDIAN))}


def build_backtest(weekly, now):
    main = fx_backtest(weekly)
    out = {"label": LABEL_SIMULATED, "currency": "CNY", "computedOn": now.strftime("%Y-%m-%d"), "months": FX_BACKTEST_MONTHS,
           "model": FX_BACKTEST_MODEL, "schema": FX_BACKTEST_SCHEMA,
           "method": {"data": "人民幣週線長歷史的即期賣出（2013 起）；每個月第一根週棒是決策日",
                      "percentile": "5 年百分位只用決策日（含）之前的 260 根週棒算，不夠 234 根的月份不當決策日——不偷看未來",
                      "pool": "預算池：每個月把月預算放進池子；池子＝到目前為止累積的預算 − 已經換掉的台幣。沒換的錢留在池子裡，之後便宜時可以一次多換",
                      "A": "每月固定換一個月預算",
                      "B": "每月換 max(規則比例 × 池子, 池子 ÷ 剩餘月數)，不超過池子；期限＝視窗結束，最後一個月把池子清空，所以總額跟 A 一樣",
                      "pureB": "每月換 規則比例 × 池子，不保底；視窗結束時池子裡常常還有錢沒換",
                      "improve": "改善＝(A 的平均匯率 − B 的平均匯率) ÷ A 的平均匯率；正值表示 B 換到的人民幣比較便宜",
                      "bigWins": "改善達到裁決門檻的視窗，各自找出單月換最多的那個決策日再歸戶；日期都一樣，就是同一次事件被重複計算"},
           "main": main, "decision": fx_decide(main),
           "notes": [FX_OVERLAP_NOTE, FX_CNY_NOTE]}
    return out


def build_fx(series, now, problems, paths=None):
    """data/analysis/fx.json：兩個幣別的位置、成本、規則試算的公開部分，加人民幣的回測摘要。"""
    paths = paths or default_paths()
    out = {"generatedAt": iso(now), "slot": "review", "labels": dict(LABEL_NOTES, **{LABEL_SIMULATED: "拿歷史資料照規則重演一遍算出來的，不是實際發生過的交易"}),
           "notes": ["位置、成本都是事實；規則試算只是把百分位對到規則表的那一檔，比例是對預算池算的。這裡沒有任何個人的金額。", FX_BANK_NOTE, FX_CNY_NOTE, FX_FOOT_NOTE],
           "rules": {"label": "規則試算", "input": "5 年百分位（週線即期賣出的視窗，拿最新的日線即期賣出去比）", "table": FX_RULE_TABLE,
                     "appliesTo": "預算池（到目前為止累積的預算 − 已經換掉的台幣）",
                     "note": "1 年百分位並列顯示但不進規則（1 年太短）"},
           "currencies": {}, "backtest": None}
    latest = {}
    if os.path.exists(paths["latest"]):
        try:
            with open(paths["latest"], encoding="utf-8") as fh:
                latest = (json.load(fh) or {}).get("assets") or {}
        except Exception:                                 # noqa: B902
            latest = {}
    for aid, code in FX_CURRENCIES:
        try:
            daily = load_history_daily(aid, paths)
            weekly = series.get(aid) or []
            if not daily:
                raise AnalyzeError("沒有 %s 的日線歷史" % aid)
            cur = {"d": daily[-1]["d"], "c": daily[-1].get("c")}
            pos = {"1y": dict(fx_position(daily, FX_DAILY_WINDOW, FX_MIN_DAILY), window="%d 個交易日（日線）" % FX_DAILY_WINDOW)}
            for name, w in FX_WEEK_WINDOWS.items():
                need = int(math.ceil(w * MIN_COVERAGE))
                pos[name] = dict(fx_position(weekly, w, need, current=cur), window="%d 週（週線）" % w)
            y = pos["1y"]
            dist = ({"fromLowPct": round((y["value"] / y["low"] - 1.0) * 100.0, 2), "fromHighPct": round((y["value"] / y["high"] - 1.0) * 100.0, 2)}
                    if y.get("pct") is not None else {"reason": y.get("reason")})
            rule = fx_rule(pos["5y"].get("pct"))
            out["currencies"][code] = {
                "assetId": aid, "priceLabel": "即期賣出", "label": LABEL_CROSSCHECKED, "originNote": FX_ORIGIN_NOTE,
                "latest": {"d": cur["d"], "spotSell": cur["c"], "dateSource": daily[-1].get("dateSource")},
                "percentiles": pos, "distance1y": dist, "spreads": fx_costs(daily, latest.get(aid)),
                "rule": (dict(rule, percentile5y=pos["5y"]["pct"], label="規則試算") if rule
                         else {"reason": pos["5y"].get("reason") or "資料不足"})}
        except AnalyzeError as e:
            problems.append("匯率（%s）：%s" % (code, e))
            out["currencies"][code] = {"reason": str(e)}
    prev = None
    p = os.path.join(paths["analysis"], "fx.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as fh:
                prev = (json.load(fh) or {}).get("backtest")
        except Exception:                                 # noqa: B902
            prev = None
    weekly_cny = series.get("fx_cny") or []
    reusable = bool(prev and prev.get("main") and prev.get("model") == FX_BACKTEST_MODEL and
                    prev.get("schema") == FX_BACKTEST_SCHEMA)                 # 別的模型、別的格式算出來的結果不沿用
    if now.weekday() == 0 or not reusable:                             # 只在週一重算；其餘天沿用，日期照實寫
        try:
            if not weekly_cny:
                raise AnalyzeError("沒有 fx_cny 的週線長歷史")
            out["backtest"] = build_backtest(weekly_cny, now)
        except AnalyzeError as e:
            problems.append("匯率（回測）：%s" % e)
            out["backtest"] = {"reason": str(e)}
    else:
        out["backtest"] = dict(prev, reused=True, reusedOn=now.strftime("%Y-%m-%d"))
    return out


# ==========================================================================
# FS1：個股財報事實＋EPS 推算（寫進 risk.json 的 fundamentals；只在 15:30 那一輪抓，輕量更新不碰）
#
# 來源只有 FinMind 的四個資料集（主機早就在白名單裡）；任何一個抓不到，那個標的這一輪就是「暫時讀不到」，不換來源、不沿用舊數字。
# 卡片要的摘要與分析頁要的明細放在同一塊、跟趨勢一樣住在 risk.json：首屏本來就會抓它，不多任何請求，也不多任何新檔
# （publish.py 的擁有清單是逐檔列名的保護檔；新檔不在清單裡、雲端不會提交）。
# 只列事實與標明「推算」的數字；這裡沒有任何判斷。
# ==========================================================================
FS_DATASETS = (("per", "TaiwanStockPER"), ("statements", "TaiwanStockFinancialStatements"),
               ("revenue", "TaiwanStockMonthRevenue"), ("balance", "TaiwanStockBalanceSheet"))
FS_FETCH_DAYS = {"per": 3683, "statements": 1220, "revenue": 830, "balance": 1220}   # 各往前抓幾天：10 年多一個月／8 季加公布的時間差／13 個月加去年同月
FS_PER_LOW_PCT = 20.0                    # 估值的狀態：本益比的 10 年百分位低於它＝本益比偏低（跟自己過去比）
FS_PER_HIGH_PCT = 80.0                   # 高於它＝本益比偏高（跟自己過去比）；其餘＝中間。門檻只有這一份，前端從 JSON 拿
FS_WINDOW_YEARS = (("5y", 5), ("10y", 10))
FS_STATE_WINDOW = "10y"                  # 狀態看哪一個視窗
FS_QUARTERS = 8                          # 列最近幾季的單季 EPS
FS_TTM_QUARTERS = 4                      # 近四季 EPS、ROE 用幾季
FS_MARGIN_QUARTERS = 4                   # 推算用的淨利率看最近幾季（取最低／平均／最高）
FS_REVENUE_MONTHS = 13                   # 列最近幾個月的營收
FS_FILL_MONTHS = 3                       # 還沒公布的月份，用已公布的最近幾個月平均代入
FS_PAR_VALUE = 10.0                      # 股數＝股本 ÷ 面額（元）
FS_SHARE_CHECK_PCT = 5.0                 # 用這個股數回算最新一季 EPS，跟公布的差超過幾 % 就不推算（面額可能不是 10 元）
LABEL_FORECAST = "推算"                  # 推算的數字一律帶這兩個字
FS_KIND_ACTUAL, FS_KIND_FILL = "已公布", "代入"
FS_EQUITY_PARENT = "EquityAttributableToOwnersOfParent"    # 只在資產負債表用：歸屬於母公司業主之權益
# ★ 綜合損益表裡也有一個同名的 type，但那一項是「綜合損益總額歸屬於母公司業主」（淨利再加其他綜合損益），不是淨利：
#   淨利率、ROE、EPS 推算都不拿它算（Codex 第 1 輪 4992091947；FinMind 的官方欄位範例寫的就是綜合損益總額）。
FS_NET_INCOME = "IncomeAfterTaxes"                         # 綜合損益表：本期淨利（淨損），含非控制權益
FS_NET_DIRECT, FS_NET_CHECKED = "direct", "checked"        # 歸屬母公司淨利哪來的：來源直接給的那一列／本期淨利（用公布的 EPS 核對過才用）
# 畫面上逐季標的那幾個字（2026-12-22 裁決丙：算法不變，逐季標出用的是哪一種）。前端只照 JSON 的 netIncomeLabels 印，不自己另寫一份。
FS_NET_LABELS = {FS_NET_DIRECT: "來源直接給", FS_NET_CHECKED: "本期淨利，EPS 核對過"}
FS_NET_NOTE = ("歸屬母公司淨利：來源的綜合損益表直接有「淨利（淨損）歸屬於母公司業主」那一列就用它；沒有的話用「本期淨利（淨損）」（含非控制權益），"
               "而且只在它除以那一季的股數之後，跟公布的 EPS 差不超過 %g%% 時才用，對不上就寫資料不足。"
               "綜合損益表裡 type 叫 EquityAttributableToOwnersOfParent 的那一項是「綜合損益總額歸屬於母公司業主」（含其他綜合損益），不拿來算任何獲利數字。"
               % FS_SHARE_CHECK_PCT)
FS_SOURCE_NOTE = "FinMind（TaiwanStockPER、TaiwanStockFinancialStatements、TaiwanStockMonthRevenue、TaiwanStockBalanceSheet）"
FS_NOT_APPLICABLE = "這一類標的沒有財報（本益比、EPS 這些數字只有個股才有）"
FS_NO_SOURCE = "未接來源（這一版只有台股財報）"
FS_NOTE = ("財報（fundamentals）：本益比、股價淨值比、殖利率各自在近 5 年／近 10 年的百分位＝視窗裡比現在低的日子佔幾 %%（跟現在一樣的不算）；"
           "估值的狀態只看本益比的 10 年百分位——低於 %g%%＝本益比偏低、高於 %g%%＝本益比偏高、其餘＝中間，都是跟它自己的過去比。"
           "EPS 推算＝季營收 × 淨利率 ÷ 股數，是照規則算的，不是任何來源給的數字，一律標「%s」。"
           % (FS_PER_LOW_PCT, FS_PER_HIGH_PCT, LABEL_FORECAST))
_FS_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_FS_QUARTER_END = {(3, 31): 1, (6, 30): 2, (9, 30): 3, (12, 31): 4}


def fs_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def fs_stock_code(a):
    """這個標的的台股代號。不是個股：None（不適用）；是個股但這一版沒有來源（不是 tw 開頭加數字的 id）：空字串。"""
    if a.get("assetClass") != "stock":
        return None
    m = re.match(r"^tw([0-9]{4,6})$", str(a.get("id") or ""))
    return m.group(1) if m else ""


def fs_rows(j, code):
    """FinMind 的回應 → 這個代號的列。msg／status 不對、data 不是陣列一律當失敗（超過用量時 HTTP 照樣回 200，錯誤只寫在 msg 裡）。"""
    if not isinstance(j, dict):
        raise fd.FetchError("FinMind 回應不是預期的格式")
    if j.get("msg") != "success" or j.get("status") != 200:
        raise fd.FetchError("FinMind 回報失敗：msg=%r status=%r" % (j.get("msg"), j.get("status")))
    data = j.get("data")
    if not isinstance(data, list):
        raise fd.FetchError("FinMind 回應裡沒有 data 陣列")
    return [r for r in data if isinstance(r, dict) and str(r.get("stock_id")) == str(code)]


def fs_fetch(f, dataset, code, start_date):
    url = "%s?dataset=%s&data_id=%s&start_date=%s" % (fd.FINMIND_URL, dataset, url_quote(str(code), safe=""), start_date)
    j = f.get(url, delay=1.0, expect_json=True, headers={"Accept": "application/json, text/plain, */*"})
    return fs_rows(j, code)


# ---- 季與月的小工具
def fs_quarter_of(day):
    """季末日（3/31、6/30、9/30、12/31）→ (年, 季)；不是季末日回 None。"""
    d = parse_day(day)
    q = _FS_QUARTER_END.get((d.month, d.day))
    return (d.year, q) if q else None


def fs_qindex(yq):
    return yq[0] * 4 + yq[1] - 1


def fs_qof(i):
    return (i // 4, i % 4 + 1)


def fs_qname(yq):
    return "%04dQ%d" % (yq[0], yq[1])


def fs_quarter_end(yq):
    for (m, d), q in _FS_QUARTER_END.items():
        if q == yq[1]:
            return "%04d-%02d-%02d" % (yq[0], m, d)


def fs_quarter_months(yq):
    return ["%04d-%02d" % (yq[0], m) for m in range(3 * yq[1] - 2, 3 * yq[1] + 1)]


def fs_mindex(month):
    return int(month[:4]) * 12 + int(month[5:7]) - 1


def fs_mname(i):
    return "%04d-%02d" % (i // 12, i % 12 + 1)


def fs_years_before(d, years):
    try:
        return d.replace(year=d.year - years)
    except ValueError:                                           # 2/29
        return d.replace(year=d.year - years, day=28)


# ---- 本益比、股價淨值比、殖利率：最新值＋在自己近 5／10 年裡的位置
def fs_per_rows(rows):
    """TaiwanStockPER → 一天一列、依日期排序 [{d, per, pbr, yield}]；日期只認回應自己的 date 欄。"""
    out = {}
    for r in rows:
        day = str(r.get("date") or "")
        if not _FS_DAY.match(day):
            continue
        out[day] = {"d": day, "per": fd.to_float(r.get("PER")), "pbr": fd.to_float(r.get("PBR")), "yield": fd.to_float(r.get("dividend_yield"))}
    return [out[k] for k in sorted(out)]


def fs_days_below_pct(value, xs):
    """視窗裡比 value 低的日子佔幾 %（跟現在一樣的不算）。"""
    if not xs:
        return None
    return round(sum(1 for x in xs if x < value) / float(len(xs)) * 100.0, 1)


def fs_metric(rows, key, name, zero_ok=False):
    """一個估值數字：最新值、資料日期、近 5／10 年的百分位。來源寫 0 或空白（虧損時沒有本益比）就不算那一天；
    視窗裡有資料的期間不到九成（MIN_COVERAGE）寫資料不足，不硬算。"""
    def ok(v):
        return fs_num(v) and (v >= 0 if zero_ok else v > 0)
    last = rows[-1]
    out = {"value": None, "date": last["d"], "label": LABEL_SINGLE, "windows": {}}
    v = last.get(key)
    if not ok(v):
        out["reason"] = "資料不足：%s 最新一筆（%s）來源沒有給數字" % (name, last["d"])
        return out
    out["value"] = round(v, 2)
    end = parse_day(last["d"])
    for wk, years in FS_WINDOW_YEARS:
        start = fs_years_before(end, years)
        win = [r for r in rows if parse_day(r["d"]) > start and ok(r.get(key))]
        have = (end - parse_day(win[0]["d"])).days if win else 0
        w = {"pct": None, "years": years, "n": len(win), "from": win[0]["d"] if win else None, "through": last["d"]}
        if have < (end - start).days * MIN_COVERAGE:
            w["reason"] = "資料不足：近 %d 年的視窗裡，資料從 %s 才開始（不到視窗的 %d%%）" % (years, w["from"] or "—", round(MIN_COVERAGE * 100))
        else:
            w["pct"] = fs_days_below_pct(v, [r[key] for r in win])
        out["windows"][wk] = w
    return out


def fs_valuation(per_rows):
    if not per_rows:
        return {"reason": "資料不足：來源這段期間沒有本益比資料"}
    return {"date": per_rows[-1]["d"],
            "per": fs_metric(per_rows, "per", "本益比"),
            "pbr": fs_metric(per_rows, "pbr", "股價淨值比"),
            "dividendYield": fs_metric(per_rows, "yield", "殖利率", zero_ok=True)}


def fs_state(valuation):
    """估值的狀態（三態在這裡判，前端只照 key 換成字）：只看本益比在 FS_STATE_WINDOW 的百分位。
    低於 FS_PER_LOW_PCT＝low、高於 FS_PER_HIGH_PCT＝high、其餘（含剛好等於門檻）＝mid；沒有百分位＝na，原因照實寫。"""
    v = valuation or {}
    per = v.get("per") or {}
    w = (per.get("windows") or {}).get(FS_STATE_WINDOW) or {}
    pct = w.get("pct")
    if not fs_num(pct):
        return {"key": "na", "reason": w.get("reason") or per.get("reason") or v.get("reason") or "資料不足：沒有本益比的百分位"}
    return {"key": "low" if pct < FS_PER_LOW_PCT else ("high" if pct > FS_PER_HIGH_PCT else "mid"), "pct": pct, "window": FS_STATE_WINDOW}


# ---- 季報：單季 EPS、近四季、ROE
def fs_pivot(rows):
    """長格式（date／type／value 一列一個數字）→ {日期: {type: 值}}。"""
    out = {}
    for r in rows:
        day, typ, val = str(r.get("date") or ""), r.get("type"), fd.to_float(r.get("value"))
        if not _FS_DAY.match(day) or not typ or val is None:
            continue
        out.setdefault(day, {})[str(typ)] = val
    return out


def fs_direct_parent_net(rows):
    """來源直接給的「淨利（淨損）歸屬於母公司業主」→ {日期: 值}。只看 origin_name（來源附的中文科目名）：要同時有「淨利」與「歸屬於母公司」、
    而且沒有「綜合損益」；type 叫什麼不管（type 叫 EquityAttributableToOwnersOfParent 的那一列是綜合損益總額，名稱對不上就不會被收）。
    同一天有兩列都對得上、數字又不一樣＝分不出來，那一天不用。"""
    out, unclear = {}, set()
    for r in rows:
        day, name, val = str(r.get("date") or ""), str(r.get("origin_name") or ""), fd.to_float(r.get("value"))
        if not _FS_DAY.match(day) or val is None:
            continue
        if "淨利" in name and "歸屬於母公司" in name and "綜合損益" not in name:
            if day in out and out[day] != val:
                unclear.add(day)
            out[day] = val
    return dict((d, v) for d, v in out.items() if d not in unclear)


def fs_parent_net(vals, direct, eps, capital):
    """一季的歸屬母公司淨利 → (值, 哪來的, 沒有值的原因)。
      1. 來源直接給的那一列（direct）有就用；
      2. 沒有：用本期淨利（含非控制權益），但要先除以那一季的股數（股本 ÷ FS_PAR_VALUE），跟公布的 EPS 差不超過 FS_SHARE_CHECK_PCT% 才用——
         差得多代表非控制權益不小（或面額不是 10 元），這時候它不是歸屬母公司淨利，寫資料不足、不硬用；
      3. 綜合損益總額（type 叫 FS_EQUITY_PARENT 的那一列）從頭到尾不看。"""
    if fs_num(direct):
        return direct, FS_NET_DIRECT, None
    total = vals.get(FS_NET_INCOME)
    if not fs_num(total):
        return None, None, "來源沒有歸屬母公司淨利，也沒有本期淨利"
    if not fs_num(capital) or capital <= 0:
        return None, None, "來源沒有歸屬母公司淨利；那一季的資產負債表沒有股本，沒辦法用公布的 EPS 核對本期淨利"
    implied = total / (capital / FS_PAR_VALUE)
    if not eps or abs(implied / eps - 1.0) * 100.0 > FS_SHARE_CHECK_PCT:
        return None, None, ("來源沒有歸屬母公司淨利；本期淨利（含非控制權益）÷ 股數是 %.2f，跟公布的 EPS %.2f 差超過 %g%%，不拿它當歸屬母公司淨利"
                            % (implied, eps, FS_SHARE_CHECK_PCT))
    return total, FS_NET_CHECKED, None


def fs_quarters(rows, today, balance=None):
    """綜合損益表 → {季的序號: {q, date, eps, revenue, netIncome, netIncomeParent, netIncomeSource, netIncomeReason}}。
    只收日期是季末日、那一季已經結束、而且有 EPS 的；來源的數字是單季（不是累計）。
    netIncome＝本期淨利（含非控制權益）；netIncomeParent＝歸屬母公司淨利（怎麼來的見 fs_parent_net；balance 是資產負債表，核對用）。"""
    out, direct = {}, fs_direct_parent_net(rows)
    for day, vals in fs_pivot(rows).items():
        yq = fs_quarter_of(day)
        if yq is None or parse_day(day) >= today or not fs_num(vals.get("EPS")):
            continue
        net, source, why = fs_parent_net(vals, direct.get(day), vals["EPS"], ((balance or {}).get(day) or {}).get("OrdinaryShare"))
        out[fs_qindex(yq)] = {"q": fs_qname(yq), "date": day, "eps": round(vals["EPS"], 2), "revenue": vals.get("Revenue"),
                              "netIncome": vals.get(FS_NET_INCOME), "netIncomeParent": net, "netIncomeSource": source, "netIncomeReason": why}
    return out


def fs_net_gap(qs):
    """這幾季裡第一個沒有歸屬母公司淨利的：「（季：原因）」；都有就是空字串。"""
    for q in qs:
        if q is not None and not fs_num(q.get("netIncomeParent")) and q.get("netIncomeReason"):
            return "（%s：%s）" % (q["q"], q["netIncomeReason"])
    return ""


def fs_net_sources(qs):
    """這幾季的歸屬母公司淨利各是哪一種：[{"q": 季, "source": FS_NET_DIRECT 或 FS_NET_CHECKED}]，照給的順序、一季一筆。
    只在每一季都有值的時候才叫它（ROE、淨利率算得出來的時候）；畫面拿它寫「這個數字用的是哪一種淨利」。"""
    return [{"q": q["q"], "source": q["netIncomeSource"]} for q in qs]


def fs_quarter_table(quarters):
    """最近 FS_QUARTERS 季（有的才列），舊到新；每季帶淨利率（歸屬母公司淨利 ÷ 營收）。"""
    out = []
    for i in sorted(quarters)[-FS_QUARTERS:]:
        q = quarters[i]
        row = {"q": q["q"], "date": q["date"], "eps": q["eps"],
               "revenue": int(round(q["revenue"])) if fs_num(q.get("revenue")) else None,
               "netIncomeParent": int(round(q["netIncomeParent"])) if fs_num(q.get("netIncomeParent")) else None, "marginPct": None}
        if row["revenue"] and row["netIncomeParent"] is not None and row["revenue"] > 0:
            row["marginPct"] = round(q["netIncomeParent"] / q["revenue"] * 100.0, 2)
        if q.get("netIncomeSource"):
            row["netIncomeSource"] = q["netIncomeSource"]
        elif q.get("netIncomeReason"):
            row["netIncomeReason"] = q["netIncomeReason"]
        out.append(row)
    return out


def fs_ttm(quarters, balance):
    """近四季 EPS 合計與 ROE（近四季歸屬母公司淨利 ÷ 期初期末平均權益）；少一季、少一個權益就寫資料不足，不硬算。"""
    out = {"eps": None, "roePct": None, "label": LABEL_SINGLE}
    if not quarters:
        out["reason"] = out["roeReason"] = "資料不足：來源沒有季報"
        return out
    li = max(quarters)
    need = sorted(li - k for k in range(FS_TTM_QUARTERS))
    miss = [fs_qname(fs_qof(i)) for i in need if i not in quarters]
    if miss:
        out["reason"] = out["roeReason"] = "資料不足：近 %d 季缺 %s" % (FS_TTM_QUARTERS, "、".join(miss))
        return out
    qs = [quarters[i] for i in need]
    out.update({"eps": round(sum(q["eps"] for q in qs), 2), "quarters": [q["q"] for q in qs], "through": qs[-1]["date"]})
    begin_day, end_day = fs_quarter_end(fs_qof(li - FS_TTM_QUARTERS)), qs[-1]["date"]
    begin, end = (balance.get(begin_day) or {}).get(FS_EQUITY_PARENT), (balance.get(end_day) or {}).get(FS_EQUITY_PARENT)
    if not all(fs_num(q.get("netIncomeParent")) for q in qs):
        out["roeReason"] = "資料不足：近 %d 季裡有一季沒有歸屬母公司淨利%s" % (FS_TTM_QUARTERS, fs_net_gap(qs))
    elif not fs_num(begin) or not fs_num(end) or begin + end <= 0:
        out["roeReason"] = "資料不足：缺 %s 或 %s 的權益（期初、期末）" % (begin_day, end_day)
    else:
        out.update({"roePct": round(sum(q["netIncomeParent"] for q in qs) / ((begin + end) / 2.0) * 100.0, 2),
                    "equityFrom": begin_day, "equityThrough": end_day, "netIncomeSources": fs_net_sources(qs)})
    return out


# ---- 月營收
def fs_monthly_revenue(rows, today):
    """TaiwanStockMonthRevenue → ({"YYYY-MM": {month, revenue, sourceDate[, created]}}, 丟掉幾列)。
    ★ 所屬月份只認 revenue_year／revenue_month：date 欄是「次月 1 日」（2026-11-01 那一列是 10 月的營收），拿它當月份會整個錯一個月。
    還沒結束的月份（今天所在的月與之後）不收：一個月的營收不可能在那個月結束前公布。"""
    out, dropped = {}, 0
    this_month = (today.year, today.month)
    for r in rows:
        try:
            y, m = int(r.get("revenue_year")), int(r.get("revenue_month"))
        except (TypeError, ValueError):
            dropped += 1
            continue
        rev = fd.to_float(r.get("revenue"))
        if not 1 <= m <= 12 or rev is None or rev <= 0 or (y, m) >= this_month:
            dropped += 1
            continue
        key = "%04d-%02d" % (y, m)
        row = {"month": key, "revenue": int(round(rev)), "sourceDate": str(r.get("date") or "")[:10] or None}
        created = str(r.get("create_time") or "")[:10]
        if _FS_DAY.match(created):
            row["created"] = created
        out[key] = row
    return out, dropped


def fs_revenue_table(rev, dropped=0):
    """最近 FS_REVENUE_MONTHS 個月（到最新公布的那個月為止）的營收與年增率；沒有去年同月就不算年增。"""
    if not rev:
        return {"months": [], "reason": "資料不足：來源這段期間沒有月營收"}
    last = fs_mindex(max(rev))
    rows = []
    for i in range(last - FS_REVENUE_MONTHS + 1, last + 1):
        cur = rev.get(fs_mname(i))
        if not cur:
            continue
        prev = rev.get(fs_mname(i - 12))
        row = {"month": cur["month"], "revenue": cur["revenue"], "yoyPct": None}
        if prev:
            row["yoyPct"] = round((cur["revenue"] / float(prev["revenue"]) - 1.0) * 100.0, 2)
        else:
            row["yoyReason"] = "資料不足：沒有去年同月（%s）的營收" % fs_mname(i - 12)
        if cur.get("created"):
            row["created"] = cur["created"]
        rows.append(row)
    out = {"months": rows, "through": fs_mname(last), "label": LABEL_SINGLE}
    if dropped:
        out["droppedRows"] = dropped
    return out


# ---- EPS 推算（規則，不是模型）
def fs_forecast(quarters, rev, balance, made_on):
    """下一季與全年的 EPS 區間。算不出來回 {"reason": …}，不硬算。
      * 下一季＝最新一季季報的下一季。那一季的營收＝已公布月份的實際值＋還沒公布的月份各用「已公布的最近 FS_FILL_MONTHS 個月平均」代入。
      * 淨利率＝歸屬母公司淨利 ÷ 營收，取最近 FS_MARGIN_QUARTERS 季的最低／平均／最高 → EPS 的低／中／高＝營收 × 淨利率 ÷ 股數。
      * 股數＝最新一季資產負債表的股本 ÷ FS_PAR_VALUE；先拿它回算最新一季的 EPS，跟公布的差超過 FS_SHARE_CHECK_PCT% 就不推算。
      * 全年＝那一年已公布各季的 EPS＋還沒公布各季照同一條規則推算的 EPS。"""
    if not quarters:
        return {"reason": "資料不足：來源沒有季報"}
    li = max(quarters)
    last = quarters[li]
    qs = [quarters.get(i) for i in sorted(li - k for k in range(FS_MARGIN_QUARTERS))]
    if any(q is None or not fs_num(q.get("revenue")) or q["revenue"] <= 0 or not fs_num(q.get("netIncomeParent")) for q in qs):
        return {"reason": "資料不足：近 %d 季的營收或歸屬母公司淨利不齊，算不出淨利率%s" % (FS_MARGIN_QUARTERS, fs_net_gap(qs))}
    raw = [q["netIncomeParent"] / q["revenue"] for q in qs]
    rates = (min(raw), mean(raw), max(raw))
    capital = (balance.get(last["date"]) or {}).get("OrdinaryShare")
    if not fs_num(capital) or capital <= 0:
        return {"reason": "資料不足：%s 的資產負債表沒有股本，算不出股數" % last["date"]}
    count = capital / FS_PAR_VALUE
    implied = last["netIncomeParent"] / count
    if not last["eps"] or abs(implied / last["eps"] - 1.0) * 100.0 > FS_SHARE_CHECK_PCT:
        return {"reason": "資料不足：股本 ÷ %g 算出的股數對不上公布的 EPS（%s 回算 %.2f、公布 %.2f，差超過 %g%%），不推算"
                          % (FS_PAR_VALUE, last["q"], implied, last["eps"], FS_SHARE_CHECK_PCT)}
    months = sorted(rev)
    if len(months) < FS_FILL_MONTHS:
        return {"reason": "資料不足：已公布的月營收不到 %d 個月" % FS_FILL_MONTHS}
    fill_months = months[-FS_FILL_MONTHS:]
    fill = mean([rev[m]["revenue"] for m in fill_months])

    def month_rows(yq):
        return [{"month": m, "revenue": rev[m]["revenue"], "kind": FS_KIND_ACTUAL} if m in rev
                else {"month": m, "revenue": int(round(fill)), "kind": FS_KIND_FILL} for m in fs_quarter_months(yq)]

    def eps3(rows):
        total = sum(r["revenue"] for r in rows)
        return [total * r / count for r in rates]

    nq = fs_qof(li + 1)
    rows = month_rows(nq)
    lo, mid, hi = eps3(rows)
    out = {"label": LABEL_FORECAST, "madeOn": made_on,
           "basis": {"statementsThrough": last["q"], "revenueThrough": months[-1], "fillMonths": fill_months, "fillRevenue": int(round(fill)),
                     "margins": [{"q": q["q"], "pct": round(r * 100.0, 2)} for q, r in zip(qs, raw)], "netIncomeSources": fs_net_sources(qs),
                     "marginLowPct": round(rates[0] * 100.0, 2), "marginMidPct": round(rates[1] * 100.0, 2), "marginHighPct": round(rates[2] * 100.0, 2),
                     "shareCount": int(round(count)), "shareDate": last["date"], "parValue": FS_PAR_VALUE,
                     "impliedEps": round(implied, 2), "reportedEps": last["eps"]},
           "nextQuarter": {"q": fs_qname(nq), "months": rows, "monthsActual": sum(1 for r in rows if r["kind"] == FS_KIND_ACTUAL),
                           "revenue": sum(r["revenue"] for r in rows), "epsLow": round(lo, 2), "epsMid": round(mid, 2), "epsHigh": round(hi, 2)}}
    year, sums, months_actual, actual, forecast, missing = nq[0], [0.0, 0.0, 0.0], 0, [], [], []
    for q in (1, 2, 3, 4):
        i = fs_qindex((year, q))
        if i <= li:
            if i not in quarters:
                missing.append(fs_qname((year, q)))
                continue
            actual.append({"q": quarters[i]["q"], "eps": quarters[i]["eps"]})
            sums = [s + quarters[i]["eps"] for s in sums]
            months_actual += 3
        else:
            r = month_rows((year, q))
            e = eps3(r)
            k = sum(1 for x in r if x["kind"] == FS_KIND_ACTUAL)
            forecast.append({"q": fs_qname((year, q)), "monthsActual": k, "epsLow": round(e[0], 2), "epsMid": round(e[1], 2), "epsHigh": round(e[2], 2)})
            sums = [s + x for s, x in zip(sums, e)]
            months_actual += k
    if missing:
        out["fullYear"] = {"year": year, "reason": "資料不足：缺 %s 的季報，全年加不起來" % "、".join(missing)}
    else:
        out["fullYear"] = {"year": year, "actual": actual, "forecast": forecast, "monthsActual": months_actual,
                           "epsLow": round(sums[0], 2), "epsMid": round(sums[1], 2), "epsHigh": round(sums[2], 2)}
    return out


def fs_update_log(prev_entry, quarters, forecast, logged_on):
    """推算對帳（只增不改）：上一輪記著「還沒公布的那一季」最後一次的推算（pendingForecasts）；這一輪看到那一季的實際 EPS 公布了，
    就把「公布前最後一次推算的區間」與實際值追加進 forecastLog，既有的每一筆一個字都不動、同一季不記第二次。回傳 (pending, log)。"""
    prev_entry = prev_entry if isinstance(prev_entry, dict) else {}
    log = [e for e in (prev_entry.get("forecastLog") or []) if isinstance(e, dict)]
    pending = dict((k, v) for k, v in (prev_entry.get("pendingForecasts") or {}).items() if isinstance(v, dict))
    logged = set(e.get("q") for e in log)
    by_name = dict((q["q"], q) for q in quarters.values())
    for name in sorted(pending):
        actual = by_name.get(name)
        if actual is None:
            continue
        f0 = pending.pop(name)
        if name in logged or not all(fs_num(f0.get(k)) for k in ("epsLow", "epsMid", "epsHigh")):
            continue
        log.append({"q": name, "label": LABEL_FORECAST, "madeOn": f0.get("madeOn"), "monthsActual": f0.get("monthsActual"),
                    "epsLow": f0["epsLow"], "epsMid": f0["epsMid"], "epsHigh": f0["epsHigh"],
                    "actualEps": actual["eps"], "actualDate": actual["date"],
                    "inRange": f0["epsLow"] <= actual["eps"] <= f0["epsHigh"], "loggedOn": logged_on})
    nq = (forecast or {}).get("nextQuarter")
    if nq:
        pending[nq["q"]] = {"madeOn": forecast["madeOn"], "monthsActual": nq["monthsActual"],
                            "epsLow": nq["epsLow"], "epsMid": nq["epsMid"], "epsHigh": nq["epsHigh"]}
    return pending, log


def fs_asset(code, f, now, prev_entry):
    """抓四個資料集、算出一個標的的那一筆。任何一個抓不到或格式不對就丟例外——呼叫的人記成「暫時讀不到」。"""
    today = now.date()
    raw = {}
    for key, dataset in FS_DATASETS:
        raw[key] = fs_fetch(f, dataset, code, (today - timedelta(days=FS_FETCH_DAYS[key])).isoformat())
    balance = fs_pivot(raw["balance"])
    quarters = fs_quarters(raw["statements"], today, balance)
    rev, dropped = fs_monthly_revenue(raw["revenue"], today)
    forecast = fs_forecast(quarters, rev, balance, today.isoformat())
    pending, log = fs_update_log(prev_entry, quarters, forecast, today.isoformat())
    valuation = fs_valuation(fs_per_rows(raw["per"]))
    return {"status": "ok", "symbol": code, "label": LABEL_SINGLE,
            "valuation": valuation, "state": fs_state(valuation),
            "quarters": fs_quarter_table(quarters), "ttm": fs_ttm(quarters, balance),
            "revenue": fs_revenue_table(rev, dropped), "forecast": forecast,
            "pendingForecasts": pending, "forecastLog": log}


def fs_load_previous(paths=None):
    """上一輪 risk.json 裡的 fundamentals.assets（推算對帳要接著記）。→ (dict, 讀不到的原因)。
    沒有這個檔、或檔裡還沒有這一塊：({}, None)。檔在卻讀不懂：({}, 原因)——照實記成錯誤，不當成「本來就沒有」。"""
    p = os.path.join((paths or default_paths())["analysis"], "risk.json")
    if not os.path.exists(p):
        return {}, None
    try:
        with open(p, encoding="utf-8") as fh:
            j = json.load(fh)
    except Exception as e:                                       # noqa: B902
        return {}, "讀不懂（%s）" % e.__class__.__name__
    block = j.get("fundamentals") if isinstance(j, dict) else None
    if block is None:
        return {}, None
    if not isinstance(block, dict) or not isinstance(block.get("assets"), dict):
        return {}, "格式不對（fundamentals 沒有 assets）"
    return block["assets"], None


def build_fundamentals(assets, f, offline, paths, problems, now):
    """risk.json 的 fundamentals：assets.json 的每個標的一筆（國際換算估算不自成一筆）。
    status：ok（有財報）／notApplicable（不是個股）／noSource（個股，但這一版沒有來源）／unavailable（這一輪抓不到，或離線又沒有上一輪的可沿用）。
    抓不到的那一筆不帶任何舊數字，只把推算對帳的紀錄（forecastLog、pendingForecasts）原樣帶著，免得斷掉。"""
    prev, prev_err = fs_load_previous(paths)
    out = {"label": LABEL_SINGLE, "forecastLabel": LABEL_FORECAST, "source": FS_SOURCE_NOTE, "netIncomeLabels": dict(FS_NET_LABELS),
           "thresholds": {"window": FS_STATE_WINDOW, "windowYears": dict(FS_WINDOW_YEARS)[FS_STATE_WINDOW],
                          "lowPct": FS_PER_LOW_PCT, "highPct": FS_PER_HIGH_PCT},
           "method": {
               "percentile": "百分位＝視窗（近 5 年／近 10 年，到最新一筆為止）裡比現在低的日子佔幾 %；跟現在一樣的不算；來源寫 0 或空白的日子不算",
               "state": "估值的狀態只看本益比的 10 年百分位：低於 %g%%＝本益比偏低、高於 %g%%＝本益比偏高、其餘＝中間；都是跟它自己的過去比" % (FS_PER_LOW_PCT, FS_PER_HIGH_PCT),
               "ttm": "近四季 EPS＝最近 %d 季單季 EPS 相加；ROE＝近四季歸屬母公司淨利 ÷ 期初與期末權益（資產負債表的歸屬於母公司業主之權益）的平均" % FS_TTM_QUARTERS,
               "netIncome": "每一季的歸屬母公司淨利都標出是哪一種：「%s」＝來源的綜合損益表直接有那一列；「%s」＝來源沒有那一列，用的是本期淨利（含非控制權益），"
                            "而且除以那一季的股數之後跟公布的 EPS 差不超過 %g%%。ROE 與推算用的淨利率各自寫明用到的那幾季是哪一種"
                            % (FS_NET_LABELS[FS_NET_DIRECT], FS_NET_LABELS[FS_NET_CHECKED], FS_SHARE_CHECK_PCT),
               "revenue": "月營收的月份照來源的 revenue_year／revenue_month（來源的 date 欄是次月 1 日，不是所屬月份）；年增率＝跟去年同月比",
               "forecast": "下一季營收＝已公布月份的實際值＋還沒公布的月份用已公布的最近 %d 個月平均代入；淨利率取最近 %d 季的最低／平均／最高；"
                           "EPS＝營收 × 淨利率 ÷ 股數（股本 ÷ %g）；全年＝已公布各季的 EPS＋還沒公布各季的推算"
                           % (FS_FILL_MONTHS, FS_MARGIN_QUARTERS, FS_PAR_VALUE),
               "forecastLog": "每一季的實際 EPS 公布之後，把公布前最後一次推算的區間與實際值記一筆；只增不改",
           },
           "notes": ["本益比、股價淨值比、殖利率是來源每天算好的值；經 FinMind 取得，15:30 那一輪拿到的通常是前一個交易日的，資料日期照來源寫。",
                     "標「%s」的數字是照上面的規則算出來的，不是任何來源給的；區間只反映過去 %d 季淨利率的高低，不代表實際結果會落在裡面。" % (LABEL_FORECAST, FS_MARGIN_QUARTERS),
                     "這裡只有事實與標明的推算，沒有任何判斷。", FS_NET_NOTE],
           "assets": {}}
    if prev_err:
        problems.append("財報：上一輪的 risk.json %s，推算對帳的舊紀錄接不上，這一輪從空的記起" % prev_err)
    for a in assets:
        aid, code = a.get("id"), fs_stock_code(a)
        if a.get("estimateOf"):                                      # 國際換算估算不自成一筆（這兩行刻意跟趨勢那邊長得不一樣：既有的突變拿那邊當錨點）
            continue
        if code is None:
            out["assets"][aid] = {"status": "notApplicable", "reason": FS_NOT_APPLICABLE}
            continue
        if not code:
            out["assets"][aid] = {"status": "noSource", "reason": FS_NO_SOURCE}
            continue
        old = prev.get(aid) if isinstance(prev.get(aid), dict) else None
        kept = {"pendingForecasts": (old or {}).get("pendingForecasts") or {}, "forecastLog": (old or {}).get("forecastLog") or []}
        if offline or f is None:
            if old and old.get("status") == "ok":
                out["assets"][aid] = old                             # 離線重算：沿用上一輪抓到的那一筆（status.json 的 mode 寫著 offline）
            else:
                out["assets"][aid] = dict({"status": "unavailable", "symbol": code, "reason": "offline：沒有連網，這一輪沒有抓財報"}, **kept)
            continue
        try:
            out["assets"][aid] = fs_asset(code, f, now, old)
        except (fd.FetchError, net_policy.HostNotAllowed, AnalyzeError) as e:
            msg = sanitize(e)
            out["assets"][aid] = dict({"status": "unavailable", "symbol": code,
                                       "reason": "這一輪抓不到財報（%s）；不換來源、不沿用舊數字" % msg}, **kept)
            problems.append("財報 %s：這一輪抓不到（%s）" % (aid, msg))
    return out


def load_assets(paths=None):
    with open((paths or default_paths())["assets"], encoding="utf-8") as fh:
        return json.load(fh)["assets"]


def run(slot, offline=False, dry_run=False, only=None, now=None, paths=None):
    now = now or now_tpe()
    paths = paths or default_paths()
    status = {"generatedAt": iso(now), "lastRun": iso(now), "slot": slot, "ok": False, "mode": "dry-run" if dry_run else "offline" if offline else "live",
              "errors": [], "warnings": [], "produced": [], "requests": 0, "longHistory": {},
              "note": "分析只在 review（15:30）那一輪跑；出錯不影響行情與報告。錯誤訊息不含機器名與路徑。"}
    code = 0
    try:
        assets = load_assets(paths)
        by_id = {a["id"]: a for a in assets}
        by_id.update({e["id"]: e for e in EXTRA_LONG_SERIES})
        f = None if (offline or dry_run) else PolicedFetcher(verbose=True)
        series = {}
        for t in long_targets(assets):
            try:
                pts = update_long_history(t, f, now, status, only=only, offline=offline, dry_run=dry_run, paths=paths)
                if pts:
                    series[t["id"]] = pts
                print("[%s] %s" % (t["id"], status["longHistory"][t["id"]]["action"]))
            except (AnalyzeError, fd.FetchError, net_policy.HostNotAllowed) as e:
                status["errors"].append("history-long %s：%s" % (t["id"], sanitize(e)))
                status["longHistory"][t["id"]]["action"] = "失敗：%s" % sanitize(e)
                print("[%s] 失敗：%s" % (t["id"], sanitize(e)))
                old_pts, _dropped = long_points(t["kind"], load_long(t["id"], paths))
                if old_pts:
                    series[t["id"]] = old_pts
                    status["warnings"].append("history-long %s 這次沒更新，風險用的是到 %s 的舊檔" % (t["id"], old_pts[-1]["d"]))
        if f is not None:
            status["requests"] = f.count
        if dry_run:
            for a in assets:                              # FS1：財報這一輪會發哪些請求（每個台股個股四個資料集）
                if not a.get("estimateOf") and fs_stock_code(a):
                    print("[%s] 財報：會抓 FinMind 的 %s" % (a["id"], "、".join(d for _k, d in FS_DATASETS)))
            print("\n（dry-run：不寫任何分析檔）")
            status["note"] += " dry-run：沒有連網、沒有寫分析檔。"
            return status, 0
        if not series:
            raise AnalyzeError("沒有任何長歷史可用，風險與拆解都算不出來")
        problems = []
        risk_series = dict((k, v) for k, v in series.items() if not by_id.get(k, {}).get("riskExclude"))
        risk, rp = build_risk(risk_series, by_id, now, trend_assets=assets, paths=paths)
        problems += rp
        fs_problems = []                                  # FS1：財報住在 risk.json；要在覆寫之前讀上一輪的（推算對帳接著記）
        risk["fundamentals"] = build_fundamentals(assets, f, offline, paths, fs_problems, now)
        risk["method"]["fundamentals"] = FS_NOTE
        risk["problems"] = risk["problems"] + fs_problems
        problems += fs_problems
        write_json(os.path.join(paths["analysis"], "risk.json"), risk)
        status["produced"].append("data/analysis/risk.json")
        dec = build_decompose(series, now, problems, paths)
        write_json(os.path.join(paths["analysis"], "decompose.json"), dec)
        status["produced"].append("data/analysis/decompose.json")
        cost = build_cost(series, now, problems, paths, f=f, offline=offline)
        write_json(os.path.join(paths["analysis"], "cost.json"), cost)
        status["produced"].append("data/analysis/cost.json")
        fx = build_fx(series, now, problems, paths)
        write_json(os.path.join(paths["analysis"], "fx.json"), fx)
        status["produced"].append("data/analysis/fx.json")
        if f is not None:
            status["requests"] = f.count
        status["errors"] += [sanitize(p) for p in problems]
    except AnalyzeError as e:                             # 算不出來是「結果」（結束碼 2），不是程式壞掉
        status["errors"].append(sanitize(e))
    except Exception as e:                                # noqa: B902
        status["errors"].append("程式壞掉：%s：%s" % (e.__class__.__name__, sanitize(e)))
        traceback.print_exc(limit=3)
        code = 1
    status["ok"] = not status["errors"]
    status["finishedAt"] = iso(now_tpe())
    if not dry_run:
        write_json(os.path.join(paths["analysis"], "status.json"), status)
    if code == 0 and status["errors"]:
        code = 2
    return status, code


def build_parser():
    """參數名是私人倉庫 workflow 依賴的介面（docs/adhoc-workflow.example.yml）：測試釘住，改了要同時改範本並在 CHANGELOG 標「私人 workflow 需更新」。"""
    ap = argparse.ArgumentParser(description="InvestWatch 分析系列：風險、拆解、成本（只在 review 那一輪跑）；--adhoc 是 A1-3 的試算入口")
    ap.add_argument("--slot", default=None, help="這一輪的時段；正式只接受 review（--adhoc 不用給）")
    ap.add_argument("--offline", action="store_true", help="不連網，只用倉庫裡已有的 history-long 重算")
    ap.add_argument("--dry-run", action="store_true", help="只列出會發哪些請求，不連網、不寫檔")
    ap.add_argument("--only", default=None, help="只更新這些 id 的長歷史（逗號分隔），測試用")
    ap.add_argument("--now", default=None, help="測試用：把「現在」當成這個時間（ISO 8601）")
    ap.add_argument("--adhoc", default=None, metavar="SYMBOL", help="A1-3 試算：一支不在清單上的 Yahoo 代號（結果只寫到 --out，倉庫外）")
    ap.add_argument("--asset-class", default=None, choices=ADHOC_CLASSES, help="試算標的的類別")
    ap.add_argument("--expense-ratio", default=None, help="試算標的的費用率（百分比／年，選填；標「使用者輸入」）")
    ap.add_argument("--out", default=None, help="試算結果的目錄，必須在倉庫之外")
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else now_tpe()
    if now.tzinfo is None:
        now = now.replace(tzinfo=TPE)
    if args.adhoc is not None:
        if not args.asset_class:
            print("試算需要 --asset-class（%s 之一）" % "／".join(ADHOC_CLASSES))
            return 2
        print("=" * 62)
        print("InvestWatch 試算（adhoc）  台北時間：%s" % now.strftime("%Y-%m-%d %H:%M:%S"))
        print("=" * 62)
        status, code = adhoc_run(args.adhoc, args.asset_class, args.expense_ratio, args.out, now=now)
        print("產出：%s" % ("、".join(status["produced"]) or "無"))
        if status["errors"]:
            print("::error::試算失敗：%s" % "；".join(status["errors"])[:600])
        print("對外請求：%d；結束碼 %d" % (status["requests"], code))
        return code
    if not args.slot:
        print("需要 --slot（正式只接受 review）；試算請用 --adhoc。")
        return 2
    if args.slot != "review" and not (args.offline or args.dry_run):
        print("分析只在 review（15:30）那一輪跑；收到的是 --slot %s，什麼都不做。" % args.slot)
        return 2
    only = set(x.strip() for x in args.only.split(",") if x.strip()) if args.only else None
    print("=" * 62)
    print("InvestWatch 分析  時段：%s  台北時間：%s%s" % (args.slot, now.strftime("%Y-%m-%d %H:%M:%S"),
                                                   "　【offline】" if args.offline else "　【dry-run】" if args.dry_run else ""))
    print("=" * 62)
    status, code = run(args.slot, offline=args.offline, dry_run=args.dry_run, only=only, now=now)
    print("\n" + "=" * 62)
    print("產出：%s" % ("、".join(status["produced"]) or "無"))
    if status["errors"]:
        print("::warning::分析有 %d 個問題：%s" % (len(status["errors"]), "；".join(status["errors"])[:600]))
    print("對外請求：%d；結束碼 %d" % (status["requests"], code))
    print("=" * 62)
    return code


if __name__ == "__main__":
    sys.exit(main())
