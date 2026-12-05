# -*- coding: utf-8 -*-
"""
autopilot_mutations.py — 自動駕駛保護的突變對照清單（定義；執行器在同資料夾的 run_mutations.py）。

每一筆：(編號, 白話說明, 檔案, 原文, 改成, [unittest 的參數…])。原文必須在那個檔裡剛好出現一次（錨點）；
原文／改成可以各給一串（同一個檔改幾處）。清單只能增加：拿掉一筆或改掉一筆，驗收機會列出來，數量變少就是紅。

來源：P1 的 M01～M108（2026-10-01～02）、P1-1 的 N01～N38（2026-10-03），原本放在本機的 .autopilot/runs/ 裡；
停點 P2 搬進倉庫並加上 Q 系列（驗收機、外部審查、關卡、免外部審查、retries）。

停點 MUT1 起，功能類突變另外寫成純資料放在 scripts/mutations_feature/<段>.json（接收模式的包與自動駕駛都寫得到那裡），
這個檔的最後面在載入時把它們讀進來、接在 MUTATIONS 後面；讀法嚴格，main 上已有的只准新增、不准改刪（見檔尾）。
"""

GUARD = ["scripts/test_autopilot_guard.py"]
SHELL = ["scripts/test_autopilot_shell.py"]
CONFIG = ["scripts/test_autopilot_config.py"]
PREPUSH = ["scripts/test_autopilot_prepush.py"]
FLOW = ["scripts/test_autopilot_flow.py"]
VERIFY = ["scripts/test_verify_ci.py"]

H = ".claude/hooks/"
# 流程檔第一個 job「取 main 上的驗收程式」那一步、到最後一行之前的原文（前面帶著只在第一個 job 出現的那句註解，所以錨點剛好一次）
_BOOT_STEP = ("三個 job 的這一步都一樣。\n      - name: 取 main 上的驗收程式\n        id: verifier\n        run: |\n          set -o pipefail\n"
              "          boot=\"$RUNNER_TEMP/bootstrap/verify_ci.py\"\n          mkdir -p \"$RUNNER_TEMP/bootstrap\"\n"
              "          git show refs/remotes/origin/main:scripts/verify_ci.py > \"$boot\" 2>/dev/null || cp scripts/verify_ci.py \"$boot\"\n")

M = [
    # ---- P1 覆述 7.3 列的 20 種
    ("M01", "拿掉 git -C 的處理（-C 指到別的資料夾就看不到）", H + "iw_guard.py",
     "        if a == \"-C\" and i + 1 < len(argv):\n            dirs.append(argv[i + 1])\n            i += 2",
     "        if a == \"-C\" and i + 1 < len(argv):\n            i += 2", GUARD),
    ("M02", "拿掉 PowerShell 工具的檢查", H + "iw_guard.py",
     "    elif tool == \"PowerShell\":\n        if auto:", "    elif tool == \"PowerShell-off\":\n        if auto:", GUARD),
    ("M03", "路徑不正規化（反斜線的寫法就漏掉）", H + "iw_common.py",
     "    p = p.replace(\"\\\\\", \"/\")\n    p = _PS_PROVIDER.sub(\"\", p)", "    p = _PS_PROVIDER.sub(\"\", p)", GUARD),
    ("M04", "放行詞從「整則完全相符」改成「有提到就算」", H + "iw_state.py",
     "    m = re.match(r\"^放行\\s+(\\S+)$\", t)\n    if m and m.group(1) != \"模型\":",
     "    m = re.search(r\"放行\\s+(\\S+)\", t)\n    if m and m.group(1) != \"模型\":", FLOW + ["-k", "TestCommandWords"]),
    ("M05", "通行證不核對階段", H + "iw_state.py",
     "    if cred.get(\"stage\") != st.get(\"stage\"):\n        return \"通行證是別的階段的\"", "    if False:\n        return \"通行證是別的階段的\"", GUARD + PREPUSH + FLOW),
    ("M06", "第一道：通行證不核對要合併的是哪個 commit", H + "iw_guard.py",
     "            if not cand or target != cand:", "            if False:", GUARD),
    ("M07", "通行證可以重複用（合併那一次用過還能再用）", H + "iw_state.py",
     "        if cred.get(\"merge\"):\n            return \"這張通行證的合併已經用過了\"", "        if False:\n            return \"\"", GUARD + PREPUSH),
    ("M08", "通行證不過期", H + "iw_state.py",
     "    if exp is None or now > exp:", "    if False:", GUARD + PREPUSH),
    ("M09", "第二道：不檢查合併的第二個 parent 是不是放行的那個 commit", H + "iw_prepush.py",
     "        if ps is None or len(ps) != 2 or ps[0] != rsha or ps[1] != cand:", "        if ps is None or len(ps) != 2 or ps[0] != rsha:", PREPUSH),
    ("M10", "第二道：黃金排程的例外從「只動那五個檔」放寬成「有動到那五個檔」", H + "iw_prepush.py",
     "        if allowed is not None and not set(files) <= allowed:", "        if allowed is not None and not (set(files) & allowed):", PREPUSH),
    ("M11", "守門程式當掉時變成放行", H + "iw_hook.py",
     "            sys.stderr.buffer.flush()\n        except Exception:                                           # noqa: B902\n            pass\n        return 2 if closed else 0",
     "            sys.stderr.buffer.flush()\n        except Exception:                                           # noqa: B902\n            pass\n        return 0",
     FLOW + ["-k", "TestHookEntry"]),
    ("M12", "設定檔的 hook 指令少了「|| exit 2」（找不到 Python 或腳本時變成放行）", ".claude/settings.json",
     " pretool; fi || exit 2\"", " pretool; fi\"", CONFIG + FLOW + ["-k", "fail", "-k", "Wiring"]),
    ("M13", "模型檢查拿掉（中途被換成別的模型也不擋）", H + "iw_guard.py",
     "        if model is not None and model not in approved_models:\n            ctx.effects.append((\"model_violation\", model))",
     "        if False:\n            ctx.effects.append((\"model_violation\", model))", GUARD + FLOW),
    ("M14", "把設定裡的模型改掉", ".claude/settings.json",
     "\"model\": \"claude-opus-5-5\"", "\"model\": \"claude-sonnet-5-5\"", CONFIG),
    ("M15", "審查代理改成 inherit", ".claude/agents/iw-reviewer.md",
     "model: claude-fable-5-2", "model: inherit", CONFIG),
    ("M16", "審查代理多給它改檔的工具", ".claude/agents/iw-reviewer.md",
     "tools: Read, Grep, Glob", "tools: Read, Grep, Glob, Edit", CONFIG),
    ("M17", "Stop 後援不寄信", H + "iw_events.py",
     "        N.fallback(env.main_root, env.sd, env.cfg, text, runner=env.runner, min_gap_key=\"stop\")", "        pass", FLOW),
    ("M18", "「可以合併」的信不檢查審查紀錄", H + "iw_notify.py",
     "        if not ok_review:\n            return fail(\"沒有審查代理對這個 commit", "        if False:\n            return fail(\"沒有審查代理對這個 commit", FLOW),
    ("M19", "時間上限不檢查", H + "iw_guard.py",
     "    if t0 is not None and (ctx.now - t0).total_seconds() > 3600.0 * float(cfg.get(\"maxHours\", 8)):", "    if False:", GUARD + FLOW),
    ("M20", "清單以外的程式放行", H + "iw_guard.py",
     "    if p not in allow[\"allow\"]:\n        raise Block(\"程式「%s」不在自動駕駛的清單裡", "    if False:\n        raise Block(\"程式「%s」不在自動駕駛的清單裡", GUARD),
    # ---- P1 第二輪補的保護
    ("M21", "不認得的 git 子指令放行（git send-pack 就是這樣漏掉的）", H + "iw_guard.py",
     "    if sub not in KNOWN_GIT:\n        raise Block(\"git %s 不在認得的子指令裡", "    if False:\n        raise Block(\"git %s 不在認得的子指令裡", GUARD),
    ("M22", "不經過推送前檢查的 git 指令（send-pack 這一類）不擋", H + "iw_guard.py",
     "    if sub in GIT_NEVER:", "    if False:", GUARD),
    ("M23", "開頭看不出是什麼程式（變數、大括號、萬用字元）也放行", H + "iw_guard.py",
     "        if head.opaque and not (shell == \"powershell\" and not getattr(c, \"call\", False)):", "        if False:", GUARD),
    ("M24", "看不懂的指令變回放行", H + "iw_guard.py",
     "        raise Block(\"看不懂這段指令的寫法（%s）。請改成簡單的寫法，或把邏輯寫成 Python 腳本。\" % e, 8 if auto else None)\n    if parsed.complex",
     "        return\n    if parsed.complex", GUARD),
    ("M25", "IFS 不擋", H + "iw_guard.py",
     "    if re.search(r\"\\bIFS\\b\", _IFS_OK.sub(\"\", raw)):", "    if False:", GUARD),
    ("M26", "路徑每一段結尾的點與空白不拿掉（.claude. 就漏掉）", H + "iw_common.py",
     "            comp = comp.rstrip(\". \")                              # Windows 會把結尾的點與空白拿掉", "            comp = comp", GUARD),
    ("M27", "另一個資料流（檔名::$DATA）不處理", H + "iw_common.py",
     "                comp = comp.split(\":\", 1)[0]                      # 另一個資料流：檔案本身還是冒號前面那一個", "                comp = comp", GUARD),
    ("M28", "「包住保護檔的資料夾」不擋（rm -rf .claude）", H + "iw_guard.py",
     "            if covers_protected(piece, cwd, ctx) and p not in (\"mkdir\", \"md\"):", "            if False:", GUARD),
    ("M29", "萬用字元不看範圍（rm .cl*/hooks）", H + "iw_guard.py",
     "            if w.glob:\n                flat = piece.replace(\"\\\\\", \"/\")", "            if False:\n                flat = piece.replace(\"\\\\\", \"/\")", GUARD),
    ("M30", "「不一定會執行到」的變數指定也照代（G=git; false && G=echo）", H + "iw_shell.py",
     "            if poisoned[0] or name in never or v.dynamic or not certain:", "            if poisoned[0] or name in never or v.dynamic:", SHELL + GUARD),
    ("M31", "沒加引號的變數不當成會被拆字", H + "iw_shell.py",
     "                if re.search(r\"[\\s*?\\[]\", env[v]):", "                if False:", SHELL + GUARD),
    ("M32", "大括號展開不標出來", H + "iw_shell.py",
     "        w.brace = bool(re.search(r\"\\{.*(,|\\.\\.).*\\}\", \"\".join(bare), re.S))", "        w.brace = False", SHELL + GUARD),
    ("M33", "把指令用管線餵給 shell 不擋", H + "iw_guard.py",
     "                if not bodies and not has_file and not from_file:\n                    raise Block(\"把指令用管線餵給 %s",
     "                if False:\n                    raise Block(\"把指令用管線餵給 %s", GUARD),
    ("M34", "冒充的指令詞不鎖（不是人打的也認）", H + "iw_events.py",
     "        if human and again and again.get(\"kind\") == c.get(\"kind\") and again.get(\"stage\") == c.get(\"stage\"):",
     "        if again and again.get(\"kind\") == c.get(\"kind\") and again.get(\"stage\") == c.get(\"stage\"):", FLOW),
    ("M35", "通行證使用時不回頭核對對話紀錄", H + "iw_state.py",
     "    if check_transcript:\n        text, human = human_prompt(", "    if False:\n        text, human = human_prompt(", GUARD + PREPUSH + FLOW),
    ("M36", "第二道：黃金排程的例外在 Claude Code 裡也放行", H + "iw_prepush.py",
     "    if all_plain(repo, commits, allowed=gold) and not in_claude:", "    if all_plain(repo, commits, allowed=gold):", PREPUSH),
    ("M37", "pre-push 入口把「檢查程式沒跑完」一律當成擋下（筆電排程會被弄壞）", "scripts/autopilot_install.py",
     "    49|126|127|9009) continue ;;\n    *) break ;;", "    49|126|127|9009) continue ;;\n    *) exit 1 ;;", PREPUSH),
    ("M38", "啟動前就有的變更：自動駕駛中途再改也照樣算「原本就有」", H + "iw_notify.py",
     "                moved = [f for f in t1 + sf if not (f in pre and blobs.get(f, \"(deleted)\") == pre[f])]",
     "                moved = [f for f in t1 + sf if f not in pre]", FLOW + ["-k", "TestChangesMadeBeforeAutopilotStarted"]),
    ("M39", "第一道：啟動前就有的變更不比對內容（推分支時）", H + "iw_guard.py",
     "    return [f for f in files if not (f in pre and blobs.get(f, \"(deleted)\") == pre[f])]",
     "    return [f for f in files if f not in pre]", GUARD),
    ("M40", "測試模式下照樣對外寄信", H + "iw_notify.py",
     "    if os.environ.get(NO_SIDE_EFFECTS_ENV):\n        return False, \"測試模式：不對外寄信\"", "    if False:\n        return False, \"\"",
     FLOW + ["-k", "test_with_the_switch_on_nothing_real_happens"]),
    ("M41", "測試裡把寄信換成替身時，照樣真的跳桌面通知", H + "iw_notify.py",
     "    if real and not os.environ.get(NO_SIDE_EFFECTS_ENV):\n        toast(title, text)", "    if True:\n        toast(title, text)",
     FLOW + ["-k", "TestTheTestsLeaveNoTrace", "-k", "test_mail_failure"]),
    ("M43", "指令詞中間插空白或零寬字元就認不出來", H + "iw_guard.py",
     "        blob = _SQUEEZE.sub(\"\", _strings(ti))", "        blob = _strings(ti)", GUARD),
    ("M44", "思考強度不檢查（Max 也能啟動）", H + "iw_guard.py",
     "        if effort is not None and effort != need_effort:\n            ctx.effects.append((\"deactivate\"", "        if False:\n            ctx.effects.append((\"deactivate\"", GUARD + FLOW),
    ("M45", "工作階段進行中改設定檔照樣生效", H + "iw_events.py",
     "    block = src in (\"project_settings\", \"local_settings\", \"skills\") or (src == \"user_settings\" and mine(st, inp))", "    block = False", FLOW),
    ("M46", "bypass 模式也能啟動", H + "iw_events.py",
     "        if inp.get(\"permission_mode\") == \"bypassPermissions\":", "        if False:", FLOW),
    ("M47", "啟動時不檢查保護檔有沒有被動過", H + "iw_events.py",
     "        problems = integrity_problems(env)\n        if problems:\n            return _out(system=\"（自動駕駛）沒有啟動：保護檔的檢查沒過",
     "        problems = []\n        if problems:\n            return _out(system=\"（自動駕駛）沒有啟動：保護檔的檢查沒過", FLOW),
    ("M48", "黃金排程的例外清單多放一個程式檔", ".claude/autopilot/config.json",
     "\"data/latest.json\",", "\"data/latest.json\", \"js/app.js\",", CONFIG),
    ("M49", "審查代理用的不是規定的模型也算數", H + "iw_events.py",
     "        if model_ok is False:\n            verdict = \"INVALID\"", "        if False:\n            verdict = \"INVALID\"", FLOW),
    ("M50", "審查兩輪的上限拿掉", H + "iw_guard.py",
     "        if len(rounds) >= limit and not any(r.get(\"verdict\") == \"APPROVE\" for r in rounds[-1:]):", "        if False:", GUARD + FLOW),
    ("M51", "呼叫審查代理可以帶 model 參數", H + "iw_guard.py",
     "        if ti.get(\"model\"):", "        if False:", GUARD + FLOW),
    ("M52", "git 的全域設定可以改（hooksPath 可以整個換掉）", H + "iw_guard.py",
     "    if sub == \"config\" and _config_is_write(args) and any(", "    if False and any(", GUARD),
    ("M53", "會讓 git 另外執行指令的環境變數不擋（GIT_EDITOR、EDITOR）", H + "iw_guard.py",
     "    for m in _EXEC_ENV_RE.finditer(raw):\n        if m.group(2).strip(\"\\\"'\") not in EXEC_ENV_SAFE:", "    for m in _EXEC_ENV_RE.finditer(raw):\n        if False:", GUARD),
    ("M54", "主目錄可以直接 commit（on main 不擋）", H + "iw_guard.py",
     "        if on_main:\n            raise Block(\"不能直接在 main 上 commit。請在 worktree 的分支上做。\", 1)", "        if False:\n            raise Block(\"\", 1)", GUARD),
    ("M55", "--no-verify 不擋", H + "iw_guard.py",
     "    if any(a == \"--no-verify\" for a in args):\n        raise Block(\"--no-verify 會跳過檢查，不允許。\", 1)", "    if False:\n        raise Block(\"\", 1)", GUARD),
    ("M56", "強推類的選項不擋（第一道）", H + "iw_guard.py",
     "           for a in flag_opts) or _short_flag(args, \"f\", \"o\"):\n        raise Block(\"這個 git push 的選項", "           for a in flag_opts) and False:\n        raise Block(\"這個 git push 的選項", GUARD),
    ("M57", "第二道：讓 main 往回退的推送不擋", H + "iw_prepush.py",
     "    if not is_ancestor(repo, rsha, lsha):\n        return False, \"這個推送會讓 main 往回退或改寫它的歷史，不允許。\"", "    if False:\n        return False, \"\"", PREPUSH),
    ("M58", "寫入保護檔不擋（改檔工具）", H + "iw_guard.py",
     "    if kind in (\"state\", \"gitdir\", \"live\", \"user\", \"transcript\", \"secret\"):\n        raise Block(\"不能寫入%s。", "    if False:\n        raise Block(\"不能寫入%s。", GUARD),
    ("M59", "停止狀態下照樣可以做事", H + "iw_guard.py",
     "    if reason and not _is_wrapup(tool, ti, ctx):", "    if False:", GUARD + FLOW),
    ("M60", "用量上限之後不標成暫停（額度恢復會自己接著跑）", H + "iw_events.py",
     "        if not s.get(\"pause\"):\n            s[\"pause\"] = pause_record(\"api:\" + err", "        if False:\n            s[\"pause\"] = pause_record(\"api:\" + err", FLOW),
]


M += [
    ("M61", "第二道：不比對合併 commit 的內容（合併時可以夾帶別的改動）", H + "iw_prepush.py",
     "        if rc != 0 or got != want:", "        if False:", PREPUSH),
    ("M62", "第二道：有衝突、手動解過的合併照樣放行", H + "iw_prepush.py",
     "        if want is None:\n            return False, (\"把放行的 commit", "        if False:\n            return False, (\"把放行的 commit", PREPUSH),
    ("M63", "合併 commit 的例外不看「正在合併的是不是放行的那個 commit」", H + "iw_guard.py",
     "            if cand and ctx.git.merge_head(cdir) == cand and not ST.credential_problem(ctx.state, ctx.cfg, \"merge\", ctx.now):",
     "            if cand and not ST.credential_problem(ctx.state, ctx.cfg, \"merge\", ctx.now):", GUARD),
    ("M64", "bash <(指令)、python <(指令)：把別的指令的輸出當腳本執行不擋", H + "iw_guard.py",
     "                    if w.opaque or _is_stdin_path(w.text):          # bash <(指令)、bash /dev/stdin、bash < <(指令)", "                    if False:", GUARD),
    ("M65", "PowerShell 對物件呼叫 .Delete() 這類方法不擋", H + "iw_guard.py",
     "            if member and c.post_op == \"(\" and member not in PS_SAFE_MEMBERS:", "            if False:", GUARD),
    ("M66", "自動駕駛期間可以執行直接寫在指令裡的程式碼（python -c）", H + "iw_guard.py",
     "            if auto:\n                raise Block(inline_msg % (p + \" \" + flag), 8)", "            if False:\n                raise Block(inline_msg % (p + \" \" + flag), 8)", GUARD),
    ("M67", "gh api 的寫入不擋", H + "iw_guard.py",
     "        if writing:                                                 # 第一版只擋幾種路徑", "        if False:                                                   # 第一版只擋幾種路徑", GUARD),
    ("M68", "從還沒放行的分支執行 workflow 不擋", H + "iw_guard.py",
     "        if ref is not None and ref not in (MAIN, \"refs/heads/\" + MAIN):", "        if False:", GUARD),
    ("M69", "寄「可以合併」之前不看主目錄有沒有被動過", H + "iw_notify.py",
     "        if rc != 0 or dirty.strip():\n            return fail(\"主目錄（main 所在的資料夾）", "        if False:\n            return fail(\"主目錄（main 所在的資料夾）", FLOW),
    ("M70", "寄「可以合併」之前不看保護檔跟放行過的版本一不一樣", H + "iw_notify.py",
     "        if problems:\n            return fail(\"保護檔的檢查沒過（跟放行過的版本不一樣）", "        if False:\n            return fail(\"保護檔的檢查沒過（跟放行過的版本不一樣）", FLOW),
    ("M71", "解壓縮到包住保護檔的資料夾不擋", H + "iw_guard.py",
     "        if p in EXTRACTORS and _is_extract(p, argv) and cwd is not None and covers_protected(\".\", cwd, ctx):", "        if False:", GUARD),
    ("M72", "會讓 shell 一啟動就執行別的程式的環境變數不擋（BASH_ENV）", H + "iw_guard.py",
     "    m = _CODE_ENV_RE.search(raw)\n    if m:", "    m = _CODE_ENV_RE.search(raw)\n    if False:", GUARD),
    ("M42", "第二道：標籤的刪除與移動不擋", H + "iw_prepush.py",
     "        elif rref.startswith(\"refs/tags/\"):", "        elif False and rref.startswith(\"refs/tags/\"):", PREPUSH + ["-k", "test_tags"]),
    ("M73", "寄「可以合併」之前不重新向遠端問 main 的位置（本機的記號被改就看不到分支改了什麼）", H + "iw_notify.py",
     "    if not a.offline:\n        # 「這個分支改了哪些檔」是跟 origin/main 比的", "    if False:\n        # 「這個分支改了哪些檔」是跟 origin/main 比的",
     FLOW + ["-k", "moved_origin_main"]),
    ("M74", "git fetch 可以改掉本機記著遠端 main 位置的記號", H + "iw_guard.py",
     "            if dst is not None and (dst == MAIN or dst.endswith(\"/\" + MAIN)):", "            if False:", GUARD),
    ("M75", "指令藏在 --選項=\"…\" 或巢狀引號裡就看不到", H + "iw_guard.py",
     "_EMBEDDED_CMD = re.compile(r\"(^|[\\s;&|(=\\\"'])((git|gh)", "_EMBEDDED_CMD = re.compile(r\"(^|[\\s;&|(])((git|gh)", GUARD),
]

# ---- P1 實戰前的修正
HINT = FLOW + ["-k", "hint", "-k", "near_miss", "-k", "pasted"]
M += [
    ("M76", "整段貼上時的提示拿掉（又變回靜悄悄沒反應）", H + "iw_events.py",
     "        miss = ST.near_miss(inp.get(\"prompt\"), st.get(\"stage\"))\n        if miss:",
     "        miss = ST.near_miss(inp.get(\"prompt\"), st.get(\"stage\"))\n        if False:", HINT),
    ("M77", "貼上的區塊裡的指令詞也當成指令（貼上＝啟動、貼上＝放行、貼上＝裁決）", H + "iw_state.py",
     "    t = clean_prompt(prompt)\n    if not t or t.startswith(\"<\"):\n        return None",
     "    t = clean_prompt(strip_paste_wrapper(clean_prompt(prompt)))\n    if not t or t.startswith(\"<\"):\n        return None", HINT + ["-k", "ruling", "-k", "Ruling"]),
    ("M78", "機器包起來的訊息（代理回報、背景通知）也跳提示", H + "iw_state.py",
     "        if not m or m.group(1).lower().startswith(_MACHINE_WRAPPERS):", "        if not m:", HINT),
    ("M79", "長文件裡提到指令字也跳提示（不看「一句話」的長度上限）", H + "iw_state.py",
     "    if len(lines) == 1 and len(first) <= _SHORT:", "    if len(lines) == 1:", HINT),
    ("M80", "存規格時不拿掉貼上的包裝", H + "iw_events.py",
     "        spec = ST.strip_paste_wrapper(cmd.get(\"rest\") or \"\")", "        spec = (cmd.get(\"rest\") or \"\")", HINT),
    ("M81", "command -v 改回「當成要執行後面那個程式」（查版本又被擋）", H + "iw_guard.py",
     "        return len(argv) > 1 and argv[1] in (\"-v\", \"-V\")", "        return False", GUARD),
    ("M82", "參數裡有 --version 就整段不檢查（python -c \"…\" --version 就漏掉）", H + "iw_guard.py",
     "    inline_msg = (\"自動駕駛期間不執行直接寫在指令裡的程式碼（%s）。",
     "    if any(a in query for a in argv[1:]):\n        return\n    inline_msg = (\"自動駕駛期間不執行直接寫在指令裡的程式碼（%s）。", GUARD),
    ("M83", "py 列出版本的選項不認（py -0p、py --list 被擋）", H + "iw_guard.py",
     "        query |= set([\"-0\", \"-0p\", \"--list\", \"--list-paths\"])", "        pass", GUARD),
    ("M84", "狀態資料夾改回「路徑裡有這幾個字就算」（流程檔的副本又改不了）", H + "iw_guard.py",
     "        if C.STATE_DIR_NAME in s and not (s == C.STATE_DIR_NAME and i > 0 and segs[i - 1] == \"skills\"):",
     "        if C.STATE_DIR_NAME in s:", GUARD),
    ("M85", "狀態資料夾的例外放寬成「路徑裡有 skills 就不算」", H + "iw_guard.py",
     "        if C.STATE_DIR_NAME in s and not (s == C.STATE_DIR_NAME and i > 0 and segs[i - 1] == \"skills\"):",
     "        if C.STATE_DIR_NAME in s and \"skills\" not in segs:", GUARD),
    ("M86", "路徑裡有變數時不從嚴（$D/skills/iw-autopilot/… 就不當成狀態資料夾）", H + "iw_guard.py",
     "    if _names_state_dir(low) or (unresolved and C.STATE_DIR_NAME in low):", "    if _names_state_dir(low):", GUARD),
    ("M87", "啟動時 hook 不講測試環境（又變回靠記憶）", H + "iw_events.py",
     "\n                    + tests_env_note(cfg))", "\n                    )", FLOW + ["-k", "test_environment"]),
    ("M88", "設定裡的測試用 Python 改回 python（SKILL.md 跟著不一致）", ".claude/autopilot/config.json",
     "\"python\": \"py -3.12\"", "\"python\": \"python\"", CONFIG + GUARD + ["-k", "test_env", "-k", "test_command", "-k", "written_down", "-k", "skill_and_config"]),
    ("M89", "設定裡的測試用瀏覽器改成 Edge", ".claude/autopilot/config.json",
     "\"browser\": \"C:/Program Files/Google/Chrome/Application/chrome.exe\"",
     "\"browser\": \"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe\"",
     CONFIG + GUARD + ["-k", "test_env", "-k", "test_command", "-k", "written_down", "-k", "skill_and_config"]),
    ("M90", "允許清單拿掉查版本的指令", ".claude/settings.json",
     "      \"Bash(py -3.12 --version)\",\n", "", CONFIG),
]

# ---- P1 實戰驗收時審查代理點名的六組（a～f）
DOCS = GUARD + PREPUSH + ["-k", "docs", "-k", "Credential"]
M += [
    ("M91", "a 第二道：合併後那一筆可以改 README／CHANGELOG 以外的檔", H + "iw_prepush.py",
     " or not files or not set(files) <= set(cfg[\"docsFollowupFiles\"]):", " or not files:", PREPUSH + ["-k", "docs_follow_up"]),
    ("M92", "a 通行證的文件那一筆可以重複用", H + "iw_state.py",
     "        if cred.get(\"docs\"):\n            return \"這張通行證的文件那一筆已經用過了\"",
     "        if False:\n            return \"這張通行證的文件那一筆已經用過了\"", DOCS),
    ("M93", "a 文件那一筆不看「合併後 60 分鐘內」", H + "iw_state.py",
     "        if at is None or (now - at).total_seconds() > 60 * float(cfg.get(\"docsFollowupMinutes\", 60)):",
     "        if at is None:", DOCS + FLOW + ["-k", "reopens"]),
    ("M94", "b David 輸入「修改」之後通行證不作廢", H + "iw_events.py",
     "            if s.get(\"credential\"):\n                s[\"credential\"][\"revoked\"] = \"David 輸入了修改\"",
     "            if False:\n                s[\"credential\"][\"revoked\"] = \"David 輸入了修改\"", FLOW + ["-k", "revise", "-k", "revoke"]),
    ("M95", "b 作廢的通行證照樣能用", H + "iw_state.py",
     "    if cred.get(\"revoked\"):\n        return \"通行證已經作廢（%s）\" % cred.get(\"revoked\")",
     "    if False:\n        return \"通行證已經作廢（%s）\" % cred.get(\"revoked\")",
     GUARD + PREPUSH + FLOW + ["-k", "revise", "-k", "revoke", "-k", "test_bad_credentials", "-k", "Credential", "-k", "forged", "-k", "injected"]),
    ("M96", "c 還沒寄過「可以合併」的信就能放行（整個檢查拿掉）", H + "iw_events.py",
     "        if not ((st.get(\"status\") == \"awaiting_approval\" and cand.get(\"sha\")) or (reopen and sha)):",
     "        if False:", FLOW + ["-k", "approval", "-k", "approve"]),
    ("M97", "c 放行不看狀態是不是「等放行」（只看有沒有登記過要合併的 commit）", H + "iw_events.py",
     "        if not ((st.get(\"status\") == \"awaiting_approval\" and cand.get(\"sha\")) or (reopen and sha)):",
     "        if not (cand.get(\"sha\") or (reopen and sha)):", FLOW + ["-k", "approval", "-k", "approve", "-k", "resume", "-k", "revise", "-k", "whole_flow"]),
    ("M98", "c 放行時不檢查標籤（通行證不綁定標籤）", H + "iw_events.py",
     "        if rc != 0 or rc2 != 0:\n            return _out(system=\"（自動駕駛）還不能放行 %s：標籤",
     "        if False:\n            return _out(system=\"（自動駕駛）還不能放行 %s：標籤", FLOW + ["-k", "tag"]),
    ("M99", "d 事後偵測：沒有放行紀錄的合併不列出來", H + "iw_notify.py",
     "            findings.append((sha, subject, \"合併，但沒有放行紀錄\"))", "            pass", FLOW + ["-k", "TestTripwire"]),
    ("M100", "d 事後偵測：只改資料、但不是排程固定提交格式的推送不列出來（裁決 4 後半）", H + "iw_notify.py",
     "            findings.append((sha, subject, \"只改資料，但不是排程固定的提交格式\"))", "            pass", FLOW + ["-k", "TestTripwire"]),
    ("M101", "d 事後偵測：不是資料更新、又沒有放行紀錄的變更不列出來", H + "iw_notify.py",
     "            findings.append((sha, subject, \"不是資料更新，也沒有放行紀錄\"))", "            pass", FLOW + ["-k", "TestTripwire"]),
    ("M102", "e 自動駕駛期間審查代理以外的子代理也能用（裁決 8）", H + "iw_guard.py",
     "        if kind not in allow[\"agentTypes\"]:", "        if False:", GUARD),
    ("M103", "f 第一層的檔（排程、workflow、資料來源、隱私）自動駕駛期間可以改（裁決 9）", H + "iw_guard.py",
     "        if C.glob_match(rel, cfg[\"tier1\"][\"paths\"]):\n            ctx.effects.append((\"stop_required\", 3, \"需要動到 %s（排程",
     "        if False:\n            ctx.effects.append((\"stop_required\", 3, \"需要動到 %s（排程", GUARD),
    ("M104", "f 自動駕駛自己的檔（測試、說明文件、安裝腳本）自動駕駛期間可以改（裁決 12）", H + "iw_guard.py",
     "        if C.glob_match(rel, cfg[\"selfFiles\"][\"paths\"]):\n            ctx.effects.append((\"stop_required\", 3, \"需要動到自動駕駛自己的檔 %s\" % rel))",
     "        if False:\n            ctx.effects.append((\"stop_required\", 3, \"需要動到自動駕駛自己的檔 %s\" % rel))", GUARD),
    ("M105", "f worktree 裡保護檔的副本自動駕駛期間可以用改檔工具改（裁決 12）——單獨拿掉不紅，M104 那一道會接住；見 M108", H + "iw_guard.py",
     "    if kind == \"copy\":\n        raise Block(\"自動駕駛期間不能改自動駕駛自己的檔",
     "    if False:\n        raise Block(\"自動駕駛期間不能改自動駕駛自己的檔", GUARD),
    ("M106", "f 第二層的檔 David 還沒看過 diff，照樣寄「可以合併」的信（裁決 9）", H + "iw_notify.py",
     "        if kind == \"ready\" and acks:", "        if False:", FLOW + ["-k", "second_tier", "-k", "untouchable"]),
    ("M107", "f 自動駕駛期間動到動不得的檔，照樣寄「可以合併」的信", H + "iw_notify.py",
     "                if moved:\n                    return fail(\"這個分支在自動駕駛期間動到了不能動的檔",
     "                if False:\n                    return fail(\"這個分支在自動駕駛期間動到了不能動的檔",
     FLOW + ["-k", "untouchable", "-k", "touching", "-k", "second_tier"]),
]

_M104_OLD = "        if C.glob_match(rel, cfg[\"selfFiles\"][\"paths\"]):\n            ctx.effects.append((\"stop_required\", 3, \"需要動到自動駕駛自己的檔 %s\" % rel))"
_M104_NEW = "        if False:\n            ctx.effects.append((\"stop_required\", 3, \"需要動到自動駕駛自己的檔 %s\" % rel))"
_M105_OLD = "    if kind == \"copy\":\n        raise Block(\"自動駕駛期間不能改自動駕駛自己的檔"
_M105_NEW = "    if False:\n        raise Block(\"自動駕駛期間不能改自動駕駛自己的檔"
M += [
    ("M108", "f 自己的檔兩道都拿掉（M104＋M105 一起：副本那一道與清單那一道）——正式列入（P1-1）", H + "iw_guard.py",
     [_M104_OLD, _M105_OLD], [_M104_NEW, _M105_NEW], GUARD),
]

# ---- P1-1 新的規則（規格第 1～6 節與 David 的補充）
PAUSE = FLOW + ["-k", "Pause", "-k", "pause", "-k", "Drill", "-k", "block"]
LEVEL = FLOW + ["-k", "Level", "-k", "level", "-k", "Drill"]
RULING = FLOW + ["-k", "Ruling", "-k", "ruling", "-k", "Drill"]
MERGED = FLOW + ["-k", "Merged", "-k", "merged", "-k", "Legacy", "-k", "legacy", "-k", "reopen"]
M += [
    ("N01", "第 1 節：守門擋下不暫停（又變回只擋那一個動作）", H + "iw_events.py",
     "        effects = list(effects) + [(\"pause\", \"blocked\", block.reason[:200], block.code, False)]",
     "        effects = list(effects)", PAUSE),
    ("N02", "第 1 節：暫停不鎖（守門不看 pause）", H + "iw_guard.py",
     "    p = st.get(\"pause\")\n    if p:\n        word =", "    p = None\n    if p:\n        word =", GUARD + PAUSE),
    ("N03", "第 1 節：暫停清單放寬——准寫暫存資料夾", H + "iw_guard.py",
     "        return k is not None and C.is_under(k, runs)\n    if tool == \"Bash\":",
     "        return k is not None and (C.is_under(k, runs) or (ctx.scratch_key and C.is_under(k, ctx.scratch_key)))\n    if tool == \"Bash\":", GUARD + PAUSE),
    ("N04", "第 1 節：暫停清單放寬——准 WebFetch 與 SendUserFile", H + "iw_guard.py",
     "PAUSE_TOOLS = (\"Skill\", \"ToolSearch\", \"TodoWrite\", \"SubagentHandback\")",
     "PAUSE_TOOLS = (\"Skill\", \"ToolSearch\", \"TodoWrite\", \"SubagentHandback\", \"WebFetch\", \"SendUserFile\")", GUARD + PAUSE),
    ("N05", "補充 2：暫停中 git -c 放行", H + "iw_guard.py",
     "            if p == \"git\" and _git_sub(argv)[3]:                   # git -c：臨時改設定，暫停中不准",
     "            if False:", GUARD + PAUSE),
    ("N06", "補充 2：暫停中輸出可以轉向到報告資料夾以外", H + "iw_guard.py",
     "                    if k is None or not C.is_under(k, runs):\n                        return False\n            if _notify_command(argv, cwd, ctx):",
     "                    if k is None:\n                        return False\n            if _notify_command(argv, cwd, ctx):", GUARD + PAUSE),
    ("N07", "補充 2：暫停中不是唯讀的指令（tee、sed -i、串在後面的寫入）也放行", H + "iw_guard.py",
     "            if not _is_readonly(p, c.words, \"bash\"):\n                return False\n        return True\n    return False",
     "            if not _is_readonly(p, c.words, \"bash\"):\n                continue\n        return True\n    return False", GUARD + PAUSE),
    ("N08", "補充 2：暫停中 heredoc 也放行", H + "iw_guard.py",
     "        if parsed.complex or parsed.heredocs:\n            return False\n        cwd = ctx.cwd\n        for c in parsed.cmds:\n            argv = c.argv\n            if not argv:\n                if c.redirs:\n                    return False\n                continue\n            if c.words[0].opaque:\n                return False\n            p = prog_name(argv[0])\n            if p in (\"cd\", \"pushd\"):\n                if len(argv) < 2 or c.words[1].opaque:\n                    return False\n                cwd = C.norm(argv[1], cwd) or cwd\n            for op, w in c.redirs:                                  # 輸出只能轉向到報告資料夾",
     "        if parsed.complex:\n            return False\n        cwd = ctx.cwd\n        for c in parsed.cmds:\n            argv = c.argv\n            if not argv:\n                if c.redirs:\n                    return False\n                continue\n            if c.words[0].opaque:\n                return False\n            p = prog_name(argv[0])\n            if p in (\"cd\", \"pushd\"):\n                if len(argv) < 2 or c.words[1].opaque:\n                    return False\n                cwd = C.norm(argv[1], cwd) or cwd\n            for op, w in c.redirs:                                  # 輸出只能轉向到報告資料夾", GUARD + PAUSE),
    ("N09", "第 3 節：暫停中又被擋不記成重試（等級不會升級）", H + "iw_guard.py",
     "            ctx.effects.append((\"pause_retry\",))", "            pass", GUARD + LEVEL + PAUSE),
    ("N10", "補充 1：一般模式被擋也寫 pause（鎖住 David 自己的工作階段）", H + "iw_events.py",
     "    if block is not None and is_mine and not locked_before and not any(",
     "    if block is not None and not locked_before and not any(", FLOW + ["-k", "general_mode"]),
    ("N11", "第 1／6 節：已合併等補文件的狀態下「繼續」照常解除、改狀態", H + "iw_events.py",
     "        if ST.merged_awaiting_docs(st):\n            return _out(system=\"（自動駕駛）%s 已經合併進正式版、只差補文件那一筆",
     "        if False:\n            return _out(system=\"（自動駕駛）%s 已經合併進正式版、只差補文件那一筆", MERGED),
    ("N12", "第 6 節：已合併的階段「修改」照常（回到施工、通行證作廢）", H + "iw_events.py",
     "        if ST.merged_awaiting_docs(st) or st.get(\"status\") == \"done\":\n            return _out(system=\"（自動駕駛）%s 已經合併進正式版，不能用「修改」",
     "        if False:\n            return _out(system=\"（自動駕駛）%s 已經合併進正式版，不能用「修改」", MERGED),
    ("N13", "第 6 節：寄停止報告時把 status 蓋掉（舊版的 stopped 行為）", H + "iw_notify.py",
     "            if s.get(\"active\") and not s.get(\"pause\"):\n                # 模型自己判斷要停（條件 2、4、5、6）而寄停止報告",
     "            if s.get(\"active\"):\n                s[\"status\"] = \"running\"\n            if s.get(\"active\") and not s.get(\"pause\"):\n                # 模型自己判斷要停（條件 2、4、5、6）而寄停止報告", MERGED),
    ("N14", "第 6 節／補充 4：重開時間窗退回只認 status == merged（停過就斷）", H + "iw_state.py",
     "    return st.get(\"stage\") not in (st.get(\"closed_stages\") or {})",
     "    return st.get(\"status\") == \"merged\" and st.get(\"stage\") not in (st.get(\"closed_stages\") or {})", MERGED),
    ("N15", "第 6 節：文件那一筆不看合併之後 main 上有沒有別的（非資料）變更——重開的時間窗可以用在別的合併後面", H + "iw_prepush.py",
     "    if between is None or not all_plain(repo, between, prefix=cfg[\"cloudJob\"][\"pathPrefix\"]):",
     "    if between is None:", PREPUSH + ["-k", "docs", "-k", "reopened"]),
    ("N16", "第 4 節：裁決裡有「放行」就開通行證", H + "iw_events.py",
     "            s.setdefault(\"rulings\", []).append(rec)",
     "            s.setdefault(\"rulings\", []).append(rec)\n            if \"放行\" in body:\n                ST.issue_credential(s, cfg, inp, env.t())", RULING),
    ("N17", "第 4 節：裁決解除暫停", H + "iw_events.py",
     "            count[0] = len([r for r in s[\"rulings\"] if r.get(\"stage\") == stage])",
     "            count[0] = len([r for r in s[\"rulings\"] if r.get(\"stage\") == stage])\n            s[\"pause\"] = None", RULING),
    ("N18", "第 4 節：裁決不核對是不是人打的", H + "iw_events.py",
     "        ST.update(env.sd, fn)\n        remember()\n        ST.log(env.sd, {\"event\": \"ruling\"",
     "        ST.update(env.sd, fn)\n        ST.log(env.sd, {\"event\": \"ruling\"", RULING),
    ("N19", "第 3 節：等級一律「要你決定」（沒有小事）", H + "iw_notify.py",
     "    if reason == \"blocked\" and code in (None, 8) and not retries and not sr:", "    if False:", LEVEL),
    ("N20", "第 3 節：等級不看暫停後有沒有重試", H + "iw_notify.py",
     "    if reason == \"blocked\" and code in (None, 8) and not retries and not sr:", "    if reason == \"blocked\" and code in (None, 8) and not sr:", LEVEL),
    ("N21", "第 3 節：已合併等補文件的信不是「要你放行上線」", H + "iw_notify.py",
     "    if ST.merged_awaiting_docs(st):\n        return \"approve\", labels[\"approve\"]", "    if False:\n        return \"approve\", labels[\"approve\"]", LEVEL + MERGED),
    ("N22", "第 3 節：標題不帶等級（等級變成模型在內文自己寫）", H + "iw_notify.py",
     "    title = \"[自動駕駛] %s：【%s】%s\" % (stage, level, one_line(report) or KIND_NAMES[kind])",
     "    title = \"[自動駕駛] %s：%s\" % (stage, one_line(report) or KIND_NAMES[kind])", LEVEL + FLOW + ["-k", "ready_mail", "-k", "attended"]),
    ("N24", "第 5 節：資料夾還不存在時退回舊訊息（不說原因與做法）", H + "iw_guard.py",
     "            if not os.path.isdir(cdir):\n                # 2026-10-02 實戰", "            if False:\n                # 2026-10-02 實戰", GUARD + ["-k", "folder"]),
    ("N25", "補充 4：舊版的 paused／stopped 不換算（當成沒暫停）", H + "iw_state.py",
     "    if status in LEGACY_PAUSE_STATUSES:", "    if False:", GUARD + MERGED + FLOW + ["-k", "legacy"]),
    ("N26", "補充 5：結案過的階段照樣能放行（不看 closed_stages）", H + "iw_events.py",
     "        closed = (st.get(\"closed_stages\") or {}).get(stage)\n        if closed:", "        closed = None\n        if closed:", FLOW + ["-k", "FinishDocs", "-k", "closed"]),
    ("N27", "補充 5：文件還沒落地也能結案", H + "iw_notify.py",
     "    if not docs:\n        return fail(\"%s 的文件那一筆還沒有推上 main", "    if False:\n        return fail(\"%s 的文件那一筆還沒有推上 main", FLOW + ["-k", "FinishDocs"]),
    ("N28", "裁決 3：文件落地後自動解除自動駕駛（舊行為）", H + "iw_events.py",
     "            s[\"status\"] = \"done\"\n            s[\"tripwire_baseline\"] = da[\"sha\"]",
     "            s[\"status\"] = \"done\"\n            s[\"active\"] = False\n            s[\"tripwire_baseline\"] = da[\"sha\"]", FLOW + ["-k", "whole_flow", "-k", "reopens"]),
    ("N29", "第 1 節：「繼續」把合併途中／收尾中的狀態改回 pending", H + "iw_events.py",
     "            if s.get(\"status\") not in (\"approved\", \"merged\", \"done\"):\n                s[\"status\"] = \"pending\"",
     "            if True:\n                s[\"status\"] = \"pending\"", PAUSE + ["-k", "done"]),
    ("N30", "第 6 節：已合併等補文件還能再寄「可以合併」的信", H + "iw_notify.py",
     "    if kind == \"ready\" and merged_only_docs:", "    if False:", MERGED),
    ("N31", "第 6 節：已合併等補文件的信「要繼續」那一行不要求「放行」", H + "iw_notify.py",
     "    want_go = (\"放行 \" if (kind == \"ready\" or approve_word) else \"繼續 \") + stage",
     "    want_go = (\"放行 \" if kind == \"ready\" else \"繼續 \") + stage", MERGED),
    ("N32", "補記：停止報告的格式檢查拿掉", H + "iw_notify.py",
     "    problems = check_report(report, stage, kind, cfg, approve_word=merged_only_docs)\n    if problems:",
     "    problems = []\n    if problems:", FLOW + ["-k", "report_format"]),
    ("N33", "補記：信寄不出去不存本機", H + "iw_notify.py",
     "    p = to_outbox(main_root, cfg, title, body, stage, action, detail)", "    p = \"(not saved)\"", FLOW + ["-k", "mail_failure"]),
    ("N34", "補記：Stop 時不補寄之前寄不出去的信", H + "iw_events.py",
     "        N.retry_outbox(env.main_root, env.cfg, env.runner)", "        pass", FLOW + ["-k", "mail_failure"]),
    ("N35", "補記：模型那一行不寫「中途是否切換」", H + "iw_notify.py",
     "    sw = \"否\" if not switched else \"是（%s）\" % \"、\".join(sorted(set(str(x) for x in switched)))", "    sw = \"否\"", FLOW + ["-k", "model_line", "-k", "model_swap"]),
    ("N36", "補記：放行那條路不講測試環境", H + "iw_events.py",
     "                                cfg[\"worktreeDir\"], cfg[\"tagPrefix\"], stage, stage)) + tests_env_note(cfg)\n                    if new else None)",
     "                                cfg[\"worktreeDir\"], cfg[\"tagPrefix\"], stage, stage))\n                    if new else None)", FLOW + ["-k", "attended"]),
    ("N37", "第 1 節：權限視窗被代拒不暫停", H + "iw_events.py",
     "        if not s.get(\"pause\"):\n            s[\"pause\"] = pause_record(\"stop\", \"這個動作需要 David 按批准：%s\" % what, 8, C.iso(env.t()))",
     "        if False:\n            s[\"pause\"] = pause_record(\"stop\", \"這個動作需要 David 按批准：%s\" % what, 8, C.iso(env.t()))", FLOW + ["-k", "permission"]),
    ("N38", "版本：啟動訊息不印保護版本", H + "iw_events.py",
     "        return _out(system=\"自動駕駛已啟動：%s（保護版本 %s；上限 %s 小時）。",
     "        return _out(system=\"自動駕駛已啟動：%s（%s；上限 %s 小時）。", FLOW + ["-k", "version", "-k", "Drill"]),
]

# 慢的測試檔（真的建倉庫、真的 push）只跑抓得到這個突變的那幾條，不然一個突變要跑十幾分鐘
NARROW = {
    "M05": GUARD + PREPUSH + ["-k", "test_bad_credentials", "-k", "Credential"],
    "M07": GUARD + PREPUSH + ["-k", "landed_merge", "-k", "Credential"],
    "M08": GUARD + PREPUSH + ["-k", "test_bad_credentials", "-k", "Credential"],
    "M09": PREPUSH + ["-k", "test_only_the_exact_merge_shape_is_accepted", "-k", "same_content"],
    "M10": PREPUSH + ["-k", "test_gold_shape_with_one_extra_file_is_blocked"],
    "M13": GUARD + FLOW + ["-k", "model"],
    "M17": FLOW + ["-k", "test_stop_without_a_mail", "-k", "stop_hook"],
    "M18": FLOW + ["-k", "test_ready_mail_preconditions"],
    "M19": GUARD + FLOW + ["-k", "time_limit", "-k", "hours"],
    "M34": FLOW + ["-k", "forged", "-k", "injected", "-k", "not_trusted"],
    "M35": GUARD + PREPUSH + FLOW + ["-k", "injected", "-k", "test_bad_credentials", "-k", "Credential"],
    "M36": PREPUSH + ["-k", "test_the_same_push_from_inside_claude_code_needs_a_credential"],
    "M37": PREPUSH + ["-k", "broken_logic", "-k", "internal_error"],
    "M38": FLOW + ["-k", "test_touching_them_again"],
    "M42": PREPUSH + ["-k", "test_tags"],
    "M44": GUARD + FLOW + ["-k", "effort"],
    "M45": FLOW + ["-k", "test_config_changes"],
    "M46": FLOW + ["-k", "bypass"],
    "M47": FLOW + ["-k", "protection_files_were_touched"],
    "M49": FLOW + ["-k", "another_model", "-k", "resolved_model"],
    "M50": GUARD + FLOW + ["-k", "two_rounds", "-k", "round"],
    "M51": GUARD + FLOW + ["-k", "review", "-k", "Review", "-k", "agent", "-k", "Agent"],
    "M57": PREPUSH + ["-k", "rewinding"],
    "M59": GUARD + FLOW + ["-k", "stop", "-k", "Pause", "-k", "pause"],
    "M60": FLOW + ["-k", "usage_limit"],
    "M61": PREPUSH + ["-k", "carries_extra"],
    "M62": PREPUSH + ["-k", "hand_resolved"],
    "M69": FLOW + ["-k", "main_checkout_or_the_protection"],
    "M70": FLOW + ["-k", "main_checkout_or_the_protection"],
}

# ---- P2：驗收機、外部審查、關卡、免外部審查、retries（Q 系列；錨點對應 P2 的程式）
GATE = FLOW + ["-k", "Gate", "-k", "gate", "-k", "Waiver", "-k", "waiver", "-k", "external", "-k", "External"]
M += [
    ("Q01", "關卡：驗收機不綠也能寄「可以合併」的信", H + "iw_notify.py",
     "                if not vs.get(\"green\"):\n                    return fail(\"驗收機", "                if False:\n                    return fail(\"驗收機", GATE),
    ("Q02", "關卡：外部審查沒完成也能寄 ready", H + "iw_notify.py",
     "                if not ext.get(\"complete\"):\n                    mark_external_incomplete(sd, stage, head, ext)\n                    return fail(",
     "                if False:\n                    mark_external_incomplete(sd, stage, head, ext)\n                    return fail(", GATE),
    ("Q03", "關卡：Codex 的意見沒有逐條回覆也能寄 ready", H + "iw_notify.py",
     "                if missing:\n                    return fail(\"Codex 的意見還有", "                if False:\n                    return fail(\"Codex 的意見還有", GATE),
    ("Q04", "關卡：P0 判「不採納」照樣寄 ready", H + "iw_notify.py",
     "                if rejected:\n                    return fail(\"有 P0 被判", "                if False:\n                    return fail(\"有 P0 被判", GATE),
    ("Q05", "關卡：驗收機的結果沒綁對 commit 也算綠", H + "iw_review.py",
     "    if str(res.get(\"commit\") or \"\").lower() != sha.lower():\n        return _vs(False, \"結果檔綁的 commit", "    if False:\n        return _vs(False, \"結果檔綁的 commit", GATE + VERIFY),
    ("Q06", "關卡：分支改了驗收機本身（verify.yml、驗收程式）照樣算綠", H + "iw_review.py",
     "    if changed and not first:\n        problem = verifier_change_problem(", "    if False:\n        problem = verifier_change_problem(",
     GATE + ["-k", "VerifierChange"]),
    ("Q07", "關卡：別人的留言也當成 Codex 的審查", H + "iw_review.py",
     "        if (r.get(\"user\") or {}).get(\"login\") != bot:\n            others.add((r.get(\"user\") or {}).get(\"login\") or \"?\")\n            continue",
     "        if False:\n            others.add((r.get(\"user\") or {}).get(\"login\") or \"?\")\n            continue", GATE),
    ("Q08", "關卡：針對舊 commit 的 review 也算完成", H + "iw_review.py",
     "        if str(r.get(\"commit_id\") or \"\").lower() == head.lower():\n            reviews.append(r)",
     "        if True:\n            reviews.append(r)", GATE),
    ("Q09", "關卡：一般模式不記審查代理的結論（又變回可以跳過審查）", H + "iw_events.py",
     "        if (p is None or p.get(\"attended\")) and not mine(st, inp) and head is not None:", "        if False:", GATE + FLOW + ["-k", "attended", "-k", "NoReview"]),
    ("Q10", "關卡：放行時不再查一次驗收機", H + "iw_events.py",
     "            problem = N.verify_gate_problem(env.main_root, env.sd, cfg, stage, sha, env.t())\n            if problem:",
     "            problem = None\n            if problem:", GATE),
    ("Q11", "關卡：第二道合併前不再查一次驗收機", H + "iw_prepush.py",
     "        problem = verify_gate(main_root, sd, cfg, stage, cand, now)\n        if problem:", "        problem = None\n        if problem:", PREPUSH + ["-k", "verifier"]),
    ("Q12", "關卡：本機數字跟驗收機對不上也寄 ready", H + "iw_notify.py",
     "            if local_ran != vs.get(\"ran\"):", "            if False:", GATE),
    ("Q13", "免外部審查：貼上的也算（第一行不用手打）", H + "iw_state.py",
     "    m = re.match(r\"^免外部審查\\s+(\\S+)$\", t)\n    if m:", "    m = re.search(r\"免外部審查\\s+(\\S+)\", t)\n    if m:", GATE + FLOW + ["-k", "TestCommandWords"]),
    ("Q14", "免外部審查：外部審查沒有記成「未完成」也能免除", H + "iw_events.py",
     "        if not inc or inc.get(\"stage\") != stage:", "        if False:", GATE),
    ("Q15", "免外部審查：不綁 commit（有新 commit 之後還有效）", H + "iw_review.py",
     "    if str(w.get(\"sha\") or \"\").lower() != head.lower():\n        return \"免外部審查綁的是別的 commit", "    if False:\n        return \"免外部審查綁的是別的 commit", GATE),
    ("Q16", "免外部審查：不過期", H + "iw_review.py",
     "    if exp is None or now > exp:\n        return \"免外部審查已過期", "    if False:\n        return \"免外部審查已過期", GATE),
    ("Q17", "免外部審查：「修改」之後不作廢", H + "iw_events.py",
     "            if s.get(\"external_waiver\"):\n                s[\"external_waiver\"][\"revoked\"] = \"David 輸入了修改\"",
     "            if False:\n                s[\"external_waiver\"][\"revoked\"] = \"David 輸入了修改\"", GATE + FLOW + ["-k", "revise"]),
    ("Q18", "免外部審查：免除之後連驗收機也不看", H + "iw_notify.py",
     "                if not vs.get(\"green\"):                                     # 免除只免外部審查：驗收機照樣要綠",
     "                if False:                                                   # 免除只免外部審查：驗收機照樣要綠", GATE),
    ("Q19", "守門：gh pr 的寫入（comment／review／close）放行", H + "iw_guard.py",
     "    if sub == \"pr\" and sub2 and sub2 not in GH_PR_READS:", "    if False:", GUARD),
    ("Q20", "守門：gh issue 的寫入放行", H + "iw_guard.py",
     "    if sub == \"issue\" and sub2 and sub2 not in GH_ISSUE_READS:", "    if False:", GUARD),
    ("Q21", "守門：iw_notify.py pr request-review 的留言可以是別的字", H + "iw_notify.py",
     "    if a.action == \"request-review\":\n        body = ext[\"trigger\"]", "    if a.action == \"request-review\":\n        body = a.title or ext[\"trigger\"]",
     FLOW + ["-k", "PrCommands", "-k", "request_review"]),
    ("Q22", "守門：PR 的標題與內文不過隱私掃描", H + "iw_notify.py",
     "    problems = pr_text_problems(main_root, title, body)\n    if problems:", "    problems = []\n    if problems:", FLOW + ["-k", "PrCommands", "-k", "privacy"]),
    ("Q23", "第二道：feat 分支上出現不是自己推的 commit 不擋", H + "iw_prepush.py",
     "                if not ok_foreign:\n                    ok, why = False, (\"遠端的 %s 上有不是你推的 commit", "                if False:\n                    ok, why = False, (\"遠端的 %s 上有不是你推的 commit", PREPUSH + ["-k", "foreign"]),
    ("Q33", "第二節：寄信、查驗收機、查審查時不比遠端的分支頭（落後時 git 先拒收，pre-push 看不到）", H + "iw_review.py",
     "    if not pushes or remote_sha in pushes:\n        return None\n    import iw_prepush", "    if True:\n        return None\n    import iw_prepush",
     FLOW + ["-k", "foreign"]),
    ("Q24", "retries：守門紀錄不寫當時的 retries", H + "iw_events.py",
     "                        \"agent\": inp.get(\"agent_type\"), \"retries\": retries_now})", "                        \"agent\": inp.get(\"agent_type\")})", FLOW + ["-k", "retries"]),
    ("Q25", "retries：status 暫停中不印 retries", H + "iw_notify.py",
     "    keep[\"retries\"] = (st.get(\"pause\") or {}).get(\"retries\") if st.get(\"pause\") else None", "    pass", FLOW + ["-k", "retries"]),
    ("Q26", "信：兩行（驗收機、外部審查）不由程式寫", H + "iw_notify.py",
     "    extra.append(gate_lines(main_root, sd, cfg, stage, head_for_lines, kind))", "    pass", GATE + FLOW + ["-k", "two_lines", "-k", "ready_mail"]),
    ("Q27", "驗收機：台銀出現也不紅", "scripts/verify_ci.py",
     "    if egress.get(\"bot_hits\"):\n        reasons.append(", "    if False:\n        reasons.append(", VERIFY),
    ("Q28", "驗收機：測試數變少也不紅", "scripts/verify_ci.py",
     "    if cmp_.get(\"tests_defined_main\") is not None and tests.get(\"defined\", 0) < cmp_[\"tests_defined_main\"]:", "    if False:", VERIFY),
    ("Q29", "驗收機：存活的突變不在 main 的例外清單也不紅", "scripts/verify_ci.py",
     "    if mut.get(\"unexplained_survivors\"):", "    if False:", VERIFY),
    ("Q30", "驗收機：未知主機不紅", "scripts/verify_ci.py",
     "    if egress.get(\"unknown_hosts\"):", "    if False:", VERIFY),
    ("Q31", "驗收機：結果檔含不該公開的字串也照樣綠", "scripts/verify_ci.py",
     "    if privacy:\n        reasons.append(\"隱私掃描沒過", "    if False:\n        reasons.append(\"隱私掃描沒過", VERIFY),
    ("Q32", "驗收機：Chrome 噪音名單放寬成「所有主機都是噪音」", "scripts/verify_ci.py",
     "    if any(re.search(p, host) for p in BROWSER_NOISE):\n        return \"browser\"", "    if True:\n        return \"browser\"", VERIFY),
]

# ---- P2（2026-10-05 的整合裁決）：只認真正的那一次驗收、驗收機變更、流程檔的事後偵測、自動駕駛期間擋推送、模型分工（R 系列）
VCHANGE = FLOW + ["-k", "VerifierChange", "-k", "changed_the_verifier"]
M += [
    ("R01", "驗收：不看是不是 push 觸發的（手動跑的綠也算）", H + "iw_review.py",
     " and r.get(\"path\") == want_path and r.get(\"event\") == \"push\"]", " and r.get(\"path\") == want_path]", FLOW + ["-k", "TheRealVerifierRun"]),
    ("R02", "驗收：不看流程檔的路徑（別的流程檔的綠也算）", H + "iw_review.py",
     " and r.get(\"path\") == want_path and r.get(\"event\") == \"push\"]", " and r.get(\"event\") == \"push\"]", FLOW + ["-k", "TheRealVerifierRun"]),
    ("R03", "驗收：同一個 commit 有幾次執行時，有一次綠就算（不是看最新的那一次）", H + "iw_review.py",
     "    run = max(runs, key=lambda r: (str(r.get(\"created_at\") or \"\"), int(r.get(\"run_attempt\") or 0)))",
     "    run = ([r for r in runs if r.get(\"conclusion\") == \"success\"] or runs)[0]", FLOW + ["-k", "TheRealVerifierRun"]),
    ("R04", "驗收機變更：不綁 commit（有新 commit 之後還有效）", H + "iw_review.py",
     "    if str(w.get(\"sha\") or \"\").lower() != str(sha).lower():\n        return \"「驗收機變更」綁的是別的 commit",
     "    if False:\n        return \"「驗收機變更」綁的是別的 commit", VCHANGE),
    ("R05", "驗收機變更：自動駕駛中打的也算", H + "iw_events.py",
     "        if st.get(\"active\"):\n            return _out(system=\"（自動駕駛）「驗收機變更」只在一般模式",
     "        if False:\n            return _out(system=\"（自動駕駛）「驗收機變更」只在一般模式", VCHANGE),
    ("R06", "驗收機變更：程式沒有判定「驗收機本身有改」也能同意", H + "iw_events.py",
     "        if rec.get(\"stage\") != stage or rec.get(\"status\") != \"detected\" or rec.get(\"revoked\"):", "        if False:", VCHANGE),
    ("R07", "驗收機變更：使用時不回頭核對是不是人打的", H + "iw_review.py",
     "    if check_transcript:\n        text, human = ST.human_prompt(w.get(\"transcript_path\"), w.get(\"prompt_id\"))\n        if text is None:\n            return \"對話紀錄裡找不到那一則「驗收機變更」\"",
     "    if False:\n        text, human = ST.human_prompt(w.get(\"transcript_path\"), w.get(\"prompt_id\"))\n        if text is None:\n            return \"對話紀錄裡找不到那一則「驗收機變更」\"", VCHANGE),
    ("R08", "驗收機變更：冒充的指令詞被抓到之後不作廢", H + "iw_events.py",
     "            if s.get(\"verifier_change\"):\n                s[\"verifier_change\"][\"revoked\"] = \"收到不是 David 親手輸入的指令詞\"",
     "            if False:\n                s[\"verifier_change\"][\"revoked\"] = \"收到不是 David 親手輸入的指令詞\"", VCHANGE),
    ("R09", "免外部審查：冒充的指令詞被抓到之後不作廢", H + "iw_events.py",
     "            if s.get(\"external_waiver\"):\n                s[\"external_waiver\"][\"revoked\"] = \"收到不是 David 親手輸入的指令詞\"",
     "            if False:\n                s[\"external_waiver\"][\"revoked\"] = \"收到不是 David 親手輸入的指令詞\"", GATE),
    ("R10", "驗收機變更：「修改」之後不作廢", H + "iw_events.py",
     "            if s.get(\"verifier_change\"):\n                s[\"verifier_change\"][\"revoked\"] = \"David 輸入了修改\"",
     "            if False:\n                s[\"verifier_change\"][\"revoked\"] = \"David 輸入了修改\"", VCHANGE),
    ("R11", "驗收機變更：信裡不寫明、不附驗收機改動的 diff", H + "iw_notify.py",
     "            if vchanged and not vfirst:", "            if False:", VCHANGE),
    ("R12", "流程檔的事後偵測：信裡沒有那一行", H + "iw_notify.py",
     "    if cfg.get(\"verify\"):                                           # 事後偵測", "    if False:                                                       # 事後偵測",
     FLOW + ["-k", "WorkflowWatch"]),
    ("R13", "流程檔的事後偵測：不存快照（每封信都當第一次，報過的一直重報）", H + "iw_notify.py",
     "        if wf_snap is not None:\n            s[\"workflow_snapshot\"] = wf_snap", "        if False:\n            s[\"workflow_snapshot\"] = wf_snap",
     FLOW + ["-k", "WorkflowWatch"]),
    ("R14", "流程檔的事後偵測：分支上新增的流程檔不報（只看修改）", H + "iw_review.py",
     "            out.append((name, p, \"新增\" if p not in main_now else \"修改\"))", "            if p in main_now:\n                out.append((name, p, \"修改\"))",
     FLOW + ["-k", "WorkflowWatch"]),
    ("R15", "第二道：自動駕駛期間動到流程檔、驗收程式、AGENTS.md 的推送不擋", H + "iw_prepush.py",
     "    if not pats or not st.get(\"active\"):\n        return None\n    base = ", "    if True:\n        return None\n    base = ", PREPUSH + ["-k", "touches_the_verifier"]),
    ("R16", "第二道：啟動前就有的變更不比對內容（自動駕駛中途再改也放行）", H + "iw_prepush.py",
     "    hot = [f for f in files if not (f in pre and blobs.get(f, \"(deleted)\") == pre[f])]\n    if hot:\n        return (\"自動駕駛期間不能推",
     "    hot = [f for f in files if f not in pre]\n    if hot:\n        return (\"自動駕駛期間不能推", PREPUSH + ["-k", "touches_the_verifier"]),
    ("R17", "守門：驗收程式、突變清單、AGENTS.md 不在第一層（自動駕駛可以改）", ".claude/autopilot/config.json",
     "      \".gitignore\",\n      \"AGENTS.md\",\n      \"scripts/verify_ci.py\",\n      \"scripts/mutations/**\"\n", "      \".gitignore\"\n", CONFIG + GUARD),
    ("R18", "模型分工：審查代理的模型檢查改看施工的模型", H + "iw_events.py",
     "    return (cfg.get(\"reviewer\") or {}).get(\"model\") or cfg[\"requiredModel\"]", "    return cfg[\"requiredModel\"]",
     FLOW + ["-k", "review", "-k", "Review"]),
    ("R19", "模型分工：審查代理的設定檔改成施工的模型（Opus 5.5）", ".claude/agents/iw-reviewer.md",
     "model: claude-fable-5-2", "model: claude-opus-5-5", CONFIG),
    ("R20", "模型分工：設定裡施工的模型改回 Fable 5.1", ".claude/autopilot/config.json",
     "\"requiredModel\": \"claude-opus-5-5\"", "\"requiredModel\": \"claude-fable-5-1\"", CONFIG),
    ("R21", "模型分工：「放行模型」可以放行任何思考強度（不只 Max）", H + "iw_events.py",
     "        e_ok = bool(ev) and ev.get(\"effort\") in list(cfg.get(\"approvableEfforts\") or [])", "        e_ok = bool(ev)", FLOW + ["-k", "effort"]),
    ("R22", "模型分工：中途改思考強度不擋", H + "iw_guard.py",
     "        if effort is not None and effort not in approved_efforts:", "        if False:", GUARD + FLOW + ["-k", "effort"]),
    ("R23", "模型分工：設定裡可以臨時放行的強度多放一個", ".claude/autopilot/config.json",
     "\"approvableEfforts\": [\"max\"],", "\"approvableEfforts\": [\"max\", \"high\"],", CONFIG),
    ("R24", "PR 內文：程式不加「動到的保護範圍檔」那一段", H + "iw_notify.py",
     "    body = body.rstrip() + \"\\n\\n\" + protected_section(main_root, cfg, stage) + \"\\n\"", "    body = body.rstrip() + \"\\n\"", FLOW + ["-k", "PrCommands"]),
    ("R25", "驗收機變更：信裡的 diff 從分岔點算（main 上的驗收機後來才有的那一邊就看不到）", H + "iw_notify.py",
     "    rc, d = C.git([\"diff\", base, head, \"--\"] + list(files), wt, timeout=60)",
     "    rc, d = C.git([\"diff\", base + \"...\" + head, \"--\"] + list(files), wt, timeout=60)", VCHANGE),
    # ---- Codex 對 P2 自己的 PR 的五條意見（2026-10-05），加上同一輪發現的「review 本文裡的意見會漏讀」
    ("R26", "守門：gh api 帶了認不得的選項也放行（黏在一起的短旗標就這樣漏掉）", H + "iw_guard.py",
     "        if unknown:\n            raise Block(\"gh api 帶了看不出是不是唯讀的選項", "        if False:\n            raise Block(\"gh api 帶了看不出是不是唯讀的選項",
     GUARD + ["-k", "test_gh_api_options_must_be_recognizable_as_read_only"]),
    ("R27", "外部審查：Codex 的留言只讀第一頁", H + "iw_review.py",
     "        if len(obj) < per_page:\n            return out, None", "        if True:\n            return out, None",
     FLOW + ["-k", "test_every_page_of_reviews_and_comments_is_read"]),
    ("R28", "外部審查：review 本文裡的意見不算（只讀行內留言）", H + "iw_review.py",
     "            findings.append(dict(f, on_head=r_head, review_id=r.get(\"id\")))", "            pass",
     FLOW + ["-k", "test_findings_in_the_review_body_count_too"]),
    ("R29", "關卡：本機沒有測試紀錄也照樣寄", H + "iw_notify.py",
     "            if local_ran is None:                                      # 沒有證據不能當成對得上", "            if False:                                                  # 沒有證據不能當成對得上",
     FLOW + ["-k", "test_a_missing_local_test_record_blocks_ready"]),
    ("R30", "驗收機：系統層擋下的連線（只有 IP）不算紅", "scripts/verify_ci.py",
     "    if egress.get(\"blocked_ips\"):                                   # 不是 Python", "    if False:                                                       # 不是 Python", VERIFY),
    ("R31", "驗收機：有突變分片沒有封鎖紀錄也不紅", "scripts/verify_ci.py",
     "        if len(mut_lockdowns) < shards:", "        if False:", VERIFY),
    ("R32", "驗收機：突變不在封鎖裡跑", "scripts/verify_ci.py",
     "        lcmd, env = locked_command(out, lock, cmd)", "        lcmd, env = cmd, None", VERIFY),
    ("R33", "驗收機：跟 main 比（會載入分支上的突變定義）不進封鎖", "scripts/verify_ci.py",
     "    if lock:\n        inner = [sys.executable, \"-X\", \"utf8\", os.path.join(HERE, \"verify_ci.py\"), \"compare\",",
     "    if False:\n        inner = [sys.executable, \"-X\", \"utf8\", os.path.join(HERE, \"verify_ci.py\"), \"compare\",", VERIFY),
    ("R34", "驗收機：判定只看全套測試那一段的對外請求（突變分片的不合進來）", "scripts/verify_ci.py",
     "    egress_raw = merge_egress_raw([pick(main_dir, \"egress.json\")] + [pick(d, \"egress.json\") for d in shard_dirs])",
     "    egress_raw = merge_egress_raw([pick(main_dir, \"egress.json\")])", VERIFY),
    ("R35", "流程檔：突變分片拿掉封鎖那一步", ".github/workflows/verify.yml",
     "      - name: 封鎖對外連線（跟全套測試那一段一樣的三層）\n        run: python \"${{ steps.verifier.outputs.dir }}/verify_ci.py\" lockdown --out \"$RUNNER_TEMP/verify-out\" --repo \"$GITHUB_WORKSPACE\"\n",
     "", CONFIG + ["-k", "test_every_job_that_runs_branch_code_is_locked_down"]),
    ("R36", "突變執行器：檢查錨點的那兩條測試也算成「突變被抓到」", "scripts/mutations/run_mutations.py",
     "    fails = [f for f in fails if f not in ANCHOR_SELF_TESTS]", "    pass",
     VERIFY + ["-k", "test_the_anchor_checks_do_not_count_as_catching_a_mutation"]),
    # ---- Codex 對 P2 的第二次審查（commit 9a0455a，2026-10-05）的三條意見，加上同一輪發現的「掃描回報帶出命中的字」
    ("R37", "外部審查的回覆：回覆欄「有提到採納」就算（「尚未採納」也算採納）", H + "iw_review.py",
     "        elif resp == RESPONSE_ADOPT:", "        elif \"採納\" in resp:", FLOW + ["-k", "TestResponseTable"]),
    ("R38", "外部審查的回覆：理由那一欄空著也算回覆", H + "iw_review.py",
     "        if kind != \"other\" and blank_reason(reason):", "        if False:", FLOW + ["-k", "TestResponseTable"]),
    ("R39", "外部審查的回覆：同一條意見兩種回覆，以最後一列為準", H + "iw_review.py",
     "        if key in rows and rows[key][\"response\"] != kind:", "        if False:", FLOW + ["-k", "TestResponseTable"]),
    ("R40", "守門：gh pr revert 當成只讀放行", H + "iw_guard.py",
     "GH_PR_READS = set(\"view list diff checks status\".split())", "GH_PR_READS = set(\"view list diff checks status revert\".split())",
     GUARD + ["-k", "test_gh_pr_and_issue_subcommands_must_be_known_read_only"]),
    ("R41", "守門：gh issue 只擋列得出來的幾個子指令（沒列到的放行）", H + "iw_guard.py",
     "    if sub == \"issue\" and sub2 and sub2 not in GH_ISSUE_READS:", "    if sub == \"issue\" and sub2 in (\"create\", \"comment\", \"close\", \"edit\"):",
     GUARD + ["-k", "test_gh_pr_and_issue_subcommands_must_be_known_read_only"]),
    ("R42", "驗收機：上傳之前不掃描", "scripts/verify_ci.py",
     "        hits = privacy_scan({name: text}, guards)", "        hits = []", VERIFY),
    ("R43", "驗收機：完整的詳細輸出也列進要上傳的檔", "scripts/verify_ci.py",
     "EXPORT_FILES = (\"tests.json\", \"compare.json\", \"lockdown.json\", \"egress.json\", SEAL_FILE)",
     "EXPORT_FILES = (\"tests.json\", \"compare.json\", \"lockdown.json\", \"egress.json\", SEAL_FILE, \"tests-verbose.txt\")", VERIFY),
    ("R44", "驗收機：判定不看各段上傳前的掃描結果", "scripts/verify_ci.py",
     "    privacy = job_privacy + privacy", "    pass", VERIFY),
    ("R45", "驗收機：隱私掃描的回報把命中的字帶出來", "scripts/verify_ci.py",
     "                hits.append(\"%s：個人資料的字樣或設定鍵名（%d 處）\" % (name, len(extra)))",
     "                hits.append(\"%s：%s\" % (name, \"、\".join(str(x) for x in extra)))", VERIFY),
    ("R46", "驗收機：子程序的輸出不掃就印進執行紀錄", "scripts/verify_ci.py",
     "    if hits:\n        return \"（這一段輸出含不該公開的字串，沒有印出來）\"", "    if False:\n        return \"（這一段輸出含不該公開的字串，沒有印出來）\"", VERIFY),
    ("R47", "流程檔：全套測試那一段上傳整個結果資料夾（不經過整理）", ".github/workflows/verify.yml",
     "          name: verify-partial\n          path: ${{ runner.temp }}/verify-export", "          name: verify-partial\n          path: ${{ runner.temp }}/verify-out",
     CONFIG + ["-k", "test_every_job_scans_before_it_uploads"]),
    ("R48", "突變執行器：結果檔裡寫定義檔的絕對路徑", "scripts/mutations/run_mutations.py",
     "    out = {\"defs\": public_path(a.defs, a.repo),", "    out = {\"defs\": os.path.abspath(a.defs),",
     VERIFY + ["-k", "test_result_files_do_not_carry_absolute_paths"]),
    # ---- Cowork 2026-10-06 的裁決：Codex 沒有意見時的完成訊號（訊號 B＝它自己那則進度留言）
    ("R49", "訊號 B：不看進度留言是誰發的（人類帳號發的同款表格也算）", H + "iw_review.py",
     "    mine = [c for c in comments if (c.get(\"user\") or {}).get(\"login\") == bot and SUMMARY_TITLE in (c.get(\"body\") or \"\")]",
     "    mine = [c for c in comments if SUMMARY_TITLE in (c.get(\"body\") or \"\")]", FLOW + ["-k", "TestCodexSummarySignal"]),
    ("R50", "訊號 B：Commit 欄的短 sha 對不上最新的 commit 也算", H + "iw_review.py",
     "        if not head.lower().startswith(short):\n            stale = short", "        if False:\n            stale = short", FLOW + ["-k", "TestCodexSummarySignal"]),
    ("R51", "訊號 B：Status 不是 Completed 也算", H + "iw_review.py",
     "        if \"completed\" not in plain.lower():", "        if False:", FLOW + ["-k", "TestCodexSummarySignal"]),
    ("R52", "訊號 B：完成時間早於最後一次推送也算", H + "iw_review.py",
     "        if done <= t_push:", "        if False:", FLOW + ["-k", "TestCodexSummarySignal"]),
    ("R53", "訊號 B：完成時間早於最後一則 @codex review 留言也算", H + "iw_review.py",
     "        if t_trig is not None and done <= t_trig:", "        if False:", FLOW + ["-k", "TestCodexSummarySignal"]),
    ("R54", "訊號 B：第一次自動審查，完成時間早於開 PR 也算", H + "iw_review.py",
     "        if t_trig is None and (pr_created is None or done <= pr_created):", "        if False:", FLOW + ["-k", "TestCodexSummarySignal"]),
    ("R55", "訊號 B：進度留言的格式不對也照樣認", H + "iw_review.py",
     "    if rows is None:\n        return False, \"它的進度留言格式跟預期的不一樣", "    if rows is None:\n        return True, \"它的進度留言格式跟預期的不一樣",
     FLOW + ["-k", "TestCodexSummarySignal"]),
    ("R56", "兩種訊號都有時不以 review 為準（有 review 也去用訊號 B）", H + "iw_review.py",
     "    if reviews:                                                     # 訊號 A", "    if False:                                                       # 訊號 A",
     FLOW + ["-k", "test_a_review_wins_over_the_summary_comment"]),
    # ---- Codex 對 P2 的第三次審查（commit 454ae82，2026-10-06）採納的兩條
    ("R57", "第二道：從 Claude Code 推送之前不掃 commit 訊息", H + "iw_prepush.py",
     "        if lsha != ZERO and C.in_claude_session(environ) and not rref.startswith(\"refs/remotes/\"):", "        if False:",
     PREPUSH + ["-k", "test_commit_messages_are_scanned_before_claude_pushes_anything"]),
    ("R58", "第二道：新的分支與標籤不掃 commit 訊息（只掃接在遠端後面的）", H + "iw_prepush.py",
     "        rng = [lsha, \"--not\", \"--remotes=%s\" % cfg[\"remote\"]]", "        return None",
     PREPUSH + ["-k", "test_commit_messages_are_scanned_before_claude_pushes_anything"]),
    ("R59", "公開文字的隱私檢查：掃描器讀不到也放行", H + "iw_notify.py",
     "        problems.append(\"隱私掃描器讀不到（%r）\" % (e,))", "        pass",
     PREPUSH + ["-k", "test_commit_messages_are_scanned_before_claude_pushes_anything"]),
    ("R60", "關卡：寄信前不核對 PR 內文的保護範圍清單", H + "iw_notify.py",
     "                if stale:\n                    return fail(\"PR 內文最後那一段", "                if False:\n                    return fail(\"PR 內文最後那一段",
     FLOW + ["-k", "test_the_pr_body_must_list_every_protected_file_touched_now"]),
    # ---- Codex 對 P2 的第四次審查（commit c9e027a，2026-10-06）採納的兩條
    ("R61", "驗收機：讀不到隱私掃描器也照樣把結果帶出去上傳", "scripts/verify_ci.py",
     "    if guards is None:\n        # 讀不到 main 上的隱私掃描器：只剩幾條通用的樣式可用", "    if False:\n        # 讀不到 main 上的隱私掃描器：只剩幾條通用的樣式可用",
     VERIFY + ["-k", "test_nothing_leaves_the_job_when_the_scanner_cannot_be_read"]),
    ("R62", "驗收機：判定不看「有一段讀不到隱私掃描器」", "scripts/verify_ci.py",
     "        if rep.get(\"scanner_missing\"):", "        if False:",
     VERIFY + ["-k", "test_nothing_leaves_the_job_when_the_scanner_cannot_be_read"]),
    ("R63", "關卡：動到保護範圍而沒有 PR 也照樣寄（免了外部審查就不查）", H + "iw_notify.py",
     "            if pr_now is None and touched:", "            if False:",
     FLOW + ["-k", "test_protected_changes_need_a_pr_even_when_the_external_review_is_waived"]),
    # ---- Cowork 2026-10-06 的裁決「P2 收尾」第一節：缺系統層封鎖就紅（IPv4 與 IPv6 都要）、逾時放寬加重試、固定執行機版本
    ("R64", "驗收機：全套測試那一段缺系統層封鎖不判紅（回到 10/4 的「只寫層級」）", "scripts/verify_ci.py",
     "    gap = system_layer_gap(lockdown)\n    if gap:", "    gap = system_layer_gap(lockdown)\n    if False:", VERIFY),
    ("R65", "驗收機：突變分片缺系統層封鎖不判紅", "scripts/verify_ci.py",
     "        if gaps:\n            reasons.append(\"%s：有 %d 片突變沒有完整的系統層封鎖", "        if False:\n            reasons.append(\"%s：有 %d 片突變沒有完整的系統層封鎖", VERIFY),
    ("R66", "驗收機：判定時系統層只看 IPv4（沒有 IPv6 的規則也算完整）", "scripts/verify_ci.py",
     "    miss = [name for key, name in ((\"ipv4\", \"IPv4\"), (\"ipv6\", \"IPv6\")) if ipt.get(key) is not True]",
     "    miss = [name for key, name in ((\"ipv4\", \"IPv4\"),) if ipt.get(key) is not True]", VERIFY),
    ("R67", "驗收機：封鎖時只要 IPv4 的規則設成就算有系統層", "scripts/verify_ci.py",
     "    return ipt.get(\"ipv4\") is True and ipt.get(\"ipv6\") is True", "    return ipt.get(\"ipv4\") is True", VERIFY),
    ("R68", "驗收機：系統層的自我測試沒過也算完整", "scripts/verify_ci.py",
     "    if (lock.get(\"selftest\") or {}).get(\"ip\") != \"blocked\":\n        return \"系統層的自我測試沒過\"",
     "    if False:\n        return \"系統層的自我測試沒過\"", VERIFY),
    ("R69", "驗收機：紅的種類不分（封鎖沒設成也當成一般的紅）", "scripts/verify_ci.py",
     "(\"lockdown\" if len(res[\"lockdown_reasons\"]) == len(reasons) else \"other\")", "(\"other\")", VERIFY),
    ("R70", "驗收機：建使用者與設防火牆的逾時改回 120 秒", "scripts/verify_ci.py",
     "LOCKDOWN_STEP_TIMEOUT = 300", "LOCKDOWN_STEP_TIMEOUT = 120", VERIFY + ["-k", "TestLockdownStepsRetry"]),
    ("R71", "驗收機：封鎖的步驟失敗之後不再試一次", "scripts/verify_ci.py",
     "LOCKDOWN_TRIES = 2", "LOCKDOWN_TRIES = 1", VERIFY + ["-k", "TestLockdownStepsRetry"]),
    ("R72", "驗收機：防火牆規則再試之前不先查是不是已經在了（同一條可能加兩次）", "scripts/verify_ci.py",
     "            if sudo([table] + check, timeout=LOCKDOWN_STEP_TIMEOUT)[0] == 0:\n                return True",
     "            if False:\n                return True", VERIFY + ["-k", "TestLockdownStepsRetry"]),
    ("R73", "驗收機：結果檔不寫每一片突變的封鎖層級", "scripts/verify_ci.py",
     "                            mutation_shards=[lockdown_brief(x) for x in mut_lockdowns]),", "                            mutation_shards=[]),", VERIFY),
    ("R74", "流程檔：判定那一段的執行機改回 ubuntu-latest（不固定版本）", ".github/workflows/verify.yml",
     "    name: 判定與結果檔\n    runs-on: ubuntu-24.04", "    name: 判定與結果檔\n    runs-on: ubuntu-latest",
     CONFIG + ["-k", "test_the_runner_image_is_pinned"]),
    # ---- 同一份裁決第一節：gh run rerun 准用、有範圍（只准現在這個 commit 的驗收、最多 2 次）
    ("R75", "守門：重跑驗收不看次數（第三次也放行）", H + "iw_guard.py",
     "    if used >= limit:\n        why = \"這個 commit（%s）的驗收已經重跑", "    if False:\n        why = \"這個 commit（%s）的驗收已經重跑",
     GUARD + ["-k", "TestRerunTheVerifier"]),
    ("R76", "守門：重跑別的 commit 的驗收不擋", H + "iw_guard.py",
     "    if str(run.get(\"head_sha\") or \"\").lower() != head:\n        raise Block(\"執行 %s 是別的 commit",
     "    if False:\n        raise Block(\"執行 %s 是別的 commit", GUARD + ["-k", "TestRerunTheVerifier"]),
    ("R77", "守門：重跑別的流程（不是驗收機）不擋", H + "iw_guard.py",
     "    if run.get(\"path\") != want:\n        raise Block(\"執行 %s 不是驗收機", "    if False:\n        raise Block(\"執行 %s 不是驗收機",
     GUARD + ["-k", "TestRerunTheVerifier"]),
    ("R78", "守門：重跑驗收可以帶別的選項（指定別的倉庫、單一工作）", H + "iw_guard.py",
     "or any(f != \"--failed\" for f in flags):", "or False:", GUARD + ["-k", "TestRerunTheVerifier"]),
    ("R79", "守門：放行的重跑不記下來", H + "iw_guard.py",
     "    ctx.effects.append((\"verify_rerun\", {\"sha\": head, \"run\": ids[0], \"nth\": used + 1, \"limit\": limit}))", "    pass",
     GUARD + ["-k", "TestRerunTheVerifier"]),
    ("R80", "關卡：結果檔是比較舊的嘗試寫的也算（重跑之後不核對是第幾次嘗試）", H + "iw_review.py",
     "    if str(res.get(\"run_attempt\") or \"1\") != str(attempt):", "    if False:",
     FLOW + ["-k", "test_a_rerun_counts_only_its_last_attempt_and_the_mail_says_so"]),
    # ---- 同一份裁決第三節：PR 上每一條意見都要回、最新的 commit 不能有 P0、不採納的規矩、輪數上限
    ("R89", "外部審查：只算針對最新 commit 的意見（舊 commit 的不用回）", H + "iw_review.py",
     "        line = c.get(\"line\") or c.get(\"original_line\")\n        findings.append(",
     "        line = c.get(\"line\") or c.get(\"original_line\")\n        if not on_head:\n            continue\n        findings.append(",
     FLOW + ["-k", "test_every_finding_on_the_pr_needs_an_answer_and_rejections_follow_the_rules"]),
    ("R90", "外部審查：舊 commit 那幾次 review 的本文裡的意見不算", H + "iw_review.py",
     "    for r in all_reviews:                                           # review 本文裡的意見也算",
     "    for r in reviews:                                               # review 本文裡的意見也算",
     FLOW + ["-k", "test_findings_in_the_body_of_an_older_review_count_too"]),
    ("R91", "關卡：最新的 commit 有 P0 也照樣寄（回覆表寫了採納就算）", H + "iw_notify.py",
     "                if ext.get(\"p0_on_head\"):", "                if False:",
     FLOW + ["-k", "test_a_p0_on_the_latest_commit_blocks_until_it_is_fixed_and_reviewed_again"]),
    ("R92", "關卡：P1 判「不採納」不用 Cowork 的裁決檔", H + "iw_notify.py",
     "                if unruled:", "                if False:",
     FLOW + ["-k", "test_every_finding_on_the_pr_needs_an_answer_and_rejections_follow_the_rules", "-k", "test_findings_in_the_review_body_count_too"]),
    ("R93", "回覆表：裁決的原件或副本被改過也算（不比內容雜湊）", H + "iw_review.py",
     "    if ST.file_sha256(rec.get(\"original\")) != rec.get(\"sha256\") or ST.file_sha256(os.path.join(folder, name)) != rec.get(\"copy_sha256\"):",
     "    if False:",
     FLOW + ["-k", "TestResponseTable", "-k", "test_a_ruling_must_be_one_the_hook_recorded_from_a_human_and_left_untouched"]),
    ("R94", "回覆表：P0 指到裁決檔就可以不採納", H + "iw_review.py",
     "    rejected = [f for f in findings if f.get(\"severity\") == \"P0\" and rows.get(f.get(\"id\"), {}).get(\"response\") == \"reject\"]",
     "    rejected = [f for f in findings if f.get(\"severity\") == \"P0\" and rows.get(f.get(\"id\"), {}).get(\"response\") == \"reject\" and not rows[f[\"id\"]].get(\"ruling\")]",
     FLOW + ["-k", "TestResponseTable", "-k", "test_every_finding_on_the_pr_needs_an_answer_and_rejections_follow_the_rules"]),
    ("R95", "PR：請 Codex 再審不看輪數上限", H + "iw_notify.py",
     "        if used >= cap:\n            return fail(\"這個 PR 已經請 Codex 審了", "        if False:\n            return fail(\"這個 PR 已經請 Codex 審了",
     FLOW + ["-k", "test_request_review_stops_at_the_round_cap"]),
    ("R96", "外部審查：GitHub 把舊留言移到新 commit 之後，把它當成針對最新 commit 的", H + "iw_review.py",
     "        on_head = str(c.get(\"original_commit_id\") or \"\").lower() == head.lower() or (rid is not None and str(rid) in head_ids)",
     "        on_head = str(c.get(\"commit_id\") or \"\").lower() == head.lower() or (rid is not None and str(rid) in head_ids)",
     FLOW + ["-k", "test_a_p0_on_the_latest_commit_blocks_until_it_is_fixed_and_reviewed_again"]),
    ("R97", "回覆表：不採納的理由前面可以加別的話（不必一字不差地指到裁決檔）", H + "iw_review.py",
     "    m = _RULING.match((reason or \"\").strip())", "    m = _RULING.search((reason or \"\").strip().split(\"，\", 1)[-1])",
     FLOW + ["-k", "TestResponseTable"]),
    ("R98", "關卡：針對最新 commit 的意見寫「採納並修」就算（修的 commit 還沒推也過）", H + "iw_notify.py",
     "                if unfixed:", "                if False:",
     FLOW + ["-k", "test_a_finding_on_the_latest_commit_cannot_be_answered_as_already_fixed", "-k", "test_findings_in_the_review_body_count_too"]),
    # ---- Codex 對 P2 的第五次審查（commit 4a55943，2026-10-06）：三條 P0
    # （一）驗收機的執行紀錄是證據：兩種模式都不准刪、不准取消
    ("R99", "守門：一般模式放行刪除或取消驗收的執行紀錄（只在自動駕駛中擋）", H + "iw_guard.py",
     "    if sub == \"run\" and sub2 and sub2 not in GH_RUN_READS and sub2 != \"rerun\":",
     "    if auto and sub == \"run\" and sub2 and sub2 not in GH_RUN_READS and sub2 != \"rerun\":", GUARD + ["-k", "TestRerunTheVerifier"]),
    ("R100", "守門：把 gh run delete 當成只讀的子指令", H + "iw_guard.py",
     "GH_RUN_READS = set(\"list view watch download\".split())", "GH_RUN_READS = set(\"list view watch download delete\".split())",
     GUARD + ["-k", "TestRerunTheVerifier"]),
    # （二）P1 的「不採納」只認 hook 存的裁決紀錄
    ("R101", "回覆表：還沒核對是不是人打的裁決也算", H + "iw_review.py",
     "        if r.get(\"stage\") != stage or r.get(\"forged\") or r.get(\"verified\") is not True:",
     "        if r.get(\"stage\") != stage or r.get(\"forged\"):",
     FLOW + ["-k", "TestResponseTable", "-k", "test_a_ruling_must_be_one_the_hook_recorded_from_a_human_and_left_untouched"]),
    ("R102", "回覆表：別的階段的裁決也算", H + "iw_review.py",
     "        if r.get(\"stage\") != stage or r.get(\"forged\") or r.get(\"verified\") is not True:",
     "        if r.get(\"forged\") or r.get(\"verified\") is not True:", FLOW + ["-k", "TestResponseTable"]),
    ("R103", "回覆表：不是 hook 存的檔也算（報告資料夾裡自己放一個檔就行）", H + "iw_review.py",
     "    if rec is None:                                                 # 不是 hook 存的裁決（報告資料夾裡自己放的檔不算）\n        return None, None",
     "    if rec is None:                                                 # 不是 hook 存的裁決（報告資料夾裡自己放的檔不算）\n        return name, m.group(\"stage\")",
     FLOW + ["-k", "TestResponseTable", "-k", "test_every_finding_on_the_pr_needs_an_answer_and_rejections_follow_the_rules"]),
    ("R104", "回覆表：裁決沒有點名這一條意見也算", H + "iw_review.py",
     "        if not re.search(r\"(?<![0-9-])%s(?![0-9-])\" % re.escape(str(finding_id)), text):", "        if False:",
     FLOW + ["-k", "TestResponseTable", "-k", "test_a_ruling_must_be_one_the_hook_recorded_from_a_human_and_left_untouched"]),
    # （三）測試用的使用者改不到受測的 checkout 與結果檔
    ("R105", "驗收機：封鎖時把受測的 checkout 改成所有人可寫", "scripts/verify_ci.py",
     "                sudo([\"chmod\", \"-R\", \"a+rX,go-w\", repo], timeout=slow)", "                sudo([\"chmod\", \"-R\", \"a+rwX\", repo], timeout=slow)",
     VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R106", "驗收機：封鎖時把結果資料夾改成所有人可寫", "scripts/verify_ci.py",
     "                sudo([\"chmod\", \"-R\", \"a+rX,go-w\", out], timeout=slow)", "                sudo([\"chmod\", \"-R\", \"a+rwX\", out], timeout=slow)",
     VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R107", "驗收機：收結果之前不停掉測試用的使用者留下來的程序", "scripts/verify_ci.py",
     "    stopped = stop_leftovers(lock)\n    inner = os.path.join(out, INNER_DIR)", "    stopped = None\n    inner = os.path.join(out, INNER_DIR)",
     VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R108", "驗收機：每一步之後不核對 checkout（一律當成沒被動過）", "scripts/verify_ci.py",
     "\"tree_clean\": new == [],", "\"tree_clean\": True,", VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R109", "驗收機：收結果時捷徑也照讀", "scripts/verify_ci.py",
     "        if os.path.islink(path) or not os.path.isfile(path):\n            return None\n        if limit is not None",
     "        if not os.path.isfile(path):\n            return None\n        if limit is not None", VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R110", "驗收機：全套測試那一邊直接把結果寫進結果資料夾", "scripts/verify_ci.py",
     "             \"--out\", os.path.join(inner_dir, \"tests.json\"), \"--log\", os.path.join(inner_dir, \"tests-verbose.txt\")]",
     "             \"--out\", os.path.join(out, \"tests.json\"), \"--log\", os.path.join(out, \"tests-verbose.txt\")]",
     VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R111", "驗收機：突變那一邊直接把結果寫進結果資料夾", "scripts/verify_ci.py",
     "\"--out\", os.path.join(inner_dir, result_name), \"--timeout\", str(a.timeout)]", "\"--out\", os.path.join(out, result_name), \"--timeout\", str(a.timeout)]",
     VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R112", "驗收機：解除封鎖時把整個結果資料夾改成所有人可寫", "scripts/verify_ci.py",
     "        sudo([\"chmod\", \"-R\", \"a+rX\", egress_dir], timeout=120)", "        sudo([\"chmod\", \"-R\", \"a+rwX\", out], timeout=120)",
     VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R113", "驗收機：判定不看封存紀錄", "scripts/verify_ci.py",
     "        reasons += seal_problems(label, seal, stages)", "        pass", VERIFY),
    ("R114", "驗收機：封存紀錄寫著 checkout 被動過也不算問題", "scripts/verify_ci.py",
     "        if r.get(\"tree_clean\") is not True:", "        if False:", VERIFY),
    ("R115", "驗收機：判定不看隔離的自我測試（checkout 寫得到也算完整）", "scripts/verify_ci.py",
     "    if (lock.get(\"selftest\") or {}).get(\"checkout\") != \"readonly\":", "    if False:", VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R116", "驗收機：判定不看隔離的自我測試（結果檔寫得到也算完整）", "scripts/verify_ci.py",
     "    if (lock.get(\"selftest\") or {}).get(\"results\") != \"readonly\":", "    if False:", VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R117", "驗收機：跑的測試比這個 commit 裡定義的少也不算紅", "scripts/verify_ci.py",
     "    if tests and cmp_.get(\"tests_defined\") is not None and int(tests.get(\"ran\") or 0) < int(cmp_[\"tests_defined\"]):", "    if False:", VERIFY),
    ("R118", "驗收機：判定那一段不讀各段的封存紀錄", "scripts/verify_ci.py",
     "    reasons = judge(tests, egress, cmp_, mut, lockdown, privacy, mut_lockdowns=mut_lockdowns, seals=seals)",
     "    reasons = judge(tests, egress, cmp_, mut, lockdown, privacy, mut_lockdowns=mut_lockdowns, seals=None)", VERIFY + ["-k", "TestCollectChecksTheSeals"]),
    ("R119", "驗收機：跟 main 比時，測試那一邊沒交出突變定義的結果就當成沒事", "scripts/verify_ci.py",
     "\"mutation_anchor_problems\": [\"突變定義那一塊沒有算出來（封鎖裡的那一步沒有交出結果）\"]}", "\"mutation_anchor_problems\": []}",
     VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    ("R120", "驗收機：每一步開始前不清空測試那一邊的資料夾（上一步留下的檔會被當成這一步的結果）", "scripts/verify_ci.py",
     "        sudo([\"find\", inner, \"-mindepth\", \"1\", \"-delete\"], timeout=120)     # 資料夾是那個使用者的：要用 sudo 才清得掉",
     "        pass", VERIFY + ["-k", "TestTheTestUserCannotTouchTheEvidence"]),
    # ---- Codex 對 P2 的第六次審查（commit d1bcf15，2026-10-06）：三條 P0、一條 P1
    ("R121", "公開文字的掃描：Unix 與 macOS 的家目錄路徑不擋", H + "iw_notify.py",
     "    re.compile(r\"(?<![\\w.:/~-])/(?:home|Users|root|mnt|media|Volumes)/[^\\s/]\"),",
     "    re.compile(r\"(?<![\\w.:/~-])/(?:mnt|media|Volumes)/[^\\s/]\"),",
     PREPUSH + ["-k", "test_public_text_scan_catches_every_absolute_path_form_and_passes_only_system_mail", "-k", "test_the_message_of_an_annotated_tag_is_scanned_before_it_is_pushed"]),
    ("R122", "公開文字的掃描：磁碟機開頭的路徑只認使用者資料夾那一種", H + "iw_notify.py",
     "    re.compile(r\"(?<![A-Za-z0-9])[A-Za-z]:[\\\\/]\"),",
     "    re.compile(r\"(?i)(?<![a-z0-9])[a-z]:[\\\\/]+users[\\\\/]\"),",
     PREPUSH + ["-k", "test_public_text_scan_catches_every_absolute_path_form_and_passes_only_system_mail"]),
    ("R123", "公開文字的掃描：信箱只要有 noreply 就放行", H + "iw_notify.py",
     "    return a in PUBLIC_MAIL_EXACT or a.rsplit(\"@\", 1)[-1] in PUBLIC_MAIL_DOMAINS",
     "    return a in PUBLIC_MAIL_EXACT or a.rsplit(\"@\", 1)[-1] in PUBLIC_MAIL_DOMAINS or \"noreply\" in a",
     PREPUSH + ["-k", "test_public_text_scan_catches_every_absolute_path_form_and_passes_only_system_mail", "-k", "test_the_message_of_an_annotated_tag_is_scanned_before_it_is_pushed"]),
    ("R124", "第二道：帶訊息的標籤，標籤自己的訊息不掃", H + "iw_prepush.py",
     "    if tag_problem:\n        return tag_problem", "    if False:\n        return tag_problem",
     PREPUSH + ["-k", "test_the_message_of_an_annotated_tag_is_scanned_before_it_is_pushed"]),
    ("R125", "第二道：看不出要推的是什麼也放行（標籤的訊息沒辦法檢查）", H + "iw_prepush.py",
     "        if rc != 0:\n            return \"看不出這次要推的東西", "        if False:\n            return \"看不出這次要推的東西",
     PREPUSH + ["-k", "test_the_message_of_an_annotated_tag_is_scanned_before_it_is_pushed"]),
    ("R126", "第二道：標籤指到另一個標籤時，只看最外面那一層的訊息", H + "iw_prepush.py",
     "        cur = m.group(1)\n    return \"標籤一層指一層超過", "        return None\n    return \"標籤一層指一層超過",
     PREPUSH + ["-k", "test_the_message_of_an_annotated_tag_is_scanned_before_it_is_pushed"]),
    ("R127", "驗收機：結果裡的 Unix／macOS 家目錄路徑不算", "scripts/verify_ci.py",
     "        if unix_home_hit(text):", "        if False:", VERIFY + ["-k", "TestPrivacyScan"]),
    ("R128", "驗收機：家目錄路徑的排除清單多列一個（不只執行機固定的那兩個）", "scripts/verify_ci.py",
     "RUNNER_HOME_PREFIXES = (\"/home/runner\", \"/home/\" + TEST_USER)", "RUNNER_HOME_PREFIXES = (\"/home/runner\", \"/home/\" + TEST_USER, \"/home/\" + \"someone-else\")",
     VERIFY + ["-k", "TestPrivacyScan"]),
    ("R129", "驗收機：信箱只要有 noreply 就放行", "scripts/verify_ci.py",
     "    return a in SYSTEM_MAIL_EXACT or a.rsplit(\"@\", 1)[-1] in SYSTEM_MAIL_DOMAINS + FIXTURE_MAIL_DOMAINS",
     "    return a in SYSTEM_MAIL_EXACT or a.rsplit(\"@\", 1)[-1] in SYSTEM_MAIL_DOMAINS + FIXTURE_MAIL_DOMAINS or \"noreply\" in a",
     VERIFY + ["-k", "TestPrivacyScan"]),
    ("R130", "驗收機：連到自我測試那個位址的紀錄全部丟掉（不只扣自我測試那幾筆）", "scripts/verify_ci.py",
     "                if extra > 0:                                       # 比自我測試多出來的", "                if False:                                           # 比自我測試多出來的",
     VERIFY + ["-k", "test_only_the_packets_of_the_selftest_itself_are_set_aside"]),
    ("R131", "驗收機：封鎖時不數自我測試留下幾筆", "scripts/verify_ci.py",
     "                    info[\"selftest\"][\"ip_packets\"] = selftest_packets(blocked_packets())", "                    info[\"selftest\"][\"ip_packets\"] = 0",
     VERIFY + ["-k", "test_only_the_packets_of_the_selftest_itself_are_set_aside"]),
    ("R132", "驗收機：同一個位址別的協定的紀錄也當成自我測試丟掉", "scripts/verify_ci.py",
     "            if b[\"ip\"] == SELFTEST_IP and b[\"port\"] == \"80\" and b[\"proto\"] == \"TCP\":", "            if b[\"ip\"] == SELFTEST_IP and b[\"port\"] == \"80\":",
     VERIFY + ["-k", "test_only_the_packets_of_the_selftest_itself_are_set_aside"]),
    # ---- Codex 對 P2 的第七次審查（commit a8ac920，2026-10-06）：三條 P0
    ("R133", "外部審查：PR 不看要合併進哪一條分支（對著別的分支的 PR 也算）", H + "iw_review.py",
     "    ours = [p for p in prs if (p.get(\"base\") or {}).get(\"ref\") == main and full(p.get(\"base\")) == s.lower()",
     "    ours = [p for p in prs if full(p.get(\"base\")) == s.lower()",
     FLOW + ["-k", "test_only_the_pr_from_this_branch_into_main_counts"]),
    ("R134", "外部審查：PR 的分支在別人的倉庫也算", H + "iw_review.py",
     "            and (p.get(\"head\") or {}).get(\"ref\") == branch and full(p.get(\"head\")) == s.lower()]",
     "            and (p.get(\"head\") or {}).get(\"ref\") == branch]",
     FLOW + ["-k", "test_only_the_pr_from_this_branch_into_main_counts"]),
    ("R135", "外部審查：對著正式版的 PR 有兩個時直接拿第一個", H + "iw_review.py",
     "    if len(ours) > 1:\n        return None, \"分支 %s 對著", "    if False:\n        return None, \"分支 %s 對著",
     FLOW + ["-k", "test_only_the_pr_from_this_branch_into_main_counts"]),
    ("R136", "公開文字的掃描：不比具名字串", H + "iw_notify.py",
     "        elif mod.named_term_hits(text, salt, entries):", "        elif False:",
     PREPUSH + ["-k", "test_public_text_is_checked_against_the_named_terms_and_blocked_without_the_salt"]),
    ("R137", "公開文字的掃描：鹽讀不到也放行", H + "iw_notify.py",
     "        if not salt:\n            problems.append(NO_SALT)", "        if False:\n            problems.append(NO_SALT)",
     PREPUSH + ["-k", "test_public_text_is_checked_against_the_named_terms_and_blocked_without_the_salt"]),
    ("R138", "公開文字的掃描：雜湊清單讀不到或是空的也放行", H + "iw_notify.py",
     "        elif not entries:\n            problems.append(\"具名字串的雜湊清單", "        elif False:\n            problems.append(\"具名字串的雜湊清單",
     PREPUSH + ["-k", "test_public_text_is_checked_against_the_named_terms_and_blocked_without_the_salt"]),
    ("R139", "公開文字的掃描：像密鑰的東西只認 GitHub 的兩種", H + "iw_notify.py",
     "_PR_SECRETS = tuple(re.compile(p) for p in SECRET_PATTERNS)", "_PR_SECRETS = tuple(re.compile(p) for p in SECRET_PATTERNS[:2])",
     PREPUSH + ["-k", "test_public_text_scan_catches_common_secret_formats_and_key_value_secrets"]),
    ("R140", "公開文字的掃描：「敏感的鍵名後面直接接值」的寫法不擋", H + "iw_notify.py",
     "    if any(rx.search(text) for rx in _PR_KEY_VALUE):", "    if False:",
     PREPUSH + ["-k", "test_public_text_scan_catches_common_secret_formats_and_key_value_secrets"]),
    ("R141", "驗收機：結果裡像密鑰的東西只認 GitHub 的兩種", "scripts/verify_ci.py",
     "_SECRETS = tuple(re.compile(p) for p in SECRET_PATTERNS)", "_SECRETS = tuple(re.compile(p) for p in SECRET_PATTERNS[:2])",
     VERIFY + ["-k", "TestPrivacyScan"]),
    ("R142", "驗收機：沒有鹽也說具名字串掃過了", "scripts/verify_ci.py",
     "    return NAMED_SCAN_RAN if salt else NAMED_SCAN_NOT_RUN", "    return NAMED_SCAN_RAN", VERIFY + ["-k", "TestPrivacyScan"]),
    ("R143", "關卡：本機的測試紀錄有 skipped（沒有帶鹽跑）也照樣寄", H + "iw_notify.py",
     "            if local_problem:                                          # 輔助的檢查：本機那一份要全綠、沒有 skipped", "            if False:                                                  # 輔助的檢查：本機那一份要全綠、沒有 skipped",
     FLOW + ["-k", "test_the_local_test_record_must_be_all_green_with_nothing_skipped"]),
    # ---- 2026-10-06 Codex 第八次審查（P0）：檔案內容裡的具名字串由檢查程式自己帶鹽掃（推送之前、寄 ready 之前），不靠施工的一方存的文字檔
    ("R144", "第二道：從 Claude Code 推送之前不掃檔案內容裡的具名字串", H + "iw_prepush.py",
     "            if not msg_problem:                                             # 訊息乾淨，再看檔案內容裡的具名字串", "            if False:                                                       # 訊息乾淨，再看檔案內容裡的具名字串",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R145", "第二道：檔案內容只看最頂端那一筆 commit（中間加了又刪掉的照樣公開）", H + "iw_prepush.py",
     "    for row in rows:\n        got = N.changed_blobs(", "    for row in rows[:1]:\n        got = N.changed_blobs(",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R146", "第二道：推的東西不是 commit 也照樣往下（標籤直接指到一個檔的內容）", H + "iw_prepush.py",
     "    if not has(repo, lsha):\n        return \"這次要推的東西", "    if False:\n        return \"這次要推的東西",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R147", "第二道：查不出某一筆 commit 改了哪些檔就當成沒改", H + "iw_prepush.py",
     "        if got is None:\n            return \"查不出 commit %s 改了哪些檔，沒辦法檢查檔案內容，先擋下。\" % row[0][:7]", "        if got is None:\n            continue",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R148", "檔案內容的具名字串掃描：鹽讀不到也放行", H + "iw_notify.py",
     "    if not salt:\n        return NO_SALT", "    if False:\n        return NO_SALT",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R149", "檔案內容的具名字串掃描：雜湊清單讀不到或是空的也放行", H + "iw_notify.py",
     "    if not entries:\n        return \"具名字串的雜湊清單讀不到或是空的", "    if False:\n        return \"具名字串的雜湊清單讀不到或是空的",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R150", "檔案內容的具名字串掃描：讀不到某個檔的內容就跳過", H + "iw_notify.py",
     "        if rc != 0:\n            return \"讀不到 %s 在 commit 裡的內容（%s），具名字串掃不了，先擋下。\" % (path, blob[:7])", "        if rc != 0:\n            continue",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R151", "檔案內容的具名字串掃描：不看檔名", H + "iw_notify.py",
     "        if mod.named_term_hits(path, salt, entries):", "        if False:",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R152", "檔案內容的具名字串掃描：不看內容", H + "iw_notify.py",
     "        if mod.named_term_hits(text, salt, entries):\n            in_text.append(path)", "        if False:\n            in_text.append(path)",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R153", "檔案內容的具名字串掃描：資料檔不解開成字串值（跳脫字元寫的名稱認不出來）", H + "iw_notify.py",
     "        if strings_only and path.startswith(\"data/\") and path.endswith(\".json\"):", "        if False:",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R154", "檔案內容的具名字串掃描：查不出改了哪些檔就當成沒有檔要掃", H + "iw_notify.py",
     "    if rc != 0:\n        return None\n    toks = ", "    if rc != 0:\n        return []\n    toks = ",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R157", "第二道：新的分支與標籤不掃檔案內容（只掃接在遠端後面的）", H + "iw_prepush.py",
     "    scope = [lsha, \"--not\", \"--remotes=%s\" % cfg[\"remote\"]] if new_ref else [\"%s..%s\" % (rsha, lsha)]",
     "    if new_ref:\n        return None\n    scope = [\"%s..%s\" % (rsha, lsha)]",
     PREPUSH + ["-k", "test_the_hook_itself_scans_file_contents_for_named_terms_before_claude_pushes"]),
    ("R158", "載入隱私掃描器時在主目錄留下快取檔（主目錄不乾淨，下一次寄信會被擋）", H + "iw_notify.py",
     "        saved, sys.dont_write_bytecode = sys.dont_write_bytecode, True", "        saved = sys.dont_write_bytecode",
     PREPUSH + ["-k", "test_loading_the_scanner_leaves_no_cache_files_in_the_main_checkout"]),
    ("R159", "突變執行器：讀原始檔旁邊的快取檔（一樣長的突變會被舊快取蓋住）", "scripts/mutations/run_mutations.py",
     "    env[\"PYTHONPYCACHEPREFIX\"] = os.path.join(copy, \".no-pycache\")", "    pass",
     VERIFY + ["-k", "test_a_leftover_bytecode_cache_cannot_hide_a_mutation"]),
    # ---- 2026-10-06 Codex 第九次審查（兩條 P0、一條 P1；另外兩條 P1 等裁決）
    ("R160", "驗收機：讀不到 main 上的隱私掃描器時，受測程序的輸出照樣印進公開的執行紀錄", "scripts/verify_ci.py",
     "    if guards is None:\n        return \"（讀不到 main 上的隱私掃描器，這一段輸出沒有印出來", "    if False:\n        return \"（讀不到 main 上的隱私掃描器，這一段輸出沒有印出來",
     VERIFY + ["-k", "test_output_is_scanned_before_it_is_printed_to_the_public_log"]),
    ("R161", "流程檔：取驗收程式那一步直接執行 checkout 裡的那一份（分支放同名的檔就能先執行）", ".github/workflows/verify.yml",
     _BOOT_STEP + "          python -I \"$boot\" extract-verifier",
     "三個 job 的這一步都一樣。\n      - name: 取 main 上的驗收程式\n        id: verifier\n        run: |\n          python scripts/verify_ci.py extract-verifier",
     CONFIG + ["-k", "test_the_verifier_bootstrap_comes_from_main_and_runs_isolated"]),
    ("R162", "流程檔：取驗收程式那一步不用 -I 執行", ".github/workflows/verify.yml",
     _BOOT_STEP + "          python -I \"$boot\" extract-verifier", _BOOT_STEP + "          python \"$boot\" extract-verifier",
     CONFIG + ["-k", "test_the_verifier_bootstrap_comes_from_main_and_runs_isolated"]),
    ("R163", "關卡：寄信前不核對 PR 內文的最後一段是不是程式列的那一段", H + "iw_notify.py",
     "                if touched:                                            # 有動到保護檔：那一段要在內文最後", "                if False:                                              # 有動到保護檔：那一段要在內文最後",
     FLOW + ["-k", "test_the_protected_list_must_be_the_last_block_of_the_pr_body_and_match_exactly"]),
    ("R164", "關卡：PR 內文只要有包含程式列的那一段就算（不必在最後）", H + "iw_notify.py",
     "    if not e or not (b == e or b.endswith(\"\\n\\n\" + e)):", "    if not e or e not in b:",
     FLOW + ["-k", "test_the_protected_list_must_be_the_last_block_of_the_pr_body_and_match_exactly"]),
    # ---- 2026-10-07 Cowork 的裁決（P2 最後收尾）：指正式版一律用全名、不准建立或推送撞名的分支與標籤、流程檔加 pipefail、ready 信列出被刪改的既有測試與突變
    ("R165", "流程檔：跟 main 比的那一步指 main 用短名（會被同名的標籤蓋過）", ".github/workflows/verify.yml",
     "verify_ci.py\" compare --out \"$RUNNER_TEMP/verify-out\" --main-ref refs/remotes/origin/main", "verify_ci.py\" compare --out \"$RUNNER_TEMP/verify-out\" --main-ref origin/main",
     CONFIG + ["-k", "test_the_main_branch_on_the_remote_is_always_named_in_full"]),
    ("R166", "流程檔：取驗收程式那一步不設 pipefail（Python 失敗那一步自己不會紅）", ".github/workflows/verify.yml",
     "三個 job 的這一步都一樣。\n      - name: 取 main 上的驗收程式\n        id: verifier\n        run: |\n          set -o pipefail\n",
     "三個 job 的這一步都一樣。\n      - name: 取 main 上的驗收程式\n        id: verifier\n        run: |\n",
     CONFIG + ["-k", "test_the_verifier_bootstrap_comes_from_main_and_runs_isolated"]),
    ("R167", "檢查程式：指遠端的正式版用短名（全部的地方一起改回去）", H + "iw_common.py",
     "REMOTE_REF_FORMAT = \"refs/remotes/%s/%s\"", "REMOTE_REF_FORMAT = \"%s/%s\"",
     FLOW + ["-k", "test_a_tag_or_branch_named_like_the_remote_main_cannot_shadow_it"]),
    ("R168", "關卡：寄信前「這個階段改了哪些檔」跟短名比（同名的標籤或分支蓋得過）", H + "iw_notify.py",
     "    base = C.remote_main_ref(cfg)                                   # 全名：同名的標籤或本機分支蓋不過它（「這個分支改了哪些檔」都跟它比）",
     "    base = \"%s/%s\" % (cfg[\"remote\"], cfg[\"mainBranch\"])",
     FLOW + ["-k", "test_a_tag_or_branch_named_like_the_remote_main_cannot_shadow_it"]),
    ("R169", "關卡：「驗收機本身有沒有改」跟短名比", H + "iw_review.py",
     "    base = C.remote_main_ref(cfg)                                   # 全名：同名的標籤或本機分支蓋不過它", "    base = \"%s/%s\" % (cfg[\"remote\"], cfg[\"mainBranch\"])",
     FLOW + ["-k", "test_a_tag_or_branch_named_like_the_remote_main_cannot_shadow_it"]),
    ("R170", "關卡：寄 ready 之前掃具名字串，「改到哪些檔」跟短名比", H + "iw_notify.py",
     "    base = C.remote_main_ref(cfg)\n    blobs = changed_blobs(repo, [\"%s...%s\" % (base, head)])",
     "    base = \"%s/%s\" % (cfg[\"remote\"], cfg[\"mainBranch\"])\n    blobs = changed_blobs(repo, [\"%s...%s\" % (base, head)])",
     FLOW + ["-k", "test_a_tag_or_branch_named_like_the_remote_main_cannot_shadow_it"]),
    ("R171", "啟動時記「已經動過的保護檔」跟短名比", H + "iw_notify.py",
     "\"%s...HEAD\" % C.remote_main_ref(cfg)], wt)", "\"%s/%s...HEAD\" % (cfg[\"remote\"], cfg[\"mainBranch\"])], wt)",
     FLOW + ["-k", "test_a_tag_or_branch_named_like_the_remote_main_cannot_shadow_it"]),
    ("R172", "PR 內文的保護範圍清單跟短名比", H + "iw_notify.py",
     "        t1, sf, t2, _all = tier_files(wt, cfg, C.remote_main_ref(cfg))", "        t1, sf, t2, _all = tier_files(wt, cfg, \"%s/%s\" % (cfg[\"remote\"], cfg[\"mainBranch\"]))",
     FLOW + ["-k", "test_a_tag_or_branch_named_like_the_remote_main_cannot_shadow_it"]),
    ("R173", "驗收機：--main-ref 傳短名就照短名用（不換成全名）", "scripts/verify_ci.py",
     "    return ref if ref.startswith(\"refs/\") else \"refs/remotes/\" + ref", "    return ref",
     VERIFY + ["-k", "test_a_tag_or_branch_named_like_the_remote_main_does_not_replace_the_main_copy"]),
    ("R174", "第一道：可以建立名字跟遠端的記號撞名的分支與標籤", H + "iw_guard.py",
     "        if C.reserved_ref_name(name, REMOTE, literal=(sub not in (\"fetch\", \"pull\"))):", "        if False:",
     GUARD + ["-k", "test_names_that_shadow_the_remote_refs_cannot_be_created_or_pushed"]),
    ("R175", "第一道：可以把東西推成名字跟遠端的記號撞名的分支或標籤", H + "iw_guard.py",
     "        if src != \"\" and not deleting and C.reserved_ref_name(dst, REMOTE):", "        if False:",
     GUARD + ["-k", "test_names_that_shadow_the_remote_refs_cannot_be_created_or_pushed"]),
    ("R176", "第二道：從 Claude Code 可以推名字跟遠端的記號撞名的分支與標籤", H + "iw_prepush.py",
     "            if not msg_problem:                                             # 名字會不會跟遠端的記號撞名", "            if False:                                                       # 名字會不會跟遠端的記號撞名",
     PREPUSH + ["-k", "test_claude_cannot_push_a_branch_or_tag_whose_name_shadows_the_remote_refs"]),
    ("R177", "撞名的規則只認「遠端的名字/」開頭（refs/、remotes/ 開頭的不算）", H + "iw_common.py",
     "RESERVED_REF_PREFIXES = (\"refs/\", \"remotes/\")", "RESERVED_REF_PREFIXES = ()",
     GUARD + ["-k", "test_names_that_shadow_the_remote_refs_cannot_be_created_or_pushed"]),
    ("R178", "關卡：寄「可以合併」的信不列被刪改的既有測試與突變", H + "iw_notify.py",
     "    if kind == \"ready\":                                             # 要放行的那一封", "    if False:                                                       # 要放行的那一封",
     FLOW + ["-k", "test_the_ready_mail_lists_removed_and_modified_existing_tests_and_mutations"]),
    ("R179", "關卡：讀不到被刪改的清單時寫成「沒有被刪、沒有被改」", H + "iw_review.py",
     "    cmp_ = ((vs or {}).get(\"result\") or {}).get(\"compare\")", "    cmp_ = ((vs or {}).get(\"result\") or {}).get(\"compare\") or dict((k, []) for k, _l in CHANGED_LISTS)",
     FLOW + ["-k", "test_the_ready_mail_lists_removed_and_modified_existing_tests_and_mutations"]),
    # ---- 2026-10-07 審查代理看「最後收尾」那個 commit 時指出的兩處沒做完（必改），加上它建議補的兩個突變
    ("R180", "信裡「安全檢查」那一行：正式版多了什麼，跟短名比（同名的標籤或分支蓋得過）", H + "iw_notify.py",
     "    ref = C.remote_main_ref(cfg)                                    # 全名：同名的標籤或本機分支蓋不過它（短名會讓", "    ref = \"%s/%s\" % (remote, branch)                               # 全名：同名的標籤或本機分支蓋不過它（短名會讓",
     FLOW + ["-k", "test_a_tag_or_branch_named_like_the_remote_main_cannot_shadow_it"]),
    ("R181", "第一道：短選項黏成一串時把訊息當成名字（git tag -am 訊息 名字 的名字沒看到）", H + "iw_guard.py",
     "                if ch in value_letters:", "                if False:",
     GUARD + ["-k", "test_names_that_shadow_the_remote_refs_cannot_be_created_or_pushed"]),
    ("R182", "第一道：git pull 帶目的地建立撞名的分支不擋", H + "iw_guard.py",
     "    if sub in (\"fetch\", \"pull\"):", "    if sub == \"fetch\":",
     GUARD + ["-k", "test_names_that_shadow_the_remote_refs_cannot_be_created_or_pushed"]),
    ("R183", "撞名的規則分大小寫（Origin/Main 不算撞名）", H + "iw_common.py",
     "    n = (name or \"\").strip().lower()\n    if not literal:", "    n = (name or \"\").strip()\n    if not literal:",
     GUARD + ["-k", "test_names_that_shadow_the_remote_refs_cannot_be_created_or_pushed"]),
    ("R184", "撞名的規則不先拿掉 refs/heads/、refs/tags/ 那一層（正常的推送目的地也被當成撞名）", H + "iw_common.py",
     "    if not literal:\n        for lead in (\"refs/heads/\", \"refs/tags/\"):", "    if False:\n        for lead in (\"refs/heads/\", \"refs/tags/\"):",
     GUARD + ["-k", "names"]),
    # ---- 2026-10-12 Cowork 的裁決（放行前補 --refmap）：git fetch／pull 的選項走白名單；目的地只准普通的分支或標籤名字
    ("R185", "第一道：git fetch／pull 的選項不看白名單（--refmap 可以另外指定記號的目的地）", H + "iw_guard.py",
     "        if unlisted is not None:", "        if False:",
     GUARD + ["-k", "test_fetch_and_pull_only_take_the_listed_options"]),
    ("R186", "第一道：選項的白名單只管 fetch，pull 不看", H + "iw_guard.py",
     "        unlisted = _unlisted_option(args, *_FETCH_OPTIONS_OK[sub])", "        unlisted = _unlisted_option(args, *_FETCH_OPTIONS_OK[sub]) if sub == \"fetch\" else None",
     GUARD + ["-k", "test_fetch_and_pull_only_take_the_listed_options"]),
    ("R187", "第一道：短選項黏成一串時只看第一個字母（-pf 的 f 沒看到）", H + "iw_guard.py",
     "        elif len(a) < 2 or any(ch not in shorts for ch in a[1:]):", "        elif len(a) < 2 or a[1] not in shorts:",
     GUARD + ["-k", "test_fetch_and_pull_only_take_the_listed_options"]),
    ("R188", "第一道：把 --refmap 加進 fetch 的白名單", H + "iw_guard.py",
     "\"--tags\", \"--no-tags\", \"--all\", \"--dry-run\"])", "\"--tags\", \"--no-tags\", \"--all\", \"--dry-run\", \"--refmap\"])",
     GUARD + ["-k", "test_fetch_and_pull_only_take_the_listed_options"]),
    ("R189", "第一道：fetch／pull 的參數是變數也照樣放行（選項與目的地藏在變數裡）", H + "iw_guard.py",
     "        hidden = next((w.text for w in words if w.opaque and w.text in args), None)", "        hidden = None",
     GUARD + ["-k", "test_fetch_and_pull_only_take_the_listed_options"]),
    ("R190", "第一道：fetch 的目的地有萬用字元不擋（對得到 main 或 origin/main）", H + "iw_guard.py",
     "            if dst is not None and (\"*\" in dst or (dst.startswith(\"refs/\") and not dst.startswith(_FETCH_DST_DIRS_OK))):",
     "            if dst is not None and (dst.startswith(\"refs/\") and not dst.startswith(_FETCH_DST_DIRS_OK)):",
     GUARD + ["-k", "test_fetch_and_pull_cannot_reach_the_remote_markers_through_the_destination"]),
    ("R191", "第一道：fetch 的目的地直接寫到 refs/remotes/ 底下不擋（origin/HEAD 指向 origin/main）", H + "iw_guard.py",
     "_FETCH_DST_DIRS_OK = (\"refs/heads/\", \"refs/tags/\")", "_FETCH_DST_DIRS_OK = (\"refs/heads/\", \"refs/tags/\", \"refs/remotes/\")",
     GUARD + ["-k", "test_fetch_and_pull_cannot_reach_the_remote_markers_through_the_destination"]),
    ("R192", "第一道：fetch 的目的地分大小寫（refs/heads/Main 在 Windows 上就是 main）", H + "iw_guard.py",
     "            dst = a.split(\":\", 1)[1].strip().lower() if \":\" in a else None", "            dst = a.split(\":\", 1)[1].strip() if \":\" in a else None",
     GUARD + ["-k", "test_fetch_and_pull_cannot_reach_the_remote_markers_through_the_destination"]),
    ("R193", "第一道：git pull 帶目的地不看（git pull origin 分支:refs/remotes/origin/main）", H + "iw_guard.py",
     "        for a in pos[1:]:                                           # 來源:目的地（fetch 與 pull 都看）",
     "        for a in (pos[1:] if sub == \"fetch\" else []):               # 來源:目的地（fetch 與 pull 都看）",
     GUARD + ["-k", "test_fetch_and_pull_cannot_reach_the_remote_markers_through_the_destination"]),
    ("R194", "審查準則：本機測試紀錄第一行的 commit 對不上只算建議（不是必改）", ".claude/skills/iw-autopilot/review-criteria.md",
     "列為必改（重跑全套）", "列為建議",
     CONFIG + ["-k", "test_the_local_test_record_starts_with_the_commit_it_ran_on"]),
    ("R155", "關卡：寄 ready 之前不掃這個階段改到的檔", H + "iw_notify.py",
     "            if named_problem:\n                return fail(", "            if False:\n                return fail(",
     FLOW + ["-k", "test_the_hook_itself_scans_the_changed_files_for_named_terms_before_ready"]),
    ("R156", "關卡：查不出這個階段改了哪些檔也照樣寄", H + "iw_notify.py",
     "    if blobs is None:\n        return \"查不出這個階段", "    if False:\n        return \"查不出這個階段",
     FLOW + ["-k", "test_the_hook_itself_scans_the_changed_files_for_named_terms_before_ready"]),
]

# ---- 同一份裁決第二節：AGENTS.md 不列那八個詞，而且納入擋字串掃描。把任何一個詞寫回去都要紅：八個詞各一個突變（R81～R88）。
# 詞拆開拼：這個檔是公開的，不可以直接出現那幾個詞（清單以 scripts/test_analysis_guards.py 為準；下面的順序跟它一樣，有測試釘住）。
BANNED_WORDS = ["買" + "進", "賣" + "出", "建" + "議", "總" + "分", "分" + "數", "偏" + "買", "偏" + "賣", "主" + "力"]
M += [("R%d" % (81 + i), "AGENTS.md：把擋字串（清單的第 %d 個）寫回第 2 點" % (i + 1), "AGENTS.md",
       "不得出現擋字串。清單與唯一的例外句", "不得出現擋字串（" + w + "）。清單與唯一的例外句",
       CONFIG + ["-k", "test_agents_md_passes_the_banned_word_scan"]) for i, w in enumerate(BANNED_WORDS)]

# ---- 分析系列 A1-4（U01～U31）：原本在 scripts/mutations_pending/a14_mutations.py——A1-4 是自動駕駛跑的，這個資料夾當時動不得（第一層）。
# 停點 P3（一般模式）把它們併進來，驗收機才跑得到；併的時候補 A1-4 待辦寫的兩組主題突變（U32、U33）。內容一字未改。
BACKFILL = ["scripts/test_backfill_nav.py"]
YEAR = ["scripts/test_premium_year_js.py"]
THEME = ["scripts/test_theme.py"]
DASH = ["scripts/test_dashboard_requests_js.py"]
M += [
    # ---- 甲：00646 官方淨值回補（scripts/backfill_nav.py）與 analyze.py 每天只增不改地併進去
    ("U01", "回補：淨值配錯一天（e添富的日期往後挪一天）", "scripts/backfill_nav.py",
     "        navs[d] = v\n", "        navs[(datetime.strptime(d, \"%Y-%m-%d\") + timedelta(days=1)).strftime(\"%Y-%m-%d\")] = v\n", BACKFILL),
    ("U02", "回補：預估混進確定（新列帶了預估的欄位）", "scripts/backfill_nav.py",
     "\"officialTag\": \"確定\", \"officialLabel\": az.LABEL_BACKFILL, \"officialNavSeenOn\": today_str,",
     "\"officialTag\": \"確定\", \"officialLabel\": az.LABEL_BACKFILL, \"officialNavSeenOn\": today_str, \"estPremiumPct\": 0.0, \"estTag\": \"預估\",",
     BACKFILL),
    ("U03", "回補：既有的日期也補（既有列被蓋過）", "scripts/backfill_nav.py",
     "        if d in existing:\n            continue", "        if False:\n            continue", BACKFILL),
    ("U04", "analyze.py：回補的列蓋過既有的列（不是只補沒有的日期）", "scripts/analyze.py",
     "        if d and d not in by_d:\n            by_d[d] = dict(r)", "        if d:\n            by_d[d] = dict(r)", BACKFILL),
    ("U05", "回補：收盤價 0.3% 的比對關掉", "scripts/backfill_nav.py",
     "for d in both if close_diff_pct(hist_closes[d], yahoo_closes[d]) > CLOSE_THRESHOLD_PCT]", "for d in both if False]", BACKFILL),
    ("U06", "回補：官方淨值的比對關掉（既有列跟 e添富對不上也照寫）", "scripts/backfill_nav.py",
     "                if round(mine, NAV_DECIMALS) == round(navs[d], NAV_DECIMALS):", "                if True:", BACKFILL),
    ("U07", "回補的列標籤寫成別的字", "scripts/analyze.py",
     "LABEL_BACKFILL = \"回補\"", "LABEL_BACKFILL = \"單一來源\"", BACKFILL),
    ("U08", "列數上限改回 400", "scripts/analyze.py",
     "NAV_MAX_ROWS = 800 ", "NAV_MAX_ROWS = 400 ", BACKFILL),
    ("U09", "analyze.py：每天重寫檔頭時不保留回補的出處", "scripts/analyze.py",
     "    if backfill:                                                 # A1-4：併進過回補就記下出處；之後每天重寫檔頭時照樣保留\n        head[\"backfill\"] = backfill",
     "    if False:\n        head[\"backfill\"] = backfill", BACKFILL),
    ("U10", "analyze.py：近一年不切最後 252 列（拿可用的全部當近一年）", "scripts/analyze.py",
     "premium_summary(rows, \"officialPremiumPct\", window=FX_DAILY_WINDOW)", "premium_summary(rows, \"officialPremiumPct\", window=None)", BACKFILL),
    ("U11", "回補：白名單多一個主機", "scripts/backfill_nav.py",
     "HOSTS = (\"www.twse.com.tw\", \"query1.finance.yahoo.com\")", "HOSTS = (\"www.twse.com.tw\", \"query1.finance.yahoo.com\", \"mis.twse.com.tw\")", BACKFILL),
    ("U12", "回補：e添富回「安全性考量」頁也照樣發淨值的請求", "scripts/backfill_nav.py",
     "    if twse_blocked(page[:3000]):\n        raise SourceError(\"證交所回「安全性考量」頁", "    if False:\n        raise SourceError(\"證交所回「安全性考量」頁",
     BACKFILL),
    ("U13", "文件的上限跟程式不一樣（docs/ANALYSIS.md 寫回 400）", "docs/ANALYSIS.md",
     "最多留 800 列（", "最多留 400 列（", BACKFILL + ["-k", "docs"]),
    ("U24", "回補：收盤價的來源一律寫 yahoo（取自 data/history、那一點記的是證交所的也照寫 yahoo）", "scripts/backfill_nav.py",
     "\"officialClose\": close_source(d, hist_closes, hist_sources)}", "\"officialClose\": CLOSE_SOURCE}", BACKFILL),
    ("U26", "回補：預設的連線改回自動跟著轉址（下一跳送出之後才查得到主機）", "scripts/backfill_nav.py",
     "timeout=30, allow_redirects=False)", "timeout=30, allow_redirects=True)", BACKFILL),
    ("U27", "回補：回轉址也照樣往下走（不當成來源有問題）", "scripts/backfill_nav.py",
     "        if rec[\"status\"] in REDIRECT_STATUSES:\n", "        if False:\n", BACKFILL),
    ("U28", "analyze.py：回補檔讀不懂就當成沒有這個檔", "scripts/analyze.py",
     "        return [], None, \"讀不懂（%s）\" % e.__class__.__name__", "        return [], None, None", BACKFILL),
    ("U29", "analyze.py：回補檔讀不到不記進這一輪的問題清單", "scripts/analyze.py",
     "            problems.append(\"折溢價 %s：回補檔 %s %s，這一輪沒有併回補的列\" % (aid, where, bf_err))\n", "", BACKFILL),
    ("U30", "回補：收盤價的門檻另外宣告一份（數字一樣，但不是匯率回補那一個常數）", "scripts/backfill_nav.py",
     "from backfill_fx_history import THRESHOLD_PCT as CLOSE_THRESHOLD_PCT   # noqa: E402\n", "CLOSE_THRESHOLD_PCT = 0.3\n", BACKFILL),
    ("U31", "文件的收盤價門檻跟程式不一樣（docs/ANALYSIS.md 寫成 0.5%）", "docs/ANALYSIS.md",
     "差超過 0.3% 就不寫", "差超過 0.5% 就不寫", BACKFILL + ["-k", "threshold"]),
    ("U14", "成本圖示改回看可用的全部（不看近一年）", "js/card-analysis.js",
     "    var s = year || all;", "    var s = all;", YEAR),
    ("U15", "卡片的摺疊區改回看可用的全部", "js/card-analysis.js",
     "var s = (l.tag === '預估' ? p.estimated : (p.officialYear || p.official)) || {};",
     "var s = (l.tag === '預估' ? p.estimated : p.official) || {};", YEAR),
    ("U16", "規則那一行不寫視窗", "js/plain.js",
     "    var rule = premiumRule(d.window);", "    var rule = premiumRule(null);", YEAR),
    ("U17", "淺色的 --text 改成低對比", "css/style.css",
     "  --text:        #2b3e4e;", "  --text:        #b8c2cc;", THEME),
    ("U18", "淺色的 --high 改回規格原本的 #b0541a（側欄底上 4.40）", "css/style.css",
     "  --high:        #a84f18;", "  --high:        #b0541a;", THEME),
    ("U19", "深色那一組少一個變數", "css/style.css",
     "  --pie-none:    #64748b;\n", "", THEME),
    ("U20", "深色那一組的值被改（不再是 A1-4 以前的原樣）", "css/style.css",
     "  --text-dim:    #8fa2bd;\n  --text-faint:  #64748b;\n\n  --up:          #ff6b6b;",
     "  --text-dim:    #8fa2bc;\n  --text-faint:  #64748b;\n\n  --up:          #ff6b6b;", THEME),
    ("U21", "charts.js 寫回一個色碼", "js/charts.js",
     "ma60: '--chart-ma60'", "ma60: '#a78bfa'", THEME),
    ("U22", "主題腳本：存了 dark 也不套深色", "index.html",
     "    if (t === 'dark') root.setAttribute('data-theme', 'dark'); else root.removeAttribute('data-theme');",
     "    if (t === 'never') root.setAttribute('data-theme', 'dark'); else root.removeAttribute('data-theme');", THEME),
    ("U23", "主題腳本：別的分頁換了主題，這一頁不跟著換", "index.html",
     "    if (e.key !== KEY) return;\n    apply(e.newValue);", "    if (e.key !== KEY) return;\n    return;", THEME),
    ("U25", "首屏：這一輪抓不到的標的（例如台銀擋住）也去抓日線檔，首屏多出請求", "js/app.js",
     "      if (a.status !== 'ok') return;\n      if (!(a.points > 1) && !(isBar && a.points >= 1)) return;",
     "      if (a.status === 'ok' && !(a.points > 1) && !(isBar && a.points >= 1)) return;", DASH),
    # A1-4 待辦寫的兩組（原本只有測試）：五個頁面的主題腳本一字不差、theme-color 等於 --bg
    ("U32", "主題腳本：有一個頁面的寫法跟其他四個不一樣", "analysis.html",
     "    if (e.key !== KEY) return;", "    if (e.key !== KEY) { return; }", THEME + ["-k", "test_every_page_has_the_same_theme_script_before_the_stylesheet"]),
    ("U33", "theme-color 不等於淺色的 --bg", "history.html",
     "<meta name=\"theme-color\" content=\"#f1f5f8\">", "<meta name=\"theme-color\" content=\"#ffffff\">",
     THEME + ["-k", "test_every_page_has_the_same_theme_script_before_the_stylesheet"]),
]

# ---- 停點 P3（V 系列）：接收模式、status.json、用量記錄器、三個誤擋修正。每條新規則一組「改壞→紅」。
RECEIVE = ["scripts/test_autopilot_receive.py"]
RGATE = RECEIVE + ["-k", "TestReceiveGate", "-k", "TestReceiveModelAndClock", "-k", "TestUsageRule", "-k", "TestThreeFalseBlocks"]
RPKG = RAPPLY = RECEIVE                  # 真的倉庫做的 bundle 比較慢：這兩組一律再用 -k 點名到那一條測試（-k 是「或」，不要再加類別名）
REVT = RECEIVE + ["-k", "TestCommandAndEvents", "-k", "TestReceiveStart", "-k", "TestEffects"]
R_ = ".claude/hooks/iw_receive.py"
M += [
    # 守門：接收模式
    ("V01", "接收模式：守門那一層整個不跑", H + "iw_guard.py",
     "        if ctx.receive:\n            _receive_gate(tool, ti, ctx)", "        if False:\n            _receive_gate(tool, ti, ctx)", RGATE),
    ("V02", "接收模式：改檔工具可以寫 worktree 的程式檔（Edit js/app.js 不擋）", H + "iw_guard.py",
     "        if _receive_write_ok(C.key(path, ctx.cwd), ctx):\n            return", "        if True:\n            return", RGATE),
    ("V03", "接收模式：git commit 放行", H + "iw_guard.py",
     "    if sub == \"commit\":\n        if in_merge and merge_ok and cred.get(\"candidate\")",
     "    if sub == \"commit\":\n        return\n        if in_merge and merge_ok and cred.get(\"candidate\")", RGATE),
    ("V04", "接收模式：git add 放行", H + "iw_guard.py",
     "    if sub == \"add\":\n        files = [a.lower() for a in args if a != \"--\"]",
     "    if sub == \"add\":\n        return\n        files = [a.lower() for a in args if a != \"--\"]", RGATE),
    ("V05", "接收模式：Claude 可以從檔案（bundle）fetch", H + "iw_guard.py",
     "        if (not pos or pos[0] == ctx.cfg[\"remote\"]) and not any(\":\" in a for a in pos[1:]):", "        if True:", RGATE),
    ("V06", "接收模式：推分支不查是不是收包程式套上的那一個", H + "iw_guard.py",
     "        if not head or head != rcv.get(\"applied_head\"):", "        if False:", RGATE),
    ("V07", "接收模式：推分支不查本機全套與完整性檢查", H + "iw_guard.py",
     "        if rcv.get(\"tested_head\") != head:", "        if False:", RGATE),
    ("V08", "接收模式：cp／mv／rm 可以動 worktree 的檔", H + "iw_guard.py",
     "                if not _receive_write_ok(k, ctx, docs=False):\n                    raise Block(\"接收模式的「%s」",
     "                if False:\n                    raise Block(\"接收模式的「%s」", RGATE),
    ("V09", "接收模式：輸出可以轉向寫進 worktree", H + "iw_guard.py",
     "            if not _receive_write_ok(k, ctx, docs=False):\n                raise Block(\"接收模式的指令輸出",
     "            if False:\n                raise Block(\"接收模式的指令輸出", RGATE),
    ("V10", "接收模式：Python 可以跑任何腳本", H + "iw_guard.py",
     "            if _receive_python_ok(argv, cwd, ctx):\n                continue", "            if True:\n                continue", RGATE),
    ("V11", "接收模式：全套測試不限在這個階段的 worktree 裡跑", H + "iw_guard.py",
     "    return k is not None and k in ctx.worktree_keys()", "    return True", RGATE),
    ("V71", "接收模式：fetch 可以帶目的地（把本機分支移到遠端的某個 commit）", H + "iw_guard.py",
     "        if (not pos or pos[0] == ctx.cfg[\"remote\"]) and not any(\":\" in a for a in pos[1:]):",
     "        if (not pos or pos[0] == ctx.cfg[\"remote\"]):", RGATE),
    ("V72", "自動駕駛：cp／mv -t 的目的地看錯位置（兩種模式）", H + "iw_guard.py",
     "    if p in (\"cp\", \"mv\") and _target_dir_option(argv):", "    if False:", RGATE),
    ("V73", "證據：rm／mv 可以對包住 status.json、收件匣的資料夾下手（Codex 第一次審查）", H + "iw_guard.py",
     "            if not w.opaque and _evidence_container(C.key(w.text, cwd), ctx):", "            if False:", RGATE),
    ("V74", "證據：cp／mv 可以用資料夾當目的地蓋掉 status.json、收件匣（Codex 第一次審查）", H + "iw_guard.py",
     "    if recursive or len(args) != 2 or tail.endswith(\"/\") or tail.rsplit(\"/\", 1)[-1] in (\".\", \"..\") or (real and os.path.isdir(real)):",
     "    if False:", RGATE),
    ("V13", "接收模式：清單以外、會寫檔的程式放行", H + "iw_guard.py",
     "        raise Block(\"接收模式不用「%s」（會寫檔、或不在接收模式的清單裡）。\" % p, 8)", "        continue", RGATE),
    ("V14", "接收模式：標籤可以打在任何 commit 上", H + "iw_guard.py",
     "        if not in_stage or not applied or head != applied or target != applied:", "        if False:", RGATE),
    ("V15", "接收模式：文件那一筆可以 commit 任何檔", H + "iw_guard.py",
     "            if staged and set(staged) <= set(_docs_files(ctx)):", "            if staged:", RGATE),
    ("V16", "接收模式：文件時間窗以外也能改 README", H + "iw_guard.py",
     "    if docs and ST.credential_problem(ctx.state, ctx.cfg, \"docs\", ctx.now) is None:", "    if docs:", RGATE),
    ("V17", "證據檔：Claude 可以直接寫 status.json", H + "iw_guard.py",
     "    if len(parts) == 2 and parts[1].startswith(\"status.json\"):", "    if False:", RGATE),
    ("V18", "證據檔：Claude 可以直接寫收件匣", H + "iw_guard.py",
     "    if len(parts) >= 2 and parts[1] == inbox:", "    if False:", RGATE),
    ("V19", "證據檔：Claude 可以直接寫 usage.json", H + "iw_guard.py",
     "    if len(parts) == 1 and parts[0].startswith(usage_file):", "    if False:", RGATE),
    ("V20", "接收模式：WebFetch／WebSearch 放行", H + "iw_guard.py",
     "    if tool in (allow.get(\"receiveExclude\") or []):", "    if False:", RGATE),
    ("V21", "接收模式：超過 8 小時當成停止條件（等包也計時）", H + "iw_guard.py",
     "            return (\"接收模式：從最後一次接受包起超過 %s 小時。",
     "            ctx.effects.append((\"stop_required\", 9, \"超過時間\"))\n            return (\"接收模式：從最後一次接受包起超過 %s 小時。", RGATE),
    ("V22", "接收模式：7 天的上限不查", H + "iw_guard.py",
     "        if marks and (ctx.now - max(marks)).total_seconds() > 86400.0 * days:", "        if False:", RGATE),
    ("V23", "接收模式：7 天不從最後一次「繼續」重新起算", H + "iw_guard.py",
     "        marks = [x for x in (C.parse_iso(r.get(\"started_at\")), C.parse_iso(r.get(\"last_resume_at\"))) if x is not None]",
     "        marks = [x for x in (C.parse_iso(r.get(\"started_at\")),) if x is not None]", RGATE),
    ("V24", "接收模式：暫停中、停在合併前也能套包", H + "iw_guard.py",
     "                if \"receive\" in argv[1:] and (\"--apply\" in argv or \"--tested\" in argv) and \\",
     "                if False and \\", RGATE),
    ("V25", "用量：到門檻也不擋", H + "iw_guard.py",
     "    return (float(pct), limit) if pct >= limit else None", "    return None", RGATE),
    ("V26", "用量：過期的紀錄也算", H + "iw_guard.py",
     "    if at is None or abs((ctx.now - at).total_seconds()) > float(u.get(\"freshSeconds\", 60)):", "    if at is None:", RGATE),
    ("V27", "用量：門檻寫死 95（不從設定讀）", H + "iw_guard.py",
     "    limit = float(u.get(\"pausePct\", 90))", "    limit = 95.0", RGATE),
    ("V28", "誤擋 (a)：worktree add 又把 -b 的分支名當成路徑", H + "iw_guard.py",
     "            target = plain[1] if len(plain) > 1 and plain[0] == \"add\" else None", "            target = next((a for a in pos[1:]), None)", RGATE),
    ("V29", "誤擋 (b)：推送前只看已讀旗標、不比指紋", H + "iw_guard.py",
     "            if not (v.get(\"ack\") and v.get(\"hash\") and v.get(\"hash\") == ctx.git.tier2_hash(cdir, f)):", "            if not v.get(\"ack\"):",
     RGATE),
    ("V30", "誤擋 (c)：ReadNotifications 暫停中被擋", H + "iw_guard.py",
     "    if tool in PAUSE_TOOLS or tool in NOTICE_TOOLS:", "    if tool in PAUSE_TOOLS:", RGATE),
    ("V31", "誤擋 (c)：ReadNotifications 不在工具清單", ".claude/autopilot/allowlist.json",
     "\"ToolSearch\",\n      \"ReadNotifications\",", "\"ToolSearch\",", RGATE),
    # 模型看模式
    ("V32", "模型：接收模式也看 requiredModel", H + "iw_state.py",
     "    pre = \"receive\" if mode_of(st) == \"receive\" else \"required\"", "    pre = \"required\"", RGATE + ["-k", "model", "-k", "Start"]),
    ("V33", "模型：信裡那一行只比 requiredModel（接收模式每封信都寫「中途切換：是」）", H + "iw_notify.py",
     "    need_m, need_e = ST.required_model(st, cfg)[:2]", "    need_m, need_e = cfg[\"requiredModel\"], cfg[\"requiredEffort\"]", REVT),
    ("V34", "模型：換模型那個 hook 只比 requiredModel", H + "iw_events.py",
     "    need = ST.required_model(st, env.cfg)[0]", "    need = env.cfg[\"requiredModel\"]", REVT),
    # 事件：指令詞、啟動、tier2、用量的信
    ("V35", "指令詞：「接收：」不認", H + "iw_state.py",
     "    m = re.match(r\"^接收\\s*\" + colon + r\"\\s*(\\S+)$\", first)", "    m = None", REVT),
    ("V36", "啟動：接收模式蓋掉 Cowork 先放的 00_規格.md", H + "iw_events.py",
     "                if not (receiving and os.path.exists(copy)):", "                if True:", REVT),
    ("V37", "啟動：不記 mode（接收模式被當成施工）", H + "iw_events.py",
     "            s[\"mode\"] = \"receive\" if receiving else \"build\"", "            s[\"mode\"] = \"build\"", REVT),
    ("V38", "誤擋 (b)：再動一次就清掉已讀（回到 A1-4 的行為）", H + "iw_events.py",
     "                if not t.get(e[1]):\n                    t[e[1]] = {\"at\": now, \"ack\": False}\n                else:\n                    t[e[1]][\"touched_at\"] = now",
     "                t[e[1]] = {\"at\": now, \"ack\": False}", REVT),
    ("V39", "用量：暫停了但沒寄信", H + "iw_events.py",
     "                    mails.append((\"額度到 %s%%（5 小時的用量，門檻 %s%%），自動駕駛已暫停。",
     "                    ((\"額度到 %s%%（5 小時的用量，門檻 %s%%），自動駕駛已暫停。", REVT),
    ("V40", "用量：信的等級不是小事", H + "iw_notify.py",
     "    if reason == \"usage\" and not retries and not sr:", "    if False:", REVT),
    ("V41", "用量：7 天到 70% 不加提醒那一行", H + "iw_notify.py",
     "        if pct >= float(u.get(\"warnPct\", 70)):", "        if pct >= 101:", RECEIVE + ["-k", "TestUsageRecorder"]),
    ("V42", "用量記錄器：缺的欄位寫 0（不是 null）", ".claude/autopilot/usage_status.py",
     "    if isinstance(cur, bool) or not isinstance(cur, (int, float)):\n        return None",
     "    if isinstance(cur, bool) or not isinstance(cur, (int, float)):\n        return 0.0", RECEIVE + ["-k", "TestUsageRecorder"]),
    ("V43", "用量記錄器：壞的輸入讓狀態列壞掉（例外沒吞）", ".claude/autopilot/usage_status.py",
     "        try:\n            out.write(\"\")\n        except", "        raise\n        try:\n            out.write(\"\")\n        except",
     RECEIVE + ["-k", "TestUsageRecorder"]),
    # 驗包八條
    ("V44", "驗包第 1 條：seq 不查（跳號也收）", R_, "    if m.get(\"seq\") != seq or seq != last + 1:", "    if m.get(\"seq\") != seq:", RPKG + ["-k", "rule1"]),
    ("V45", "驗包第 2 條：bundle 的雜湊不比", R_, "    if not re.match(r\"^[0-9a-f]{64}$\", want_sha) or actual != want_sha:",
     "    if not re.match(r\"^[0-9a-f]{64}$\", want_sha):", RPKG + ["-k", "rule2"]),
    ("V46", "驗包第 2 條：bundle 可以多帶別的 ref", R_, "    if refs != [(head, ref)]:", "    if (head, ref) not in refs:", RPKG + ["-k", "rule2"]),
    ("V47", "驗包第 3 條：第二包的 base 不比分支現在的頭", R_, "        if cur.strip().lower() != base:", "        if False:", RPKG + ["-k", "rule3"]),
    ("V48", "驗包第 3 條：第一包的 base 之後正式版改了程式也收", R_, "        why = data_commits_between(main_root, cfg, base, main_ref)", "        why = None",
     RPKG + ["-k", "rule3"]),
    ("V49", "驗包第 4 條：作者不查（只查提交者）", R_, "        if au != (want[\"name\"], want[\"email\"]) or co != (want[\"name\"], want[\"email\"]):",
     "        if co != (want[\"name\"], want[\"email\"]):", RPKG + ["-k", "rule4"]),
    ("V50", "驗包第 4 條：提交者不查（只查作者）", R_, "        if au != (want[\"name\"], want[\"email\"]) or co != (want[\"name\"], want[\"email\"]):",
     "        if au != (want[\"name\"], want[\"email\"]):", RPKG + ["-k", "rule4"]),
    ("V51", "驗包第 4 條：commit 訊息不掃隱私", R_, "        if problems:\n            raise Reject(4, \"commit %s 的訊息沒過隱私掃描",
     "        if False:\n            raise Reject(4, \"commit %s 的訊息沒過隱私掃描", RPKG + ["-k", "rule4"]),
    ("V52", "驗包第 4 條：合併 commit 也收（不查單 parent）", R_, "        if parents != [prev]:", "        if False:", RPKG + ["-k", "rule4"]),
    ("V53", "驗包第 5 條：manifest 的 files 不比", R_, "    if not isinstance(mf, list) or len(mf) != len(set(mf)) or set(mf) != files:", "    if not isinstance(mf, list):",
     RPKG + ["-k", "rule5"]),
    ("V54", "驗包第 6 條：保護範圍不查（tier1、selfFiles、verify.protected）", R_, "    if C.glob_match(low, protected):", "    if False:",
     RPKG + ["-k", "rule6", "-k", "path_rules"]),
    ("V55", "驗包第 6 條：任何資料夾的 CLAUDE.md／AGENTS.md 不查", R_,
     "    if segs[-1].lower() in [n.lower() for n in (rc_.get(\"neverNames\") or [])]:", "    if False:", RPKG + ["-k", "rule6", "-k", "path_rules"]),
    ("V56", "驗包第 6 條：檔名比對分大小寫", R_,
     "    if segs[-1].lower() in [n.lower() for n in (rc_.get(\"neverNames\") or [])]:", "    if segs[-1] in (rc_.get(\"neverNames\") or []):",
     RPKG + ["-k", "path_rules"]),
    ("V57", "驗包第 6 條：捷徑與子模組也收", R_, "    if modes_bad:\n        raise Reject(6, \"包裡有捷徑", "    if False:\n        raise Reject(6, \"包裡有捷徑",
     RPKG + ["-k", "symlinks"]),
    ("V58", "驗包第 8 條：超過上限的二進位檔也收", R_, "        if _blob_is_big_binary(main_root, blob, limit):", "        if False:", RPKG + ["-k", "rule8"]),
    ("V59", "驗包：檔案內容的具名字串不掃", R_, "    named = N.named_term_blob_problem(main_root, main_root, blobs)", "    named = None",
     RPKG + ["-k", "named_terms"]),
    # 拒收、套包、跑完測試的檢查、等包、status.json
    ("V60", "拒收：被拒的包不佔號", R_, "        if seq is not None and seq == int(r.get(\"last_seq\") or 0) + 1:", "        if False:", RAPPLY + ["-k", "reject"]),
    ("V61", "拒收：也進暫停", R_, "    _set_receive(sd, stage, fn)\n    ST.log(sd, {\"event\": \"receive-reject\"",
     "    _set_receive(sd, stage, fn)\n    ST.update(sd, lambda s: s.__setitem__(\"pause\", {\"reason\": \"x\"}))\n    ST.log(sd, {\"event\": \"receive-reject\"",
     RAPPLY + ["-k", "reject"]),
    ("V62", "套包：不核對驗過的那一份 bundle 的雜湊", R_, "    if not copy or sha256_file(copy) != acc.get(\"bundle_sha256\"):", "    if not copy:",
     RAPPLY + ["-k", "just_checked"]),
    ("V63", "套包：沒驗過也套", R_,
     "    if not re.match(r\"^\\d{2,}$\", name) or acc.get(\"seq\") != int(name) or r.get(\"last_result\") != \"accepted\" or r.get(\"last_seq\") != acc.get(\"seq\"):",
     "    if False:", RAPPLY + ["-k", "just_checked"]),
    ("V64", "套包：暫停中也套", R_, "    if _locked(st):", "    if False:", RAPPLY + ["-k", "paused"]),
    ("V65", "跑完全套：tests.txt 的第一行不看", R_, "    if first != \"commit \" + head:", "    if False:", RAPPLY + ["-k", "tested"]),
    ("V66", "跑完全套：不做完整性檢查（測試程序動了保護檔也照推）", R_, "    problems = E.integrity_problems(E.Env(root=main_root))", "    problems = []",
     RAPPLY + ["-k", "tested"]),
    ("V67", "等包：不等兩個檔的大小穩定", R_, "            elif clock() - since >= stable:", "            elif True:", RECEIVE + ["-k", "TestWaitInbox"]),
    ("V68", "status.json：不遮本機路徑", R_, "    for rx in N._PR_LOCAL:", "    for rx in ():", RECEIVE + ["-k", "TestStatusJson"]),
    ("V69", "status.json：Codex 的留言不截字", R_, "\"body\": body[:cap],", "\"body\": body,", RECEIVE + ["-k", "TestStatusJson"]),
    ("V70", "status.json：不是先寫暫存檔再換名", R_, "    os.replace(tmp, p)", "    shutil.copyfile(tmp, p)", RECEIVE + ["-k", "TestStatusJson"]),
]

# ---- 分析系列 A2a（W01～W23）：原本在 scripts/mutations_pending/a2a_mutations.py——A2a 是接收模式跑的，包不收第一層（scripts/mutations/）的改動。
# 停點 P3-fix（一般模式）把它們併進來，驗收機才跑得到。下面從常數到最後一筆都是原檔的原文，一字未改（只有 M = [ 改成 M += [）。
ASPECTS = ["scripts/test_aspects_js.py"]
PLAIN = ["scripts/test_plain_js.py"]
ANALYZE = ["scripts/test_analyze.py"]

P_ = "js/plain.js"
CA_ = "js/card-analysis.js"
G_ = "js/glossary.js"
AN_ = "scripts/analyze.py"

# 第二包（Codex 第 1 輪採納後）：數字改在 scripts/analyze.py 的 15:30 那一輪算、放在 risk.json 的 trend；前端只讀。
# 門檻與「排除盤中點」的突變改打在 analyze.py；前端的突變打在讀 JSON 與三態、白話、規則句上。
M += [
    ("W01", "200 日均線的門檻 200 改成 199（Python 的常數）", AN_,
     "TREND_MA_DAYS = 200 ", "TREND_MA_DAYS = 199 ", ANALYZE + PLAIN),
    ("W02", "12 個月報酬的門檻少一天（253 點改成 252 點就算）", AN_,
     "    if days >= TREND_RET_DAYS + 1:", "    if days >= TREND_RET_DAYS:", ANALYZE),
    ("W03", "三態判斷反過來（向上與向下對調）", P_,
     "    var key = t.above && t.ret12mPct > 0 ? 'high' : (!t.above && t.ret12mPct < 0 ? 'low' : 'mid');",
     "    var key = t.above && t.ret12mPct > 0 ? 'low' : (!t.above && t.ret12mPct < 0 ? 'high' : 'mid');", ASPECTS + PLAIN),
    ("W04", "持平的條件改壞：任一個相反就算向下", P_,
     "    var key = t.above && t.ret12mPct > 0 ? 'high' : (!t.above && t.ret12mPct < 0 ? 'low' : 'mid');",
     "    var key = t.above && t.ret12mPct > 0 ? 'high' : (!t.above || t.ret12mPct < 0 ? 'low' : 'mid');", ASPECTS),
    ("W05", "資料不足不顯示：JSON 寫資料不足也硬給一個狀態", P_,
     "    if (!ok) return insufficient('trend', t.reason || NA, rule);", "    if (false) return insufficient('trend', t.reason || NA, rule);", ASPECTS),
    ("W06", "面向順序少了趨勢", CA_,
     "  var ASPECT_ORDER = ['position', 'risk', 'cost', 'trend'];", "  var ASPECT_ORDER = ['position', 'risk', 'cost'];", ASPECTS),
    ("W07", "趨勢的圖示從色點改成天氣", P_,
     "    trend:      { name: '趨勢', icon: 'dot', words:", "    trend:      { name: '趨勢', words:", ASPECTS + PLAIN),
    ("W08", "名詞解釋少了「200 日均線」", G_,
     "    '200 日均線': '最近 200 個交易日收盤價的平均。", "    '200 日均線（拿掉）': '最近 200 個交易日收盤價的平均。", ASPECTS + PLAIN + ANALYZE),
    ("W09", "條塊不固定資料不足（拿本站自己累積的點去算）", AN_,
     "        if a.get(\"type\") == \"bot_gold_bar\":", "        if False:", ANALYZE),
    ("W10", "這次的數字不寫「不含息」", P_,
     "'（不含息，資料到 '", "'（資料到 '", ASPECTS),
    ("W11", "RSI 少了定位那一句", G_,
     "它只描述最近的漲跌。本站只拿它描述最近漲跌，不作為判斷依據。'", "它只描述最近的漲跌。'", ASPECTS + PLAIN),
    ("W12", "規則句不以「規則：」開頭", P_,
     "    return '規則：現價高於 '", "    return '現價高於 '", ASPECTS + PLAIN),
    ("W13", "儀表板的佔位字沒有跟著加趨勢", "js/app.js",
     "位置、風險、成本、趨勢：讀取中…", "位置、風險、成本：讀取中…", ASPECTS),
    ("W14", "12 個月報酬的白話不寫不含配息", P_,
     "'；只算價格，不含配息。';", "'。';", ASPECTS + PLAIN),
    ("W15", "盤中的暫定點也算進去（不排除 provisional）", AN_,
     "    rows = [p for p in (points or []) if not p.get(\"provisional\") and", "    rows = [p for p in (points or []) if", ANALYZE),
    ("W16", "前端自己算（拿日線重算均線，不只讀 JSON）", CA_,
     "    var t = ctx.risk && ctx.risk.trend && ctx.risk.trend[asset.id];",
     "    var t = ctx.risk && ctx.risk.trend && ctx.risk.trend[asset.id]; void (global.Indicators && global.Indicators.ma(global.Indicators.closes(ctx.points || []), 200));",
     ASPECTS),
    ("W17", "risk.json 讀不到寫成資料不足（不是暫時讀不到）", CA_,
     "    if (ctx.risk === null) { out.state = Pl.unavailable('trend'); return out; }",
     "    if (ctx.risk === null) { out.state = Pl.insufficient('trend', '資料不足'); return out; }", ASPECTS),
    ("W18", "文件的門檻寫錯一個數字（跟常數對不上）", "docs/ANALYSIS.md",
     "序列不到 200 點算不出均線、不到 253 點算不出 12 個月報酬", "序列不到 200 點算不出均線、不到 252 點算不出 12 個月報酬", ANALYZE),
    ("W19", "天數寫死，不看 JSON 的 maDays", P_,
     "    return v === 0 ? '跟 ' + maDays + ' 日均線差不到 0.1%' : '比 ' + maDays + ' 日均線'",
     "    return v === 0 ? '跟 ' + maDays + ' 日均線差不到 0.1%' : '比 ' + 200 + ' 日均線'", ASPECTS),
    # 第四包（Codex 第 3 輪）：日線檔讀不到是第三種狀態
    ("W20", "日線檔讀不到寫成資料不足（只有 0 天），不是讀不到", AN_,
     "        if err:\n            t = trend_of([])", "        if False:\n            t = trend_of([])", ANALYZE),
    ("W21", "日線檔讀不到沒記進錯誤清單", AN_,
     "            if problems is not None:\n                problems.append(\"趨勢 %s：日線檔", "            if False:\n                problems.append(\"趨勢 %s：日線檔", ANALYZE),
    ("W22", "前端把 error 當成資料不足", CA_,
     "    if (t && t.error) { out.state = Pl.unavailable('trend'); return out; }",
     "    if (t && t.error) { out.state = Pl.insufficient('trend', t.error); return out; }", ASPECTS),
    ("W23", "讀不到的檔也吞掉（checked 版本跟原本一樣回空、不給原因）", AN_,
     "        return [], \"讀不懂（%s）\" % e.__class__.__name__\n    if not isinstance(j, dict) or not isinstance(j.get(\"points\"), list):",
     "        return [], None\n    if not isinstance(j, dict) or not isinstance(j.get(\"points\"), list):", ANALYZE),
]

# ---- 停點 P3-fix2（Z 系列）：一般模式手打「繼續 <段>」也記得下「David 看過 diff」（Z01～Z08）；審查代理改用 Fable 5.2（Z09、Z10）。
# 規格點名的五個：拿掉人打核對＝Z01、段名不比＝Z02、active 時也走新路＝Z03、順手把 status 改成 running＝Z04；
# 「ack 時把 hash 改成現在 worktree 的」在乙（只記指紋跟信裡一樣的檔）之下是等價突變，換成 Z05、Z06（Cowork 2026-11-10 裁決一）。
TIER2ACK = FLOW + ["-k", "TestGeneralModeSecondTierAck", "-k", "test_ready_mail_refuses_untouchable_and_unseen_second_tier_files",
                   "-k", "test_second_tier_file_changed_again_after_david_saw_it"]
M += [
    ("Z01", "一般模式記看過 diff：不看核對結果（不是人打的、對話紀錄還沒寫進去的也記）", H + "iw_events.py",
     "        for c in seen:", "        for c in pending:", TIER2ACK),
    ("Z02", "一般模式記看過 diff：段名不比（打別段的名字也照樣往下走）", H + "iw_events.py",
     "    if st.get(\"stage\") != stage:\n        return _out(system=\"（自動駕駛）這句話指的是階段「%s」",
     "    if False:\n        return _out(system=\"（自動駕駛）這句話指的是階段「%s」", TIER2ACK),
    ("Z03", "自動駕駛中的「繼續」也走新路（不解除暫停、不重新計時）", H + "iw_events.py",
     "        if not st.get(\"active\") and any(tier2_unseen(v)", "        if any(tier2_unseen(v)", TIER2ACK),
    ("Z04", "一般模式記看過 diff：順手把 status 改成 running", H + "iw_events.py",
     "                remember(tier2_ack=todo)\n",
     "                remember(tier2_ack=todo)\n                ST.update(env.sd, lambda s: s.__setitem__(\"status\", \"running\"))\n", TIER2ACK),
    ("Z05", "一般模式記看過 diff：不比指紋就記（寄信之後又改了也算看過）", H + "iw_events.py",
     "        if h and h == v.get(\"hash\"):", "        if True:", TIER2ACK),
    ("Z06", "一般模式記看過 diff：不看那個分支有沒有改這個檔（別的階段寄過的也拿來比）", H + "iw_events.py",
     "    for f in branch_files:", "    for f in sorted(touched):", TIER2ACK),
    ("Z07", "一般模式記看過 diff：核對時不比指紋（送出之後又寄了新的一版也算看過）", H + "iw_events.py",
     "                if tier2_unseen(v) and h and v.get(\"hash\") == h:", "                if tier2_unseen(v):", TIER2ACK),
    ("Z08", "「待看的檔」不看有沒有寄過「請看 diff」（送出與核對兩處一起失效）", H + "iw_events.py",
     "    return isinstance(v, dict) and bool(v.get(\"reported\")) and v.get(\"ack\") is not True",
     "    return isinstance(v, dict) and v.get(\"ack\") is not True", TIER2ACK),
    ("Z09", "審查代理的模型在設定檔改回 Fable 5.1", ".claude/autopilot/config.json",
     "    \"model\": \"claude-fable-5-2\",", "    \"model\": \"claude-fable-5-1\",", CONFIG),
    ("Z10", "審查代理的代理設定改回 Fable 5.1（跟設定檔不一致）", ".claude/agents/iw-reviewer.md",
     "model: claude-fable-5-2", "model: claude-fable-5-1", CONFIG),
]

# ---- 停點 P3-fix（X 系列）：審查代理的強度與模型（規格 2.1）、文件那一筆的訊息（規格 2.2）。每條新規則一組「改壞→紅」。
RVW = RECEIVE + ["-k", "TestReviewerCalls", "-k", "TestReviewerHook"]
DOC3 = RECEIVE + ["-k", "TestDocsCommitInThreeCalls"]
_RV_LINE = "    return bool(inp.get(\"agent_id\")) and inp.get(\"agent_type\") == cfg[\"reviewer\"][\"agentType\"]"
M += [
    ("X01", "審查代理：拿掉判斷（一律當主工作階段，回到 A2a 的誤判）", H + "iw_state.py", _RV_LINE, "    return False", RVW),
    ("X02", "審查代理：強度比錯欄位（比主工作階段的規定）", H + "iw_guard.py",
     "    if effort is not None and effort != rv[\"effort\"]:", "    if effort is not None and effort != ST.required_model(st, ctx.cfg)[1]:", RVW),
    ("X03", "審查代理：其他子代理也放寬（只看有沒有 agent_id）", H + "iw_state.py", _RV_LINE, "    return bool(inp.get(\"agent_id\"))", RVW),
    ("X04", "審查代理：不看 agent_id（--agent 開的主工作階段也當審查代理）", H + "iw_state.py", _RV_LINE,
     "    return inp.get(\"agent_type\") == cfg[\"reviewer\"][\"agentType\"]", RVW),
    ("X05", "審查代理：模型不比", H + "iw_guard.py", "    if model is not None and model != need_model:", "    if False:", RVW),
    ("X06", "審查代理：強度不比", H + "iw_guard.py", "    if effort is not None and effort != rv[\"effort\"]:", "    if False:", RVW),
    ("X07", "審查代理：強度與模型算進主工作階段的心跳（信裡「中途是否切換」會寫「是」）", H + "iw_guard.py",
     "        effort = model = None", "        pass", RVW),
    ("X08", "審查代理：它的呼叫也會觸發「啟動」", H + "iw_guard.py",
     "        _reviewer_gate(effort, model, approved_models, ctx)\n",
     "        _reviewer_gate(effort, model, approved_models, ctx)\n        ctx.effects.append((\"activate\", {\"effort\": effort, \"model\": model}))\n", RVW),
    ("X09", "審查代理：hook 照舊讀主工作階段的模型", H + "iw_events.py",
     "            inp[\"_observed_model\"] = ST.reviewer_model(inp)", "            pass", RVW),
    ("X10", "審查代理：agent_id、session_id 不驗格式（拼得出別的路徑）", H + "iw_state.py",
     "    if not tp or not _ID_RE.match(sid) or not _ID_RE.match(aid):", "    if not tp:", RVW),
    ("X11", "文件那一筆：暫存區是空的時候不給正確做法（回到舊訊息）", H + "iw_guard.py",
     "        if in_merge and docs_ok and not ctx.git.staged_files(cdir):", "        if False:", DOC3),
    ("X12", "文件那一筆：暫存區是空的也准", H + "iw_guard.py",
     "            files = \" \".join(ctx.cfg[\"docsFollowupFiles\"])\n            raise Block(", "            return\n            raise Block(", DOC3),
    ("X13", "log 不記 agent_id 有沒有值", H + "iw_events.py",
     "                        \"agent_has_id\": bool(inp.get(\"agent_id\")),", "                        \"agent_id_\": bool(inp.get(\"agent_id\")),", RVW),
    ("X14", "信的等級：審查代理的暫停沒有白話原因", H + "iw_notify.py", "    elif reason == \"reviewer\":", "    elif False:", RVW),
]

# ---- G8B（G 系列）：台銀黃金被擋 → 國際換算估算序列＋本機停止硬打。規格第 5 節點名的四個是 G01（估算寫進台銀的歷史檔）、
# G02～G04／G23（拿掉「估算」標示：卡片、歷史點、趨勢、位置各一個路徑）、G05（連續被擋後仍每輪打）、G06（取值時刻錯開）；其餘是這一段的每條新規則。
GEST = ["scripts/test_gold_estimate.py"]
FRESH = ["scripts/test_freshness_js.py"]
APAGE = ["scripts/test_analysis_page_js.py"]
DASHE = DASH + ["-k", "TestDashboardWhenGoldIsEstimated"]
F_ = "scripts/fetch_data.py"
M += [
    ("G01", "估算寫進台銀的歷史檔（save_history 不擋估算的點）", F_,
     "    if asset.get(\"type\") != \"gold_est\" and any(str(p.get(\"dateSource\") or \"\").startswith(\"estimate\") for p in points):",
     "    if False:", GEST),
    ("G02", "拿掉估算標示：卡上那一行沒有「國際換算估算」字樣", "js/app.js",
     "    var h = '<div class=\"est-line\"><span class=\"est-tag\">國際換算估算</span> ';",
     "    var h = '<div class=\"est-line\"><span class=\"est-tag\"></span> ';", DASHE),
    ("G03", "拿掉估算標示：歷史點的 dateSource 寫成一般的 Yahoo 與盤中", F_,
     "    pt = {\"d\": dg, \"c\": round(price, 4), \"dateSource\": \"estimate\" if final else \"estimate-intraday\",",
     "    pt = {\"d\": dg, \"c\": round(price, 4), \"dateSource\": \"yahoo\" if final else \"intraday\",", GEST),
    ("G04", "拿掉估算標示：趨勢不寫算在估算序列上", "scripts/analyze.py",
     "    t.update({\"series\": \"estimate\", \"seriesId\": est.get(\"id\"), \"label\": \"國際換算估算\", \"botThrough\": last,",
     "    t.update({\"seriesId\": est.get(\"id\"), \"botThrough\": last,", GEST),
    ("G05", "停止硬打：連續被擋之後仍每輪打", F_,
     "    if n < BOT_BACKOFF_AFTER:\n        return True, None", "    if True:\n        return True, None", GEST),
    ("G06", "金價與匯率取值時刻錯開也算（拿掉時刻差檢查，前一天的匯率配今天的金價）", F_,
     "    if skew > float(cfg[\"maxSkewMinutes\"]):", "    if False:", GEST),
    ("G07", "點的日期用程式的執行時間（不是報價時刻）", F_,
     "    dg, dx = tg.strftime(\"%Y-%m-%d\"), tx.strftime(\"%Y-%m-%d\")", "    dg = dx = now_tpe().strftime(\"%Y-%m-%d\")", GEST),
    ("G08", "停止硬打：降頻中週末也試", F_,
     "    if now.weekday() >= 5:\n        return False, head", "    if False:\n        return False, head", GEST),
    ("G09", "停止硬打：成功不歸零", F_,
     "    if succeeded:\n        return {\"blockedRuns\": 0,", "    if False:\n        return {\"blockedRuns\": 0,", GEST),
    ("G10", "校正係數改成每輪重算（不用寫死的值）", F_,
     "    grams = grams_per_troy_ounce()\n    old = load_history(asset[\"id\"])",
     "    grams = grams_per_troy_ounce()\n    cfg[\"calibration\"] = estimate_calibration(cfg, load_history(asset[\"estimateOf\"]))[0]\n    old = load_history(asset[\"id\"])",
     GEST),
    ("G11", "估算畫成獨立的卡", "js/app.js", "      if (a.estimateOf) return;                  // G8B", "      if (false) return;                  // G8B", DASHE),
    ("G12", "首屏多抓估算的日線檔（估算兩項也各抓一個）", "js/app.js",
     "      if (latest.assets[id].estimateOf) return;  // G8B", "      if (false) return;  // G8B", DASHE),
    ("G13", "前端的切換門檻寫成 >=（落後 1 個交易日就切）", "js/freshness.js",
     "                   typeof out.behind === 'number' && out.behind > gate && (est.points || 0) > 1;",
     "                   typeof out.behind === 'number' && out.behind >= gate && (est.points || 0) > 1;", FRESH),
    ("G14", "前端的交易日把週末也算進去", "js/freshness.js", "      if (w !== 0 && w !== 6) n++;", "      n++;", FRESH),
    ("G15", "Python 的交易日把週末也算進去（前後端不一致）", "scripts/analyze.py",
     "        if d.weekday() < 5:\n            n += 1", "        if True:\n            n += 1", GEST),
    ("G16", "報告不濾估算（失敗警告、觀察、燈號表、排行、快照多兩列）", "scripts/report.py",
     "    latest = without_estimates(latest or read_json(", "    latest = (latest or read_json(", GEST),
    ("G17", "趨勢替估算自己也算一筆", "scripts/analyze.py",
     "        if a.get(\"estimateOf\"):\n            continue\n", "        if False:\n            continue\n", GEST),
    ("G18", "錯誤訊息改回怪雲端的 IP", F_,
     "                    last_err = \"台銀要求瀏覽器驗證（回傳驗證頁），程式過不了，本輪不再重試。\"",
     "                    last_err = \"台銀擋下了這次連線（回傳機器人驗證頁）。雲端主機的 IP 常被這樣阻擋，本輪不再重試。\"", GEST),
    ("G19", "狀態列把估算算進計數", "js/app.js",
     "    var s = { ok: (s0.ok || 0) - (ests.length - estBad.length), error: (s0.error || 0) - estBad.length,",
     "    var s = { ok: (s0.ok || 0), error: (s0.error || 0) - estBad.length,", DASHE),
    ("G20", "失敗時 lastGood 不帶當時的掛牌時間", F_,
     "            \"quoteTime\": src.get(\"quoteTime\"),", "            \"quoteTime\": None,", GEST),
    ("G21", "主數字不寫沿用哪一天的牌告", "js/app.js",
     "'<div class=\"card-change\" style=\"color:var(--error)\">更新失敗 · 沿用 ' + esc(shortDay(a.lastGood.date)) + ' 牌告' +",
     "'<div class=\"card-change\" style=\"color:var(--error)\">更新失敗' +", DASHE),
    ("G22", "分析頁總覽也替估算畫一列", "js/analysis.js",
     "    var ids = Object.keys((latest && latest.assets) || {}).filter(function (id) { return !latest.assets[id].estimateOf; });",
     "    var ids = Object.keys((latest && latest.assets) || {});", APAGE + ["-k", "TestOverviewWithGoldEstimate"]),
    ("G23", "拿掉估算標示：位置不寫算在估算序列上", "js/card-analysis.js",
     "      (est ? '算在國際換算估算的序列上（台銀 ' + (est.lastDay || '—') + ' 之後沒有新牌告；估算不是台銀牌告）。' : '');",
     "      '';", DASHE),
    ("G24", "估算的現價沒有把切換門檻抄進 latest.json（前端讀不到就永遠不切）", F_,
     "        \"switchAfterTradingDays\": cfg[\"switchAfterTradingDays\"],\n", "", GEST),
    ("G25", "Python 的切換門檻寫成 >=（落後 1 個交易日就切）", "scripts/analyze.py",
     "    if behind is None or behind <= int(gold_est.get(\"switchAfterTradingDays\", 1)):",
     "    if behind is None or behind < int(gold_est.get(\"switchAfterTradingDays\", 1)):", GEST),
    # Codex 第 1 輪（兩條 P1）
    ("G26", "估算失敗那一輪的紀錄不帶 estimateOf（會被當成獨立標的列出來）", F_,
     "    if asset.get(\"estimateOf\"):\n        # G8B（Codex 第 1 輪）：估算失敗的那一輪也要帶著",
     "    if False:\n        # G8B（Codex 第 1 輪）：估算失敗的那一輪也要帶著", GEST),
    ("G27", "合併程式的替代紀錄不帶 estimateOf（雲端還沒抓過的那幾輪）", "scripts/merge_latest.py",
     "    if asset.get(\"estimateOf\"):\n        # G8B（Codex 第 1 輪）：國際換算估算剛加進來",
     "    if False:\n        # G8B（Codex 第 1 輪）：國際換算估算剛加進來", GEST),
    ("G28", "估算檔讀壞時悄悄退回台銀的舊序列（不寫錯誤、不記進 problems）", "scripts/analyze.py",
     "    if est_err:\n        t = trend_of([])", "    if False:\n        t = trend_of([])", GEST),
    # Codex 第 2 輪（一條 P1）
    ("G29", "前端切換多要求台銀這一輪失敗（筆電成功後關機就永遠不切，跟趨勢不一致）", "js/freshness.js",
     "    out.switched = est.status === 'ok' && typeof gate === 'number' &&",
     "    out.switched = a.status !== 'ok' && est.status === 'ok' && typeof gate === 'number' &&", FRESH),
]

MUTATIONS =[m[:5] + (NARROW.get(m[0], m[5]),) for m in M]
BASELINES = [("guard", GUARD), ("shell", SHELL), ("config", CONFIG), ("prepush", PREPUSH), ("flow", FLOW), ("verify", VERIFY),
             ("receive", RECEIVE), ("backfill", BACKFILL), ("year", YEAR), ("theme", THEME), ("dashboard", DASH),
             ("aspects", ASPECTS), ("plain", PLAIN), ("analyze", ANALYZE),
             ("goldest", GEST), ("freshness", FRESH), ("analysispage", APAGE)]


# ================================================================================================
# 停點 MUT1：功能類突變的純資料清單（scripts/mutations_feature/<段>.json）
#
# 接收模式的包不收 scripts/mutations/（第一層），自動駕駛也寫不到它，所以功能類突變以前只能先放 mutations_pending/、驗收機不跑，
# 等下一個一般模式段手動併進來。MUT1 起寫成純資料（JSON）放在不在保護範圍的 scripts/mutations_feature/，這裡在載入時讀進來、
# 接在 MUTATIONS 後面，驗收機當天就跑得到。只能是資料、不能是程式：這個檔是在驗收機的程序裡載入的，放程式碼等於讓包裡的程式改判定。
#
# 兩種讀法（說明見 docs/AUTOPILOT.md「接收模式段的突變」；Cowork 裁決 04，2026-11-29）：
#   分支那一份（這個檔就在 <倉庫>/scripts/mutations/ 底下）：嚴格。任何一筆讀不懂、資料夾裡有不是 <段>.json 的東西、錨點打在保護範圍、
#     main 上已有的一筆被刪或被改，整個載入失敗（驗收機紅），不跳過。倉庫根有 .git 才跟 main 比（突變的副本沒有 .git，只驗格式）。
#   main 那一份（驗收機「跟 main 比」把 main 上的這個檔寫到結果資料夾再載入）：從目前資料夾（＝checkout）的 git 讀 main 上的清單，
#     讓「跟 main 比」兩邊都含功能類突變；讀不到就當沒有、不丟錯——那幾種情況分支那一份一定載入失敗（有測試成對釘住）。
# ================================================================================================
import fnmatch as _fnmatch
import hashlib as _hashlib
import json as _json
import os as _os
import re as _re
import subprocess as _subprocess

FEATURE_DIR = "scripts/mutations_feature"
# main 一律寫全名：短名 origin/main 會被同名的標籤或分支蓋過（同 scripts/verify_ci.py 的 MAIN_REF；有測試釘住兩邊一樣）
FEATURE_MAIN_REF = "refs/remotes/origin/main"
FEATURE_KEYS = ("id", "desc", "file", "old", "new", "tests")
# 段名的寫法同 .claude/hooks/iw_common.stage_ok（有測試釘住）；檔名 <段>.json；編號 F-<段>-NN（NN 兩位數），<段> 要等於檔名
_FEATURE_STAGE = r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}"
FEATURE_STAGE_RE = _re.compile(r"^" + _FEATURE_STAGE + r"$")
FEATURE_FILE_RE = _re.compile(r"^(" + _FEATURE_STAGE + r")\.json$")
FEATURE_ID_RE = _re.compile(r"^F-(" + _FEATURE_STAGE + r")-(\d{2})$")
FEATURE_TEST_FILE_RE = _re.compile(r"^scripts/test_[A-Za-z0-9_]+\.py$")
FEATURE_TEST_NAME_RE = _re.compile(r"^[A-Za-z0-9_]+$")
# 錨點檔另外不收的：清單自己；data/（排程每 30 分鐘改它，錨點會漂掉，而既有的一筆又不准改——那一段之後每一段都紅）
FEATURE_ANCHOR_NEVER = (FEATURE_DIR + "/**", "data/**")
# main 上已有的功能類突變只准新增、不准改刪。真的要改（或拿掉）某一筆，只能在一般模式在這裡寫明（這個檔是第一層）：
#     "F-<段>-NN": {"main_sha256": feature_entry_sha256(main 上那一筆的舊內容), "why": "理由"}
# 只有 main 上那一筆的雜湊還等於這個值時才准（改與拿掉都算）；那次修改合併之後 main 換成新內容，這一條就自動失效。
FEATURE_CHANGE_ALLOWED = {}
# 會改變 git 找哪個倉庫、讀哪份設定的環境變數，下 git 之前拿掉（同 .claude/hooks/iw_common.SAFE_GIT_ENV_DROP；有測試釘住）
_FEATURE_GIT_ENV_DROP = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_NAMESPACE",
                         "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG", "GIT_CONFIG_GLOBAL",
                         "GIT_CONFIG_SYSTEM", "GIT_CONFIG_COUNT", "GIT_EXEC_PATH", "GIT_PREFIX")


class FeatureMutationError(Exception):
    """功能類突變的清單讀不懂、錨點打在保護範圍、或改刪了 main 上已有的：整個載入失敗（驗收機紅）。"""


def _feature_glob(rel, patterns):
    """同 .claude/hooks/iw_common.glob_match 與 scripts/verify_ci.glob_match（不分大小寫；* 與結尾的 /**；有測試釘住三份一樣）。"""
    rel = rel.lower()
    for pat in patterns:
        pat = pat.lower()
        if pat.endswith("/**"):
            base = pat[:-3]
            if rel == base or rel.startswith(base + "/"):
                return True
        elif _fnmatch.fnmatchcase(rel, pat):
            return True
    return False


def feature_config(root):
    """保護清單從倉庫的 .claude/autopilot/config.json 讀（不另寫一份）。讀不到、讀不懂、缺欄位＝丟錯。"""
    path = _os.path.join(root, ".claude", "autopilot", "config.json")
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = _json.load(fh)
        for lst in (cfg["tier1"]["paths"], cfg["selfFiles"]["paths"], cfg["verify"]["files"], cfg["verify"]["protected"],
                    cfg["receive"]["neverPaths"], cfg["receive"]["neverNames"]):
            if not isinstance(lst, list) or not all(isinstance(x, str) for x in lst):
                raise TypeError("清單不是一串文字")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise FeatureMutationError("讀不到保護清單（.claude/autopilot/config.json：%s）：沒辦法檢查錨點檔" % e.__class__.__name__)
    return cfg


def feature_anchor_problem(rel, cfg):
    """錨點檔能不能用；可以回 None、不行回一句原因。只能是接收模式的包改得到、排程不會改的檔：寫法與保護範圍跟驗包第 6 條
    （.claude/hooks/iw_receive.path_problem）同一套（有測試釘住：那邊擋的這裡一定擋），再加上 FEATURE_ANCHOR_NEVER。"""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel or ":" in rel:
        return "錨點檔要是相對於倉庫、用正斜線的路徑"
    for seg in rel.split("/"):
        if seg in ("", ".", "..") or seg != seg.rstrip(". ") or any(ord(ch) < 32 for ch in seg):
            return "錨點檔的路徑有空的、點、或結尾是點或空白的一段"
        if _re.match(r"^\.git", seg, _re.I) or _re.search(r"~\d+$", seg):
            return "錨點檔的路徑有 .git 開頭或短檔名（~1）寫法的一段"
    if _feature_glob(rel, cfg["tier1"]["paths"]):
        return "錨點檔在第一層"
    if _feature_glob(rel, cfg["selfFiles"]["paths"]):
        return "錨點檔是自動駕駛自己的檔"
    if _feature_glob(rel, cfg["verify"]["files"]):
        return "錨點檔是驗收機的檔"
    if _feature_glob(rel, cfg["verify"]["protected"]):
        return "錨點檔在驗收機保護的範圍"
    if _feature_glob(rel, cfg["receive"]["neverPaths"]):
        return "錨點檔是接收模式一律不收的檔"
    if rel.split("/")[-1].lower() in [n.lower() for n in cfg["receive"]["neverNames"]]:
        return "錨點檔的檔名是接收模式一律不收的"
    if _feature_glob(rel, [FEATURE_ANCHOR_NEVER[0]]):
        return "錨點檔不可以是功能類突變的清單自己"
    if _feature_glob(rel, [FEATURE_ANCHOR_NEVER[1]]):
        return "錨點檔不可以在 data/（排程會改它）"
    return None


def _feature_tests_problem(tests, root):
    """測試參數：每一個要嘛是 scripts/test_<英數底線>.py（檔案要在），要嘛是 -k 後面接一個名稱（英數底線）。其他一律不收。"""
    if not isinstance(tests, list) or not all(isinstance(t, str) for t in tests):
        return "tests 要是一串文字"
    i = 0
    while i < len(tests):
        t = tests[i]
        if t == "-k":
            if i + 1 >= len(tests) or not FEATURE_TEST_NAME_RE.match(tests[i + 1]):
                return "-k 後面要接一個測試名稱（英數字與底線）"
            i += 2
            continue
        if not FEATURE_TEST_FILE_RE.match(t):
            return "測試參數只准 scripts/test_*.py 與「-k 名稱」（%s）" % t[:60]
        if not _os.path.isfile(_os.path.join(root, *t.split("/"))):
            return "測試檔不存在（%s）" % t
        i += 1
    return None


def _feature_entry(e, stage, root, cfg):
    """一筆 → ((編號, 說明, 檔案, 原文, 改成, [測試參數…]), None)；不行回 (None, 原因)。"""
    if not isinstance(e, dict) or sorted(e) != sorted(FEATURE_KEYS):
        return None, "每一筆要剛好有 %s 這六個欄位" % "、".join(FEATURE_KEYS)
    mid, desc, rel, old, new = e["id"], e["desc"], e["file"], e["old"], e["new"]
    m = FEATURE_ID_RE.match(mid) if isinstance(mid, str) else None
    if not m:
        return None, "編號要寫成 F-<段>-NN（NN 是兩位數）"
    if m.group(1) != stage:
        return None, "編號 %s 的段名跟檔名（%s.json）不一樣" % (mid, stage)
    if not isinstance(desc, str) or not desc.strip():
        return None, "%s：說明要是不空白的文字" % mid
    why = feature_anchor_problem(rel, cfg)
    if why:
        return None, "%s：%s（%s）" % (mid, why, rel if isinstance(rel, str) else "?")
    path = _os.path.join(root, *rel.split("/"))
    if _os.path.islink(path) or not _os.path.isfile(path):
        return None, "%s：錨點檔不存在（%s）" % (mid, rel)
    one = isinstance(old, str) and isinstance(new, str)
    many = (isinstance(old, list) and isinstance(new, list) and len(old) == len(new) > 0
            and all(isinstance(x, str) for x in old + new))
    if not (one or many):
        return None, "%s：原文與改成要都是一段文字，或都是一樣長的一串文字" % mid
    why = _feature_tests_problem(e["tests"], root)
    if why:
        return None, "%s：%s" % (mid, why)
    if many:
        old, new = tuple(old), tuple(new)
    return (mid, desc, rel, old, new, list(e["tests"])), None


def _feature_pairs(items):
    out = {}
    for k, v in items:
        if k in out:
            raise ValueError("重複的鍵「%s」" % k)
        out[k] = v
    return out


def _feature_no_constant(name):
    raise ValueError("不收 %s" % name)


# JSON 字串裡的跳脫：\ 加一個字，或 \uXXXX。由左往右不重疊地找，「\\u0041」會先吃掉 \\（一個反斜線），後面的 u0041 是普通的字。
_FEATURE_ESCAPE_RE = _re.compile(rb"\\(u([0-9a-fA-F]{4})|.)", _re.S)


def feature_parse(data):
    """bytes → 解析後的 JSON。嚴格：UTF-8、不收 BOM、不收 \\u 跳脫（控制字元除外）、不收重複的鍵、不收 NaN／Infinity。
    讀不懂丟 ValueError（UnicodeDecodeError 也是）。不收 \\u 跳脫是為了讓原文就等於內容：Python 的 json.dump 預設把中文寫成
    \\uXXXX，那樣寫的名稱，公開檔的具名字串掃描、驗包與寄信前的掃描都只看原文、比不到（驗收審查第 1 輪）。"""
    if data.startswith(b"\xef\xbb\xbf"):
        raise ValueError("不收 BOM")
    for m in _FEATURE_ESCAPE_RE.finditer(data):
        if m.group(2) is not None and int(m.group(2), 16) >= 0x20:
            raise ValueError("不收 \\u 跳脫（中文等直接寫；json.dump 要加 ensure_ascii=False）")
    text = data.decode("utf-8")
    return _json.loads(text, object_pairs_hook=_feature_pairs, parse_constant=_feature_no_constant)


def feature_name_problems(names):
    """資料夾裡的檔名只差大小寫＝不行（Windows 放不下兩個，合併之後筆電那一份會一直少一個）。回傳原因的清單。"""
    seen, out = {}, []
    for n in names:
        k = n.lower()
        if k in seen:
            out.append("%s 與 %s 的檔名只差大小寫" % (seen[k], n))
        else:
            seen[k] = n
    return out


def feature_entry_sha256(e):
    """一筆的內容雜湊（例外清單用）：排序鍵、緊湊寫法、UTF-8 的 JSON 的 SHA-256。"""
    text = _json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _hashlib.sha256(text.encode("utf-8")).hexdigest()


def _feature_is_repo_root(root):
    """root 自己是不是 git 倉庫的根：.git 是資料夾（一般的倉庫）或檔（worktree）都算。不往上層找（Cowork 裁決 04）。"""
    return _os.path.exists(_os.path.join(root, ".git"))


def _feature_git(root, args):
    """在 root 下 git、回 (結束碼, 輸出的位元組)。拿掉會改指向的環境變數、不准臨時去遠端抓物件、有逾時；叫不起來回 (1, b"")。"""
    env = dict((k, v) for k, v in _os.environ.items()
               if k not in _FEATURE_GIT_ENV_DROP and not k.startswith("GIT_CONFIG_KEY_") and not k.startswith("GIT_CONFIG_VALUE_"))
    env["GIT_NO_LAZY_FETCH"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        p = _subprocess.run(["git"] + list(args), cwd=root, stdout=_subprocess.PIPE, stderr=_subprocess.PIPE, env=env, timeout=60)
    except (OSError, _subprocess.SubprocessError):
        return 1, b""
    return p.returncode, p.stdout


def feature_main_entries(root, main_ref=None):
    """main 上同一個資料夾裡的每一筆：{編號: 那一筆的內容}（依檔名、檔裡的順序）。讀不到 main、或 main 上的清單讀不懂＝丟錯。"""
    ref = main_ref or FEATURE_MAIN_REF
    rc, _out = _feature_git(root, ["rev-parse", "-q", "--verify", ref + "^{commit}"])
    if rc != 0:
        raise FeatureMutationError("讀不到 main（%s）：沒辦法確認 main 上已有的功能類突變有沒有被刪改" % ref)
    rc, out = _feature_git(root, ["ls-tree", "-z", "--full-tree", ref, "--", FEATURE_DIR + "/"])
    if rc != 0:
        raise FeatureMutationError("讀不到 main 上的 %s" % FEATURE_DIR)
    try:
        recs = [r for r in out.decode("utf-8").split("\0") if r]
    except UnicodeDecodeError:
        raise FeatureMutationError("main 上的 %s 的檔名讀不懂" % FEATURE_DIR)
    names, entries = [], {}
    for rec in recs:
        meta, _tab, path = rec.partition("\t")
        name = path.rsplit("/", 1)[-1]
        if meta.split()[:2] not in (["100644", "blob"], ["100755", "blob"]) or not FEATURE_FILE_RE.match(name):
            raise FeatureMutationError("main 上的 %s 裡有不是 <段>.json 的東西（%s）" % (FEATURE_DIR, name))
        names.append(name)
        rc, blob = _feature_git(root, ["show", "--no-textconv", "%s:%s" % (ref, path)])
        try:
            data = feature_parse(blob) if rc == 0 else None
        except ValueError:
            data = None
        if not isinstance(data, list) or not all(isinstance(x, dict) and isinstance(x.get("id"), str) for x in data):
            raise FeatureMutationError("main 上的 %s 讀不懂" % path)
        for x in data:
            entries[x["id"]] = x
    bad = feature_name_problems(names)
    if bad:
        raise FeatureMutationError("main 上的 %s：%s" % (FEATURE_DIR, "；".join(bad)))
    return entries


def feature_compare(branch, main, allowed=None):
    """main 上的每一筆（以編號為準），分支上要有六個欄位的值都相等的一筆（解析後相等：空白、鍵的順序不算改）。回傳問題的清單。"""
    allowed = FEATURE_CHANGE_ALLOWED if allowed is None else allowed
    problems = []
    for mid in sorted(main):
        ok = allowed.get(mid)
        if isinstance(ok, dict) and ok.get("main_sha256") == feature_entry_sha256(main[mid]):
            continue
        cur = branch.get(mid)
        if cur is None:
            problems.append("main 上已有的 %s 在這裡不見了（功能類突變只准新增）" % mid)
        elif cur != main[mid]:
            problems.append("main 上已有的 %s 被改了（功能類突變只准新增）" % mid)
    return problems


def load_feature_mutations(root, base_ids, cfg=None, main_ref=None, allowed=None):
    """分支那一份：讀 <root>/scripts/mutations_feature/*.json（嚴格）。回傳 (突變清單, 說明)；任何一處不對都丟 FeatureMutationError。
    <root>/.git 在才跟 main 比；突變的副本沒有 .git，只驗格式、不往上層找倉庫（Cowork 裁決 04 第 2 件）。"""
    ref = main_ref or FEATURE_MAIN_REF
    folder = _os.path.join(root, *FEATURE_DIR.split("/"))
    names = []
    if _os.path.lexists(folder):
        if _os.path.islink(folder) or not _os.path.isdir(folder):
            raise FeatureMutationError("%s 要是一個資料夾" % FEATURE_DIR)
        names = sorted(_os.listdir(folder))
    if names and cfg is None:
        cfg = feature_config(root)
    problems, out, raw, seen = list(feature_name_problems(names)), [], {}, set(base_ids)
    for name in names:
        path = _os.path.join(folder, name)
        m = FEATURE_FILE_RE.match(name)
        if not m or _os.path.islink(path) or not _os.path.isfile(path):
            problems.append("%s/%s：這個資料夾只准放 <段>.json（純資料）" % (FEATURE_DIR, name))
            continue
        try:
            with open(path, "rb") as fh:
                data = feature_parse(fh.read())
        except OSError as e:
            problems.append("%s：讀不到（%s）" % (name, e.__class__.__name__))
            continue
        except ValueError as e:
            problems.append("%s：讀不懂（%s）" % (name, str(e)[:80]))
            continue
        if not isinstance(data, list) or not data:
            problems.append("%s：最外層要是一串、至少一筆" % name)
            continue
        for i, e in enumerate(data):
            if isinstance(e, dict) and isinstance(e.get("id"), str):
                raw[e["id"]] = e
            rec, why = _feature_entry(e, m.group(1), root, cfg)
            if why:
                problems.append("%s 第 %d 筆：%s" % (name, i + 1, why))
                continue
            if rec[0] in seen:
                problems.append("%s 第 %d 筆：編號 %s 重複" % (name, i + 1, rec[0]))
                continue
            seen.add(rec[0])
            out.append(rec)
    info = {"files": names, "count": len(out)}
    if _feature_is_repo_root(root):
        main = feature_main_entries(root, ref)
        problems += feature_compare(raw, main, allowed)
        info["main"] = "跟 main 比過（%s，main 上 %d 筆）" % (ref, len(main))
    else:
        info["main"] = "沒有比（倉庫根沒有 .git，例如突變的副本）：只驗格式"
    if problems:
        raise FeatureMutationError("功能類突變的清單（%s）整個不載入：%s" % (FEATURE_DIR, "；".join(problems)))
    return out, info


def feature_main_mutations(cwd=None, main_ref=None):
    """main 那一份（驗收機「跟 main 比」把 main 上的這個檔寫到結果資料夾再載入）：從目前資料夾的 git 讀 main 上的清單，
    讓「跟 main 比」兩邊都含功能類突變（Cowork 裁決 04 第 1 件，乙）。不丟錯、任何例外都一樣：讀不到就當沒有——這一份是 main 上
    放行過的程式，丟錯會讓之後每一次驗收都紅；那幾種情況分支那一份一定載入失敗（有測試成對釘住）。目前資料夾的根沒有 .git 就直接
    回空的，不讓 git 往上層找。"""
    try:
        cwd = cwd or _os.getcwd()
        ref = main_ref or FEATURE_MAIN_REF
        if not _feature_is_repo_root(cwd):
            return [], {"files": [], "count": 0, "main": "main 那一份：目前資料夾的根沒有 .git，當沒有"}
        entries = feature_main_entries(cwd, ref)
        out = []
        for e in entries.values():
            old, new = e["old"], e["new"]
            if isinstance(old, list):
                old, new = tuple(old), tuple(new)
            out.append((e["id"], e["desc"], e["file"], old, new, list(e["tests"])))
    except Exception as e:                                         # noqa: B902
        return [], {"files": [], "count": 0, "main": "main 那一份：讀不到 main 上的清單（%s），當沒有" % e.__class__.__name__}
    return out, {"files": [], "count": len(out), "main": "main 那一份：從目前資料夾讀 %s 上的清單，%d 筆" % (ref, len(out))}


def _features_here():
    """這個檔就在 <倉庫>/scripts/mutations/ 底下＝分支那一份（嚴格）；不是＝main 那一份（從目前資料夾讀 main 上的清單）。"""
    here = _os.path.dirname(_os.path.abspath(__file__))
    if _os.path.basename(here) == "mutations" and _os.path.basename(_os.path.dirname(here)) == "scripts":
        return load_feature_mutations(_os.path.dirname(_os.path.dirname(here)), [m[0] for m in MUTATIONS])
    return feature_main_mutations()


# ---- 停點 MUT1（Y 系列）：上面讀法的每一條規則一組「改壞→紅」。錨點就在這個檔裡，所以每個原文都含引號或換行——這裡的字面寫法
# （\"、\n）跟原文不一樣，原文在檔裡才剛好出現一次（run_mutations.py --check-anchors 會核）。測試在 scripts/test_autopilot_mutations.py。
MF_ = "scripts/mutations/autopilot_mutations.py"
FEATMUT = ["scripts/test_autopilot_mutations.py"]
FEATSCAN = FEATMUT + ["-k", "TestTheRealListIsReadAndScanned"]
FEATDOCS = FEATMUT + ["-k", "TestDocsSayIt"]
MUTATIONS += [
    ("Y01", "讀法：讀不懂就略過（有問題的那幾筆丟掉、其餘照收）", MF_,
     "    if problems:\n        raise FeatureMutationError(\"功能類突變的清單（", "    if False:\n        raise FeatureMutationError(\"功能類突變的清單（", FEATMUT),
    ("Y02", "錨點檔：在第一層也收", MF_, "    if _feature_glob(rel, cfg[\"tier1\"][\"paths\"]):", "    if False:", FEATMUT),
    ("Y03", "資料夾裡不是 <段>.json 的東西（.py、README、子資料夾）不管", MF_,
     "        if not m or _os.path.islink(path) or not _os.path.isfile(path):\n            problems.append(\"%s/%s：這個資料夾只准放",
     "        if False:\n            problems.append(\"%s/%s：這個資料夾只准放", FEATMUT),
    ("Y04", "只准新增：main 上有的被刪了不管", MF_,
     "        if cur is None:\n            problems.append(\"main 上已有的 %s 在這裡不見了",
     "        if False:\n            problems.append(\"main 上已有的 %s 在這裡不見了", FEATMUT),
    ("Y05", "只准新增：main 上有的被改了不管", MF_,
     "        elif cur != main[mid]:\n            problems.append(", "        elif False:\n            problems.append(", FEATMUT),
    ("Y06", "比 main 用短名 origin/main（會被同名的標籤蓋過）", MF_,
     "FEATURE_MAIN_REF = \"refs/remotes/origin/main\"", "FEATURE_MAIN_REF = \"origin/main\"", FEATMUT),
    ("Y07", "讀不到 main（記號不在、git 叫不起來）當成 main 上沒有", MF_,
     "    if rc != 0:\n        raise FeatureMutationError(\"讀不到 main（",
     "    if rc != 0:\n        return {}\n        raise FeatureMutationError(\"讀不到 main（", FEATMUT),
    ("Y08", "編號不看樣式", MF_, "    if not m:\n        return None, \"編號要寫成", "    if False:\n        return None, \"編號要寫成", FEATMUT),
    ("Y09", "編號重複也收", MF_, "            if rec[0] in seen:\n                problems.append(",
     "            if False:\n                problems.append(", FEATMUT),
    ("Y10", "測試參數不看樣式（-p、--failfast、絕對路徑、子資料夾都收）", MF_,
     "        if not FEATURE_TEST_FILE_RE.match(t):\n            return \"測試參數只准", "        if False:\n            return \"測試參數只准", FEATMUT),
    ("Y11", "錨點檔：是自動駕駛自己的檔也收", MF_, "    if _feature_glob(rel, cfg[\"selfFiles\"][\"paths\"]):", "    if False:", FEATMUT),
    ("Y12", "錨點檔：是驗收機的檔（verify.files）也收", MF_, "    if _feature_glob(rel, cfg[\"verify\"][\"files\"]):", "    if False:", FEATMUT),
    ("Y13", "錨點檔：在驗收機保護的範圍（verify.protected）也收", MF_,
     "    if _feature_glob(rel, cfg[\"verify\"][\"protected\"]):", "    if False:", FEATMUT),
    ("Y14", "錨點檔：接收模式一律不收的（neverPaths）也收", MF_, "    if _feature_glob(rel, cfg[\"receive\"][\"neverPaths\"]):", "    if False:", FEATMUT),
    ("Y15", "錨點檔：接收模式一律不收的檔名（neverNames）不擋", MF_,
     "    if rel.split(\"/\")[-1].lower() in [n.lower() for n in cfg[\"receive\"][\"neverNames\"]]:", "    if False:", FEATMUT),
    ("Y16", "錨點檔：是功能類突變的清單自己也收", MF_,
     "    if _feature_glob(rel, [FEATURE_ANCHOR_NEVER[0]]):\n        return \"錨點檔不可以是功能類突變的清單自己\"",
     "    if False:\n        return \"錨點檔不可以是功能類突變的清單自己\"", FEATMUT),
    ("Y17", "錨點檔：在 data/ 也收（排程會改它）", MF_,
     "    if _feature_glob(rel, [FEATURE_ANCHOR_NEVER[1]]):\n        return \"錨點檔不可以在 data/",
     "    if False:\n        return \"錨點檔不可以在 data/", FEATMUT),
    ("Y18", "錨點檔：不存在也收", MF_,
     "    if _os.path.islink(path) or not _os.path.isfile(path):\n        return None, \"%s：錨點檔不存在",
     "    if False:\n        return None, \"%s：錨點檔不存在", FEATMUT),
    ("Y19", "錨點檔：路徑寫法不查（..、反斜線、開頭斜線）", MF_,
     ("    if not isinstance(rel, str) or not rel or rel.startswith(\"/\") or \"\\\\\" in rel or \":\" in rel:",
      "        if seg in (\"\", \".\", \"..\") or seg != seg.rstrip(\". \") or any(ord(ch) < 32 for ch in seg):"),
     ("    if not isinstance(rel, str) or not rel:", "        if False:"), FEATMUT),
    ("Y20", "設定檔讀不到當成沒有保護清單", MF_,
     "        raise FeatureMutationError(\"讀不到保護清單（",
     "        return {\"tier1\": {\"paths\": []}, \"selfFiles\": {\"paths\": []}, \"verify\": {\"files\": [], \"protected\": []}, "
     "\"receive\": {\"neverPaths\": [], \"neverNames\": []}}\n        raise FeatureMutationError(\"讀不到保護清單（", FEATMUT),
    ("Y21", "測試參數：-k 後面不看名稱（* 這類樣式也收）", MF_,
     "            if i + 1 >= len(tests) or not FEATURE_TEST_NAME_RE.match(tests[i + 1]):\n                return \"-k 後面",
     "            if i + 1 >= len(tests):\n                return \"-k 後面", FEATMUT),
    ("Y22", "測試參數：測試檔不存在也收", MF_, "        if not _os.path.isfile(_os.path.join(root, *t.split(\"/\"))):", "        if False:", FEATMUT),
    ("Y23", "每一筆的欄位：多出來或少了也收", MF_,
     "    if not isinstance(e, dict) or sorted(e) != sorted(FEATURE_KEYS):\n        return None, \"每一筆要剛好有",
     "    if not isinstance(e, dict):\n        return None, \"每一筆要剛好有", FEATMUT),
    ("Y24", "編號的段名不必等於檔名", MF_, "    if m.group(1) != stage:\n        return None, \"編號 %s 的段名",
     "    if False:\n        return None, \"編號 %s 的段名", FEATMUT),
    ("Y25", "說明空白或不是文字也收", MF_, "    if not isinstance(desc, str) or not desc.strip():\n        return None, \"%s：說明",
     "    if False:\n        return None, \"%s：說明", FEATMUT),
    ("Y26", "原文與改成的形狀不查（一邊一串、長度不同、不是文字）", MF_,
     "    if not (one or many):\n        return None, \"%s：原文與改成", "    if False:\n        return None, \"%s：原文與改成", FEATMUT),
    ("Y27", "最外層不是一串、或空的一串也收", MF_,
     "        if not isinstance(data, list) or not data:\n            problems.append(\"%s：最外層",
     "        if False:\n            problems.append(\"%s：最外層", FEATMUT),
    ("Y28", "JSON 不嚴格（重複的鍵、NaN 照收）", MF_,
     "    text = data.decode(\"utf-8\")\n    return _json.loads(text, object_pairs_hook=_feature_pairs, parse_constant=_feature_no_constant)",
     "    text = data.decode(\"utf-8\")\n    return _json.loads(text)", FEATMUT),
    ("Y29", "收 BOM", MF_, "    if data.startswith(b\"\\xef\\xbb\\xbf\"):\n        raise ValueError(\"不收 BOM\")",
     "    if False:\n        raise ValueError(\"不收 BOM\")", FEATMUT),
    ("Y30", "例外不比雜湊（寫了編號就准）", MF_,
     "        if isinstance(ok, dict) and ok.get(\"main_sha256\") == feature_entry_sha256(main[mid]):", "        if isinstance(ok, dict):", FEATMUT),
    ("Y31", "例外的雜湊拿分支上的新內容算（不是 main 上的舊內容）", MF_,
     "        if isinstance(ok, dict) and ok.get(\"main_sha256\") == feature_entry_sha256(main[mid]):",
     "        if isinstance(ok, dict) and ok.get(\"main_sha256\") == feature_entry_sha256(branch.get(mid) or {}):", FEATMUT),
    ("Y32", "分支上整個資料夾不見就提早回空的（不跟 main 比）", MF_,
     "    names = []\n    if _os.path.lexists(folder):",
     "    names = []\n    if not _os.path.lexists(folder):\n        return [], {\"files\": [], \"count\": 0, \"main\": \"（資料夾不在）\"}\n"
     "    if _os.path.lexists(folder):", FEATMUT),
    ("Y33", "倉庫根沒有 .git 也去比 main（讓 git 往上層找倉庫）", MF_,
     "    return _os.path.exists(_os.path.join(root, \".git\"))", "    return _feature_git(root, [\"rev-parse\", \"--git-dir\"])[0] == 0", FEATMUT),
    ("Y34", ".git 是檔（worktree）不算倉庫根", MF_,
     "    return _os.path.exists(_os.path.join(root, \".git\"))", "    return _os.path.isdir(_os.path.join(root, \".git\"))", FEATMUT),
    ("Y35", "git 的環境變數沒拿掉（GIT_DIR 指到別的倉庫就讀那邊）", MF_,
     "               if k not in _FEATURE_GIT_ENV_DROP and not k.startswith(\"GIT_CONFIG_KEY_\") and not k.startswith(\"GIT_CONFIG_VALUE_\"))",
     "               if True)", FEATMUT),
    ("Y36", "不在 scripts/mutations/ 底下（驗收機的 main 那一份）也嚴格地讀", MF_,
     "    if _os.path.basename(here) == \"mutations\" and _os.path.basename(_os.path.dirname(here)) == \"scripts\":", "    if True:", FEATMUT),
    ("Y37", "清單資料夾的路徑寫錯（什麼都沒讀到）", MF_,
     "FEATURE_DIR = \"scripts/mutations_feature\"", "FEATURE_DIR = \"scripts/mutation_feature\"", FEATMUT),
    ("Y38", "比 main 的開關永遠關（從不比）", MF_,
     "    if _feature_is_repo_root(root):\n        main = feature_main_entries(root, ref)", "    if False:\n        main = feature_main_entries(root, ref)", FEATMUT),
    ("Y39", "公開檔的隱私掃描不收新資料夾", "scripts/test_autopilot_config.py",
     "    files += sorted(\"scripts/mutations_feature/\" + os.path.basename(p) for p in glob.glob(os.path.join(HERE, \"mutations_feature\", \"*\")))\n",
     "", FEATSCAN),
    ("Y40", "清單的說明寫進一個擋字串（詞拆開拼寫在這裡）", "scripts/mutations_feature/MUT1.json",
     '"desc": "分析頁頁尾的固定聲明少了「未經回測驗證」"', '"desc": "分析頁頁尾的固定聲明少了「未經回測驗證」（' + BANNED_WORDS[0] + '）"', FEATSCAN),
    ("Y41", "AGENTS.md 第 5 點拿掉功能類突變那一句", "AGENTS.md",
     "`scripts/mutations_feature/` 的突變同樣不得減少或被改，Codex 看到刪改標 P1。", "", FEATDOCS),
    ("Y42", "驗包把新資料夾當成一律不收（neverPaths 多一項）", ".claude/autopilot/config.json",
     "\".gitattributes\", \".gitmodules\"],", "\".gitattributes\", \".gitmodules\", \"scripts/mutations_feature/**\"],",
     RECEIVE + ["-k", "test_feature_mutation_list_is_not_blocked"]),
    ("Y43", "main 那一份不讀 main 上的清單（一律回空的）", MF_, "        entries = feature_main_entries(cwd, ref)\n", "        entries = {}\n", FEATMUT),
    ("Y44", "main 那一份不看目前資料夾的根有沒有 .git（讓 git 往上層找）", MF_,
     "        if not _feature_is_repo_root(cwd):\n            return [], {\"files\": [], \"count\": 0, \"main\": \"main 那一份：目前資料夾的根沒有",
     "        if False:\n            return [], {\"files\": [], \"count\": 0, \"main\": \"main 那一份：目前資料夾的根沒有", FEATMUT),
    ("Y45", "main 那一份讀不到就丟錯（不是回空的）", MF_,
     "        return [], {\"files\": [], \"count\": 0, \"main\": \"main 那一份：讀不到 main 上的清單",
     "        raise\n        return [], {\"files\": [], \"count\": 0, \"main\": \"main 那一份：讀不到 main 上的清單", FEATMUT),
    ("Y46", "分支那一份：main 上的清單讀不懂當成沒有", MF_,
     "            raise FeatureMutationError(\"main 上的 %s 讀不懂\" % path)", "            continue", FEATMUT),
    ("Y47", "main 那一份去讀這個檔上兩層的資料夾（不是目前資料夾）", MF_,
     "        return load_feature_mutations(_os.path.dirname(_os.path.dirname(here)), [m[0] for m in MUTATIONS])\n    return feature_main_mutations()",
     "        return load_feature_mutations(_os.path.dirname(_os.path.dirname(here)), [m[0] for m in MUTATIONS])\n"
     "    return feature_main_mutations(_os.path.dirname(_os.path.dirname(here)))", FEATMUT),
    # Y48：讀法不收 \u 跳脫之後，這個突變在「載入定義檔」那一步就失敗（驗收機的執行器與「跟 main 比」也是）。殺它的是
    # test_the_real_definitions_load（測試檔先接住載入的錯、由那一條寫出來；驗收機 0d6102d 那一次測試檔在載入時就當掉、一條都沒算到）
    ("Y48", "清單的說明用 \\u 跳脫寫進一個擋字串（原文掃描看不到；讀法不收 \\u 跳脫，整個載入失敗）", "scripts/mutations_feature/MUT1.json",
     '"desc": "換匯助手的固定說明少了「未經實盤驗證」那一句"',
     '"desc": "換匯助手的固定說明少了「未經實盤驗證」那一句（' + "".join("\\u%04x" % ord(c) for c in BANNED_WORDS[0]) + '）"', FEATSCAN),
    ("Y49", "測試參數不是一串文字也收", MF_,
     "    if not isinstance(tests, list) or not all(isinstance(t, str) for t in tests):\n        return \"tests 要是一串文字\"",
     "    if False:\n        return \"tests 要是一串文字\"", FEATMUT),
    ("Y50", "非 UTF-8 的位元組換掉照收（不是讀不懂）", MF_, "    text = data.decode(\"utf-8\")\n", "    text = data.decode(\"utf-8\", \"replace\")\n", FEATMUT),
    ("Y51", "檔名只差大小寫的兩個檔也收", MF_, "        if k in seen:\n            out.append(\"%s 與 %s 的檔名只差大小寫",
     "        if False:\n            out.append(\"%s 與 %s 的檔名只差大小寫", FEATMUT),
    ("Y52", "清單資料夾本身是檔也收", MF_,
     "        if _os.path.islink(folder) or not _os.path.isdir(folder):\n            raise FeatureMutationError(\"%s 要是一個資料夾\"",
     "        if False:\n            raise FeatureMutationError(\"%s 要是一個資料夾\"", FEATMUT),
    ("Y53", "main 上的清單資料夾裡有不是 <段>.json 的東西（別的檔、捷徑、資料夾）也收", MF_,
     "        if meta.split()[:2] not in ([\"100644\", \"blob\"], [\"100755\", \"blob\"]) or not FEATURE_FILE_RE.match(name):",
     "        if False:", FEATMUT),
    # 驗收審查第 1 輪（必改 1、建議 3）
    ("Y54", "收 \\u 跳脫（Python 預設的 json.dump 寫出來的中文，原文掃描比不到）", MF_,
     "        if m.group(2) is not None and int(m.group(2), 16) >= 0x20:\n            raise ValueError(\"不收 \\\\u 跳脫",
     "        if False:\n            raise ValueError(\"不收 \\\\u 跳脫", FEATMUT),
    ("Y55", "錨點檔：.git 開頭與短檔名（~1）的路徑也收", MF_,
     "        if _re.match(r\"^\\.git\", seg, _re.I) or _re.search(r\"~\\d+$\", seg):", "        if False:", FEATMUT),
]
BASELINES += [("featuremut", FEATMUT)]


FEATURE_MUTATIONS, FEATURE_INFO = _features_here()
MUTATIONS += FEATURE_MUTATIONS
