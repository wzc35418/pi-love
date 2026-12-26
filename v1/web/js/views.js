/* pi-love v1 views — pure HTML-string templates (pilotable in Node, no DOM dependency). */
(function (root) {
  'use strict';

  /* ---------- safe text + shared helpers ---------- */
  function esc(value) {
    return String(value === undefined || value === null ? '' : value).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function text(value, fallback) {
    if (value === undefined || value === null || value === '') return esc(fallback === undefined ? '' : fallback);
    return esc(value);
  }
  function safeAvatarUrl(url) {
    return (typeof url === 'string' && url.charAt(0) === '/' && url.charAt(1) !== '/') ? url : '';
  }
  var TONES = ['peach', 'sage', 'sky', 'rose', 'sand', 'lilac'];
  function toneFor(seed) {
    var s = String(seed || '?'), h = 0;
    for (var i = 0; i < s.length; i++) h = ((h * 31) + s.charCodeAt(i)) >>> 0;
    return TONES[h % TONES.length];
  }
  function avatar(user, size) {
    var u = user || {};
    var name = u.display_name || u.name || '访客';
    var id = u.id || u.user_id || u.candidate_id || name;
    var initial = (Array.from ? Array.from(name.trim())[0] : name.charAt(0)) || '·';
    var src = safeAvatarUrl(u.avatar_url);
    return '<span class="avatar avatar--' + (size || 'md') + ' tone-' + toneFor(id) + '" aria-hidden="true">' +
      '<span class="avatar__initial">' + esc(initial) + '</span>' +
      (src ? '<img class="avatar__img" src="' + esc(src) + '" alt="" loading="lazy" data-avatar-img="1">' : '') +
      '</span>';
  }

  var ICONS = {
    back: '<path d="M15 5l-7 7 7 7"/>',
    refresh: '<path d="M20 11a8 8 0 10-2.3 5.7M20 4v7h-7"/>',
    chat: '<path d="M4 5h16v11H9l-5 4z"/>',
    users: '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.4 2.7-5.5 6-5.5s6 2.1 6 5.5"/><path d="M16.5 5.6a3 3 0 010 5.2M18 14.8c2.1.7 3 2.5 3 5.2"/>',
    user: '<circle cx="12" cy="8" r="3.6"/><path d="M4.5 20c0-3.7 3.2-6 7.5-6s7.5 2.3 7.5 6"/>',
    sparkle: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
    shield: '<path d="M12 3 L19 6 L19 12 C19 16.2 16.2 19.4 12 21 C7.8 19.4 5 16.2 5 12 L5 6 Z"/><path d="M9 12 L11 14 L15 10"/>',
    flag: '<path d="M5 21V4M5 5h11l-2 4 2 4H5"/>',
    leaf: '<path d="M5 19c9 0 14-5 14-14-9 0-14 5-14 14zM5 19l9-9"/>',
    lock: '<rect x="5" y="10" width="14" height="10" rx="2"/><path d="M8 10V7a4 4 0 018 0v3"/>',
    send: '<path d="M4 12l16-8-6 16-2.5-6.5z"/><path d="M11.5 13.5L20 4"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
    alert: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
    ban: '<circle cx="12" cy="12" r="8.5"/><path d="M6 6l12 12"/>',
    archive: '<rect x="4" y="5" width="16" height="4" rx="1"/><path d="M6 9v10h12V9M10 13h4"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v6M12 7.5h.01"/>',
    chevron: '<path d="M9 5 L16 12 L9 19"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    eyeOff: '<path d="M3 3l18 18M10.6 6.2A9.5 9.5 0 0112 6c5 0 8.5 4.5 9.5 6-.4.6-1.3 1.8-2.6 3M6.4 7.6C4.4 9 3.2 11.2 2.5 12c1 1.5 4.5 6 9.5 6 1.2 0 2.3-.2 3.3-.6"/>'
  };
  function icon(name, cls) {
    var p = ICONS[name] || ICONS.info;
    return '<svg class="icon' + (cls ? ' ' + cls : '') + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + p + '</svg>';
  }

  function fmtTime(iso, logicalDate) {
    var s = String(iso || '');
    var m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(s);
    if (!m) return s ? esc(s) : '';
    var date = m[1] + '-' + m[2] + '-' + m[3], time = m[4] + ':' + m[5];
    if (logicalDate && date === logicalDate) return time;
    if (logicalDate && m[1] === logicalDate.slice(0, 4)) return m[2] + '-' + m[3] + ' ' + time;
    return date + ' ' + time;
  }
  function fmtDate(iso) { return String(iso || '').slice(0, 10); }
  function stateText(state) {
    if (state === 'hidden') return '已隐藏';
    if (state === 'ended') return '已结束';
    return '进行中';
  }
  function fmtNum(value, digits) {
    var n = Number(value);
    if (!isFinite(n)) return '—';
    return n.toFixed(digits === undefined ? 2 : digits);
  }

  /* ---------- conversation card semantics ---------- */
  function matchingStates(consent) {
    var c = consent || {};
    return {
      me: c.my_status === 'granted',
      peer: c.peer_status === 'granted',
      both: c.my_status === 'granted' && c.peer_status === 'granted'
    };
  }
  function consentText(consent) {
    var s = matchingStates(consent);
    if (s.both) return '双方都已开启匹配';
    if (s.me) return '你已开启匹配；对方已关闭，会话动态暂不更新';
    if (s.peer) return '对方已开启匹配；你已关闭，只有对方收到匹配更新';
    return '双方都已关闭匹配';
  }
  function cardTags(card) {
    var c = (card && card.consent) || {};
    var tags = [];
    if (card.is_friend || card.friend_state === 'friends') tags.push({ text: '好友 · 置顶', cls: 'badge--friend' });
    var s = matchingStates(c);
    if (s.both) tags.push({ text: '匹配中', cls: 'badge--ok' });
    else if (s.me) tags.push({ text: '你开启 · 对方关闭', cls: 'badge--quiet' });
    else if (s.peer) tags.push({ text: '对方开启 · 你关闭', cls: 'badge--quiet' });
    else tags.push({ text: '匹配已关闭', cls: 'badge--quiet' });
    if (card.friend_state === 'pending_out') tags.push({ text: '好友邀请已发出', cls: 'badge--quiet' });
    if (card.friend_state === 'pending_in') tags.push({ text: '对方想加你好友', cls: 'badge--warn' });
    return tags;
  }
  function cardOpacity(card) {
    if (!card) return 1;
    if (card.is_friend || card.friend_state === 'friends') return 1;
    var v = card.dynamics ? Number(card.dynamics.opacity) : 1;
    if (!isFinite(v)) v = 1;
    return Math.max(0.2, Math.min(1, v));
  }
  function cardSubcopy(card) {
    if (!card) return '';
    var c = card.consent || {}, d = card.dynamics || {};
    if (card.is_friend || card.friend_state === 'friends') return '好友会话一直保留、置顶不淡化';
    if (card.state === 'hidden') return '已隐藏 · 可在历史恢复中找回';
    if (card.state === 'ended') return '已结束 · 可在历史恢复中找回';
    var s = matchingStates(c);
    if (!s.both) return s.me || s.peer ? '只有一方开启匹配，卡片动态暂不更新' : '双方都关闭了匹配，卡片动态暂停更新';
    if (Number(d.presence) < 0.42) return '安静了一阵，仍在这里；主动说句话，会亮一点';
    if (d.state === 'default') return '还没生成动态，或有一方关闭了匹配';
    return '';
  }
  function tagsHtml(tags) {
    return '<div class="badges">' + (tags || []).map(function (t) {
      return '<span class="badge ' + esc(t.cls || '') + '">' + esc(t.text) + '</span>';
    }).join('') + '</div>';
  }
  function profileBlock(summary, opts) {
    opts = opts || {};
    var s = summary || {};
    var tags = Array.isArray(s.public_tags) ? s.public_tags : [];
    var line = s.public_line || '';
    if (!tags.length && !line) return opts.empty || '';
    return '<div class="tags">' + tags.map(function (t) { return '<span class="tag">' + esc(t) + '</span>'; }).join('') + '</div>' +
      (line ? '<p class="profile-line">' + esc(line) + '</p>' : '');
  }

  /* ---------- message helpers ---------- */
  function mergeMessages(existing, incoming) {
    var byId = {};
    var out = [];
    (existing || []).concat(incoming || []).forEach(function (m) {
      if (!m || m.id === undefined || m.id === null) return;
      var key = String(m.id);
      if (!byId[key]) { byId[key] = true; out.push(m); }
    });
    out.sort(function (a, b) { return Number(a.seq) - Number(b.seq); });
    return out;
  }
  function renderMessages(messages, meId, logicalDate) {
    var list = (messages || []).slice().sort(function (a, b) { return Number(a.seq) - Number(b.seq); });
    if (!list.length) return '<div class="empty empty--chat"><div class="empty__title">还没有消息</div>从下面的话题开始，或简单说声嗨。</div>';
    var out = [], lastDate = '';
    list.forEach(function (m) {
      var d = fmtDate(m.created_at);
      if (d && d !== lastDate) {
        out.push('<div class="chat-date">' + esc(d) + '</div>');
        lastDate = d;
      }
      var mine = m.sender_id === meId;
      out.push('<div class="msg ' + (mine ? 'msg--me' : 'msg--peer') + '" data-seq="' + esc(m.seq) + '">' +
        '<div class="msg__bubble">' + esc(m.body) + '</div>' +
        '<div class="msg__meta">' + esc(fmtTime(m.created_at, logicalDate)) + '</div>' +
        '</div>');
    });
    return out.join('');
  }

  /* ---------- onboarding payload helpers ---------- */
  function isAnswered(q, value) {
    if (!q || value === undefined || value === null) return false;
    if (q.kind === 'likert' || q.kind === 'slider') return String(value) !== '' && isFinite(Number(value));
    if (q.kind === 'multi_select' || q.kind === 'multi_select_selected_only') return Array.isArray(value) && value.length > 0;
    if (q.kind === 'open_text') return typeof value === 'string' && value.trim() !== '';
    return false;
  }
  function kindLabel(kind) {
    if (kind === 'likert') return '量表';
    if (kind === 'slider') return '滑块';
    if (kind === 'multi_select' || kind === 'multi_select_selected_only') return '多选';
    if (kind === 'open_text') return '开放题';
    return '题目';
  }
  function sliderHint(value, q) {
    var low = (q && q.low_label) || '这一端';
    var high = (q && q.high_label) || '那一端';
    var v = Number(value);
    if (!isFinite(v)) return '';
    if (v <= 0.25) return '更靠近「' + low + '」';
    if (v >= 0.75) return '更靠近「' + high + '」';
    return '在「' + low + '」与「' + high + '」之间';
  }
  function prefHint(value) {
    var v = Number(value);
    if (!isFinite(v)) return '在相近与互补之间';
    if (v <= 0.25) return '更靠近「更想相近」';
    if (v >= 0.75) return '更靠近「更想互补」';
    return '在相近与互补之间';
  }
  function countAnswered(questions, answers, skipped) {
    return (questions || []).reduce(function (n, q) {
      if (skipped && skipped[q.id]) return n;
      return n + (isAnswered(q, answers ? answers[q.id] : undefined) ? 1 : 0);
    }, 0);
  }
  function buildOnboardingPayload(data, answers, skipped) {
    var qs = (data && data.questions) || [];
    answers = answers || {};
    skipped = skipped || {};
    var out = {};
    for (var i = 0; i < qs.length; i++) {
      var q = qs[i];
      if (skipped[q.id]) continue;
      var v = answers[q.id];
      if (!isAnswered(q, v)) continue;
      var min, max, err;
      if (q.kind === 'likert') {
        var n = Number(v);
        if (!Number.isInteger(n) || n < 1 || n > 7) return { ok: false, message: '「' + q.id + '」需要选择 1 到 7 之间的选项，或留空跳过。' };
        out[q.id] = n;
      } else if (q.kind === 'slider') {
        var s = Number(v);
        if (!isFinite(s) || s < 0 || s > 1) return { ok: false, message: '「' + q.id + '」的滑块位置不在允许范围内，或留空跳过。' };
        out[q.id] = s;
      } else if (q.kind === 'multi_select' || q.kind === 'multi_select_selected_only') {
        if (!Array.isArray(v) || !v.length) continue;
        var allowed = (q.options || []).map(function (o) { return o.id; });
        if (allowed.length && v.some(function (x) { return allowed.indexOf(x) === -1; })) {
          return { ok: false, message: '「' + q.id + '」里包含了无法识别的选项，请重新选择。' };
        }
        min = (q.min_select === null || q.min_select === undefined) ? 1 : Number(q.min_select);
        max = (q.max_select === null || q.max_select === undefined) ? v.length : Number(q.max_select);
        if (v.length < min || v.length > max) {
          return { ok: false, message: '「' + q.id + '」需要选择 ' + min + '–' + max + ' 项，或留空跳过。' };
        }
        err = []; /* unique, preserve option order as chosen */
        var seen = {};
        v.forEach(function (x) { var k = String(x); if (!seen[k]) { seen[k] = true; err.push(x); } });
        out[q.id] = err;
      } else if (q.kind === 'open_text') {
        var t = String(v).trim();
        if (!t) continue;
        if (t.length > 2000) return { ok: false, message: '「' + q.id + '」写得太长了，请精简到 2000 字以内。' };
        out[q.id] = t;
      }
    }
    return { ok: true, answers: out };
  }

  /* ---------- shared chrome ---------- */
  function header(state, title, opts) {
    opts = opts || {};
    var me = state.me;
    var date = me && me.logical_date ? '<span class="date-chip">' + esc(me.logical_date) + '</span>' : '';
    var admin = (me && me.user && me.user.is_admin && opts.adminLink !== false) ? '<a class="pill-link" href="#/admin">管理</a>' : '';
    var left = opts.back ? '<a class="icon-btn" href="' + esc(opts.back) + '" aria-label="返回">' + icon('back') + '</a>' : '';
    var brand = opts.back ? '<div class="topbar__title">' + esc(title || '') + '</div>' : '<div class="topbar__brand">' + esc(title || 'pi-love') + '</div>';
    return '<header class="topbar"><div class="topbar__row">' + left + brand +
      '<div class="topbar__right">' + date + admin + '</div></div>' +
      (opts.sub ? '<div class="topbar__sub">' + esc(opts.sub) + '</div>' : '') + '</header>';
  }
  function tabbar(active) {
    var items = [
      { name: 'recommendations', label: '推荐', href: '#/recommendations', icon: 'sparkle' },
      { name: 'chats', label: '会话', href: '#/chats', icon: 'chat' },
      { name: 'contacts', label: '通讯录', href: '#/contacts', icon: 'users' },
      { name: 'me', label: '我的', href: '#/me', icon: 'user' }
    ];
    return '<nav class="tabbar" aria-label="主导航">' + items.map(function (it) {
      return '<a class="tabbar__item' + (active === it.name ? ' is-active' : '') + '" href="' + it.href + '"' + (active === it.name ? ' aria-current="page"' : '') + '>' + icon(it.icon) + '<span>' + esc(it.label) + '</span></a>';
    }).join('') + '</nav>';
  }
  function frame(state, active, content) {
    return '<div class="app-frame">' + header(state, 'pi-love') + '<main class="page page--with-nav" id="main">' + content + '</main>' + tabbar(active) + '</div>';
  }
  function loadingBlock(label) {
    return '<div class="loading" role="status"><span class="spinner"></span><span>' + esc(label || '正在加载…') + '</span></div>';
  }
  function errorBox(message, action, label) {
    return '<div class="error-box" role="alert">' + esc(message || '加载失败，请重试。') + (action ? ' <button type="button" class="link-btn" data-action="' + esc(action) + '">' + esc(label || '重试') + '</button>' : '') + '</div>';
  }
  function emptyState(title, line, actionHtml) {
    return '<div class="empty"><div class="empty__title">' + esc(title) + '</div>' + (line ? '<div>' + esc(line) + '</div>' : '') + (actionHtml ? '<div class="btn-row" style="justify-content:center;margin-top:10px;">' + actionHtml + '</div>' : '') + '</div>';
  }
  function loadingPage(state, title) {
    return '<div class="app-frame">' + header(state, title || 'pi-love', { adminLink: false }) +
      '<main class="page" id="main">' + loadingBlock('正在加载…') + '</main></div>';
  }
  function errorPage(state, message) {
    return '<div class="app-frame">' + header(state, 'pi-love', { adminLink: false }) +
      '<main class="page" id="main"><div class="state-panel" role="alert"><div class="state-panel__title">没能加载</div>' +
      '<div class="state-panel__text">' + esc(message || '请求没有成功，请稍后再试。') + '</div>' +
      '<div class="btn-row"><button type="button" class="btn btn--primary btn--small" data-action="retry-route">重试</button>' +
      (state.me ? '<a class="btn btn--secondary btn--small" href="#/recommendations">回推荐</a>' : '<a class="btn btn--secondary btn--small" href="#/login">去登录</a>') +
      '</div></div></main></div>';
  }
  function notFound(state) {
    return '<div class="app-frame">' + header(state, 'pi-love', { adminLink: false }) +
      '<main class="page" id="main"><div class="state-panel"><div class="state-panel__title">这里没有内容</div>' +
      '<div class="state-panel__text">链接可能已经失效，或者这个页面不存在。</div>' +
      '<div class="btn-row"><a class="btn btn--primary btn--small" href="#/recommendations">回推荐</a></div></div></main></div>';
  }

  /* ---------- login ---------- */
  function login(state) {
    var l = state.login || {};
    var users = Array.isArray(l.demoUsers) ? l.demoUsers : [];
    var dateText = l.logicalDate || '登录后显示';
    var demoHtml;
    if (l.demoLoading) demoHtml = loadingBlock('正在加载演示账号…');
    else if (l.demoUsersError) demoHtml = errorBox(l.demoUsersError, 'retry-demo-users', '重新加载');
    else if (!users.length) demoHtml = emptyState('暂时没有演示账号', '请直接使用下方邮箱登录或注册。');
    else demoHtml = '<div class="demo-grid">' + users.map(function (u) {
      return '<button type="button" class="demo-btn" data-action="demo-login" data-user-id="' + esc(u.id) + '"' + (l.busy ? ' disabled' : '') + '>' +
        avatar(u, 'sm') + '<span style="min-width:0;"><span class="demo-btn__name" style="display:block;">' + esc(u.display_name) + '</span>' +
        '<span class="demo-btn__tag" style="display:block;">' + esc(u.tagline || '演示账号') + '</span></span></button>';
    }).join('') + '</div>';
    var isRegister = l.tab === 'register';
    var formHtml = isRegister
      ? '<form class="form" data-form="register" novalidate>' +
        '<label class="field"><span class="field__label">怎么称呼你</span><input class="input" name="display_name" autocomplete="nickname" placeholder="例如：小满" maxlength="40" required></label>' +
        '<label class="field"><span class="field__label">邮箱</span><input class="input" name="email" type="email" autocomplete="email" placeholder="you@example.com" required></label>' +
        '<label class="field"><span class="field__label">密码</span><input class="input" name="password" type="password" autocomplete="new-password" placeholder="至少 6 位" minlength="6" required></label>' +
        '<button type="submit" class="btn btn--primary btn--block"' + (l.busy ? ' disabled' : '') + '>' + (l.busy ? '正在注册…' : '注册并开始') + '</button>' +
        '<p class="form-hint">注册后先完成问卷；之后可以再回来登录。</p></form>'
      : '<form class="form" data-form="login" novalidate>' +
        '<label class="field"><span class="field__label">邮箱</span><input class="input" name="email" type="email" autocomplete="username" placeholder="you@example.com" required></label>' +
        '<label class="field"><span class="field__label">密码</span><input class="input" name="password" type="password" autocomplete="current-password" placeholder="输入密码" required></label>' +
        '<button type="submit" class="btn btn--primary btn--block"' + (l.busy ? ' disabled' : '') + '>' + (l.busy ? '正在登录…' : '登录') + '</button>' +
        '<p class="form-hint">演示账号可直接用邮箱 + 密码登录，或点击上方账号一键进入。</p></form>';
    return '<main class="login-wrap" id="main"><div class="login-hero">' +
      '<span class="login-hero__mark" aria-hidden="true">♡</span>' +
      '<h1>pi-love</h1><p>慢一点认识，认真一点靠近。</p>' +
      '<div><span class="date-chip">逻辑日期：' + esc(dateText) + '</span></div></div>' +
      '<section class="card login-card"><div class="section__head"><h2>演示账号 · 一键登录</h2><span class="muted small">本地演示</span></div>' + demoHtml + '</section>' +
      '<section class="card login-card"><div class="pill-tabs" role="tablist">' +
      '<button type="button" class="pill-tab' + (!isRegister ? ' is-active' : '') + '" role="tab" aria-selected="' + (!isRegister) + '" data-action="set-login-tab" data-tab="login">邮箱登录</button>' +
      '<button type="button" class="pill-tab' + (isRegister ? ' is-active' : '') + '" role="tab" aria-selected="' + isRegister + '" data-action="set-login-tab" data-tab="register">注册新账号</button></div>' +
      formHtml + (l.error ? '<div class="error-box" role="alert" style="margin-top:10px;">' + esc(l.error) + '</div>' : '') + '</section>' +
      '<p class="login-foot">本地演示版 · 数据保存在本机 · 登录状态保存在 HttpOnly Cookie<br>无外部字体、图片与第三方脚本</p></main>';
  }

  /* ---------- onboarding ---------- */
  function questionCard(q, idx, total, value, skipped) {
    var id = q.id;
    var kind = q.kind;
    var ans = isAnswered(q, value);
    var disabled = skipped ? ' disabled' : '';
    var head = '<div class="q-head"><span class="q-num">第 ' + (idx + 1) + ' / ' + (total || '—') + ' 题 · ' + esc(kindLabel(kind)) + '</span>' +
      (skipped ? '<span class="badge badge--quiet">已跳过</span>' : (ans ? '<span class="badge badge--ok">已回答</span>' : '')) + '</div>';
    var controls = '';
    var hint = '';
    if (kind === 'likert') {
      var chosen = ans ? Number(value) : null;
      controls = '<div class="likert" role="group" aria-label="' + esc(q.prompt || '选择程度') + '">' +
        [1, 2, 3, 4, 5, 6, 7].map(function (n) {
          return '<button type="button" class="likert__btn' + (chosen === n ? ' is-active' : '') + '" data-action="pick-likert" data-qid="' + esc(id) + '" data-value="' + n + '" aria-pressed="' + (chosen === n) + '" aria-label="' + esc((q.low_label || '程度低') + '到' + (q.high_label || '程度高') + '，第 ' + n + ' 档') + '"' + disabled + '>' + n + '</button>';
        }).join('') + '</div>' +
        '<div class="likert-labels"><span>' + text(q.low_label, '') + '</span><span>' + text(q.high_label, '') + '</span></div>';
    } else if (kind === 'slider') {
      var sv = (ans && typeof Number(value) === 'number') ? Number(value) : 0.5;
      controls = '<input type="range" class="slider" data-input="onboarding-slider" data-qid="' + esc(id) + '" min="0" max="1" step="0.05" value="' + esc(sv) + '" aria-label="' + esc(q.prompt || '滑块选择') + '" aria-valuetext="' + esc(ans ? sliderHint(sv, q) : '尚未选择') + '"' + disabled + '>' +
        '<div class="slider__labels"><span>' + text(q.low_label, '') + '</span><span>' + text(q.high_label, '') + '</span></div>' +
        '<div class="slider__hint" data-slider-hint="' + esc(id) + '">' + esc(skipped ? '已跳过（不会提交）' : (ans ? sliderHint(sv, q) : '拖动滑块选择（不拖动 = 跳过）')) + '</div>';
    } else if (kind === 'multi_select' || kind === 'multi_select_selected_only') {
      var selected = Array.isArray(value) ? value : [];
      var opts = Array.isArray(q.options) ? q.options : [];
      var max = (q.max_select === null || q.max_select === undefined) ? null : Number(q.max_select);
      var min = (q.min_select === null || q.min_select === undefined) ? null : Number(q.min_select);
      var limit = max !== null && selected.length >= max;
      if (!opts.length) {
        controls = '<div class="note">这道题暂时没有可选项，可以先跳过，稍后再回来。</div>';
      } else {
        controls = '<div class="options">' + opts.map(function (o) {
          var on = selected.indexOf(o.id) !== -1;
          var dis = skipped || (!on && limit);
          return '<button type="button" class="option' + (on ? ' is-active' : '') + '" data-action="toggle-option" data-qid="' + esc(id) + '" data-option-id="' + esc(o.id) + '" aria-pressed="' + on + '"' + (dis ? ' disabled' : '') + '>' +
            '<span class="option__tick" aria-hidden="true"></span><span>' + esc(o.label) + '</span></button>';
        }).join('') + '</div>';
        if (min !== null || max !== null) {
          hint = '可选 ' + (min === null ? 1 : min) + '–' + (max === null ? opts.length : max) + ' 项；留空 = 跳过。';
        }
      }
    } else if (kind === 'open_text') {
      controls = '<textarea class="textarea" data-input="onboarding-text" data-qid="' + esc(id) + '" rows="3" maxlength="1000" placeholder="想写就写一点（留空 = 跳过）"' + disabled + '>' + (skipped ? '' : esc(value || '')) + '</textarea>' +
        '<div class="note" style="margin-top:5px;">开放题不进入公开摘要，也不会展示给其他人。</div>';
    } else {
      controls = '<div class="note">这道题暂时无法显示，可以先跳过。</div>';
    }
    return '<section class="card q-card' + (skipped ? ' q-card--skipped' : '') + '" data-qid="' + esc(id) + '">' +
      head + '<div class="q-prompt">' + esc(q.prompt || '') + '</div>' +
      (q.helper ? '<div class="q-helper">' + esc(q.helper) + '</div>' : '') +
      '<div class="q-controls">' + controls + (hint ? '<div class="q-helper">' + esc(hint) + '</div>' : '') + '</div>' +
      '<div class="q-skip-row"><span class="q-skip-state">' + esc(skipped ? '已跳过（不会提交）' : (ans ? '已回答' : '留空 = 跳过')) + '</span>' +
      '<button type="button" class="link-btn" data-action="toggle-skip" data-qid="' + esc(id) + '">' + (skipped ? '恢复作答' : '跳过此题') + '</button></div>' +
      '</section>';
  }
  function onboarding(state) {
    var ob = state.onboarding || {};
    var d = ob.data;
    var me = state.me;
    if (!d) {
      return '<div class="app-frame">' + header(state, 'pi-love', { adminLink: false }) + '<main class="page" id="main">' + (ob.error ? errorBox(ob.error, 'retry-route', '重试') : loadingBlock('正在加载题目…')) + '</main></div>';
    }
    var qs = Array.isArray(d.questions) ? d.questions : [];
    var answers = ob.answers || {}, skipped = ob.skipped || {};
    var done = countAnswered(qs, answers, skipped);
    var cards = qs.map(function (q, i) { return questionCard(q, i, d.total || qs.length, answers[q.id], !!skipped[q.id]); }).join('');
    return '<div class="app-frame">' + header(state, 'pi-love', { adminLink: false, right: '' }) +
      '<main class="onb-wrap" id="main">' +
      '<div class="onb-intro"><h1>先认识一下你</h1><p>没有对错，选你此刻真实的感觉就好。每题都可以跳过，提交后不能修改。</p>' +
      '<div class="onb-meta"><span class="badge badge--quiet">共 ' + esc(d.total || qs.length) + ' 题</span><span class="badge badge--quiet">可跳过</span>' +
      '<span class="badge badge--ok" data-onb-progress>已回答 ' + done + ' 题</span></div></div>' +
      '<div class="callout callout--sage"><span class="callout__icon">' + icon('info') + '</span><span>提交后会生成只读的公开摘要。之后没有修改入口，请按自己的节奏作答。</span></div>' +
      cards +
      '<div class="onb-submit-bar">' +
      (ob.error ? '<div class="error-box" role="alert">' + esc(ob.error) + '</div>' : '') +
      '<div class="onb-progress"><span>已作答 <b>' + done + '</b> / ' + esc(d.total || qs.length) + ' 题</span><span class="muted">未作答的题会作为跳过处理</span></div>' +
      '<button type="button" class="btn btn--primary btn--block" data-action="submit-onboarding"' + (ob.busy ? ' disabled' : '') + '>' + (ob.busy ? '正在提交…' : '提交问卷') + '</button>' +
      '<div class="note center">提交后不可修改；如想重新开始，可先在管理端重置演示数据。</div></div>' +
      '</main></div>';
  }

  /* ---------- recommendations ---------- */
  function recommendations(state) {
    var me = state.me;
    var recs = state.recs || {};
    var completed = !!(me && me.onboarding && me.onboarding.completed);
    var body = '';
    if (!completed) {
      body = '<div class="state-panel"><div class="state-panel__title">先完成问卷，再看见彼此</div>' +
        '<div class="state-panel__text">花几分钟回答几道题，我们会据此生成你的公开摘要，也会把合适的人带到这里。题目可以跳过，提交后不可修改。</div>' +
        '<div class="btn-row"><a class="btn btn--primary btn--small" href="#/onboarding">去做问卷</a></div></div>';
    } else if (!recs.data && !recs.error) {
      body = loadingBlock('正在看看谁在这里…');
    } else if (recs.error) {
      body = '<div class="state-panel"><div class="state-panel__title">推荐暂时没有加载出来</div><div class="state-panel__text">' + esc(recs.error) + '</div><div class="btn-row"><button type="button" class="btn btn--primary btn--small" data-action="retry-route">重试</button></div></div>';
    } else {
      var items = Array.isArray(recs.data.items) ? recs.data.items : [];
      if (!items.length) {
        body = '<div class="state-panel"><div class="state-panel__title">此刻没有新的推荐</div><div class="state-panel__text">可能你已经认识了这里合适的人，或者一些条件暂时把大家隔开了。过一阵再来看看，也可以去会话里继续聊。</div><div class="btn-row"><button type="button" class="btn btn--secondary btn--small" data-action="retry-route">刷新看看</button><a class="btn btn--primary btn--small" href="#/chats">去会话</a></div></div>';
      } else {
        body = '<div class="rec-list">' + items.map(function (it) {
          var sm = it.profile_summary || {};
          var tags = Array.isArray(sm.public_tags) ? sm.public_tags : [];
          return '<a class="rec-card" href="#/rec/' + encodeURIComponent(String(it.candidate_id)) + '">' +
            avatar({ id: it.candidate_id, display_name: it.display_name, avatar_url: it.avatar_url }, 'lg') +
            '<div class="rec-card__body"><div class="rec-card__top"><span class="rec-card__name">' + esc(it.display_name) + '</span></div>' +
            (sm.public_line ? '<div class="rec-card__line">' + esc(sm.public_line) + '</div>' : '') +
            (tags.length ? '<div class="rec-card__tags tags">' + tags.map(function (t) { return '<span class="tag">' + esc(t) + '</span>'; }).join('') + '</div>' : '') +
            '<div class="rec-card__foot"><span>看看可能的共同点</span><span class="rec-card__go">打开 ' + icon('chevron') + '</span></div>' +
            '</div></a>';
        }).join('') + '</div>';
      }
    }
    var date = (recs.data && recs.data.date) || (me && me.logical_date) || '';
    var expectation = me && me.relationship_expectation;
    var expectationNote = expectation === 'friend_only'
      ? '当前关系预期：只交朋友 —— 推荐里不会出现「期待发展关系」的人。'
      : (expectation === 'romance_only'
        ? '当前关系预期：期待发展关系 —— 推荐里不会出现「只交朋友」的人。'
        : '');
    return frame(state, 'recommendations',
      '<div class="page-head"><div><h1>推荐</h1><p>' + (date ? '根据 ' + esc(date) + ' 的逻辑日期呈现' : '今天遇见的人') + '</p></div></div>' +
      '<div class="callout callout--rose" style="margin-bottom:12px;"><span class="callout__icon">' + icon('sparkle') + '</span><span>这里只展示彼此可能聊得来的线索，没有名次，也没有任何数字。聊起来，才知道。 </span></div>' +
      (expectationNote ? '<div class="callout callout--mist" style="margin-bottom:12px;"><span class="callout__icon">' + icon('shield') + '</span><span>' + esc(expectationNote) + '</span></div>' : '') +
      body);
  }

  function recDetail(state) {
    var rd = state.recDetail || {};
    var data = rd.data;
    var content;
    if (!data && !rd.error) content = loadingBlock('正在读 TA 的摘要…');
    else if (rd.error) content = '<div class="state-panel"><div class="state-panel__title">没能打开这份推荐</div><div class="state-panel__text">' + esc(rd.error) + '</div><div class="btn-row"><a class="btn btn--secondary btn--small" href="#/recommendations">回推荐</a><button type="button" class="btn btn--primary btn--small" data-action="retry-route">重试</button></div></div>';
    else {
      var sm = data.profile_summary || {};
      var tags = Array.isArray(sm.public_tags) ? sm.public_tags : [];
      var reasons = Array.isArray(data.reasons) ? data.reasons : [];
      content = '<div class="card"><div class="rec-hero">' + avatar({ id: data.candidate_id, display_name: data.display_name, avatar_url: data.avatar_url }, 'xl') +
        '<div style="min-width:0;"><div class="rec-hero__name">' + esc(data.display_name) + '</div>' +
        (sm.public_line ? '<div class="rec-hero__line">' + esc(sm.public_line) + '</div>' : '') +
        (tags.length ? '<div class="tag-list">' + tags.map(function (t) { return '<span class="tag">' + esc(t) + '</span>'; }).join('') + '</div>' : '') +
        '</div></div></div>' +
        '<div class="section-title">可能的相处线索</div>' +
        (reasons.length ? '<div class="reasons">' + reasons.map(function (r) {
          var cls = r.type === 'complement' ? 'reason--complement' : 'reason--common';
          return '<div class="reason ' + cls + '"><div class="reason__label">' + esc(r.label || (r.type === 'complement' ? '可能的互补点' : '可能的共同点')) + '</div>' +
            '<div class="reason__text">' + esc(r.text || '') + '</div></div>';
        }).join('') + '</div>' : '<div class="card note">现在的了解还不多，聊起来也许会找到一些共同点。理由只来自公开摘要与问卷里的非敏感线索，不展示任何具体回答。</div>') +
        '<div class="rec-actions">' +
        '<button type="button" class="btn btn--primary btn--block" data-action="start-chat" data-target="' + esc(data.candidate_id) + '">开始聊天</button>' +
        '<p class="note center">不需要先同意用于匹配，也可以先普通聊聊；之后随时可以决定。</p>' +
        '<div class="rec-safety"><button type="button" class="link-btn" data-action="open-block" data-user-id="' + esc(data.candidate_id) + '" data-name="' + esc(data.display_name) + '" data-from="detail">屏蔽 TA</button>' +
        '<button type="button" class="link-btn" data-action="open-report" data-user-id="' + esc(data.candidate_id) + '" data-name="' + esc(data.display_name) + '" data-from="detail">举报 TA</button></div>' +
        '</div>';
    }
    return '<div class="app-frame">' + header(state, '推荐详情', { back: '#/recommendations', adminLink: false }) +
      '<main class="page" id="main">' + content + '</main></div>';
  }

  /* ---------- chats ---------- */
  function chats(state) {
    var cl = state.chatList || {};
    var me = state.me;
    var date = me ? me.logical_date : '';
    var content;
    if (cl.error) {
      content = '<div class="state-panel"><div class="state-panel__title">会话暂时没有加载出来</div><div class="state-panel__text">' + esc(cl.error) + '</div><div class="btn-row"><button type="button" class="btn btn--primary btn--small" data-action="retry-route">重试</button></div></div>';
    } else if (!cl.data) {
      content = loadingBlock('正在加载会话…');
    } else {
      var items = Array.isArray(cl.data.items) ? cl.data.items : [];
      content = '<div class="chats-toolbar"><span class="note">按服务端顺序呈现 · 每 2 秒刷新</span><span class="muted small">隐藏 / 结束的会话在历史恢复里</span></div>' +
        '<div class="callout callout--mist chats-tip"><span class="callout__icon">' + icon('leaf') + '</span><span>卡片会随着每天的相处慢慢变淡，但不会消失；再安静，也一直在这里。点开聊天后，文字不会变淡。</span></div>' +
        (items.length ? '<div class="conv-list">' + items.map(function (c) {
          var peer = c.peer || {};
          var lm = c.last_message || null;
          var opacity = cardOpacity(c);
          return '<a class="conv-card" href="#/chat/' + encodeURIComponent(String(c.conversation_id)) + '" style="opacity:' + opacity.toFixed(2) + ';" aria-label="与 ' + esc(peer.display_name || '对方') + ' 的会话">' +
            avatar(peer, 'md') +
            '<div class="conv-card__body"><div class="conv-card__top"><span class="conv-card__name">' + esc(peer.display_name || '对方') + '</span>' +
            '<span class="conv-card__time">' + (lm && lm.created_at ? esc(fmtTime(lm.created_at, date)) : '') + '</span></div>' +
            '<div class="conv-card__preview">' + (lm && lm.body ? esc(lm.body) : '还没有消息，和 TA 打个招呼吧') + '</div>' +
            '<div class="conv-card__sub">' + esc(cardSubcopy(c)) + '</div>' +
            '<div class="conv-card__meta">' + tagsHtml(cardTags(c)) + '</div></div>' +
            '<span class="conv-card__chev" aria-hidden="true">' + icon('chevron') + '</span></a>';
        }).join('') + '</div>'
          : '<div class="state-panel"><div class="state-panel__title">还没有会话</div><div class="state-panel__text">去推荐里看看，或者从通讯录找一位好友开始聊天。</div><div class="btn-row"><a class="btn btn--primary btn--small" href="#/recommendations">看看推荐</a></div></div>');
    }
    var unread = Number(me && me.unread_total) || 0;
    return frame(state, 'chats',
      '<div class="page-head"><div><h1>会话</h1><p>' + (date ? esc(date) + ' · ' : '') + '按每天的相处轻轻变化</p></div>' +
      '<a class="btn btn--ghost btn--small" href="#/history">历史恢复' + (unread > 0 ? ' <span class="badge badge--warn">' + unread + ' 条未读</span>' : '') + '</a></div>' + content);
  }

  /* ---------- chat ---------- */
  function chatChrome(card, state) {
    card = card || {};
    var c = card.consent || {};
    var friendState = card.friend_state || 'none';
    var isFriend = !!(card.is_friend || friendState === 'friends');
    var my = c.my_status || 'revoked';
    var peerOn = c.peer_status === 'granted';
    var bothOn = my === 'granted' && peerOn;
    var peer = card.peer || {};
    var convState = card.state || 'active';
    var consentBadge;
    if (bothOn) consentBadge = '<span class="badge badge--ok">双方都已开启</span>';
    else if (my === 'granted') consentBadge = '<span class="badge badge--quiet">你已开启 · 对方关闭</span>';
    else if (peerOn) consentBadge = '<span class="badge badge--quiet">对方开启 · 你关闭</span>';
    else consentBadge = '<span class="badge badge--quiet">双方都已关闭</span>';

    var consentBtn = my === 'granted'
      ? '<button type="button" class="btn btn--secondary btn--small" data-action="toggle-matching">关闭我的匹配</button>'
      : '<button type="button" class="btn btn--primary btn--small" data-action="toggle-matching">开启我的匹配</button>';
    var consentNote = '匹配是账号级开关，默认开启。开启后，你在这段对话里发出的消息会用于更新你自己的画像；会话卡片动态需要双方都开启才会计算。关闭期间不更新，重新开启后会把结算窗口内关闭期间的消息补算进来；普通聊天照常。';
    if (isFriend) consentNote += ' 好友关系不会改变匹配开关。';

    var friendHtml;
    if (friendState === 'friends' || isFriend) {
      friendHtml = '<div class="chat-panel__row"><div><div class="chat-panel__title">好友 · 置顶不淡化</div>' +
        '<div class="chat-panel__sub">好友会话会一直保留在列表顶部，也一直能被找到。</div></div><span class="badge badge--friend">好友</span></div>' +
        '<div class="chat-note">好友确认和「匹配开关」是两件事：好友不会改变匹配开关。好友会话不能隐藏或结束，仍可屏蔽或举报；删除好友后会话、消息与匹配状态都会保留。</div>' +
        '<div class="chat-actions"><button type="button" class="btn btn--secondary btn--small" data-action="open-unfriend">删除好友</button></div>';
    } else if (friendState === 'pending_out') {
      friendHtml = '<div class="chat-panel__row"><div><div class="chat-panel__title">好友邀请已发出</div>' +
        '<div class="chat-panel__sub">等 ' + esc(peer.display_name || '对方') + ' 回应；对方确认后，你们会成为好友。</div></div><span class="badge badge--quiet">待确认</span></div>' +
        '<div class="chat-actions"><button type="button" class="btn btn--secondary btn--small" data-action="friend-cancel">收回邀请</button></div>';
    } else if (friendState === 'pending_in') {
      friendHtml = '<div class="chat-panel__row"><div><div class="chat-panel__title">' + esc(peer.display_name || '对方') + ' 想加你为好友</div>' +
        '<div class="chat-panel__sub">成为好友后，会话会置顶且不再变淡；好友不会改变匹配开关。</div></div><span class="badge badge--warn">待你回应</span></div>' +
        '<div class="chat-actions"><button type="button" class="btn btn--primary btn--small" data-action="friend-accept">接受</button>' +
        '<button type="button" class="btn btn--secondary btn--small" data-action="friend-decline">婉拒</button></div>';
    } else {
      friendHtml = '<div class="chat-panel__row"><div><div class="chat-panel__title">加到通讯录</div>' +
        '<div class="chat-panel__sub">加好友需要双方确认；和「匹配开关」是两件事。</div></div></div>' +
        '<div class="chat-actions"><button type="button" class="btn btn--secondary btn--small" data-action="friend-request">加好友</button></div>';
    }

    var actions = '';
    if (convState === 'active') {
      actions += '<button type="button" class="btn btn--secondary btn--small" data-action="open-hide"' + (isFriend ? ' disabled' : '') + '>隐藏</button>' +
        '<button type="button" class="btn btn--secondary btn--small" data-action="open-end"' + (isFriend ? ' disabled' : '') + '>结束</button>';
    } else {
      actions += '<button type="button" class="btn btn--primary btn--small" data-action="restore-conv">恢复到会话列表</button>';
    }
    actions += '<button type="button" class="btn btn--ghost btn--small" data-action="open-block" data-user-id="' + esc(peer.id || '') + '" data-name="' + esc(peer.display_name || '对方') + '" data-from="chat">屏蔽</button>' +
      '<button type="button" class="btn btn--ghost btn--small" data-action="open-report" data-user-id="' + esc(peer.id || '') + '" data-name="' + esc(peer.display_name || '对方') + '" data-from="chat">举报</button>' +
      '<button type="button" class="btn btn--ghost btn--small" data-action="switch-peer" data-user-id="' + esc(peer.id || '') + '" title="仅本地演示：切换到对方账号查看视角">切换为对方视角（演示）</button>';
    var stateWarn = '';
    if (isFriend) stateWarn = '好友会话会一直保留，不能隐藏或结束；仍可屏蔽或举报。';
    else if (card.can_send === false && convState !== 'ended') stateWarn = '对方已结束对话并设置为彻底不接收消息，暂时无法发送；你仍可以查看历史消息。';
    else if (convState === 'hidden') stateWarn = '已隐藏：只影响你自己的会话列表，对方不受影响；仍可正常聊天，可在历史恢复里找回。';
    else if (convState === 'ended') stateWarn = '已结束：只影响你自己的会话列表；恢复后才能继续发送消息。';
    var endMode = card.end_mode || null;
    var endModeText = endMode === 'closed' ? '彻底不接收消息' : (endMode === 'notify' ? '对方发消息时给未读提醒' : '未设置');
    var endModePanel = convState === 'ended'
      ? '<section class="card chat-panel" id="end-mode-panel"><div class="chat-panel__row"><div><div class="chat-panel__title">结束后的消息设置</div>' +
        '<div class="chat-panel__sub">当前：' + esc(endModeText) + '</div></div></div>' +
        '<div class="chat-note">彻底不接收：对方将无法继续发送消息；未读提醒：对方仍可发送，消息会出现在「历史恢复」的未读提示里。可随时在这里修改。</div>' +
        '<div class="chat-actions">' +
        '<button type="button" class="btn ' + (endMode === 'closed' ? 'btn--primary' : 'btn--secondary') + ' btn--small" data-action="set-end-mode" data-mode="closed">彻底不接收消息</button>' +
        '<button type="button" class="btn ' + (endMode === 'notify' ? 'btn--primary' : 'btn--secondary') + ' btn--small" data-action="set-end-mode" data-mode="notify">对方发消息时给未读提醒</button>' +
        '</div></section>'
      : '';

    return '<section class="card chat-panel" id="consent-panel"><div class="chat-panel__row"><div><div class="chat-panel__title">匹配</div>' +
      '<div class="chat-panel__sub">' + esc(consentText(c)) + '</div></div>' + consentBadge + '</div>' +
      '<p class="chat-note">' + esc(consentNote) + '</p><div class="chat-actions">' + consentBtn + '</div></section>' +
      '<section class="card chat-panel" id="friend-panel">' + friendHtml + '</section>' +
      '<section class="card chat-panel" id="conv-actions"><div class="chat-panel__row"><div><div class="chat-panel__title">对话选项</div>' +
      '<div class="chat-panel__sub">当前状态：' + esc(stateText(convState)) + (isFriend ? ' · 好友' : '') + '</div></div>' +
      (convState === 'hidden' ? '<span class="badge badge--quiet">已隐藏</span>' : convState === 'ended' ? '<span class="badge badge--frozen">已结束</span>' : '<span class="badge badge--ok">进行中</span>') + '</div>' +
      (stateWarn ? '<div class="chat-warn">' + esc(stateWarn) + '</div>' : '') +
      '<div class="chat-actions">' + actions + '</div></section>' + endModePanel;
  }
  function composerHint(card) {
    if (!card) return '';
    if (card.state === 'ended') return '对话已结束，恢复后才能发送消息。';
    if (card.can_send === false) return '对方已结束对话并设置为彻底不接收消息，暂时无法发送。';
    if (card.state === 'hidden') return '对话已隐藏，仍可发送消息；对方不受影响。';
    return '消息会自动刷新；文字气泡不会随会话卡片变淡。';
  }
  function chat(state) {
    var ch = state.chat || {};
    var card = ch.card;
    if (!card) {
      return '<div class="app-frame">' + header(state, '聊天', { back: '#/chats', adminLink: false }) + '<main class="page" id="main">' + loadingBlock('正在打开聊天…') + '</main></div>';
    }
    var peer = card.peer || {};
    var isFriend = !!(card.is_friend || card.friend_state === 'friends');
    var date = state.me ? state.me.logical_date : '';
    var meId = state.me && state.me.user ? state.me.user.id : '';
    var ended = card.state === 'ended';
    var canSend = card.can_send !== false && !ended;
    var topics = Array.isArray(ch.topics) ? ch.topics : [];
    var draft = (state.ui && typeof state.ui.chatDraft === 'string') ? state.ui.chatDraft : '';
    return '<div class="app-frame chat-page">' +
      header(state, peer.display_name || '聊天', { back: '#/chats', sub: stateText(card.state) + (isFriend ? ' · 好友' : ''), adminLink: false }) +
      '<main class="page page--chat" id="main">' +
      '<div id="chat-chrome">' + chatChrome(card, state) + '</div>' +
      (topics.length ? '<div class="topics" id="chat-topics" aria-label="可以聊起的话题">' + topics.map(function (t) {
        return '<button type="button" class="topic-chip" data-action="use-topic" data-text="' + esc(t.text || '') + '">' + esc(t.text || '') + '</button>';
      }).join('') + '</div>' : '<div id="chat-topics"></div>') +
      '<div class="chat-messages" id="chat-messages" aria-live="polite">' + renderMessages(ch.messages, meId, date) + '</div>' +
      '</main>' +
      '<div class="chat-composer" id="chat-composer"><div class="chat-composer__inner">' +
      '<textarea id="chat-input" class="composer-input" rows="1" maxlength="2000" placeholder="写点什么…" aria-label="输入消息" data-input="chat"' + (canSend ? '' : ' disabled') + '>' + esc(draft) + '</textarea>' +
      '<button type="button" class="btn btn--primary composer-send" data-action="send-message" aria-label="发送"' + (canSend ? '' : ' disabled') + '>' + icon('send') + '</button></div>' +
      '<div class="composer-hint' + (canSend ? '' : ' composer-hint--warn') + '" id="chat-composer-hint">' + esc(composerHint(card)) + '</div></div>' +
      '</div>';
  }

  /* ---------- contacts / history ---------- */
  function contacts(state) {
    var cs = state.contacts || {};
    var content;
    if (cs.error) content = '<div class="state-panel"><div class="state-panel__title">通讯录暂时没有加载出来</div><div class="state-panel__text">' + esc(cs.error) + '</div><div class="btn-row"><button type="button" class="btn btn--primary btn--small" data-action="retry-route">重试</button></div></div>';
    else if (!cs.data) content = loadingBlock('正在加载通讯录…');
    else {
      var items = Array.isArray(cs.data) ? cs.data : (Array.isArray(cs.data.items) ? cs.data.items : []);
      content = items.length ? '<div class="callout callout--sage" style="margin-bottom:10px;"><span class="callout__icon">' + icon('users') + '</span><span>成为好友需要双方确认。好友会话会置顶、不淡化，也不再出现在彼此的推荐里。</span></div>' +
        '<div class="list">' + items.map(function (c) {
          var sm = c.profile_summary || {};
          return '<div class="row-card">' + avatar({ id: c.user_id, display_name: c.display_name, avatar_url: c.avatar_url }, 'md') +
            '<div class="row-card__body"><div class="row-card__name">' + esc(c.display_name) + '</div>' +
            (sm.public_line ? '<div class="row-card__line">' + esc(sm.public_line) + '</div>' : '') +
            '</div><div class="row-card__actions"><a class="btn btn--secondary btn--small" href="#/chat/' + encodeURIComponent(String(c.conversation_id || '')) + '">发消息</a>' +
            '<button type="button" class="btn btn--ghost btn--small" data-action="open-unfriend" data-conv-id="' + esc(c.conversation_id || '') + '" data-name="' + esc(c.display_name || '对方') + '">删除好友</button></div></div>';
        }).join('') + '</div>'
        : '<div class="state-panel"><div class="state-panel__title">通讯录里还没有好友</div><div class="state-panel__text">在聊天里发出好友邀请，等对方确认后就会出现在这里。</div><div class="btn-row"><a class="btn btn--primary btn--small" href="#/chats">去会话</a></div></div>';
    }
    return frame(state, 'contacts', '<div class="page-head"><div><h1>通讯录</h1><p>已经互相确认的朋友</p></div></div>' + content);
  }

  function history(state) {
    var hs = state.history || {};
    var content;
    if (hs.error) content = '<div class="state-panel"><div class="state-panel__title">历史记录暂时没有加载出来</div><div class="state-panel__text">' + esc(hs.error) + '</div><div class="btn-row"><button type="button" class="btn btn--primary btn--small" data-action="retry-route">重试</button></div></div>';
    else if (!hs.data) content = loadingBlock('正在加载历史记录…');
    else {
      var items = Array.isArray(hs.data.items) ? hs.data.items : [];
      var meDate = state.me ? state.me.logical_date : '';
      content = '<div class="callout callout--mist" style="margin-bottom:10px;"><span class="callout__icon">' + icon('archive') + '</span><span>这里是你主动隐藏或结束的对话。它们不会自动回到列表，也不会主动把你再次推荐给对方——只有你能恢复。</span></div>' +
        (items.length ? '<div class="list">' + items.map(function (c) {
          var peer = c.peer || {};
          var lm = c.last_message || null;
          var st = stateText(c.state);
          var unread = Number(c.unread) || 0;
          return '<article class="history-card">' + avatar(peer, 'md') +
            '<div class="history-card__body"><div class="history-card__top"><span class="conv-card__name">' + esc(peer.display_name || '对方') + '</span>' +
            '<span class="badge ' + (c.state === 'ended' ? 'badge--frozen' : 'badge--quiet') + '">' + esc(st) + '</span>' +
            (unread > 0 ? '<span class="badge badge--warn">' + unread + ' 条未读</span>' : '') +
            (lm && lm.created_at ? '<span class="small muted" style="margin-left:auto;">' + esc(fmtTime(lm.created_at, meDate)) + '</span>' : '') + '</div>' +
            '<div class="history-card__preview">' + (lm && lm.body ? esc(lm.body) : '还没有消息') + '</div>' +
            '<div class="history-card__actions"><a class="btn btn--secondary btn--small" href="#/chat/' + encodeURIComponent(String(c.conversation_id)) + '">查看聊天</a>' +
            '<button type="button" class="btn btn--primary btn--small" data-action="restore-conv" data-conv-id="' + esc(c.conversation_id) + '">恢复到会话列表</button></div></div></article>';
        }).join('') + '</div>'
          : '<div class="state-panel"><div class="state-panel__title">历史里还没有对话</div><div class="state-panel__text">当你在会话里选择隐藏或结束，它会出现在这里，随时可以恢复。</div><div class="btn-row"><a class="btn btn--primary btn--small" href="#/chats">回会话</a></div></div>');
    }
    return '<div class="app-frame">' + header(state, '历史恢复', { back: '#/chats', adminLink: false }) +
      '<main class="page" id="main">' + content + '</main></div>';
  }

  /* ---------- me ---------- */
  function me(state) {
    var m = state.me;
    if (!m) return loadingPage(state, '我的');
    var user = m.user || {};
    var sm = m.profile_summary || {};
    var tags = Array.isArray(sm.public_tags) ? sm.public_tags : [];
    var onb = m.onboarding || {};
    var completed = !!onb.completed;
    var total = Number(onb.total) || 11;
    var answered = Number(onb.answered_count) || 0;
    var skipped = Math.max(0, total - answered);
    var completedFlag = completed ? '已完成' : '未完成';
    var expectation = m.relationship_expectation || 'open';
    var pref = (m.matching_preference && typeof m.matching_preference.stated_similarity === 'number') ? m.matching_preference.stated_similarity : 0.5;
    var matchingOn = m.matching_enabled !== false;
    var blocks = state.meBlocks && Array.isArray(state.meBlocks.data) ? state.meBlocks.data : [];
    var blocksError = state.meBlocks && state.meBlocks.error;
    var unreadTotal = Number(m.unread_total) || 0;
    var aiSim = (m.ai_simulation && typeof m.ai_simulation === 'object') ? m.ai_simulation : {};
    var aiEnabled = !!aiSim.enabled;
    var aiCards = Array.isArray(aiSim.role_cards) ? aiSim.role_cards : [];
    var selectedCardId = aiSim.selected_role_card_id || 'gentle_sister';
    var expectOpts = [
      { mode: 'open', title: '顺其自然', desc: '不设限，让相处慢慢决定。' },
      { mode: 'friend_only', title: '只交朋友', desc: '作为明确的期待：和想找伴侣的人不互相推荐。' },
      { mode: 'romance_only', title: '期待发展关系', desc: '作为明确的期待：和只交朋友的人不互相推荐。' }
    ];
    var roleCardsHtml = aiCards.length ? '<div class="role-card-list" id="role-card-list">' + aiCards.map(function (card) {
      var isSelected = card.id === selectedCardId;
      var isCustom = !!card.is_custom;
      return '<div class="role-card-option' + (isSelected ? ' is-selected' : '') + '" data-card-id="' + esc(card.id) + '">' +
        '<div class="section__head"><h3>' + esc(card.name || '角色卡') + '</h3><span class="badge ' + (isSelected ? 'badge--ok' : (isCustom ? 'badge--warn' : 'badge--quiet')) + '">' + (isSelected ? '当前使用' : (isCustom ? '自定义' : '内置')) + '</span></div>' +
        (card.description ? '<p class="note">' + esc(card.description) + '</p>' : '') +
        (card.source ? '<p class="note muted">参考：' + esc(card.source) + '</p>' : '') +
        (card.first_mes ? '<p class="note"><strong>开场白：</strong>' + esc(card.first_mes) + '</p>' : '') +
        '<div class="chat-actions">' +
        (isSelected ? '<span class="badge badge--ok">正在使用</span>' : '<button type="button" class="btn btn--secondary btn--small" data-action="select-role-card" data-card-id="' + esc(card.id) + '">使用这张卡</button>') +
        (isCustom ? '<button type="button" class="btn btn--ghost btn--small" data-action="open-delete-role-card" data-card-id="' + esc(card.id) + '" data-name="' + esc(card.name || '角色卡') + '">删除</button>' : '') +
        '</div></div>';
    }).join('') + '</div>' : '';
    var addCardHtml = '<details class="role-card-add"><summary>添加自定义角色卡</summary>' +
      '<label class="field"><span class="field__label">角色名（name，必填）</span><input class="input" id="role-card-name" maxlength="30" placeholder="例如：爱操心的邻居姐姐"></label>' +
      '<label class="field"><span class="field__label">description（角色描述）</span><textarea class="textarea" id="role-card-description" rows="2" maxlength="1000" placeholder="她是谁、过着怎样的生活、和你的关系"></textarea></label>' +
      '<label class="field"><span class="field__label">personality（性格与说话方式）</span><textarea class="textarea" id="role-card-personality" rows="2" maxlength="600" placeholder="温柔、嘴硬心软、偶尔冷幽默……"></textarea></label>' +
      '<label class="field"><span class="field__label">scenario（相处场景）</span><textarea class="textarea" id="role-card-scenario" rows="2" maxlength="600" placeholder="你们在哪里、因为什么认识"></textarea></label>' +
      '<label class="field"><span class="field__label">first_mes（开场白）</span><textarea class="textarea" id="role-card-first-mes" rows="2" maxlength="600" placeholder="她开口说的第一句话"></textarea></label>' +
      '<label class="field"><span class="field__label">mes_example（对话示例）</span><textarea class="textarea" id="role-card-mes-example" rows="3" maxlength="1500" placeholder="用 &lt;START&gt; 分段，写出 {{user}} 与 {{char}} 的对话"></textarea></label>' +
      '<div class="chat-actions"><button type="button" class="btn btn--primary btn--small" data-action="add-role-card">添加并选中</button></div>' +
      '<p class="note">字段参照酒馆 AI 角色卡（name / description / personality / scenario / first_mes / mes_example）。自定义卡只属于你，可手动删除；删除后 aiconfig 会同步移除它。</p></details>';
    return frame(state, 'me',
      '<div class="page-head"><div><h1>我的</h1><p>' + esc(m.logical_date || '') + ' · 只读画像与偏好</p></div></div>' +
      '<section class="card"><div class="me-head">' + avatar(user, 'lg') +
      '<div style="min-width:0;"><div class="me-head__name">' + esc(user.display_name || '我') + '</div>' +
      '<div class="me-head__sub">已答 ' + answered + ' / ' + total + ' 题 · 跳过 ' + skipped + ' 题 · ' + completedFlag + '</div></div></div>' +
      '<hr class="divider">' +
      (tags.length ? '<div class="tag-list">' + tags.map(function (t) { return '<span class="tag">' + esc(t) + '</span>'; }).join('') + '</div>' : '') +
      (sm.public_line ? '<p class="profile-line">' + esc(sm.public_line) + '</p>' : '<p class="profile-line muted">' + (completed ? '公开摘要还在整理中。' : '完成问卷后会生成你的公开摘要。') + '</p>') +
      '<p class="note" style="margin-top:8px;">画像只读：内容由问卷生成，这里没有编辑入口。</p>' +
      (!completed ? '<div class="btn-row" style="margin-top:10px;"><a class="btn btn--primary btn--small" href="#/onboarding">继续完成问卷</a></div>' : '') +
      '</section>' +

      '<section class="card"><div class="section__head"><h2>匹配功能</h2><span class="badge ' + (matchingOn ? 'badge--ok' : 'badge--quiet') + '">' + (matchingOn ? '已开启' : '已关闭') + '</span></div>' +
      '<p class="note">默认开启，可随时关闭。开启后，你发出的消息会用于更新你自己的画像；只有双方都开启的会话才会计算卡片动态。关闭期间不更新，重新开启后会把结算窗口内关闭期间的消息补算进来。</p>' +
      '<div class="chat-actions"><button type="button" class="btn ' + (matchingOn ? 'btn--secondary' : 'btn--primary') + ' btn--small" data-action="toggle-matching">' + (matchingOn ? '关闭匹配' : '开启匹配') + '</button></div></section>' +

      '<section class="card" id="ai-simulation"><div class="section__head"><h2>AI 模拟</h2><span class="badge ' + (aiEnabled ? 'badge--ok' : 'badge--quiet') + '">' + (aiEnabled ? '已接入' : '未接入') + '</span></div>' +
      '<p class="note">输入 DeepSeek API Key 并启用后，推荐里会出现 AI 伙伴「鲸鱼」。接入成功后会生成本机文件 <code>aiconfig</code> 与 <code>memory.md</code>：前者记录你的画像、关系预期、聊天偏好和 AI 角色设定，后者记录每轮对话记忆。</p>' +
      '<label class="field"><span class="field__label">DeepSeek API Key</span><input class="input" id="ai-api-key" type="password" autocomplete="off" placeholder="' + (aiEnabled ? '已接入；输入新的 Key 可更新' : 'sk-...') + '"></label>' +
      '<div class="chat-actions"><button type="button" class="btn btn--primary btn--small" data-action="enable-ai">' + (aiEnabled ? '更新 API' : '接入并启用') + '</button>' +
      (aiEnabled ? '<button type="button" class="btn btn--secondary btn--small" data-action="disable-ai">关闭 AI 模拟</button>' : '') + '</div>' +
      '<p class="note" style="margin-top:8px;">API Key 只保存在本机数据库，不写入 aiconfig / memory.md。未输入或 Key 不正确时会提示「请输入正确api」。</p>' +
      '<div class="memory-tools" id="ai-memory-tools"><div class="section__head"><h3>Memory</h3><span class="muted small">当前用户</span></div>' +
      '<p class="note">memory.md 记录你与鲸鱼的每轮聊天。清除、导出和读取外部 memory 只影响当前用户段落，其他用户的记忆不受影响。</p>' +
      '<div class="chat-actions"><button type="button" class="btn btn--secondary btn--small" data-action="export-memory">导出 memory</button>' +
      '<button type="button" class="btn btn--secondary btn--small" data-action="import-memory">读取外部 memory</button>' +
      '<button type="button" class="btn btn--ghost btn--small" data-action="open-clear-memory">清除 memory</button></div>' +
      '<input type="file" id="ai-memory-file" accept=".md,.txt,text/markdown,text/plain" hidden></div>' +
      '<div class="role-card-head"><h3>角色卡</h3><span class="muted small">默认使用「温柔大姐姐」；角色卡会写入 aiconfig，供 DeepSeek 初始化人格</span></div>' +
      roleCardsHtml + addCardHtml + '</section>' +

      '<section class="card"><div class="section__head"><h2>关系预期</h2><span class="muted small">冲突时会直接排除推荐</span></div>' +
      '<div class="segment" role="group" aria-label="关系预期">' + expectOpts.map(function (o) {
        return '<button type="button" class="seg-btn' + (expectation === o.mode ? ' is-active' : '') + '" data-action="set-expectation" data-mode="' + o.mode + '" aria-pressed="' + (expectation === o.mode) + '">' +
          '<span class="seg-btn__dot" aria-hidden="true"></span><span><span class="seg-btn__title" style="display:block;">' + esc(o.title) + '</span>' +
          '<span class="seg-btn__desc" style="display:block;">' + esc(o.desc) + '</span></span></button>';
      }).join('') + '</div>' +
      '<p class="note" style="margin-top:8px;">「只交朋友」不会推荐「期待发展关系」的人；「期待发展关系」不会推荐「只交朋友」的人；「顺其自然」不限制。修改后刷新推荐即可看到变化；已有会话仍可正常聊天。</p></section>' +

      '<section class="card"><div class="section__head"><h2>更想认识</h2><span class="muted small">仅作为轻轻的倾向</span></div>' +
      '<div class="pref"><input type="range" class="slider" data-input="pref-slider" min="0" max="1" step="0.05" value="' + esc(pref) + '" aria-label="更想相近到更想互补" aria-valuetext="' + esc(prefHint(pref)) + '">' +
      '<div class="pref__labels"><span>更想相近</span><span>更想互补</span></div>' +
      '<div class="pref__hint" id="pref-hint">' + esc(prefHint(pref)) + '</div>' +
      '<p class="note" style="margin-top:5px;">只是提醒自己想要什么样的相处，不会展示给其他人，也不会改变此刻的推荐结果。</p></div></section>' +

      '<section class="card"><div class="section__head"><h2>已屏蔽</h2><span class="muted small">只读</span></div>' +
      (blocksError ? '<div class="note">' + esc(blocksError) + '</div>' :
        (blocks.length ? blocks.map(function (b) {
          return '<div class="blocked-row">' + avatar({ id: b.user_id, display_name: b.display_name, avatar_url: b.avatar_url }, 'sm') +
            '<span class="blocked-row__name">' + esc(b.display_name || '对方') + '</span>' +
            '<span class="blocked-row__time">' + esc(fmtTime(b.blocked_at, m.logical_date) || '') + '</span></div>';
        }).join('') : '<div class="note">还没有屏蔽任何人。</div>')) +
      '<p class="note" style="margin-top:8px;">屏蔽只影响推荐与匹配入口；会话和消息都会保留，仍然可以聊天。本地演示版不提供解除屏蔽。</p></section>' +

      '<section class="card"><div class="section__head"><h2>更多</h2></div><div class="me-links">' +
      '<a class="me-link" href="#/history"><span>历史恢复</span><span class="me-link__hint">查看已隐藏 / 已结束' + (unreadTotal > 0 ? ' · ' + unreadTotal + ' 条未读' : '') + '</span></a>' +
      (completed
        ? '<div class="me-link"><span>我的问卷</span><span class="me-link__hint">已完成（只读）</span></div>'
        : '<a class="me-link" href="#/onboarding"><span>我的问卷</span><span class="me-link__hint">继续完成</span></a>') +
      (user.is_admin ? '<a class="me-link" href="#/admin"><span>管理端</span><span class="me-link__hint">结算 · 时间旅行 · 重置</span></a>' : '') +
      '</div></section>' +

      '<div class="me-actions" style="margin-top:12px;"><button type="button" class="btn btn--secondary btn--block" data-action="logout">退出登录</button>' +
      '<p class="note center">本地演示版 · 退出后可切换演示账号。</p></div>');
  }

  /* ---------- admin ---------- */
  var OUTCOME_LABELS = {
    processed: '已处理',
    skipped_no_messages: '无新消息 · 跳过',
    skipped_not_effective: '未开启匹配 · 不抽取',
    frozen: '冻结 · 不更新',
    failed: '处理失败'
  };
  var OUTCOME_ORDER = ['processed', 'skipped_no_messages', 'skipped_not_effective', 'frozen', 'failed'];
  function outcomeLabel(code) { return OUTCOME_LABELS[code] || String(code || '未知'); }
  function outcomeChip(code, label) {
    var cls = OUTCOME_LABELS[code] ? ('outcome-chip--' + code) : 'outcome-chip--failed';
    return '<span class="outcome-chip ' + cls + '">' + esc(label || outcomeLabel(code)) + '</span>';
  }
  function adminUserMap(data) {
    var map = {};
    ((data && data.users) || []).forEach(function (u) {
      if (u && u.id) map[String(u.id)] = u;
    });
    return map;
  }
  function adminUserName(id, map) {
    var u = map && map[String(id)];
    return (u && u.display_name) || String(id);
  }
  function adminConvUsers(conv) {
    if (!conv) return [];
    if (Array.isArray(conv.users)) return conv.users;
    if (Array.isArray(conv.user_ids)) return conv.user_ids;
    return [];
  }
  function pairNameForConvId(convId, data, map) {
    var list = (data && data.conversations) || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === convId) {
        var ids = adminConvUsers(list[i]);
        if (ids.length) return ids.map(function (id) {
          var idv = (id && typeof id === 'object') ? (id.id || id.user_id || '') : id;
          return adminUserName(idv, map);
        }).join(' ↔ ');
      }
    }
    return convId || '—';
  }
  function countsFor(job) {
    var counts = (job && job.counts) || {};
    /* Final backend job.counts: canonical five at top level + counts.outcome_totals alias (internal diagnostics under counts.diagnostics).
       Prefer outcome_totals; fall back to top-level keys for older / partial fixtures. */
    var totals = (counts && counts.outcome_totals) || {};
    return OUTCOME_ORDER.map(function (k) {
      var v = totals[k];
      if (v === undefined || v === null) v = counts[k];
      return { key: k, label: outcomeLabel(k), value: Number(v || 0) };
    });
  }
  function adminJob(job, data, map) {
    var outcomes = Array.isArray(job && job.outcomes) ? job.outcomes : [];
    var typeLabel = job && job.job_type === 'seed' ? '种子初始结算' : (job && job.job_type ? '每日结算' : '结算');
    var status = job && job.status ? String(job.status) : 'unknown';
    var badges = countsFor(job).map(function (c) {
      return '<span class="count-chip">' + esc(c.label) + ' <b>' + c.value + '</b></span>';
    }).join('');
    var rows = outcomes.map(function (o) {
      var code = o.outcome || 'failed';
      var pair = pairNameForConvId(o.conversation_id, data, map);
      var facts = [];
      facts.push('参与匹配：' + (o.consent_effective ? '是' : '否'));
      facts.push('消息数：' + Number(o.message_count || 0));
      facts.push('观察写入：' + Number(o.observations_written || 0));
      facts.push('动态更新：' + (o.dynamics_updated ? '是' : '否'));
      facts.push('动态冻结：' + (o.dynamics_frozen ? '是' : '否'));
      return '<div class="outcome-row"><div class="outcome-row__head">' + outcomeChip(code) +
        '<span class="outcome-row__pair">' + esc(pair) + '</span><span class="outcome-row__id">' + esc(o.conversation_id || '') + '</span></div>' +
        '<div class="outcome-row__facts">' + esc(facts.join(' · ')) + '</div></div>';
    }).join('');
    return '<article class="admin-job"><div class="admin-job__head"><div><div class="admin-job__title">' + esc(typeLabel) + ' · ' + esc(job && job.day ? job.day : '—') + '</div>' +
      '<div class="admin-job__meta">' + esc(job && job.id ? job.id : '') + (job && job.created_at ? ' · ' + esc(fmtTime(job.created_at, data && data.logical_date)) : '') + '</div></div>' +
      '<span class="badge ' + (status === 'succeeded' ? 'badge--ok' : (status === 'failed' ? 'badge--danger' : 'badge--quiet')) + '">' + esc(status) + '</span></div>' +
      '<div class="count-chips">' + badges + '</div>' +
      (rows ? '<div class="outcome-list">' + rows + '</div>' : '<div class="admin-nodata">这次没有逐会话的结算记录。</div>') + '</article>';
  }
  function adminConv(conv, map) {
    var ids = adminConvUsers(conv);
    var pair = ids.map(function (id) {
      var idv = (id && typeof id === 'object') ? (id.id || id.user_id || '') : id;
      return adminUserName(idv, map);
    }).join(' ↔ ') || (conv.id || '—');
    var states = conv.states || {};
    var stateTexts = Object.keys(states).map(function (uid) { return adminUserName(uid, map) + '：' + stateText(states[uid]); });
    var consent = conv.consent || {};
    var statuses = consent.statuses || {};
    var statusTexts = Object.keys(statuses).map(function (uid) {
      var s = statuses[uid] || {};
      return adminUserName(uid, map) + '：' + (s.status || 'none');
    });
    var dyn = conv.dynamics || {};
    var kv = [];
    kv.push(['会话 ID', conv.id || '—']);
    kv.push(['成员', ids.length ? ids.map(function (id) {
      var idv = (id && typeof id === 'object') ? (id.id || id.user_id || '') : id;
      return adminUserName(idv, map);
    }).join(' · ') : '—']);
    kv.push(['可见性', stateTexts.length ? stateTexts.join(' · ') : '—']);
    kv.push(['匹配', (consent.effective ? '至少一方开启' : '双方关闭') + (statusTexts.length ? ' · ' + statusTexts.join(' · ') : '')]);
    kv.push(['好友', conv.friend_state || 'none']);
    kv.push(['存在感', fmtNum(dyn.presence, 3) + '（' + (dyn.state || 'default') + '）']);
    kv.push(['卡片透明度', fmtNum(dyn.opacity, 2) + (dyn.computed_for_date ? ' · 结算日 ' + dyn.computed_for_date : '')]);
    return '<div class="admin-conv"><div class="admin-conv__head"><span class="admin-conv__pair">' + esc(pair) + '</span><span class="admin-conv__id">' + esc(conv.id || '') + '</span></div>' +
      '<dl class="admin-kv">' + kv.map(function (p) { return '<dt>' + esc(p[0]) + '</dt><dd>' + esc(p[1]) + '</dd>'; }).join('') + '</dl></div>';
  }
  function admin(state) {
    var a = state.admin || {};
    var data = a.data;
    if (!data) {
      return '<div class="app-frame">' + header(state, '管理端', { back: '#/recommendations', adminLink: false }) +
        '<main class="page" id="main">' + (a.error ? '<div class="state-panel"><div class="state-panel__title">管理状态没有加载出来</div><div class="state-panel__text">' + esc(a.error) + '</div><div class="btn-row"><button type="button" class="btn btn--primary btn--small" data-action="retry-route">重试</button></div></div>' : loadingBlock('正在读取演示状态…')) + '</main></div>';
    }
    var map = adminUserMap(data);
    var jobs = Array.isArray(data.jobs) ? data.jobs : [];
    var convs = Array.isArray(data.conversations) ? data.conversations : [];
    var latest = jobs[0];
    var haremOn = !!data.ai_harem_mode;
    return '<div class="app-frame">' + header(state, '管理端', { back: '#/recommendations', adminLink: false }) +
      '<main class="page" id="main">' +
      '<div class="lab-entry"><a class="btn btn--secondary btn--small lab-entry__link" href="/lab.html" target="_blank" rel="noopener">打开算法调试台（宽屏）</a><span class="lab-entry__hint">独立桌面 · 仅管理员 · 内部调试数据</span></div>' +
      '<div class="callout callout--amber admin-callout"><span class="callout__icon">' + icon('shield') + '</span><span><strong>未开启匹配不抽取；关闭后停止更新，重新开启会补算窗口内关闭期间的消息，已有派生保留。</strong><br>至少一方开启的会话进入每日结算；只有双方都开启时才会更新会话卡片动态。这里的所有数字只在管理端可见。</span></div>' +
      '<div class="admin-stats">' +
      '<div class="admin-stat"><div class="admin-stat__label">逻辑日期</div><div class="admin-stat__value">' + esc(data.logical_date || '—') + '</div></div>' +
      '<div class="admin-stat"><div class="admin-stat__label">会话数</div><div class="admin-stat__value">' + convs.length + '</div></div>' +
      '<div class="admin-stat"><div class="admin-stat__label">最近 job</div><div class="admin-stat__value">' + esc(latest ? (latest.status || '—') : '—') + '</div></div></div>' +
      '<section class="card"><div class="section__head"><h2>演示控制</h2><span class="muted small">本地可重复运行</span></div>' +
      '<p class="note">运行结算会按当前逻辑日期触发一次每日结算（同一逻辑日期可重复运行；已成功的日特征不覆盖）。时间旅行只推进逻辑日期，不会自动结算；推进后再点运行结算，就能看到低存在感卡片的变化。</p>' +
      '<div class="admin-controls">' +
      '<button type="button" class="btn btn--primary btn--small" data-action="admin-settle"' + (a.busy ? ' disabled' : '') + '>运行本日结算</button>' +
      '<button type="button" class="btn btn--secondary btn--small" data-action="admin-time-travel"' + (a.busy ? ' disabled' : '') + '>时间旅行 +1 天</button>' +
      '<button type="button" class="btn btn--secondary btn--small" data-action="admin-refresh"' + (a.busy ? ' disabled' : '') + '>刷新状态</button>' +
      '<button type="button" class="btn btn--danger btn--small" data-action="open-admin-reset"' + (a.busy ? ' disabled' : '') + '>重置演示数据</button></div>' +
      (a.error ? '<div class="error-box" role="alert" style="margin-top:10px;">' + esc(a.error) + '</div>' : '') +
      '<p class="note" style="margin-top:8px;">重置会清空并重新 seed 演示数据（含初始结算），当前登录会话也会失效。</p></section>' +

      '<section class="card" id="ai-harem-debug"><div class="section__head"><h2>AI 调试 · 爽文模式</h2><span class="badge ' + (haremOn ? 'badge--ok' : 'badge--quiet') + '">' + (haremOn ? '已开启' : '未开启') + '</span></div>' +
      '<p class="note">仅管理端可见，普通用户看不到。开启后，所有已接入 AI 模拟的用户好感度默认拉满；用户发送「想和你交朋友」「想和你处对象」等话语时，鲸鱼会直接同意并切换到对应的关系聊天模式。关闭后恢复默认，并重置 AI 关系状态。</p>' +
      '<label class="field"><span class="field__label">调试开关</span><span style="display:flex;align-items:center;gap:8px;"><input type="checkbox" id="ai-harem-mode" data-input="ai-harem-mode"' + (haremOn ? ' checked' : '') + '><span>勾选开启爽文模式</span></span></label>' +
      '<p class="note">该开关只影响 AI 模拟与 aiconfig 调试内容，不会出现在普通用户的页面或 /api/me 中。</p></section>' +

      '<section class="admin-section"><div class="section__head"><h2>最近 Jobs 日志</h2><span class="muted small">' + jobs.length + ' 条</span></div>' +
      (jobs.length ? jobs.map(function (j) { return adminJob(j, data, map); }).join('') : '<div class="admin-nodata">还没有 job 记录。点「运行本日结算」即可生成一条。</div>') +
      '</section>' +

      '<section class="admin-section"><div class="section__head"><h2>会话状态与动态值</h2><span class="muted small">仅管理端可见</span></div>' +
      (convs.length ? convs.map(function (c) { return adminConv(c, map); }).join('') : '<div class="admin-nodata">当前没有会话。</div>') +
      '</section>' +

      '<p class="note" style="margin-top:12px;">种子时间：' + esc(data.seeded_at || '—') + ' · 退出管理端回应用：<a href="#/recommendations">推荐</a></p>' +
      '</main></div>';
  }
  function adminDenied(state) {
    return '<div class="app-frame">' + header(state, '管理端', { back: '#/recommendations', adminLink: false }) +
      '<main class="page" id="main"><div class="state-panel"><div class="state-panel__title">这里只对演示管理员开放</div>' +
      '<div class="state-panel__text">管理端用于本地演示的每日结算、时间旅行与重置。当前账号没有权限，入口也已隐藏。</div>' +
      '<div class="btn-row"><a class="btn btn--primary btn--small" href="#/recommendations">回推荐</a></div></div></main></div>';
  }

  /* ---------- modals ---------- */
  function modal(state) {
    var m = state.ui && state.ui.modal;
    if (!m) return '';
    var name = esc(m.name || '对方');
    var title = '', body = '', actions = '', confirmAction = '', extraData = '';
    if (m.type === 'revoke') {
      title = '撤回同意？';
      body = '<p>撤回后，这段对话不再进入后续的匹配与每日更新；已经生成的画像证据和观察日会保留，不会删除，也不会回溯重算。</p><p>动态会冻结在最后一次结算的数值；普通聊天照常，之后仍可重新同意（只处理重新同意后的新消息）。</p>';
      confirmAction = 'confirm-revoke'; actions = '<button type="button" class="btn btn--primary btn--block" data-action="confirm-revoke">撤回同意</button><button type="button" class="btn btn--ghost btn--block" data-action="close-modal">先不撤回</button>';
    } else if (m.type === 'hide') {
      title = '隐藏这段对话？';
      body = '<p>隐藏只会把 ' + name + ' 从你的会话列表移走，对方不受影响；消息都会保留，可以在「历史恢复」里重新找回。</p><p>隐藏期间你仍可以查看聊天和发送消息。</p>';
      confirmAction = 'confirm-hide'; actions = '<button type="button" class="btn btn--primary btn--block" data-action="confirm-hide">隐藏</button><button type="button" class="btn btn--ghost btn--block" data-action="close-modal">取消</button>';
    } else if (m.type === 'end') {
      title = '结束这段对话？';
      body = '<p>结束后，' + name + ' 会从你的会话列表移到「历史恢复」，你自己在恢复前不能再发送新消息。请选择结束后的消息处理方式：</p>' +
        '<p><strong>彻底不接收消息</strong>：对方将无法继续发送消息。<br><strong>对方发消息时给未读提醒</strong>：对方仍可发送，消息会出现在「历史恢复」的未读提示里。</p>' +
        '<p class="note">这个设置只影响你自己，之后可以点开这段已结束的会话随时修改；消息都会保留。</p>';
      actions = '<button type="button" class="btn btn--primary btn--block" data-action="confirm-end" data-mode="closed">结束后彻底不接收消息</button>' +
        '<button type="button" class="btn btn--secondary btn--block" data-action="confirm-end" data-mode="notify">对方发消息时给未读提醒</button>' +
        '<button type="button" class="btn btn--ghost btn--block" data-action="close-modal">取消</button>';
    } else if (m.type === 'unfriend') {
      title = '删除好友？';
      body = '<p>删除后，你和 ' + name + ' 会互相从通讯录移除，会话不再置顶，也不再保持好友的全亮展示；之后可以重新加好友。</p><p>聊天记录、消息、匹配状态和已有动态都会保留，普通聊天照常，删除好友也不会自动屏蔽对方。</p>';
      confirmAction = 'confirm-unfriend'; actions = '<button type="button" class="btn btn--danger btn--block" data-action="confirm-unfriend">删除好友</button><button type="button" class="btn btn--ghost btn--block" data-action="close-modal">取消</button>';
    } else if (m.type === 'delete-role-card') {
      title = '删除角色卡？';
      body = '<p>确定删除自定义角色卡「' + name + '」吗？删除后 `aiconfig` 里这张卡的信息也会同步移除。</p><p>如果它正在使用中，会自动回退到默认角色卡「温柔大姐姐」。</p>';
      actions = '<button type="button" class="btn btn--danger btn--block" data-action="confirm-delete-role-card" data-card-id="' + esc(m.cardId || '') + '">删除角色卡</button><button type="button" class="btn btn--ghost btn--block" data-action="close-modal">取消</button>';
    } else if (m.type === 'clear-memory') {
      title = '清除 memory？';
      body = '<p>将清除当前用户的 memory 记录，以及与「鲸鱼」的本地会话和聊天记录（消息、会话卡片、派生动态）；其他用户的记忆和会话不受影响。</p><p>清除后，鲸鱼会忘记与你之间的历史对话，且无法恢复。</p>';
      actions = '<button type="button" class="btn btn--danger btn--block" data-action="confirm-clear-memory">确定清除</button><button type="button" class="btn btn--ghost btn--block" data-action="close-modal">取消</button>';
    } else if (m.type === 'block') {
      title = '屏蔽 ' + name + '？';
      body = '<p>对方不会收到通知。你们不再出现在彼此的推荐里，后续也不会再被推荐。</p><p>会话与消息都会保留，普通聊天照常；屏蔽不会改变同意、好友关系或动态。本地演示版不提供解除屏蔽。</p>';
      extraData = ' data-user-id="' + esc(m.userId || '') + '" data-from="' + esc(m.from || '') + '"';
      actions = '<button type="button" class="btn btn--danger btn--block" data-action="confirm-block"' + extraData + '>确认屏蔽</button><button type="button" class="btn btn--ghost btn--block" data-action="close-modal">取消</button>';
    } else if (m.type === 'report') {
      title = '举报 ' + name;
      body = '<p>对方不会收到通知。举报会按安全规则处理，并让这个人不再出现在你的推荐里；它不会自动屏蔽或中断聊天。</p>' +
        '<label class="field"><span class="field__label">发生了什么</span><select class="select" id="report-reason">' +
        '<option value="">请选择</option><option value="harassment">让对方不舒服的言行</option><option value="spam">广告或垃圾信息</option><option value="fake">冒充或虚假信息</option><option value="safety">让我担心安全</option><option value="other">其他</option></select></label>' +
        '<label class="field"><span class="field__label">想补充的话（可不填）</span><textarea class="textarea" id="report-text" rows="3" maxlength="500" placeholder="只写你愿意说的就好"></textarea></label>';
      extraData = ' data-user-id="' + esc(m.userId || '') + '" data-from="' + esc(m.from || '') + '" data-conversation-id="' + esc(m.convId || '') + '"';
      actions = '<button type="button" class="btn btn--primary btn--block" data-action="confirm-report"' + extraData + '>提交举报</button><button type="button" class="btn btn--ghost btn--block" data-action="close-modal">取消</button>';
    } else if (m.type === 'admin-reset') {
      title = '重置演示数据？';
      body = '<p>这会清空并重新 seed 全部演示数据（含初始结算），当前登录会话会失效，需要重新登录。</p><p>请确认现在没有正在进行的人工演示。</p>';
      actions = '<button type="button" class="btn btn--danger btn--block" data-action="confirm-admin-reset">确认重置</button><button type="button" class="btn btn--ghost btn--block" data-action="close-modal">取消</button>';
    } else {
      title = '确认'; body = '<p>请确认这个操作。</p>'; actions = '<button type="button" class="btn btn--ghost btn--block" data-action="close-modal">关闭</button>';
    }
    return '<div class="scrim" data-action="close-modal"><div class="sheet" role="dialog" aria-modal="true" aria-label="' + esc(title) + '" data-stop-close="1">' +
      '<div class="sheet__head"><div class="sheet__title">' + esc(title) + '</div><button type="button" class="sheet__close" data-action="close-modal" aria-label="关闭">×</button></div>' +
      '<div class="sheet__body">' + body + '</div><div class="sheet__actions">' + actions + '</div></div></div>';
  }

  root.PILoveViews = {
    esc: esc, safeAvatarUrl: safeAvatarUrl, avatar: avatar, icon: icon, fmtTime: fmtTime,
    consentText: consentText, cardTags: cardTags, cardOpacity: cardOpacity, cardSubcopy: cardSubcopy,
    profileBlock: profileBlock, tagsHtml: tagsHtml, stateText: stateText,
    mergeMessages: mergeMessages, renderMessages: renderMessages,
    isAnswered: isAnswered, sliderHint: sliderHint, prefHint: prefHint, countAnswered: countAnswered,
    buildOnboardingPayload: buildOnboardingPayload,
    questionCard: questionCard, kindLabel: kindLabel,
    header: header, tabbar: tabbar, frame: frame, loadingBlock: loadingBlock,
    loadingPage: loadingPage, errorPage: errorPage, notFound: notFound,
    login: login, onboarding: onboarding, recommendations: recommendations, recDetail: recDetail,
    chats: chats, chat: chat, chatChrome: chatChrome, composerHint: composerHint,
    contacts: contacts, history: history, me: me,
    admin: admin, adminDenied: adminDenied, adminJob: adminJob, adminConv: adminConv,
    outcomeLabel: outcomeLabel, outcomeChip: outcomeChip, countsFor: countsFor,
    adminUserMap: adminUserMap, adminUserName: adminUserName, pairNameForConvId: pairNameForConvId,
    modal: modal
  };
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : this));
