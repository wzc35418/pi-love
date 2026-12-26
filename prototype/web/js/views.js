/* pi-love prototype — HTML view builders (vanilla JS, no build step). */
(function () {
  'use strict';

  const MOCK = window.PILOVE_MOCK;
  const S = window.PILove.store;
  const NS = window.PILove;
  const C = MOCK.constants;

  /* ---------------- primitives ---------------- */

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  const ICONS = {
    back: '<path d="M14.5 5.5 8 12l6.5 6.5"/>',
    chevron: '<path d="M9 5.5 15.5 12 9 18.5"/>',
    more: '<circle cx="5" cy="12" r="1.3" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.3" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.3" fill="currentColor" stroke="none"/>',
    send: '<path d="M12 19V5M6.5 10.5 12 5l5.5 5.5"/>',
    sparkle: '<path d="M11 3.5l1.6 4.6 4.4 1.4-4.4 1.5L11 15.5l-1.6-4.5L5 9.5l4.4-1.4L11 3.5z"/><path d="M18.2 14.6l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7.7-2z"/>',
    chat: '<path d="M5 6.5h14a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-8.5L6 18.8v-3.3H5a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z"/>',
    people: '<circle cx="9" cy="9" r="3"/><path d="M3.5 19c.6-3 2.8-4.5 5.5-4.5s4.9 1.5 5.5 4.5"/><circle cx="17" cy="9.5" r="2.2"/><path d="M16.8 14.4c2 .2 3.4 1.4 3.9 3.5"/>',
    user: '<circle cx="12" cy="8.5" r="3.4"/><path d="M5 20c.8-3.5 3.5-5.4 7-5.4s6.2 1.9 7 5.4"/>',
    lock: '<rect x="5" y="10.5" width="14" height="9.5" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>',
    leaf: '<path d="M5 19c1-8 6-12 14-13-1 8-5 13-13 13z"/><path d="M5 19c3-4 6-6 10-8"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 1.8"/>',
    shield: '<path d="M12 3.2l7 2.8v6c0 4-3 7-7 8.8-4-1.8-7-4.8-7-8.8V6l7-2.8z"/><path d="M9 12.2l2.1 2.1L15 10.4"/>',
    flag: '<path d="M6 21V4M6 5h11l-2.6 4L17 13H6"/>',
    eyeOff: '<path d="M4 4l16 16M10.2 10.2a3 3 0 0 0 3.6 3.6M9.6 6.4A9.6 9.6 0 0 1 12 6c4.4 0 7.4 3.2 8.5 6-.4 1-1.1 2.1-2.1 3.1M5.9 7.7C4.3 8.9 3.2 10.4 2.5 12c1.1 2.8 4.1 6 9.5 6 1 0 1.9-.1 2.8-.4"/>',
    archive: '<path d="M4 7.5h16M6.5 7.5v11h11v-11M9.5 11.5h5"/><path d="M4 5h16v2.5H4z"/>',
    check: '<path d="M5 12.6l4.3 4.3L19 7.2"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    arrowRight: '<path d="M5 12h14M13.5 6.5 19 12l-5.5 5.5"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 7.8h.01"/>',
    calendar: '<rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M8 3.5v4M16 3.5v4M4 10.5h16"/>',
    refresh: '<path d="M4.5 12a7.5 7.5 0 0 1 12.9-5.2l2.1 2M19.5 4.5V9H15M19.5 12a7.5 7.5 0 0 1-12.9 5.2l-2.1-2M4.5 19.5V15H9"/>',
    switch: '<path d="M7 7.5h11l-3-3M17 16.5H6l3 3"/>',
    ban: '<circle cx="12" cy="12" r="8.5"/><path d="M5.5 5.5l13 13"/>'
  };

  function icon(name, cls) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"' + (cls ? ' class="' + cls + '"' : '') + '>' + (ICONS[name] || '') + '</svg>';
  }

  function avatar(user, size) {
    if (!user) return '';
    const cls = 'avatar avatar--' + (size || 'md') + ' tone-' + user.tone;
    return '<span class="' + cls + '" aria-hidden="true">' + esc(user.initial) + '</span>';
  }

  function shortDay(day, currentDay) {
    if (day === currentDay) return '今天';
    if (day === currentDay - 1) return '昨天';
    return S.dayLabel(day);
  }

  function currentUser(s) { return s.currentUser ? S.userOf(s.currentUser) : null; }

  function reportsReasonList() {
    return ['让我觉得不舒服的表达', '持续的骚扰或纠缠', '虚假身份或欺骗', '让我感到不安全', '其他'];
  }

  /* ---------------- shared chrome ---------------- */

  function accountChip(s) {
    const u = currentUser(s);
    if (!u) return '';
    return '<button class="account-chip" data-action="open-sheet" data-sheet="account" aria-label="切换演示账号">' +
      avatar(u, 'sm') +
      '<span class="account-chip__label"><span>' + esc(u.display_name) + '</span><small>演示账号 ' + esc(u.demo_key || '') + '</small></span></button>';
  }

  function mainTopbar(s, title, sub) {
    return '<header class="topbar">' +
      '<div class="topbar__left"><div><h1 class="topbar__title">' + esc(title) + '</h1>' +
      (sub ? '<div class="topbar__sub">' + esc(sub) + '</div>' : '') + '</div></div>' +
      '<div class="topbar__right">' + accountChip(s) + '</div></header>';
  }

  function subTopbar(title, backHref, rightHtml) {
    return '<header class="topbar topbar--compact">' +
      '<div class="topbar__left"><a class="iconbtn" href="' + esc(backHref) + '" aria-label="返回">' + icon('back') + '</a>' +
      '<h1 class="topbar__title" style="font-size:20px">' + esc(title) + '</h1></div>' +
      '<div class="topbar__right">' + (rightHtml || '') + '</div></header>';
  }

  function hasIncomingFriendRequest(s, me) {
    return Object.keys(s.conversations).some(function (id) {
      const c = s.conversations[id];
      return S.isParticipant(c, me) && c.friend.status === 'pending' && c.friend.requester !== me;
    });
  }

  function tabbar(active, s) {
    const me = s.currentUser;
    const tabs = [
      { key: 'recommendations', href: '#/recommendations', label: '推荐', icon: 'sparkle' },
      { key: 'chats', href: '#/chats', label: '会话', icon: 'chat', dot: me ? hasIncomingFriendRequest(s, me) : false },
      { key: 'contacts', href: '#/contacts', label: '通讯录', icon: 'people' },
      { key: 'me', href: '#/me', label: '我的', icon: 'user' }
    ];
    return '<nav class="tabbar" aria-label="主导航">' + tabs.map(function (t) {
      const on = t.key === active;
      return '<a class="tab' + (on ? ' tab--active' : '') + '" href="' + t.href + '"' + (on ? ' aria-current="page"' : '') + '>' +
        icon(t.icon) + '<span>' + t.label + '</span><span class="tab__dot"' + (t.dot && !on ? ' style="background:var(--amber)"' : '') + '></span></a>';
    }).join('') + '</nav>';
  }

  function emptyState(mark, title, text, actionHtml) {
    return '<div class="empty"><div class="empty__mark">' + icon(mark) + '</div><div class="empty__title">' + esc(title) + '</div>' +
      '<p class="empty__text">' + esc(text) + '</p>' + (actionHtml || '') + '</div>';
  }

  /* ---------------- login ---------------- */

  function loginView() {
    const a = MOCK.users.u_a;
    const b = MOCK.users.u_b;
    function option(u) {
      return '<button class="account-option" data-action="login" data-user="' + esc(u.id) + '">' +
        avatar(u, 'md') +
        '<span class="account-option__body"><span class="account-option__name">' + esc(u.display_name) +
        ' <small>演示账号 ' + esc(u.demo_key) + '</small></span>' +
        '<span class="account-option__hint">' + esc(u.login_hint) + '</span></span>' +
        '<span class="account-option__go">' + icon('chevron') + '</span></button>';
    }
    return {
      title: '开始',
      html: '<div class="login">' +
        '<div class="login__hero"><div class="login__orb" aria-hidden="true">π</div>' +
        '<div class="login__mark">pi<em>·</em>love</div>' +
        '<p class="login__tagline">从彼此在意的事开始，慢慢认识。<span>不按条件筛选，也不给人打分</span></p></div>' +
        '<div class="login__card"><div class="login__card-title">演示账号</div>' + option(a) + option(b) +
        '<div class="login__demo-tip">建议这样演示：以 <strong>林夏（A）</strong> 进入，走完首轮问题、看推荐、直接开始私聊；需要对方确认同意或好友时，切到 <strong>周屿（B）</strong>。</div></div>' +
        '<div class="login__foot"><div class="login__links">' +
        '<a class="quiet-link" href="#/admin">管理端（演示）</a>' +
        '<button class="quiet-link" data-action="open-sheet" data-sheet="reset">重新载入种子数据</button>' +
        '</div><p class="login__note">本地演示原型 · 没有网络请求、没有真实账号，所有内容只保存在这个浏览器里。<br>人物、头像与对话均为虚构。</p></div>' +
        '</div>'
    };
  }

  /* ---------------- onboarding ---------------- */

  function onboardingView(s) {
    const me = s.currentUser;
    const ob = s.onboarding[me];
    const qs = MOCK.questionTree.questions;
    const q = S.currentQuestionFor(me);
    if (!q) return { html: '', title: '问题树' };
    const idx = ob.index;
    const ans = ob.answers[q.id];
    const selected = Array.isArray(ans) ? ans : (ans ? [ans] : []);
    const total = qs.length;
    const pct = Math.round(((idx + 1) / total) * 100);
    const canNext = selected.length > 0;
    const base = 'onb-' + me + '-' + q.id;

    const options = q.options.map(function (o) {
      const on = selected.indexOf(o.id) !== -1;
      return '<button class="opt' + (on ? ' opt--selected' : '') + (q.kind === 'multi' ? ' opt--multi' : '') + '" role="' + (q.kind === 'multi' ? 'checkbox' : 'radio') + '" aria-checked="' + (on ? 'true' : 'false') + '" data-action="onb-select" data-qid="' + esc(q.id) + '" data-oid="' + esc(o.id) + '">' +
        '<span class="opt__mark">' + icon('check') + '</span><span class="opt__text">' + esc(o.label) + '</span></button>';
    }).join('');

    return {
      title: '先认识一下你',
      html: '<div class="onboard">' +
        '<div class="onboard__top"><span class="brandmark brandmark--sm">pi<em style="font-style:normal;color:var(--rose)">·</em>love</span>' +
        '<button class="onboard__skip" data-action="onb-skip-round">先跳过这一轮</button></div>' +
        '<div class="onboard__meta"><span class="onboard__count">第 ' + (idx + 1) + ' 题 / 共 ' + total + ' 题</span>' +
        '<span class="onboard__family">' + esc(q.family_label) + '</span></div>' +
        '<div class="progress" role="progressbar" aria-valuemin="1" aria-valuemax="' + total + '" aria-valuenow="' + (idx + 1) + '" aria-label="问题进度"><div class="progress__bar" style="width:' + pct + '%"></div></div>' +
        '<section class="question" aria-labelledby="' + base + '-title">' +
        (idx === 0 ? '<div class="question__eyebrow">这一轮 · 固定问题</div>' : '') +
        '<h1 class="question__prompt" id="' + base + '-title">' + esc(q.prompt) + '</h1>' +
        (q.helper ? '<p class="question__helper">' + esc(q.helper) + '</p>' : '') +
        (idx === 0 ? '<p class="question__intro">' + esc(MOCK.questionTree.intro) + '</p>' : '') +
        '<div class="options" role="' + (q.kind === 'multi' ? 'group' : 'radiogroup') + '" aria-label="' + esc(q.prompt) + '">' + options + '</div>' +
        '</section>' +
        '<div class="onboard__foot"><div class="onboard__foot-note" style="display:flex;flex-direction:column;gap:6px;align-items:flex-start">' +
        (idx > 0 ? '<button class="btn btn--quiet btn--sm" style="padding-left:0" data-action="onb-prev">上一题</button>' : '') +
        '<button class="onboard__skip" data-action="onb-skip-current">跳过这题</button></div>' +
        '<button class="btn" data-action="onb-next"' + (canNext ? '' : ' disabled') + '>' + (idx === total - 1 ? '完成这一轮' : '下一题') + '</button></div>' +
        '</div>'
    };
  }

  /* ---------------- profile ---------------- */

  function profileView(s) {
    const me = s.currentUser;
    const u = S.userOf(me);
    const p = S.profileOf(s, me);
    const groups = (p && p.groups) || { values: [], interests: [], style: [] };
    const line = (p && p.line) || '还有很多地方，等以后慢慢了解。';
    function group(title, items, cls, emptyText) {
      return '<div class="group"><div class="group__title">' + title + '</div>' +
        (items.length ? '<div class="tagrow">' + items.map(function (t) { return '<span class="tag ' + cls + '">' + esc(t) + '</span>'; }).join('') + '</div>'
          : '<div class="group__empty">' + emptyText + '</div>') + '</div>';
    }
    return {
      title: '画像摘要',
      html: subTopbar('画像摘要', '#/me') +
        '<main class="page page--sub">' +
        '<div class="profile-hero">' + avatar(u, 'lg') +
        '<div><div class="profile-hero__name">' + esc(u.display_name) + '</div>' +
        '<div class="profile-hero__role">' + (u.is_demo ? '演示账号 ' + esc(u.demo_key) + ' · ' : '') + '这是你被了解到的样子</div></div></div>' +
        '<div class="card mt-12"><div class="profile-line">' + esc(line) + '</div>' +
        '<div class="readonly-note">' + icon('lock') + '<span>只读 · 由你的回答与之后的聊天慢慢形成，不能手动修改。</span></div></div>' +
        '<section class="card mt-12">' +
        group('你看重的', groups.values, 'tag--value', '还没聊到。之后的日子还长。') +
        group('让你眼睛一亮的事', groups.interests, 'tag--interest', '还没聊到。之后的日子还长。') +
        group('你相处的方式', groups.style, 'tag--style', '还没聊到。之后的日子还长。') +
        '</section>' +
        '<div class="note-box note-box--plain mt-16">别人看到的，只是一句摘要和几个标签。不会看到你选了哪些答案，也不会看到任何数字或打分。</div>' +
        '<div class="note-box mt-12">这些内容只用来帮你遇见可能聊得来的人，不会公开展示。你不需要“经营”它，它会随时间和聊天慢慢更新。</div>' +
        '<div class="mt-20"><a class="btn btn--block" href="#/recommendations">去看看为你留的人</a></div>' +
        '<div class="center mt-12"><a class="quiet-link" href="#/me">回到我的</a></div>' +
        '</main>'
    };
  }

  /* ---------------- recommendations ---------------- */

  function recommendationsView(s) {
    const me = s.currentUser;
    const recs = S.listRecommendations(s, me);
    const exp = MOCK.expectations.find(function (e) { return e.key === (s.expectations[me] || 'open'); });
    const hardNote = exp && exp.hard
      ? '<div class="note-box note-box--amber mb-12">你现在把「' + esc(exp.label) + '」作为明确条件：期待不同的朋友，暂时不会出现在这里。它随时可以在「我的」里更改。</div>'
      : '';
    const cards = recs.map(function (r) {
      const u = r.user;
      const ps = r.profile_summary;
      const tags = (ps.public_tags || []).slice(0, 3).map(function (t) { return '<span class="chip">' + esc(t) + '</span>'; }).join('');
      return '<article class="rec-card">' +
        '<a class="rec-card__link" href="#/rec/' + esc(r.candidate_id) + '" aria-label="看看 ' + esc(u.display_name) + ' 的推荐详情">' +
        avatar(u, 'lg') +
        '<div class="rec-card__body"><div class="rec-card__name">' + esc(u.display_name) + '</div>' +
        '<p class="rec-card__line">' + esc(ps.public_line || '还没有太多介绍。') + '</p>' +
        (tags ? '<div class="tagrow rec-card__tags">' + tags + '</div>' : '') +
        '</div></a>' +
        '<div class="rec-card__foot"><span class="rec-card__hint">' + icon('sparkle') + '先看看为什么</span>' +
        '<button class="btn-chat" data-action="open-chat" data-user="' + esc(r.candidate_id) + '">' + icon('chat') + '私聊</button></div>' +
        '</article>';
    }).join('');
    const body = recs.length ? '<div class="rec-list">' + cards + '</div>' +
      '<p class="list-foot">这里按后台留下的顺序轻轻排好，没有分数，也没有别人的答案。<br>一次认识一个人就好，不用着急。</p>'
      : emptyState('leaf', '暂时没有新的人可以看', '可能你们已经在聊，或者已经是好友了。去会话列表看看吧。', '<a class="btn btn--soft" href="#/chats">去会话列表</a>');

    return {
      title: '为你留的',
      html: mainTopbar(s, '为你留的', '慢慢看，不着急') +
        '<main class="page">' +
        '<p class="page-lead">这里只有头像、几句自我介绍，和一个打招呼的入口。没有答案，也没有分数。</p>' +
        hardNote + body +
        '</main>' + tabbar('recommendations', s)
    };
  }

  function recommendationDetailView(s, peerId) {
    const me = s.currentUser;
    const u = S.userOf(peerId);
    if (!u) return { html: '', title: '推荐' };
    const ps = S.profileSummaryOf(s, peerId);
    const rr = S.buildReasons(s, me, peerId);
    const conv = S.findConvBetween(s, me, peerId);
    const tags = (ps.public_tags || []).map(function (t) { return '<span class="chip">' + esc(t) + '</span>'; }).join('');
    const reasonHtml = rr.reasons.length
      ? '<div class="reasons">' + rr.reasons.map(function (r) {
        const cls = r.type === 'complement' ? 'reason--complement' : 'reason--common';
        return '<div class="reason ' + cls + '"><span class="reason__icon">' + icon(r.type === 'complement' ? 'sparkle' : 'leaf') + '</span>' +
          '<div class="reason__body"><div class="reason__kind">' + esc(r.label || (r.type === 'complement' ? MOCK.reasonTemplates.labels.complement : MOCK.reasonTemplates.labels.common)) + '</div>' +
          '<div class="reason__text">' + esc(r.text) + '</div></div></div>';
      }).join('') + '</div>' +
        (rr.reasons.some(function (r) { return r.type === 'complement'; }) ? '<p class="reason-note">' + icon('info') + ' ' + esc(MOCK.reasonTemplates.fallback.complementNote) + '</p>' : '')
      : '<div class="reasons-empty">' + esc(rr.note || MOCK.reasonTemplates.fallback.noCommonOrComplement) + '</div>';

    return {
      title: u.display_name + ' · 推荐详情',
      html: subTopbar('看看 TA', '#/recommendations') +
        '<main class="page page--sub" style="padding-bottom:130px">' +
        '<div class="rec-detail-hero">' + avatar(u, 'xl') +
        '<div><div class="rec-detail-hero__name">' + esc(u.display_name) + '</div>' +
        '<div class="rec-detail-hero__line">' + esc(ps.public_line || '还没有太多介绍。') + '</div></div></div>' +
        (tags ? '<div class="tagrow mt-12">' + tags + '</div>' : '') +
        '<div class="section-title">为什么会把 TA 留给你 <small>只给理由，不给分数</small></div>' +
        reasonHtml +
        '<div class="note-box note-box--plain mt-16">这些理由来自你们各自的选择，只使用不敏感、可以说清楚的线索。TA 看不到你的回答，你也看不到 TA 的；没有数字，也没有排名。</div>' +
        '<div class="safety-links"><span>不想再看到 TA？</span>' +
        '<button data-action="open-sheet" data-sheet="confirm-block" data-target="' + esc(peerId) + '" data-from="detail">屏蔽</button>' +
        '<button data-action="open-sheet" data-sheet="report" data-target="' + esc(peerId) + '" data-from="detail">举报</button></div>' +
        '<div class="note-box mt-12">可以直接开始聊，不用等对方先同意。这段对话是否用于匹配，由你们各自决定；没有双方同意，就只是普通聊天。</div>' +
        '<div class="detail-cta"><button class="btn btn--block" data-action="open-chat" data-user="' + esc(peerId) + '">' +
        (conv ? '继续和 ' + esc(u.display_name) + ' 聊' : '和 ' + esc(u.display_name) + ' 聊聊') + '</button>' +
        '<div class="center mt-8"><a class="quiet-link" href="#/recommendations">先回到推荐</a></div></div>' +
        '</main>'
    };
  }

  /* ---------------- chat list ---------------- */

  function lastPreview(conv) {
    const m = S.lastMessageOf(conv);
    if (m) return m.text;
    return '还没有消息，和 TA 打个招呼吧。';
  }

  function chatsView(s) {
    const me = s.currentUser;
    const items = S.listChats(s, me);
    const cards = items.map(function (it) {
      const conv = it.conv;
      const peer = it.peer;
      const last = it.lastMessage;
      const badges = [];
      if (it.isFriend) badges.push('<span class="badge badge--friend">' + icon('check') + '好友 · 置顶</span>');
      if (!it.isFriend) {
        const c = it.consent;
        const anyRevoked = c.my_status === 'revoked' || c.peer_status === 'revoked';
        if (c.effective && c.frozen) badges.push('<span class="badge badge--frozen">' + icon('clock') + '已重新同意 · 待结算恢复</span>');
        else if (anyRevoked) badges.push('<span class="badge badge--frozen">' + icon('clock') + '已撤回 · 不再更新</span>');
        else if (c.effective) { if (it.dynamicsState !== 'active') badges.push('<span class="badge badge--quiet">' + icon('leaf') + '未进入结算</span>'); }
        else if (c.my_status === 'granted' && c.peer_status === 'none') badges.push('<span class="badge badge--wait">等待对方同意</span>');
        else if (c.my_status === 'none' && c.peer_status === 'granted') badges.push('<span class="badge badge--wait">对方已同意，等你</span>');
        if (it.friendState === 'pending_in') badges.push('<span class="badge badge--friend">' + icon('people') + '对方想加你好友</span>');
        else if (it.friendState === 'pending_out') badges.push('<span class="badge badge--quiet">好友邀请 · 等回应</span>');
      }
      let sub = '';
      const cBadge = it.consent;
      const badgeRevoked = cBadge.my_status === 'revoked' || cBadge.peer_status === 'revoked';
      if (it.isFriend) sub = icon('lock') + '<span>一直保留，不会被淡化</span>';
      else if (cBadge.effective && cBadge.frozen) sub = icon('clock') + '<span>下一次结算后恢复更新；聊天照常</span>';
      else if (badgeRevoked) sub = icon('clock') + '<span>动态停在撤回前，聊天照常</span>';
      else if (cBadge.effective && it.presence < 0.42) sub = icon('leaf') + '<span>安静了一阵，仍在这里；主动说句话，会让它亮一点</span>';
      else if (!cBadge.effective) sub = icon('info') + '<span>只是普通聊天，不进入匹配</span>';
      const dotCls = it.isFriend ? 'presence-avatar__dot--friend' : (it.presence < 0.42 ? 'presence-avatar__dot--quiet' : '');
      return '<div class="conv-wrap" style="opacity:' + Number(it.opacity).toFixed(2) + '">' +
        '<a class="conv-card' + (it.isFriend ? ' conv-card--friend' : '') + '" href="#/chat/' + esc(it.convId) + '" aria-label="打开和 ' + esc(peer.display_name) + ' 的对话">' +
        '<span class="presence-avatar">' + avatar(peer, 'md') + '<span class="presence-avatar__dot ' + dotCls + '"></span></span>' +
        '<div class="conv-card__body"><div class="conv-card__top"><span class="conv-card__name">' + esc(peer.display_name) + '</span>' +
        badges.join('') +
        (last ? '<span class="conv-card__time">' + esc(shortDay(last.day, s.currentDay)) + (last.day === s.currentDay ? ' ' + esc(last.time) : '') + '</span>' : '') +
        '</div><div class="conv-card__preview">' + esc(last ? lastPreview(conv) : lastPreview(conv)) + '</div>' +
        (sub ? '<div class="conv-card__sub">' + sub + '</div>' : '') +
        '</div></a></div>';
    }).join('');

    const body = items.length
      ? '<div class="conv-list">' + cards + '</div><p class="list-foot">顺序和透明度会随每天的结算轻轻变化。<br>再安静，也只会很低存在感，不会自动消失。</p>' +
        '<div class="center mt-8"><a class="quiet-link" href="#/history">被隐藏或结束的对话，在「历史恢复」里找回</a></div>'
      : emptyState('chat', '这里还空着', '从推荐里挑一个想认识的人，直接打个招呼吧。不需要对方先同意。', '<a class="btn btn--soft" href="#/recommendations">去看看推荐</a>');

    return {
      title: '会话',
      html: mainTopbar(s, '会话', '会随每天的结算轻轻变化') +
        '<main class="page">' +
        '<p class="page-lead">会话按好友关系与存在感排序。卡片可能会变淡，但不会消失；最低也会留在这里。</p>' +
        body + '</main>' + tabbar('chats', s)
    };
  }

  /* ---------------- chat ---------------- */

  function consentChip(conv, me) {
    const c = S.consentView(conv, me);
    let text = '匹配同意 · 未同意';
    let cls = 'tool-chip--none';
    if (c.my_status === 'revoked') { text = '匹配同意 · 你已撤回'; cls = 'tool-chip--frozen'; }
    else if (c.peer_status === 'revoked') { text = '匹配同意 · 对方已撤回'; cls = 'tool-chip--frozen'; }
    else if (c.effective && c.frozen) { text = '匹配同意 · 待下次结算恢复'; cls = 'tool-chip--frozen'; }
    else if (c.effective) { text = '匹配同意 · 已生效'; cls = 'tool-chip--ok'; }
    else if (c.my_status === 'granted') { text = '匹配同意 · 等对方同意'; cls = 'tool-chip--wait'; }
    else if (c.peer_status === 'granted') { text = '匹配同意 · 等你说好'; cls = 'tool-chip--wait'; }
    return { text: text, cls: cls };
  }

  function friendChip(conv, me, peer) {
    const st = S.friendStateFor(conv, me);
    if (st === 'friends') return '<span class="tool-chip tool-chip--friend">' + icon('check') + '好友</span>';
    if (st === 'pending_in') return '<button class="tool-chip tool-chip--friend" data-action="open-sheet" data-sheet="friend" data-conv="' + esc(conv.id) + '">' + icon('people') + '对方想加你好友</button>';
    if (st === 'pending_out') return '<button class="tool-chip tool-chip--wait" data-action="open-sheet" data-sheet="friend" data-conv="' + esc(conv.id) + '">' + icon('clock') + '好友邀请 · 等回应</button>';
    return '<button class="tool-chip tool-chip--none" data-action="open-sheet" data-sheet="friend" data-conv="' + esc(conv.id) + '">' + icon('plus') + '加好友</button>';
  }

  function chatView(s, convId, ui) {
    const me = s.currentUser;
    const conv = s.conversations[convId];
    if (!conv) return { html: '', title: '对话' };
    const peerId = S.otherUser(conv, me);
    const peer = S.userOf(peerId);
    const c = S.consentView(conv, me);
    const fState = S.friendStateFor(conv, me);
    const isFriend = conv.friend.status === 'friends';
    const blockedByMe = S.isBlockedBy(s, me, peerId);
    const blockedByOther = S.isBlockedBy(s, peerId, me);
    const dyn = S.displayDynamics(conv);
    const anyRevoked = c.my_status === 'revoked' || c.peer_status === 'revoked';
    const cChip = consentChip(conv, me);
    const lastRev = (function () {
      let best = null;
      conv.users.forEach(function (u) {
        const x = conv.consent[u];
        if (x && x.status === 'revoked') {
          if (!best || (x.day || 0) > (best.day || 0)) best = { user: u, day: x.day, time: x.time };
        }
      });
      return best;
    })();

    /* header */
    let subline = '普通聊天';
    if (isFriend) subline = '好友 · 一直保留';
    else if (blockedByMe) subline = '已屏蔽 · 匹配已排除';
    else if (anyRevoked) subline = '聊天照常 · 动态已冻结';
    else if (c.effective && c.frozen) subline = '已重新同意 · 待下次结算恢复';
    else if (c.effective) subline = '双方已同意 · 进入匹配';
    else if (blockedByOther) subline = '普通聊天';
    const header = '<header class="chat-top"><div class="chat-top__row">' +
      '<a class="iconbtn iconbtn--plain" href="#/chats" aria-label="返回">' + icon('back') + '</a>' +
      avatar(peer, 'sm') +
      '<div class="chat-top__who"><div class="chat-top__name">' + esc(peer.display_name) + (isFriend ? ' <span class="badge badge--friend">好友</span>' : '') + '</div>' +
      '<div class="chat-top__sub">' + esc(subline) + '</div></div>' +
      '<button class="iconbtn iconbtn--plain" data-action="open-sheet" data-sheet="more" data-conv="' + esc(convId) + '" aria-label="更多操作">' + icon('more') + '</button>' +
      '</div><div class="chat-tools">' +
      '<button class="tool-chip ' + cChip.cls + '" data-action="open-sheet" data-sheet="consent" data-conv="' + esc(convId) + '">' +
      icon(cChip.cls === 'tool-chip--ok' ? 'shield' : (cChip.cls === 'tool-chip--frozen' ? 'clock' : 'info')) + '<span>' + esc(cChip.text) + '</span></button>' +
      friendChip(conv, me, peer) +
      '</div></header>';

    /* banners */
    const banners = [];
    if (blockedByMe) {
      banners.push('<div class="banner banner--blocked">' + icon('ban') + '<div class="banner__body"><div class="banner__title">你已屏蔽对方</div>' +
        '对方不会收到通知。你们不会再出现在彼此的推荐里，匹配底线也会排除这段关系。会话和消息都会保留，普通聊天照常；48 小时演示内不提供解除屏蔽。</div></div>');
    }
    if (fState === 'pending_in') {
      banners.push('<div class="banner banner--friend">' + icon('people') + '<div class="banner__body"><div class="banner__title">' + esc(peer.display_name) + ' 想和你成为好友</div>' +
        '加好友需要双方确认。成为好友后，这段对话会一直保留、不再被淡化，你们也会退出彼此的推荐。和「用于匹配」是两件事。' +
        '<div class="banner__actions"><button class="btn btn--sage btn--sm" data-action="friend-accept" data-conv="' + esc(convId) + '">好呀，成为好友</button>' +
        '<button class="btn btn--ghost btn--sm" data-action="friend-decline" data-conv="' + esc(convId) + '">先不了</button></div></div></div>');
    } else if (fState === 'pending_out') {
      const canSwitch = peer.is_demo;
      banners.push('<div class="banner">' + icon('clock') + '<div class="banner__body"><div class="banner__title">好友邀请已发出，等对方回应</div>' +
        '加好友需要双方确认；这段对话暂时保持原样。' + (canSwitch ? '<span class="tiny muted">（演示提示：可以切到 ' + esc(peer.display_name) + ' 的视角来确认。）</span>' : '') +
        '<div class="banner__actions">' + (canSwitch ? '<button class="btn btn--ghost btn--sm" data-action="switch-peer-view" data-conv="' + esc(convId) + '" data-user="' + esc(peerId) + '">切换为 ' + esc(peer.display_name) + '</button>' : '') +
        '<button class="btn btn--quiet btn--sm" data-action="friend-cancel" data-conv="' + esc(convId) + '">收回邀请</button></div></div></div>');
    }
    if (!isFriend && anyRevoked) {
      const mine = c.my_status === 'revoked';
      const txt = mine
        ? '你撤回了这段对话的匹配同意。这段对话在列表里的位置和卡片存在感停在撤回前，不再更新；已经生成的画像证据保留，不会被删除。普通聊天照常。'
        : ('对方（' + peer.display_name + '）撤回了匹配同意。这段对话的动态停在撤回前，不再更新；已经生成的画像证据保留。普通聊天照常。');
      banners.push('<div class="banner banner--frozen">' + icon('clock') + '<div class="banner__body"><div class="banner__title">' + (mine ? '你已撤回匹配同意' : '对方已撤回匹配同意') + '</div>' + esc(txt) +
        '<div class="banner__actions"><button class="btn btn--ghost btn--sm" data-action="open-sheet" data-sheet="consent" data-conv="' + esc(convId) + '">' + (mine ? '重新同意' : '查看同意设置') + '</button></div></div></div>');
    } else if (!isFriend && c.effective && c.frozen) {
      banners.push('<div class="banner banner--frozen">' + icon('clock') + '<div class="banner__body"><div class="banner__title">双方已重新同意</div>' +
        '下一次结算后恢复更新，只处理此后的新消息；撤回期间的消息不补算。在那之前，动态仍停在撤回前。普通聊天照常。' +
        '<div class="banner__actions"><button class="btn btn--ghost btn--sm" data-action="open-sheet" data-sheet="consent" data-conv="' + esc(convId) + '">看看说明</button></div></div></div>');
    } else if (!isFriend && !c.effective) {
      let hint;
      if (c.my_status === 'granted') hint = '你已同意把它用于匹配。等对方也同意后才会生效；在那之前，它只是普通聊天。';
      else if (c.peer_status === 'granted') hint = '对方愿意把这段对话用于匹配。只有你也同意后才会生效；在那之前，它只是普通聊天。';
      else hint = '这段对话目前只是普通聊天，不进入匹配。是否用于匹配，由你们各自决定，随时可以改。';
      banners.push('<div class="banner">' + icon('info') + '<div class="banner__body">' + esc(hint) +
        '<div class="banner__actions"><button class="btn btn--quiet btn--sm" data-action="open-sheet" data-sheet="consent" data-conv="' + esc(convId) + '">看看说明</button></div></div></div>');
    }
    if (!isFriend && !anyRevoked && !c.frozen && c.effective && dyn.presence < 0.42) {
      banners.push('<div class="banner banner--low">' + icon('leaf') + '<div class="banner__body">这段对话最近安静了一些，仍在这里。你发出的新消息会让它先亮一点，下一次结算后正式重算；也可以就自然地再打个招呼。</div></div>');
    }

    /* topics */
    const topics = MOCK.topics[peerId] || MOCK.fallbackTopics;
    const topicsOpen = ui.topicsOpen[convId] !== undefined ? ui.topicsOpen[convId] : conv.messages.length <= 4;
    const topicsHtml = '<section class="topics" aria-label="话题建议"><div class="topics__head"><span class="topics__title">' + icon('sparkle') + '不知道聊什么？</span>' +
      '<button class="topics__toggle" data-action="toggle-topics" data-conv="' + esc(convId) + '">' + (topicsOpen ? '收起' : '展开') + '</button></div>' +
      (topicsOpen ? '<div class="topics__hint">点一下会放进输入框，可以改成你自己的话。这些话题不会透露任何人的回答或画像细节。</div>' +
        '<div class="topics__list">' + topics.map(function (t, i) {
          return '<button class="topic" data-action="use-topic" data-conv="' + esc(convId) + '" data-index="' + i + '"><span>' + esc(t) + '</span>' + icon('plus') + '</button>';
        }).join('') + '</div>' : '') + '</section>';

    /* timeline */
    const timeline = conv.messages.map(function (m) { return { kind: 'message', seq: m.seq, day: m.day, time: m.time, data: m }; })
      .concat(conv.system_events.map(function (e) { return { kind: 'system', seq: e.seq, day: e.day, time: e.time, data: e }; }))
      .sort(function (a, b) { return a.seq - b.seq; });
    let prevDay = null;
    const timelineHtml = [];
    timeline.forEach(function (item) {
      if (item.day !== prevDay) {
        timelineHtml.push('<div class="chat-date">' + esc(S.dayLabel(item.day)) + '</div>');
        prevDay = item.day;
      }
      if (item.kind === 'system') {
        timelineHtml.push('<div class="msg msg--system">' + esc(item.data.text) + '</div>');
      } else {
        const m = item.data;
        const mine = m.sender === me;
        timelineHtml.push('<div class="msg ' + (mine ? 'msg--me' : 'msg--peer') + '"><div class="msg__row">' +
          (mine ? '' : '<span class="msg__avatar">' + avatar(peer, 'sm') + '</span>') +
          '<div class="bubble">' + esc(m.text) + '</div></div>' +
          '<span class="msg__meta">' + esc(m.time) + '</span></div>');
      }
    });
    const timelineSection = '<div class="timeline" role="log" aria-label="消息记录">' +
      (timeline.length ? timelineHtml.join('') + (conv.messages.length === 0 ? '<div class="chat-empty-hint">还没有人开口。可以从上面的一个话题开始，也可以就简单说声嗨。</div>' : '')
        : '<div class="chat-empty-hint">还没有消息。可以从上面的话题里挑一个，或者就简单说声嗨。</div>') +
      '</div>';

    const draft = ui.chatDraft[convId] || '';
    /* block 不禁止发送（契约 §9.2 / §15.2）：输入栏始终可用；撤回也从不停止普通聊天。 */
    const composer = '<div class="composer">' +
      '<div class="composer__row"><textarea id="chat-input" class="composer__input" rows="1" maxlength="600" placeholder="说点什么…" aria-label="输入消息" data-conv="' + esc(convId) + '">' + esc(draft) + '</textarea>' +
      '<button class="composer__send" data-action="send-message" data-conv="' + esc(convId) + '" aria-label="发送">' + icon('send') + '</button></div>' +
      '<div class="composer__hint">Enter 发送 · Shift+Enter 换行</div></div>';

    return {
      title: peer.display_name,
      html: header +
        '<main class="page page--chat"><div class="chat-body">' + banners.join('') + topicsHtml + timelineSection + '</div></main>' + composer
    };
  }

  /* ---------------- contacts ---------------- */

  function contactsView(s) {
    const me = s.currentUser;
    const list = S.listContacts(s, me);
    const rows = list.map(function (c) {
      const ps = S.profileSummaryOf(s, c.peerId);
      return '<a class="contact" href="#/chat/' + esc(c.convId) + '">' + avatar(c.peer, 'md') +
        '<div class="contact__body"><div class="contact__name">' + esc(c.peer.display_name) + ' <span class="badge badge--friend">' + icon('check') + '好友</span></div>' +
        '<div class="contact__line">' + esc(ps.public_line || '') + '</div></div>' +
        '<span class="btn-chat contact__go">' + icon('chat') + '发消息</span></a>';
    }).join('');
    const body = list.length ? '<div>' + rows + '</div><p class="list-foot">好友会一直留在彼此的通讯录里。<br>不参与淡化，也不会再出现在推荐里。</p>'
      : emptyState('people', '还没有好友', '在聊天里发出好友邀请，对方确认后，就会出现在这里。加好友需要双方都同意。', '<a class="btn btn--soft" href="#/chats">去会话列表</a>');
    return {
      title: '通讯录',
      html: mainTopbar(s, '通讯录', '一直留在这里的人') +
        '<main class="page"><p class="page-lead">成为好友需要双方确认。好友会话会置顶、一直保留，不再被淡化，彼此也不再出现在推荐里。</p>' + body + '</main>' + tabbar('contacts', s)
    };
  }

  /* ---------------- me ---------------- */

  function consentStateText(conv, me) {
    const c = S.consentView(conv, me);
    const isFriend = conv.friend.status === 'friends';
    if (c.my_status === 'revoked') return '你已撤回同意：动态停在撤回前，已有画像证据保留；聊天照常';
    if (c.peer_status === 'revoked') return '对方已撤回同意：动态停在撤回前，已有画像证据保留；聊天照常';
    if (c.effective && c.frozen) return '双方已重新同意：下一次结算后恢复更新，只处理此后的新消息';
    if (c.effective) return isFriend ? '双方已同意，会进入每日结算；好友会话始终置顶、不淡化' : '双方已同意，会进入每日结算';
    if (c.my_status === 'granted') return '你已同意，等对方同意后才会生效';
    if (c.peer_status === 'granted') return '对方已同意，等你决定';
    return '未同意，只是普通聊天';
  }

  function meView(s) {
    const me = s.currentUser;
    const u = S.userOf(me);
    const expKey = s.expectations[me] || 'open';
    const expDef = MOCK.expectations.find(function (e) { return e.key === expKey; }) || MOCK.expectations[0];
    const statedSimilarity = S.statedSimilarityOf(s, me);
    const convs = Object.keys(s.conversations).map(function (id) { return s.conversations[id]; })
      .filter(function (c) { return S.isParticipant(c, me); })
      .sort(function (a, b) { return S.lastActivityKey(b) - S.lastActivityKey(a); });
    const consentRows = convs.map(function (conv) {
      const peerId = S.otherUser(conv, me);
      const peer = S.userOf(peerId);
      return '<a class="consent-row" href="#/chat/' + esc(conv.id) + '"><span class="presence-avatar">' + avatar(peer, 'sm') + '</span>' +
        '<div class="consent-row__body"><div class="consent-row__name">' + esc(peer.display_name) + (conv.friend.status === 'friends' ? ' <span class="badge badge--friend">好友</span>' : '') + '</div>' +
        '<div class="consent-row__state">' + esc(consentStateText(conv, me)) + '</div></div>' +
        '<span class="consent-row__go">' + icon('chevron') + '</span></a>';
    }).join('');
    const consentHtml = convs.length ? consentRows : '<p class="tiny muted">还没有会话。等你在推荐里打开一段对话，这里会记录每段对话的同意状态。</p>';
    const blockedByMe = s.blocks.filter(function (b) { return b.by === me; });
    /* 48h 默认不提供解除屏蔽（契约 §9.2 / §15.2）：这里只读展示。 */
    const blockedHtml = blockedByMe.length ? blockedByMe.map(function (b) {
      const t = S.userOf(b.target);
      return '<div class="blocked-row">' + avatar(t, 'sm') + '<div class="blocked-row__body">' + esc(t.display_name) + '</div>' +
        '<span class="tiny muted">已屏蔽</span></div>';
    }).join('') + '<p class="tiny muted" style="padding: 2px 2px 4px">屏蔽只影响推荐与匹配 gate，不会隐藏会话，也不禁止发送消息；48 小时演示内不提供解除屏蔽。</p>'
      : '<p class="tiny muted" style="padding: 2px 2px 4px">没有屏蔽任何人。</p>';

    const seg = MOCK.expectations.map(function (e) {
      const on = e.key === expKey;
      return '<button class="seg__opt' + (on ? ' seg__opt--on' : '') + '" role="radio" aria-checked="' + (on ? 'true' : 'false') + '" data-action="set-expectation" data-key="' + e.key + '">' +
        '<span class="seg__radio" aria-hidden="true"></span><span class="grow"><span class="seg__label">' + esc(e.label) +
        '<span class="seg__flag ' + (e.hard ? '' : 'seg__flag--soft') + '">' + (e.hard ? '明确条件' : '仅作参考') + '</span></span>' +
        '<span class="seg__hint">' + esc(e.hint) + '</span></span></button>';
    }).join('');
    const expNote = expDef.hard
      ? '现在：「' + expDef.label + '」会作为明确的匹配条件。和你期待不同的人不会互相推荐；你随时可以更改。'
      : '现在：顺其自然，只作为轻轻的参考，不会限制你会遇见谁。只有明确选择「只交朋友」或「只想恋爱」时，才会成为硬条件。';
    /* 更想认识：滑块映射 matching_preference.stated_similarity（0 相近 · 0.5 中性 · 1 互补）。
       只作参考；输入时不触发整页重渲染，松手 / change 时才写入并渲染。 */
    const prefLabel = (function () {
      if (statedSimilarity <= 0.05) return '更想认识相近的人';
      if (statedSimilarity >= 0.95) return '更想认识互补的人';
      if (Math.abs(statedSimilarity - 0.5) < 0.05) return '都可以，看缘分（中性）';
      return statedSimilarity < 0.5 ? '略偏相近' : '略偏互补';
    })();
    const sliderValue = Math.round(statedSimilarity * 100) / 100;

    return {
      title: '我的',
      html: mainTopbar(s, '我的', '慢慢来，不着急') +
        '<main class="page">' +
        '<div class="me-head">' + avatar(u, 'lg') +
        '<div><div class="me-head__name">' + esc(u.display_name) + '</div>' +
        '<div class="me-head__sub">演示账号 ' + esc(u.demo_key || '') + ' · 只读画像与隐私设置</div></div></div>' +
        '<a class="entry-row" href="#/profile"><span class="entry-row__icon">' + icon('user') + '</span>' +
        '<span class="entry-row__body"><span class="entry-row__title">画像摘要</span><span class="entry-row__desc">只读 · 由你的回答和之后的聊天慢慢形成，不能手动修改</span></span>' +
        '<span class="entry-row__go">' + icon('chevron') + '</span></a>' +

        '<div class="section-title">关系预期 <small>默认只作参考</small></div>' +
        '<div class="card"><div class="seg" role="radiogroup" aria-label="关系预期">' + seg + '</div>' +
        '<div class="note-box note-box--plain mt-12">' + esc(expNote) + '</div></div>' +

        '<div class="section-title">更想认识 <small>只作参考</small></div>' +
        '<div class="card"><div class="pref-slider">' +
        '<div class="pref-slider__ends"><span>更想认识相近的人</span><span>更想认识互补的人</span></div>' +
        '<input id="matching-pref" class="pref-range" type="range" min="0" max="1" step="0.1" value="' + sliderValue + '" data-field="matching-pref" aria-label="更想认识相近或互补的人" aria-valuetext="' + esc(prefLabel) + '">' +
        '<div class="pref-slider__now" id="matching-pref-label">' + esc(prefLabel) + '</div>' +
        '<p class="tiny muted mt-8">只是一个轻轻的倾向（更想相近 ↔ 更想互补，默认中性）：最终会由你的互动慢慢决定，不改变这里的推荐结果。</p></div></div>' +

        '<div class="section-title">隐私与同意记录 <small>按对话进行</small></div>' +
        '<div class="card card--tight">' + consentHtml +
        '<div class="note-box mt-12">同意按对话、按人记录。只有双方都同意，对话才会进入匹配结算。任一方撤回后：只停止后续更新，不删除、不回溯已生成的画像证据；动态停在撤回前；普通聊天照常。</div></div>' +

        '<div class="section-title">安全与历史</div>' +
        '<a class="entry-row" href="#/history"><span class="entry-row__icon">' + icon('archive') + '</span>' +
        '<span class="entry-row__body"><span class="entry-row__title">历史恢复</span><span class="entry-row__desc">被你隐藏或结束的对话，只有你能找回</span></span>' +
        '<span class="entry-row__go">' + icon('chevron') + '</span></a>' +
        '<div class="mt-12">' + blockedHtml + '</div>' +

        '<div class="section-title">演示与设置</div>' +
        '<div class="card settings-card">' +
        '<button class="settings-row" data-action="open-sheet" data-sheet="account"><span>切换演示账号<span class="settings-row__desc">当前：' + esc(u.display_name) + '（演示账号 ' + esc(u.demo_key || '') + '）</span></span><span class="settings-row__go">' + icon('switch') + '</span></button>' +
        '<button class="settings-row" data-action="goto" data-href="#/admin"><span>进入管理端（演示）<span class="settings-row__desc">种子数据 · 手动结算 · 时间旅行 · 日志</span></span><span class="settings-row__go">' + icon('chevron') + '</span></button>' +
        '<button class="settings-row" data-action="open-sheet" data-sheet="reset"><span>重置演示数据<span class="settings-row__desc">回到初始种子，清空这个浏览器里的本地改动</span></span><span class="settings-row__go">' + icon('refresh') + '</span></button>' +
        '<button class="settings-row" data-action="logout"><span>退出登录<span class="settings-row__desc">回到演示账号入口</span></span><span class="settings-row__go">' + icon('arrowRight') + '</span></button>' +
        '</div>' +
        '<p class="list-foot">本地原型 · 所有数据保存在此浏览器，不会上传。</p>' +
        '</main>' + tabbar('me', s)
    };
  }

  /* ---------------- history ---------------- */

  function historyView(s) {
    const me = s.currentUser;
    const list = S.listHistory(s, me);
    const cards = list.map(function (h) {
      const peer = h.peer;
      const conv = h.conv;
      let badge = '<span class="badge badge--quiet">' + icon('eyeOff') + '已隐藏</span>';
      let meta = '';
      const when = (h.meta && h.meta.day !== undefined && h.meta.day !== null) ? (S.dayLabel(h.meta.day) + ' ' + h.meta.time) : '';
      if (h.kind === 'ended') { badge = '<span class="badge badge--quiet">' + icon('archive') + '已结束</span>'; meta = '你结束了这段对话' + (when ? ' · ' + when : ''); }
      else { meta = '你隐藏了这段对话' + (when ? ' · ' + when : ''); }
      const last = S.lastMessageOf(conv);
      const actions = '<button class="btn btn--soft btn--sm" data-action="restore-conv" data-conv="' + esc(h.convId) + '">恢复到会话列表</button>' +
        '<a class="btn btn--quiet btn--sm" href="#/chat/' + esc(h.convId) + '">打开聊天</a>';
      return '<div class="history-card">' + avatar(peer, 'md') +
        '<div class="history-card__body"><div class="history-card__top"><span class="history-card__name">' + esc(peer.display_name) + '</span>' + badge + '</div>' +
        '<div class="history-card__meta">' + esc(meta) + '</div>' +
        (last ? '<div class="history-card__meta">最后一条消息：' + esc(last.text.length > 40 ? last.text.slice(0, 40) + '…' : last.text) + '</div>' : '') +
        '<div class="history-card__actions">' + actions + '</div></div></div>';
    }).join('');
    const body = list.length ? '<div>' + cards + '</div>' :
      emptyState('archive', '这里还空着', '被你隐藏或结束的对话，会在这里等你。系统不会主动把对方再推荐回来。');
    return {
      title: '历史恢复',
      html: subTopbar('历史恢复', '#/me') +
        '<main class="page page--sub">' +
        '<p class="page-lead">这里是你主动隐藏或结束的对话。系统不会把它们自动放回列表，也不会主动把对方再推荐给你——只有你可以恢复。</p>' +
        body +
        '<div class="note-box note-box--plain mt-16">隐藏和结束只是你自己的选择，只影响你的会话列表，不会通知对方，也不等于举报或屏蔽。恢复后，对方也不会因此重新出现在推荐里。</div>' +
        '</main>'
    };
  }

  /* ---------------- admin ---------------- */

  /* 内部 code 对齐契约 SettlementConversationOutcome；中文标签只是展示。
     processed / skipped_no_messages / skipped_not_effective / frozen / failed（原型未模拟 failed）。 */
  const CODE_CHIP = {
    processed: '已处理',
    skipped_no_messages: '无新消息 · 跳过（仍重算动态）',
    skipped_not_effective: '未双方同意 · 不抽取',
    frozen: '已撤回 · 停止更新 / 冻结',
    failed: '处理失败'
  };

  function runSummaryChips(run) {
    const s = run.summary || {};
    const defs = [
      ['processed', '处理'], ['skipped_no_messages', '无新消息'], ['skipped_not_effective', '未生效跳过'],
      ['frozen', '撤回冻结'], ['failed', '失败']
    ];
    return defs.filter(function (d) { return s[d[0]] > 0; }).map(function (d) {
      return '<span class="log-chip log-chip--' + d[0] + '">' + d[1] + ' ' + s[d[0]] + '</span>';
    }).join('');
  }

  function renderRun(run) {
    const items = run.items.map(function (it) {
      return '<div class="log-item"><div class="log-item__head"><span class="log-item__pair">' + esc(it.pair) + '</span>' +
        '<span class="log-chip log-chip--' + it.code + '">' + esc(CODE_CHIP[it.code] || it.code) + '</span></div>' +
        '<div class="log-item__lines">' + it.lines.map(function (l) { return '<div class="log-item__line">' + esc(l) + '</div>'; }).join('') + '</div></div>';
    }).join('');
    return '<article class="run"><div class="run__head"><div class="run__title">' + (run.seeded ? '种子基线 · ' : '') + esc(run.date_label) + ' 结算 <small>' +
      (run.seeded ? '种子生成 · ' + esc(run.time) : esc(run.created_time || run.time) + ' · 手动触发') + '</small></div>' +
      '<div class="run__meta">窗口 ' + esc(run.window_label) + '（7 天） · 共 ' + run.conv_count + ' 段会话' + (run.seeded ? ' · 基线数据' : '') + '</div>' +
      (run.note ? '<div class="run__meta">' + esc(run.note) + '</div>' : '') +
      '<div class="run__summary">' + runSummaryChips(run) + '</div></div>' +
      '<div class="run__items">' + items + '</div></article>';
  }

  function boardRows(s) {
    const convs = Object.keys(s.conversations).map(function (id) { return s.conversations[id]; });
    const ranks = S.rankMap(s, 'u_a');
    convs.sort(function (a, b) {
      const ra = ranks[a.id] ? ranks[a.id].rank : 99;
      const rb = ranks[b.id] ? ranks[b.id].rank : 99;
      if (ra !== rb) return ra - rb;
      return a.id < b.id ? -1 : 1;
    });
    return convs.map(function (conv) {
      const dyn = S.displayDynamics(conv);
      const eff = conv.users.every(function (u) { return conv.consent[u] && conv.consent[u].status === 'granted'; });
      const isFriend = conv.friend.status === 'friends';
      const blocked = S.isBlockedPair(s, conv.users[0], conv.users[1]);
      let stateText = '未进入结算（初始 / 宽限期）';
      if (isFriend) stateText = conv.dynamics.frozen_revoked ? '好友 · 置顶不淡化（匹配同意已撤回冻结）' : '好友 · 置顶不淡化';
      else if (dyn.state === 'frozen') stateText = '已冻结（停止更新）';
      else if (dyn.state === 'active') stateText = '已进入结算';
      const consentChips = conv.users.map(function (u) {
        const st = (conv.consent[u] && conv.consent[u].status) || 'none';
        return '<span class="chip ' + (st === 'granted' ? 'chip--sage' : (st === 'revoked' ? 'chip--mist' : '')) + '">' + esc(S.nameOf(u)) + '：' + esc(S.statusLabel(st)) + '</span>';
      }).join('');
      const pending = conv.messages.filter(function (m) { return m.eligible && !m.processed; }).length;
      const visText = conv.users.map(function (u) {
        const v = conv.visibility[u] || 'active';
        return S.nameOf(u) + ' 列表：' + (v === 'active' ? 'active' : v === 'hidden' ? 'hidden' : 'ended');
      }).join(' · ');
      return '<div class="board-row"><div class="board-row__top"><span class="board-row__pair">' + esc(S.pairLabel(conv)) + '</span>' +
        '<span class="badge ' + (isFriend ? 'badge--friend' : (dyn.state === 'frozen' || conv.dynamics.frozen_revoked ? 'badge--frozen' : (dyn.state === 'active' ? 'badge--wait' : 'badge--quiet'))) + '">' + esc(stateText) + '</span></div>' +
        '<div class="board-row__meta">' + consentChips +
        '<span class="chip ' + (eff ? 'chip--sage' : '') + '">' + (eff ? '有效同意' : '未生效') + '</span>' +
        '<span class="chip">好友：' + esc(conv.friend.status) + '</span>' +
        (blocked ? '<span class="chip chip--mist">存在屏蔽</span>' : '') +
        (conv.friend.status === 'pending' ? '<span class="chip chip--amber">好友邀请待确认（' + esc(S.nameOf(conv.friend.requester)) + ' 发起）</span>' : '') +
        '</div><div class="board-row__nums">' + esc(visText) + ' · 派生观察日 <b>' + S.derivedDays(conv) + '</b> · 待处理的可抽取消息 <b>' + pending + '</b><br>' +
        '卡片显示值：存在感 <b>' + dyn.presence.toFixed(3) + '</b> · 卡片透明度 <b>' + dyn.opacity.toFixed(2) + '</b>（存储值见结算日志）· 最近结算日 ' +
        (dyn.settled_day === null || dyn.settled_day === undefined ? '—' : esc(S.dayLabel(dyn.settled_day))) + '</div></div>';
    }).join('');
  }

  function adminView(s, ui) {
    const settledToday = s.settled[String(s.currentDay)];
    const manualRuns = s.runs.filter(function (r) { return !r.seeded; });
    const runsHtml = s.runs.map(renderRun).join('');
    const board = boardRows(s);
    const audit = s.audit.slice().sort(function (a, b) {
      if (b.day !== a.day) return b.day - a.day;
      return String(b.time || '').localeCompare(String(a.time || ''));
    }).slice(0, 12);
    const auditHtml = audit.length ? audit.map(function (a) {
      return '<div class="audit-row"><span class="audit-row__time">' + esc(S.dayLabel(a.day) + ' ' + (a.time || '')) + '</span><span>' + esc(a.text) + '</span></div>';
    }).join('') : '<div class="tiny muted">还没有记录。</div>';

    const me = s.currentUser;
    let backHref = '#/login';
    let backText = '去登录';
    if (me) {
      const done = s.onboarding[me] && s.onboarding[me].completed;
      backHref = done ? '#/recommendations' : '#/onboarding';
      backText = '返回用户端';
    }

    const hintText = settledToday
      ? '今天（' + S.dayLabel(s.currentDay) + '）已结算过：同一天再次触发不会重复计算（幂等）。如果刚刚在用户端发了新消息，请先点「推进一天并结算」。'
      : '推荐演示：让双方在对话里完成同意并互发消息 → 回到这里点「推进一天并结算」→ 在日志里看同意门控与动态变化。';

    return {
      title: '管理端 · 演示',
      html: '<header class="admin-top"><div class="admin-top__title"><strong>管理端 · 演示</strong><span>种子 / 手动结算 / 时间旅行 / 日志</span></div>' +
        '<div class="topbar__right"><span class="chip chip--outline">' + icon('calendar') + '今天 ' + esc(S.dayLabel(s.currentDay)) + '</span>' +
        '<a class="btn btn--ghost btn--sm" href="' + backHref + '">' + backText + '</a></div></header>' +
        '<main class="admin-main">' +

        '<section class="admin-section" id="admin-controls"><div class="admin-section__head"><h2 class="admin-section__title">演示控制</h2><span class="admin-section__tag">只影响本地演示</span></div>' +
        '<p class="admin-section__desc">时间旅行只改变演示用的日期与结算窗口，不加速真实时间。手动结算是每天 04:00 结算的等价触发；同一天重复触发保持幂等。窗口为结算日往前 7 个完整自然日。</p>' +
        '<div class="admin-grid">' +
        '<div class="admin-stat"><div class="admin-stat__label">演示日期</div><div class="admin-stat__value">' + esc(S.dayLabel(s.currentDay)) + '</div><div class="admin-stat__sub">今天 = 6月8日 + ' + s.currentDay + ' 天</div></div>' +
        '<div class="admin-stat"><div class="admin-stat__label">本次结算窗口</div><div class="admin-stat__value" style="font-size:14px">' + esc(S.windowLabel(s.currentDay)) + '</div><div class="admin-stat__sub">' + (settledToday ? '今天已结算 · 再次触发不重复计算' : '今天尚未手动结算') + '</div></div>' +
        '<div class="admin-stat"><div class="admin-stat__label">已手动结算</div><div class="admin-stat__value">' + manualRuns.length + ' 次</div><div class="admin-stat__sub">另有 1 条种子基线日志</div></div>' +
        '<div class="admin-stat"><div class="admin-stat__label">当前会话</div><div class="admin-stat__value">' + Object.keys(s.conversations).length + ' 段</div><div class="admin-stat__sub">含种子与本次新增</div></div>' +
        '</div>' +
        '<div class="admin-actions">' +
        '<button class="btn btn--sm" data-action="admin-settle">' + icon('refresh') + '手动结算 · ' + esc(S.dayLabel(s.currentDay)) + '</button>' +
        '<button class="btn btn--sm btn--ghost" data-action="admin-advance">推进一天</button>' +
        '<button class="btn btn--sm btn--soft" data-action="admin-advance-settle">' + icon('calendar') + '推进一天并结算</button>' +
        '<button class="btn btn--sm btn--ghost" data-action="open-sheet" data-sheet="reset">' + icon('refresh') + '重新载入种子数据</button>' +
        '</div>' +
        '<div class="admin-hint"><strong>演示提示：</strong>' + esc(hintText) + '</div>' +
        '<div class="admin-section__desc" style="margin-top:10px">种子：2 个演示账号（林夏 / 周屿）、10 位候选、7 段种子会话与 7 天历史信号；首次进入已有一条 6月7日 的种子基线日志。</div>' +
        '</section>' +

        '<section class="admin-section" id="admin-runs"><div class="admin-section__head"><h2 class="admin-section__title">结算日志</h2><span class="admin-section__tag">内部 · 最新在前</span></div>' +
        '<p class="admin-section__desc">每段会话单独判断（outcome 采用契约枚举：processed / skipped_no_messages / skipped_not_effective / frozen / failed）：未达到双方有效同意 → 不抽取（已撤回且有动态的冻结保留）；好友不改变匹配同意，双方有效同意时仍参与抽取/结算，卡片置顶不淡化；屏蔽只影响推荐池与匹配 gate，不改变同意/动态。日志只展示结构化统计，不含聊天原文。</p>' +
        '<div class="run-list">' + runsHtml + '</div></section>' +

        '<section class="admin-section" id="admin-board"><div class="admin-section__head"><h2 class="admin-section__title">会话门控状态</h2><span class="admin-section__tag">内部 · 实时</span></div>' +
        '<p class="admin-section__desc">把每段会话的匹配同意（按人）、好友关系、可见性与动态状态放在一起看。presence / opacity 仅用于演示会话列表卡片的排序与透明度，不是匹配分数，也不会出现在用户端。</p>' +
        '<div class="board">' + board + '</div></section>' +

        '<section class="admin-section" id="admin-audit"><div class="admin-section__head"><h2 class="admin-section__title">最近同意 / 好友 / 安全事件</h2><span class="admin-section__tag">最近 12 条</span></div>' +
        '<div class="audit-list">' + auditHtml + '</div></section>' +

        '<section class="admin-section" id="admin-rules"><div class="admin-section__head"><h2 class="admin-section__title">口径与红线</h2><span class="admin-section__tag">demo checklist</span></div>' +
        '<div class="admin-rule-list">' +
        '<div class="admin-rule"><span class="admin-rule__num">1</span><span><strong>未双方同意，不抽取、不进入匹配。</strong>单方同意只记录同意状态；结算日志为 <code>skipped_not_effective</code>（中文「未双方同意 · 不抽取」）。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">2</span><span><strong>撤回只停止更新。</strong>不再抽取、不再更新画像与会话动态；动态冻结在最后一次结算结果。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">3</span><span><strong>已有派生保留。</strong>撤回前已生成的画像证据与观察日保留，不删除、不回溯重算；继续作为画像证据参与后续匹配。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">4</span><span><strong>重新同意只处理新消息。</strong>撤回期间的消息不补算；恢复之后的新消息才进入后续结算。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">5</span><span><strong>好友置顶、不淡化。</strong>好友会话固定置顶、卡片透明度 1，不参与动态排序；双方退出推荐池。好友确认不改变匹配同意：只要双方有效同意，好友会话仍参与抽取/结算；未同意则不抽取。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">6</span><span><strong>淡化只作用在会话列表卡片。</strong>排序 + 透明度；聊天内的消息气泡不变。未进入匹配（未双方同意 / 尚未结算）的对话不淡化（opacity = 1）；进入结算后存在感地板 0.15、卡片透明度最低 0.32（地板映射 0.20 + 0.80 × 0.15；静默 1–2 天约 0.33、3 天起 0.32），永不自动消失。新的合格消息会按最新消息日重算即时 recency 视图（下一次结算正式写入）：即时视图可能因日期推进低于存储基线（如沈知夏初始显示 0.920 / 0.94、基线存储 0.956 / 0.97），结算后与存储值对齐。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">7</span><span><strong>用户端不显示分数、不显示问题答案。</strong>推荐理由只用模板化、可解释、非敏感维度；敏感维度永不进入理由与摘要。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">8</span><span><strong>演示说明。</strong>本页 presence / opacity 采用简化演示公式与占位抽取统计，用于演示门控、冻结与排序语义；具体数值以 docs/prototype/algorithm 与后端实现为准。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">9</span><span><strong>屏蔽只影响推荐池与匹配 gate。</strong>不通知对方、保留会话与消息、不自动隐藏入口、不禁止发送、48h 不提供解除屏蔽；不改变 consent / 好友 / 可见性 / dynamics；ConsentView.frozen 只由撤回触发。</span></div>' +
        '</div>' +
        '<div class="admin-rule"><span class="admin-rule__num">·</span><span>数据仅来自浏览器本地种子与你的操作，不发送任何网络请求。本页不展示聊天原文；所有数字均为内部演示值。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">·</span><span>日志口径：<code>存储存在感 / 存储卡片透明度</code> 为结算写入 dynamics 的内部值；<code>卡片显示存在感 / 卡片显示透明度</code> 为会话列表当前显示值（含即时 recency 视图，结算后与存储值对齐）。基线日志同时列出两者；沈知夏初始显示 0.920 / 0.94 低于基线存储 0.956 / 0.97，是日期推进导致 recency 衰减，6月7日 新消息只是相对无新消息时托住显示。</span></div>' +
        '<div class="admin-rule"><span class="admin-rule__num">·</span><span>演示取舍：presence / opacity 为简化公式 + 占位抽取（非 algo_ref 精确实现）；11 题与维度 key 为 UI 示意、非算法 / API seed；<code>skipped_no_messages</code> 在原型里也用于「无新增消息但按窗口已有观察 / 宽限期重算动态」。详见 <code>docs/prototype/ux/screen-spec.md</code> §9 与 <code>prototype/web/README.md</code> §11。</span></div>' +
        '</section>' +
        '</main>'
    };
  }

  /* ---------------- sheets ---------------- */

  function sheetWrap(title, inner, label) {
    return '<div class="scrim" data-action="close-sheet" aria-hidden="true"></div>' +
      '<section class="sheet" role="dialog" aria-modal="true" aria-label="' + esc(label || title) + '">' +
      '<div class="sheet__handle" aria-hidden="true"></div>' + inner + '</section>';
  }

  function sheetClose(label) {
    return '<button class="sheet__close" data-action="close-sheet">' + (label || '先不看了') + '</button>';
  }

  function renderSheet(s, ui, route) {
    if (!ui.sheet) return '';
    const me = s.currentUser || 'u_a';
    const sh = ui.sheet;
    const peerDemoSwitch = function (convId, peerId) {
      const peer = S.userOf(peerId);
      if (!peer || !peer.is_demo || peerId === me) return '';
      return '<button class="btn btn--ghost" data-action="switch-peer-view" data-conv="' + esc(convId) + '" data-user="' + esc(peerId) + '">' + icon('switch') + '切换为 ' + esc(peer.display_name) + ' 的视角（演示）</button>';
    };

    if (sh.type === 'account') {
      const u = currentUser(s);
      function accOpt(id) {
        const x = MOCK.users[id];
        const cur = u && u.id === id;
        return '<button class="account-option" data-action="switch-account" data-user="' + id + '"' + (cur ? ' aria-current="true"' : '') + '>' + avatar(x, 'md') +
          '<span class="account-option__body"><span class="account-option__name">' + esc(x.display_name) + ' <small>演示账号 ' + esc(x.demo_key) + (cur ? ' · 当前' : '') + '</small></span>' +
          '<span class="account-option__hint">' + esc(x.login_hint) + '</span></span>' + (cur ? '<span class="badge badge--friend">' + icon('check') + '正在使用</span>' : '<span class="account-option__go">' + icon('chevron') + '</span>') + '</button>';
      }
      return sheetWrap('切换演示账号',
        '<h2 class="sheet__title">切换演示账号</h2>' +
        '<p class="sheet__text">同一段对话会以另一方的视角出现：同意、撤回、好友确认都会即时同步到两个账号。</p>' +
        '<div class="mt-12">' + accOpt('u_a') + accOpt('u_b') + '</div>' +
        '<div class="sheet__note">演示提示：两个账号共享同一份本地数据。切到周屿（B）后，可以从会话列表打开与林夏的对话。</div>' +
        '<div class="sheet__actions"><button class="btn btn--ghost" data-action="logout">' + icon('arrowRight') + '退出登录</button></div>' +
        sheetClose('收起'));
    }

    if (sh.type === 'reset') {
      return sheetWrap('重新载入种子数据',
        '<h2 class="sheet__title">重新载入种子数据？</h2>' +
        '<p class="sheet__text">会清空这个浏览器里的演示改动——包括你的回答、消息、匹配同意、好友、屏蔽和结算日志——然后回到初始的种子状态。</p>' +
        '<div class="sheet__note">适合在给下一位评审演示之前重置。真实产品里不会有这个入口。</div>' +
        '<div class="sheet__actions"><button class="btn" data-action="confirm-reset">' + icon('refresh') + '重新载入</button>' +
        '<button class="btn btn--ghost" data-action="close-sheet">先不重置</button></div>');
    }

    if (sh.type === 'consent') {
      const conv = s.conversations[sh.convId];
      if (!conv) return '';
      const peerId = S.otherUser(conv, me);
      const peer = S.userOf(peerId);
      const c = S.consentView(conv, me);
      const isFriend = conv.friend.status === 'friends';
      const blockedByMe = S.isBlockedBy(s, me, peerId);
      const my = c.my_status, other = c.peer_status;
      const stateNote = (function () {
        if (c.effective && c.frozen) return { cls: 'sheet__note--mist', text: '你们已重新同意。下一次结算后恢复更新；只处理恢复之后的新消息，撤回期间的消息不补算。在那之前，动态仍停在撤回前。普通聊天照常。' };
        if (my === 'revoked') return { cls: 'sheet__note--mist', text: '你已撤回：只停止后续更新——不再抽取、不再更新画像与会话动态；排序和存在感停在撤回前；已经生成的画像证据保留，不删除、不回溯。普通聊天照常。' };
        if (other === 'revoked') return { cls: 'sheet__note--mist', text: '对方已撤回：这段对话的动态停在撤回前，不再更新；已经生成的画像证据保留。普通聊天照常。' };
        if (c.effective) return { cls: 'sheet__note--sage', text: '双方都已同意。新增的消息会进入每日结算；你随时可以撤回。' + (isFriend ? '好友会话始终置顶、不淡化，但仍按有效同意参与抽取与结算。' : '') };
        if (my === 'granted') return { cls: 'sheet__note--amber', text: '你已同意。等对方也同意后，这段对话才会进入匹配；在那之前它只是普通聊天。' };
        if (other === 'granted') return { cls: 'sheet__note--amber', text: '对方已同意。只有你也同意后，这段对话才会进入匹配；在那之前它只是普通聊天。' };
        return { cls: 'sheet__note', text: '还没有人同意。这段对话目前只是普通聊天，不进入匹配。' };
      })();
      let actions = '';
      /* block 不改变同意，也不禁止修改同意（契约 T10）：始终显示当前同意状态的可用操作。 */
      if (my === 'none') actions += '<button class="btn" data-action="grant-consent" data-conv="' + esc(conv.id) + '">' + icon('shield') + '同意用于匹配</button>';
      if (my === 'granted') actions += '<button class="btn btn--danger" data-action="open-sheet" data-sheet="confirm-revoke" data-conv="' + esc(conv.id) + '">' + icon('clock') + '撤回同意</button>';
      if (my === 'revoked') actions += '<button class="btn" data-action="grant-consent" data-conv="' + esc(conv.id) + '">' + icon('shield') + '重新同意</button>' +
        '<div class="sheet__text tiny">重新同意后，只处理恢复之后的新消息；撤回期间的消息不补算。</div>';
      return sheetWrap('这段对话用于匹配吗？',
        '<h2 class="sheet__title">这段对话用于匹配吗？</h2>' +
        '<p class="sheet__text">只有你们双方都同意，这段聊天才会进入匹配：每天固定时刻结算一次，用来轻轻调整会话在列表里的位置和存在感。不同意也没关系，聊天照常。</p>' +
        '<p class="sheet__text">双方都同意后，新增的消息会用于每日结算，其中会把必要内容交给第三方模型做结构化抽取；匹配侧只保存结构化特征和置信度，不保存聊天原文。撤回后只停止后续更新，已经生成的部分会保留。</p>' +
        '<div class="sheet__note ' + stateNote.cls + '">' + esc(stateNote.text) + '</div>' +
        '<div class="sheet__note">同意只针对这段对话，和加好友是两件事。' + (my === 'revoked' || other === 'revoked' ? '' : '只有双方都同意才会生效。') + '</div>' +
        (peer.is_demo && peerId !== me ? '<div class="sheet__note">演示提示：切到 ' + esc(peer.display_name) + ' 的视角，可以体验双方同意、撤回与好友确认。</div>' : '') +
        '<div class="sheet__actions">' + actions + (peer.is_demo && peerId !== me ? peerDemoSwitch(conv.id, peerId) : '') + '</div>' +
        sheetClose('收起'));
    }

    if (sh.type === 'confirm-revoke') {
      const conv = s.conversations[sh.convId];
      if (!conv) return '';
      const peerId = S.otherUser(conv, me);
      return sheetWrap('撤回匹配同意？',
        '<h2 class="sheet__title">撤回这段对话的匹配同意？</h2>' +
        '<p class="sheet__text">撤回后，这段对话会<strong>只停止更新</strong>：</p>' +
        '<ul class="sheet__text" style="padding-left:18px;list-style:disc"><li>不再抽取、不再更新画像与会话动态；</li><li>排序和存在感停在撤回前，动态冻结；</li><li>已经生成的画像证据保留，不删除、不回溯；</li><li>普通聊天照常，之后你也可以重新同意（只处理此后的新消息）。</li></ul>' +
        '<div class="sheet__note sheet__note--mist">对方会看到同意状态变成「已撤回」，但你们仍然可以继续聊天。' + (conv.friend.status === 'friends' ? '（好友关系不受影响，这段对话仍会置顶保留。）' : '') + '</div>' +
        '<div class="sheet__actions"><button class="btn" data-action="do-revoke" data-conv="' + esc(conv.id) + '">' + icon('clock') + '撤回同意</button>' +
        '<button class="btn btn--ghost" data-action="open-sheet" data-sheet="consent" data-conv="' + esc(conv.id) + '">先不撤回</button></div>' +
        sheetClose('收起'));
    }

    if (sh.type === 'friend') {
      const conv = s.conversations[sh.convId];
      if (!conv) return '';
      const peerId = S.otherUser(conv, me);
      const peer = S.userOf(peerId);
      const fState = S.friendStateFor(conv, me);
      if (fState === 'friends') {
        return sheetWrap('你们已经是好友',
          '<h2 class="sheet__title">你们已经是好友</h2>' +
          '<p class="sheet__text">这段对话会一直保留、置顶，不参与淡化；你们也不会再出现在彼此的推荐里。</p>' +
          '<div class="sheet__note sheet__note--sage">好友确认和「用于匹配」的同意是两件事，互不影响。</div>' +
          '<div class="sheet__actions"><button class="btn btn--ghost" data-action="goto" data-href="#/contacts">去通讯录看看</button></div>' + sheetClose('收起'));
      }
      if (fState === 'pending_in') {
        return sheetWrap('好友邀请',
          '<h2 class="sheet__title">' + esc(peer.display_name) + ' 想和你成为好友</h2>' +
          '<p class="sheet__text">成为好友后，这段对话会一直保留、不再被淡化，你们也会退出彼此的推荐。加好友需要双方确认，和「用于匹配」是两件事。</p>' +
          '<div class="sheet__note">你确认后，对方也会看到你们成为好友；本原型不支持解除好友，也不支持隐藏或结束好友会话。</div>' +
          '<div class="sheet__actions"><button class="btn btn--sage" data-action="friend-accept" data-conv="' + esc(conv.id) + '">' + icon('check') + '好呀，成为好友</button>' +
          '<button class="btn btn--ghost" data-action="friend-decline" data-conv="' + esc(conv.id) + '">先不了</button></div>' + sheetClose('收起'));
      }
      if (fState === 'pending_out') {
        return sheetWrap('好友邀请已发出',
          '<h2 class="sheet__title">好友邀请已发出</h2>' +
          '<p class="sheet__text">等 ' + esc(peer.display_name) + ' 确认后，你们就会成为好友：这段对话会一直保留、置顶、不再被淡化，也会退出彼此的推荐。</p>' +
          (peer.is_demo ? '<div class="sheet__note">演示提示：切到 ' + esc(peer.display_name) + ' 的视角，可以确认或婉拒这次邀请。</div>' : '') +
          '<div class="sheet__actions">' + peerDemoSwitch(conv.id, peerId) + '<button class="btn btn--ghost" data-action="friend-cancel" data-conv="' + esc(conv.id) + '">收回邀请</button></div>' + sheetClose('收起'));
      }
      return sheetWrap('加好友',
        '<h2 class="sheet__title">加好友需要双方确认</h2>' +
        '<p class="sheet__text">发出邀请后，要等 ' + esc(peer.display_name) + ' 也确认，你们才会成为好友。成为好友后：这段对话会一直保留、置顶，不再被淡化；你们也会从彼此的推荐里退出。</p>' +
        '<div class="sheet__note">加好友和「这段对话用于匹配」是两件事：同意用于匹配不会自动加好友，加了好友也不影响你对匹配同意的选择。</div>' +
        '<div class="sheet__actions"><button class="btn" data-action="do-friend-request" data-conv="' + esc(conv.id) + '">' + icon('plus') + '发出好友邀请</button>' +
        '<button class="btn btn--ghost" data-action="close-sheet">再想想</button></div>');
    }

    if (sh.type === 'more') {
      const conv = s.conversations[sh.convId];
      if (!conv) return '';
      const peerId = S.otherUser(conv, me);
      const isFriend = conv.friend.status === 'friends';
      const blockedByMe = S.isBlockedBy(s, me, peerId);
      let inner = '';
      if (!isFriend) {
        inner += '<button class="btn btn--ghost" data-action="open-sheet" data-sheet="confirm-hide" data-conv="' + esc(conv.id) + '">' + icon('eyeOff') + '隐藏这段对话</button>' +
          '<button class="btn btn--ghost" data-action="open-sheet" data-sheet="confirm-end" data-conv="' + esc(conv.id) + '">' + icon('archive') + '结束这段对话</button>' +
          '<div class="sheet__text tiny muted">隐藏和结束只是你自己的选择：只会从你的列表移入「历史恢复」，不会通知对方，也不会自动回来，只有你可以恢复。</div>';
      } else {
        inner += '<div class="sheet__note sheet__note--sage">好友会话会一直保留在列表里，不会被隐藏或淡化。</div>';
      }
      inner += '<div style="height:10px"></div>';
      if (blockedByMe) inner += '<div class="sheet__note sheet__note--amber">你已屏蔽对方：对方不会收到通知，你们不会再出现在彼此的推荐里，匹配底线也已排除这段关系；会话与消息保留。48 小时演示内不提供解除屏蔽。</div>';
      else inner += '<button class="btn btn--danger" data-action="open-sheet" data-sheet="confirm-block" data-target="' + esc(peerId) + '" data-conv="' + esc(conv.id) + '" data-from="chat">' + icon('ban') + '屏蔽对方</button>';
      inner += '<button class="btn btn--ghost" data-action="open-sheet" data-sheet="report" data-target="' + esc(peerId) + '" data-conv="' + esc(conv.id) + '" data-from="chat">' + icon('flag') + '举报对方</button>' +
        '<div class="sheet__text tiny muted">屏蔽立即生效、对方不会收到通知；举报会按安全规则处理。两者都不会向对方暴露。</div>';
      return sheetWrap('更多操作',
        '<h2 class="sheet__title">更多操作</h2>' +
        '<p class="sheet__text">这些操作只影响你自己能看到的列表和推荐，或者按安全规则记录。普通聊天不会因为撤回同意而被停止。</p>' +
        '<div class="sheet__actions">' + inner + '</div>' + sheetClose('收起'));
    }

    if (sh.type === 'confirm-hide' || sh.type === 'confirm-end') {
      const conv = s.conversations[sh.convId];
      if (!conv) return '';
      const hide = sh.type === 'confirm-hide';
      return sheetWrap(hide ? '隐藏这段对话？' : '结束这段对话？',
        '<h2 class="sheet__title">' + (hide ? '隐藏这段对话？' : '结束这段对话？') + '</h2>' +
        '<p class="sheet__text">' + (hide
          ? '它会从你的会话列表移到「历史恢复」。系统不会自动把它放回来，也不会再把你推荐给 TA；想聊的时候，只有你可以从历史恢复。'
          : '它会从你的会话列表移到「历史恢复」，对方那边的列表不会受影响。只有你可以从历史恢复它；系统不会主动把对方再推荐给你。') + '</p>' +
        '<div class="sheet__note">隐藏和结束只是你自己的选择，不等于屏蔽或举报；这段时间你可以随时从历史恢复。' + (conv.friend.status === 'friends' ? '（好友会话不支持隐藏/结束。）' : '') + '</div>' +
        '<div class="sheet__actions"><button class="btn" data-action="' + (hide ? 'do-hide' : 'do-end') + '" data-conv="' + esc(conv.id) + '">' + (hide ? '隐藏这段对话' : '结束这段对话') + '</button>' +
        '<button class="btn btn--ghost" data-action="close-sheet">先不了</button></div>' + sheetClose('收起'));
    }

    if (sh.type === 'confirm-block') {
      const targetId = sh.targetId || sh.target;
      const t = S.userOf(targetId);
      const from = sh.from || 'chat';
      return sheetWrap('屏蔽对方',
        '<h2 class="sheet__title">屏蔽 ' + esc(t.display_name) + '？</h2>' +
        '<p class="sheet__text">屏蔽会立即生效：你们不会再出现在彼此的推荐里，匹配底线也会排除这段关系。对方不会收到通知；会话和消息都会保留，普通聊天照常。</p>' +
        '<div class="sheet__note sheet__note--amber">屏蔽不删除任何已有记录，也不改变匹配同意与好友关系；48 小时演示内不提供解除屏蔽。</div>' +
        '<div class="sheet__actions"><button class="btn" data-action="do-block" data-target="' + esc(targetId) + '" data-from="' + esc(from) + '"' + (sh.convId ? ' data-conv="' + esc(sh.convId) + '"' : '') + '>' + icon('ban') + '屏蔽对方</button>' +
        '<button class="btn btn--ghost" data-action="close-sheet">先不了</button></div>' + sheetClose('收起'));
    }

    if (sh.type === 'report') {
      const targetId = sh.targetId || sh.target;
      const t = S.userOf(targetId);
      const reasons = sh.reasons || [];
      const reasonsHtml = reportsReasonList().map(function (r) {
        const on = reasons.indexOf(r) !== -1;
        return '<button class="choice' + (on ? ' choice--on' : '') + '" role="checkbox" aria-checked="' + (on ? 'true' : 'false') + '" data-action="toggle-report-reason" data-reason="' + esc(r) + '">' +
          '<span class="choice__mark">' + icon('check') + '</span><span>' + esc(r) + '</span></button>';
      }).join('');
      return sheetWrap('举报',
        '<h2 class="sheet__title">举报 ' + esc(t.display_name) + '</h2>' +
        '<p class="sheet__text">你愿意说多少都可以。对方不会收到通知。举报会按安全规则处理，并让这个人不再进入你的推荐与匹配（底线规则）。</p>' +
        '<span class="field-label">最接近的原因是（可多选）</span>' + reasonsHtml +
        '<label class="field-label" for="report-note">想补充的话（可不填）</label>' +
        '<textarea id="report-note" class="field" maxlength="300" placeholder="发生了什么，或者你希望我们了解什么…" data-field="report-note">' + esc(sh.note || '') + '</textarea>' +
        '<button class="choice mt-12' + (sh.alsoBlock ? ' choice--on' : '') + '" role="checkbox" aria-checked="' + (sh.alsoBlock ? 'true' : 'false') + '" data-action="toggle-report-block"><span class="choice__mark">' + icon('check') + '</span><span>同时屏蔽对方（可选）</span></button>' +
        '<div class="sheet__note">举报和屏蔽记录只保存在本地演示数据里，不会发送到任何服务器；对方不会收到通知。</div>' +
        '<div class="sheet__actions"><button class="btn" data-action="submit-report" data-target="' + esc(targetId) + '" data-from="' + esc(sh.from || 'chat') + '"' + (sh.convId ? ' data-conv="' + esc(sh.convId) + '"' : '') + (reasons.length ? '' : ' disabled') + '>提交反馈</button>' +
        '<button class="btn btn--ghost" data-action="close-sheet">先不了</button></div>' + sheetClose('收起'));
    }

    return '';
  }

  /* ---------------- dispatcher ---------------- */

  function renderView(route, s, ui) {
    switch (route.name) {
      case 'login': return loginView(s);
      case 'onboarding': return onboardingView(s);
      case 'profile': return profileView(s);
      case 'recommendations': return recommendationsView(s);
      case 'rec': return recommendationDetailView(s, route.peerId);
      case 'chats': return chatsView(s);
      case 'chat': return chatView(s, route.convId, ui);
      case 'contacts': return contactsView(s);
      case 'me': return meView(s);
      case 'history': return historyView(s);
      case 'admin': return adminView(s, ui);
      default: return loginView(s);
    }
  }

  NS.views = {
    renderView: renderView,
    renderSheet: renderSheet,
    icon: icon,
    esc: esc,
    REPORT_REASONS: reportsReasonList
  };
})();
