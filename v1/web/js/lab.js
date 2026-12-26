/* pi-love v1 · 算法调试台（独立桌面控制台）
 * - 仅管理员数据：/api/me 判定 is_admin 后才请求 /api/admin/lab/*
 * - 无构建、无外网、无 inline handler；所有动态文本转义
 * - 可单独在 Node 中加载（无 document 时不自动启动）用于自测
 */
(function (root) {
  'use strict';

  var SECTIONS = [
    { id: 'profile', label: '画像', nav: '画像', hint: '公开摘要 / 原始答案 / 维度表' },
    { id: 'match', label: '匹配', nav: '匹配', hint: 'plan 参数 / 候选 / 内部打分展开' },
    { id: 'conversations', label: '会话', nav: '会话', hint: 'consent / dynamics / features / 消息' },
    { id: 'extract', label: '抽取', nav: '抽取', hint: '单日抽取只读预览（不落库）' },
    { id: 'params', label: '参数与维度', nav: '参数与维度', hint: 'config / dimensions / gate labels / outcomes' }
  ];
  var SECTION_IDS = ['profile', 'match', 'conversations', 'extract', 'params'];
  var OUTCOME_ORDER = ['processed', 'skipped_no_messages', 'skipped_not_effective', 'frozen', 'failed'];
  var OUTCOME_LABELS = {
    processed: '已处理',
    skipped_no_messages: '无新消息 · 跳过',
    skipped_not_effective: '未双方同意 · 不抽取',
    frozen: '已撤回 · 冻结',
    failed: '处理失败'
  };
  var EXPECTATION_LABELS = { open: '顺其自然', friend_only: '只交朋友', romance_only: '期待发展关系' };
  var REASON_LABELS = {
    conversation_not_effective: '会话尚未双方有效同意，不抽取',
    day_outside_window: '日期不在结算窗口（T-7..T-1）内',
    no_eligible_messages: '当天没有符合条件的消息'
  };
  var CONFIG_HINTS = {
    min_conf_short: '短期条目进入画像的最低置信度',
    min_conf_long: '长期条目进入画像的最低置信度',
    min_long_days: '长期层所需最少观测日数',
    alpha_long: '长期层更新步长',
    alpha_mid: '中期层更新步长',
    half_life_short: '短期层半衰期（天）',
    lambda_c: '契合项 C 的价值权重 λ_c',
    lambda_v: '价值观项权重 λ_v',
    tau_compat: '兼容/契合阈值 τ',
    lambda_k: '互补项 K 的权重 λ_k',
    pi_min: 'π（相近权重）下限',
    pi_max: 'π（相近权重）上限',
    floor_presence: '存在感下限',
    opacity_floor: '卡片透明度地板',
    w_a7: 'A7 权重',
    w_l7: 'L7 权重',
    w_recency: 'recency 权重',
    w_mutual: 'mutual 权重',
    w_silent: 'silent 权重',
    grace_days: '宽限期天数',
    grace_presence: '宽限期存在感',
    recency_tau_days: 'recency 时间常数（天）',
    unconsented_presence: '未生效会话的默认存在感',
    default_opacity: '默认卡片透明度'
  };

  /* ============================================================
   * small helpers
   * ============================================================ */
  function esc(value) {
    return String(value === null || value === undefined ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function isObj(v) { return v !== null && typeof v === 'object'; }
  function isAuthError(e) { return !!e && (e.status === 401 || e.status === 403); }
  function fmtNum(v, digits) {
    if (digits === undefined) digits = 3;
    if (v === null || v === undefined || v === '') return '—';
    var n = Number(v);
    if (!isFinite(n)) return '—';
    return n.toFixed(digits);
  }
  function fmtDbg(v) {
    if (v === null || v === undefined) return '—';
    if (typeof v === 'number') return isFinite(v) ? String(v) : String(v);
    if (typeof v === 'boolean') return v ? 'true' : 'false';
    if (isObj(v)) return pretty(v);
    return String(v);
  }
  function fmtBool(v) { return v === true ? '是' : v === false ? '否' : '—'; }
  function pretty(v) {
    if (v === undefined) return 'undefined';
    try { var s = JSON.stringify(v, null, 2); return s === undefined ? String(v) : s; } catch (e) { return String(v); }
  }
  function clamp01(v) {
    var n = Number(v);
    if (!isFinite(n)) return 0;
    return Math.max(0, Math.min(1, n));
  }
  function pctWidth(v) { return (clamp01(v) * 100).toFixed(1) + '%'; }
  function bar(v, extra) {
    return '<span class="lab-bar' + (extra ? ' ' + extra : '') + '"><span style="width:' + pctWidth(v) + ';"></span></span>';
  }
  function numBar(v, digits, extra) {
    return '<span class="lab-numval">' + bar(v, extra) + '<span class="lab-numval__n">' + esc(fmtNum(v, digits)) + '</span></span>';
  }
  function chip(text, tone) {
    return '<span class="lab-chip lab-chip--' + (tone || 'neutral') + '">' + esc(text) + '</span>';
  }
  function chipRow(items, tone) {
    if (!items || !items.length) return '<span class="lab-muted">—</span>';
    return '<div class="lab-chip-row">' + items.map(function (t) { return chip(t, tone); }).join('') + '</div>';
  }
  function loadingBlock(message) {
    return '<div class="lab-state"><span class="lab-spinner" aria-hidden="true"></span>' + esc(message || '正在加载…') + '</div>';
  }
  function errorBox(message, action, label) {
    return '<div class="lab-error-box" role="alert">' + esc(message || '请求没有成功，请稍后再试。') +
      (action ? '<div><button type="button" class="lab-btn lab-btn--soft lab-btn--small" data-action="' + esc(action) + '">' + esc(label || '重试') + '</button></div>' : '') + '</div>';
  }
  function emptyBlock(text, title) {
    return '<div class="lab-state lab-state--bordered">' + (title ? '<div class="lab-state__title">' + esc(title) + '</div>' : '') + esc(text || '暂无数据。') + '</div>';
  }
  function sectionHead(eyebrow, title, sub, extra) {
    return '<div class="lab-section-head"><div><div class="lab-eyebrow">' + esc(eyebrow) + '</div><h1>' + esc(title) + '</h1><p>' + esc(sub) + '</p></div>' + (extra || '') + '</div>';
  }
  function wrapInner(html) { return '<div class="lab-inner">' + html + '</div>'; }

  function activeUserId(state, selected) {
    if (selected) return selected;
    if (state && state.me && state.me.user && state.me.user.id) return state.me.user.id;
    var users = state && Array.isArray(state.users) ? state.users : [];
    return users.length ? users[0].id : '';
  }
  function userLabelOf(u) {
    if (u && typeof u === 'object') return (u.display_name || u.id || '—') + (u.id ? '（' + u.id + '）' : '');
    return String(u === null || u === undefined ? '—' : u);
  }
  function userOptions(state, selectedId, withHints) {
    var users = state && Array.isArray(state.users) ? state.users : [];
    return users.map(function (u) {
      var label = userLabelOf(u);
      if (withHints) {
        if (u.is_admin) label += ' · 管理员';
        if (u.is_seed) label += ' · 种子';
        if (u.onboarding_completed === false) label += ' · 问卷未完成';
        if (u.profile_entries === 0) label += ' · 无画像';
      }
      return '<option value="' + esc(u.id) + '"' + (u.id === selectedId ? ' selected' : '') + '>' + esc(label) + '</option>';
    }).join('');
  }
  function userMap(users) {
    var m = {};
    (Array.isArray(users) ? users : []).forEach(function (u) { if (u && u.id) m[u.id] = u; });
    return m;
  }
  function familiesOf(entries, dimensions) {
    var set = {};
    (Array.isArray(entries) ? entries : []).forEach(function (e) { if (e && e.family) set[e.family] = true; });
    (Array.isArray(dimensions) ? dimensions : []).forEach(function (d) { if (d && d.family) set[d.family] = true; });
    return Object.keys(set).sort();
  }
  function familyOptions(families, selected, allLabel) {
    return '<option value="all"' + (selected === 'all' ? ' selected' : '') + '>' + esc(allLabel || '全部 family') + '</option>' +
      families.map(function (f) { return '<option value="' + esc(f) + '"' + (f === selected ? ' selected' : '') + '>' + esc(f) + '</option>'; }).join('');
  }
  function optionsFrom(list, selected, labelFn) {
    return (Array.isArray(list) ? list : []).map(function (item) {
      var value = item && item.value !== undefined ? item.value : item;
      return '<option value="' + esc(value) + '"' + (value === selected ? ' selected' : '') + '>' + esc(labelFn ? labelFn(item) : String(item)) + '</option>';
    }).join('');
  }

  /* gate reasons: API final returns [{code,label}], older fixtures use strings */
  function gateLabelOf(code) { return code; }
  function normGateReasons(reasons, meta) {
    var labels = (meta && meta.gate_reason_labels && typeof meta.gate_reason_labels === 'object') ? meta.gate_reason_labels : {};
    var arr = Array.isArray(reasons) ? reasons : [];
    return arr.map(function (r) {
      if (r && typeof r === 'object') {
        var c = r.code || r.reason || r.key || '';
        var l = r.label || labels[c] || '';
        return { code: String(c || ''), label: String(l || c || '') };
      }
      var code = String(r);
      var lab = labels[code] || '';
      if (!lab) {
        var keys = Object.keys(labels);
        for (var i = 0; i < keys.length; i++) {
          if (code.indexOf(keys[i] + ':') === 0 || code.indexOf(keys[i] + '(') === 0) { lab = labels[keys[i]]; break; }
        }
      }
      return { code: code, label: String(lab || code) };
    });
  }
  function gateChip(r, tone) {
    var text = r.label && r.label !== r.code ? (r.label + ' · ' + r.code) : (r.code || r.label || '—');
    return '<span class="lab-chip lab-chip--' + (tone || 'fail') + '">' + esc(text) + '</span>';
  }
  function gateChips(reasons, meta, tone) {
    var list = normGateReasons(reasons, meta);
    if (!list.length) return '<span class="lab-muted">—</span>';
    return '<div class="lab-chip-row">' + list.map(function (r) { return gateChip(r, tone || 'fail'); }).join('') + '</div>';
  }
  function excludedText(code, meta) {
    if (!code) return '—';
    if (code === 'not_in_plan') return '通过 gate，但未进入本次 plan';
    if (code === 'no_profile') return '该用户无画像';
    var list = normGateReasons([code], meta);
    var r = list[0];
    return (r && r.label && r.label !== r.code) ? (r.label + '（' + r.code + '）') : String(code);
  }
  function extractReasonText(code) {
    if (!code) return '—';
    var label = REASON_LABELS[code];
    return label ? (label + '（' + code + '）') : String(code);
  }
  function outcomeLabel(code) {
    if (OUTCOME_LABELS[code]) return OUTCOME_LABELS[code];
    return String(code === null || code === undefined ? '—' : code);
  }
  function formatAnswer(a) {
    if (a === null || a === undefined) return '—';
    if (Array.isArray(a)) return a.map(function (x) { return typeof x === 'string' ? x : JSON.stringify(x); }).join('、');
    if (typeof a === 'object') return JSON.stringify(a);
    return String(a);
  }

  /* ============================================================
   * API client（只调用允许的端点；同源 Cookie）
   * ============================================================ */
  function LabApiError(message, code, status) {
    this.name = 'LabApiError';
    this.message = message || '请求没有成功。';
    this.code = code || 'error';
    this.status = status || 0;
  }
  LabApiError.prototype = Object.create(Error.prototype);
  LabApiError.prototype.constructor = LabApiError;

  function request(method, path, body) {
    var fn = root.fetch;
    if (typeof fn !== 'function') return Promise.reject(new LabApiError('当前环境不支持网络请求。', 'network_error', 0));
    var headers = { Accept: 'application/json' };
    var init = { method: method, credentials: 'same-origin', cache: 'no-store', headers: headers };
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    return Promise.resolve().then(function () { return fn.call(root, path, init); }).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        if (text) { try { data = JSON.parse(text); } catch (e) { data = null; } }
        if (!res.ok) {
          var err = (data && data.error) || {};
          var fallback = res.status === 401 ? '请先登录管理员账号。' :
            res.status === 403 ? '需要管理员权限（admin_required）。' :
              res.status === 404 ? '内容不存在。' :
                res.status === 422 ? '参数校验失败。' : '请求没有成功，请稍后再试。';
          throw new LabApiError(err.message || fallback, err.code || ('http_' + res.status), res.status);
        }
        return data === null ? {} : data;
      });
    }, function () {
      throw new LabApiError('网络暂时不可用，请确认本地服务已启动。', 'network_error', 0);
    });
  }

  var api = {
    me: function () { return request('GET', '/api/me'); },
    demoLogin: function (userId) { return request('POST', '/api/auth/demo', { user_id: userId || 'lin' }); },
    logout: function () { return request('POST', '/api/auth/logout'); },
    labMeta: function () { return request('GET', '/api/admin/lab/meta'); },
    labUsers: function () { return request('GET', '/api/admin/lab/users'); },
    labProfile: function (userId) { return request('GET', '/api/admin/lab/profile/' + encodeURIComponent(String(userId))); },
    labRecommendations: function (viewer) { return request('GET', '/api/admin/lab/recommendations?viewer=' + encodeURIComponent(String(viewer))); },
    labConversations: function () { return request('GET', '/api/admin/lab/conversations'); },
    labConversation: function (conversationId) { return request('GET', '/api/admin/lab/conversation/' + encodeURIComponent(String(conversationId))); },
    labExtract: function (conversationId, day) {
      var body = { conversation_id: conversationId };
      if (day) body.day = day;
      return request('POST', '/api/admin/lab/extract', body);
    }
  };

  /* ============================================================
   * state
   * ============================================================ */
  function initialState() {
    return {
      auth: 'loading', /* loading | login | forbidden | ok | boot_error */
      me: null, meta: null, users: [], bootError: null,
      section: 'profile',
      accountError: null, busyAuth: false,
      profile: { userId: '', data: null, loading: false, error: null, family: 'all' },
      match: { viewerId: '', data: null, loading: false, error: null, expanded: {} },
      convList: { data: null, loading: false, error: null, loaded: false },
      conv: { convId: '', data: null, loading: false, error: null, expandedFeatures: {} },
      extract: { convId: '', day: '', result: null, loading: false, error: null },
      params: { family: 'all' }
    };
  }
  function parseLabHash(hash) {
    var raw = String(hash === null || hash === undefined ? '' : hash).replace(/^#\/?/, '').split('?')[0];
    return SECTION_IDS.indexOf(raw) !== -1 ? raw : 'profile';
  }
  function prevDay(day) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(day || ''));
    if (!m) return '';
    var d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
    if (isNaN(d.getTime())) return '';
    d.setUTCDate(d.getUTCDate() - 1);
    var y = d.getUTCFullYear(), mo = String(d.getUTCMonth() + 1).padStart(2, '0'), da = String(d.getUTCDate()).padStart(2, '0');
    return y + '-' + mo + '-' + da;
  }

  /* ============================================================
   * header + auth screens
   * ============================================================ */
  function renderHeader(state) {
    var me = state.me || {};
    var u = me.user || {};
    var meta = state.meta || {};
    if (state.auth === 'ok') {
      var date = meta.logical_date || me.logical_date || '—';
      return '<span class="lab-pill">逻辑日期：' + esc(date) + '</span>' +
        '<span class="lab-pill">当前账号：' + esc(u.display_name || u.id || '管理员') + '（' + esc(u.id || '—') + '）· 管理员</span>' +
        '<a class="lab-btn lab-btn--ghost" href="/">返回用户端</a>' +
        '<button type="button" class="lab-btn lab-btn--ghost" data-action="logout">退出</button>';
    }
    if (state.auth === 'forbidden') {
      var fdate = meta.logical_date || me.logical_date || '—';
      return '<span class="lab-pill">逻辑日期：' + esc(fdate) + '</span>' +
        '<span class="lab-pill">当前账号：' + esc(u.display_name || u.id || '—') + '（' + esc(u.id || '—') + '）· 非管理员</span>' +
        '<a class="lab-btn lab-btn--ghost" href="/#/login">返回主应用</a>' +
        (u.id ? '<button type="button" class="lab-btn lab-btn--ghost" data-action="logout">退出</button>' : '');
    }
    return '<span class="lab-pill">未登录</span><a class="lab-btn lab-btn--ghost" href="/#/login">返回主应用</a>';
  }

  function authActions(state) {
    return '<div class="lab-auth__actions">' +
      '<button type="button" class="lab-btn" data-action="demo-login"' + (state.busyAuth ? ' disabled' : '') + '>' + (state.busyAuth ? '正在登录…' : '以林夏演示登录') + '</button>' +
      '<a class="lab-btn lab-btn--soft" href="/#/login">前往主应用登录页</a>' +
      '<a class="lab-btn lab-btn--soft" href="/">返回用户端</a></div>';
  }
  function renderAuthLoading() {
    return wrapInner('<div class="lab-state"><span class="lab-spinner" aria-hidden="true"></span>正在检查管理员登录状态…</div>');
  }
  function renderLogin(state) {
    var ae = state.accountError ? '<div class="lab-error-box" role="alert">' + esc(state.accountError) + '</div>' : '';
    return wrapInner('<div class="lab-auth">' +
      '<span class="lab-auth__mark" aria-hidden="true">◈</span>' +
      '<h1 class="lab-auth__title">请使用演示管理员账号登录</h1>' +
      '<p class="lab-auth__sub">算法调试台只对管理员开放。当前未登录或登录已过期，<strong>不会请求或显示任何调试数据</strong>。</p>' +
      ae + authActions(state) +
      '<p class="lab-auth__note">「以林夏演示登录」仅用于本地演示环境：以管理员演示账号林夏（lin）一键登录后重新加载本页；也可以前往主应用登录页使用任意管理员账号登录。</p>' +
      '<div class="lab-callout lab-callout--warn"><strong>提示：</strong>调试台包含原始答案、画像数值与置信度、内部匹配数值等管理员调试数据；请勿在用户端展示或对外截图。</div>' +
      '</div>');
  }
  function renderForbidden(state) {
    var me = state.me || {};
    var u = me.user || {};
    var account = u.id ? '<div class="lab-auth__account">当前登录账号：' + esc(u.display_name || u.id) + '（' + esc(u.id) + '）· 非管理员</div>' : '';
    return wrapInner('<div class="lab-auth">' +
      '<span class="lab-auth__mark" aria-hidden="true">◈</span>' +
      '<h1 class="lab-auth__title">当前账号没有管理员权限</h1>' +
      '<p class="lab-auth__sub">算法调试台只对管理员开放。当前账号无权访问，<strong>不会请求或显示任何调试数据</strong>；请退出后改用管理员演示账号登录。</p>' +
      account +
      (state.accountError ? '<div class="lab-error-box" role="alert" style="margin-top:10px;">' + esc(state.accountError) + '</div>' : '') +
      authActions(state) +
      '<p class="lab-auth__note">「以林夏演示登录」会调用管理员演示账号（林夏 / lin）一键登录，仅用于本地演示环境。</p>' +
      '<div class="lab-callout"><strong>权限说明：</strong>所有调试数据只来自 <span class="lab-mono">/api/admin/lab/*</span>；未登录 401、非管理员 403 时本页不渲染任何数据。</div>' +
      '</div>');
  }
  function renderBootError(state) {
    return wrapInner('<div class="lab-auth">' +
      '<span class="lab-auth__mark" aria-hidden="true">◈</span>' +
      '<h1 class="lab-auth__title">调试台加载失败</h1>' +
      '<p class="lab-auth__sub">还没有加载到管理员状态或调试元数据，因此没有显示任何调试数据。</p>' +
      '<div class="lab-error-box" role="alert" style="margin-top:14px;">' + esc(state.bootError || '请求没有成功，请稍后再试。') + '</div>' +
      '<div class="lab-auth__actions"><button type="button" class="lab-btn" data-action="retry-boot">重新加载</button><a class="lab-btn lab-btn--soft" href="/#/login">前往主应用登录页</a><a class="lab-btn lab-btn--soft" href="/">返回用户端</a></div>' +
      '</div>');
  }

  /* ============================================================
   * 01 画像
   * ============================================================ */
  function renderProfile(state) {
    var p = state.profile || {};
    var users = Array.isArray(state.users) ? state.users : [];
    var selected = activeUserId(state, p.userId);
    var meta = state.meta || {};
    var fam = p.family || 'all';
    var data = p.data;
    var entries = (data && data.profile && Array.isArray(data.profile.entries)) ? data.profile.entries : [];
    var families = familiesOf(entries, meta.dimensions);
    var toolbar = '<div class="lab-toolbar">' +
      '<label class="lab-field"><span class="lab-field__label">用户（/lab/users）</span><select class="lab-select" data-select="profile-user"' + (p.loading || !users.length ? ' disabled' : '') + '>' + userOptions(state, selected, true) + '</select></label>' +
      '<label class="lab-field"><span class="lab-field__label">维度 family 过滤</span><select class="lab-select" data-select="profile-family">' + familyOptions(families, fam, '全部 family') + '</select></label>' +
      '<div class="lab-toolbar__spacer"></div>' +
      '<button type="button" class="lab-btn lab-btn--soft lab-btn--small" data-action="retry-section">重新加载</button>' +
      '</div>';
    var head = sectionHead('内部调试数据 · 仅管理员可见', '画像调试', '公开摘要 / 关系预期 / 原始答案 / 维度数值与置信度（仅调试台可见）。');
    var note = '<div class="lab-callout lab-callout--warn"><strong>原始答案、维度数值与 confidence 只在本调试台（管理员）出现。</strong> 用户端只展示公开标签与一句公开摘要。</div>';
    var body = '';
    if (p.loading) {
      body = loadingBlock('正在加载画像调试数据…');
    } else if (p.error) {
      body = errorBox(p.error, 'retry-section', '重试');
    } else if (!users.length) {
      body = emptyBlock('没有可调试的用户（/lab/users 返回空）。');
    } else if (!data) {
      body = emptyBlock('选择上方用户后加载画像调试数据。');
    } else {
      var user = data.user || {};
      var onb = data.onboarding || {};
      var pr = data.profile || {};
      var allEntries = Array.isArray(pr.entries) ? pr.entries : [];
      var shown = allEntries.filter(function (e) { return fam === 'all' || (e && e.family === fam); });
      var answers = Array.isArray(data.answers) ? data.answers.slice().sort(function (a, b) { return String(a.question_id).localeCompare(String(b.question_id)); }) : [];
      var summary = data.public_summary || {};
      var tags = Array.isArray(summary.public_tags) ? summary.public_tags : [];
      var pref = data.matching_preference || {};
      var settled = Array.isArray(data.settled_days) ? data.settled_days : [];
      body += '<div class="lab-grid lab-grid--4">' +
        '<div class="lab-stat"><div class="lab-stat__label">profile.coverage</div><div class="lab-stat__value">' + esc(fmtNum(pr.coverage, 3)) + '</div>' + bar(pr.coverage) + '</div>' +
        '<div class="lab-stat"><div class="lab-stat__label">mean_confidence</div><div class="lab-stat__value">' + esc(fmtNum(pr.mean_confidence, 3)) + '</div>' + bar(pr.mean_confidence, 'lab-bar--conf') + '</div>' +
        '<div class="lab-stat"><div class="lab-stat__label">profile_confidence</div><div class="lab-stat__value">' + esc(fmtNum(pr.profile_confidence, 3)) + '</div>' + bar(pr.profile_confidence, 'lab-bar--conf') + '</div>' +
        '<div class="lab-stat"><div class="lab-stat__label">画像条目 entries</div><div class="lab-stat__value">' + esc(allEntries.length) + '</div><div class="lab-stat__sub">原始答案 ' + esc(answers.length) + ' 条</div></div>' +
        '</div>';
      body += '<section class="lab-card"><div class="lab-card__head"><h2>用户与公开摘要</h2><div class="lab-chip-row">' +
        (user.is_admin ? chip('管理员', 'accent') : chip('普通用户', 'neutral')) + (user.is_seed ? chip('种子账号', 'info') : '') + '</div></div>' +
        '<dl class="lab-kv">' +
        kvRow('用户', esc(user.display_name || '—') + ' <span class="lab-mono">' + esc(user.id || '—') + '</span>') +
        kvRow('邮箱（仅 Lab 可见）', '<span class="lab-mono">' + esc(user.email || '—') + '</span>') +
        kvRow('问卷', (onb.completed ? chip('已完成', 'ok') : chip('未完成', 'warn')) + ' <span class="lab-mono">' + esc(fmtDbg(onb.answered_count)) + ' / ' + esc(fmtDbg(onb.total)) + '</span>') +
        kvRow('关系预期', '<span class="lab-mono">' + esc(data.relationship_expectation || '—') + '</span> <span class="lab-muted">' + esc(EXPECTATION_LABELS[data.relationship_expectation] || '') + '</span>') +
        kvRow('matching preference', 'stated_similarity = <span class="lab-mono">' + esc(fmtDbg(pref.stated_similarity)) + '</span> · updated_at = <span class="lab-mono">' + esc(pref.updated_at || '—') + '</span>') +
        kvRow('公开标签 public_tags', tags.length ? '<div class="lab-chip-row">' + tags.map(function (t) { return chip(t, 'accent'); }).join('') + '</div>' : '<span class="lab-muted">（无）</span>') +
        kvRow('公开一句话 public_line', esc(summary.public_line || '—')) +
        kvRow('已结算日 settled_days', settled.length ? '<div class="lab-chip-row">' + settled.map(function (d) { return chip(d, 'neutral'); }).join('') + '</div>' : '<span class="lab-muted">（无）</span>') +
        kvRow('用户下拉提示', 'profile_entries = ' + esc(fmtDbg((userMap(state.users)[user.id] || {}).profile_entries)) + ' · profile_confidence = ' + esc(fmtNum((userMap(state.users)[user.id] || {}).profile_confidence, 3))) +
        '</dl></section>';
      body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>原始答案（answers，仅管理员调试）</h2><span class="lab-hint">按 question_id 升序 · 共 ' + esc(answers.length) + ' 条</span></div>' +
        (answers.length ? '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>question_id</th><th>原始答案</th><th>记录时间</th></tr></thead><tbody>' +
          answers.map(function (a) {
            return '<tr><td class="lab-mono lab-nowrap">' + esc(a.question_id || '—') + '</td><td><span class="lab-answer" style="white-space:pre-wrap; overflow-wrap:anywhere;">' + esc(formatAnswer(a.answer)) + '</span></td><td class="lab-mono lab-nowrap">' + esc(a.created_at || '—') + '</td></tr>';
          }).join('') + '</tbody></table></div>' : '<div class="lab-empty">没有原始答案记录（问卷未完成或答案为空）。</div>') +
        '</section>';
      body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>维度条目（profile.entries）</h2><span class="lab-hint">显示 ' + esc(shown.length) + ' / ' + esc(allEntries.length) + ' 条 · value / confidence 带进度条 · 仅管理员调试</span></div>' +
        (allEntries.length ? (shown.length ? '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>key</th><th>中文 label</th><th>family</th><th>layer</th><th>value</th><th>confidence</th><th class="lab-num">n_obs</th><th>updated_day</th></tr></thead><tbody>' +
          shown.map(function (e) {
            return '<tr>' +
              '<td><span class="lab-mono">' + esc(e.key || '—') + '</span></td>' +
              '<td>' + esc(e.label || '—') + '</td>' +
              '<td class="lab-mono">' + esc(e.family || '—') + '</td>' +
              '<td class="lab-mono">' + esc(e.layer || '—') + '</td>' +
              '<td>' + numBar(e.value, 3, 'lab-bar--value') + '</td>' +
              '<td>' + numBar(e.confidence, 3, 'lab-bar--conf') + '</td>' +
              '<td class="lab-num" title="' + esc(Array.isArray(e.days) ? e.days.join(', ') : '') + '">' + esc(fmtDbg(e.n_obs)) + '</td>' +
              '<td class="lab-mono lab-nowrap">' + esc(e.updated_day || '—') + '</td></tr>';
          }).join('') + '</tbody></table></div>' : '<div class="lab-empty">当前 family 下没有维度条目（共 ' + esc(allEntries.length) + ' 条）。</div>') :
          '<div class="lab-empty">该用户暂无画像条目（entries = []）。</div>') +
        '</section>';
    }
    return wrapInner(head + toolbar + note + body);
  }

  function kvRow(label, htmlValue) {
    return '<div class="lab-kv__row"><dt>' + esc(label) + '</dt><dd>' + htmlValue + '</dd></div>';
  }

  /* ============================================================
   * 02 匹配
   * ============================================================ */
  function rankMap(planItems) {
    var m = {};
    (Array.isArray(planItems) ? planItems : []).forEach(function (it, i) { if (it && it.candidate_id) m[it.candidate_id] = i + 1; });
    return m;
  }
  function orderCandidates(candidates, planItems) {
    var rank = rankMap(planItems);
    return (Array.isArray(candidates) ? candidates : []).slice().sort(function (a, b) {
      var ra = rank[a.candidate_id] || 9999;
      var rb = rank[b.candidate_id] || 9999;
      if (ra !== rb) return ra - rb;
      var ia = a.in_plan ? 0 : 1, ib = b.in_plan ? 0 : 1;
      if (ia !== ib) return ia - ib;
      return String(a.candidate_id || '').localeCompare(String(b.candidate_id || ''));
    });
  }
  function renderMatch(state) {
    var m = state.match || {};
    var users = Array.isArray(state.users) ? state.users : [];
    var meta = state.meta || {};
    var selected = activeUserId(state, m.viewerId);
    var data = m.data;
    var expanded = m.expanded || {};
    var toolbar = '<div class="lab-toolbar">' +
      '<label class="lab-field"><span class="lab-field__label">viewer（/lab/recommendations?viewer=）</span><select class="lab-select" data-select="match-viewer"' + (m.loading || !users.length ? ' disabled' : '') + '>' + userOptions(state, selected, true) + '</select></label>' +
      '<button type="button" class="lab-btn lab-btn--soft lab-btn--small" data-action="refresh-match"' + (m.loading ? ' disabled' : '') + '>' + (m.loading ? '正在加载…' : '刷新调试') + '</button>' +
      '<div class="lab-toolbar__spacer"></div><span class="lab-toolbar__note">纯读：不写曝光记录、不影响公开推荐</span></div>';
    var head = sectionHead('内部调试数据 · 仅管理员可见', '匹配调试', '查看 build_recommendation_plan 的参数、候选 gate、内部 C/K/S/π 与理由。');
    var note = '<div class="lab-callout lab-callout--warn"><strong>内部数值仅管理员调试，不出现在用户端。</strong> C / K / S / π 与 score 展开明细只在本页可见；公开推荐仍只返回卡片与理由。</div>';
    var body = '';
    if (m.loading) {
      body = loadingBlock('正在运行只读推荐调试…');
    } else if (m.error) {
      body = errorBox(m.error, 'refresh-match', '重试');
    } else if (!users.length) {
      body = emptyBlock('没有可调试的用户。');
    } else if (!data) {
      body = emptyBlock('选择 viewer 后点击「刷新调试」，或等待加载完成。');
    } else {
      var plan = data.plan || {};
      var planItems = Array.isArray(plan.items) ? plan.items : [];
      var candidates = Array.isArray(data.candidates) ? data.candidates : [];
      var byId = {};
      candidates.forEach(function (c) { if (c && c.candidate_id) byId[c.candidate_id] = c; });
      var planById = {};
      planItems.forEach(function (it) { if (it && it.candidate_id) planById[it.candidate_id] = it; });
      var rank = rankMap(planItems);
      var viewer = data.viewer || {};
      body += '<div class="lab-grid lab-grid--4">' +
        '<div class="lab-stat"><div class="lab-stat__label">viewer</div><div class="lab-stat__value">' + esc(viewer.display_name || viewer.id || '—') + '</div><div class="lab-stat__sub lab-mono">' + esc(viewer.id || '—') + ' · ' + esc(data.date || '—') + '</div></div>' +
        '<div class="lab-stat"><div class="lab-stat__label">stated_similarity / stated_preference</div><div class="lab-stat__value">' + esc(fmtDbg(data.stated_similarity)) + ' <span class="lab-muted">/</span> ' + esc(fmtDbg(data.stated_preference)) + '</div><div class="lab-stat__sub">π 起点来自 matching preference</div></div>' +
        '<div class="lab-stat"><div class="lab-stat__label">plan 槽位</div><div class="lab-stat__value">' + esc(fmtDbg(plan.exploit_slots)) + ' <span class="lab-muted">exploit /</span> ' + esc(fmtDbg(plan.explore_slots)) + ' <span class="lab-muted">explore</span></div><div class="lab-stat__sub">requested_n = ' + esc(fmtDbg(plan.requested_n)) + ' · explore_ratio = ' + esc(fmtDbg(plan.explore_ratio)) + '</div></div>' +
        '<div class="lab-stat"><div class="lab-stat__label">user_confidence</div><div class="lab-stat__value">' + esc(fmtNum(plan.user_confidence, 3)) + '</div>' + bar(plan.user_confidence, 'lab-bar--conf') + '</div>' +
        '</div>';
      body += '<section class="lab-card"><div class="lab-card__head"><h2>plan 参数与顺序</h2><span class="lab-hint">plan.items 顺序 = 公开推荐 items 顺序（同一次 plan）</span></div>' +
        '<dl class="lab-kv lab-kv--dense">' +
        kvRow('requested_n', esc(fmtDbg(plan.requested_n))) + kvRow('user_confidence', esc(fmtDbg(plan.user_confidence))) +
        kvRow('explore_ratio', esc(fmtDbg(plan.explore_ratio))) + kvRow('exploit_slots', esc(fmtDbg(plan.exploit_slots))) +
        kvRow('explore_slots', esc(fmtDbg(plan.explore_slots))) + kvRow('candidates 总数', esc(candidates.length)) +
        '</dl>' +
        (planItems.length ? '<ol class="lab-plan">' + planItems.map(function (it, idx) {
          var c = byId[it.candidate_id] || {};
          return '<li><span class="lab-plan__rank">#' + (idx + 1) + '</span><span class="lab-plan__name">' + esc(c.display_name || it.candidate_id || '—') + '</span><span class="lab-mono">' + esc(it.candidate_id || '') + '</span>' +
            chip(it.mode || '—', it.mode === 'explore' ? 'info' : 'accent') +
            '<span class="lab-mono">score=' + esc(fmtNum(it.score, 3)) + '</span><span class="lab-mono">c=' + esc(fmtNum(it.c, 3)) + ' k=' + esc(fmtNum(it.k, 3)) + ' pi=' + esc(fmtNum(it.pi, 3)) + '</span>' +
            (Array.isArray(it.gate_reasons) && it.gate_reasons.length ? '<span class="lab-chip-row">' + it.gate_reasons.map(function (code) { var r = normGateReasons([code], meta)[0]; return gateChip(r, 'warn'); }).join('') + '</span>' : '') +
            '</li>';
        }).join('') + '</ol>' : '<div class="lab-empty">本次 plan 为空（没有候选进入计划）。</div>') +
        '</section>';
      var ordered = orderCandidates(candidates, planItems);
      if (!ordered.length) {
        body += '<section class="lab-card">' + emptyBlock('没有可调试的候选。') + '</section>';
      } else {
        var rows = ordered.map(function (c) {
          var id = c.candidate_id || '';
          var open = !!expanded[id];
          var gate = c.gate || {};
          var score = c.score || null;
          var rc = rank[id];
          var gReasons = normGateReasons(gate.reasons, meta);
          var gateHtml = gate.passed === true ? chip('通过', 'ok') : (gReasons.length ? '<div class="lab-chip-row">' + gReasons.map(function (r) { return gateChip(r, 'fail'); }).join('') + '</div>' : chip('未通过', 'warn'));
          var mode = c.mode || (planById[id] && planById[id].mode) || '';
          var rankMode = (rc ? '<span class="lab-mono">#' + rc + '</span> ' : '<span class="lab-muted">—</span> ') + (mode ? chip(mode, mode === 'explore' ? 'info' : 'accent') : '<span class="lab-muted">—</span>');
          var reasonCount = Array.isArray(c.reasons) ? c.reasons.length : 0;
          var html = '<tr class="lab-row-click" data-action="toggle-candidate" data-candidate-id="' + esc(id) + '" title="点击展开 score / gate / reasons">' +
            '<td><span class="lab-linkbtn" aria-hidden="true">' + (open ? '▾' : '▸') + '</span> <span class="lab-cell-main">' + esc(c.display_name || id || '—') + '</span><span class="lab-cell-sub"><span class="lab-mono">' + esc(id) + '</span>' + (c.has_profile === false ? ' · 无画像' : '') + '</span></td>' +
            '<td>' + gateHtml + '</td>' +
            '<td class="lab-nowrap">' + rankMode + '</td>' +
            '<td>' + (c.in_plan ? chip('是', 'accent') : chip('否', 'neutral')) +
              (c.excluded_reason ? '<span class="lab-cell-sub">' + esc(excludedText(c.excluded_reason, meta)) + '</span>' : '') + '</td>' +
            '<td class="lab-num">' + esc(score ? fmtNum(score.c, 3) : '—') + '</td>' +
            '<td class="lab-num">' + esc(score ? fmtNum(score.k, 3) : '—') + '</td>' +
            '<td class="lab-num">' + esc(score ? fmtNum(score.s, 3) : '—') + '</td>' +
            '<td class="lab-num">' + esc(score ? fmtNum(score.pi, 3) : '—') + '</td>' +
            '<td class="lab-num">' + esc(reasonCount) + '</td></tr>';
          if (open) {
            var scoreFields = '';
            if (score) {
              var keys = Object.keys(score);
              scoreFields = '<dl class="lab-kv lab-kv--dense">' + keys.map(function (k) {
                var v = score[k];
                var valHtml;
                if (k === 'gate_reasons') valHtml = gateChips(v, meta, 'warn');
                else if (Array.isArray(v)) valHtml = v.length ? '<div class="lab-chip-row">' + v.map(function (x) { return chip(typeof x === 'string' ? x : pretty(x), 'neutral'); }).join('') + '</div>' : '<span class="lab-muted">[]</span>';
                else valHtml = '<span class="lab-mono">' + esc(fmtDbg(v)) + '</span>';
                return kvRow(k, valHtml);
              }).join('') + '</dl>';
            } else {
              scoreFields = '<div class="lab-empty">gate 未通过，score = null（没有内部打分数据）。</div>';
            }
            var reasonsHtml = (Array.isArray(c.reasons) && c.reasons.length) ? '<ul class="lab-reason-list">' + c.reasons.map(function (r) {
              var typeLabel = r.type === 'common' ? '可能的共同点' : r.type === 'complement' ? '可能的互补点' : (r.type || 'reason');
              return '<li>' + chip(r.label || typeLabel, r.type === 'complement' ? 'info' : 'accent') + ' <span class="lab-mono">' + esc(r.type || '—') + '</span><div class="lab-reason__text">' + esc(r.text || '') + '</div></li>';
            }).join('') + '</ul>' : '<div class="lab-empty">没有理由（reasons = []）。</div>';
            html += '<tr class="lab-detail-row"><td colspan="9"><div class="lab-detail-grid">' +
              '<div class="lab-detail-block"><h4>基本信息与 gate</h4><dl class="lab-kv lab-kv--dense">' +
              kvRow('candidate_id', '<span class="lab-mono">' + esc(id) + '</span>') +
              kvRow('has_profile', esc(fmtBool(c.has_profile))) +
              kvRow('gate.passed', gate.passed === true ? chip('true · 通过', 'ok') : chip('false · 未通过', 'fail')) +
              kvRow('gate.reasons', gateChips(gate.reasons, meta, 'fail')) +
              kvRow('in_plan / mode', esc(fmtBool(c.in_plan)) + ' / <span class="lab-mono">' + esc(c.mode || '—') + '</span> · plan rank ' + esc(rc ? ('#' + rc) : '—')) +
              kvRow('excluded_reason', (c.excluded_reason ? '<span class="lab-mono">' + esc(c.excluded_reason) + '</span> · ' + esc(excludedText(c.excluded_reason, meta)) : '<span class="lab-muted">null</span>')) +
              '</dl></div>' +
              '<div class="lab-detail-block"><h4>score 全字段（仅管理员调试）</h4>' + scoreFields + '</div>' +
              '<div class="lab-detail-block"><h4>reasons（分类 + 文本）</h4>' + reasonsHtml + '</div>' +
              '</div></td></tr>';
          }
          return html;
        }).join('');
        body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>候选表（全部候选，含 excluded / not_in_plan）</h2><span class="lab-hint">点击行展开 score / gate reasons / reasons · 共 ' + esc(ordered.length) + ' 位 · 内部数值仅管理员调试</span></div>' +
          '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>候选</th><th>gate</th><th>rank / mode</th><th>in_plan</th><th class="lab-num">C</th><th class="lab-num">K</th><th class="lab-num">S</th><th class="lab-num">π</th><th class="lab-num">原因数</th></tr></thead><tbody>' + rows + '</tbody></table></div></section>';
      }
    }
    return wrapInner(head + toolbar + note + body);
  }

  /* ============================================================
   * 03 会话
   * ============================================================ */
  function convLabel(c) {
    var names = Array.isArray(c.users) ? c.users.map(function (u) { return (u && typeof u === 'object') ? (u.display_name || u.id || '—') : String(u); }).join(' ↔ ') : '';
    var extra = [];
    if (c.is_friend) extra.push('好友');
    if (c.consent_effective === false) extra.push('未生效');
    if (c.has_dynamics === false) extra.push('无存储 dynamics');
    return names + '（' + (c.id || '') + '）' + (extra.length ? ' · ' + extra.join(' · ') : '');
  }
  function convUsersMap(conv) {
    var map = {};
    (Array.isArray(conv && conv.users) ? conv.users : []).forEach(function (u) {
      if (u && typeof u === 'object' && u.id) map[u.id] = u.display_name || u.id;
      else if (typeof u === 'string') map[u] = u;
    });
    return map;
  }
  function featureKey(f, i) { return String(f && (f.feature_date || f.date) ? (f.feature_date || f.date) : ('feature_' + i)); }
  function featuresEmptyText() { return '暂无日特征记录（features = []）。'; }

  function renderConversations(state) {
    var listState = state.convList || {};
    var convState = state.conv || {};
    var list = Array.isArray(listState.data) ? listState.data : [];
    var selected = convState.convId || (list[0] && list[0].id) || '';
    var options = list.map(function (c) { return '<option value="' + esc(c.id) + '"' + (c.id === selected ? ' selected' : '') + '>' + esc(convLabel(c)) + '</option>'; }).join('');
    var toolbar = '<div class="lab-toolbar">' +
      '<label class="lab-field"><span class="lab-field__label">会话（/lab/conversations）</span><select class="lab-select" data-select="conv-conv"' + (listState.loading || convState.loading || !list.length ? ' disabled' : '') + '>' + options + '</select></label>' +
      '<button type="button" class="lab-btn lab-btn--soft lab-btn--small" data-action="refresh-conversation"' + (listState.loading || convState.loading ? ' disabled' : '') + '>刷新会话</button>' +
      '<div class="lab-toolbar__spacer"></div><span class="lab-toolbar__note">全部会话（含未生效）· dynamics.stored 与 card 对照</span></div>';
    var head = sectionHead('内部调试数据 · 仅管理员可见', '会话动态与结算调试', 'consent / friend / states、dynamics 存储行与卡片视图对照、日特征展开、消息 eligible 标记。');
    var body = '';
    if (listState.loading && !list.length) {
      body = loadingBlock('正在加载会话列表…');
    } else if (listState.error) {
      body = errorBox(listState.error, 'retry-section', '重新加载会话列表');
    } else if (listState.loading) {
      body = loadingBlock('正在加载会话列表…');
    } else if (!list.length) {
      body = emptyBlock('没有可调试的会话（conversations = []）。');
    } else if (convState.loading) {
      body = loadingBlock('正在加载会话详情…');
    } else if (convState.error) {
      body = errorBox(convState.error, 'retry-section', '重新加载会话详情');
    } else if (!convState.data) {
      body = emptyBlock('选择会话后加载详情。');
    } else {
      var data = convState.data;
      var conv = data.conversation || {};
      var users = convUsersMap(conv);
      var ids = Object.keys(users);
      var consent = data.consent || {};
      var statuses = (consent.statuses && typeof consent.statuses === 'object') ? consent.statuses : {};
      var dynamics = data.dynamics || {};
      var stored = dynamics.stored || null;
      var card = dynamics.card || null;
      var win = data.window || {};
      var features = Array.isArray(data.features) ? data.features : [];
      var messages = Array.isArray(data.messages) ? data.messages : [];
      var expandedFeatures = convState.expandedFeatures || {};
      var states = (conv.states && typeof conv.states === 'object') ? conv.states : {};
      body += '<section class="lab-card"><div class="lab-card__head"><h2>会话概览</h2><div class="lab-chip-row">' +
        (conv.is_friend ? chip('好友', 'info') : chip('非好友', 'neutral')) + chip('friend_state=' + (conv.friend_state || 'none'), 'neutral') +
        '</div></div><dl class="lab-kv">' +
        kvRow('conversation id', '<span class="lab-mono">' + esc(conv.id || '—') + '</span>') +
        kvRow('用户', ids.length ? '<div class="lab-chip-row">' + ids.map(function (id) { return chip((users[id] || id) + '（' + id + '）', 'neutral'); }).join('') + '</div>' : '—') +
        kvRow('created_at / created_day', '<span class="lab-mono">' + esc(conv.created_at || '—') + '</span> / <span class="lab-mono">' + esc(conv.created_day || '—') + '</span>') +
        kvRow('states（可见性）', Object.keys(states).length ? '<div class="lab-chip-row">' + Object.keys(states).map(function (id) { return chip((users[id] || id) + '：' + states[id], states[id] === 'active' ? 'ok' : 'warn'); }).join('') + '</div>' : '—') +
        kvRow('consent.effective / frozen', (consent.effective ? chip('effective = true', 'ok') : chip('effective = false', 'warn')) + ' ' + (consent.frozen ? chip('frozen = true', 'fail') : chip('frozen = false', 'neutral'))) +
        kvRow('consent.effective_since', '<span class="lab-mono">' + esc(consent.effective_since || '—') + '</span>') +
        kvRow('window（结算窗口 T-7..T-1）', 'day = <span class="lab-mono">' + esc(win.day || '—') + '</span> · start = <span class="lab-mono">' + esc(win.start || '—') + '</span> · end = <span class="lab-mono">' + esc(win.end || '—') + '</span>') +
        '</dl>' +
        '<div class="lab-card__head" style="margin-top:12px;margin-bottom:6px;"><h2 style="font-size:12.5px;">consent.statuses</h2><span class="lab-hint">按用户列出同意 / 撤回时间</span></div>' +
        (Object.keys(statuses).length ? '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>用户</th><th>status</th><th>granted_at</th><th>revoked_at</th></tr></thead><tbody>' +
          Object.keys(statuses).map(function (id) {
            var s = statuses[id] || {};
            var tone = s.status === 'granted' ? 'ok' : s.status === 'revoked' ? 'fail' : 'neutral';
            return '<tr><td>' + esc((users[id] || id)) + ' <span class="lab-mono lab-muted">' + esc(id) + '</span></td><td>' + chip(s.status || 'none', tone) + '</td><td class="lab-mono">' + esc(s.granted_at || '—') + '</td><td class="lab-mono">' + esc(s.revoked_at || '—') + '</td></tr>';
          }).join('') + '</tbody></table></div>' : '<div class="lab-empty">暂无 consent 状态记录。</div>') +
        '</section>';
      /* dynamics stored vs card */
      var dynRows = [
        ['presence', stored ? fmtDbg(stored.presence) : '—', card ? fmtDbg(card.presence) : '—', true],
        ['opacity', stored ? fmtDbg(stored.opacity) : '—', card ? fmtDbg(card.opacity) : '—', true],
        ['order_key', stored ? fmtDbg(stored.order_key) : '—', '—', false],
        ['computed_for_date', stored ? fmtDbg(stored.computed_for_date) : '—', card ? fmtDbg(card.computed_for_date) : '—', false],
        ['state / is_frozen', stored ? ('is_frozen=' + fmtBool(stored.is_frozen) + (stored.frozen_at ? ' · frozen_at=' + stored.frozen_at : '')) : '—', card ? fmtDbg(card.state) : '—', false],
        ['a7', stored ? fmtDbg(stored.a7) : '—', '—', false],
        ['l7', stored ? fmtDbg(stored.l7) : '—', '—', false],
        ['mutual_score', stored ? fmtDbg(stored.mutual_score) : '—', '—', false],
        ['last_message_day', stored ? fmtDbg(stored.last_message_day) : '—', '—', false],
        ['silent_days', stored ? fmtDbg(stored.silent_days) : '—', '—', false],
        ['recency_score', stored ? fmtDbg(stored.recency_score) : '—', '—', false],
        ['grace_active', stored ? fmtBool(stored.grace_active) : '—', '—', false],
        ['created_day', stored ? fmtDbg(stored.created_day) : '—', '—', false]
      ];
      body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>dynamics：stored（存储行 / 输入）与 card（卡片视图）对照</h2><span class="lab-hint">A7 / L7 / mutual / recency / silent / grace 等内部输入仅调试台可见</span></div>' +
        (stored ? '' : '<div style="padding:10px 16px 0;"><div class="lab-callout lab-callout--warn"><strong>dynamics.stored = null：</strong>该会话还没有存储的 dynamics 行；card 按当前卡片规则计算（未生效 / 默认 presence=0.5、opacity=1.0、state=default）。</div></div>') +
        '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>字段</th><th>stored（存储的派生 / 输入）</th><th>card（当前卡片视图）</th></tr></thead><tbody>' +
        dynRows.map(function (r) {
          var sv = r[3] && stored ? numBar(stored[r[0]], 4, r[0] === 'opacity' ? '' : 'lab-bar--conf') : '<span class="lab-mono">' + esc(r[1]) + '</span>';
          var cv = r[3] && card ? numBar(card[r[0]], 4, r[0] === 'opacity' ? '' : 'lab-bar--conf') : '<span class="lab-mono">' + esc(r[2]) + '</span>';
          return '<tr><td class="lab-mono lab-nowrap">' + esc(r[0]) + '</td><td>' + sv + '</td><td>' + cv + '</td></tr>';
        }).join('') + '</tbody></table></div>' +
        '<div style="padding:10px 16px 14px;"><details class="lab-details"><summary>查看 stored / card 原始 JSON</summary><pre class="lab-json">' + esc(pretty({ stored: stored, card: card })) + '</pre></details></div>' +
        '</section>';
      /* features */
      var fRows = features.map(function (f, i) {
        var key = featureKey(f, i);
        var open = !!expandedFeatures[key];
        var obs = f.observations;
        var obsCount = Array.isArray(obs) ? obs.length : (obs === null || obs === undefined ? 0 : '—');
        var statusTone = f.status === 'extracted' ? 'ok' : (f.status === 'failed' ? 'fail' : (f.status ? 'warn' : 'neutral'));
        var html = '<tr><td class="lab-mono lab-nowrap">' + esc(f.feature_date || f.date || '—') + '</td>' +
          '<td>' + chip(f.status || '—', statusTone) + '</td>' +
          '<td class="lab-num">' + esc(fmtDbg(f.message_count)) + '</td>' +
          '<td class="lab-num">' + esc(fmtNum(f.behavior_score, 3)) + '</td>' +
          '<td class="lab-num">' + esc(fmtNum(f.quality_score, 3)) + '</td>' +
          '<td>' + (f.extraction_ok === true ? chip('是', 'ok') : f.extraction_ok === false ? chip('否', 'fail') : '<span class="lab-muted">—</span>') + '</td>' +
          '<td class="lab-num">' + esc(fmtDbg(obsCount)) + '</td>' +
          '<td class="lab-nowrap"><button type="button" class="lab-btn lab-btn--soft lab-btn--small" data-action="toggle-feature" data-feature-key="' + esc(key) + '">' + (open ? '收起' : '展开') + '</button></td></tr>';
        if (open) {
          var detail = '<div class="lab-feature-detail">' +
            detailJson('observations', obs) + detailJson('behavior', f.behavior) + detailJson('conversation_state', f.conversation_state) +
            detailJson('topics', f.topics) + detailJson('extraction_errors', f.extraction_errors) +
            '<div class="lab-detail-block"><h4>其他字段</h4><dl class="lab-kv lab-kv--dense">' +
            kvRow('extraction_present', esc(fmtBool(f.extraction_present))) +
            kvRow('consent_epoch_started_at', '<span class="lab-mono">' + esc(f.consent_epoch_started_at || '—') + '</span>') +
            kvRow('feature_date', '<span class="lab-mono">' + esc(f.feature_date || f.date || '—') + '</span>') +
            '</dl></div></div>';
          html += '<tr class="lab-detail-row"><td colspan="8">' + detail + '</td></tr>';
        }
        return html;
      }).join('');
      body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>日特征（features，按 feature_date 升序）</h2><span class="lab-hint">共 ' + esc(features.length) + ' 条 · 可展开 observations / behavior / conversation_state</span></div>' +
        (features.length ? '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>日期</th><th>status</th><th class="lab-num">message_count</th><th class="lab-num">behavior_score</th><th class="lab-num">quality_score</th><th>extraction_ok</th><th class="lab-num">observations 数</th><th>展开</th></tr></thead><tbody>' + fRows + '</tbody></table></div>' : '<div class="lab-empty">' + featuresEmptyText() + '</div>') +
        '</section>';
      /* messages */
      var trunc = data.messages_truncated === true;
      body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>消息（messages，seq 升序 · 最多 500 条）</h2><span class="lab-hint">message_total = ' + esc(fmtDbg(data.message_total)) + ' · 显示 ' + esc(messages.length) + ' 条' + (trunc ? ' · messages_truncated = true' : '') + '</span></div>' +
        (trunc ? '<div style="padding:10px 16px 0;"><div class="lab-callout lab-callout--warn">消息超过 500 条，仅展示前 500 条（messages_truncated = true）。</div></div>' : '') +
        '<div style="padding:10px 16px 0;"><p class="lab-hint" style="margin:0 0 8px;">eligible = 当前 consent.effective_since 生效后、且落在窗口 T-7..T-1 的参与者消息（仅调试计算，不代表公开字段）。</p></div>' +
        (messages.length ? '<div style="padding:0 16px 14px;"><div class="lab-msg-scroll"><table class="lab-table"><thead><tr><th class="lab-num">seq</th><th>发件人</th><th>时间</th><th>eligible</th><th>正文</th></tr></thead><tbody>' +
          messages.map(function (msg) {
            var sid = msg.sender_id || '';
            var sender = msg.sender_name || users[sid] || sid || '—';
            return '<tr><td class="lab-num">' + esc(fmtDbg(msg.seq)) + '</td>' +
              '<td>' + esc(sender) + '<span class="lab-cell-sub lab-mono">' + esc(sid) + '</span></td>' +
              '<td class="lab-mono lab-nowrap">' + esc(msg.created_at || '—') + (msg.day ? '<span class="lab-cell-sub">' + esc(msg.day) + '</span>' : '') + '</td>' +
              '<td>' + (msg.eligible === true ? chip('是', 'ok') : msg.eligible === false ? chip('否', 'warn') : '<span class="lab-muted">—</span>') + '</td>' +
              '<td><div class="lab-msg-body">' + esc(msg.body || '') + '</div></td></tr>';
          }).join('') + '</tbody></table></div></div>' : '<div class="lab-empty">暂无消息（messages = []）。</div>') +
        '</section>';
    }
    return wrapInner(head + toolbar + body);
  }
  function detailJson(label, value) {
    return '<div class="lab-detail-block"><h4>' + esc(label) + '</h4>' +
      (value === undefined || value === null ? '<div class="lab-empty">' + esc(fmtDbg(value)) + '</div>' : '<pre class="lab-json ' + (label === 'observations' ? 'lab-json' : 'lab-json--light') + '">' + esc(pretty(value)) + '</pre>') +
      '</div>';
  }

  /* ============================================================
   * 04 抽取
   * ============================================================ */
  function renderExtract(state) {
    var ex = state.extract || {};
    var listState = state.convList || {};
    var list = Array.isArray(listState.data) ? listState.data : [];
    var selected = ex.convId || (list[0] && list[0].id) || '';
    var options = list.map(function (c) { return '<option value="' + esc(c.id) + '"' + (c.id === selected ? ' selected' : '') + '>' + esc(convLabel(c)) + '</option>'; }).join('');
    var toolbar = '<div class="lab-toolbar">' +
      '<label class="lab-field"><span class="lab-field__label">会话</span><select class="lab-select" data-select="extract-conv"' + (listState.loading || ex.loading || !list.length ? ' disabled' : '') + '>' + options + '</select></label>' +
      '<label class="lab-field"><span class="lab-field__label">日期（day，默认取 T-1 在窗口内）</span><input class="lab-input" type="date" data-input="extract-day" value="' + esc(ex.day || '') + '"' + (ex.loading ? ' disabled' : '') + '></label>' +
      '<button type="button" class="lab-btn" data-action="run-extract"' + (ex.loading || !selected ? ' disabled' : '') + '>' + (ex.loading ? '正在预览…' : '运行抽取预览') + '</button>' +
      '<div class="lab-toolbar__spacer"></div><span class="lab-toolbar__note">POST /api/admin/lab/extract · 不写库</span></div>';
    var head = sectionHead('内部调试数据 · 仅管理员可见', '抽取预览', '对单个会话、单日消息做一次只读抽取预览；不写入日特征、画像或动态。');
    var note = '<div class="lab-callout lab-callout--sage"><strong>不落库：</strong>本页只做调试预览（persisted = false），不修改数据库、日特征、画像、动态，也不产生曝光记录。结算窗口为 T-7..T-1（logical_date 为 T）；默认日期取 T-1，手动选择 T 通常会返回 day_outside_window。</div>';
    var body = '';
    if (listState.loading && !list.length) {
      body = loadingBlock('正在加载会话列表…');
    } else if (listState.error) {
      body = errorBox(listState.error, 'retry-section', '重新加载会话列表');
    } else if (listState.loading) {
      body = loadingBlock('正在加载会话列表…');
    } else if (!list.length) {
      body = emptyBlock('没有可调试的会话（conversations = []）。');
    } else if (ex.loading) {
      body = loadingBlock('正在调用抽取预览（不写库）…');
    } else if (ex.error) {
      body = errorBox(ex.error, 'run-extract', '重试抽取预览');
    } else if (!ex.result) {
      body = '<section class="lab-card">' + emptyBlock('选择会话与日期后，点击「运行抽取预览」。未生效会话、窗口外日期或当天无合格消息时只返回 eligible=false 与原因，不调用抽取。') + '</section>';
    } else {
      var r = ex.result;
      var eligible = r.eligible === true;
      var raw = r.raw;
      var rawText = pretty(raw);
      var validation = r.validation;
      var valHtml;
      if (validation === null || validation === undefined) {
        valHtml = '<span class="lab-muted">未抽取，无 validation（validation = null）。</span>';
      } else {
        var verrs = Array.isArray(validation.errors) ? validation.errors : [];
        valHtml = (validation.ok === true ? chip('validation.ok = true', 'ok') : chip('validation.ok = false', 'fail')) +
          (verrs.length ? '<ul class="lab-reason-list" style="margin-top:7px;">' + verrs.map(function (e) { return '<li>' + esc(typeof e === 'string' ? e : pretty(e)) + '</li>'; }).join('') + '</ul>' : ' <span class="lab-muted">errors = []</span>');
      }
      body += '<div class="lab-grid lab-grid--4">' +
        '<div class="lab-stat"><div class="lab-stat__label">eligible</div><div class="lab-stat__value">' + (eligible ? chip('true · 可抽取', 'ok') : chip('false · 不抽取', 'warn')) + '</div><div class="lab-stat__sub">reason = ' + esc(r.reason ? extractReasonText(r.reason) : 'null') + '</div></div>' +
        '<div class="lab-stat"><div class="lab-stat__label">provider / persisted</div><div class="lab-stat__value">' + esc(r.provider || '—') + '</div><div class="lab-stat__sub">' + (r.persisted === false ? chip('persisted=false · 不落库', 'ok') : chip('persisted=' + fmtDbg(r.persisted), 'warn')) + '</div></div>' +
        '<div class="lab-stat"><div class="lab-stat__label">message_count</div><div class="lab-stat__value">' + esc(fmtDbg(r.message_count)) + '</div><div class="lab-stat__sub">message_ids ' + esc(Array.isArray(r.message_ids) ? r.message_ids.length : 0) + ' 个</div></div>' +
        '<div class="lab-stat"><div class="lab-stat__label">conversation_id / day</div><div class="lab-stat__value lab-mono" style="font-size:12.5px;">' + esc(r.conversation_id || '—') + '</div><div class="lab-stat__sub">day = ' + esc(r.day || '—') + '</div></div>' +
        '</div>';
      body += '<section class="lab-card"><div class="lab-card__head"><h2>抽取结果</h2><div class="lab-chip-row">' + (eligible ? chip('eligible', 'ok') : chip('not eligible', 'warn')) + chip('不落库', 'info') + '</div></div>' +
        '<dl class="lab-kv">' +
        kvRow('conversation_id', '<span class="lab-mono">' + esc(r.conversation_id || '—') + '</span>') +
        kvRow('day', '<span class="lab-mono">' + esc(r.day || '—') + '</span>') +
        kvRow('eligible / reason', (eligible ? 'true' : 'false') + ' / ' + esc(r.reason ? extractReasonText(r.reason) : 'null')) +
        kvRow('provider', esc(r.provider || '—')) +
        kvRow('message_count / message_ids', esc(fmtDbg(r.message_count)) + ' / ' + esc(Array.isArray(r.message_ids) ? r.message_ids.length : 0) + ' 条') +
        kvRow('persisted', r.persisted === false ? chip('false · 仅调试预览，不落库', 'ok') : chip('true · 注意：非预期', 'fail')) +
        kvRow('validation', valHtml) +
        kvRow('note', esc(r.note || '仅调试预览；不写库、不影响日特征 / 画像 / 动态。')) +
        '</dl>' +
        (Array.isArray(r.message_ids) && r.message_ids.length ? '<details class="lab-details"><summary>message_ids（' + r.message_ids.length + ' 个）</summary><pre class="lab-json lab-json--light">' + esc(pretty(r.message_ids)) + '</pre></details>' : '') +
        '</section>';
      body += '<section class="lab-card"><div class="lab-json-toolbar"><h3>raw JSON（仅管理员调试）</h3><div class="lab-chip-row">' +
        (raw === null || raw === undefined ? '<span class="lab-chip lab-chip--warn">raw = null（未抽取）</span>' : '') +
        '<button type="button" class="lab-btn lab-btn--soft lab-btn--small" data-action="copy-json"' + ((raw === null || raw === undefined) ? ' disabled' : '') + '>复制 raw JSON</button></div></div>' +
        '<pre class="lab-json" id="lab-extract-raw">' + esc(rawText) + '</pre></section>';
    }
    return wrapInner(head + toolbar + note + body);
  }

  /* ============================================================
   * 05 参数与维度
   * ============================================================ */
  function configValue(v) {
    if (v === null || v === undefined) return '—';
    if (typeof v === 'number') return String(v);
    if (typeof v === 'boolean') return v ? 'true' : 'false';
    if (isObj(v)) return pretty(v);
    return String(v);
  }
  function renderParams(state) {
    var meta = state.meta;
    var head = sectionHead('内部调试数据 · 仅管理员可见', '参数与维度', '当前引擎实际使用的 config、维度注册表（dimensions）、gate reason 中文标签与 canonical outcome 值。');
    if (!meta) return wrapInner(head + emptyBlock('元数据尚未加载（meta = null）。'));
    var params = state.params || {};
    var fam = params.family || 'all';
    var dims = Array.isArray(meta.dimensions) ? meta.dimensions : [];
    var families = familiesOf([], dims);
    var shownDims = dims.filter(function (d) { return fam === 'all' || (d && d.family === fam); });
    var config = (meta.config && typeof meta.config === 'object') ? meta.config : {};
    var configKeys = Object.keys(config);
    var labels = (meta.gate_reason_labels && typeof meta.gate_reason_labels === 'object') ? meta.gate_reason_labels : {};
    var labelKeys = Object.keys(labels).sort();
    var outcomes = Array.isArray(meta.outcome_values) && meta.outcome_values.length ? meta.outcome_values : OUTCOME_ORDER;
    var body = '';
    body += '<div class="lab-grid lab-grid--4">' +
      '<div class="lab-stat"><div class="lab-stat__label">engine</div><div class="lab-stat__value" style="font-size:13px;">' + esc(meta.engine || '—') + '</div><div class="lab-stat__sub">当前引擎 / 算法参考实现</div></div>' +
      '<div class="lab-stat"><div class="lab-stat__label">logical_date</div><div class="lab-stat__value" style="font-size:13px;">' + esc(meta.logical_date || '—') + '</div><div class="lab-stat__sub">当前逻辑日期 T</div></div>' +
      '<div class="lab-stat"><div class="lab-stat__label">question_count</div><div class="lab-stat__value">' + esc(fmtDbg(meta.question_count)) + '</div><div class="lab-stat__sub">首轮问题数</div></div>' +
      '<div class="lab-stat"><div class="lab-stat__label">dimensions</div><div class="lab-stat__value">' + esc(dims.length) + '</div><div class="lab-stat__sub">维度条目 · family ' + esc(families.length) + ' 类</div></div>' +
      '</div>';
    body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>meta.config（当前引擎参数）</h2><span class="lab-hint">共 ' + esc(configKeys.length) + ' 个键 · 数值为引擎实际值</span></div>' +
      (configKeys.length ? '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>key</th><th class="lab-num">value</th><th>说明</th></tr></thead><tbody>' +
        configKeys.map(function (k) {
          return '<tr><td class="lab-mono lab-nowrap">' + esc(k) + '</td><td class="lab-num lab-mono" style="text-align:left;">' + esc(configValue(config[k])) + '</td><td>' + esc(CONFIG_HINTS[k] || '—') + '</td></tr>';
        }).join('') + '</tbody></table></div>' : '<div class="lab-empty">meta.config 为空。</div>') +
      '</section>';
    body += '<section class="lab-card"><div class="lab-card__head"><h2>canonical outcome_values</h2><span class="lab-hint">与结算日志 / outcomes 使用同一组枚举；内部诊断计数不再混入</span></div>' +
      '<div class="lab-chip-row">' + (Array.isArray(outcomes) ? outcomes : []).map(function (o) { var code = (o && typeof o === 'object') ? (o.code || o.value || '') : String(o); var lbl = (o && typeof o === 'object' && o.label) ? o.label : outcomeLabel(code); return '<span class="lab-chip lab-chip--neutral">' + esc(code) + ' · ' + esc(lbl) + '</span>'; }).join('') + '</div>' +
      '<p class="lab-hint">顺序：' + esc(OUTCOME_ORDER.join(' / ')) + '（0 值在 job counts 中补齐）。</p></section>';
    body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>gate_reason_labels（gate reason 中文映射）</h2><span class="lab-hint">共 ' + esc(labelKeys.length) + ' 个别名 / 短码 · 未列出的 code 在匹配页原样显示</span></div>' +
      (labelKeys.length ? '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>code</th><th>中文 label</th></tr></thead><tbody>' +
        labelKeys.map(function (k) { return '<tr><td class="lab-mono lab-nowrap">' + esc(k) + '</td><td>' + esc(labels[k]) + '</td></tr>'; }).join('') + '</tbody></table></div>' : '<div class="lab-empty">meta.gate_reason_labels 为空（匹配页将显示原始 code）。</div>') +
      '</section>';
    body += '<section class="lab-card lab-card--flush"><div class="lab-card__head lab-card__head--flush"><h2>dimensions 注册表</h2><div class="lab-chip-row"><label class="lab-field"><span class="lab-field__label">family 过滤</span><select class="lab-select" data-select="params-family">' + familyOptions(families, fam, '全部 family') + '</select></label></div></div>' +
      '<div style="padding:8px 16px 0;"><p class="lab-hint" style="margin:0 0 8px;">显示 ' + esc(shownDims.length) + ' / ' + esc(dims.length) + ' 个维度 · explainable = 是否可解释给用户，complement = 是否允许作为互补项。</p></div>' +
      (dims.length ? (shownDims.length ? '<div class="lab-table-wrap"><table class="lab-table"><thead><tr><th>key</th><th>中文 label</th><th>family</th><th>layer</th><th>explainable</th><th>complement</th></tr></thead><tbody>' +
        shownDims.map(function (d) {
          return '<tr><td class="lab-mono">' + esc(d.key || '—') + '</td><td>' + esc(d.label || '—') + '</td><td class="lab-mono">' + esc(d.family || '—') + '</td><td class="lab-mono">' + esc(d.layer || '—') + '</td>' +
            '<td>' + (d.explainable === true ? chip('是', 'ok') : d.explainable === false ? chip('否', 'neutral') : '<span class="lab-muted">—</span>') + '</td>' +
            '<td>' + (d.complement === true ? chip('是', 'info') : d.complement === false ? chip('否', 'neutral') : '<span class="lab-muted">—</span>') + '</td></tr>';
        }).join('') + '</tbody></table></div>' : '<div class="lab-empty">当前 family 下没有维度。</div>') : '<div class="lab-empty">meta.dimensions 为空。</div>') +
      '</section>';
    return wrapInner(head + body);
  }

  /* ============================================================
   * content dispatcher + exported namespace
   * ============================================================ */
  function renderContent(state) {
    if (state.auth === 'loading') return renderAuthLoading();
    if (state.auth === 'login') return renderLogin(state);
    if (state.auth === 'forbidden') return renderForbidden(state);
    if (state.auth === 'boot_error') return renderBootError(state);
    if (state.auth !== 'ok') return renderAuthLoading();
    if (state.section === 'match') return renderMatch(state);
    if (state.section === 'conversations') return renderConversations(state);
    if (state.section === 'extract') return renderExtract(state);
    if (state.section === 'params') return renderParams(state);
    return renderProfile(state);
  }

  root.PILoveLab = {
    SECTIONS: SECTIONS,
    SECTION_IDS: SECTION_IDS.slice(),
    OUTCOME_ORDER: OUTCOME_ORDER.slice(),
    REASON_LABELS: REASON_LABELS,
    api: api,
    LabApiError: LabApiError,
    initialState: initialState,
    prevDay: prevDay,
    parseLabHash: parseLabHash,
    esc: esc,
    fmtNum: fmtNum,
    fmtDbg: fmtDbg,
    pretty: pretty,
    userOptions: userOptions,
    orderCandidates: orderCandidates,
    rankMap: rankMap,
    normGateReasons: normGateReasons,
    excludedText: excludedText,
    extractReasonText: extractReasonText,
    outcomeLabel: outcomeLabel,
    renderHeader: renderHeader,
    renderLogin: renderLogin,
    renderForbidden: renderForbidden,
    renderBootError: renderBootError,
    renderProfile: renderProfile,
    renderMatch: renderMatch,
    renderConversations: renderConversations,
    renderExtract: renderExtract,
    renderParams: renderParams,
    renderContent: renderContent
  };

  /* ============================================================
   * browser runtime
   * ============================================================ */
  if (typeof document === 'undefined' || !document.getElementById('lab-content')) return;

  var state = initialState();
  var toastTimer = null;

  function $(id) { return document.getElementById(id); }

  function toast(message, tone) {
    var el = $('lab-toast');
    if (!el) return;
    el.className = 'lab-toast' + (tone ? ' lab-toast--' + tone : '');
    el.textContent = message || '';
    if (toastTimer) clearTimeout(toastTimer);
    if (message) toastTimer = setTimeout(function () { el.textContent = ''; el.className = 'lab-toast'; }, 3200);
  }
  function scrollTop() { var c = $('lab-content'); return c ? (c.scrollTop || 0) : 0; }
  function setScrollTop(y) { var c = $('lab-content'); if (c) c.scrollTop = y || 0; }
  function render() {
    var content = $('lab-content');
    if (content) content.innerHTML = renderContent(state);
    var extra = $('lab-header-extra');
    if (extra) extra.innerHTML = renderHeader(state);
    var nav = $('lab-nav');
    if (nav) {
      nav.hidden = state.auth !== 'ok';
      var links = nav.querySelectorAll('[data-nav]');
      for (var i = 0; i < links.length; i++) {
        var on = links[i].getAttribute('data-nav') === state.section;
        if (on) { links[i].classList.add('is-active'); links[i].setAttribute('aria-current', 'page'); }
        else { links[i].classList.remove('is-active'); links[i].removeAttribute('aria-current'); }
      }
    }
  }
  function renderPreserve() {
    var y = scrollTop();
    render();
    setScrollTop(y);
  }
  function clearLabData() {
    state.meta = null;
    state.users = [];
    state.bootError = null;
    state.profile = { userId: '', data: null, loading: false, error: null, family: 'all' };
    state.match = { viewerId: '', data: null, loading: false, error: null, expanded: {} };
    state.convList = { data: null, loading: false, error: null, loaded: false };
    state.conv = { convId: '', data: null, loading: false, error: null, expandedFeatures: {} };
    state.extract = { convId: '', day: '', result: null, loading: false, error: null };
    state.params = { family: 'all' };
  }
  function lockOut(err) {
    if (err && err.status === 403) {
      state.auth = 'forbidden';
    } else {
      state.auth = 'login';
      state.me = null;
    }
    clearLabData();
    render();
    toast((err && err.message) || '请重新登录管理员账号。', 'error');
  }
  function authScope() {
    var me = state.me || {};
    return me.user || {};
  }
  function meId() { return authScope().id || ''; }
  function applyConvDefaults() {
    var list = Array.isArray(state.convList.data) ? state.convList.data : [];
    if (!list.length) {
      state.conv.data = null; state.conv.convId = '';
      state.extract.convId = '';
      return;
    }
    var ids = list.map(function (c) { return c.id; });
    if (!state.conv.convId || ids.indexOf(state.conv.convId) === -1) state.conv.convId = list[0].id;
    if (!state.extract.convId || ids.indexOf(state.extract.convId) === -1) state.extract.convId = list[0].id;
    if (!state.extract.day) state.extract.day = prevDay((state.meta && state.meta.logical_date) || (state.me && state.me.logical_date) || '');
  }

  async function boot() {
    state.auth = 'loading';
    state.bootError = null;
    state.accountError = null;
    state.busyAuth = false;
    clearLabData();
    render();
    try {
      var me = await api.me();
      state.me = me;
      var u = (me && me.user) || {};
      if (!u.id || u.is_admin !== true) {
        state.auth = 'forbidden';
        clearLabData();
        render();
        return;
      }
      var results = await Promise.all([api.labMeta(), api.labUsers()]);
      state.meta = results[0] || {};
      state.users = (results[1] && Array.isArray(results[1].users)) ? results[1].users : [];
      state.auth = 'ok';
      var myId = meId();
      if (!state.users.some(function (x) { return x.id === myId; }) && state.users.length) myId = state.users[0].id;
      state.profile.userId = myId;
      state.match.viewerId = myId;
      state.extract.day = prevDay(state.meta.logical_date || me.logical_date || '');
      state.section = parseLabHash(root.location && root.location.hash);
      render();
      await ensureSection(state.section, false);
    } catch (e) {
      if (e && e.status === 401) { state.auth = 'login'; state.me = null; clearLabData(); render(); return; }
      if (e && e.status === 403) { state.auth = 'forbidden'; clearLabData(); render(); return; }
      state.auth = 'boot_error';
      state.bootError = (e && e.message) || '加载失败，请稍后再试。';
      render();
    }
  }

  async function loadProfile(userId, force) {
    if (state.auth !== 'ok') return;
    state.profile.userId = userId || state.profile.userId || activeUserId(state, '');
    if (!state.profile.userId) { render(); return; }
    var cur = state.profile;
    if (!force && cur.data && cur.data.user && cur.data.user.id === cur.userId) { render(); return; }
    cur.loading = true; cur.error = null;
    render();
    try {
      var data = await api.labProfile(cur.userId);
      if (state.auth !== 'ok') return;
      cur.data = data; cur.loading = false; cur.error = null;
      cur.family = 'all';
      render();
    } catch (e) {
      if (isAuthError(e)) return lockOut(e);
      cur.loading = false; cur.error = (e && e.message) || '画像调试数据没有加载出来。';
      render();
    }
  }

  async function loadMatch(viewerId, force) {
    if (state.auth !== 'ok') return;
    state.match.viewerId = viewerId || state.match.viewerId || activeUserId(state, '');
    if (!state.match.viewerId) { render(); return; }
    var cur = state.match;
    if (!force && cur.data && cur.data.viewer && cur.data.viewer.id === cur.viewerId) { render(); return; }
    cur.loading = true; cur.error = null;
    render();
    try {
      var data = await api.labRecommendations(cur.viewerId);
      if (state.auth !== 'ok') return;
      cur.data = data; cur.loading = false; cur.error = null;
      render();
    } catch (e) {
      if (isAuthError(e)) return lockOut(e);
      cur.loading = false; cur.error = (e && e.message) || '匹配调试数据没有加载出来。';
      render();
    }
  }

  async function fetchConvList(force) {
    if (state.auth !== 'ok') return false;
    if (state.convList.loading) return false;
    if (state.convList.loaded && !force) return true;
    state.convList.loading = true; state.convList.error = null;
    render();
    try {
      var res = await api.labConversations();
      if (state.auth !== 'ok') return false;
      state.convList.data = (res && Array.isArray(res.conversations)) ? res.conversations : [];
      state.convList.loaded = true;
      state.convList.error = null;
    } catch (e) {
      if (isAuthError(e)) { lockOut(e); return false; }
      state.convList.loaded = false;
      state.convList.error = (e && e.message) || '会话列表没有加载出来。';
    }
    state.convList.loading = false;
    applyConvDefaults();
    return true;
  }

  async function loadConversation(convId, force) {
    if (state.auth !== 'ok') return;
    state.conv.convId = convId || state.conv.convId || '';
    if (!state.conv.convId) { render(); return; }
    var cur = state.conv;
    if (!force && cur.data && cur.data.conversation && cur.data.conversation.id === cur.convId) { render(); return; }
    cur.loading = true; cur.error = null;
    render();
    try {
      var data = await api.labConversation(cur.convId);
      if (state.auth !== 'ok') return;
      cur.data = data; cur.loading = false; cur.error = null;
      cur.expandedFeatures = {};
      render();
    } catch (e) {
      if (isAuthError(e)) return lockOut(e);
      cur.loading = false; cur.error = (e && e.message) || '会话详情没有加载出来。';
      cur.data = null;
      render();
    }
  }

  async function ensureConversations(force) {
    if (state.auth !== 'ok') return;
    if (force) { state.convList.loaded = false; state.convList.error = null; }
    if (!state.convList.loaded) {
      if (state.convList.loading) { render(); return; }
      var ok = await fetchConvList(force);
      if (state.auth !== 'ok') return;
      if (state.convList.error) { render(); return; }
      if (!ok) return;
      render();
    }
    var list = Array.isArray(state.convList.data) ? state.convList.data : [];
    if (!list.length) {
      state.conv.data = null; state.conv.error = null;
      render();
      return;
    }
    applyConvDefaults();
    await loadConversation(state.conv.convId, !!force);
  }

  async function ensureExtract(force) {
    if (state.auth !== 'ok') return;
    if (force) { state.convList.loaded = false; state.convList.error = null; }
    if (!state.convList.loaded) {
      if (state.convList.loading) { render(); return; }
      var ok = await fetchConvList(force);
      if (state.auth !== 'ok') return;
      if (state.convList.error) { render(); return; }
      if (!ok) return;
      render();
    }
    applyConvDefaults();
    if (!state.extract.day) state.extract.day = prevDay((state.meta && state.meta.logical_date) || (state.me && state.me.logical_date) || '');
    render();
  }

  async function ensureSection(section, force) {
    if (state.auth !== 'ok') return;
    if (section === 'profile') { await loadProfile(state.profile.userId || activeUserId(state, ''), !!force); return; }
    if (section === 'match') { await loadMatch(state.match.viewerId || activeUserId(state, ''), !!force); return; }
    if (section === 'conversations') { await ensureConversations(!!force); return; }
    if (section === 'extract') { await ensureExtract(!!force); return; }
    render();
  }

  async function runExtract() {
    if (state.auth !== 'ok' || state.extract.loading) return;
    var input = document.querySelector('[data-input="extract-day"]');
    var day = input ? String(input.value || '') : state.extract.day;
    state.extract.day = day;
    var convId = state.extract.convId || '';
    if (!convId) { toast('请先选择会话。', 'error'); return; }
    if (!day) { toast('请选择日期（YYYY-MM-DD）。', 'error'); return; }
    state.extract.loading = true; state.extract.error = null;
    renderPreserve();
    try {
      var res = await api.labExtract(convId, day);
      if (state.auth !== 'ok') return;
      state.extract.result = res;
      state.extract.loading = false;
      state.extract.error = null;
      renderPreserve();
      toast(res && res.eligible === false ? '未抽取（eligible=false），原因见结果。' : '抽取预览完成（不落库）。', 'ok');
    } catch (e) {
      if (isAuthError(e)) return lockOut(e);
      state.extract.loading = false;
      state.extract.result = null;
      state.extract.error = (e && e.message) || '抽取预览失败，请稍后再试。';
      renderPreserve();
      toast(state.extract.error, 'error');
    }
  }

  function copyText(text) {
    if (root.navigator && root.navigator.clipboard && root.navigator.clipboard.writeText) {
      return root.navigator.clipboard.writeText(text).then(function () { return true; }, function () { return legacyCopy(text); });
    }
    return Promise.resolve(legacyCopy(text));
  }
  function legacyCopy(text) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', 'readonly');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      ta.style.top = '0';
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand && document.execCommand('copy');
      document.body.removeChild(ta);
      return !!ok;
    } catch (e) { return false; }
  }
  function copyRaw() {
    if (!state.extract.result || state.extract.result.raw === null || state.extract.result.raw === undefined) {
      toast('没有可复制的 raw JSON（raw = null）。', 'error');
      return;
    }
    var text = pretty(state.extract.result.raw);
    copyText(text).then(function (ok) {
      toast(ok ? 'raw JSON 已复制到剪贴板。' : '复制失败，请手动选中文本复制。', ok ? 'ok' : 'error');
    });
  }

  async function demoLogin() {
    if (state.busyAuth) return;
    state.busyAuth = true; state.accountError = null;
    render();
    try {
      await api.demoLogin('lin');
      root.location.reload();
    } catch (e) {
      state.busyAuth = false;
      state.accountError = (e && e.message) || '演示登录没有成功。';
      render();
      toast(state.accountError, 'error');
    }
  }
  async function logout() {
    try { await api.logout(); } catch (e) { /* still reload into login prompt */ }
    root.location.reload();
  }
  function retrySection() {
    if (state.auth !== 'ok') { root.location.reload(); return; }
    if (state.section === 'profile') { loadProfile(state.profile.userId || activeUserId(state, ''), true); return; }
    if (state.section === 'match') { loadMatch(state.match.viewerId || activeUserId(state, ''), true); return; }
    if (state.section === 'conversations') { ensureConversations(true); return; }
    if (state.section === 'extract') { ensureExtract(true); return; }
    render();
  }
  function toggleCandidate(id) {
    if (!id) return;
    if (state.match.expanded[id]) delete state.match.expanded[id];
    else state.match.expanded[id] = true;
    renderPreserve();
  }
  function toggleFeature(key) {
    if (!key) return;
    if (state.conv.expandedFeatures[key]) delete state.conv.expandedFeatures[key];
    else state.conv.expandedFeatures[key] = true;
    renderPreserve();
  }

  document.addEventListener('click', function (event) {
    var el = event.target && event.target.closest ? event.target.closest('[data-action]') : null;
    if (!el || el.disabled) return;
    var action = el.getAttribute('data-action');
    if (action === 'demo-login') { event.preventDefault(); demoLogin(); return; }
    if (action === 'logout') { event.preventDefault(); logout(); return; }
    if (action === 'retry-boot') { event.preventDefault(); root.location.reload(); return; }
    if (action === 'retry-section') { event.preventDefault(); retrySection(); return; }
    if (action === 'refresh-match') { event.preventDefault(); loadMatch(state.match.viewerId || activeUserId(state, ''), true); return; }
    if (action === 'refresh-conversation') { event.preventDefault(); ensureConversations(true); return; }
    if (action === 'toggle-candidate') { event.preventDefault(); toggleCandidate(el.getAttribute('data-candidate-id')); return; }
    if (action === 'toggle-feature') { event.preventDefault(); toggleFeature(el.getAttribute('data-feature-key')); return; }
    if (action === 'run-extract') { event.preventDefault(); runExtract(); return; }
    if (action === 'copy-json') { event.preventDefault(); copyRaw(); return; }
  });

  document.addEventListener('change', function (event) {
    var t = event.target;
    if (!t || !t.matches) return;
    if (t.matches('[data-select="profile-user"]')) {
      state.profile.userId = t.value;
      state.profile.family = 'all';
      state.profile.data = null;
      loadProfile(t.value, true);
      return;
    }
    if (t.matches('[data-select="profile-family"]')) {
      state.profile.family = t.value || 'all';
      renderPreserve();
      return;
    }
    if (t.matches('[data-select="match-viewer"]')) {
      state.match.viewerId = t.value;
      state.match.data = null;
      state.match.expanded = {};
      loadMatch(t.value, true);
      return;
    }
    if (t.matches('[data-select="conv-conv"]')) {
      state.conv.convId = t.value;
      state.conv.data = null;
      state.conv.expandedFeatures = {};
      loadConversation(t.value, true);
      return;
    }
    if (t.matches('[data-select="extract-conv"]')) {
      state.extract.convId = t.value;
      state.extract.result = null;
      state.extract.error = null;
      renderPreserve();
      return;
    }
    if (t.matches('[data-select="params-family"]')) {
      state.params.family = t.value || 'all';
      renderPreserve();
      return;
    }
    if (t.matches('[data-input="extract-day"]')) {
      state.extract.day = t.value || '';
      state.extract.result = null;
      state.extract.error = null;
      renderPreserve();
    }
  });

  document.addEventListener('input', function (event) {
    var t = event.target;
    if (t && t.matches && t.matches('[data-input="extract-day"]')) {
      state.extract.day = t.value || '';
    }
  });

  root.addEventListener('hashchange', function () {
    if (state.auth !== 'ok') return;
    state.section = parseLabHash(root.location.hash);
    render();
    setScrollTop(0);
    ensureSection(state.section, false);
  });

  boot();
})(typeof window !== 'undefined' ? window : globalThis);
