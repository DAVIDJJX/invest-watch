/*
 * ask.js — 分析分頁最下面的「請 Claude 分析」（AI1）
 *
 * 這一支只做三件事，而且都是使用者按了按鈕才做（開頁不抓任何東西）：
 *   1. 讀取：從【私人】倉庫讀 ai/config.json（有哪些大腦、每月幾次）與 ai/index.json（最近的報告），
 *      再讀公開的 data/latest.json 拿標的清單，畫出表單。
 *   2. 送出：把一筆要求寫進私人倉庫的 ai/inbox/<編號>.json（用原本就有的 Storage.saveFile，金鑰不用多開任何權限）。
 *      私人倉庫的 workflow 被這一次寫入觸發，在那邊呼叫 Claude API（範本：docs/ai-workflow.example.yml）。
 *   3. 等結果：每隔一段時間讀一次 ai/reports/<編號>.json，讀到就顯示；等太久就照實說，不假裝還在算。
 *
 * 誠實與隱私（測試釘住；對照組見 scripts/mutations_feature/AI1.json）：
 *   * 這一支不呼叫 Claude API、不碰金鑰（不讀 Storage.getPat）；模型代號不進畫面，只顯示設定檔裡的名稱。
 *   * 報告是別人寫的文字：一律先跳脫再排版，只認「## 標題」與「- 條列」兩種寫法。
 *   * 報告少了哪一段、出現不該有的字眼、被截斷、沒有回答、失敗、被拒絕，都照結果檔寫的原樣標出來。
 *   * 風險報酬比是私人 workflow 裡的程式算的（scripts/ai_report.py），這裡只顯示，標「使用者輸入」。
 *   * 寫入之前先確認倉庫是私人的（Storage.testConnection）；commit 訊息固定幾個字，不帶代號。
 *   * 頁尾那一句固定聲明照樣出現在每一份報告下面。
 */
(function (global) {
  'use strict';

  var CONFIG_FILE = 'ai/config.json';
  var INDEX_FILE = 'ai/index.json';
  var INBOX_DIR = 'ai/inbox/';
  var REPORT_DIR = 'ai/reports/';
  var LATEST_URL = 'data/latest.json';
  var COMMIT_MESSAGE = 'ai 要求';                    // 固定這幾個字：不帶代號、不帶任何數字
  var POLL_SECONDS = 20;                             // 每隔幾秒讀一次結果
  var POLL_MAX = 36;                                 // 最多讀幾次（36 次 × 20 秒＝12 分鐘），超過就說等太久
  var QUESTION_MAX = 200;                            // 跟 scripts/ai_report.py 的 QUESTION_MAX 一樣（測試釘住）
  var SYMBOL_MAX = 24;
  var OTHER = '__symbol';
  var FOOTER = '以上為量化整理，未經回測驗證，不構成投資建議。';
  var CLASSES = [['stock', '個股'], ['index_etf', '指數型 ETF'], ['bond_etf', '債券 ETF'], ['commodity', '商品'],
                 ['crypto', '加密貨幣'], ['fx', '匯率'], ['index', '指數']];
  var JOB_TEXT = {
    sending: '確認倉庫是私人的、寫入要求中…',
    waiting: '已送出，等私人倉庫的 workflow 算完（通常一到三分鐘）',
    timeout: '等太久了，這一頁不再自動讀',
    error: '沒有送出'
  };

  var schedule = function (fn, ms) { return global.setTimeout(fn, ms); };

  function esc(s) {
    return String(s === null || s === undefined ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function isNum(x) { return typeof x === 'number' && isFinite(x); }
  function num(x, nd) { return isNum(x) ? x.toLocaleString('zh-TW', { minimumFractionDigits: 0, maximumFractionDigits: nd }) : '—'; }

  /* 編號：UTC 的日期-時間-六個隨機字元。照編號排序就是照時間排序。 */
  function randomSuffix() {
    var chars = 'abcdefghijklmnopqrstuvwxyz0123456789', out = '', buf = new Uint8Array(6);
    global.crypto.getRandomValues(buf);
    for (var i = 0; i < 6; i++) out += chars.charAt(buf[i] % chars.length);
    return out;
  }
  function newId(date, suffix) {
    var d = date || new Date();
    return '' + d.getUTCFullYear() + pad(d.getUTCMonth() + 1) + pad(d.getUTCDate()) + '-' +
           pad(d.getUTCHours()) + pad(d.getUTCMinutes()) + pad(d.getUTCSeconds()) + '-' + (suffix || randomSuffix());
  }
  /* 台北時間的月份（每月次數照台北的月份算，跟 scripts/ai_report.py 一樣） */
  function monthKey(date) {
    var d = new Date((date || new Date()).getTime() + 8 * 3600 * 1000);
    return d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1);
  }

  function priceOrNull(text, name, errors) {
    var t = String(text === null || text === undefined ? '' : text).trim();
    if (!t) return null;
    var v = Number(t);
    if (!isFinite(v) || v <= 0) { errors.push(name + '要是大於 0 的數字'); return null; }
    return v;
  }

  /* 表單的值 → 要求檔。回 { ok, errors, request }；規則跟 scripts/ai_report.py 的 validate_request 一樣，那一邊才是最後把關的。 */
  function buildRequest(values, config, id, now) {
    var v = values || {}, errors = [], target = null;
    if (v.target === OTHER) {
      var sym = String(v.symbol || '').trim();
      if (!sym || sym.length > SYMBOL_MAX || !/^[A-Za-z0-9.^=\-]+$/.test(sym) || !/[A-Za-z0-9]/.test(sym)) {
        errors.push('代號格式不對：只接受英數字與 . ^ = -，最長 ' + SYMBOL_MAX + ' 字');
      }
      var cls = String(v.assetClass || '');
      if (!CLASSES.some(function (c) { return c[0] === cls; })) errors.push('請選類別');
      var er = String(v.expenseRatio === null || v.expenseRatio === undefined ? '' : v.expenseRatio).trim(), erValue = null;
      if (er) {
        var e = Number(er);
        if (!isFinite(e) || e < 0 || e > 20) errors.push('費用率要是 0 到 20 的數字（百分比／年）'); else erValue = String(e);
      }
      target = { kind: 'symbol', symbol: sym, assetClass: cls, expenseRatio: erValue };
    } else if (v.target && /^[a-z0-9_]{1,40}$/.test(String(v.target))) {
      target = { kind: 'listed', id: String(v.target) };
    } else {
      errors.push('請選要看的標的');
    }
    var brains = (config && config.brains) || [];
    var brain = String(v.brain || (config && config.defaultBrain) || '');
    if (!brains.some(function (b) { return b && b.key === brain; })) errors.push('請選大腦');
    var stop = priceOrNull(v.stopPrice, '停損價', errors), goal = priceOrNull(v.targetPrice, '目標價', errors);
    if ((stop === null) !== (goal === null) && !errors.some(function (x) { return x.indexOf('大於 0') >= 0; })) {
      errors.push('停損價與目標價要嘛兩個都填、要嘛兩個都不填');
    }
    var q = String(v.question === null || v.question === undefined ? '' : v.question).trim();
    if (q.length > QUESTION_MAX || /[\r\n]/.test(q)) errors.push('問題要是一行、最多 ' + QUESTION_MAX + ' 個字');
    if (errors.length) return { ok: false, errors: errors, request: null };
    return { ok: true, errors: [], request: { version: 1, id: id, requestedAt: (now || new Date()).toISOString(), target: target,
                                              brain: brain, stopPrice: stop, targetPrice: goal, question: q } };
  }

  /* 報告的文字：先跳脫，再只認兩種寫法——「## 標題」變小標、「- 」開頭變條列；其他都是一般段落。 */
  function renderReportText(text) {
    var out = [], list = [];
    function flush() {
      if (!list.length) return;
      out.push('<ul>' + list.map(function (x) { return '<li>' + x + '</li>'; }).join('') + '</ul>');
      list = [];
    }
    String(text === null || text === undefined ? '' : text).split(/\r?\n/).forEach(function (line) {
      var t = line.trim();
      if (!t) { flush(); return; }
      if (t.indexOf('## ') === 0) { flush(); out.push('<h4>' + esc(t.slice(3)) + '</h4>'); return; }
      if (t.indexOf('- ') === 0) { list.push(esc(t.slice(2))); return; }
      flush();
      out.push('<p>' + esc(t) + '</p>');
    });
    flush();
    return out.join('');
  }

  function riskRewardHtml(rr) {
    if (!rr) return '';
    var h = '<p id="ask-rr"><b>風險報酬比</b>（程式算的；兩個價位是你輸入的，標籤：' + esc(rr.label || '使用者輸入') + '）：';
    if (isNum(rr.ratio)) {
      h += '<b>' + esc(num(rr.ratio, 2)) + '</b>。現價 ' + esc(num(rr.price, 4)) + '（' + esc(rr.priceDate || '—') + '）到目標價 ' +
           esc(num(rr.targetPrice, 4)) + ' 是 +' + esc(num(rr.upPct, 2)) + '%，到停損價 ' + esc(num(rr.stopPrice, 4)) + ' 是 −' + esc(num(rr.downPct, 2)) + '%。';
    } else {
      h += esc(rr.reason || '資料不足') + '（停損價 ' + esc(num(rr.stopPrice, 4)) + '、目標價 ' + esc(num(rr.targetPrice, 4)) + '）';
    }
    return h + '</p>';
  }

  function datesHtml(d) {
    if (!d) return '';
    var names = { market: '行情日期', marketUpdatedAt: '行情更新', analysisGeneratedAt: '分析產生', analysisLastRun: '分析上次執行',
                  adhocRunDate: '試算執行日', adhocGeneratedAt: '試算產生' };
    var parts = Object.keys(names).filter(function (k) { return d[k]; }).map(function (k) { return names[k] + ' ' + esc(d[k]); });
    return parts.length ? '<p class="muted" id="ask-dates">資料時間：<span class="date">' + parts.join('</span>；<span class="date">') + '</span></p>' : '';
  }

  /* 一份結果（完成、被截斷、沒有回答、失敗、沒有送出都走這裡）。 */
  function renderReport(rep) {
    if (!rep) return '<p class="warn">讀不到這一份結果。</p>';
    var brain = rep.brain || {}, usage = rep.usage || {};
    var h = '<h3>' + esc(rep.targetLabel || '—') + '　<span class="muted">' + esc(rep.statusText || rep.status || '') + '</span></h3>';
    h += '<p class="muted">大腦：' + esc(brain.label || '—') + '；送出 <span class="date">' + esc(rep.requestedAt || '—') +
         '</span>；寫好 <span class="date">' + esc(rep.finishedAt || '—') + '</span>' +
         (isNum(usage.inputTokens) ? '；這一次用量：輸入 ' + esc(num(usage.inputTokens, 0)) + '、輸出 ' + esc(num(usage.outputTokens, 0)) + ' token' : '') +
         (isNum(usage.monthCalls) ? '；這個月第 ' + esc(usage.monthCalls) + ' 次' + (isNum(usage.monthlyLimit) ? '（上限 ' + esc(usage.monthlyLimit) + '）' : '') : '') + '</p>';
    if (rep.question) h += '<p class="muted">你的問題：' + esc(rep.question) + '</p>';
    h += datesHtml(rep.dataDates);
    if (rep.status !== 'done') h += '<p class="warn" id="ask-reason">' + esc(rep.statusText || '沒有完成') + '：' + esc(rep.reason || '沒有說明原因') + '</p>';
    if ((rep.flaggedWords || []).length) {
      h += '<p class="warn" id="ask-flagged">這份報告裡出現了規則不准用的字眼：' + esc(rep.flaggedWords.join('、')) +
           '。那是 Claude 沒有照規則寫，不是本站的判斷；請只把它當成一段文字來讀。</p>';
    }
    if ((rep.missingSections || []).length) {
      h += '<p class="warn" id="ask-missing">這份報告少了這幾段：' + esc(rep.missingSections.join('、')) + '</p>';
    }
    h += riskRewardHtml(rep.riskReward);
    if (rep.report) h += '<div id="ask-report-text">' + renderReportText(rep.report) + '</div>';
    h += '<p class="muted">這份報告只列事實與要考慮的點，決定權在你。日誌讀了這幾個檔：' + esc((rep.journalFiles || []).join('、') || '沒有') + '</p>';
    h += '<p class="muted" id="ask-footer">' + esc(FOOTER) + '</p>';
    return h;
  }

  function option(value, text, selected) {
    return '<option value="' + esc(value) + '"' + (selected ? ' selected' : '') + '>' + esc(text) + '</option>';
  }

  function renderForm(s) {
    var cfg = s.config, v = s.form || {}, brains = cfg.brains || [];
    var month = (s.index && s.index.month) || {}, used = month.key === monthKey(s.now) && isNum(month.calls) ? month.calls : 0;
    var h = '<p id="ask-usage">這個月已用 <b>' + esc(used) + '</b>／' + esc(cfg.monthlyCalls) + ' 次（次數寫在私人倉庫的 ' + esc(CONFIG_FILE) +
            '；API 真的回了才算一次）。</p>';
    h += '<div id="ask-form">';
    h += '<p><label>標的 <select id="ask-target">' + (s.assets || []).map(function (a) { return option(a.id, a.name, v.target === a.id); }).join('') +
         option(OTHER, '其他代號（不在清單上）', v.target === OTHER) + '</select></label></p>';
    h += '<p class="muted">選「其他代號」時才用得到下面三格：<label>代號 <input type="text" id="ask-symbol" maxlength="' + SYMBOL_MAX + '" value="' + esc(v.symbol || '') + '"></label>　' +
         '<label>類別 <select id="ask-class">' + CLASSES.map(function (c) { return option(c[0], c[1], v.assetClass === c[0]); }).join('') + '</select></label>　' +
         '<label>費用率（%／年，選填）<input type="text" id="ask-expense" value="' + esc(v.expenseRatio || '') + '"></label></p>';
    h += '<p><label>大腦 <select id="ask-brain">' + brains.map(function (b) { return option(b.key, b.label, (v.brain || cfg.defaultBrain) === b.key); }).join('') + '</select></label></p>';
    h += '<p><label>停損價（選填）<input type="number" step="any" min="0" id="ask-stop" value="' + esc(v.stopPrice || '') + '"></label>　' +
         '<label>目標價（選填）<input type="number" step="any" min="0" id="ask-goal" value="' + esc(v.targetPrice || '') + '"></label>　' +
         '<span class="muted">兩個都填才會算風險報酬比；價位只用你填的，Claude 不會自己生價位。</span></p>';
    h += '<p><label>想問的一句話（選填，最多 ' + QUESTION_MAX + ' 字）<br><input type="text" id="ask-question" maxlength="' + QUESTION_MAX + '" style="width: min(100%, 520px)" value="' + esc(v.question || '') + '"></label></p>';
    h += '<p><button type="button" id="ask-send"' + (s.job && (s.job.status === 'sending' || s.job.status === 'waiting') ? ' disabled' : '') +
         '>送出（會用掉這個月的一次，並把日誌全文送給 Claude API）</button></p>';
    h += '<div id="ask-msg">' + (s.formErrors && s.formErrors.length ? '<p class="warn">沒有送出：' + s.formErrors.map(esc).join('；') + '</p>' : '') + '</div>';
    h += '</div>';
    return h;
  }

  function renderJob(job) {
    if (!job) return '';
    var h = '<div id="ask-job" data-status="' + esc(job.status) + '"><p class="' + (job.status === 'error' || job.status === 'timeout' ? 'warn' : 'muted') + '">' +
            esc(JOB_TEXT[job.status] || job.status);
    if (job.status === 'waiting') h += '；已經讀了 ' + esc(job.polls || 0) + ' 次，每 ' + POLL_SECONDS + ' 秒讀一次。編號 ' + esc(job.id);
    if (job.status === 'timeout') {
      h += '：讀了 ' + esc(job.polls) + ' 次還沒有結果（編號 ' + esc(job.id) + '）。請到私人倉庫的 Actions 看 ai-analyze 這一次有沒有跑、有沒有失敗；' +
           '結果出來之後，按上面的「讀取」就會出現在清單裡。';
    }
    if (job.status === 'error') h += '：' + esc(job.reason || '');
    if (job.note) h += '<br><span class="muted">' + esc(job.note) + '</span>';
    return h + '</p></div>';
  }

  function renderHistory(index) {
    var rows = (index && index.reports) || [];
    if (!rows.length) return '<p class="muted" id="ask-history-empty">還沒有任何報告。</p>';
    var h = '<h3>最近的報告</h3><table id="ask-history"><thead><tr><th>送出時間</th><th>標的</th><th>大腦</th><th>狀態</th><th></th></tr></thead><tbody>';
    rows.forEach(function (r) {
      var ok = /^[0-9]{8}-[0-9]{6}-[a-z0-9]{6}$/.test(String(r.id || ''));
      h += '<tr><td class="date">' + esc(r.requestedAt || r.id || '—') + '</td><td>' + esc(r.targetLabel || '—') + '</td><td>' + esc(r.brainLabel || '—') +
           '</td><td>' + esc(r.statusText || r.status || '—') + '</td><td>' +
           (ok ? '<button type="button" class="ask-open" data-id="' + esc(r.id) + '">看報告</button>' : '—') + '</td></tr>';
    });
    return h + '</tbody></table>';
  }

  function render(state) {
    var s = state || { status: 'idle' };
    var h = '<h2>請 Claude 分析（AI1）</h2>';
    h += '<p class="muted">選一個標的、選大腦，送出之後大約一到三分鐘會有一份白話的報告：它會讀網站算好的數字，也會讀你私人倉庫裡的家庭投資日誌。' +
         '計算在你自己的私人倉庫的 Actions 裡跑，金鑰、日誌與報告都只在私人倉庫；這一頁按了才去讀寫，不寫進任何公開檔。報告只列事實與要考慮的點。</p>';
    h += '<p><button type="button" id="ask-load">讀取設定與最近的報告（從私人倉庫）</button>　<span id="ask-status" class="muted"></span></p>';
    if (s.status === 'loading') {
      h += '<p class="muted">讀取中…</p>';
    } else if (s.status === 'error') {
      h += '<p class="warn" id="ask-error">讀不到：' + esc(s.reason || '') + '</p>';
    } else if (s.status === 'unset') {
      h += '<p id="ask-unset"><b>未設定</b>　<span class="muted">' + esc(s.reason || '') + '</span></p>';
    } else if (s.status === 'noconfig') {
      h += '<p id="ask-noconfig"><b>還沒設定</b>　<span class="muted">' + esc(s.reason || '') + '</span></p>';
    } else if (s.status === 'ready') {
      h += renderForm(s) + renderJob(s.job);
      if (s.report) h += '<div id="ask-report">' + renderReport(s.report) + '</div>';
      h += renderHistory(s.index);
    }
    return h;
  }

  function readForm(root) {
    function val(id) { var el = root.querySelector('#' + id); return el ? el.value : ''; }
    return { target: val('ask-target'), symbol: val('ask-symbol'), assetClass: val('ask-class'), expenseRatio: val('ask-expense'),
             brain: val('ask-brain'), stopPrice: val('ask-stop'), targetPrice: val('ask-goal'), question: val('ask-question') };
  }

  function configProblem(cfg) {
    if (!cfg || typeof cfg !== 'object') return '私人倉庫裡還沒有 ' + CONFIG_FILE + '；設定步驟見 docs/ANALYSIS.md 的 5.15';
    var brains = cfg.brains;
    if (!Array.isArray(brains) || !brains.length || !brains.every(function (b) { return b && typeof b.key === 'string' && typeof b.label === 'string'; })) {
      return CONFIG_FILE + ' 讀到了，但 brains（大腦清單）的格式不對';
    }
    if (!isNum(cfg.monthlyCalls)) return CONFIG_FILE + ' 讀到了，但沒有寫 monthlyCalls（每月最多幾次）';
    return '';
  }

  function listedAssets(latest) {
    var assets = (latest && latest.assets) || {};
    return Object.keys(assets).filter(function (id) { return assets[id] && !assets[id].estimateOf; })
      .map(function (id) { return { id: id, name: assets[id].name || id }; });
  }

  function fetchJSON(url) {
    return global.fetch(url, { cache: 'no-cache' }).then(function (res) {
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    });
  }

  /* 掛到一個區塊上。回控制器：load／send／poll／open 都回 Promise（測試直接呼叫；按鈕只是呼叫它們）。 */
  function mount(section, deps) {
    var d = deps || {};
    var S = function () { return d.storage || global.Storage; };
    var L = function () { return d.lock || global.Lock; };
    var getJSON = d.fetchJSON || fetchJSON;
    var clock = d.now || function () { return new Date(); };
    var state = { status: 'idle' };

    function setState(next) { state = next; state.now = clock(); section.innerHTML = render(state); wire(); }
    function patch(extra) {
      var next = {};
      Object.keys(state).forEach(function (k) { next[k] = state[k]; });
      Object.keys(extra).forEach(function (k) { next[k] = extra[k]; });
      if (state.status === 'ready' && section.querySelector('#ask-form') && !extra.form) next.form = readForm(section);   // 重畫不要清掉使用者打到一半的字
      setState(next);
    }

    function loadAll() {
      setState({ status: 'loading' });
      return S().loadFile(CONFIG_FILE).then(function (c) {
        if (c.reason === 'not-github') { setState({ status: 'unset', reason: '本機模式或還沒貼同步金鑰：到設定頁開啟雲端同步後再讀' }); return; }
        var problem = configProblem(c.data);
        if (problem) { setState({ status: 'noconfig', reason: problem }); return; }
        return Promise.all([S().loadFile(INDEX_FILE), getJSON(LATEST_URL)]).then(function (all) {
          setState({ status: 'ready', config: c.data, index: all[0].data || { reports: [] }, assets: listedAssets(all[1]), job: state.job, report: state.report });
        });
      }).catch(function (e) { setState({ status: 'error', reason: e && e.message }); });
    }

    function load() {
      return new Promise(function (resolve) {
        if (!S() || !L()) { setState({ status: 'error', reason: '這一頁沒有載到 storage.js／lock.js' }); resolve(); return; }
        L().gate(function () { S().init().then(loadAll).then(resolve, resolve); });
      });
    }

    function refreshIndex() {
      return S().loadFile(INDEX_FILE).then(function (r) { if (r.data) patch({ index: r.data }); }).catch(function () { /* 清單讀不到不影響已經顯示的報告 */ });
    }

    function poll() {
      var job = state.job;
      if (!job || job.status !== 'waiting') return Promise.resolve();
      return S().loadFile(REPORT_DIR + job.id + '.json').then(function (r) {
        if (r.data) {
          patch({ job: null, report: r.data });
          return refreshIndex();
        }
        return next(null);
      }).catch(function (e) { return next('這一次讀取失敗（' + (e && e.message) + '），下一次再讀'); });
      function next(note) {
        var polls = (job.polls || 0) + 1;
        if (polls >= POLL_MAX) { patch({ job: { status: 'timeout', id: job.id, polls: polls } }); return; }
        patch({ job: { status: 'waiting', id: job.id, polls: polls, note: note } });
        schedule(poll, POLL_SECONDS * 1000);
      }
    }

    function send() {
      if (state.status !== 'ready') return Promise.resolve();
      var values = readForm(section), now = clock();
      var built = buildRequest(values, state.config, newId(now, d.suffix ? d.suffix() : null), now);
      if (!built.ok) { patch({ form: values, formErrors: built.errors }); return Promise.resolve(); }
      var id = built.request.id;
      patch({ form: values, formErrors: [], job: { status: 'sending', id: id }, report: null });
      return S().testConnection().then(function () {
        return S().saveFile(INBOX_DIR + id + '.json', built.request, COMMIT_MESSAGE);
      }).then(function () {
        patch({ job: { status: 'waiting', id: id, polls: 0 } });
        schedule(poll, POLL_SECONDS * 1000);
      }).catch(function (e) { patch({ job: { status: 'error', id: id, reason: e && e.message } }); });
    }

    function open(id) {
      if (!/^[0-9]{8}-[0-9]{6}-[a-z0-9]{6}$/.test(String(id || ''))) return Promise.resolve();
      return S().loadFile(REPORT_DIR + id + '.json').then(function (r) {
        patch({ report: r.data || null, job: r.data ? state.job : { status: 'error', id: id, reason: '讀不到這一份報告' } });
        var box = section.querySelector('#ask-report');
        if (box && box.scrollIntoView) box.scrollIntoView();
      }).catch(function (e) { patch({ job: { status: 'error', id: id, reason: e && e.message } }); });
    }

    function wire() {
      var b = section.querySelector('#ask-load');
      if (b) b.addEventListener('click', load);
      var sd = section.querySelector('#ask-send');
      if (sd) sd.addEventListener('click', send);
      Array.prototype.forEach.call(section.querySelectorAll('.ask-open'), function (btn) {
        btn.addEventListener('click', function () { open(btn.getAttribute('data-id')); });
      });
    }

    setState({ status: 'idle' });
    return { load: load, send: send, poll: poll, open: open, state: function () { return state; } };
  }

  function boot() {
    var section = global.document.getElementById('ask');
    return section ? mount(section) : null;
  }

  global.AskClaude = {
    boot: boot, mount: mount, render: render, renderReport: renderReport, renderReportText: renderReportText,
    buildRequest: buildRequest, newId: newId, monthKey: monthKey, listedAssets: listedAssets, configProblem: configProblem,
    POLL_SECONDS: POLL_SECONDS, POLL_MAX: POLL_MAX, QUESTION_MAX: QUESTION_MAX, OTHER: OTHER, FOOTER: FOOTER,
    CONFIG_FILE: CONFIG_FILE, INDEX_FILE: INDEX_FILE, INBOX_DIR: INBOX_DIR, REPORT_DIR: REPORT_DIR, COMMIT_MESSAGE: COMMIT_MESSAGE,
    _setScheduler: function (fn) { schedule = fn; }
  };
})(window);
