/* pi-love v1 web — Node self-test (no dependencies, mock fetch, pure views/router checks).
 * Run: node v1/web/qa/selftest.js
 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const FILES = {
  index: 'index.html',
  css: 'css/app.css',
  api: 'js/api.js',
  router: 'js/router.js',
  views: 'js/views.js',
  app: 'js/app.js'
};
const src = {};
Object.keys(FILES).forEach((k) => { src[k] = fs.readFileSync(path.join(ROOT, FILES[k]), 'utf8'); });

let passed = 0;
let failed = 0;
const failures = [];
function check(cond, message) {
  if (cond) { passed++; return; }
  failed++;
  failures.push(message);
}
function section(title) { console.log('\n[' + title + ']'); }

/* ================================================================
 * 1. API client (mock fetch)
 * ================================================================ */
async function testApi() {
  section('1. api.js — paths, methods, bodies, credentials, errors');
  const calls = [];
  let responder = async () => ({ ok: true, status: 200, text: async () => '{}' });
  const sb = { console };
  sb.window = sb;
  sb.fetch = async (url, init) => { calls.push({ url: String(url), init: init || {} }); return responder(url, init); };
  vm.createContext(sb);
  vm.runInContext(src.api, sb, { filename: 'js/api.js' });
  const api = sb.PILoveAPI.api;
  const ApiError = sb.PILoveAPI.ApiError;

  function lastCall() { return calls[calls.length - 1]; }
  function expect(method, path, body, label) {
    const c = lastCall();
    const h = c ? (c.init.headers || {}) : {};
    const bodyOk = body === undefined ? (c && c.init.body === undefined) : (c && c.init.headers['Content-Type'] === 'application/json' && c.init.body === JSON.stringify(body));
    check(!!c && c.init.method === method && c.url === path && c.init.credentials === 'same-origin' && bodyOk && !h.Authorization && h.Accept === 'application/json',
      label + ' → ' + method + ' ' + path + (body ? ' with JSON body' : ''));
    return c;
  }
  async function run(label, fn, method, url, body) {
    calls.length = 0;
    await fn();
    expect(method, url, body, label);
  }

  await run('demo users', () => api.getDemoUsers(), 'GET', '/api/demo/users');
  await run('login', () => api.login('lin@example.com', 'secret1'), 'POST', '/api/auth/login', { email: 'lin@example.com', password: 'secret1' });
  await run('register', () => api.register({ display_name: '新朋友', email: 'new@example.com', password: 'secret2' }), 'POST', '/api/auth/register', { display_name: '新朋友', email: 'new@example.com', password: 'secret2' });
  await run('demo login', () => api.demoLogin('lin'), 'POST', '/api/auth/demo', { user_id: 'lin' });
  await run('logout', () => api.logout(), 'POST', '/api/auth/logout');
  await run('me', () => api.getMe(), 'GET', '/api/me');
  await run('set expectation', () => api.setExpectation('friend_only'), 'PUT', '/api/me/relationship-expectation', { mode: 'friend_only' });
  await run('get matching preference', () => api.getMatchingPreference(), 'GET', '/api/me/matching-preference');
  await run('set matching preference', () => api.setMatchingPreference(0.35), 'PUT', '/api/me/matching-preference', { stated_similarity: 0.35 });
  await run('blocks', () => api.getBlocks(), 'GET', '/api/me/blocks');
  await run('questions', () => api.getQuestions(), 'GET', '/api/questions');
  await run('submit questions', () => api.submitAnswers({ Q01: 7, Q03: 0.8, Q06: ['interests.music'], Q11: '你好' }), 'POST', '/api/questions/answers', { answers: { Q01: 7, Q03: 0.8, Q06: ['interests.music'], Q11: '你好' } });
  await run('recommendations', () => api.getRecommendations(), 'GET', '/api/recommendations');
  await run('recommendation detail', () => api.getRecommendation('gu'), 'GET', '/api/recommendations/gu');
  await run('encoded candidate id', () => api.getRecommendation('a/b c'), 'GET', '/api/recommendations/a%2Fb%20c');
  await run('create conversation', () => api.createConversation('gu'), 'POST', '/api/conversations', { target_user_id: 'gu' });
  await run('conversations active', () => api.getConversations('active'), 'GET', '/api/conversations?scope=active');
  await run('conversations history', () => api.getConversations('history'), 'GET', '/api/conversations?scope=history');
  await run('conversations default', () => api.getConversations(), 'GET', '/api/conversations?scope=active');
  await run('conversation card', () => api.getConversation('c_lin_zhou'), 'GET', '/api/conversations/c_lin_zhou');
  await run('messages after_seq', () => api.getMessages('c_lin_zhou', 12, 200), 'GET', '/api/conversations/c_lin_zhou/messages?after_seq=12&limit=200');
  await run('messages defaults', () => api.getMessages('c_lin_zhou'), 'GET', '/api/conversations/c_lin_zhou/messages?after_seq=0&limit=200');
  await run('send message plain', () => api.sendMessage('c_lin_zhou', '嗨'), 'POST', '/api/conversations/c_lin_zhou/messages', { body: '嗨' });
  await run('send message with client id', () => api.sendMessage('c_lin_zhou', '嗨', 'c_1'), 'POST', '/api/conversations/c_lin_zhou/messages', { body: '嗨', client_message_id: 'c_1' });
  await run('grant consent', () => api.grantConsent('c_lin_zhou'), 'PUT', '/api/conversations/c_lin_zhou/match-consent');
  await run('revoke consent', () => api.revokeConsent('c_lin_zhou'), 'DELETE', '/api/conversations/c_lin_zhou/match-consent');
  await run('topics', () => api.getTopics('c_lin_zhou'), 'GET', '/api/conversations/c_lin_zhou/topics');
  await run('friend request', () => api.requestFriend('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/friend-request');
  await run('friend cancel', () => api.cancelFriendRequest('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/friend-request/cancel');
  await run('friend accept', () => api.acceptFriendRequest('fr_9'), 'POST', '/api/friend-requests/fr_9/accept');
  await run('friend decline', () => api.declineFriendRequest('fr_9'), 'POST', '/api/friend-requests/fr_9/decline');
  await run('hide', () => api.hideConversation('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/hide');
  await run('restore', () => api.restoreConversation('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/restore');
  await run('end', () => api.endConversation('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/end');
  await run('contacts', () => api.getContacts(), 'GET', '/api/contacts');
  await run('block', () => api.blockUser('gu'), 'POST', '/api/blocks', { target_user_id: 'gu' });
  await run('report', () => api.reportUser({ target_user_id: 'gu', conversation_id: 'c_lin_gu', reason_code: 'spam', reason_text: '  广告  ' }), 'POST', '/api/reports', { target_user_id: 'gu', conversation_id: 'c_lin_gu', reason_code: 'spam', reason_text: '  广告  ' });
  await run('admin state', () => api.getAdminState(), 'GET', '/api/admin/state');
  await run('admin time travel', () => api.adminTimeTravel('2026-12-27'), 'POST', '/api/admin/time-travel', { date: '2026-12-27' });
  await run('admin settlement with day', () => api.adminSettle('2026-12-27'), 'POST', '/api/admin/settlement', { day: '2026-12-27' });
  await run('admin settlement default day', () => api.adminSettle(), 'POST', '/api/admin/settlement', {});
  await run('admin jobs', () => api.adminJobs(), 'GET', '/api/admin/jobs');
  await run('admin reset', () => api.adminReset(), 'POST', '/api/admin/reset');
  check(api.avatarUrl('lin') === '/api/avatars/lin' && api.avatarUrl('a/b') === '/api/avatars/a%2Fb', 'avatarUrl builds same-origin encoded avatar path');

  /* every call used credentials + no bearer token; GET calls carried no body */
  calls.length = 0;
  await api.getRecommendations();
  check(calls.length === 1 && lastCall().init.credentials === 'same-origin' && lastCall().init.body === undefined, 'GET requests stay credentialled and body-less');

  /* error normalization */
  responder = async () => ({ ok: false, status: 409, text: async () => JSON.stringify({ error: { code: 'invalid_state_transition', message: '好友会话不能隐藏或结束。' } }) });
  let caught = null;
  try { await api.hideConversation('c_friend'); } catch (e) { caught = e; }
  check(caught instanceof ApiError && caught.status === 409 && caught.code === 'invalid_state_transition' && caught.message === '好友会话不能隐藏或结束。', '409 error keeps server code + message as ApiError');

  responder = async () => ({ ok: false, status: 500, text: async () => '' });
  caught = null;
  try { await api.getMe(); } catch (e) { caught = e; }
  check(caught && caught.status === 500 && caught.code === 'http_500' && /服务暂时不可用/.test(caught.message), 'non-JSON 500 falls back to a friendly message');

  responder = async () => ({ ok: true, status: 200, text: async () => '' });
  const empty = await api.logout();
  check(JSON.stringify(empty) === '{}', 'empty 200 body becomes an empty object');

  responder = async () => { throw new TypeError('fetch failed'); };
  caught = null;
  try { await api.getMe(); } catch (e) { caught = e; }
  check(caught && caught.code === 'network_error' && caught.status === 0 && /网络/.test(caught.message), 'fetch rejection becomes a network_error');

  responder = async () => ({ ok: false, status: 403, text: async () => JSON.stringify({ error: { code: 'demo_login_not_allowed', message: '该账号不能一键登录。' } }) });
  caught = null;
  try { await api.demoLogin('registered'); } catch (e) { caught = e; }
  check(caught && caught.status === 403 && caught.code === 'demo_login_not_allowed', '403 server error preserves code');
  calls.length = 0;
  return { api, ApiError };
}

/* ================================================================
 * 2. router
 * ================================================================ */
function loadBrowserLibs() {
  const sb = { console };
  sb.window = sb;
  vm.createContext(sb);
  vm.runInContext(src.router, sb, { filename: 'js/router.js' });
  vm.runInContext(src.views, sb, { filename: 'js/views.js' });
  return { sb, R: sb.PILoveRouter, V: sb.PILoveViews };
}

function testRouter(R) {
  section('2. router.js — hash parsing, guards, date arithmetic');
  check(R.parseHash('') .name === 'root' && R.parseHash('#/').name === 'root', 'empty hash and #/ are root');
  check(R.parseHash('#/login').name === 'login' && R.parseHash('#/me').name === 'me', 'simple routes parse');
  check(R.parseHash('#/chat/c_lin_zhou').name === 'chat' && R.parseHash('#/chat/c_lin_zhou').conversationId === 'c_lin_zhou', 'chat route extracts conversationId');
  check(R.parseHash('#/chat/c%20x?tab=1').conversationId === 'c x', 'chat route decodes id and ignores query');
  check(R.parseHash('#/rec/gu').name === 'rec' && R.parseHash('#/rec/gu').candidateId === 'gu', 'rec route extracts candidateId');
  check(R.parseHash('#/rec').name === 'unknown' && R.parseHash('#/chat').name === 'unknown', 'detail route without id is unknown');
  check(R.parseHash('#/nope').name === 'unknown' && R.parseHash('#/a/b/c').name === 'unknown', 'unknown routes are flagged');
  check(R.hashFor('chat', { conversationId: 'c 1' }) === '#/chat/c%201' && R.hashFor('rec', { candidateId: 'gu' }) === '#/rec/gu', 'hashFor encodes ids');
  check(R.hashFor('recommendations') === '#/recommendations' && R.hashFor('nope') === '#/login', 'hashFor named routes and fallback');
  const incomplete = { onboarding: { completed: false } };
  const complete = { onboarding: { completed: true } };
  check(R.guard({ name: 'login' }, null) === null && R.guard({ name: 'chats' }, null).name === 'login' && R.guard({ name: 'admin' }, null).name === 'login', 'logged-out: login allowed, others redirect to login');
  check(R.guard({ name: 'login' }, incomplete).name === 'onboarding' && R.guard({ name: 'onboarding' }, incomplete) === null, 'incomplete user: login → onboarding, onboarding allowed');
  check(R.guard({ name: 'recommendations' }, incomplete) === null && R.guard({ name: 'me' }, incomplete) === null && R.guard({ name: 'chats' }, incomplete) === null && R.guard({ name: 'history' }, incomplete) === null, 'incomplete user: browsing pages is allowed (recommendations shows a guide)');
  check(R.guard({ name: 'root' }, incomplete).name === 'onboarding', 'incomplete root goes onboarding');
  check(R.guard({ name: 'login' }, complete).name === 'recommendations' && R.guard({ name: 'onboarding' }, complete).name === 'recommendations', 'complete user: login/onboarding → recommendations');
  check(R.guard({ name: 'root' }, complete).name === 'recommendations' && R.guard({ name: 'unknown' }, complete).name === 'recommendations', 'complete root/unknown → recommendations');
  check(R.guard({ name: 'chats' }, complete) === null && R.guard({ name: 'admin' }, complete) === null, 'complete user reaches chats and admin (admin page checks the flag)');
  check(R.addDays('2026-12-26', 1) === '2026-12-27' && R.addDays('2026-12-31', 1) === '2027-01-01', 'addDays handles month/year rollover');
  check(R.addDays('2024-02-28', 1) === '2024-02-29' && R.addDays('2025-02-28', 1) === '2025-03-01', 'addDays handles leap years');
  check(R.addDays('2026-13-01', 1) === null && R.addDays('bad', 1) === null && R.addDays('2026-12-26', 0) === '2026-12-26', 'addDays rejects bad dates and supports 0');
  check(R.routeTitle('chat') === '聊天' && R.isTabRoute('chats') && !R.isTabRoute('history') && R.isTabRoute('me'), 'route metadata');
}

/* ================================================================
 * 3. views fixtures + tests
 * ================================================================ */
const DEMO = [
  { id: 'lin', display_name: '林夏', avatar_url: '/api/avatars/lin', tagline: '主演示账号' },
  { id: 'zhou', display_name: '周屿', avatar_url: '/api/avatars/zhou', tagline: '高活跃会话' },
  { id: 'gu', display_name: '顾青柠', avatar_url: '/api/avatars/gu', tagline: '推荐候选' }
];
const ME = {
  user: { id: 'lin', display_name: '林夏', avatar_url: '/api/avatars/lin', is_admin: true },
  onboarding: { completed: true, answered_count: 11, total: 11 },
  profile_summary: { public_tags: ['音乐', '阅读'], public_line: '喜欢音乐和阅读，也愿意认真倾听。' },
  relationship_expectation: 'open',
  matching_preference: { stated_similarity: 0.5, updated_at: null },
  logical_date: '2026-12-26'
};
const QUESTIONS = [
  { id: 'Q01', kind: 'likert', prompt: '你更喜欢怎样的节奏？', helper: '按第一感觉选择', low_label: '慢一点', high_label: '快一点', options: [], min_select: null, max_select: null, scorable: true },
  { id: 'Q03', kind: 'slider', prompt: '你更想要哪种状态？', helper: '', low_label: '安全与稳定', high_label: '自由与空间', options: [], min_select: null, max_select: null, scorable: true },
  { id: 'Q06', kind: 'multi_select', prompt: '最近让你开心的事？', helper: '', low_label: null, high_label: null, options: [{ id: 'interests.music', label: '音乐' }, { id: 'interests.reading', label: '阅读' }, { id: 'interests.outdoors', label: '户外' }], min_select: 1, max_select: 2, scorable: true },
  { id: 'Q07', kind: 'multi_select_selected_only', prompt: '想先聊聊什么？', helper: '', low_label: null, high_label: null, options: [{ id: 'topic.read', label: '阅读' }, { id: 'topic.code', label: '编程' }], min_select: 1, max_select: 3, scorable: true },
  { id: 'Q11', kind: 'open_text', prompt: '还有什么想说的？', helper: '', low_label: null, high_label: null, options: [], min_select: null, max_select: null, scorable: false }
];
function card(over) {
  return Object.assign({
    conversation_id: 'c_lin_zhou',
    peer: { id: 'zhou', display_name: '周屿', avatar_url: '/api/avatars/zhou' },
    state: 'active',
    pinned: false,
    is_friend: false,
    friend_state: 'none',
    friend_request_id: null,
    consent: { conversation_id: 'c_lin_zhou', my_status: 'granted', peer_status: 'granted', effective: true, effective_since: '2026-12-18T10:00:00', frozen: false },
    dynamics: { presence: 0.72, opacity: 0.65, state: 'active', computed_for_date: '2026-12-26' },
    last_message: { id: 'm_1', seq: 2, body: '明天见。', created_at: '2026-12-25T20:00:00', sender_id: 'zhou' }
  }, over || {});
}
function baseState(over) {
  const s = {
    me: ME,
    route: { name: 'recommendations' },
    login: { demoUsers: DEMO, demoLoading: false, demoLoaded: true, demoUsersError: null, tab: 'login', error: null, busy: false, logicalDate: '2026-12-26' },
    onboarding: { data: null, answers: {}, skipped: {}, error: null, busy: false },
    recs: { data: null, error: null },
    recDetail: { data: null, error: null },
    chatList: { data: null, error: null },
    chat: { card: null, messages: [], topics: [] },
    contacts: { data: null, error: null },
    history: { data: null, error: null },
    meBlocks: { data: [], error: null },
    admin: { data: null, error: null, busy: false },
    ui: { modal: null, routeError: null, chatDraft: '' }
  };
  return Object.assign(s, over || {});
}
function stateWith(over) { return baseState(over); }

const EN_BAD = /\b(score|confidence|order_key|rank_key|match_score|a7|l7|percent)\b/i;
const ZH_BAD = /分数|百分比|置信度|原始答案|答案/;
function noForbidden(html, label) {
  check(!EN_BAD.test(html), label + ': no internal numeric-field keywords');
  check(!ZH_BAD.test(html), label + ': no score/percent/raw-answer wording');
}
function escapeTest(V) {
  section('3. views — escaping, avatars, shared helpers');
  const evil = '<img src=x onerror="alert(1)">';
  const e = V.esc(evil);
  check(!e.includes('<img') && e.includes('&lt;img') && e.includes('&quot;') && V.esc('a & b') === 'a &amp; b', 'esc() escapes markup, quotes and ampersands');
  check(V.safeAvatarUrl('/api/avatars/lin') === '/api/avatars/lin' && V.safeAvatarUrl('javascript:alert(1)') === '' && V.safeAvatarUrl('//evil/x') === '' && V.safeAvatarUrl('') === '', 'safeAvatarUrl only accepts same-origin /paths');
  const av = V.avatar({ id: 'su', display_name: evil, avatar_url: '//evil/x' }, 'md');
  check(av.includes('avatar') && av.includes('tone-') && !av.includes('<img') && !av.includes('onerror') && av.includes('&lt;') && !av.includes('src='), 'avatar falls back to escaped initial when URL is unsafe');
  const av2 = V.avatar({ id: 'su', display_name: '苏小满', avatar_url: '/api/avatars/su' }, 'sm');
  check(av2.includes('src="/api/avatars/su"') && av2.includes('data-avatar-img="1"') && av2.includes('>苏<'), 'avatar renders a same-origin image and initial');
  check(V.fmtTime('2026-12-26T09:05:00', '2026-12-26') === '09:05' && V.fmtTime('2026-12-25T20:00:00', '2026-12-26') === '12-25 20:00', 'fmtTime shows HH:MM for today and MM-DD HH:MM otherwise');
  check(V.fmtTime('bad-value', '2026-12-26') === 'bad-value', 'fmtTime escapes unparseable values safely');
  check(V.sliderHint(0.1, QUESTIONS[1]).includes('安全与稳定') && V.sliderHint(0.9, QUESTIONS[1]).includes('自由与空间') && V.sliderHint(0.5, QUESTIONS[1]).includes('之间') && !/\d/.test(V.sliderHint(0.9, QUESTIONS[1])), 'sliderHint uses end labels only, no numeric readout');
  check(V.prefHint(0.1).includes('更想相近') && V.prefHint(0.9).includes('更想互补') && V.prefHint(0.5).includes('之间') && !/\d/.test(V.prefHint(0.9)), 'prefHint uses text labels only');
  check(V.cardOpacity(card({ is_friend: true, friend_state: 'friends', dynamics: { opacity: 0.2 } })) === 1, 'friend card opacity is always 1');
  check(V.cardOpacity(card({ dynamics: { opacity: 0.45 } })) === 0.45 && V.cardOpacity(card({ dynamics: { opacity: 0.01 } })) === 0.2 && V.cardOpacity(card({ dynamics: { opacity: 2 } })) === 1, 'cardOpacity clamps to the floor and ceiling');
  check(V.cardOpacity(card({ dynamics: null })) === 1 && V.cardOpacity(null) === 1, 'missing dynamics defaults to full card');
  const frozenTags = V.cardTags(card({ consent: { my_status: 'granted', peer_status: 'revoked', effective: false, frozen: true } }));
  check(frozenTags.some((t) => /已撤回/.test(t.text)) && V.cardTags(card({ is_friend: true, friend_state: 'friends' })).some((t) => /好友/.test(t.text)), 'cardTags labels friend and frozen states');
  check(V.cardSubcopy(card({ is_friend: true, friend_state: 'friends' })).includes('不淡化') && V.cardSubcopy(card({ consent: { my_status: 'granted', peer_status: 'revoked', effective: false, frozen: true } })).includes('聊天照常'), 'cardSubcopy describes friend/frozen card semantics');
  check(V.cardSubcopy(card({ dynamics: { presence: 0.3, opacity: 0.44, state: 'active' }, consent: { effective: true, frozen: false } })).includes('亮一点'), 'low-presence card subcopy stays gentle');
  check(V.stateText('hidden') === '已隐藏' && V.stateText('ended') === '已结束' && V.stateText('active') === '进行中', 'stateText maps visibility');
}

function testLogin(V) {
  section('4. login template');
  const s = stateWith();
  const html = V.login(s);
  check(html.includes('data-action="demo-login"') && html.includes('data-user-id="lin"') && html.includes('data-user-id="zhou"') && html.includes('data-user-id="gu"'), 'demo accounts render one-click login buttons');
  check(html.includes('data-form="login"') && html.includes('type="password"') && html.includes('data-action="set-login-tab" data-tab="register"'), 'password form and register tab exist');
  check(html.includes('逻辑日期：2026-12-26'), 'cached logical date is shown when available');
  const s2 = stateWith({ login: { demoUsers: [], demoLoading: false, demoLoaded: true, demoUsersError: null, tab: 'register', error: '邮箱或密码不对', busy: false, logicalDate: null } });
  const html2 = V.login(s2);
  check(html2.includes('逻辑日期：登录后显示') && html2.includes('data-form="register"') && html2.includes('display_name') && html2.includes('邮箱或密码不对'), 'default date text, register form, and inline error render');
  const s3 = stateWith({ login: { demoUsers: [], demoLoading: false, demoLoaded: false, demoUsersError: '加载失败', tab: 'login', error: null, busy: false, logicalDate: null } });
  check(V.login(s3).includes('data-action="retry-demo-users"') && V.login(s3).includes('加载失败'), 'demo users error offers retry');
  const s4 = stateWith({ login: { demoUsers: [{ id: 'x', display_name: '<b>坏名字</b>', avatar_url: '/api/avatars/x', tagline: '<script>' }], demoLoading: false, demoLoaded: true, demoUsersError: null, tab: 'login', error: null, busy: true, logicalDate: '2026-12-26' } });
  const html4 = V.login(s4);
  check(!html4.includes('<b>坏名字</b>') && !html4.includes('<script>') && html4.includes('disabled'), 'login escapes user fields and disables buttons while busy');
  noForbidden(html + html2, 'login page');
}

function testOnboarding(V) {
  section('5. onboarding template + payload validation');
  const data = { round: 1, total: 5, completed: false, answered_ids: [], questions: QUESTIONS };
  const s = stateWith({ onboarding: { data, answers: {}, skipped: {}, error: null, busy: false } });
  const html = V.onboarding(s);
  check(html.includes('data-action="pick-likert"') && (html.match(/class="likert__btn/g) || []).length === 7, 'likert renders 7 choices');
  check(html.includes('data-input="onboarding-slider"') && html.includes('min="0" max="1" step="0.05"') && html.includes('安全与稳定') && html.includes('自由与空间') && html.includes('不拖动 = 跳过'), 'slider shows both end labels and no numeric readout');
  check(html.includes('data-action="toggle-option"') && html.includes('data-option-id="interests.music"') && html.includes('data-option-id="topic.read"') && html.includes('可选 1–2 项'), 'both multi-select kinds render options and limits');
  check(html.includes('data-input="onboarding-text"') && html.includes('maxlength="1000"') && html.includes('留空 = 跳过'), 'open text renders with skip hint');
  check((html.match(/data-action="toggle-skip"/g) || []).length === 5 && html.includes('提交后不能修改'), 'every question can be skipped and submit is locked after send');
  check(html.includes('data-action="submit-onboarding"') && !html.includes('data-onb-progress>已回答 0 题') === false, 'submit control and progress are rendered');

  const sSel = stateWith({ onboarding: { data, answers: { Q01: 5, Q06: ['interests.music', 'interests.reading'], Q07: ['topic.read'] }, skipped: { Q03: true }, error: null, busy: false } });
  const hSel = V.onboarding(sSel);
  check(hSel.includes('likert__btn is-active') && hSel.includes('aria-pressed="true"') && hSel.includes('已跳过'), 'selected states and skipped state render');
  check(/data-option-id="interests\.outdoors" aria-pressed="false" disabled/.test(hSel), 'unselected options disable at max_select');
  check(hSel.includes('data-slider-hint="Q03">已跳过（不会提交）'), 'skipped slider explains it will not be sent');

  const d2 = { round: 1, total: 1, completed: false, answered_ids: [], questions: [{ id: 'Q07', kind: 'multi_select_selected_only', prompt: '选一个', helper: '', low_label: null, high_label: null, options: [], min_select: 1, max_select: 3, scorable: true }] };
  const hEmptyOpts = V.onboarding(stateWith({ onboarding: { data: d2, answers: {}, skipped: {}, error: null, busy: false } }));
  check(hEmptyOpts.includes('暂时没有可选项'), 'empty option list degrades gracefully');

  const valid = V.buildOnboardingPayload(data, { Q01: 7, Q03: 0, Q06: ['interests.music', 'interests.reading'], Q07: ['topic.read'], Q11: '  想认识新朋友  ' }, {});
  check(valid.ok && valid.answers.Q01 === 7 && valid.answers.Q03 === 0 && valid.answers.Q06.length === 2 && valid.answers.Q07[0] === 'topic.read' && valid.answers.Q11 === '想认识新朋友', 'payload keeps valid values, zero slider, and trimmed text');
  const skipped = V.buildOnboardingPayload(data, { Q01: 7, Q03: 0.8, Q06: ['interests.music'], Q11: 'x' }, { Q01: true, Q11: true });
  check(skipped.ok && !('Q01' in skipped.answers) && !('Q11' in skipped.answers) && skipped.answers.Q03 === 0.8 && skipped.answers.Q06[0] === 'interests.music', 'skipped questions are omitted even when a value lingered');
  const blank = V.buildOnboardingPayload(data, {}, {});
  check(blank.ok && Object.keys(blank.answers).length === 0, 'all-blank answers are a valid all-skipped submission');
  const badLikert = V.buildOnboardingPayload(data, { Q01: 8 }, {});
  check(!badLikert.ok && /1 到 7/.test(badLikert.message), 'likert outside 1–7 is rejected locally');
  const badSlider = V.buildOnboardingPayload(data, { Q03: 1.2 }, {});
  check(!badSlider.ok, 'slider outside 0–1 is rejected locally');
  const tooMany = V.buildOnboardingPayload(data, { Q06: ['interests.music', 'interests.reading', 'interests.outdoors'] }, {});
  check(!tooMany.ok && /1–2/.test(tooMany.message), 'multi-select above max_select is rejected locally');
  const badOption = V.buildOnboardingPayload(data, { Q06: ['bogus'] }, {});
  check(!badOption.ok && /无法识别/.test(badOption.message), 'unknown option id is rejected locally');
  const longText = V.buildOnboardingPayload(data, { Q11: 'x'.repeat(2001) }, {});
  check(!longText.ok, 'open text over 2000 chars is rejected locally');
  check(V.countAnswered(QUESTIONS, { Q01: 5, Q06: ['interests.music'] }, {}) === 2 && V.countAnswered(QUESTIONS, { Q01: 5, Q06: ['interests.music'] }, { Q01: true }) === 1, 'countAnswered respects mentions and skips');
  noForbidden(html + hSel, 'onboarding page');
}

function testRecommendations(V) {
  section('6. recommendations + detail templates');
  const s = stateWith({ recs: { data: { date: '2026-12-26', items: [{ candidate_id: 'gu', display_name: '顾青柠', avatar_url: '/api/avatars/gu', profile_summary: { public_tags: ['阅读', '音乐'], public_line: '喜欢阅读和音乐，享受慢一点的相处。' } }, { candidate_id: 'bai', display_name: '白露', avatar_url: '/api/avatars/bai', profile_summary: { public_tags: [], public_line: '' } }] }, error: null } });
  const html = V.recommendations(s);
  check(html.includes('顾青柠') && html.includes('白露') && html.includes('href="#/rec/gu"') && html.includes('喜欢阅读和音乐'), 'recommendation cards show name, summary, tags and detail link');
  check(!html.includes('<img') || !html.includes('src="//'), 'recommendation cards use same-origin avatars');
  check(!html.includes('href="#/rec/gu" data-score') && !EN_BAD.test(html), 'recommendation list carries no internal fields');
  noForbidden(html, 'recommendations page');
  const emptyS = stateWith({ recs: { data: { date: '2026-12-26', items: [] }, error: null } });
  check(V.recommendations(emptyS).includes('此刻没有新的推荐') && V.recommendations(emptyS).includes('data-action="retry-route"'), 'empty recommendations show a calm empty state with retry');
  const incomplete = stateWith({ me: { user: { id: 'new', display_name: '新用户', is_admin: false }, onboarding: { completed: false, answered_count: 2, total: 11 }, profile_summary: { public_tags: [], public_line: '' }, relationship_expectation: 'open', matching_preference: { stated_similarity: 0.5, updated_at: null }, logical_date: '2026-12-26' } });
  const incHtml = V.recommendations(incomplete);
  check(incHtml.includes('先完成问卷') && incHtml.includes('href="#/onboarding"'), 'incomplete users see an onboarding guide instead of recommendations');
  const sd = stateWith({ recDetail: { data: { candidate_id: 'gu', display_name: '顾青柠', avatar_url: '/api/avatars/gu', profile_summary: { public_tags: ['阅读'], public_line: '喜欢阅读。' }, reasons: [{ type: 'common', label: '可能的共同点', text: '你们都喜欢音乐，可以从这里聊起。' }, { type: 'complement', label: '可能的互补点', text: 'TA 也喜欢烹饪，也许能带来一点新鲜感。' }] }, error: null } });
  const detail = V.recDetail(sd);
  check(detail.includes('可能的共同点') && detail.includes('可能的互补点') && detail.includes('reason--common') && detail.includes('reason--complement'), 'detail shows common + complement labels and styles');
  check(detail.includes('data-action="start-chat" data-target="gu"') && detail.includes('data-action="open-block"') && detail.includes('data-action="open-report"'), 'detail exposes start-chat, block and report controls');
  noForbidden(detail, 'recommendation detail');
  const evilDetail = V.recDetail(stateWith({ recDetail: { data: { candidate_id: 'x', display_name: '<b>X</b>', avatar_url: '', profile_summary: { public_tags: ['<script>'], public_line: '<img onerror>' }, reasons: [{ type: 'common', label: '<i>L</i>', text: '<script>alert(1)</script>' }] }, error: null } }));
  check(!evilDetail.includes('<script>alert') && !evilDetail.includes('<img onerror') && !evilDetail.includes('<i>L</i>'), 'detail escapes candidate fields, tags and reasons');
  const noReasons = V.recDetail(stateWith({ recDetail: { data: { candidate_id: 'gu', display_name: '顾青柠', avatar_url: '', profile_summary: {}, reasons: [] }, error: null } }));
  check(noReasons.includes('现在的了解还不多'), 'empty reasons degrade honestly without inventing evidence');
  const errDetail = V.recDetail(stateWith({ recDetail: { data: null, error: '推荐不存在' } }));
  check(errDetail.includes('推荐不存在') && errDetail.includes('retry-route'), 'detail error state renders retry');
}

function testChats(V) {
  section('7. chats list — server order, opacity, tags');
  const su = card({ conversation_id: 'c_lin_su', peer: { id: 'su', display_name: '苏小满', avatar_url: '/api/avatars/su' }, dynamics: { presence: 0.3, opacity: 0.44, state: 'active' }, consent: { my_status: 'granted', peer_status: 'granted', effective: true, frozen: false }, last_message: { body: '晚安', created_at: '2026-12-25T20:00:00', sender_id: 'su' } });
  const zhou = card({ conversation_id: 'c_lin_zhou', peer: { id: 'zhou', display_name: '周屿', avatar_url: '/api/avatars/zhou' }, dynamics: { presence: 0.78, opacity: 0.82, state: 'active' } });
  const xu = card({ conversation_id: 'c_lin_xu', peer: { id: 'xu', display_name: '许青禾', avatar_url: '/api/avatars/xu' }, is_friend: true, pinned: true, friend_state: 'friends', dynamics: { presence: 1, opacity: 1, state: 'friend' } });
  const lu = card({ conversation_id: 'c_lin_lu', peer: { id: 'lu', display_name: '陆澈', avatar_url: '/api/avatars/lu' }, dynamics: { presence: 0.5, opacity: 1, state: 'default' }, consent: { my_status: 'granted', peer_status: 'none', effective: false, frozen: false } });
  const s = stateWith({ chatList: { data: { items: [xu, zhou, su, lu] }, error: null } });
  const html = V.chats(s);
  check(html.indexOf('许青禾') < html.indexOf('周屿') && html.indexOf('周屿') < html.indexOf('苏小满') && html.indexOf('苏小满') < html.indexOf('陆澈'), 'cards keep the exact order returned by the server (no client re-sorting)');
  check(html.includes('opacity:1.00;') && html.includes('opacity:0.82;') && html.includes('opacity:0.44;'), 'card opacity comes from dynamics.opacity; friend pinned card stays 1.00');
  check(!/opacity:\s*0\.44[^"]*"[^>]*>\s*<[^>]*msg/.test(html) && !html.includes('display:none') && html.includes('href="#/chat/c_lin_su"'), 'faded card remains present and linked (never hidden)');
  check(html.includes('好友 · 置顶') && html.includes('等对方同意') && html.includes('未进入匹配') === false, 'friend and consent state tags render');
  check(html.includes('苏小满') && html.includes('晚安') && !html.includes('存在感') && !html.includes('透明度'), 'list shows previews and never exposes dynamics words');
  noForbidden(html, 'chats page');
  check(html.includes('每 2 秒刷新') && html.includes('历史恢复'), 'chats page explains polling and links history');
  const empty = V.chats(stateWith({ chatList: { data: { items: [] }, error: null } }));
  check(empty.includes('还没有会话') && empty.includes('href="#/recommendations"'), 'empty chats list guides to recommendations');
  const err = V.chats(stateWith({ chatList: { data: null, error: '加载失败' } }));
  check(err.includes('加载失败') && err.includes('retry-route'), 'chats error state renders retry');
  /* opacity formatting: clamp low value */
  const low = card({ conversation_id: 'c_low', peer: { id: 'x', display_name: '低存在感', avatar_url: '' }, dynamics: { presence: 0.16, opacity: 0.1, state: 'active' } });
  const lowHtml = V.chats(stateWith({ chatList: { data: { items: [low] }, error: null } }));
  check(lowHtml.includes('opacity:0.20;'), 'card opacity never drops below the 0.20 floor');
}

function testChat(V) {
  section('8. chat page — bubbles, consent, friend, hide/end, topics');
  const msgs = [
    { id: 'm2', seq: 2, sender_id: 'lin', body: '今天风很舒服。', created_at: '2026-12-26T09:01:00' },
    { id: 'm1', seq: 1, sender_id: 'zhou', body: '<b>嗨</b>', created_at: '2026-12-26T09:00:00' }
  ];
  const rm = V.renderMessages(msgs, 'lin', '2026-12-26');
  check(rm.indexOf('data-seq="1"') < rm.indexOf('data-seq="2"') && rm.includes('msg--me') && rm.includes('msg--peer'), 'messages sort by seq and mark mine/peer sides');
  check(rm.includes('&lt;b&gt;嗨&lt;/b&gt;') && !rm.includes('<b>嗨</b>'), 'message bodies are escaped');
  check(!rm.includes('opacity') && !rm.includes('style='), 'message bubbles carry no opacity or inline style');
  const merged = V.mergeMessages([{ id: 'm1', seq: 1 }, { id: 'm2', seq: 2 }], [{ id: 'm2', seq: 2 }, { id: 'm3', seq: 3 }]);
  check(merged.length === 3 && merged[0].id === 'm1' && merged[2].id === 'm3', 'mergeMessages dedupes by id and orders by seq');
  check(!V.renderMessages([], 'lin', '2026-12-26').includes('msg__bubble') && V.renderMessages([], 'lin', '2026-12-26').includes('还没有消息'), 'empty message list has a gentle empty state');

  const s = stateWith({
    chat: { card: card(), messages: msgs, topics: [{ text: '最近有哪件小事让你开心？' }, { text: '周末一般怎么过？' }] }
  });
  const html = V.chat(s);
  check(html.includes('id="chat-chrome"') && html.includes('id="chat-messages"') && html.includes('id="chat-input"') && html.includes('data-action="send-message"'), 'chat page includes chrome, messages and composer');
  check(html.includes('data-action="use-topic"') && html.includes('最近有哪件小事让你开心？') && html.includes('周末一般怎么过？'), 'topics render as clickable chips');
  check(html.includes('双方已同意用于匹配') && html.includes('data-action="open-revoke"'), 'effective consent shows active state and revoke control');
  check(html.includes('data-action="friend-request"') && html.includes('data-action="open-hide"') && html.includes('data-action="open-end"') && html.includes('data-action="open-block"') && html.includes('data-action="open-report"'), 'chat exposes consent/friend/hide/end/block/report controls');
  check(!/msg__bubble[^>]*style=/.test(html) && !html.includes('opacity:0.65'), 'chat messages never receive the card opacity');
  check(V.composerHint(card({ state: 'ended' })).includes('恢复后') && V.composerHint(card({ state: 'hidden' })).includes('仍可发送'), 'composer hints explain hidden vs ended');

  const friend = card({ is_friend: true, pinned: true, friend_state: 'friends', dynamics: { presence: 1, opacity: 1, state: 'friend' } });
  const friendHtml = V.chat(stateWith({ chat: { card: friend, messages: [], topics: [] } }));
  check(friendHtml.includes('好友 · 置顶不淡化') && /data-action="open-hide" disabled>隐藏/.test(friendHtml) && /data-action="open-end" disabled>结束/.test(friendHtml) && friendHtml.includes('好友会话会一直保留，不能隐藏或结束'), 'friend chat disables hide/end with a visible reason');
  check(friendHtml.includes('data-action="restore-conv"') === false, 'active friend chat does not show restore');
  const pendingIn = card({ friend_state: 'pending_in', friend_request_id: 'fr_1' });
  const pinHtml = V.chatChrome(pendingIn, stateWith());
  check(pinHtml.includes('data-action="friend-accept"') && pinHtml.includes('data-action="friend-decline"') && pinHtml.includes('想加你为好友'), 'pending_in offers accept/decline');
  const pendingOut = card({ friend_state: 'pending_out', friend_request_id: 'fr_2' });
  const poutHtml = V.chatChrome(pendingOut, stateWith());
  check(poutHtml.includes('data-action="friend-cancel"') && poutHtml.includes('好友邀请已发出'), 'pending_out offers cancel');
  const frozen = card({ consent: { my_status: 'granted', peer_status: 'revoked', effective: false, frozen: true } });
  const frozenHtml = V.chatChrome(frozen, stateWith());
  check(frozenHtml.includes('已撤回') && /已有画像证据保留|已经生成的画像证据保留/.test(frozenHtml) && frozenHtml.includes('普通聊天照常'), 'revoked consent explains freeze and retained derived data');
  const hidden = card({ state: 'hidden' });
  const hiddenHtml = V.chat(stateWith({ chat: { card: hidden, messages: [], topics: [] } }));
  check(hiddenHtml.includes('data-action="restore-conv"') && !/id="chat-input"[^>]*disabled/.test(hiddenHtml) && hiddenHtml.includes('仍可发送'), 'hidden chat can still send and offers restore');
  const ended = card({ state: 'ended' });
  const endedHtml = V.chat(stateWith({ chat: { card: ended, messages: [], topics: [] } }));
  check(endedHtml.includes('data-action="restore-conv"') && /id="chat-input"[^>]*disabled/.test(endedHtml) && /data-action="send-message"[^>]*disabled/.test(endedHtml), 'ended chat disables the composer and offers restore');
  noForbidden(html + friendHtml + hiddenHtml + endedHtml, 'chat pages');
}

function testOtherPages(V) {
  section('9. contacts, history, me');
  const cs = stateWith({ contacts: { data: [{ user_id: 'xu', display_name: '许青禾', avatar_url: '/api/avatars/xu', conversation_id: 'c_lin_xu', profile_summary: { public_tags: ['电影'], public_line: '喜欢电影。' } }], error: null } });
  const cHtml = V.contacts(cs);
  check(cHtml.includes('许青禾') && cHtml.includes('href="#/chat/c_lin_xu"') && cHtml.includes('发消息') && cHtml.includes('置顶且不淡化') === false, 'contacts list renders friend and chat link');
  check(V.contacts(stateWith({ contacts: { data: [], error: null } })).includes('还没有好友'), 'empty contacts state exists');
  noForbidden(cHtml, 'contacts page');

  const hist = stateWith({ history: { data: { items: [card({ state: 'hidden', conversation_id: 'c_h', peer: { id: 'lu', display_name: '陆澈', avatar_url: '/api/avatars/lu' } }), card({ state: 'ended', conversation_id: 'c_e', peer: { id: 'gu', display_name: '顾青柠', avatar_url: '/api/avatars/gu' } })] }, error: null } });
  const hHtml = V.history(hist);
  check(hHtml.includes('已隐藏') && hHtml.includes('已结束') && (hHtml.match(/data-action="restore-conv"/g) || []).length === 2 && hHtml.includes('data-conv-id="c_h"'), 'history lists hidden/ended cards with restore controls');
  check(!hHtml.includes('style="opacity'), 'history cards stay readable (no card fade on the restore screen)');
  check(V.history(stateWith({ history: { data: { items: [] }, error: null } })).includes('历史里还没有对话'), 'empty history state exists');
  noForbidden(hHtml, 'history page');

  const blocks = [{ user_id: 'wen', display_name: '温以宁', avatar_url: '/api/avatars/wen', blocked_at: '2026-12-25T10:00:00' }];
  const meS = stateWith({ meBlocks: { data: blocks, error: null } });
  const mHtml = V.me(meS);
  check(mHtml.includes('音乐') && mHtml.includes('阅读') && mHtml.includes('喜欢音乐和阅读') && mHtml.includes('只读'), 'me shows the read-only public summary');
  check(mHtml.includes('已答 11 / 11 题') && mHtml.includes('跳过 0 题') && mHtml.includes('已完成'), 'me shows answered/skipped counts');
  check(mHtml.includes('data-action="set-expectation" data-mode="open"') && mHtml.includes('data-mode="friend_only"') && mHtml.includes('data-mode="romance_only"'), 'me renders relationship expectation options');
  check(mHtml.includes('data-input="pref-slider"') && mHtml.includes('aria-valuetext="在相近与互补之间"'), 'me renders the matching-preference slider');
  check(!mHtml.includes('修改画像') && !/name="(?!email|password|display_name)/.test(mHtml) && !mHtml.includes('href="#/recommendations/') && mHtml.includes('这里没有编辑入口'), 'me exposes no profile edit path');
  check(mHtml.includes('温以宁') && mHtml.includes('已屏蔽') && mHtml.includes('不提供解除屏蔽') && !mHtml.includes('解除屏蔽</button>'), 'me shows the blocked list read-only');
  check(mHtml.includes('href="#/admin"') && mHtml.includes('data-action="logout"') && mHtml.includes('href="#/history"'), 'me shows admin entry, history link and logout');
  check(!mHtml.includes('href="#/onboarding"') && mHtml.includes('已完成（只读）'), 'completed user has no onboarding-edit link (questionnaire stays read-only)');
  const nonAdminMe = Object.assign({}, ME, { user: { id: 'new', display_name: '新用户', avatar_url: '/api/avatars/new', is_admin: false }, onboarding: { completed: false, answered_count: 2, total: 11 }, profile_summary: { public_tags: [], public_line: '' } });
  const nmHtml = V.me(stateWith({ me: nonAdminMe }));
  check(!nmHtml.includes('href="#/admin"') && nmHtml.includes('继续完成问卷') && nmHtml.includes('已答 2 / 11 题 · 跳过 9 题'), 'non-admin me hides admin entry and incomplete user gets an onboarding CTA');
  const prefS = stateWith({ me: Object.assign({}, ME, { matching_preference: { stated_similarity: 0.73, updated_at: null } }) });
  const pHtml = V.me(prefS);
  const visibleText = pHtml.replace(/<[^>]*>/g, ' ');
  check(!visibleText.includes('0.73') && pHtml.includes('aria-valuetext="在相近与互补之间"'), 'matching preference never prints its numeric position');
  check(V.prefHint(0.73) === '在相近与互补之间', 'prefHint maps mid values to a neutral text label');
  noForbidden(mHtml + nmHtml + pHtml, 'me page');
}

function testAdmin(V) {
  section('10. admin page + outcome rendering');
  const users = [
    { id: 'lin', display_name: '林夏', is_admin: true },
    { id: 'zhou', display_name: '周屿', is_admin: true },
    { id: 'su', display_name: '苏小满', is_admin: true },
    { id: 'lu', display_name: '陆澈', is_admin: true }
  ];
  const outcomes = [
    { conversation_id: 'c_lin_zhou', consent_effective: true, outcome: 'processed', message_count: 5, observations_written: 2, dynamics_updated: true, dynamics_frozen: false, note: '本日处理 5 条消息' },
    { conversation_id: 'c_lin_su', consent_effective: true, outcome: 'skipped_no_messages', message_count: 0, observations_written: 0, dynamics_updated: true, dynamics_frozen: false, note: '无新消息，仍重算动态' },
    { conversation_id: 'c_lin_lu', consent_effective: false, outcome: 'skipped_not_effective', message_count: 0, observations_written: 0, dynamics_updated: false, dynamics_frozen: false, note: '未双方同意：不抽取' },
    { conversation_id: 'c_lin_zhou', consent_effective: false, outcome: 'frozen', message_count: 0, observations_written: 0, dynamics_updated: false, dynamics_frozen: true, note: '撤回后停止更新，已有派生保留' },
    { conversation_id: 'c_lin_su', consent_effective: true, outcome: 'failed', message_count: 1, observations_written: 0, dynamics_updated: false, dynamics_frozen: false, note: '<script>bad</script>' }
  ];
  const job = { id: 'job_1', job_type: 'settlement', day: '2026-12-26', status: 'succeeded', outcomes, counts: { processed: 1, skipped_no_messages: 1, skipped_not_effective: 1, frozen: 1, failed: 1 }, created_at: '2026-12-26T04:00:00', finished_at: '2026-12-26T04:00:01' };
  const data = {
    logical_date: '2026-12-26',
    seeded_at: '2026-12-20T04:00:00',
    users,
    conversations: [
      {
        id: 'c_lin_lu', users: ['lin', 'lu'], states: { lin: 'active', lu: 'active' },
        consent: { conversation_id: 'c_lin_lu', effective: false, effective_since: null, frozen: false, statuses: { lin: { status: 'granted', granted_at: '2026-12-22T09:00:00' }, lu: { status: 'none', granted_at: null } } },
        dynamics: { presence: 0.5, opacity: 1, state: 'default', computed_for_date: null }, friend_state: 'none'
      },
      {
        id: 'c_lin_zhou', users: ['lin', 'zhou'], states: { lin: 'active', zhou: 'active' },
        consent: { conversation_id: 'c_lin_zhou', effective: true, effective_since: '2026-12-18T10:00:00', frozen: false, statuses: { lin: { status: 'granted', granted_at: '2026-12-18T10:00:00' }, zhou: { status: 'granted', granted_at: '2026-12-18T09:00:00' } } },
        dynamics: { presence: 0.781, opacity: 0.82, state: 'active', computed_for_date: '2026-12-26' }, friend_state: 'friends'
      }
    ],
    jobs: [job]
  };
  const s = stateWith({ admin: { data, error: null, busy: false } });
  const html = V.admin(s);
  check(html.includes('逻辑日期') && html.includes('2026-12-26') && html.includes('admin-stat__value">2026-12-26'), 'admin page shows the logical date');
  check(html.includes('未同意不抽取；撤回后停止更新，但已有派生保留'), 'admin page foregrounds the redline statement');
  check(['processed', 'skipped_no_messages', 'skipped_not_effective', 'frozen', 'failed'].every((k) => html.includes(V.outcomeLabel(k))), 'admin job log labels all five canonical outcomes');
  check(html.includes('已处理 <b>1</b>') && html.includes('无新消息 · 跳过 <b>1</b>') && html.includes('未双方同意 · 不抽取 <b>1</b>') && html.includes('已撤回 · 冻结 <b>1</b>') && html.includes('处理失败 <b>1</b>'), 'job counts render for all five canonical outcomes');
  check(html.includes('有效同意：是') && html.includes('消息数：5') && html.includes('观察写入：2') && html.includes('动态冻结：是'), 'outcome facts render per conversation');
  check(html.includes('林夏 ↔ 周屿') && html.includes('c_lin_zhou'), 'outcome rows resolve participant names');
  check(!html.includes('script>bad') && !html.includes('bad</'), 'free-form job notes are not rendered (keeps admin UI free of internal wording)');
  noForbidden(html, 'admin page');
  check(html.includes('存在感') && html.includes('卡片透明度') && html.includes('0.781') && html.includes('0.82') && html.includes('default') && html.includes('friends'), 'admin-only conversation dynamics + states render');
  check(html.includes('data-action="admin-settle"') && html.includes('data-action="admin-time-travel"') && html.includes('data-action="admin-refresh"') && html.includes('data-action="open-admin-reset"'), 'admin controls exist');
  check(V.outcomeLabel('processed') === '已处理' && V.outcomeLabel('weird') === 'weird' && V.countsFor(job).length === 5 && V.countsFor({}).every((c) => c.value === 0), 'outcome helpers handle canonical and unknown codes safely');
  const backendCounts = { processed: 0, skipped_no_messages: 2, skipped_not_effective: 1, frozen: 0, failed: 0 };
  const nestedJob = { id: 'job_real', job_type: 'daily_settlement', day: '2026-12-26', status: 'succeeded', outcomes: [], counts: { skipped_no_consent: 1, outcome_totals: { processed: 3, skipped_no_messages: 0, skipped_not_effective: 1, frozen: 0, failed: 0 } } };
  const nestedCounts = V.countsFor(nestedJob);
  check(nestedCounts.find((c) => c.key === 'processed').value === 3 && nestedCounts.find((c) => c.key === 'skipped_not_effective').value === 1 && nestedCounts.find((c) => c.key === 'frozen').value === 0, 'countsFor reads backend counts.outcome_totals');
  const nestedHtml = V.adminJob(nestedJob, { logical_date: '2026-12-26' }, {});
  check(nestedHtml.includes('已处理 <b>3</b>') && nestedHtml.includes('未双方同意 · 不抽取 <b>1</b>') && nestedHtml.includes('已撤回 · 冻结 <b>0</b>'), 'backend-shaped counts render into the job log');
  const otherTotals = V.countsFor({ counts: { processed: 5, outcome_totals: { skipped_no_messages: 2 } } });
  check(otherTotals.find((c) => c.key === 'skipped_no_messages').value === 2 && otherTotals.find((c) => c.key === 'processed').value === 5, 'countsFor prefers outcome_totals and falls back to top-level counts for missing keys');
  const denied = V.adminDenied(stateWith({ me: Object.assign({}, ME, { user: { id: 'new', display_name: '新用户', is_admin: false } }) }));
  check(denied.includes('只对演示管理员开放') && denied.includes('href="#/recommendations"') && !denied.includes('data-action="admin-settle"') && !denied.includes('c_lin_zhou'), 'non-admin admin page shows no-permission without loading admin data');
  const loadingHtml = V.admin(stateWith({ admin: { data: null, error: null, busy: false } }));
  check(loadingHtml.includes('正在读取演示状态'), 'admin loading state renders');
  const errHtml = V.admin(stateWith({ admin: { data: null, error: '无权限', busy: false } }));
  check(errHtml.includes('无权限') && errHtml.includes('retry-route'), 'admin error state renders');
}

function testModals(V) {
  section('11. modal templates');
  const cases = [
    ['revoke', '撤回同意？', 'confirm-revoke', '画像证据'],
    ['hide', '隐藏这段对话？', 'confirm-hide', '历史恢复'],
    ['end', '结束这段对话？', 'confirm-end', '不能再发送'],
    ['admin-reset', '重置演示数据？', 'confirm-admin-reset', '重新登录']
  ];
  cases.forEach(([type, title, action, needle]) => {
    const html = V.modal(stateWith({ ui: { modal: { type, name: '周屿' }, routeError: null, chatDraft: '' } }));
    check(html.includes(title) && html.includes('data-action="' + action + '"') && html.includes(needle) && html.includes('data-action="close-modal"'), 'modal ' + type + ' renders confirm, copy and close');
  });
  const blockHtml = V.modal(stateWith({ ui: { modal: { type: 'block', name: '<b>坏</b>', userId: 'gu', from: 'detail' }, routeError: null, chatDraft: '' } }));
  check(blockHtml.includes('屏蔽') && blockHtml.includes('对方不会收到通知') && blockHtml.includes('data-action="confirm-block"') && blockHtml.includes('data-user-id="gu"') && blockHtml.includes('data-from="detail"') && !blockHtml.includes('<b>坏</b>'), 'block modal confirms consequences and escapes the name');
  const reportHtml = V.modal(stateWith({ ui: { modal: { type: 'report', name: '顾青柠', userId: 'gu', from: 'chat', convId: 'c_lin_gu' }, routeError: null, chatDraft: '' } }));
  check(reportHtml.includes('id="report-reason"') && ['harassment', 'spam', 'fake', 'safety', 'other'].every((c) => reportHtml.includes('value="' + c + '"')) && reportHtml.includes('id="report-text"') && reportHtml.includes('data-conversation-id="c_lin_gu"'), 'report modal has all reason codes, text field and conversation context');
  const emptyModal = V.modal(stateWith());
  check(emptyModal === '', 'no modal renders nothing');
}

/* ================================================================
 * 4. static wiring + redline scans
 * ================================================================ */
function testStatic(V) {
  section('12. static redlines — no external assets, no forbidden fields, wiring');
  check(!/https?:\/\//i.test(src.index + src.css + src.api + src.router + src.views + src.app), 'no external http(s) URLs in any web file');
  check(!/<script(?![^>]*\bsrc=)[^>]*>/i.test(src.index), 'index has no inline script blocks');
  check(!/type="module"/.test(src.index) && !/\bimport\s*\(/.test(src.app + src.views), 'no ES module imports');
  check(!/\bfetch\s*\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/.test(src.index + src.router + src.views + src.app), 'network calls live only in api.js');
  check(/\bfetch\b/.test(src.api) && !/XMLHttpRequest|WebSocket|EventSource|sendBeacon/.test(src.api), 'api.js uses fetch only');
  check(!/src\s*=\s*["']\/\//.test(src.index + src.views) && !/href\s*=\s*["']\/\//.test(src.index + src.views), 'no protocol-relative resources');
  check(!/url\(\s*['"]?https?:/.test(src.css) && !/@import/.test(src.css), 'CSS has no external url()/import');
  check(/\.msg__bubble[^{]*\{[^}]*opacity:\s*1/.test(src.css) || /\.msg__bubble,\s*\.bubble\s*\{[^}]*opacity:\s*1/.test(src.css), 'CSS pins message bubbles to opacity 1');
  check(/\.conv-card:hover,\s*\.conv-card:focus-visible\s*\{[^}]*opacity:\s*1\s*!important/.test(src.css), 'faded cards become readable on hover/focus');
  check(!/on(?:click|error|change|input|submit)\s*=/i.test(src.index + src.views), 'views/index contain no inline event handlers');
  check(!/style="[^"]*opacity/.test(src.views.match(/function renderMessages[\s\S]*?\n  \}/)[0]), 'message renderer never emits opacity styles');

  /* index script order + required files */
  const order = ['/css/app.css', '/js/api.js', '/js/router.js', '/js/views.js', '/js/app.js'].map((s) => src.index.indexOf(s));
  check(order.every((n) => n !== -1) && order.every((n, i) => i === 0 || order[i - 1] < n), 'index loads CSS then api → router → views → app in order');
  check(src.index.includes('/js/api.js') && src.index.includes('/js/app.js') && src.index.includes('id="app"') && src.index.includes('id="overlay-root"') && src.index.includes('id="toast-root"'), 'index exposes app/overlay/toast roots');
  check(/<meta name="viewport"/.test(src.index) && /lang="zh-CN"/.test(src.index), 'mobile viewport + language are set');

  /* syntax compile all JS (app.js cannot run in Node without a DOM) */
  ['api', 'router', 'views', 'app'].forEach((k) => {
    let ok = true;
    try { new vm.Script(src[k], { filename: FILES[k] }); } catch (e) { ok = false; }
    check(ok, FILES[k] + ' compiles without syntax errors');
  });

  /* static forbidden keyword scan (English field names / Chinese wording) */
  check(!EN_BAD.test(src.index + src.css + src.api + src.router + src.views + src.app), 'no internal numeric-field keywords in web sources');
  check(!ZH_BAD.test(src.index + src.css + src.views + src.app + src.router), 'no score/percent/raw-answer wording in static UI sources');
  check(!/答案/.test(src.index + src.views + src.app), 'no raw-answer wording in index/views/app');

  /* every literal data-action in views has a dispatch branch in app.js */
  const actions = new Set();
  const re = /data-action="([a-z][a-z0-9-]*)"/g;
  let m;
  while ((m = re.exec(src.views))) actions.add(m[1]);
  ['demo-login', 'set-login-tab', 'toggle-skip', 'pick-likert', 'toggle-option', 'submit-onboarding', 'retry-route', 'start-chat', 'open-block', 'open-report', 'open-revoke', 'toggle-consent', 'confirm-revoke', 'friend-request', 'friend-cancel', 'friend-accept', 'friend-decline', 'open-hide', 'open-end', 'confirm-hide', 'confirm-end', 'restore-conv', 'confirm-block', 'confirm-report', 'use-topic', 'send-message', 'set-expectation', 'logout', 'switch-peer', 'close-modal', 'admin-settle', 'admin-time-travel', 'admin-refresh', 'open-admin-reset', 'confirm-admin-reset', 'retry-demo-users'].forEach((a) => actions.add(a));
  const missingActions = Array.from(actions).filter((a) => !src.app.includes("'" + a + "'"));
  check(missingActions.length === 0, 'every data-action has an app handler' + (missingActions.length ? ' (missing: ' + missingActions.join(', ') + ')' : ''));
  ['login', 'register'].forEach((f) => check(src.views.includes('data-form="' + f + '"') && src.app.includes("kind === '" + f + "'"), 'form ' + f + ' has a submit handler'));
  ['onboarding-slider', 'onboarding-text', 'pref-slider'].forEach((inp) => check(src.views.includes('data-input="' + inp + '"') && src.app.includes(inp), 'input ' + inp + ' exists in views and app'));
  check(src.views.includes('id="chat-input"') && src.views.includes('data-input="chat"') && src.app.includes("t.id === 'chat-input'"), 'chat composer input is wired for draft input and Enter-to-send');
  check(src.app.includes('credentials') === false && src.api.includes("credentials: 'same-origin'"), 'same-origin credentials are set centrally in api.js');
  check(src.app.includes('setInterval') && src.app.includes('2000') && src.app.includes('1200'), 'polling intervals 2000ms (chats) and 1200ms (chat) exist');
  check(src.app.includes('after_seq') === false && src.api.includes('after_seq'), 'message polling uses after_seq via api.js');
  check(src.app.includes('mergeMessages') && src.views.includes('mergeMessages'), 'message polling merges by id/seq');
  check(/if \(!m\) return '';\s*\/\*|function modal/.test(src.views) && src.app.includes('V.modal(state)'), 'modals are rendered through the shared overlay template');
  check(src.app.includes('handle401') && src.app.includes("'#/login'"), '401 responses return the user to login');
  check(src.app.includes('V.esc') || src.app.includes('esc('), 'app uses escaping for toast messages');
  check(!/localStorage\.(setItem|getItem)\([^)]*me/i.test(src.app) && src.app.includes("'pilove_v1_logical_date'"), 'only the cached logical date is stored client-side');
  check(src.views.includes('href="#/history"') && src.views.includes("'#/contacts'") && src.views.includes("'#/recommendations'") && src.views.includes('href="#/admin"'), 'navigation links cover main tabs + history + admin');
  check(src.views.includes('data-input="pref-slider"') && src.views.includes('data-action="set-expectation"') && src.views.includes('blocks'), 'me page wires preference + expectation + blocks');
  check(src.views.includes('data-action="use-topic"') && src.views.includes('topics'), 'chat page wires topics');
  check(src.views.includes('data-action="confirm-block"') && src.views.includes('data-action="confirm-report"') && src.views.includes('data-action="open-hide"') && src.views.includes('data-action="open-end"'), 'safety + visibility modals wired');
  check(src.views.includes('data-action="admin-settle"') && src.views.includes('data-action="admin-time-travel"') && src.views.includes('data-action="open-admin-reset"'), 'admin actions wired');
  check(src.views.includes('未同意不抽取') && src.views.includes('已有派生保留'), 'admin copy states the retention redline');
  check(/outcome-chip--processed/.test(src.css) && src.views.includes('skipped_no_messages') && src.views.includes('skipped_not_effective') && src.views.includes('frozen') && src.views.includes('failed'), 'canonical outcomes have labels and styles');
  check(!/skipped_no_consent|skipped_revoked|skipped_friend|match_score|order_key/.test(src.views + src.app + src.api + src.css), 'no legacy/forbidden outcome or ranking fields in frontend');
}

/* ================================================================
 * runner
 * ================================================================ */
(async function main() {
  try {
    await testApi();
    const { R, V } = loadBrowserLibs();
    testRouter(R);
    escapeTest(V);
    testLogin(V);
    testOnboarding(V);
    testRecommendations(V);
    testChats(V);
    testChat(V);
    testOtherPages(V);
    testAdmin(V);
    testModals(V);
    const focusSt = stateWith({ ui: { modal: { type: 'hide', name: '周屿' }, routeError: null, chatDraft: '' } });
    check(V.modal(focusSt).includes('role="dialog"') && V.modal(focusSt).includes('aria-modal="true"'), 'modal has dialog semantics');
    check(V.loadingPage(stateWith(), '会话').includes('正在加载') && V.errorPage(stateWith(), '坏了').includes('重试') && V.notFound(stateWith()).includes('回推荐'), 'loading/error/not-found page shells render');
    testStatic(V);
  } catch (err) {
    failed++;
    failures.push('UNCAUGHT TEST ERROR: ' + (err && err.stack ? err.stack : String(err)));
  }
  console.log('\n============================================');
  console.log('pi-love v1 web self-test: ' + passed + ' passed, ' + failed + ' failed');
  if (failed === 0) console.log('ALL CHECKS PASSED');
  else console.log('FAILED CHECKS:\n' + failures.map((f) => ' - ' + f).join('\n'));
  process.exitCode = failed ? 1 : 0;
})();
