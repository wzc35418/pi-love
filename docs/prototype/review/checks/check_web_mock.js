/* Independent review helper: load prototype/web mock scripts in a VM and check
 * cross-contract behaviour after the Lead-directed revisions (task-5/6/7).
 * Read-only; run from repo root:  node docs/prototype/review/checks/check_web_mock.js
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..', '..', '..', 'prototype', 'web');
const mem = {};
const sandbox = {
  window: {},
  localStorage: {
    getItem: (k) => (k in mem ? mem[k] : null),
    setItem: (k, v) => { mem[k] = String(v); },
    removeItem: (k) => { delete mem[k]; },
  },
  console, setTimeout, clearTimeout, Date, JSON, Math, encodeURIComponent, decodeURIComponent,
};
sandbox.window = sandbox;
vm.createContext(sandbox);
for (const f of ['js/mock-data.js', 'js/store.js']) {
  vm.runInContext(fs.readFileSync(path.join(ROOT, f), 'utf8'), sandbox, { filename: f });
}
const S = sandbox.PILove.store;
const A = sandbox.PILove.actions;
const MOCK = sandbox.PILOVE_MOCK;
const st = () => S.getState();
const API_OUTCOMES = ['processed', 'skipped_no_messages', 'skipped_not_effective', 'frozen', 'failed'];
let failures = 0;
function check(cond, msg) {
  if (!cond) failures += 1;
  console.log((cond ? '  [OK]   ' : '  [FAIL] ') + msg);
}

console.log('[1] default dynamics for unconsented conv_u_a_u_f (should be 0.50 / 1.0 / default)');
{
  const card = sandbox.PILove.api.conversationCard(st(), st().conversations.conv_u_a_u_f, 'u_a');
  check(card.dynamics.presence === 0.5, 'presence = 0.5 (got ' + card.dynamics.presence + ')');
  check(card.dynamics.opacity === 1, 'opacity = 1.0');
  check(card.dynamics.state === 'default', 'state = default');
  check(card.dynamics.computed_for_date === null, 'computed_for_date = null');
  check(card.consent.frozen === false, 'consent.frozen = false');
}

console.log('[2] block on a both-granted, settled conversation (conv_u_a_u_c): contract-only effect');
{
  A.blockUser('u_a', 'u_c');
  const conv = st().conversations.conv_u_a_u_c;
  const consentA = S.consentView(conv, 'u_a');
  const consentC = S.consentView(conv, 'u_c');
  const cardC = sandbox.PILove.api.conversationCard(st(), conv, 'u_c');
  check(conv.visibility.u_a === 'active', 'blocker visibility stays active (not hidden)');
  check(conv.dynamics.frozen === false, 'dynamics.frozen stays false');
  check(consentA.frozen === false && consentC.frozen === false, 'consent.frozen stays false for both sides');
  check(cardC.dynamics.state === 'active', 'blocked peer card state stays active');
  check(!/unblock/i.test(sandbox.PILove.api ? Object.keys(A).join(',') : ''), 'no unblock action in store');
  check(S.listRecommendations(st(), 'u_a').every((r) => r.candidate_id !== 'u_c'), 'blocked pair removed from recommendations');
  const sent = A.sendMessage('u_a', 'conv_u_a_u_c', 'block probe');
  check(sent.ok === true && sent.message.eligible === true, 'blocked chat still allows sending and stays eligible');
  A.adminReset();
}

console.log('[3] friend conversation (conv_u_a_u_e): friend does not change match consent');
{
  const before = S.derivedDays(st().conversations.conv_u_a_u_e);
  const sent = A.sendMessage('u_a', 'conv_u_a_u_e', 'friend probe');
  check(sent.ok && sent.message.eligible === true, 'friend chat message is eligible for matching');
  A.adminSettle();
  const run = st().runs[0];
  const item = run.items.find((it) => it.conv_id === 'conv_u_a_u_e');
  check(API_OUTCOMES.includes(item.code), 'friend outcome uses API enum (got ' + item.code + ')');
  check(item.code !== 'skipped_friend', 'no skipped_friend outcome');
  check(item.code === 'processed', 'friend + effective consent is processed');
  check(/好友关系不改变匹配同意/.test(item.lines.join(' ')), 'log explains friend/consent independence');
  const after = S.derivedDays(st().conversations.conv_u_a_u_e);
  check(after === before + 1, 'friend derived observation days grow (' + before + ' -> ' + after + ')');
  A.adminReset();
}

console.log('[4] outcome vocabulary in the seeded baseline + manual settle');
{
  A.adminSettle();
  const codes = new Set();
  st().runs.forEach((run) => run.items.forEach((it) => {
    codes.add(it.code);
    if (!API_OUTCOMES.includes(it.code)) failures += 1;
  }));
  console.log('  codes seen:', Array.from(codes).join(', '));
  check(Array.from(codes).every((c) => API_OUTCOMES.includes(c)), 'all admin outcomes are in the API enum');
  const run = st().runs[0];
  console.log('  summary:', JSON.stringify(run.summary));
  A.adminReset();
}

console.log('[5] T7: revoke while peer never granted (never effective) => no freeze');
{
  const rev = A.revokeConsent('u_a', 'conv_u_a_u_f');
  const view = S.consentView(st().conversations.conv_u_a_u_f, 'u_a');
  check(rev.ok === true, 'revoke accepted');
  check(view.frozen === false, 'consent.frozen stays false (no dynamics to freeze)');
  A.adminSettle();
  const item = st().runs[0].items.find((it) => it.conv_id === 'conv_u_a_u_f');
  check(item.code === 'skipped_not_effective', 'settlement outcome skipped_not_effective (got ' + item.code + ')');
  A.adminReset();
}

console.log('[6] constants / floors (grace 0.60, floor mapping 0.32)');
{
  check(MOCK.constants.unconsented_presence === 0.5, 'unconsented_presence = 0.50');
  check(MOCK.constants.grace_presence === 0.6 && MOCK.constants.grace_days === 3, 'grace_presence = 0.60 / 3 days');
  check(MOCK.constants.presence_floor === 0.15 && MOCK.constants.opacity_floor === 0.2, 'floor params 0.15 / 0.20');
  check(S.opacityFor(0.15) === 0.32, 'opacity at presence floor = 0.32 (got ' + S.opacityFor(0.15) + ')');
}

console.log('[7] matching_preference / expectations enum');
{
  const pref = S.matchingPreferenceOf(st(), 'u_a');
  check(pref.stated_similarity === 0.5 && pref.updated_at === null, 'default matching_preference = 0.5 / null');
  check(A.setMatchingPreference('u_a', 0.8) === true, 'set stated_similarity = 0.8');
  check(S.matchingPreferenceOf(st(), 'u_a').stated_similarity === 0.8, 'stored stated_similarity = 0.8');
  check(A.setMatchingPreference('u_a', 1.5) === false, 'out-of-range value rejected');
  const expKeys = MOCK.expectations.map((e) => e.key).join(',');
  check(expKeys === 'open,friend_only,romance_only', 'expectation keys use API enum: ' + expKeys);
  A.adminReset();
}

console.log('[8] seed display values (for docs cross-check)');
{
  for (const it of S.listChats(st(), 'u_a')) {
    console.log('  ' + it.peerId + ' display=' + it.presence + '/' + it.opacity + ' state=' + it.dynamicsState +
      ' stored=' + it.conv.dynamics.presence + '/' + it.conv.dynamics.opacity);
  }
}

console.log('[9] R1: conversation-list tie-break = latest MESSAGE time (no system events) → conversation_id asc');
{
  A.adminReset();
  const lu = A.ensureConversation('u_a', 'u_d'); // 陆澈: no messages, presence .500
  const bai = A.ensureConversation('u_a', 'u_k'); // 白露: no messages, presence .500
  const order = () => S.listChats(st(), 'u_a').map((c) => c.convId);
  let o = order();
  const idx = (id) => o.indexOf(id);
  check(idx('conv_u_a_u_f') < idx(lu) && idx(lu) < idx(bai),
    '顾青柠 (has messages) before no-message 陆澈/白露; no-message ties by convId (u_d < u_k)');
  const sent = A.sendMessage('u_a', bai, 'R1 probe'); // day-0 message
  const req = A.requestFriend('u_a', lu); // day-0 SYSTEM event on still-empty 陆澈
  o = order();
  const idx2 = (id) => o.indexOf(id);
  check(sent.ok && req.ok && idx2(bai) < idx2('conv_u_a_u_f') && idx2('conv_u_a_u_f') < idx2(lu),
    'latest message time (白露 day0 > 顾青柠 seed > empty 陆澈) breaks presence ties; 陆澈 system event does NOT lift it');
  check(typeof S.lastMessageTimeKey === 'function' && S.lastMessageTimeKey(st().conversations[lu]) === null,
    'lastMessageTimeKey(no-message 陆澈) === null');
  check(S.lastMessageTimeKey(st().conversations[lu]) !== S.lastActivityKey(st().conversations[lu]),
    'lastMessageTimeKey excludes system events; lastActivityKey (kept for contacts/history/me) is non-null');
  check(S.lastMessageTimeKey(st().conversations[bai]) > S.lastMessageTimeKey(st().conversations['conv_u_a_u_f']),
    'lastMessageTimeKey: 白露 day0 message > 顾青柠 seed message time');
  const viaApi = sandbox.PILove.api.conversationList(st(), 'u_a').cards.map((c) => c.conversation_id);
  check(viaApi.join() === o.join(), 'api.conversationList follows the same listChats order');
  A.adminReset();
}

console.log('\nRESULT: ' + (failures === 0 ? 'ALL PROBES PASSED' : failures + ' FAILED'));
process.exit(failures === 0 ? 0 : 1);
