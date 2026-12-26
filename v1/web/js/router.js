/* pi-love v1 hash router — pure functions, no DOM dependency (testable in Node). */
(function (root) {
  'use strict';

  var NAMES = ['login', 'onboarding', 'recommendations', 'rec', 'chats', 'chat', 'contacts', 'history', 'me', 'admin'];
  var TABS = ['recommendations', 'chats', 'contacts', 'me'];
  var TITLES = {
    login: '登录',
    onboarding: '问卷',
    recommendations: '推荐',
    rec: '推荐详情',
    chats: '会话',
    chat: '聊天',
    contacts: '通讯录',
    history: '历史恢复',
    me: '我的',
    admin: '管理端',
    unknown: '页面'
  };

  function decodePart(part) {
    try {
      return decodeURIComponent(String(part));
    } catch (e) {
      return String(part);
    }
  }

  function parseHash(hash) {
    var raw = String(hash === undefined || hash === null ? '' : hash);
    if (raw.charAt(0) === '#') raw = raw.slice(1);
    var q = raw.indexOf('?');
    if (q !== -1) raw = raw.slice(0, q);
    if (raw === '' || raw === '/') return { name: 'root' };
    raw = raw.replace(/^\/+/, '').replace(/\/+$/, '');
    if (!raw) return { name: 'root' };
    var parts = raw.split('/').map(decodePart);
    if (parts[0] === 'rec') {
      return parts[1] ? { name: 'rec', candidateId: parts[1] } : { name: 'unknown' };
    }
    if (parts[0] === 'chat') {
      return parts[1] ? { name: 'chat', conversationId: parts[1] } : { name: 'unknown' };
    }
    if (parts.length === 1 && NAMES.indexOf(parts[0]) !== -1) return { name: parts[0] };
    return { name: 'unknown' };
  }

  function hashFor(name, params) {
    params = params || {};
    if (name === 'rec') return '#/rec/' + encodeURIComponent(String(params.candidateId || ''));
    if (name === 'chat') return '#/chat/' + encodeURIComponent(String(params.conversationId || ''));
    if (NAMES.indexOf(name) !== -1) return '#/' + name;
    return '#/login';
  }

  function defaultRoute(me) {
    if (!me) return 'login';
    return (me.onboarding && me.onboarding.completed) ? 'recommendations' : 'onboarding';
  }

  /* Returns null when the route may be rendered as-is, or a route object to redirect to. */
  function guard(route, me) {
    var name = route && route.name;
    if (!me) return name === 'login' ? null : { name: 'login' };
    var completed = !!(me.onboarding && me.onboarding.completed);
    if (name === 'login') return { name: completed ? 'recommendations' : 'onboarding' };
    if (name === 'root' || name === 'unknown' || !name) return { name: defaultRoute(me) };
    if (name === 'admin') return null; /* non-admin sees the no-permission page; admin app checks the flag */
    if (!completed) return null; /* incomplete users may browse; recommendations shows an onboarding guide */
    if (name === 'onboarding') return { name: 'recommendations' };
    return null;
  }

  function routeTitle(name) { return TITLES[name] || TITLES.unknown; }
  function isTabRoute(name) { return TABS.indexOf(name) !== -1; }

  function pad2(n) { return (n < 10 ? '0' : '') + n; }

  /* Add calendar days to YYYY-MM-DD without local-timezone surprises. */
  function addDays(dateStr, days) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dateStr || ''));
    if (!m) return null;
    var y = Number(m[1]), mo = Number(m[2]), d = Number(m[3]);
    var dt = new Date(Date.UTC(y, mo - 1, d));
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return null;
    dt.setUTCDate(dt.getUTCDate() + (Number(days) || 0));
    return dt.getUTCFullYear() + '-' + pad2(dt.getUTCMonth() + 1) + '-' + pad2(dt.getUTCDate());
  }

  root.PILoveRouter = {
    NAMES: NAMES,
    TABS: TABS,
    parseHash: parseHash,
    hashFor: hashFor,
    guard: guard,
    defaultRoute: defaultRoute,
    routeTitle: routeTitle,
    isTabRoute: isTabRoute,
    addDays: addDays
  };
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : this));
