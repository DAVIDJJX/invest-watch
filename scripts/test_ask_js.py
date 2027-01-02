#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_ask_js.py — AI1：分析分頁最下面的「請 Claude 分析」（js/ask.js）

跑法：python -m unittest discover -s scripts -p "test_*.py"
用無頭 Chrome／Edge 開 scripts/test_ask.html（不連網、不讀資料檔；私人倉庫、密碼鎖、行情檔、計時器都是假的），把結果 JSON 倒出來逐題檢查。
★ 找不到瀏覽器時這一組是【紅】的，不是跳過。要指定瀏覽器：環境變數 IW_BROWSER=完整路徑。

釘住的事（規格在 docs/ANALYSIS.md 5.15；對照組見 scripts/mutations_feature/AI1.json）：
  1. 開頁不讀任何東西；按了「讀取」才讀私人倉庫的設定與清單、公開的行情檔。
  2. 送出＝先確認倉庫是私人的，再寫一個要求檔（commit 訊息固定幾個字）；表單不對就什麼都不寫。
  3. 等結果：讀到就顯示並停止；讀取失敗下一次再讀；到了次數上限就照實說等太久、去哪裡看。
  4. 報告的文字先跳脫；完成、被截斷、沒有回答、失敗、沒有送出各自照實標；擋字與少的段落標出來；頁尾那一句一字不差。
  5. 金鑰與模型代號不進畫面；這一支不呼叫任何外部主機。
"""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PAGE = os.path.join(HERE, "test_ask.html")
sys.path.insert(0, HERE)
from test_plain_js import run_page   # noqa: E402  同一套開無頭瀏覽器、讀結果的做法


class TestAskJs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run_page(PAGE)
        cls.by_name = dict((r["name"], r) for r in cls.report.get("results", []))

    def case(self, name):
        self.assertIn(name, self.by_name, "測試頁裡沒有這一題：%s" % name)
        r = self.by_name[name]
        self.assertTrue(r["ok"], "%s：%s" % (name, "；".join(r["problems"])))

    def test_page_really_ran(self):
        self.assertTrue(self.report.get("loaded"), "測試頁沒有載到 js/ask.js")
        self.assertEqual(self.report.get("total"), 18)

    def test_opening_the_page_reads_nothing(self):
        """對照組：一掛上去就讀私人倉庫 → 這一條會紅。"""
        self.case("opening_the_page_reads_nothing_and_shows_only_the_load_button")

    def test_load_draws_the_form_from_the_private_config(self):
        """對照組：標的選單把估算也列進去、或大腦選單印出模型代號 → 這一條會紅。"""
        self.case("load_reads_config_index_and_the_asset_list_then_draws_the_form")

    def test_usage_of_another_month_is_not_this_months(self):
        """對照組：不看月份、直接印清單裡的次數 → 這一條會紅。"""
        self.case("usage_of_another_month_is_not_shown_as_this_months")

    def test_unset_not_set_up_and_unreadable_are_different(self):
        """對照組：沒有設定檔也畫表單 → 這一條會紅。"""
        self.case("unset_and_not_set_up_and_unreadable_are_three_different_messages")

    def test_request_rules_match_the_script(self):
        """對照組：只填一個價位也放行 → 這一條會紅。"""
        self.case("request_rules_are_the_same_as_the_scripts")

    def test_send_checks_private_then_writes_one_file(self):
        """對照組：不確認倉庫是私人的就寫、或 commit 訊息帶了別的東西 → 這一條會紅。"""
        self.case("send_checks_the_repo_is_private_then_writes_one_request_file")

    def test_a_bad_form_writes_nothing(self):
        """對照組：表單不對照樣寫進私人倉庫 → 這一條會紅。"""
        self.case("a_bad_form_writes_nothing_and_keeps_what_was_typed")

    def test_public_repo_or_failed_write_is_said(self):
        """對照組：寫入失敗還顯示已送出 → 這一條會紅。"""
        self.case("a_public_repo_or_a_failed_write_is_said_and_nothing_is_polled")

    def test_polling_shows_the_report_and_stops(self):
        """對照組：讀到結果之後還繼續排讀取 → 這一條會紅。"""
        self.case("polling_shows_the_report_when_it_arrives_and_then_stops")

    def test_a_failed_read_is_tried_again(self):
        """對照組：讀取失敗就整個停住、不說也不再讀 → 這一條會紅。"""
        self.case("a_failed_read_is_counted_and_tried_again")

    def test_polling_gives_up_and_says_so(self):
        """對照組：永遠顯示計算中 → 這一條會紅。"""
        self.case("polling_gives_up_after_the_limit_and_says_where_to_look")

    def test_report_text_is_escaped(self):
        """對照組：報告的文字不跳脫就塞進頁面 → 這一條會紅。"""
        self.case("report_text_is_escaped_and_only_headings_and_bullets_are_formatted")

    def test_every_outcome_is_shown_as_what_it_is(self):
        """對照組：被截斷的回答不標、擋字不標、頁尾少一句 → 這一條會紅。"""
        self.case("every_outcome_is_shown_as_what_it_is")

    def test_risk_reward_shows_label_or_reason(self):
        """對照組：沒有比值時印出一個數字 → 這一條會紅。"""
        self.case("risk_reward_is_shown_with_its_label_or_its_reason")

    def test_history_opens_one_report_on_click(self):
        """對照組：編號不像樣也拿去讀檔 → 這一條會紅。"""
        self.case("history_lists_reports_and_opens_one_on_click")

    def test_the_key_never_reaches_the_page(self):
        self.case("the_key_is_never_asked_for_and_never_drawn")

    def test_ids_and_month(self):
        """對照組：月份用 UTC 算 → 這一條會紅。"""
        self.case("ids_sort_by_time_and_the_month_is_taipei_time")

    def test_no_trading_words_no_counting(self):
        self.case("no_trading_words_and_no_counting_anywhere")


class TestAskSource(unittest.TestCase):
    """不用開瀏覽器就看得出來的事：這一支不碰金鑰、不連任何外部主機；分析頁把它排在該排的位置。"""

    def read(self, rel):
        with open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8") as fh:
            return fh.read()

    def test_the_script_never_touches_the_key_and_calls_no_outside_host(self):
        js = self.read("js/ask.js")
        code = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
        self.assertNotIn("getPat", code)
        self.assertNotIn("Authorization", code)
        self.assertNotIn("http", code)                                           # 沒有任何寫死的網址：私人倉庫只走 Storage，公開檔是相對路徑
        self.assertNotIn("console.", code)
        self.assertEqual(code.count("global.fetch("), 1)
        self.assertIn("var LATEST_URL = 'data/latest.json';", code)
        self.assertEqual(code.count("getJSON("), 1)
        self.assertIn("getJSON(LATEST_URL)", code)
        self.assertEqual(code.count(".saveFile("), 1)                             # 只寫一種檔：要求
        self.assertIn("S().saveFile(INBOX_DIR + id + '.json', built.request, COMMIT_MESSAGE)", code)
        self.assertIn("var COMMIT_MESSAGE = 'ai 要求';", code)
        self.assertNotIn("innerHTML = rep", code)

    def test_the_analysis_page_has_the_section_last_and_loads_the_script_after_its_dependencies(self):
        page = self.read("analysis.html")
        self.assertIn('<section id="ask">', page)
        self.assertLess(page.index('<section id="adhoc">'), page.index('<section id="ask">'))
        self.assertLess(page.index('<section id="ask">'), page.index('<footer class="site-foot">'))
        for dep in ("js/lock.js", "js/storage.js", "js/analysis.js"):
            self.assertLess(page.index('<script src="%s' % dep), page.index('<script src="js/ask.js'), dep)
        self.assertRegex(page, r'<script src="js/ask\.js\?v=[0-9]{8}-[0-9]+"></script>')
        self.assertIn("<script>AnalysisDebug.boot();</script>\n<script>AskClaude.boot();</script>", page)
        for other in ("index.html", "history.html", "records.html", "settings.html"):
            self.assertNotIn("js/ask.js", self.read(other), other)                # 只有分析分頁載這一支；儀表板的首屏請求不變

    def test_no_storage_change_was_needed(self):
        """送出用的是原本就有的 Storage.saveFile：存放層不必多任何函式，同步金鑰也不必多開權限。"""
        st = self.read("js/storage.js")
        self.assertNotIn("dispatches", st)
        self.assertNotIn("actions/workflows", st)
        self.assertNotIn("ai/", st)


if __name__ == "__main__":
    unittest.main(verbosity=2)
