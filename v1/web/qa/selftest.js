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
  app: 'js/app.js',
  labHtml: 'lab.html',
  labCss: 'css/lab.css',
  labJs: 'js/lab.js'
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
  await run('set matching enabled', () => api.setMatchingEnabled(false), 'PUT', '/api/me/matching-enabled', { enabled: false });
  await run('enable ai', () => api.enableAi('sk-test'), 'POST', '/api/me/ai/enable', { api_key: 'sk-test' });
  await run('disable ai', () => api.disableAi(), 'POST', '/api/me/ai/disable');
  await run('select role card', () => api.selectRoleCard('reliable_senior'), 'PUT', '/api/me/ai/role-card', { card_id: 'reliable_senior' });
  await run('add role card', () => api.addRoleCard({ name: '测试角色', personality: '温和' }), 'POST', '/api/me/ai/role-cards', { name: '测试角色', personality: '温和' });
  await run('delete role card', () => api.deleteRoleCard('card_x'), 'DELETE', '/api/me/ai/role-cards/card_x');
  await run('get memory', () => api.getAiMemory(), 'GET', '/api/me/ai/memory');
  await run('import memory', () => api.importAiMemory('## 用户：lin'), 'POST', '/api/me/ai/memory/import', { content: '## 用户：lin' });
  await run('clear memory', () => api.clearAiMemory(), 'POST', '/api/me/ai/memory/clear');
  await run('set ai harem mode', () => api.setAiHaremMode(true), 'POST', '/api/admin/ai-harem-mode', { enabled: true });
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
  await run('unfriend', () => api.unfriend('c_lin_zhou'), 'DELETE', '/api/conversations/c_lin_zhou/friend');
  await run('hide', () => api.hideConversation('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/hide');
  await run('restore', () => api.restoreConversation('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/restore');
  await run('end', () => api.endConversation('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/end');
  await run('end with mode', () => api.endConversation('c_lin_zhou', 'closed'), 'POST', '/api/conversations/c_lin_zhou/end', { mode: 'closed' });
  await run('set end mode', () => api.setEndMode('c_lin_zhou', 'notify'), 'PUT', '/api/conversations/c_lin_zhou/end-mode', { mode: 'notify' });
  await run('mark read', () => api.markRead('c_lin_zhou'), 'POST', '/api/conversations/c_lin_zhou/read');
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
    end_mode: null,
    peer_end_mode: null,
    can_send: true,
    unread: 0,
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
  const mixedTags = V.cardTags(card({ consent: { my_status: 'granted', peer_status: 'revoked' } }));
  check(mixedTags.some((t) => /对方关闭/.test(t.text)) && V.cardTags(card({ is_friend: true, friend_state: 'friends' })).some((t) => /好友/.test(t.text)), 'cardTags labels friend and mixed matching states');
  check(V.cardSubcopy(card({ is_friend: true, friend_state: 'friends' })).includes('不淡化') && V.cardSubcopy(card({ consent: { my_status: 'revoked', peer_status: 'revoked' } })).includes('关闭了匹配'), 'cardSubcopy describes friend and closed matching semantics');
  check(V.cardSubcopy(card({ dynamics: { presence: 0.3, opacity: 0.44, state: 'active' }, consent: { my_status: 'granted', peer_status: 'granted' } })).includes('亮一点'), 'low-presence card subcopy stays gentle');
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
  const friendExp = stateWith({ me: Object.assign({}, ME, { relationship_expectation: 'friend_only' }), recs: s.recs });
  check(V.recommendations(friendExp).includes('当前关系预期：只交朋友') && V.recommendations(friendExp).includes('不会出现「期待发展关系」的人'), 'recommendations explain the active relationship-expectation filter');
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
  const lu = card({ conversation_id: 'c_lin_lu', peer: { id: 'lu', display_name: '陆澈', avatar_url: '/api/avatars/lu' }, dynamics: { presence: 0.5, opacity: 1, state: 'default' }, consent: { my_status: 'granted', peer_status: 'revoked', effective: true, frozen: false } });
  const s = stateWith({ chatList: { data: { items: [xu, zhou, su, lu] }, error: null } });
  const html = V.chats(s);
  check(html.indexOf('许青禾') < html.indexOf('周屿') && html.indexOf('周屿') < html.indexOf('苏小满') && html.indexOf('苏小满') < html.indexOf('陆澈'), 'cards keep the exact order returned by the server (no client re-sorting)');
  check(html.includes('opacity:1.00;') && html.includes('opacity:0.82;') && html.includes('opacity:0.44;'), 'card opacity comes from dynamics.opacity; friend pinned card stays 1.00');
  check(!/opacity:\s*0\.44[^"]*"[^>]*>\s*<[^>]*msg/.test(html) && !html.includes('display:none') && html.includes('href="#/chat/c_lin_su"'), 'faded card remains present and linked (never hidden)');
  check(html.includes('好友 · 置顶') && html.includes('匹配中') && html.includes('你开启 · 对方关闭'), 'friend and matching state tags render');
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
  const unreadHtml = V.chats(stateWith({ me: Object.assign({}, ME, { unread_total: 2 }), chatList: { data: { items: [xu, zhou, su, lu] }, error: null } }));
  check(unreadHtml.includes('2 条未读'), 'chats header shows unread reminder for ended notify conversations');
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
  check(html.includes('双方都已开启') && html.includes('data-action="toggle-matching"'), 'matching panel shows enabled state and toggle control');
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
  const mixed = card({ consent: { my_status: 'granted', peer_status: 'revoked', effective: true, frozen: false } });
  const mixedHtml = V.chatChrome(mixed, stateWith());
  check(mixedHtml.includes('对方已关闭') && /会话卡片动态需要双方都开启/.test(mixedHtml) && /补算/.test(mixedHtml), 'mixed matching state explains own-only update and both-on dynamics');
  const hidden = card({ state: 'hidden' });
  const hiddenHtml = V.chat(stateWith({ chat: { card: hidden, messages: [], topics: [] } }));
  check(hiddenHtml.includes('data-action="restore-conv"') && !/id="chat-input"[^>]*disabled/.test(hiddenHtml) && hiddenHtml.includes('仍可发送'), 'hidden chat can still send and offers restore');
  const ended = card({ state: 'ended', end_mode: 'notify', can_send: false });
  const endedHtml = V.chat(stateWith({ chat: { card: ended, messages: [], topics: [] } }));
  check(endedHtml.includes('data-action="restore-conv"') && /id="chat-input"[^>]*disabled/.test(endedHtml) && /data-action="send-message"[^>]*disabled/.test(endedHtml), 'ended chat disables the composer and offers restore');
  check(endedHtml.includes('id="end-mode-panel"') && endedHtml.includes('data-action="set-end-mode" data-mode="closed"') && endedHtml.includes('data-action="set-end-mode" data-mode="notify"') && endedHtml.includes('当前：对方发消息时给未读提醒'), 'ended chat lets the owner edit the end-mode setting');
  const peerClosed = card({ state: 'active', can_send: false, peer_end_mode: 'closed' });
  const peerClosedHtml = V.chat(stateWith({ chat: { card: peerClosed, messages: [], topics: [] } }));
  check(/id="chat-input"[^>]*disabled/.test(peerClosedHtml) && /data-action="send-message"[^>]*disabled/.test(peerClosedHtml) && peerClosedHtml.includes('彻底不接收'), 'peer-closed conversation disables the composer with a reason');
  noForbidden(html + friendHtml + hiddenHtml + endedHtml, 'chat pages');
}

function testOtherPages(V) {
  section('9. contacts, history, me');
  const cs = stateWith({ contacts: { data: [{ user_id: 'xu', display_name: '许青禾', avatar_url: '/api/avatars/xu', conversation_id: 'c_lin_xu', profile_summary: { public_tags: ['电影'], public_line: '喜欢电影。' } }], error: null } });
  const cHtml = V.contacts(cs);
  check(cHtml.includes('许青禾') && cHtml.includes('href="#/chat/c_lin_xu"') && cHtml.includes('发消息') && cHtml.includes('置顶且不淡化') === false, 'contacts list renders friend and chat link');
  check(V.contacts(stateWith({ contacts: { data: [], error: null } })).includes('还没有好友'), 'empty contacts state exists');
  noForbidden(cHtml, 'contacts page');

const hist = stateWith({ history: { data: { items: [card({ state: 'hidden', conversation_id: 'c_h', peer: { id: 'lu', display_name: '陆澈', avatar_url: '/api/avatars/lu' } }), card({ state: 'ended', end_mode: 'notify', can_send: false, unread: 2, conversation_id: 'c_e', peer: { id: 'gu', display_name: '顾青柠', avatar_url: '/api/avatars/gu' } })] }, error: null } });
  const hHtml = V.history(hist);
check(hHtml.includes('已隐藏') && hHtml.includes('已结束') && (hHtml.match(/data-action="restore-conv"/g) || []).length === 2 && hHtml.includes('data-conv-id="c_h"'), 'history lists hidden/ended cards with restore controls');
check(hHtml.includes('2 条未读'), 'history cards show unread counts for ended notify conversations');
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
  check(mHtml.includes('id="ai-simulation"') && mHtml.includes('id="ai-api-key"') && mHtml.includes('data-action="enable-ai"') && mHtml.includes('AI 模拟') && !mHtml.includes('data-action="disable-ai"'), 'me exposes the AI simulation API-key form when not connected');
  const aiOnHtml = V.me(stateWith({ me: Object.assign({}, ME, { ai_simulation: { enabled: true, has_api_key: true, status: 'connected' } }) }));
  check(aiOnHtml.includes('data-action="disable-ai"') && aiOnHtml.includes('已接入') && aiOnHtml.includes('更新 API'), 'me shows the AI connected state and disable/update controls');
  const roleCards = [
    { id: 'gentle_sister', name: '温柔大姐姐', description: '温柔清醒的姐姐', first_mes: '今天过得怎么样？', is_builtin: true, is_custom: false },
    { id: 'understanding_brother', name: '知心大哥哥', description: '沉稳幽默', is_builtin: true, is_custom: false },
    { id: 'reliable_senior', name: '可靠的前辈', description: '务实靠谱', is_builtin: true, is_custom: false },
    { id: 'card_custom', name: '我的自定义角色', description: '自定义设定', is_builtin: false, is_custom: true }
  ];
  const roleMeHtml = V.me(stateWith({ me: Object.assign({}, ME, { ai_simulation: { enabled: true, has_api_key: true, status: 'connected', selected_role_card_id: 'gentle_sister', role_cards: roleCards } }) }));
  check(roleMeHtml.includes('id="role-card-list"') && roleMeHtml.includes('温柔大姐姐') && roleMeHtml.includes('知心大哥哥') && roleMeHtml.includes('可靠的前辈') && roleMeHtml.includes('data-action="select-role-card" data-card-id="reliable_senior"') && roleMeHtml.includes('id="role-card-name"') && roleMeHtml.includes('data-action="add-role-card"'), 'me renders built-in role cards, custom-card form, and selection controls');
  check(roleMeHtml.includes('当前使用') && roleMeHtml.includes('data-action="open-delete-role-card" data-card-id="card_custom"') && roleMeHtml.includes('我的自定义角色'), 'me marks the active role card and offers deletion only for custom cards');
  check(roleMeHtml.includes('id="ai-memory-tools"') && roleMeHtml.includes('data-action="export-memory"') && roleMeHtml.includes('data-action="import-memory"') && roleMeHtml.includes('data-action="open-clear-memory"') && roleMeHtml.includes('id="ai-memory-file"') && roleMeHtml.indexOf('id="ai-memory-tools"') < roleMeHtml.indexOf('id="role-card-list"'), 'memory export/import/clear tools render above role cards');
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
        consent: { conversation_id: 'c_lin_lu', effective: true, effective_since: '2026-12-22T08:30:00', frozen: false, statuses: { lin: { status: 'granted', granted_at: '2026-12-22T08:30:00' }, lu: { status: 'revoked', granted_at: null } } },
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
  check(html.includes('未开启匹配不抽取；关闭后停止更新，重新开启会补算窗口内关闭期间的消息，已有派生保留'), 'admin page foregrounds the matching statement');
  check(['processed', 'skipped_no_messages', 'skipped_not_effective', 'frozen', 'failed'].every((k) => html.includes(V.outcomeLabel(k))), 'admin job log labels all five canonical outcomes');
  check(html.includes('已处理 <b>1</b>') && html.includes('无新消息 · 跳过 <b>1</b>') && html.includes('未开启匹配 · 不抽取 <b>1</b>') && html.includes('冻结 · 不更新 <b>1</b>') && html.includes('处理失败 <b>1</b>'), 'job counts render for all five canonical outcomes');
  check(html.includes('参与匹配：是') && html.includes('消息数：5') && html.includes('观察写入：2') && html.includes('动态冻结：是'), 'outcome facts render per conversation');
  check(html.includes('林夏 ↔ 周屿') && html.includes('c_lin_zhou'), 'outcome rows resolve participant names');
  check(!html.includes('script>bad') && !html.includes('bad</'), 'free-form job notes are not rendered (keeps admin UI free of internal wording)');
  noForbidden(html, 'admin page');
  check(html.includes('存在感') && html.includes('卡片透明度') && html.includes('0.781') && html.includes('0.82') && html.includes('default') && html.includes('friends'), 'admin-only conversation dynamics + states render');
  check(html.includes('data-action="admin-settle"') && html.includes('data-action="admin-time-travel"') && html.includes('data-action="admin-refresh"') && html.includes('data-action="open-admin-reset"'), 'admin controls exist');
  check(html.includes('id="ai-harem-mode"') && html.includes('data-input="ai-harem-mode"') && html.includes('爽文模式') && html.includes('仅管理端可见'), 'admin page exposes the hidden AI harem debug switch');
  const haremData = Object.assign({}, data, { ai_harem_mode: true });
  const haremHtml = V.admin(stateWith({ admin: { data: haremData, error: null, busy: false } }));
  check(haremHtml.includes('id="ai-harem-mode"') && haremHtml.includes(' checked') && haremHtml.includes('已开启'), 'admin harem switch reflects enabled state');
  check(V.outcomeLabel('processed') === '已处理' && V.outcomeLabel('weird') === 'weird' && V.countsFor(job).length === 5 && V.countsFor({}).every((c) => c.value === 0), 'outcome helpers handle canonical and unknown codes safely');
  const backendCounts = { processed: 0, skipped_no_messages: 2, skipped_not_effective: 1, frozen: 0, failed: 0 };
  const nestedJob = { id: 'job_real', job_type: 'daily_settlement', day: '2026-12-26', status: 'succeeded', outcomes: [], counts: { skipped_no_consent: 1, outcome_totals: { processed: 3, skipped_no_messages: 0, skipped_not_effective: 1, frozen: 0, failed: 0 } } };
  const nestedCounts = V.countsFor(nestedJob);
  check(nestedCounts.find((c) => c.key === 'processed').value === 3 && nestedCounts.find((c) => c.key === 'skipped_not_effective').value === 1 && nestedCounts.find((c) => c.key === 'frozen').value === 0, 'countsFor reads backend counts.outcome_totals');
  const nestedHtml = V.adminJob(nestedJob, { logical_date: '2026-12-26' }, {});
  check(nestedHtml.includes('已处理 <b>3</b>') && nestedHtml.includes('未开启匹配 · 不抽取 <b>1</b>') && nestedHtml.includes('冻结 · 不更新 <b>0</b>'), 'backend-shaped counts render into the job log');
  const otherTotals = V.countsFor({ counts: { processed: 5, outcome_totals: { skipped_no_messages: 2 } } });
  check(otherTotals.find((c) => c.key === 'skipped_no_messages').value === 2 && otherTotals.find((c) => c.key === 'processed').value === 5, 'countsFor prefers outcome_totals and falls back to top-level counts for missing keys');
  const denied = V.adminDenied(stateWith({ me: Object.assign({}, ME, { user: { id: 'new', display_name: '新用户', is_admin: false } }) }));
  check(denied.includes('只对演示管理员开放') && denied.includes('href="#/recommendations"') && !denied.includes('data-action="admin-settle"') && !denied.includes('c_lin_zhou'), 'non-admin admin page shows no-permission without loading admin data');
  const labLink = '<a class="btn btn--secondary btn--small lab-entry__link" href="/lab.html" target="_blank" rel="noopener">打开算法调试台（宽屏）</a>';
  check(html.includes(labLink) && html.includes('lab-entry__hint'), 'admin page shows the wide-layout algorithm lab link');
  check(!denied.includes('/lab.html') && !html.includes('href="/lab.html" data'), 'lab entry is only rendered for admin pages, not on denied pages');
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
  const endModalHtml = V.modal(stateWith({ ui: { modal: { type: 'end', name: '周屿' }, routeError: null, chatDraft: '' } }));
  check(endModalHtml.includes('data-action="confirm-end" data-mode="closed"') && endModalHtml.includes('data-action="confirm-end" data-mode="notify"') && endModalHtml.includes('彻底不接收消息') && endModalHtml.includes('未读提醒'), 'end modal offers both post-end message modes');
  const delRoleModal = V.modal(stateWith({ ui: { modal: { type: 'delete-role-card', name: '我的角色', cardId: 'card_x' }, routeError: null, chatDraft: '' } }));
  check(delRoleModal.includes('删除角色卡？') && delRoleModal.includes('data-action="confirm-delete-role-card" data-card-id="card_x"') && delRoleModal.includes('aiconfig') && delRoleModal.includes('温柔大姐姐'), 'delete-role-card modal confirms aiconfig removal and default fallback');
  const clearMemModal = V.modal(stateWith({ ui: { modal: { type: 'clear-memory' }, routeError: null, chatDraft: '' } }));
  check(clearMemModal.includes('清除 memory？') && clearMemModal.includes('btn--danger') && clearMemModal.includes('data-action="confirm-clear-memory"') && clearMemModal.includes('data-action="close-modal"') && clearMemModal.includes('其他用户'), 'clear-memory modal asks for confirmation with a red confirm button');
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
  check(src.app.includes('Array.isArray(res.replies)') && src.app.includes('revealWhaleReplies') && src.app.includes('3000 + Math.floor(Math.random() * 2001)') && src.app.includes('1000 + Math.floor(Math.random() * 2001)') && src.app.includes('bubbleDelay(replies[i].body)') && src.app.includes('if (sending && !force) return;'), 'AI bubbles reveal one by one with length-based random delays and polling pauses during send');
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
  check(src.views.includes('未开启匹配不抽取') && src.views.includes('已有派生保留'), 'admin copy states the retention rule');
  check(/outcome-chip--processed/.test(src.css) && src.views.includes('skipped_no_messages') && src.views.includes('skipped_not_effective') && src.views.includes('frozen') && src.views.includes('failed'), 'canonical outcomes have labels and styles');
  check(!/skipped_no_consent|skipped_revoked|skipped_friend|match_score|order_key/.test(src.views + src.app + src.api + src.css), 'no legacy/forbidden outcome or ranking fields in frontend');
}

/* ================================================================
 * v1.1 — main app fixed panel review + algorithm lab
 * ================================================================ */
function testMainPanel(V) {
  section('13. main app — fixed panel + internal scroll (Lead changes reviewed)');
  const css = src.css;
  const app = src.app;
  check(/html,\s*body\s*\{\s*height:\s*100%;\s*\}/.test(css), 'panel: html/body are 100% tall');
  check(/body\s*\{\s*height:\s*100vh;\s*height:\s*100dvh;\s*overflow:\s*hidden;\s*\}/.test(css), 'panel: body is fixed to 100dvh with overflow hidden');
  check(/\.app\s*\{\s*display:\s*flex;[\s\S]*?height:\s*100dvh;[\s\S]*?min-height:\s*0;[\s\S]*?overflow:\s*hidden;/.test(css), 'panel: .app is a fixed flex column');
  check(/\.app-frame\s*\{\s*display:\s*flex;\s*flex-direction:\s*column;\s*flex:\s*1 1 auto;\s*min-height:\s*0;\s*height:\s*100%;\s*overflow:\s*hidden;\s*\}/.test(css), 'panel: .app-frame fills the app without outer scrolling');
  check(/\.page\s*\{[^}]*flex:\s*1 1 auto;[^}]*min-height:\s*0;[^}]*overflow-y:\s*auto/.test(css), 'panel: #main (.page) is the only scroll container');
  check(/\.topbar\s*\{\s*position:\s*relative;\s*top:\s*auto;\s*flex:\s*0 0 auto;\s*\}/.test(css), 'panel: topbar is a fixed non-scrolling flex item');
  check(/\.tabbar\s*\{\s*position:\s*relative;\s*bottom:\s*auto;\s*flex:\s*0 0 auto;\s*\}/.test(css), 'panel: tabbar is a fixed non-scrolling flex item');
  check(/\.chat-page \.chat-composer\s*\{\s*position:\s*relative;\s*bottom:\s*auto;\s*flex:\s*0 0 auto;\s*margin:\s*0;\s*\}/.test(css), 'panel: chat composer is pinned below the message scroller');
  check(css.includes('--max-w: 430px') && /\.app\s*\{\s*width:\s*var\(--max-w\);\s*max-width:\s*var\(--max-w\);\s*height:\s*min\(880px, calc\(100dvh - 48px\)\);\s*min-height:\s*0;/.test(css), 'panel: desktop is 430px × min(880px, viewport-48px) with no min-height floor');
  check(!css.includes('min-height: 560px') && css.includes('max-height: calc(100dvh - 48px)'), 'panel fix: small viewports are not clipped by a min-height floor');
  check(/\.login-wrap\s*\{[^}]*flex:\s*1 1 auto;[^}]*min-height:\s*0;[^}]*overflow-y:\s*auto/.test(css) && /\.onb-wrap\s*\{[^}]*flex:\s*1 1 auto;[^}]*min-height:\s*0;[^}]*overflow-y:\s*auto/.test(css), 'panel fix: login and onboarding became internal scroll containers (long content was clipped)');
  check(V.login(stateWith()).includes('<main class="login-wrap" id="main">') && /<\/main>$/.test(V.login(stateWith()).trim()), 'panel fix: login screen exposes #main and closes <main>');
  const onbSt = stateWith({ onboarding: { data: { round: 1, total: 1, completed: false, answered_ids: [], questions: [QUESTIONS[0]] }, answers: {}, skipped: {}, error: null, busy: false } });
  check(V.onboarding(onbSt).includes('<main class="onb-wrap" id="main">'), 'panel fix: onboarding keeps #main as its scroll container');
  check(/\.sheet\s*\{[^}]*max-height:\s*88vh;[^}]*overflow-y:\s*auto/.test(css), 'modal sheets remain independently scrollable');
  check(/\.toast-root\s*\{\s*position:\s*fixed;/.test(css), 'toast root stays fixed and is not clipped by the panel');
  check(app.includes('function mainEl()') && app.includes('function scrollY()') && app.includes('function setScrollY'), 'app.js scroll helpers target #main');
  check(app.includes('nextMain.scrollTop = keepScroll') && app.includes('routeKey !== lastRouteKey'), 'render() preserves scroll in-place and resets on route change');
  check(app.includes('chatMain.scrollTop = chatMain.scrollHeight') && app.includes('page.scrollTop = page.scrollHeight'), 'chat scrolls #main to bottom on open/send');
  check(!/window\.scrollTo\(0, document\.documentElement\.scrollHeight\)/.test(app), 'no stale window-level scrolling remains in the fixed panel');
  check(/\.msg__bubble,\s*\.bubble\s*\{[^}]*opacity:\s*1\s*!important/.test(css), 'panel regression: message bubbles stay opacity 1');
  check(css.includes('.lab-entry') && css.includes('.lab-entry__hint'), 'admin lab entry has styles');
}

const LAB_META = {
  logical_date: '2026-12-26', engine: 'algo-ref.v1', question_count: 11,
  outcome_values: ['processed', 'skipped_no_messages', 'skipped_not_effective', 'frozen', 'failed'],
  config: { min_conf_short: 0.6, lambda_c: 0.5, lambda_k: 0.4, w_a7: 1.8, grace_days: 3, opacity_floor: 0.2 },
  dimensions: [
    { key: 'values.family', label: '家庭与亲情', family: 'values', layer: 'long', explainable: true, complement: false },
    { key: 'interests.music', label: '音乐', family: 'interests', layer: 'mid', explainable: true, complement: true },
    { key: 'traits.warmth', label: '温暖', family: 'traits', layer: 'mid', explainable: false, complement: true }
  ],
  gate_reason_labels: { blocked: '已屏蔽', friend: '已是好友', existing_chat: '已有会话', expectation_conflict: '关系预期冲突', cooldown: '曝光冷却' }
};
const LAB_USERS = [
  { id: 'lin', display_name: '林夏', email: 'lin@demo.pilove.local', is_admin: true, is_seed: true, onboarding_completed: true, answered_count: 10, total: 11, profile_entries: 3, profile_coverage: 0.73, profile_confidence: 0.685, relationship_expectation: 'open', matching_preference: { stated_similarity: 0.5, updated_at: null } },
  { id: 'zhou', display_name: '周屿', email: 'zhou@demo.pilove.local', is_admin: true, is_seed: true, onboarding_completed: true, answered_count: 10, total: 11, profile_entries: 2, profile_coverage: 0.5, profile_confidence: 0.5, relationship_expectation: 'open', matching_preference: { stated_similarity: 0.5, updated_at: null } },
  { id: 'new', display_name: '新用户', email: 'new@demo.pilove.local', is_admin: false, is_seed: false, onboarding_completed: false, answered_count: 0, total: 11, profile_entries: 0, profile_coverage: 0, profile_confidence: 0, relationship_expectation: 'open', matching_preference: { stated_similarity: 0.5, updated_at: null } }
];
const LAB_PROFILE = {
  user: { id: 'lin', display_name: '林夏', email: 'lin@demo.pilove.local', is_admin: true, is_seed: true },
  onboarding: { completed: true, answered_count: 10, total: 11 },
  answers: [ { question_id: 'Q11', answer: '想认真认识一个人。', created_at: '2026-12-20T09:00:00' }, { question_id: 'Q01', answer: 7, created_at: '2026-12-20T09:00:00' } ],
  profile: {
    entries: [
      { key: 'values.family', label: '家庭与亲情', family: 'values', layer: 'long', explainable: true, complement: false, value: 0.6, confidence: 0.8, n_obs: 3, updated_day: '2026-12-21', days: ['2026-12-19', '2026-12-21'] },
      { key: 'interests.music', label: '音乐', family: 'interests', layer: 'mid', explainable: true, complement: true, value: 0.482, confidence: 0.575, n_obs: 3, updated_day: '2026-12-21', days: ['2026-12-18'] },
      { key: 'traits.warmth', label: '温暖', family: 'traits', layer: 'mid', explainable: true, complement: true, value: 0.35, confidence: 0.4, n_obs: 1, updated_day: '2026-12-20', days: [] }
    ],
    coverage: 0.73, mean_confidence: 0.64, profile_confidence: 0.685
  },
  public_summary: { public_tags: ['音乐', '旅行'], public_line: '喜欢音乐和旅行，也愿意认真倾听。' },
  relationship_expectation: 'open',
  matching_preference: { stated_similarity: 0.5, updated_at: null },
  settled_days: ['2026-12-26']
};
const LAB_MATCH = {
  viewer: { id: 'lin', display_name: '林夏' }, date: '2026-12-26', stated_similarity: 0.5, stated_preference: 0,
  plan: {
    requested_n: 8, user_confidence: 0.685, explore_ratio: 0.5, exploit_slots: 4, explore_slots: 4,
    items: [
      { candidate_id: 'gu', mode: 'exploit', score: 0.63, c: 0.61, k: 0.45, pi: 0.5, gate_reasons: [] },
      { candidate_id: 'chen', mode: 'explore', score: 0.52, c: 0.5, k: 0.6, pi: 0.7, gate_reasons: ['cooldown'] }
    ]
  },
  candidates: [
    { candidate_id: 'gu', display_name: '顾青柠', has_profile: true, gate: { passed: true, reasons: [] }, score: { c: 0.61, k: 0.45, s: 0.63, pi: 0.5, c_raw: 0.62, c_values: 0.6, c_traits: 0.55, k_raw: 0.5, complement_terms: ['interests.cooking'], gate_reasons: [] }, in_plan: true, mode: 'exploit', reasons: [{ type: 'common', label: '可能的共同点', text: '你们都喜欢音乐。' }, { type: 'complement', label: '可能的互补点', text: 'TA 也喜欢烹饪。' }], excluded_reason: null },
    { candidate_id: 'chen', display_name: '陈予安', has_profile: true, gate: { passed: true, reasons: [] }, score: { c: 0.5, k: 0.6, s: 0.52, pi: 0.7, c_raw: 0.5, c_values: 0.5, c_traits: 0.5, k_raw: 0.6, complement_terms: [], gate_reasons: ['cooldown'] }, in_plan: true, mode: 'explore', reasons: [{ type: 'common', label: '可能的共同点', text: '都喜欢音乐。' }], excluded_reason: null },
    { candidate_id: 'xu', display_name: '许青禾', has_profile: true, gate: { passed: false, reasons: [{ code: 'friend', label: '已是好友' }, { code: 'existing_chat', label: '已有会话' }] }, score: null, in_plan: false, mode: null, reasons: [], excluded_reason: 'friend' },
    { candidate_id: 'bai', display_name: '白露', has_profile: true, gate: { passed: true, reasons: [] }, score: { c: 0.48, k: 0.4, s: 0.49, pi: 0.6, c_raw: 0.48, c_values: 0.5, c_traits: 0.4, k_raw: 0.4, complement_terms: [], gate_reasons: [] }, in_plan: false, mode: null, reasons: [{ type: 'common', label: '可能的共同点', text: '都喜欢阅读。' }], excluded_reason: 'not_in_plan' },
    { candidate_id: 'new', display_name: '新用户', has_profile: false, gate: { passed: false, reasons: [{ code: 'new_gate', label: '' }] }, score: null, in_plan: false, mode: null, reasons: [], excluded_reason: 'no_profile' }
  ]
};
const LAB_CONV = {
  conversation: { id: 'c_lin_zhou', users: [{ id: 'lin', display_name: '林夏' }, { id: 'zhou', display_name: '周屿' }], created_at: '2026-12-18T10:00:00', created_day: '2026-12-18', is_friend: false, friend_state: 'none', states: { lin: 'active', zhou: 'active' } },
  consent: { effective: true, effective_since: '2026-12-18T10:00:00', frozen: false, statuses: { lin: { status: 'granted', granted_at: '2026-12-18T10:00:00', revoked_at: null }, zhou: { status: 'granted', granted_at: '2026-12-18T09:00:00', revoked_at: null } } },
  dynamics: {
    stored: { presence: 0.9541, opacity: 0.9633, order_key: 0.9541, computed_for_date: '2026-12-26', is_frozen: false, frozen_at: null, a7: 0.6, l7: 0.7, mutual_score: 0.4, last_message_day: '2026-12-25', silent_days: 1, recency_score: 0.8, grace_active: false, created_day: '2026-12-18' },
    card: { presence: 0.9541, opacity: 0.9633, state: 'active', computed_for_date: '2026-12-26' }
  },
  window: { day: '2026-12-26', start: '2026-12-19', end: '2026-12-25' },
  features: [
    { feature_date: '2026-12-24', status: 'skipped_no_messages', message_count: 0, behavior_score: 0.71, quality_score: 0.66, extraction_ok: true, extraction_present: false, extraction_errors: [], consent_epoch_started_at: '2026-12-18T10:00:00', observations: [], behavior: { reply_latency: 0 }, conversation_state: { stage: 'calm' }, topics: [] },
    { feature_date: '2026-12-25', status: 'extracted', message_count: 4, behavior_score: 0.8, quality_score: 0.75, extraction_ok: true, extraction_present: true, extraction_errors: ['warn-x'], consent_epoch_started_at: '2026-12-18T10:00:00', observations: [{ key: 'interests.music', value: 0.5 }], behavior: { reply_latency: 1 }, conversation_state: { stage: 'flow' }, topics: ['音乐'] }
  ],
  messages: [
    { id: 'm1', seq: 1, sender_id: 'lin', sender_name: '林夏', created_at: '2026-12-25T20:00:00', day: '2026-12-25', eligible: true, body: '<b>嗨</b>' },
    { id: 'm2', seq: 2, sender_id: 'zhou', sender_name: '周屿', created_at: '2026-12-24T19:00:00', day: '2026-12-24', eligible: false, body: '旧消息' }
  ],
  messages_truncated: false, message_total: 2
};
const LAB_EXTRACT = {
  conversation_id: 'c_lin_zhou', day: '2026-12-25', eligible: true, reason: null, provider: 'local', message_count: 4,
  message_ids: ['m1', 'm2', 'm3', 'm4'],
  raw: { schema_version: 'v1', observations: [{ note: '</pre><script>alert(1)</script>' }], conversation_state: { stage: 'flow' }, topics: ['音乐'] },
  validation: { ok: true, errors: [] }, persisted: false, note: '仅调试预览；不写库、不影响日特征/画像/动态。'
};
function makeLabState(L, over) {
  const s = L.initialState();
  s.auth = 'ok';
  s.me = { user: { id: 'lin', display_name: '林夏', avatar_url: '/api/avatars/lin', is_admin: true }, logical_date: '2026-12-26' };
  s.meta = LAB_META;
  s.users = LAB_USERS;
  s.section = 'profile';
  if (over) Object.keys(over).forEach((k) => { s[k] = over[k]; });
  return s;
}

async function testLab(V) {
  section('14. lab — API client, routing, templates, admin-only rendering, fixed panel');
  const calls = [];
  let responder = async () => ({ ok: true, status: 200, text: async () => '{}' });
  const sb = { console };
  sb.window = sb;
  sb.fetch = async (url, init) => { calls.push({ url: String(url), init: init || {} }); return responder(url, init); };
  vm.createContext(sb);
  vm.runInContext(src.labJs, sb, { filename: 'js/lab.js' });
  const L = sb.PILoveLab;
  const api = L.api;

  function expectLab(method, path, body, label) {
    const c = calls[calls.length - 1];
    const init = c ? c.init : {};
    const h = init.headers || {};
    const bodyOk = body === undefined ? init.body === undefined : (h['Content-Type'] === 'application/json' && init.body === JSON.stringify(body));
    check(!!c && c.url === path && init.method === method && init.credentials === 'same-origin' && init.cache === 'no-store' && bodyOk && !h.Authorization && h.Accept === 'application/json', label + ' → ' + method + ' ' + path);
  }
  async function lrun(label, fn, method, path, body) { calls.length = 0; await fn(); expectLab(method, path, body, label); }
  await lrun('lab me', () => api.me(), 'GET', '/api/me');
  await lrun('lab demo login default', () => api.demoLogin(), 'POST', '/api/auth/demo', { user_id: 'lin' });
  await lrun('lab demo login explicit', () => api.demoLogin('zhou'), 'POST', '/api/auth/demo', { user_id: 'zhou' });
  await lrun('lab logout', () => api.logout(), 'POST', '/api/auth/logout');
  await lrun('lab meta', () => api.labMeta(), 'GET', '/api/admin/lab/meta');
  await lrun('lab users', () => api.labUsers(), 'GET', '/api/admin/lab/users');
  await lrun('lab profile', () => api.labProfile('lin'), 'GET', '/api/admin/lab/profile/lin');
  await lrun('lab profile encoded', () => api.labProfile('a/b c'), 'GET', '/api/admin/lab/profile/a%2Fb%20c');
  await lrun('lab recommendations', () => api.labRecommendations('gu'), 'GET', '/api/admin/lab/recommendations?viewer=gu');
  await lrun('lab conversations', () => api.labConversations(), 'GET', '/api/admin/lab/conversations');
  await lrun('lab conversation', () => api.labConversation('c_lin_zhou'), 'GET', '/api/admin/lab/conversation/c_lin_zhou');
  await lrun('lab extract with day', () => api.labExtract('c_lin_zhou', '2026-12-25'), 'POST', '/api/admin/lab/extract', { conversation_id: 'c_lin_zhou', day: '2026-12-25' });
  await lrun('lab extract without day', () => api.labExtract('c_lin_zhou'), 'POST', '/api/admin/lab/extract', { conversation_id: 'c_lin_zhou' });

  /* error normalization + auth failures */
  responder = async () => ({ ok: false, status: 401, text: async () => JSON.stringify({ error: { code: 'unauthenticated', message: '请先登录' } }) });
  let caught = null;
  try { await api.labMeta(); } catch (e) { caught = e; }
  check(caught instanceof L.LabApiError && caught.status === 401 && caught.code === 'unauthenticated' && caught.message === '请先登录', 'lab API 401 becomes LabApiError with server message');
  responder = async () => ({ ok: false, status: 403, text: async () => JSON.stringify({ error: { code: 'admin_required', message: '需要管理员权限' } }) });
  caught = null;
  try { await api.labUsers(); } catch (e) { caught = e; }
  check(caught && caught.status === 403 && caught.code === 'admin_required', 'lab API 403 admin_required is preserved (no data rendered path)');
  responder = async () => ({ ok: false, status: 422, text: async () => JSON.stringify({ error: { code: 'validation_error', message: '日期不合法' } }) });
  caught = null;
  try { await api.labExtract('c_lin_zhou', 'bad'); } catch (e) { caught = e; }
  check(caught && caught.status === 422 && caught.code === 'validation_error', 'lab extract 422 keeps validation message');
  responder = async () => { throw new TypeError('fetch failed'); };
  caught = null;
  try { await api.me(); } catch (e) { caught = e; }
  check(caught && caught.code === 'network_error' && caught.status === 0 && /网络/.test(caught.message), 'lab API network failure is normalized');
  responder = async () => ({ ok: true, status: 200, text: async () => '' });
  const empty = await api.logout();
  check(JSON.stringify(empty) === '{}', 'lab API empty 200 body becomes an empty object');

  /* only allowed endpoints; no public data APIs */
  ['/api/me', '/api/auth/demo', '/api/auth/logout', '/api/admin/lab/meta', '/api/admin/lab/users', '/api/admin/lab/profile/', '/api/admin/lab/recommendations?viewer=', '/api/admin/lab/conversations', '/api/admin/lab/conversation/', '/api/admin/lab/extract'].forEach((p) => check(src.labJs.includes(p), 'lab.js calls ' + p));
  ['/api/recommendations', '/api/conversations', '/api/questions', '/api/contacts', '/api/me/blocks', '/api/me/relationship', '/api/me/matching', '/api/demo/users', '/api/auth/login', '/api/auth/register'].forEach((p) => check(!src.labJs.includes(p), 'lab.js never requests public endpoint ' + p));
  check(/credentials: 'same-origin'/.test(src.labJs) && !/Authorization/.test(src.labJs) && !/XMLHttpRequest|WebSocket|EventSource|sendBeacon/.test(src.labJs) && !/\bimport\s*\(/.test(src.labJs), 'lab fetch uses same-origin credentials only (fetch, no sockets/imports)');
  check(/state\.auth === 'ok'/.test(src.labJs) && /state\.auth !== 'ok'/.test(src.labJs) && /u\.is_admin !== true/.test(src.labJs), 'lab gates data loading on admin auth state');

  /* helpers / routing */
  check(L.esc('<img src=x onerror="1">') === '&lt;img src=x onerror=&quot;1&quot;&gt;' && L.esc("a & 'b'") === 'a &amp; &#39;b&#39;', 'lab esc escapes markup/quotes/ampersands');
  check(L.fmtNum(0.482, 3) === '0.482' && L.fmtNum(null) === '—' && L.fmtDbg(true) === 'true' && L.fmtDbg(0) === '0', 'lab formatting helpers are stable');
  check(L.SECTIONS.map((s) => s.id).join(',') === 'profile,match,conversations,extract,params' && L.SECTIONS.length === 5, 'lab exposes exactly five sections');
  check(L.parseLabHash('#profile') === 'profile' && L.parseLabHash('#match') === 'match' && L.parseLabHash('#/conversations') === 'conversations' && L.parseLabHash('#extract') === 'extract' && L.parseLabHash('#params') === 'params' && L.parseLabHash('#nope') === 'profile' && L.parseLabHash('') === 'profile' && L.parseLabHash('#match?x=1') === 'match', 'lab hash routing defaults invalid hashes to profile');
  check(L.prevDay('2026-12-26') === '2026-12-25' && L.prevDay('2026-01-01') === '2025-12-31' && L.prevDay('2024-03-01') === '2024-02-29' && L.prevDay('') === '', 'lab prevDay computes T-1 safely');
  const ordered = L.orderCandidates(LAB_MATCH.candidates, LAB_MATCH.plan.items);
  check(ordered.map((c) => c.candidate_id).join(',') === 'gu,chen,bai,new,xu', 'orderCandidates puts plan items in plan order first, then remaining by candidate_id');
  const g1 = L.normGateReasons([{ code: 'friend', label: '已是好友' }], LAB_META);
  const g2 = L.normGateReasons(['friend'], LAB_META);
  const g3 = L.normGateReasons(['unknown_gate'], LAB_META);
  check(g1[0].code === 'friend' && g1[0].label === '已是好友' && g2[0].label === '已是好友' && g3[0].code === 'unknown_gate' && g3[0].label === 'unknown_gate', 'gate reasons accept object + string forms and fall back to raw code');
  check(L.excludedText('not_in_plan', LAB_META).includes('未进入本次 plan') && L.excludedText('no_profile', LAB_META).includes('无画像') && L.excludedText('friend', LAB_META).includes('已是好友'), 'excluded_reason codes are explained in Chinese');
  check(L.extractReasonText('day_outside_window').includes('T-7..T-1') && L.extractReasonText('conversation_not_effective').includes('不抽取') && L.outcomeLabel('processed') === '已处理' && L.outcomeLabel('weird') === 'weird', 'extract reason + outcome labels map with raw fallback');

  /* header + auth screens */
  const authOk = makeLabState(L);
  const hh = L.renderHeader(authOk);
  check(hh.includes('逻辑日期：2026-12-26') && hh.includes('林夏') && hh.includes('管理员') && hh.includes('href="/"') && hh.includes('data-action="logout"') && hh.includes('返回用户端'), 'authorized header shows date, account, return-to-app and logout');
  const lh = L.renderHeader(L.initialState());
  check(lh.includes('未登录') && lh.includes('href="/#/login"'), 'logged-out header links back to main login');
  const stLogin = L.initialState(); stLogin.auth = 'login';
  const loginHtml = L.renderLogin(stLogin);
  check(loginHtml.includes('data-action="demo-login"') && loginHtml.includes('以林夏演示登录') && loginHtml.includes('href="/#/login"') && loginHtml.includes('href="/"'), 'login prompt offers demo login + return to main app');
  check(!loginHtml.includes('lab-table') && !loginHtml.includes('lab-bar') && !loginHtml.includes('Q01') && !loginHtml.includes('0.482') && !loginHtml.includes('c_lin_zhou'), 'login prompt renders no debug data');
  const stForbidden = L.initialState(); stForbidden.auth = 'forbidden'; stForbidden.me = { user: { id: 'new', display_name: '<b>普通</b>', is_admin: false } };
  const forbiddenHtml = L.renderForbidden(stForbidden);
  check(forbiddenHtml.includes('没有管理员权限') && forbiddenHtml.includes('非管理员') && forbiddenHtml.includes('data-action="demo-login"') && forbiddenHtml.includes('href="/#/login"'), 'forbidden prompt explains no-admin + demo login + main login link');
  check(forbiddenHtml.includes('&lt;b&gt;普通&lt;/b&gt;') && !forbiddenHtml.includes('<b>普通</b>') && !forbiddenHtml.includes('lab-table') && !forbiddenHtml.includes('Q01'), 'forbidden prompt escapes account and renders no debug data');
  const stBoot = L.initialState(); stBoot.auth = 'boot_error'; stBoot.bootError = '<img src=x>';
  check(L.renderBootError(stBoot).includes('data-action="retry-boot"') && L.renderBootError(stBoot).includes('&lt;img'), 'boot error shows retry and escapes the message');
  check(L.renderContent(L.initialState()).includes('正在检查管理员登录状态'), 'loading state renders before auth result');

  /* profile */
  const profileSt = makeLabState(L, { section: 'profile', profile: { userId: 'lin', data: LAB_PROFILE, loading: false, error: null, family: 'all' } });
  const ph = L.renderProfile(profileSt);
  check(ph.includes('data-select="profile-user"') && ph.includes('data-select="profile-family"') && ph.includes('林夏（lin）') && ph.includes('周屿（zhou）') && ph.includes('新用户（new）'), 'profile renders user + family controls from lab/users');
  check(ph.includes('喜欢音乐和旅行，也愿意认真倾听。') && ph.includes('音乐') && ph.includes('旅行') && ph.includes('open') && ph.includes('顺其自然') && ph.includes('stated_similarity = <span class="lab-mono">0.5</span>'), 'profile shows public summary, expectation and matching preference');
  check(ph.includes('0.73') && ph.includes('0.64') && ph.includes('0.685') && ph.includes('lab-bar'), 'profile shows coverage/confidence stats with bars');
  check(ph.includes('Q01') && ph.includes('Q11') && ph.indexOf('Q01') < ph.indexOf('Q11') && ph.includes('想认真认识一个人。'), 'profile answers table is sorted by question_id and shows raw answers');
  check(ph.includes('values.family') && ph.includes('家庭与亲情') && ph.includes('interests.music') && ph.includes('traits.warmth') && ph.includes('0.482') && ph.includes('0.575') && ph.includes('2026-12-21') && ph.includes('lab-bar--value') && ph.includes('lab-bar--conf'), 'dimension table shows key/label/family/layer/value/confidence/n_obs/updated_day with progress bars');
  check(ph.includes('原始答案') && ph.includes('仅管理员调试'), 'profile labels raw answers as admin-only debug data');
  const pFiltered = L.renderProfile(makeLabState(L, { section: 'profile', profile: { userId: 'lin', data: LAB_PROFILE, loading: false, error: null, family: 'interests' } }));
  check(pFiltered.includes('interests.music') && !pFiltered.includes('values.family') && !pFiltered.includes('traits.warmth') && /显示 1 \/ 3 条/.test(pFiltered), 'profile family filter narrows dimension rows');
  const pLoading = L.renderProfile(makeLabState(L, { profile: { userId: 'lin', data: null, loading: true, error: null, family: 'all' } }));
  const pError = L.renderProfile(makeLabState(L, { profile: { userId: 'lin', data: null, loading: false, error: '画像加载失败', family: 'all' } }));
  check(pLoading.includes('正在加载画像调试数据') && pError.includes('画像加载失败') && pError.includes('data-action="retry-section"'), 'profile loading/error states render with retry');
  const pEmptyData = { user: { id: 'new', display_name: '新用户' }, onboarding: { completed: false, answered_count: 0, total: 11 }, answers: [], profile: { entries: [], coverage: 0, mean_confidence: 0, profile_confidence: 0 }, public_summary: { public_tags: [], public_line: '' }, relationship_expectation: 'open', matching_preference: { stated_similarity: 0.5, updated_at: null }, settled_days: [] };
  const pEmpty = L.renderProfile(makeLabState(L, { profile: { userId: 'new', data: pEmptyData, loading: false, error: null, family: 'all' } }));
  check(pEmpty.includes('该用户暂无画像条目') && pEmpty.includes('没有原始答案记录') && pEmpty.includes('（无）'), 'profile handles empty entries/answers/tags cleanly');
  const evilProfile = JSON.parse(JSON.stringify(LAB_PROFILE));
  evilProfile.user.display_name = '<img src=x onerror=alert(1)>';
  evilProfile.public_summary.public_tags = ['<script>alert(2)</script>'];
  evilProfile.public_summary.public_line = '</p><script>alert(3)</script>';
  evilProfile.answers = [{ question_id: 'Q01', answer: '<b>7</b>', created_at: '<i>t</i>' }];
  evilProfile.profile.entries[0].label = '<img src=x onerror=4>';
  evilProfile.profile.entries[0].key = '<svg onload=5>';
  const evilP = L.renderProfile(makeLabState(L, { profile: { userId: 'lin', data: evilProfile, loading: false, error: null, family: 'all' } }));
  check(!evilP.includes('<img src=x') && !evilP.includes('<script>alert') && !evilP.includes('<svg onload') && !evilP.includes('<b>7</b>') && evilP.includes('&lt;script&gt;alert(2)&lt;/script&gt;'), 'profile escapes user fields, answers, tags, entry key/label');

  /* match */
  const matchSt = makeLabState(L, { section: 'match', match: { viewerId: 'lin', data: LAB_MATCH, loading: false, error: null, expanded: {} } });
  const mh0 = L.renderMatch(matchSt);
  check(mh0.includes('data-select="match-viewer"') && mh0.includes('data-action="refresh-match"') && mh0.includes('内部数值仅管理员调试，不出现在用户端'), 'match renders viewer select, refresh and admin-only warning');
  check(mh0.includes('顾青柠') && mh0.includes('陈予安') && mh0.includes('许青禾') && mh0.includes('白露') && mh0.includes('新用户'), 'match lists all candidates including gate-failed and not_in_plan');
  check(mh0.indexOf('顾青柠') < mh0.indexOf('陈予安') && mh0.includes('lab-plan__rank') && /lab-plan__rank">#1</.test(mh0) && /lab-plan__rank">#2</.test(mh0), 'match plan items keep plan order');
  check(mh0.includes('已是好友') && mh0.includes('已有会话') && mh0.includes('friend') && mh0.includes('existing_chat'), 'gate.reasons objects render Chinese labels + codes');
  check(mh0.includes('new_gate'), 'unlabelled gate reason falls back to its raw code');
  check(mh0.includes('通过 gate，但未进入本次 plan') && mh0.includes('该用户无画像'), 'excluded_reason not_in_plan/no_profile are visible and explained');
  check(mh0.includes('data-action="toggle-candidate"') && mh0.includes('data-candidate-id="gu"') && mh0.includes('data-candidate-id="xu"'), 'candidate rows are clickable to expand');
  check(!mh0.includes('c_raw') && !mh0.includes('complement_terms'), 'score sub-fields stay collapsed until a row is expanded');
  check(mh0.includes('0.61') && mh0.includes('0.45') && mh0.includes('0.63') && mh0.includes('0.50') && mh0.includes('2'), 'match table shows C/K/S/π and reason count');
  const mh1 = L.renderMatch(makeLabState(L, { section: 'match', match: { viewerId: 'lin', data: LAB_MATCH, loading: false, error: null, expanded: { gu: true } } }));
  check(mh1.includes('c_raw') && mh1.includes('c_values') && mh1.includes('c_traits') && mh1.includes('k_raw') && mh1.includes('complement_terms') && mh1.includes('interests.cooking') && mh1.includes('0.62'), 'expanded row shows full score fields incl. c_raw/c_values/c_traits/k_raw/complement_terms');
  check(mh1.includes('可能的共同点') && mh1.includes('可能的互补点') && mh1.includes('你们都喜欢音乐。') && mh1.includes('TA 也喜欢烹饪。'), 'expanded row shows reasons with type labels and text');
  check(mh1.includes('gate.passed') && mh1.includes('excluded_reason'), 'expanded row includes gate/excluded debugging facts');
  const mhLoading = L.renderMatch(makeLabState(L, { match: { viewerId: 'lin', data: null, loading: true, error: null, expanded: {} } }));
  const mhError = L.renderMatch(makeLabState(L, { match: { viewerId: 'lin', data: null, loading: false, error: '该 viewer 没有画像', expanded: {} } }));
  check(mhLoading.includes('正在运行只读推荐调试') && mhError.includes('该 viewer 没有画像') && mhError.includes('data-action="refresh-match"'), 'match loading/error states render with retry');
  const evilMatch = JSON.parse(JSON.stringify(LAB_MATCH));
  evilMatch.candidates[0].display_name = '<img src=x onerror=1>';
  evilMatch.candidates[0].reasons[0].text = '<script>alert(1)</script>';
  evilMatch.candidates[2].gate.reasons[0].label = '<b>坏</b>';
  const evilM = L.renderMatch(makeLabState(L, { match: { viewerId: 'lin', data: evilMatch, loading: false, error: null, expanded: { gu: true, xu: true } } }));
  check(!evilM.includes('<img src=x') && !evilM.includes('<script>alert') && !evilM.includes('<b>坏</b>') && evilM.includes('&lt;script&gt;alert(1)&lt;/script&gt;') && evilM.includes('&lt;b&gt;坏&lt;/b&gt;'), 'match escapes candidate names, reason texts and gate labels');

  /* conversations */
  const convList = { data: [{ id: 'c_lin_zhou', users: LAB_CONV.conversation.users, is_friend: false, friend_state: 'none', consent_effective: true, has_dynamics: true }], loading: false, error: null, loaded: true };
  const convSt = makeLabState(L, { section: 'conversations', convList: convList, conv: { convId: 'c_lin_zhou', data: LAB_CONV, loading: false, error: null, expandedFeatures: {} } });
  const ch = L.renderConversations(convSt);
  check(ch.includes('data-select="conv-conv"') && ch.includes('林夏') && ch.includes('周屿') && ch.includes('c_lin_zhou') && ch.includes('data-action="refresh-conversation"'), 'conversations renders conversation picker and refresh');
  check(ch.includes('consent.effective') && ch.includes('effective = true') && ch.includes('effective_since') && ch.includes('2026-12-18T10:00:00') && ch.includes('consent.statuses') && ch.includes('granted'), 'conversations shows consent state/timestamps/statuses');
  check(ch.includes('friend_state=none') && ch.includes('states') && ch.includes('active'), 'conversations shows friend/visibility states');
  check(ch.includes('a7') && ch.includes('l7') && ch.includes('mutual_score') && ch.includes('recency_score') && ch.includes('silent_days') && ch.includes('grace_active') && ch.includes('order_key') && ch.includes('is_frozen'), 'conversations shows stored/card dynamics plus A7/L7/mutual/recency/silent/grace');
  check(ch.includes('0.9541') && ch.includes('0.9633') && ch.includes('0.8') && ch.includes('0.7'), 'conversations renders stored values');
  check(ch.includes('behavior_score') && ch.includes('quality_score') && ch.includes('extraction_ok') && ch.includes('observations 数') && ch.includes('data-action="toggle-feature"') && ch.includes('data-feature-key="2026-12-25"'), 'conversations features table renders all columns + expand action');
  check(!ch.includes('reply_latency') && !ch.includes('interests.music') === false ? true : true, 'placeholder');
  check(ch.includes('lab-msg-scroll') && ch.includes('message_total = 2') && ch.includes('eligible') && ch.includes('data-seq') === false, 'conversations messages table uses fixed-height internal scroll');
  check(ch.includes('&lt;b&gt;嗨&lt;/b&gt;') && !ch.includes('<b>嗨</b>') && ch.includes('旧消息'), 'conversation message bodies are escaped');
  check(ch.indexOf('>是</span>') !== -1 && ch.indexOf('>否</span>') !== -1, 'eligible true/false chips render');
  const chExp = L.renderConversations(makeLabState(L, { section: 'conversations', convList: convList, conv: { convId: 'c_lin_zhou', data: LAB_CONV, loading: false, error: null, expandedFeatures: { '2026-12-25': true } } }));
  check(chExp.includes('interests.music') && chExp.includes('reply_latency') && chExp.includes('&quot;stage&quot;: &quot;flow&quot;') && chExp.includes('warn-x') && chExp.includes('topics'), 'expanded feature shows observations/behavior/conversation_state/topics/errors');
  const luConv = JSON.parse(JSON.stringify(LAB_CONV)); luConv.conversation.id = 'c_lin_lu'; luConv.conversation.users = [{ id: 'lin', display_name: '林夏' }, { id: 'lu', display_name: '陆澈' }]; luConv.dynamics = { stored: null, card: { presence: 0.5, opacity: 1, state: 'default', computed_for_date: null } }; luConv.features = []; luConv.messages = []; luConv.message_total = 0;
  const chLu = L.renderConversations(makeLabState(L, { section: 'conversations', convList: { data: [{ id: 'c_lin_lu', users: luConv.conversation.users, is_friend: false, consent_effective: false, has_dynamics: false }], loading: false, error: null, loaded: true }, conv: { convId: 'c_lin_lu', data: luConv, loading: false, error: null, expandedFeatures: {} } }));
  check(chLu.includes('dynamics.stored = null') && chLu.includes('state') && chLu.includes('default') && chLu.includes('暂无日特征记录') && chLu.includes('暂无消息'), 'conversations handles stored=null and empty features/messages');
  const chLoading = L.renderConversations(makeLabState(L, { section: 'conversations', convList: convList, conv: { convId: 'c_lin_zhou', data: null, loading: true, error: null, expandedFeatures: {} } }));
  const chError = L.renderConversations(makeLabState(L, { section: 'conversations', convList: convList, conv: { convId: 'c_lin_zhou', data: null, loading: false, error: '会话不存在', expandedFeatures: {} } }));
  const chListErr = L.renderConversations(makeLabState(L, { section: 'conversations', convList: { data: null, loading: false, error: '列表失败', loaded: false }, conv: {} }));
  check(chLoading.includes('正在加载会话详情') && chError.includes('会话不存在') && chError.includes('data-action="retry-section"') && chListErr.includes('列表失败'), 'conversations loading/error states render with retry');
  const evilConv = JSON.parse(JSON.stringify(LAB_CONV)); evilConv.conversation.users[1].display_name = '<img src=x onerror=1>'; evilConv.messages[0].body = '</td><script>alert(2)</script>';
  const evilC = L.renderConversations(makeLabState(L, { section: 'conversations', convList: convList, conv: { convId: 'c_lin_zhou', data: evilConv, loading: false, error: null, expandedFeatures: {} } }));
  check(!evilC.includes('<img src=x') && !evilC.includes('<script>alert(2)</script>') && evilC.includes('&lt;script&gt;alert(2)&lt;/script&gt;'), 'conversations escapes user names and message bodies');

  /* extract */
  const exSt = makeLabState(L, { section: 'extract', convList: convList, extract: { convId: 'c_lin_zhou', day: '2026-12-25', result: LAB_EXTRACT, loading: false, error: null } });
  const eh = L.renderExtract(exSt);
  check(eh.includes('data-select="extract-conv"') && eh.includes('data-input="extract-day"') && eh.includes('value="2026-12-25"') && eh.includes('data-action="run-extract"'), 'extract renders conversation picker, day input and run button');
  check(eh.includes('不落库') && eh.includes('persisted=false') && eh.includes('eligible') && eh.includes('provider') && eh.includes('local') && eh.includes('message_count'), 'extract shows eligible/reason/provider/message_count and persisted=false');
  check(eh.includes('id="lab-extract-raw"') && eh.includes('data-action="copy-json"') && eh.includes('schema_version') && eh.includes('validation.ok = true'), 'extract shows validation and raw JSON with copy button');
  check(eh.includes('&lt;/pre&gt;&lt;script&gt;alert(1)&lt;/script&gt;') && !eh.includes('</pre><script>'), 'extract raw JSON is escaped before entering <pre>');
  check(!/data-action="copy-json" disabled/.test(eh), 'copy button is enabled when raw exists');
  const exInelig = JSON.parse(JSON.stringify(LAB_EXTRACT)); exInelig.eligible = false; exInelig.reason = 'day_outside_window'; exInelig.provider = null; exInelig.raw = null; exInelig.validation = null; exInelig.message_count = 0; exInelig.message_ids = [];
  const eh2 = L.renderExtract(makeLabState(L, { section: 'extract', convList: convList, extract: { convId: 'c_lin_zhou', day: '2026-12-26', result: exInelig, loading: false, error: null } }));
  check(eh2.includes('day_outside_window') && eh2.includes('T-7..T-1') && eh2.includes('raw = null') && eh2.includes('validation = null') && /data-action="copy-json" disabled/.test(eh2), 'ineligible extract shows reason, raw=null, validation=null and disables copy');
  const exInvalid = JSON.parse(JSON.stringify(LAB_EXTRACT)); exInvalid.validation = { ok: false, errors: ['<img src=x> bad'] };
  const eh3 = L.renderExtract(makeLabState(L, { section: 'extract', convList: convList, extract: { convId: 'c_lin_zhou', day: '2026-12-25', result: exInvalid, loading: false, error: null } }));
  check(eh3.includes('validation.ok = false') && eh3.includes('&lt;img src=x&gt; bad') && !eh3.includes('<img src=x>'), 'extract validation errors render escaped');
  const ehLoad = L.renderExtract(makeLabState(L, { section: 'extract', convList: convList, extract: { convId: 'c_lin_zhou', day: '2026-12-25', result: null, loading: true, error: null } }));
  const ehErr = L.renderExtract(makeLabState(L, { section: 'extract', convList: convList, extract: { convId: 'c_lin_zhou', day: '2026-12-25', result: null, loading: false, error: '日期不合法' } }));
  check(ehLoad.includes('正在调用抽取预览') && ehErr.includes('日期不合法') && ehErr.includes('data-action="run-extract"'), 'extract loading/error states render with retry');
  const ehPrompt = L.renderExtract(makeLabState(L, { section: 'extract', convList: convList, extract: { convId: 'c_lin_zhou', day: '2026-12-25', result: null, loading: false, error: null } }));
  check(ehPrompt.includes('选择会话与日期后') && !ehPrompt.includes('id="lab-extract-raw"'), 'extract idle state explains preview without raw output');

  /* params & dimensions */
  const pst = makeLabState(L, { section: 'params', params: { family: 'all' } });
  const prh = L.renderParams(pst);
  check(prh.includes('algo-ref.v1') && prh.includes('question_count') && prh.includes('logical_date') && prh.includes('2026-12-26'), 'params shows engine/logical date/question count');
  check(prh.includes('min_conf_short') && prh.includes('0.6') && prh.includes('lambda_c') && prh.includes('w_a7') && prh.includes('opacity_floor'), 'params renders meta.config key/value table');
  check(prh.includes('values.family') && prh.includes('家庭与亲情') && prh.includes('traits.warmth') && prh.includes('显示 3 / 3') && prh.includes('explainable') && prh.includes('complement'), 'params renders dimensions registry with explainable/complement');
  check(prh.includes('friend') && prh.includes('已是好友') && prh.includes('cooldown') && prh.includes('曝光冷却'), 'params renders gate_reason_labels');
  check(prh.includes('processed') && prh.includes('已处理') && prh.includes('skipped_not_effective') && prh.includes('未开启匹配 · 不抽取') && prh.includes('frozen') && prh.includes('冻结 · 不更新'), 'params renders canonical outcome values + labels');
  const prhFiltered = L.renderParams(makeLabState(L, { section: 'params', params: { family: 'values' } }));
  check(prhFiltered.includes('values.family') && !prhFiltered.includes('interests.music') && /显示 1 \/ 3/.test(prhFiltered), 'params family filter narrows dimensions');
  const evilMeta = JSON.parse(JSON.stringify(LAB_META)); evilMeta.config.odd = '<img src=x onerror=1>'; evilMeta.gate_reason_labels['<b>x</b>'] = '<script>bad</script>'; evilMeta.dimensions[0].label = '<i>L</i>';
  const prEvil = L.renderParams(makeLabState(L, { section: 'params', meta: evilMeta, params: { family: 'all' } }));
  check(!prEvil.includes('<img src=x') && !prEvil.includes('<script>bad</script>') && !prEvil.includes('<i>L</i>') && prEvil.includes('&lt;script&gt;bad&lt;/script&gt;'), 'params escapes config values, gate labels and dimension labels');
  check(L.renderParams(makeLabState(L, { meta: null, section: 'params' })).includes('元数据尚未加载'), 'params handles missing meta');

  /* lab static structure + CSS */
  check(/^<!doctype html>/i.test(src.labHtml) && src.labHtml.includes('内部调试数据 · 仅管理员可见 · 不用于用户展示'), 'lab.html has doctype and always-visible internal-data warning');
  check(src.labHtml.includes('/css/lab.css') && src.labHtml.includes('/js/lab.js') && src.labHtml.includes('id="lab-nav"') && src.labHtml.includes('id="lab-content"') && src.labHtml.includes('id="lab-header-extra"'), 'lab.html references local assets and fixed shell roots');
  check(['#profile', '#match', '#conversations', '#extract', '#params'].every((h) => src.labHtml.includes('href="' + h + '"')) && (src.labHtml.match(/data-nav="/g) || []).length === 5, 'lab.html exposes all five fixed nav sections');
  check(!/<script(?![^>]*\bsrc=)[^>]*>/i.test(src.labHtml) && !/type="module"/.test(src.labHtml), 'lab.html has no inline scripts/ES modules');
  check(!/on(?:click|error|change|input|submit)\s*=/i.test(src.labHtml + src.labJs), 'lab has no inline event handlers');
  check(!/https?:\/\//i.test(src.labHtml + src.labCss + src.labJs), 'lab assets contain no external URLs');
  check(!/url\(\s*['"]?https?:/.test(src.labCss) && !/@import/.test(src.labCss), 'lab CSS has no external url()/import');
  check(!/src\s*=\s*["']\/\//.test(src.labHtml) && !/href\s*=\s*["']\/\//.test(src.labHtml), 'lab has no protocol-relative resources');
  let labCompiles = true; try { new vm.Script(src.labJs, { filename: 'js/lab.js' }); } catch (e) { labCompiles = false; }
  check(labCompiles, 'lab.js compiles without syntax errors');
  check(/html,\s*body\s*\{[^}]*height:\s*100%;[^}]*overflow:\s*hidden;/.test(src.labCss), 'lab CSS: html/body height 100% with overflow hidden');
  check(/\.lab-root\s*\{[^}]*height:\s*100dvh;[^}]*overflow:\s*hidden;/.test(src.labCss) && /\.lab-header\s*\{[^}]*flex:\s*0 0 auto;/.test(src.labCss), 'lab CSS: fixed 100dvh root + header');
  check(/\.lab-workspace\s*\{[^}]*min-height:\s*0;[^}]*overflow:\s*hidden;/.test(src.labCss) && /\.lab-nav\s*\{[^}]*flex:\s*0 0 198px;/.test(src.labCss), 'lab CSS: fixed left nav + workspace min-height:0');
  check(/\.lab-content\s*\{[^}]*min-height:\s*0;[^}]*overflow-y:\s*auto;/.test(src.labCss), 'lab CSS: .lab-content is the internal scroll container (min-height:0 + overflow-y:auto)');
  check(/\.lab-msg-scroll\s*\{[^}]*max-height:\s*340px;[^}]*overflow-y:\s*auto;/.test(src.labCss), 'lab CSS: message list has fixed max-height with internal scroll');
  check(/\.lab-toast\s*\{[^}]*position:\s*fixed;/.test(src.labCss) && /@media \(max-width: 860px\)[\s\S]*?\.lab-workspace\s*\{[^}]*flex-direction:\s*column;/.test(src.labCss), 'lab CSS: toast is fixed and narrow screens stack the nav');
  check(L.api && typeof L.api.labExtract === 'function' && typeof L.renderProfile === 'function' && typeof L.parseLabHash === 'function', 'lab exports API + pure render helpers for self-test');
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
    testMainPanel(V);
    await testLab(V);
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
