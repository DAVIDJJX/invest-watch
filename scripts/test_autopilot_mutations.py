#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_autopilot_mutations.py — 停點 MUT1：功能類突變的純資料清單（scripts/mutations_feature/<段>.json）

跑法：python -m unittest discover -s scripts -p "test_*.py"
全部離線：暫存資料夾裡做假的倉庫根；比 main 的那幾條用真的 git（git update-ref 做出 refs/remotes/origin/main），不連網。
數字一看就是假的（10、20、30）。

釘住的事（規格 MUT1、Cowork 裁決 04）：
  1. 分支那一份（定義檔在 <倉庫>/scripts/mutations/）讀法嚴格：格式、錨點檔、測試參數任何一處不對就整個載入失敗，不跳過。
     否定的每一條都斷言「那一條的原因字樣」——不然別的檢查會替被改壞的那一條擋下來，突變殺不掉。
  2. 只准新增：main 上已有的每一筆，分支上要有六個欄位都相等的一筆；例外綁 main 上舊內容的雜湊。
  3. 倉庫根有 .git（資料夾或檔）才比 main，不往上層找；比 main 一律用全名；git 的環境變數先拿掉。
  4. main 那一份（驗收機「跟 main 比」把 main 上的定義檔寫到倉庫外再載入）：從目前資料夾讀 main 上的清單，讀不到當沒有、
     任何例外都不丟錯；同一個狀態分支那一份一定丟錯（成對）。
  5. 倉庫裡的真清單真的讀到、真的比過；新資料夾在隱私與擋字串的掃描範圍裡（原文與解析後都掃）；文件與 AGENTS.md 寫了。
為什麼有幾條把定義檔複製到倉庫外、暫時換目前資料夾或 PATH：那就是驗收機載入 main 那一份的樣子（寫到結果資料夾、目前資料夾是
checkout），以及「git 叫不起來」的樣子；都在 try／finally 裡換回來。
對照組：scripts/mutations/autopilot_mutations.py 的 Y 系列。
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, ".claude", "hooks"))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "mutations"))
import iw_common as C                 # noqa: E402
import iw_receive as RC               # noqa: E402
import run_mutations as RM            # noqa: E402
import verify_ci as V                 # noqa: E402
import test_analysis_guards as G      # noqa: E402
import test_autopilot_config as TAC   # noqa: E402

DEFS_PATH = os.path.join(HERE, "mutations", "autopilot_mutations.py")
# 測試自己寫一份資料夾的路徑（不讀定義檔的常數）：定義檔把路徑寫錯時，這裡才看得出來
FEATURE = "scripts/mutations_feature"
MAIN_REF = "refs/remotes/origin/main"
CFG = C.load_json(os.path.join(ROOT, ".claude", "autopilot", "config.json"))
GIT_WHO = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}
_LOADS = [0]


def load_defs(path=DEFS_PATH):
    _LOADS[0] += 1
    spec = importlib.util.spec_from_file_location("iw_mut1_defs_%d" % _LOADS[0], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# 倉庫裡的定義檔載入時就會讀功能類突變的清單；清單壞了它會丟錯。這裡先接住、記下原因，交給
# TestTheRealListIsReadAndScanned.test_the_real_definitions_load 寫出來（不然整個測試檔在載入時就當掉，用檔名直接跑時一條都不算；
# 突變 Y48 就是這種情況）。其他用到 D 的測試在那時會因為 D 是 None 而錯——清單壞了，本來就該整片紅。
try:
    D = load_defs()
    D_LOAD_ERROR = None
except Exception as _e:                                            # noqa: B902
    D, D_LOAD_ERROR = None, _e


def read(rel):
    with io.open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


def git(args, cwd, check=True):
    env = dict(os.environ, **GIT_WHO)
    p = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", "-c", "core.quotepath=false",
                        "-c", "core.ignorecase=false"] + list(args),
                       cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    if check and p.returncode != 0:
        raise AssertionError("git %s：%s" % (" ".join(args), p.stderr.decode("utf-8", "replace")))
    return p.stdout.decode("utf-8", "replace").strip()


@contextlib.contextmanager
def chdir(path):
    old = os.getcwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


@contextlib.contextmanager
def setenv(**kw):
    old = dict((k, os.environ.get(k)) for k in kw)
    os.environ.update(kw)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def entry(n=1, stage="R1", **over):
    e = {"id": "F-%s-%02d" % (stage, n), "desc": "把 10 改成 20", "file": "js/app.js", "old": "var a = 10;", "new": "var a = 20;",
         "tests": ["scripts/test_x.py", "-k", "test_a"]}
    e.update(over)
    return e


class Tree(object):
    """暫存資料夾裡的假倉庫根：真的設定檔、兩個錨點檔、一個測試檔；可以放清單、可以變成 git 倉庫。"""

    def __init__(self, sub="repo", tmp=None):
        self.tmp = tmp or tempfile.mkdtemp(prefix="iw-mut1-")
        self.root = os.path.join(self.tmp, *sub.split("/"))
        self.write(".claude/autopilot/config.json", json.dumps(CFG, ensure_ascii=False))
        self.write("js/app.js", "var a = 10;\nvar b = 20;\n")
        self.write("js/b.js", "var c = 30;\n")
        self.write("scripts/test_x.py", "# 假的測試檔\n")

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def write(self, rel, data):
        p = self.path(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with io.open(p, "wb") as fh:
            fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))

    def put(self, stage, entries, indent=1):
        self.write(FEATURE + "/%s.json" % stage, json.dumps(entries, ensure_ascii=False, indent=indent))

    def remove(self, rel):
        p = self.path(rel)
        if os.path.isdir(p):
            shutil.rmtree(p)
        else:
            os.remove(p)

    def init(self):
        git(["init", "-q", "-b", "main"], self.root)
        return self

    def land(self, ref=True):
        """把現在的樣子 commit 起來；ref＝True 時 refs/remotes/origin/main 指到它（＝main）。"""
        git(["add", "-A"], self.root)
        git(["commit", "-q", "--allow-empty", "-m", "main"], self.root)
        if ref:
            git(["update-ref", MAIN_REF, "HEAD"], self.root)

    def load(self, base_ids=("M01",), cfg=None, **kw):
        return D.load_feature_mutations(self.root, list(base_ids), cfg=cfg, **kw)


class Case(unittest.TestCase):
    def setUp(self):
        self.trees = []

    def tearDown(self):
        for t in self.trees:
            t.close()

    def tree(self, **kw):
        t = Tree(**kw)
        self.trees.append(t)
        return t

    def fails(self, fn, *needles):
        """fn() 一定要丟 FeatureMutationError，而且訊息裡有每一個 needle（那一條的原因）。"""
        with self.assertRaises(D.FeatureMutationError) as cm:
            fn()
        msg = str(cm.exception)
        for n in needles:
            self.assertIn(n, msg)
        return msg


# ============================================================ 1. 格式（不用 git：沒有 .git 只驗格式）

class TestFormat(Case):
    def test_a_good_list_is_read_in_the_same_shape_as_mutations(self):
        t = self.tree()
        t.put("R1", [entry(1), entry(2, file="js/b.js", old="var c = 30;", new="var c = 10;")])
        t.put("R2", [entry(1, stage="R2", old=["var a = 10;", "var b = 20;"], new=["var a = 20;", "var b = 10;"],
                           tests=["scripts/test_x.py", "-k", "test_a", "-k", "test_b"])])
        out, info = t.load()
        self.assertEqual([m[0] for m in out], ["F-R1-01", "F-R1-02", "F-R2-01"])
        self.assertEqual(out[0], ("F-R1-01", "把 10 改成 20", "js/app.js", "var a = 10;", "var a = 20;", ["scripts/test_x.py", "-k", "test_a"]))
        self.assertEqual(out[2][3], ("var a = 10;", "var b = 20;"))                   # 成串的跟既有格式一樣是 tuple
        self.assertEqual(out[2][4], ("var a = 20;", "var b = 10;"))
        self.assertEqual(info["files"], ["R1.json", "R2.json"])
        self.assertIn("沒有比", info["main"])                                           # 這裡沒有 .git
        self.assertEqual(RM.check_anchors(t.root, out), [])                             # 執行器讀得懂

    def test_no_folder_means_no_feature_mutations(self):
        t = self.tree()
        self.assertEqual(t.load()[0], [])

    def bad(self, entries_or_bytes, *needles, **kw):
        t = self.tree()
        if isinstance(entries_or_bytes, bytes):
            t.write(FEATURE + "/R1.json", entries_or_bytes)
        else:
            t.put("R1", entries_or_bytes)
        return self.fails(lambda: t.load(**kw), *needles)

    def test_top_level_must_be_a_non_empty_list(self):
        self.bad({"id": "F-R1-01"}, "最外層要是一串")
        self.bad([], "最外層要是一串")

    def test_exactly_the_six_fields(self):
        e = entry()
        del e["tests"]
        self.bad([e], "六個欄位")
        self.bad([entry(extra="x")], "六個欄位")
        self.bad(["F-R1-01"], "六個欄位")

    def test_id_pattern_and_stage(self):
        for bad_id in (10, "F-R1-1", "F-R1-001", "X-R1-01", "F--01", "F-R1-ab"):
            self.bad([entry(id=bad_id)], "編號要寫成")
        self.bad([entry(id="F-R2-01")], "段名跟檔名")
        self.bad([entry(id="F-r1-01")], "段名跟檔名")                                   # 只差大小寫也不行

    def test_ids_are_unique(self):
        self.bad([entry(1), entry(1, desc="另一筆")], "編號 F-R1-01 重複")
        self.bad([entry(1)], "編號 F-R1-01 重複", base_ids=("M01", "F-R1-01"))         # 跟既有的重複

    def test_description(self):
        self.bad([entry(desc="  ")], "說明要是不空白的文字")
        self.bad([entry(desc=10)], "說明要是不空白的文字")

    def test_old_and_new_shapes(self):
        for old, new in ((["var a = 10;"], "var a = 20;"), (["var a = 10;", "var b = 20;"], ["var a = 20;"]), ([], []),
                         ([10], [20]), (10, 20)):
            self.bad([entry(old=old, new=new)], "原文與改成")

    def test_tests_must_be_a_list_of_text(self):
        self.bad([entry(tests="scripts/test_x.py")], "tests 要是一串文字")
        self.bad([entry(tests=[10])], "tests 要是一串文字")

    def test_strict_json(self):
        good = json.dumps([entry()], ensure_ascii=False).encode("utf-8")
        self.bad(b"\xef\xbb\xbf" + good, "不收 BOM")
        self.bad(good.replace("把 10 改成 20".encode("utf-8"), b"\xff\xfe 10"), "讀不懂")          # 不是 UTF-8
        self.bad(good.replace(b'"desc":', b'"desc": "x", "desc":'), "重複的鍵")
        self.bad(good.replace(b'"tests":', b'"x": NaN, "tests":'), "不收 NaN")
        self.bad(b"[{broken", "讀不懂")
        # Python 預設的 json.dump（ensure_ascii=True）把中文寫成 \uXXXX：原文掃描比不到，讀法不收（驗收審查第 1 輪）
        self.bad(json.dumps([entry()]).encode("ascii"), "不收 \\u 跳脫")
        self.bad(good.replace(b'"tests":', b'"desc2": "\\u0041", "tests":'), "不收 \\u 跳脫")       # 連 ASCII 字也不准用 \u 寫

    def test_short_escapes_and_control_characters_are_fine(self):
        """不收 \\u 只針對「可以直接寫的字」：引號、反斜線、換行這些一般的跳脫照收；控制字元（JSON 規定一定要跳脫）用 \\u 寫照收；
        字面上的反斜線後面接 u（寫成 \\\\u）不是跳脫。"""
        t = self.tree()
        e = entry(desc='把 "10" 改成 \\u20\t（假的）')
        t.write(FEATURE + "/R1.json", json.dumps([e], ensure_ascii=False).encode("utf-8").replace(b"\\t", b"\\u0009"))
        out, _info = t.load()
        self.assertEqual(out[0][1], e["desc"])

    def test_one_bad_entry_fails_the_whole_load(self):
        """讀不懂不跳過：一個好檔＋一個壞檔，不是只回好的那幾筆。"""
        t = self.tree()
        t.put("R1", [entry(1)])
        t.put("R2", [entry(1, stage="R2", id="F-R2-1")])
        self.fails(t.load, "R2.json 第 1 筆", "編號要寫成")
        t2 = self.tree()
        t2.put("R1", [entry(1), entry(2, desc="")])
        self.fails(t2.load, "R1.json 第 2 筆")

    def test_only_stage_json_files_in_the_folder(self):
        for name, data in (("x.py", b"print(10)\n"), ("README.md", b"# x\n"), ("R2.JSON", b"[]"), ("r 1.json", b"[]"), (".hidden.json", b"[]")):
            t = self.tree()
            t.put("R1", [entry()])
            t.write(FEATURE + "/" + name, data)
            self.fails(t.load, name, "只准放 <段>.json")
        t = self.tree()
        t.put("R1", [entry()])
        os.makedirs(t.path(FEATURE + "/sub"))
        self.fails(t.load, "sub", "只准放 <段>.json")

    def test_the_folder_must_be_a_folder(self):
        t = self.tree()
        t.write(FEATURE, b"[]")
        self.fails(t.load, "要是一個資料夾")

    def test_names_differing_only_in_case_fail(self):
        """Windows 放不下兩個只差大小寫的檔：直接判失敗（餵檔名；分支那一份與 main 上的清單共用這一支）。"""
        self.assertEqual(D.feature_name_problems(["R1.json", "R2.json"]), [])
        self.assertTrue(any("只差大小寫" in p for p in D.feature_name_problems(["R1.json", "r1.json"])))
        self.assertTrue(any("只差大小寫" in p for p in D.feature_name_problems(["Ab.json", "aB.json", "x.json"])))


# ============================================================ 2. 錨點檔與測試參數

ONE = {"tier1": {"paths": []}, "selfFiles": {"paths": []}, "verify": {"files": [], "protected": []},
       "receive": {"neverPaths": [], "neverNames": []}}


def only(section, key, values):
    cfg = json.loads(json.dumps(ONE))
    cfg[section][key] = values
    return cfg


class TestAnchorFiles(Case):
    def anchor(self, rel, *needles, **kw):
        t = self.tree()
        t.put("R1", [entry(file=rel)])
        return self.fails(lambda: t.load(**kw), *needles)

    def test_protected_files_with_the_real_config(self):
        for rel, why in (("data/assets.json", "第一層"), ("scripts/net_policy.py", "第一層"), ("scripts/verify_ci.py", "第一層"),
                         ("docs/AUTOPILOT.md", "自動駕駛自己的檔"), ("scripts/test_autopilot_guard.py", "自動駕駛自己的檔"),
                         (".mcp.json", "一律不收的檔"), (".autopilot/runs/X1/a.txt", "一律不收的檔"),
                         ("js/CLAUDE.md", "檔名是接收模式一律不收的")):
            self.anchor(rel, why, rel)

    def test_the_list_itself_is_not_an_anchor(self):
        """清單裡的另一個檔真的在（而且自己是好的清單），擋下它的只有「清單自己」這一條。"""
        t = self.tree()
        t.put("R2", [entry(1, stage="R2")])
        t.put("R1", [entry(file="scripts/mutations_feature/R2.json", old='"desc"', new='"desc_"')])
        self.fails(t.load, "清單自己")

    def test_data_files_are_not_anchors(self):
        """data/ 的檔真的在、測試參數也對，擋下它的只有「排程會改它」這一條（原因字樣不用路徑裡就有的 data/，免得別的原因替它過關）。"""
        t = self.tree()
        t.write("data/history/x.json", '{"c": 10}\n')
        t.put("R1", [entry(file="data/history/x.json", old='"c": 10', new='"c": 20')])
        self.fails(t.load, "排程會改它")

    def test_each_list_is_read_from_the_config(self):
        """每一類用「只有那一類」的設定檔各測一次：檔案在、測試參數對，擋下它的只有那一類（拿掉那一類的檢查就會照收）。"""
        for cfg, why in ((only("tier1", "paths", ["x/f.py"]), "第一層"), (only("selfFiles", "paths", ["x/f.py"]), "自動駕駛自己的檔"),
                         (only("verify", "files", ["x/f.py"]), "驗收機的檔"), (only("verify", "protected", ["x/**"]), "驗收機保護的範圍"),
                         (only("receive", "neverPaths", ["x/**"]), "一律不收的檔"), (only("receive", "neverNames", ["F.PY"]), "檔名是接收模式一律不收的")):
            t = self.tree()
            t.write("x/f.py", "a = 10\n")
            t.put("R1", [entry(file="x/f.py", old="a = 10", new="a = 20")])
            self.fails(lambda: t.load(cfg=cfg), why)
            self.assertEqual(len(t.load(cfg=ONE)[0]), 1)                                # 對照：沒有那一類就收

    def test_missing_anchor_file(self):
        self.anchor("js/none.js", "錨點檔不存在", "js/none.js")

    def test_path_spellings(self):
        t = self.tree()
        with io.open(os.path.join(t.tmp, "outside.js"), "w", encoding="utf-8") as fh:  # 「../outside.js」真的在：擋它的只有寫法
            fh.write("var a = 10;\n")
        t.put("R1", [entry(file="../outside.js")])
        self.fails(t.load, "空的、點")
        for rel, why in (("/js/app.js", "正斜線"), ("js\\app.js", "正斜線"), ("js/app.js:x", "正斜線"), ("js//app.js", "空的、點"),
                         ("js/app.js.", "空的、點"), (".git/config", ".git 開頭"), ("JS~1/app.js", "短檔名"), (10, "正斜線")):
            self.anchor(rel, why)

    def test_unreadable_config_fails(self):
        t = self.tree()
        t.put("R1", [entry()])
        t.remove(".claude/autopilot/config.json")
        self.fails(t.load, "讀不到保護清單")
        t.write(".claude/autopilot/config.json", '{"tier1": {}}')
        self.fails(t.load, "讀不到保護清單")

    def test_the_same_paths_the_package_check_refuses(self):
        """原則：錨點檔只能是接收模式的包改得到的檔。驗包第 6 條（iw_receive.path_problem）擋的，這裡一定擋。"""
        samples = (".Claude/Hooks/iw_guard.py", ".CLAUDE/settings.json", "Docs/AutoPilot.md", ".autopilot/runs/R1/status.json", "js/app.js.",
                   "js/app.js ", "js/../.claude/x", "CLAUDE~1/x.py", "js/x:stream", "js\\app.js", "/js/app.js", ".git/config", ".GIT/hooks/x",
                   "js/sub/Claude.MD", "x/agents.md", "AGENTS.md", "scripts/mutations/autopilot_mutations.py", "scripts/verify_ci.py",
                   ".github/workflows/verify.yml", "scripts/test_autopilot_x.py", ".gitattributes", "data/schedule.json", "data/assets.json",
                   "js/app.js", "docs/ANALYSIS.md", "analysis.html", "scripts/analyze.py", "README.md", "js/settings.js")
        for p in samples:
            if RC.path_problem(p, CFG) is not None:
                self.assertIsNotNone(D.feature_anchor_problem(p, CFG), p)
        for p in ("js/app.js", "docs/ANALYSIS.md", "analysis.html", "scripts/analyze.py", "js/settings.js"):
            self.assertIsNone(D.feature_anchor_problem(p, CFG), p)
            self.assertIsNone(RC.path_problem(p, CFG), p)


class TestTestArgs(Case):
    def args(self, tests, *needles):
        t = self.tree()
        t.put("R1", [entry(tests=tests)])
        return self.fails(t.load, *needles)

    def test_only_test_files_and_k_names(self):
        for tests in (["-p", "x"], ["--failfast", "scripts/test_x.py"], ["/abs/scripts/test_x.py"], ["scripts/sub/test_x.py"],
                      ["scripts/test_x.py", "--locals"], ["scripts/x.py"], ["tests/test_x.py"]):
            self.args(tests, "只准 scripts/test_*.py")

    def test_k_must_be_followed_by_a_name(self):
        self.args(["scripts/test_x.py", "-k"], "-k 後面")
        self.args(["scripts/test_x.py", "-k", "a*b"], "-k 後面")
        self.args(["scripts/test_x.py", "-k", "-k"], "-k 後面")

    def test_the_test_file_must_exist(self):
        self.args(["scripts/test_y.py"], "測試檔不存在")


# ============================================================ 3. 只准新增（真的 git）

class TestOnlyAdd(Case):
    def setUp(self):
        Case.setUp(self)
        self.t = self.tree().init()
        self.e1, self.e2 = entry(1), entry(2, file="js/b.js", old="var c = 30;", new="var c = 10;")
        self.t.put("R1", [self.e1, self.e2])
        self.t.land()

    def test_unchanged_is_fine_and_says_it_compared(self):
        out, info = self.t.load()
        self.assertEqual(len(out), 2)
        self.assertIn("跟 main 比過", info["main"])
        self.assertIn(MAIN_REF, info["main"])

    def test_deleting_an_entry_a_file_or_the_folder_fails(self):
        self.t.put("R1", [self.e1])
        self.fails(self.t.load, "F-R1-02 在這裡不見了")
        self.t.remove(FEATURE + "/R1.json")
        self.t.put("R9", [entry(1, stage="R9")])
        self.fails(self.t.load, "F-R1-01 在這裡不見了", "F-R1-02 在這裡不見了")
        self.t.remove(FEATURE)
        self.fails(self.t.load, "F-R1-01 在這裡不見了", "F-R1-02 在這裡不見了")

    def test_changing_any_field_fails(self):
        for k, v in (("desc", "把 10 改成 30"), ("file", "js/b.js"), ("old", "var b = 20;"), ("new", "var a = 30;"),
                     ("tests", ["scripts/test_x.py", "-k", "test_b"])):
            e = dict(self.e1, **{k: v})
            if k == "file":
                e["old"], e["new"] = "var c = 30;", "var c = 20;"
            self.t.put("R1", [e, self.e2])
            self.fails(self.t.load, "F-R1-01 被改了")

    def test_reordering_reformatting_and_adding_are_fine(self):
        self.t.put("R1", [self.e2, self.e1, entry(3)], indent=None)
        self.t.put("R2", [entry(1, stage="R2")])
        out, _info = self.t.load()
        self.assertEqual(sorted(m[0] for m in out), ["F-R1-01", "F-R1-02", "F-R1-03", "F-R2-01"])

    def test_no_folder_on_main_yet_is_fine(self):
        t = self.tree().init()
        t.land()                                                                        # main 上沒有清單（MUT1 合併之前）
        t.put("R1", [entry()])
        self.assertIn("main 上 0 筆", t.load()[1]["main"])

    def test_an_exception_is_bound_to_the_old_content_on_main(self):
        new1 = dict(self.e1, desc="把 10 改成 30")
        ok = {"F-R1-01": {"main_sha256": D.feature_entry_sha256(self.e1), "why": "測試"}}
        self.t.put("R1", [new1, self.e2])
        self.assertEqual(len(self.t.load(allowed=ok)[0]), 2)                             # 改：雜湊對得上
        self.t.put("R1", [self.e2])
        self.assertEqual(len(self.t.load(allowed=ok)[0]), 1)                             # 拿掉也算
        wrong = {"F-R1-01": {"main_sha256": "0" * 64, "why": "測試"}}
        self.t.put("R1", [new1, self.e2])
        self.fails(lambda: self.t.load(allowed=wrong), "F-R1-01 被改了")
        self.fails(lambda: self.t.load(allowed={"F-R1-01": "測試"}), "F-R1-01 被改了")       # 沒有雜湊＝不算
        self.t.put("R1", [self.e1, dict(self.e2, desc="改了")])
        self.fails(lambda: self.t.load(allowed=ok), "F-R1-02 被改了")                    # 不在清單的編號照樣失敗
        self.t.put("R1", [new1, self.e2])                                               # 那次修改合併了：main 換成新內容
        self.t.land()
        self.t.put("R1", [dict(new1, desc="又改了"), self.e2])
        self.fails(lambda: self.t.load(allowed=ok), "F-R1-01 被改了")                    # 例外自動失效

    def test_main_is_read_by_its_full_name(self):
        """同一個倉庫多一個叫 origin/main 的標籤（指到沒有清單的舊 commit）：照樣比 refs/remotes/origin/main。"""
        t = self.tree().init()
        t.land(ref=False)
        git(["tag", "origin/main"], t.root)
        t.put("R1", [self.e1, self.e2])
        t.land()
        t.put("R1", [self.e1])
        self.fails(t.load, "F-R1-02 在這裡不見了")
        self.assertEqual(D.FEATURE_MAIN_REF, MAIN_REF)

    def test_unreadable_main_fails(self):
        t = self.tree().init()
        t.put("R1", [self.e1])
        t.land(ref=False)                                                               # 有 .git、沒有那個記號
        self.fails(t.load, "讀不到 main")
        t2 = self.tree().init()
        t2.write(FEATURE + "/R1.json", b"[{broken")                                     # main 上的清單讀不懂
        t2.land()
        t2.put("R1", [self.e1])
        self.fails(t2.load, "main 上的 scripts/mutations_feature/R1.json 讀不懂")

    def test_main_with_something_else_in_the_folder_fails(self):
        t = self.tree().init()
        t.put("R1", [self.e1])
        t.write(FEATURE + "/notes.txt", b"x\n")
        t.land()
        t.remove(FEATURE + "/notes.txt")
        self.fails(t.load, "不是 <段>.json 的東西（notes.txt）")
        t2 = self.tree().init()
        t2.put("R1", [self.e1])
        t2.land()
        blob = git(["hash-object", "-w", t2.path("js/app.js")], t2.root)
        git(["update-index", "--add", "--cacheinfo", "120000,%s,%s/R2.json" % (blob, FEATURE)], t2.root)   # main 上一個捷徑
        git(["commit", "-q", "-m", "link"], t2.root)
        git(["update-ref", MAIN_REF, "HEAD"], t2.root)
        self.fails(t2.load, "不是 <段>.json 的東西（R2.json）")

    def test_main_with_names_differing_only_in_case_fails(self):
        t = self.tree().init()
        t.put("R1", [self.e1])
        t.land()
        blob = git(["hash-object", "-w", t.path(FEATURE + "/R1.json")], t.root)
        git(["update-index", "--add", "--cacheinfo", "100644,%s,%s/r1.json" % (blob, FEATURE)], t.root)    # Windows 上做不出這個檔，只放進 git
        git(["commit", "-q", "-m", "case"], t.root)
        git(["update-ref", MAIN_REF, "HEAD"], t.root)
        self.fails(t.load, "只差大小寫")


# ============================================================ 4. 什麼時候比 main

class TestWhereItCompares(Case):
    def test_a_copy_without_git_only_checks_the_format(self):
        t = self.tree()
        t.put("R1", [entry()])
        out, info = t.load()
        self.assertEqual(len(out), 1)
        self.assertIn("沒有比", info["main"])
        t.put("R1", [entry(id="F-R1-1")])
        self.fails(t.load, "編號要寫成")

    def test_a_copy_inside_another_repository_does_not_read_the_outer_one(self):
        """本機的突變副本放在主目錄底下：往上層找會找到主目錄。外層倉庫的 main 有兩筆、副本只有一筆 → 照樣只驗格式。"""
        outer = self.tree(sub="outer").init()
        outer.put("R1", [entry(1), entry(2)])
        outer.land()
        copy = Tree(sub="outer/copy", tmp=outer.tmp)
        copy.put("R1", [entry(1)])
        out, info = copy.load()
        self.assertEqual([m[0] for m in out], ["F-R1-01"])
        self.assertIn("沒有比", info["main"])

    def test_a_worktree_counts_as_a_repository_root(self):
        t = self.tree().init()
        t.put("R1", [entry(1), entry(2)])
        t.land()
        wt = os.path.join(t.tmp, "wt")
        git(["worktree", "add", "-q", "--detach", wt], t.root)
        self.assertTrue(os.path.isfile(os.path.join(wt, ".git")))                       # worktree 的 .git 是檔
        w = Tree(sub="wt", tmp=t.tmp)
        w.put("R1", [entry(1)])
        self.fails(w.load, "F-R1-02 在這裡不見了")

    def test_git_environment_variables_do_not_redirect_the_read(self):
        """設 GIT_DIR 指到另一個倉庫（那邊 main 上有兩筆、這邊只有一筆）：讀的照樣是自己的。"""
        a = self.tree().init()
        a.put("R1", [entry(1)])
        a.land()
        b = self.tree().init()
        b.put("R1", [entry(1), entry(2)])
        b.land()
        with setenv(GIT_DIR=os.path.join(b.root, ".git"), GIT_WORK_TREE=b.root):
            out, info = a.load()
        self.assertEqual([m[0] for m in out], ["F-R1-01"])
        self.assertIn("main 上 1 筆", info["main"])


# ============================================================ 5. main 那一份（裁決 04 第 1 件：乙）

class TestMainCopy(Case):
    """驗收機「跟 main 比」把 main 上的定義檔寫到結果資料夾（倉庫外）再載入，那時目前資料夾是 checkout。這裡照做：
    把真的定義檔複製到 <暫存>/a/b/main_autopilot_mutations.py，目前資料夾換成要測的地方再載入。上兩層（<暫存>）故意放一個
    壞的清單資料夾——main 那一份如果照分支那一份嚴格地讀、或去讀這個檔附近而不是目前資料夾，就會出事。"""

    def main_copy(self, where):
        tmp = tempfile.mkdtemp(prefix="iw-mut1-main-")
        self.addCleanup(shutil.rmtree, tmp, True)
        d = os.path.join(tmp, "a", "b")
        os.makedirs(d)
        dst = os.path.join(d, "main_autopilot_mutations.py")
        shutil.copyfile(DEFS_PATH, dst)
        os.makedirs(os.path.join(tmp, *FEATURE.split("/")))
        with io.open(os.path.join(tmp, *(FEATURE.split("/") + ["x.py"])), "w", encoding="utf-8") as fh:
            fh.write("print(10)\n")
        with chdir(where):
            return load_defs(dst)

    def repo_with_main(self):
        t = self.tree().init()
        t.put("R1", [entry(1), entry(2, old=["var a = 10;", "var b = 20;"], new=["var a = 20;", "var b = 10;"])])
        t.land()
        return t

    def test_it_reads_the_list_on_main_from_the_current_folder(self):
        t = self.repo_with_main()
        mod = self.main_copy(t.root)
        self.assertEqual(mod.FEATURE_MUTATIONS, t.load()[0])                            # 跟分支那一份讀出來的一模一樣（六欄、tuple）
        self.assertIn("從目前資料夾讀", mod.FEATURE_INFO["main"])

    def test_without_git_at_the_current_folder_it_does_not_look_upward(self):
        t = self.repo_with_main()
        sub = t.path("js")                                                              # 倉庫裡面、但根沒有 .git 的資料夾
        mod = self.main_copy(sub)
        self.assertEqual(mod.FEATURE_MUTATIONS, [])
        self.assertIn("沒有 .git", mod.FEATURE_INFO["main"])
        plain = tempfile.mkdtemp(prefix="iw-mut1-plain-")
        self.addCleanup(shutil.rmtree, plain, True)
        self.assertEqual(self.main_copy(plain).FEATURE_MUTATIONS, [])

    def test_never_raises_whatever_goes_wrong(self):
        t = self.repo_with_main()
        mod = self.main_copy(t.root)

        def boom(_root, _args):
            raise RuntimeError("沒列舉的例外")
        mod._feature_git = boom
        self.assertEqual(mod.feature_main_mutations(t.root)[0], [])
        self.assertIn("RuntimeError", mod.feature_main_mutations(t.root)[1]["main"])

    def pair(self, t, *needles, **env):
        """同一個狀態：main 那一份回空的（不丟錯），分支那一份丟錯——兩邊不可以同時安靜（裁決 04 第 1 件條件 1）。"""
        with setenv(**env):
            mod = self.main_copy(t.root)
            self.assertEqual(mod.FEATURE_MUTATIONS, [])
            self.assertIn("當沒有", mod.FEATURE_INFO["main"])
            self.fails(t.load, *needles)

    def test_pair_when_main_is_missing(self):
        t = self.tree().init()
        t.put("R1", [entry()])
        t.land(ref=False)
        self.pair(t, "讀不到 main")

    def test_pair_when_git_cannot_run(self):
        t = self.repo_with_main()
        self.pair(t, "讀不到 main", PATH="")

    def test_pair_when_the_list_on_main_is_unreadable(self):
        t = self.tree().init()
        t.write(FEATURE + "/R1.json", b"[{broken")
        t.land()
        t.put("R1", [entry()])
        self.pair(t, "讀不懂")

    def test_the_real_repository(self):
        """真倉庫的對照（條件 3）：目前資料夾是真的倉庫根時，讀到的編號要等於這裡自己從 main 上解析出來的；
        合併前 main 上沒有資料夾＝空的；突變的副本沒有 .git＝空的（不往上找）。"""
        expected = []
        if os.path.exists(os.path.join(ROOT, ".git")):
            listing = git(["ls-tree", "-z", "--full-tree", "--name-only", MAIN_REF, "--", FEATURE + "/"], ROOT, check=False)
            for path in [p for p in listing.split("\0") if p]:
                expected += [e["id"] for e in json.loads(git(["show", "%s:%s" % (MAIN_REF, path)], ROOT))]
        mod = self.main_copy(ROOT)
        self.assertEqual([m[0] for m in mod.FEATURE_MUTATIONS], expected)

    def test_the_compare_step_runs_in_the_checkout(self):
        """main 那一份靠「跟 main 比」那一步的目前資料夾＝checkout：流程檔整個沒有 working-directory、沒有 defaults（條件 4）。"""
        text = read(".github/workflows/verify.yml")
        self.assertIn('verify_ci.py" compare', text)
        self.assertNotIn("working-directory", text)
        self.assertNotRegex(text, r"(?m)^\s*defaults\s*:")

    def test_verify_ci_compare_counts_feature_mutations_on_both_sides(self):
        """端到端：在暫存倉庫上實跑 verify_ci.py compare（沒有封鎖紀錄、目前資料夾是那個倉庫）。main 上的定義檔就是這一份、
        main 上有一筆功能類，分支再加一筆：main 那一欄多 1、分支那一欄多 2、被刪改的是空的；分支改 main 上那一筆就整個丟錯。"""
        t = self.tree().init()
        os.makedirs(t.path("scripts/mutations"))
        shutil.copyfile(DEFS_PATH, t.path("scripts/mutations/autopilot_mutations.py"))
        shutil.copyfile(os.path.join(HERE, "mutations", "run_mutations.py"), t.path("scripts/mutations/run_mutations.py"))
        t.put("R1", [entry(1)])
        t.land()
        git(["checkout", "-q", "-b", "feat/stopR1"], t.root)
        t.put("R1", [entry(1), entry(2)])
        t.land(ref=False)
        nbase = len([m for m in D.MUTATIONS if not m[0].startswith("F-")])
        out = os.path.join(t.tmp, "out")
        with chdir(t.root), contextlib.redirect_stdout(io.StringIO()):
            rc = V.main(["compare", "--repo", t.root, "--out", out, "--main-ref", MAIN_REF])
        self.assertEqual(rc, 0)
        with io.open(os.path.join(out, "compare.json"), encoding="utf-8") as fh:
            cmp_ = json.load(fh)
        self.assertEqual((cmp_["mutations_main"], cmp_["mutations_total"]), (nbase + 1, nbase + 2))
        self.assertEqual((cmp_["mutations_removed"], cmp_["mutations_modified"]), ([], []))
        t.put("R1", [entry(1, desc="改了"), entry(2)])
        with chdir(t.root), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(Exception) as cm:
                V.main(["compare", "--repo", t.root, "--out", out, "--main-ref", MAIN_REF])
        self.assertIn("F-R1-01 被改了", str(cm.exception))


# ============================================================ 6. 常數釘住

class TestPinnedToTheOtherCopies(unittest.TestCase):
    def test_main_ref_is_the_verifier_one(self):
        self.assertEqual(D.FEATURE_MAIN_REF, V.MAIN_REF)

    def test_stage_names_follow_the_hook(self):
        for s in ("MUT1", "P3-fix2", "A1.5", "a_b", "x" * 32, "x" * 33, "-x", ".x", "_x", "", "x y", "中", "A/B", "A2b"):
            self.assertEqual(bool(D.FEATURE_STAGE_RE.match(s)), C.stage_ok(s), s)

    def test_git_environment_drop_list_covers_the_hook_one(self):
        self.assertTrue(set(C.SAFE_GIT_ENV_DROP) <= set(D._FEATURE_GIT_ENV_DROP))

    def test_glob_matches_like_the_hook_and_the_verifier(self):
        for rel, pats in (("scripts/mutations/x.py", ["scripts/mutations/**"]), ("scripts/mutations_feature/x.json", ["scripts/mutations/**"]),
                          ("Scripts/Mutations/x.py", ["scripts/mutations/**"]), ("scripts/test_autopilot_x.py", ["scripts/test_autopilot_*.py"]),
                          ("AGENTS.md", ["AGENTS.md"]), ("js/agents.md", ["AGENTS.md"]), (".github", [".github/**"]),
                          ("data/x.json", ["data/**"]), ("datax/y.json", ["data/**"])):
            self.assertEqual(D._feature_glob(rel, pats), C.glob_match(rel.lower(), pats), rel)
            self.assertEqual(D._feature_glob(rel, pats), V.glob_match(rel, pats), rel)


# ============================================================ 7. 倉庫裡的真清單：真的讀到、真的比過、有掃

class TestTheRealListIsReadAndScanned(unittest.TestCase):
    def names(self):
        d = os.path.join(ROOT, *FEATURE.split("/"))
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def test_the_real_definitions_load(self):
        """倉庫裡的定義檔（含功能類突變的清單）載入得了；載不了就把原因寫出來（例如清單用了 \\u 跳脫、改了 main 上已有的一筆）。"""
        self.assertIsNone(D_LOAD_ERROR, "定義檔載入失敗：%s" % D_LOAD_ERROR)

    def test_every_entry_in_the_folder_is_loaded_at_the_end(self):
        ids = []
        for n in self.names():
            ids += [e["id"] for e in json.loads(read(FEATURE + "/" + n))]
        self.assertIn("F-MUT1-01", ids)
        self.assertIn("F-MUT1-02", ids)
        defs, _baselines = RM.load_defs(RM.DEFAULT_DEFS)
        self.assertEqual([m[0] for m in defs if m[0].startswith("F-")], ids)
        self.assertEqual([m[0] for m in defs[-len(ids):]], ids)                         # 接在最後面
        self.assertEqual([m[0] for m in D.FEATURE_MUTATIONS], ids)

    def test_with_a_git_root_the_list_was_compared_with_main(self):
        """倉庫根有 .git（驗收機的 checkout、本機的 worktree）：一定比過、比的是全名。沒有（突變的副本）：只驗格式。"""
        if os.path.exists(os.path.join(ROOT, ".git")):
            self.assertIn("跟 main 比過", D.FEATURE_INFO["main"])
            self.assertIn(MAIN_REF, D.FEATURE_INFO["main"])
        else:
            self.assertIn("沒有比", D.FEATURE_INFO["main"])
        self.assertEqual(D.FEATURE_CHANGE_ALLOWED, {})

    def test_the_public_scans_cover_the_folder(self):
        covered = set(TAC.autopilot_files())
        self.assertTrue(self.names())
        for n in self.names():
            self.assertIn(FEATURE + "/" + n, covered)

    def test_no_banned_words_or_private_patterns_raw_or_parsed(self):
        """擋字串與個人資料樣式：原文掃一次，解析後的所有字串再掃一次（雲端的 json.dump 預設把中文寫成 \\uXXXX，原文看不到）。不開豁免。"""
        def strings(o):
            if isinstance(o, str):
                return [o]
            if isinstance(o, dict):
                return [s for k, v in o.items() for s in [k] + strings(v)]
            if isinstance(o, list):
                return [s for v in o for s in strings(v)]
            return []
        for n in self.names():
            raw = read(FEATURE + "/" + n)
            for text in (raw, "\n".join(strings(json.loads(raw)))):
                self.assertEqual(G.judgement_hits(text), [], n)
                self.assertEqual(G.privacy_hits(text) + G.profile_key_hits(text) + G.fxplan_key_hits(text), [], n)
        self.assertTrue(G.judgement_hits(json.loads('"\\u%04x\\u%04x"' % tuple(ord(c) for c in G.JUDGEMENT_WORDS[0]))))   # 解析後真的看得到


# ============================================================ 8. 文件

class TestDocsSayIt(unittest.TestCase):
    def test_agents_md_rule_5(self):
        rule5 = [l for l in read("AGENTS.md").split("\n") if l.startswith("5. **測試數與突變數**")]
        self.assertEqual(len(rule5), 1)
        self.assertIn("`scripts/mutations_feature/` 的突變同樣不得減少或被改，Codex 看到刪改標 P1。", rule5[0])

    def test_the_guides_say_where_feature_mutations_go(self):
        for rel in ("docs/AUTOPILOT.md", ".claude/skills/iw-autopilot/receive-steps.md", ".claude/skills/iw-autopilot/SKILL.md", "README.md"):
            self.assertIn("scripts/mutations_feature/<段>.json", read(rel), rel)
        guide = read("docs/AUTOPILOT.md")
        self.assertNotIn("先放 `scripts/mutations_pending/`", guide)
        for must in ("`scripts/mutations_pending/` 已停用", "只准新增", "main_sha256", "feature_entry_sha256", "data/", "照抄",
                     "兩邊都含功能類突變", "只算 `scripts/mutations/`", "跟規格 2.2 的字面不同，經 Cowork 裁決 04 同意", "現在是 P3-fix2",
                     "ensure_ascii=False", "不要重排"):
            self.assertIn(must, guide, must)
        examples = re.findall(r"F-[A-Za-z0-9._-]+-\d+", guide)
        self.assertTrue(examples)
        for x in examples:
            self.assertTrue(D.FEATURE_ID_RE.match(x), x)


if __name__ == "__main__":
    unittest.main()
