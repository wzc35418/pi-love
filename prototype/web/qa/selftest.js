#!/usr/bin/env node
/* pi-love prototype — dependency-free self-test (Node 18+).
 * Covers the store state machine, every view / sheet render, DTO shapes (no score / no answers),
 * static action wiring, and no-network checks. It does NOT run a browser.
 * Usage:  node qa/selftest.js
 */
'use strict';

const fs = require('fs');
const vm = require('vm');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const results = [];
let failures = 0;
function check(cond, msg) {
  if (cond) { results.push({ ok: true, msg }); }
  else { failures++; results.push({ ok: false, msg }); console.log('  ✗ ' + msg); }
}
function section(name) { console.log('\n[' + name + ']'); }
function ok(msg) { check(true, msg); }

/* ---------------- load browser scripts into a VM with a tiny localStorage shim ---------------- */
const mem = {};
const sandbox = {
  console,
  Date, Math, JSON, Object, Array, String, Number, Boolean, parseInt, parseFloat, encodeURIComponent,
  window: {},
  localStorage: {
    getItem: (k) => (k in mem ? mem[k] : null),
    setItem: (k, v) => { mem[k] = String(v); },
    removeItem: (k) => { delete mem[k]; }
  }
};
sandbox.window.localStorage = sandbox.localStorage;
vm.createContext(sandbox);
['js/mock-data.js', 'js/store.js', 'js/views.js'].forEach((f) => {
  vm.runInContext(fs.readFileSync(path.join(ROOT, f), 'utf8'), sandbox, { filename: f });
});
const MOCK = sandbox.window.PILOVE_MOCK;
const P = sandbox.window.PILove;
const S = P.store;
const A = P.actions;
const V = P.views;
const api = P.api;
const state = () => S.getState();
const ui = { sheet: null, chatDraft: {}, topicsOpen: {} };
function view(route) { return V.renderView(route, state(), ui).html; }
function sheet(obj, route) { ui.sheet = obj; const h = V.renderSheet(state(), ui, route || { name: 'chat', convId: 'x' }); ui.sheet = null; return h; }
function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

/* ---------------- HTML sanity ---------------- */
const VOID = new Set(['br', 'hr', 'img', 'input', 'meta', 'link', 'area', 'base', 'col', 'embed', 'param', 'source', 'track', 'wbr', 'path', 'circle', 'rect', 'line', 'polyline', 'polygon', 'use', 'stop']);
function checkHtml(html, label) {
  const problems = [];
  if (html.indexOf('undefined') !== -1) problems.push('contains "undefined"');
  if (html.indexOf('NaN') !== -1) problems.push('contains "NaN"');
  if (html.indexOf('[object Object]') !== -1) problems.push('contains "[object Object]"');
  const stack = [];
  const re = /<(\/?)([a-zA-Z][a-zA-Z0-9-]*)([^<>]*?)>/g;
  let m;
  while ((m = re.exec(html))) {
    const closing = m[1] === '/';
    const tag = m[2].toLowerCase();
    const attrs = m[3];
    const selfClose = /\/\s*$/.test(attrs);
    if (VOID.has(tag) || selfClose || tag === '!doctype') continue;
    if (!closing) stack.push(tag);
    else {
      const top = stack.pop();
      if (top !== tag) { problems.push('tag mismatch: </' + tag + '> closes <' + (top || 'nothing') + '>'); break; }
    }
  }
  if (stack.length) problems.push('unclosed tags: ' + stack.slice(-6).join(', '));
  check(problems.length === 0, 'HTML sane: ' + label + (problems.length ? ' → ' + problems.join('; ') : ''));
}
function countClass(html, cls) {
  const re = new RegExp('class="[^"]*\\b' + cls + '\\b[^"]*"', 'g');
  return (html.match(re) || []).length;
}
function stripTags(html) { return String(html).replace(/<svg[\s\S]*?<\/svg>/g, ' ').replace(/<[^>]+>/g, ' ').replace(/&[a-z#0-9]+;/g, ' '); }
function reasonBlocks(html) {
  const out = []; const re = /<div class="reason__text">([\s\S]*?)<\/div>/g; let m;
  while ((m = re.exec(html))) out.push(m[1]);
  return out;
}

/* ================================================================
 * 1. Initial state & login / onboarding
 * ================================================================ */
section('1. initial state, login, onboarding');

let s = state();
check(Object.keys(s.conversations).length === 7, '7 seeded conversations');
check(s.runs.length === 1 && s.runs[0].seeded === true, 'one seeded baseline run');
check(s.currentUser === null, 'starts logged out');
check(state().onboarding.u_a.completed === false, 'A needs onboarding');
check(state().onboarding.u_b.completed === true, 'B is pre-onboarded');

let loginHtml = view({ name: 'login' });
checkHtml(loginHtml, 'login view');
check(loginHtml.includes('林夏') && loginHtml.includes('周屿') && loginHtml.includes('演示账号'), 'login lists demo accounts A and B');
check(loginHtml.includes('管理端（演示）'), 'login has admin entry');
check(loginHtml.includes('本地演示原型') && loginHtml.includes('没有网络请求'), 'login explains local-only prototype');

const recsBefore = S.listRecommendations(state(), 'u_a').map((r) => r.candidate_id);
check(JSON.stringify(recsBefore) === JSON.stringify(['u_b', 'u_d', 'u_k', 'u_l']), 'A initial recommended pool = 周屿 / 陆澈 / 白露 / 闻川 (order consumed, no score)');
check(S.listRecommendations(state(), 'u_b').map((r) => r.candidate_id).join(',') === 'u_a,u_c,u_e,u_j', 'B has its own seeded pool');

A.login('u_a');
check(state().currentUser === 'u_a', 'A logs in');
let obHtml = view({ name: 'onboarding' });
checkHtml(obHtml, 'onboarding q1');
check(obHtml.includes('第 1 题 / 共 11 题') && obHtml.includes('先跳过这一轮') && obHtml.includes('跳过这题'), 'onboarding shows 11 questions + skip affordances');
check(obHtml.includes('没有标准答案') && !obHtml.includes('你是哪种'), 'onboarding avoids type labels / scoring');

/* skip-one-question path: answer q1, skip q2, then finish quickly? We test skipCurrent separately then reset for the main path. */
const answers = [
  ['q1', ['q1_growth']], ['q2', ['q2_gentle']], ['q3', ['q3_conn']], ['q4', ['q4_book', 'q4_cook']],
  ['q5', ['q5_cozy']], ['q6', ['q6_reason']], ['q7', ['q7_depth']], ['q8', ['q8_observe']],
  ['q9', ['q9_gentle']], ['q10', ['q10_steady']], ['q11', ['q11_open']]
];
answers.forEach(([qid, ids], idx) => {
  ids.forEach((oid) => A.onboardingSelect('u_a', qid, oid));
  const html = view({ name: 'onboarding' });
  if (idx === 0) checkHtml(html, 'onboarding selected q1');
  if (idx === 3) {
    check(html.includes('可以选几个') && html.includes('opt--multi'), 'multi-select question renders check-style options');
    check(countClass(html, 'opt--selected') === 2, 'multi-select keeps 2 selected');
    /* cap at 4, then toggle the two extras back off so the demo answers stay as intended */
    ['q4_outdoor', 'q4_music', 'q4_craft'].forEach((o) => A.onboardingSelect('u_a', 'q4', o));
    check(state().onboarding.u_a.answers.q4.length === 4 && state().onboarding.u_a.answers.q4.indexOf('q4_craft') === -1, 'multi-select caps at 4 (extra option ignored)');
    A.onboardingSelect('u_a', 'q4', 'q4_outdoor');
    A.onboardingSelect('u_a', 'q4', 'q4_music');
    check(state().onboarding.u_a.answers.q4.join(',') === 'q4_book,q4_cook', 'toggling extra multi-select options off restores intended answers');
  }
  A.onboardingNext('u_a');
});
s = state();
check(s.onboarding.u_a.completed === true, 'A completes onboarding');
check(s.profiles.u_a && s.profiles.u_a.traits.indexOf('values.growth') !== -1, 'A profile traits derived from answers');
check(s.profiles.u_a && s.profiles.u_a.tags.indexOf('一起成长') !== -1, 'A profile tags read like summary, not raw answers');

/* ================================================================
 * 2. Profile (read-only) & no raw answers
 * ================================================================ */
section('2. read-only profile & no raw answers');
let profileHtml = view({ name: 'profile' });
checkHtml(profileHtml, 'profile view');
check(profileHtml.includes('只读') && profileHtml.includes('不能手动修改'), 'profile states read-only / not editable');
check(profileHtml.includes('一起成长') && profileHtml.includes('阅读与电影') && profileHtml.includes('做饭与食物'), 'profile summary shows derived tags');
const RAW_LABELS = ['先缓一缓，等情绪落地再慢慢聊', '窝在家里看点什么', '睡到自然醒，好好休息', '先理性地想一想', '马上动手试一试'];
RAW_LABELS.forEach((raw) => check(!profileHtml.includes(raw), 'profile hides raw answer text: ' + raw));
check(profileHtml.indexOf('<input') === -1 && profileHtml.indexOf('<textarea') === -1 && profileHtml.indexOf('contenteditable') === -1, 'profile has no edit controls');

/* ================================================================
 * 3. Recommendations & detail reasons
 * ================================================================ */
section('3. recommendations & explainable reasons');
let recsHtml = view({ name: 'recommendations' });
checkHtml(recsHtml, 'recommendations view');
check(recsHtml.includes('周屿') && recsHtml.includes('陆澈') && recsHtml.includes('白露') && recsHtml.includes('闻川'), 'recommendation list shows 4 candidates');
check(countClass(recsHtml, 'rec-card') === 4, '4 rec cards rendered');
check(!/score/i.test(recsHtml) && !/%/.test(recsHtml), 'rec list has no score or percentages');
const recCardBlocks = recsHtml.match(/<article class="rec-card">[\s\S]*?<\/article>/g) || [];
check(recCardBlocks.length === 4, 'rec card blocks parsed');
recCardBlocks.forEach((b, i) => {
  const txt = stripTags(b);
  check(!/\d/.test(txt), 'rec card #' + (i + 1) + ' contains no digits');
  check(/私聊/.test(txt), 'rec card #' + (i + 1) + ' has direct chat entry');
});
RAW_LABELS.forEach((raw) => check(!recsHtml.includes(raw), 'rec list hides raw answer text: ' + raw));

/* DTO: recommendation list */
const listDto = api.recommendationList(state(), 'u_a');
check(listDto.items.length === 4, 'DTO rec list has 4 items');
const itemKeys = Object.keys(listDto.items[0]).sort().join(',');
check(itemKeys === 'avatar_url,candidate_id,display_name,profile_summary', 'DTO rec item keys exactly {candidate_id,display_name,avatar_url,profile_summary}: ' + itemKeys);
check(Object.keys(listDto.items[0].profile_summary).sort().join(',') === 'public_line,public_tags', 'DTO profile_summary keys = {public_tags, public_line}');
const listJson = JSON.stringify(listDto);
check(!/score|answer|raw_answer|percent/i.test(listJson), 'DTO rec list contains no score / answer fields');
check(listDto.items.every((it) => it.profile_summary.public_tags.length >= 3), 'DTO rec items carry 3+ public tags');

/* detail */
const detailDto = api.recommendationDetail(state(), 'u_a', 'u_b');
check(detailDto.reasons.length === 3, 'A→周屿 detail has 3 reasons (2 common + 1 complement) expected from chosen answers');
check(detailDto.reasons.filter((r) => r.type === 'common').length === 2, '2 common reasons');
check(detailDto.reasons.filter((r) => r.type === 'complement').length === 1, '1 complement reason');
check(detailDto.reasons.every((r) => Object.keys(r).sort().join(',') === 'label,text,type'), 'reason keys exactly {type,label,text}');
check(detailDto.reasons.every((r) => !/\d/.test(r.text + r.label)), 'reason text/label have no digits');
check(detailDto.reasons.every((r) => r.label === '可能的共同点' || r.label === '可能的互补点'), 'reason labels are 可能的共同点 / 可能的互补点');
check(!/score|answer|信仰|宗教|政治|健康/i.test(JSON.stringify(detailDto)), 'DTO detail has no score/answer/sensitive keywords');

let detailHtml = view({ name: 'rec', peerId: 'u_b' });
checkHtml(detailHtml, 'recommendation detail');
check(reasonBlocks(detailHtml).length === 3, 'detail renders 3 reasons');
check(reasonBlocks(detailHtml).every((t) => !/\d/.test(t)), 'rendered reason text has no digits');
check(detailHtml.includes('可能的共同点') && detailHtml.includes('可能的互补点'), 'detail shows common + possible complement labels');
check(detailHtml.includes('互补是不是真的成立') || detailHtml.includes('还要看聊起来的感觉'), 'detail says complement is only possible');
check(detailHtml.includes('只给理由，不给分数'), 'detail explicitly no scores');
check(detailHtml.includes('没有数字，也没有排名'), 'detail notes no numbers/no ranking');
check(!/%|打分|评分/.test(stripTags(detailHtml).replace('只给理由，不给分数', '').replace('也不会看到任何数字或打分', '')), 'detail has no scoring copy beyond disclaimer');
/* A candidate whose reasons are sparse: 陆澈 → complement only, no fabricated common */
const detailLu = api.recommendationDetail(state(), 'u_a', 'u_d');
check(detailLu.reasons.every((r) => r.type === 'complement'), '陆澈 detail honestly shows only possible complement (no fabricated common)');

/* ================================================================
 * 4. Direct chat open + topics
 * ================================================================ */
section('4. direct chat open & topics');
const convId = A.ensureConversation('u_a', 'u_b');
check(convId === 'conv_u_a_u_b', 'opening chat creates deterministic conversation id');
s = state();
let conv = s.conversations[convId];
check(conv.consent.u_a.status === 'none' && conv.consent.u_b.status === 'none', 'new conversation starts not consented');
check(conv.dynamics.state === 'default' && conv.dynamics.presence === 0.5 && conv.dynamics.opacity === 1, 'unconsented conversation: default presence 0.50, opacity 1.0 (not faded)');
check(MOCK.constants.grace_presence === 0.6 && MOCK.constants.grace_days === 3 && MOCK.constants.unconsented_presence === 0.5, 'demo constants align: unconsented 0.50, grace 0.60 / 3 days');
check(S.listRecommendations(state(), 'u_a').every((r) => r.candidate_id !== 'u_b'), 'B leaves A rec pool after opening chat');
check(S.listRecommendations(state(), 'u_b').every((r) => r.candidate_id !== 'u_a'), 'A leaves B rec pool too');
check(S.listChats(state(), 'u_b').some((c) => c.convId === convId), 'B sees the new conversation in B chat list');

let chatHtml = view({ name: 'chat', convId });
checkHtml(chatHtml, 'chat view (new)');
check(countClass(chatHtml, 'topic') === 3, 'chat offers 3 template topics');
check(chatHtml.includes('匹配同意 · 未同意'), 'chat shows consent chip (未同意)');
check(chatHtml.includes('只是普通聊天，不进入匹配'), 'chat explains non-consented conversation does not enter matching');
check(!/style="opacity/.test(chatHtml), 'chat page never applies card opacity to messages/body');
check(!chatHtml.includes('conv-wrap'), 'chat page is not wrapped in a faded card');
const topics = api.topicsForPeer('u_b').topics;
check(topics.length === 3 && Object.keys(topics[0]).sort().join(',') === 'id,position,text', 'topic DTO keys = {id, position, text}');
check(topics.every((t) => !/\d/.test(t.text)), 'topics contain no digits');

/* messages before consent are recorded but ineligible */
let r1 = A.sendMessage('u_a', convId, '嗨，周屿。看到你也喜欢往山里走。');
let r2 = A.sendMessage('u_a', convId, '你周末一般去哪里走走？');
check(r1.ok && r2.ok, 'A can send without any consent');
check(r1.message.eligible === false && r2.message.eligible === false, 'messages sent before effective consent are marked ineligible');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('看到你也喜欢往山里走') && chatHtml.includes('你周末一般去哪里走走'), 'messages render in chat');
check(countClass(chatHtml, 'bubble') === 2 && !/class="bubble"[^>]*style=/.test(chatHtml), 'bubbles exist and carry no inline fading');

/* ================================================================
 * 5. Admin baseline + first manual settlement (consent gating)
 * ================================================================ */
section('5. admin baseline + manual settlement');
let adminHtml = view({ name: 'admin' });
checkHtml(adminHtml, 'admin view (before settle)');
check(adminHtml.includes('管理端 · 演示') && adminHtml.includes('种子基线'), 'admin shows baseline run');
check(adminHtml.includes('未双方同意 · 不抽取') && adminHtml.includes('好友 · 置顶不淡化') && adminHtml.includes('已处理'), 'baseline log shows processed / skipped-not-effective / friend-pinned semantics');
check(adminHtml.includes('当前卡片显示存在感 0.920') && adminHtml.includes('存储存在感 0.956'), 'baseline log lists both stored (0.956) and current card display (0.920) for 沈知夏');
check(adminHtml.includes('随后 6月7日 09:12 林夏 撤回同意，动态冻结在此值'), 'baseline log notes the later revoke froze 温以宁 at the baseline value');
check(adminHtml.includes('口径与红线'), 'admin has rule checklist');
const baseRun = state().runs[0];
const baseI = Object.fromEntries(baseRun.items.map((it) => [it.conv_id, it.code]));
check(baseI.conv_u_a_u_f === 'skipped_not_effective', 'baseline: 顾青柠 (one-sided) skipped_not_effective');
check(baseI.conv_u_a_u_i === 'processed', 'baseline: 温以宁 processed before revoke');
check(baseI.conv_u_a_u_e === 'processed', 'baseline: 苏小满 (friend + effective) still processed — friend does not change matching consent');
check(baseI.conv_u_a_u_h === 'skipped_not_effective' && baseI.conv_u_a_u_g === 'skipped_not_effective', 'baseline: hidden/ended not effective skipped');
const OUTCOMES = ['processed', 'skipped_no_messages', 'skipped_not_effective', 'frozen', 'failed'];
check(baseRun.items.every((it) => OUTCOMES.indexOf(it.code) !== -1), 'baseline outcomes use the API enum only');

let settleRes = A.adminSettle();
check(settleRes.duplicate === false && state().runs.length === 2, 'manual settle day 0 adds run #2');
let run = settleRes.run;
check(run.day === 0 && run.date_label === '6月8日' && run.window_label === '6月1日 – 6月7日', 'run labels: day 0 = 6月8日, window 6月1日–6月7日');
let itemBy = Object.fromEntries(run.items.map((it) => [it.conv_id, it]));
check(itemBy[convId].code === 'skipped_not_effective', 'A–B (both none) skipped_not_effective: 未同意不抽取');
check(/未双方同意：不抽取/.test(itemBy[convId].lines.join(' ')), 'A–B log line states 未双方同意：不抽取');
check(itemBy.conv_u_a_u_f.code === 'skipped_not_effective', '顾青柠 skipped_not_effective (one-sided)');
check(/林夏 已同意 \/ 顾青柠 未同意/.test(itemBy.conv_u_a_u_f.lines.join(' ')), '顾青柠 log shows one-sided consent explicitly');
check(itemBy.conv_u_a_u_i.code === 'frozen', '温以宁 frozen outcome (frozen)');
const yiningLines = itemBy.conv_u_a_u_i.lines.join(' ');
check(/已有派生保留/.test(yiningLines) && /不删除、不回溯/.test(yiningLines), '温以宁 log states derived retained, no delete, no recompute');
check(/动态冻结在最后一次结算结果：存储存在感 0\.249；存储卡片透明度 0\.40/.test(yiningLines) && /撤回后新增消息 1 条/.test(yiningLines), '温以宁 log states stored frozen value and post-revoke message not extracted');
check(/普通聊天照常/.test(yiningLines), '温以宁 log says normal chat continues');
check(itemBy.conv_u_a_u_c.code === 'processed' && /新增的消息 6 条/.test(itemBy.conv_u_a_u_c.lines.join(' ')), '沈知夏 processed 6 pending messages (day -1)');
check(itemBy.conv_u_a_u_c.lines.join(' ').indexOf('派生观察日：7 → 8') !== -1, '沈知夏 derived observation days grow 7 → 8');
const shenLines = itemBy.conv_u_a_u_c.lines.join(' ');
check(/存储存在感 0\.956 → 0\.962/.test(shenLines) && /存储卡片透明度 0\.97 → 0\.97/.test(shenLines), '沈知夏 log labels stored dynamics separately (0.956 → 0.962 / 0.97 → 0.97)');
check(/卡片显示存在感 0\.920 → 0\.962/.test(shenLines) && /卡片显示透明度 0\.94 → 0\.97/.test(shenLines), '沈知夏 log labels card display values separately (0.920 → 0.962 / 0.94 → 0.97; initial display below stored baseline due to recency decay)');
check(itemBy.conv_u_a_u_j.code === 'skipped_no_messages' && /存储存在感 0\.325 → 0\.233/.test(itemBy.conv_u_a_u_j.lines.join(' ')) && /卡片显示存在感 0\.325 → 0\.233/.test(itemBy.conv_u_a_u_j.lines.join(' ')), '许青禾 no new messages → skipped_no_messages, still recomputes presence from window observations');
check(itemBy.conv_u_a_u_e.code === 'processed' && /本次处理同意后新增的消息 2 条（6月7日）/.test(itemBy.conv_u_a_u_e.lines.join(' ')) && /好友关系不改变匹配同意/.test(itemBy.conv_u_a_u_e.lines.join(' ')), '苏小满 friend + effective processes the 2 post-baseline messages; friend still in settlement');
const eOrderLine = itemBy.conv_u_a_u_e.lines.slice(-1)[0];
check(/好友置顶，卡片透明度保持 1\.00/.test(eOrderLine), '苏小满 order line: pinned friend, opacity stays 1.00');
check(settleRes.run.items.every((it) => OUTCOMES.indexOf(it.code) !== -1), 'manual settlement outcomes use the API enum only');
check(settleRes.run.summary.processed === 2 && settleRes.run.summary.skipped_no_messages === 1 && settleRes.run.summary.frozen === 1 && settleRes.run.summary.skipped_not_effective === 4 && settleRes.run.summary.failed === 0, 'run summary counts: processed 2 / skipped_no_messages 1 / frozen 1 / skipped_not_effective 4 / failed 0');
check(settleRes.run.items.every((it) => !/skipped_friend|skipped_blocked|grace|skipped_not_consented|skipped_revoked/.test(it.code)), 'no legacy outcome codes in run items');
check(/已隐藏/.test(itemBy.conv_u_a_u_h.lines.join(' ')) && /已结束/.test(itemBy.conv_u_a_u_g.lines.join(' ')), 'hidden/ended notes in log');
check(/林夏 的列表：已隐藏/.test(itemBy.conv_u_a_u_h.lines.join(' ')), 'hidden conversation not ranked');

let dup = A.adminSettle();
check(dup.duplicate === true && state().runs.length === 2, 'same-day re-trigger is idempotent (no new run)');
s = state();
check(s.conversations.conv_u_a_u_j.dynamics.presence < s.conversations.conv_u_a_u_c.dynamics.presence, 'after settle: 许青禾 presence < 沈知夏 presence');
check(s.conversations['conv_u_a_u_i'].dynamics.presence === 0.249, '温以宁 frozen dynamics unchanged by settlement');

/* list: hidden/ended absent, friends pinned, sorted by presence; opacity only on cards */
let chatList = S.listChats(state(), 'u_a');
check(chatList[0].peerId === 'u_e' && chatList[0].pinned === true, 'friend 苏小满 pinned first');
check(chatList.every((c) => c.convId !== 'conv_u_a_u_h' && c.convId !== 'conv_u_a_u_g'), 'hidden/ended conversations not in active list');
check(chatList.slice(1).every((c, i, arr) => i === 0 || arr[i - 1].presence >= c.presence), 'non-friend cards sorted by presence desc');
check(chatList.find((c) => c.convId === 'conv_u_a_u_f').opacity === 1, 'unconsented 顾青柠 is not faded (opacity 1)');
check(chatList.find((c) => c.convId === 'conv_u_a_u_i').opacity < 0.5, 'frozen 温以宁 card is faded (opacity < 0.5)');
let chatsHtml = view({ name: 'chats' });
checkHtml(chatsHtml, 'chats view');
const opacities = Array.from(chatsHtml.matchAll(/<div class="conv-wrap" style="opacity:([0-9.]+)">/g)).map((m) => Number(m[1]));
check(opacities.length === chatList.length, 'each chat card has an opacity from dynamics');
check(opacities[0] === 1, 'pinned friend card opacity = 1');
check(opacities.every((v) => v >= 0.3), 'every card keeps a visible floor (never 0)');
check(chatsHtml.includes('已撤回 · 不再更新') && chatsHtml.includes('等待对方同意') && chatsHtml.includes('只是普通聊天，不进入匹配'), 'cards carry gentle status hints (revoked / waiting / plain chat)');
check(chatsHtml.includes('好友 · 置顶') && chatsHtml.includes('一直保留，不会被淡化'), 'friend card explains pinned / no fading');

/* DTO: conversation card */
const cardDto = api.conversationCard(state(), state().conversations[convId], 'u_a');
const expCardKeys = ['conversation_id', 'peer', 'state', 'friend_state', 'friend_request_id', 'consent', 'dynamics', 'pinned', 'is_friend', 'last_message'].sort().join(',');
check(Object.keys(cardDto).sort().join(',') === expCardKeys, 'card DTO keys match api contract');
check(Object.keys(cardDto.consent).sort().join(',') === 'conversation_id,effective,effective_since,frozen,my_status,peer_status', 'card DTO consent keys include conversation_id + effective_since');
check(Object.keys(cardDto.dynamics).sort().join(',') === 'computed_for_date,opacity,presence,state', 'card DTO dynamics keys = {presence, opacity, state, computed_for_date}');
check(cardDto.consent.effective === false && cardDto.consent.effective_since === null, 'not effective → effective_since null');
check(cardDto.dynamics.state === 'default' && cardDto.dynamics.computed_for_date === null, 'default dynamics → state default, computed_for_date null');
check(!/score/i.test(JSON.stringify(cardDto)), 'card DTO has no score field');

/* ================================================================
 * 6. Single consent → both consent → next-day settlement
 * ================================================================ */
section('6. single consent vs both consent');
A.grantConsent('u_a', convId);
conv = state().conversations[convId];
check(conv.consent.u_a.status === 'granted' && conv.consent.u_b.status === 'none', 'A grants; B still none');
check(S.consentView(conv, 'u_a').effective === false, 'one-sided consent is NOT effective');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('匹配同意 · 等对方同意'), 'chat chip shows waiting for peer');
check(chatHtml.includes('等对方也同意') && chatHtml.includes('只是普通聊天'), 'banner explains one-sided gate');
check(chatHtml.includes('这段对话目前只是普通聊天') === false, 'replaced by waiting copy when A already granted');
const runBeforeB = A.adminSettle();
check(runBeforeB.duplicate === true, 'still same day → idempotent (consent change waits for next settlement window)');

A.switchAccount('u_b');
check(state().currentUser === 'u_b', 'switch to B (demo)');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('匹配同意 · 等你说好') && chatHtml.includes('对方愿意把这段对话用于匹配'), 'B sees pending-in consent state');
const r3 = A.sendMessage('u_b', convId, '你好呀，最近常去城郊的一条小路。');
const r4 = A.sendMessage('u_b', convId, '你也喜欢户外吗？');
check(r3.ok && r4.ok && r3.message.eligible === false && r4.message.eligible === false, 'messages sent while only A granted are ineligible');
A.grantConsent('u_b', convId);
conv = state().conversations[convId];
check(S.consentView(conv, 'u_b').effective === true, 'both granted → effective');
check(S.consentView(conv, 'u_b').effective_since !== null, 'effective_since populated when effective');
check(conv.messages.filter((m) => m.sender === 'u_a').every((m) => m.eligible === false), 'A pre-consent messages stay ineligible');
const r5 = A.sendMessage('u_b', convId, '周末的早晨，山里应该很安静。');
check(r5.ok && r5.message.eligible === true, 'new message after effective consent is eligible');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('匹配同意 · 已生效'), 'chat chip shows effective');

/* next-day settlement processes only eligible messages, grace active */
const day1 = A.adminAdvanceDay(1);
check(day1 === 1, 'time travel advances demo day to 1 (6月9日)');
let settle1 = A.adminSettle();
check(settle1.duplicate === false, 'new day can be settled');
let abItem = settle1.run.items.find((it) => it.conv_id === convId);
let abText = abItem.lines.join(' ');
check(abItem.code === 'processed', 'A–B processed once both consented');
check(/本次处理同意后新增的消息 1 条/.test(abText), 'only the 1 post-consent message is extracted (not earlier 4)');
check(/窗口内另有 4 条消息未处于双方有效同意/.test(abText), '4 messages sent before effective consent are excluded and counted');
check(/新会话宽限期内/.test(abText) && /0\.60/.test(abText), 'grace period line explains presence floor 0.60');
check(/派生观察日：0 → 1/.test(abText), 'A–B derived observation days 0 → 1');
conv = state().conversations[convId];
check(conv.dynamics.state === 'active' && conv.dynamics.presence === 0.6 && conv.dynamics.opacity === 0.68, 'A–B after settle: active, grace-floored presence 0.6 / opacity 0.68');
check(conv.dynamics.frozen === false, 'A–B not frozen');
adminHtml = view({ name: 'admin' });
checkHtml(adminHtml, 'admin view (after day1 settle)');
check(adminHtml.includes('6月9日 结算'), 'admin shows the new 6月9日 run');
check(settle1.run.summary.processed === 1 && adminHtml.includes('处理 1'), 'admin run summary counts processed items (1 = 周屿; 沈知夏 has no new messages today)');
check(settle1.run.summary.skipped_no_messages >= 2, 'run summary counts skipped_no_messages (无新消息 · 仍重算动态)');
check(adminHtml.includes('未双方同意 · 不抽取') && adminHtml.includes('已撤回 · 停止更新 / 冻结'), 'admin still surfaces skipped & frozen entries');

/* immediate recency lift (重新互动可恢复) before next settlement */
A.switchAccount('u_a');
const beforeLift = S.listChats(state(), 'u_a').find((c) => c.convId === 'conv_u_a_u_j');
const beforePresence = beforeLift.presence;
const sentLift = A.sendMessage('u_a', 'conv_u_a_u_j', '最近还好吗？之前说的书单，我想起来了。');
check(sentLift.ok && sentLift.message.eligible === true, 'A sends a message in low-presence 许青禾 chat');
const afterLift = S.listChats(state(), 'u_a').find((c) => c.convId === 'conv_u_a_u_j');
check(afterLift.presence > beforePresence + 0.1, 'new eligible message lifts card presence immediately (' + beforePresence + ' → ' + afterLift.presence + ')');
check(afterLift.opacity > beforeLift.opacity, 'card opacity rises immediately on re-engagement');
check(afterLift.dynamicsState === 'active', 'lifted card stays active');
check(afterLift.conv.dynamics.presence === beforeLift.conv.dynamics.presence, 'immediate lift is a card view; stored dynamics unchanged until settlement');
chatHtml = view({ name: 'chat', convId: 'conv_u_a_u_j' });
checkHtml(chatHtml, 'chat view 许青禾 after re-engage');
check(chatHtml.includes('最近还好吗？之前说的书单，我想起来了'), 're-engage message renders in 许青禾 chat');

/* ================================================================
 * 7. Revoke → freeze; chat continues; derived retained
 * ================================================================ */
section('7. revoke → freeze / chat continues / derived retained');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('匹配同意 · 已生效'), 'before revoke: chip effective');
const revokeSheet = sheet({ type: 'confirm-revoke', convId });
checkHtml(revokeSheet, 'confirm-revoke sheet');
check(revokeSheet.includes('只停止更新') && revokeSheet.includes('已经生成的画像证据保留') && revokeSheet.includes('普通聊天照常'), 'revoke confirmation explains stop-update semantics');
A.revokeConsent('u_a', convId);
conv = state().conversations[convId];
check(conv.consent.u_a.status === 'revoked' && conv.consent.u_b.status === 'granted', 'A revoked; B still granted');
check(S.consentView(conv, 'u_a').effective === false && S.consentView(conv, 'u_a').frozen === true, 'revoked → effective false, frozen true');
check(conv.dynamics.state === 'frozen' && conv.dynamics.presence === 0.6, 'revoke freezes dynamics at last settled value (0.6)');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('匹配同意 · 你已撤回') && chatHtml.includes('你已撤回匹配同意'), 'chat shows revoked chip + banner');
check(chatHtml.includes('动态停在撤回前') && chatHtml.includes('已经生成的画像证据保留') && chatHtml.includes('普通聊天照常'), 'banner states freeze + retained + chat continues');
const postRevoke1 = A.sendMessage('u_a', convId, '撤回之后，还是可以继续聊天的。');
A.switchAccount('u_b');
const postRevoke2 = A.sendMessage('u_b', convId, '嗯，我在的。');
check(postRevoke1.ok && postRevoke2.ok, 'both sides can still chat after revoke');
check(postRevoke1.message.eligible === false && postRevoke2.message.eligible === false, 'messages after revoke are never eligible for matching');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('撤回之后，还是可以继续聊天的') && chatHtml.includes('嗯，我在的'), 'chat still shows messages normally (no opacity change)');
check(!/class="bubble"[^>]*style=/.test(chatHtml) && !/style="opacity/.test(chatHtml), 'revoked chat bubbles are not faded');
A.adminAdvanceDay(1);
let settle2 = A.adminSettle();
abItem = settle2.run.items.find((it) => it.conv_id === convId);
abText = abItem.lines.join(' ');
check(abItem.code === 'frozen', 'settlement skips revoked conversation with outcome frozen');
check(/已有派生保留，不删除、不回溯重算：现有 1 个观察日/.test(abText), 'log: derived retained (1 observation day)');
check(/动态冻结在最后一次结算结果：存储存在感 0\.600；存储卡片透明度 0\.68/.test(abText), 'log: stored frozen value = last settlement result (0.600 / 0.68)');
check(/撤回后新增消息 2 条/.test(abText) && /普通聊天照常/.test(abText), 'log: 2 post-revoke messages, ordinary chat continues, not extracted');
check(/排序与透明度不更新/.test(abText), 'log: order & opacity not updated');
conv = state().conversations[convId];
check(conv.dynamics.presence === 0.6 && conv.dynamics.opacity === 0.68 && conv.dynamics.frozen === true, 'frozen dynamics unchanged after settlement');
const cardFrozen = api.conversationCard(state(), conv, 'u_a');
check(cardFrozen.dynamics.state === 'frozen' && cardFrozen.consent.frozen === true && cardFrozen.consent.effective === false, 'card DTO: frozen state + consent frozen');
adminHtml = view({ name: 'admin' });
check(adminHtml.includes('已撤回 · 停止更新 / 冻结') && adminHtml.includes('动态冻结在最后一次结算结果'), 'admin shows frozen run details');

/* ================================================================
 * 8. Re-grant → frozen until next settlement → only new messages
 * ================================================================ */
section('8. re-consent: frozen until next settlement, only new messages');
A.switchAccount('u_a');
A.grantConsent('u_a', convId);
conv = state().conversations[convId];
check(S.consentView(conv, 'u_a').effective === true, 'both granted again → effective');
check(conv.dynamics.frozen === true && conv.dynamics.state === 'frozen', 're-granted but still frozen until next settlement');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('待下次结算恢复') && chatHtml.includes('双方已重新同意'), 'chat chip + banner explain pending unfreeze');
const frozenSheet = sheet({ type: 'consent', convId });
check(frozenSheet.includes('你们已重新同意') && frozenSheet.includes('下一次结算后恢复更新'), 'consent sheet explains re-consent pending settlement');
checkHtml(frozenSheet, 'consent sheet (re-granted)');
const regrantA = A.sendMessage('u_a', convId, '重新同意之后，我还在。');
A.switchAccount('u_b');
const regrantB = A.sendMessage('u_b', convId, '好呀，我们继续慢慢聊。');
check(regrantA.message.eligible === true && regrantB.message.eligible === true, 'messages after re-consent are eligible (new epoch)');
A.adminAdvanceDay(1);
let settle3 = A.adminSettle();
abItem = settle3.run.items.find((it) => it.conv_id === convId);
abText = abItem.lines.join(' ');
check(abItem.code === 'processed', 'next settlement processes re-consented conversation');
check(/本次处理同意后新增的消息 2 条/.test(abText), 'only the 2 new messages are extracted');
check(/本次处理同意后新增的消息 2 条/.test(abText) && /窗口内另有 6 条消息未处于双方有效同意/.test(abText), 'only new messages are counted; 2 revoked-gap + 4 pre-consent messages in window are not back-filled');
conv = state().conversations[convId];
check(conv.dynamics.frozen === false && conv.dynamics.state === 'active', 'frozen cleared by successful settlement');
check(conv.dynamics.settled_day === 3, 'settled_day advanced to day 3');
const cardAfterRegrant = api.conversationCard(state(), conv, 'u_a');
check(cardAfterRegrant.consent.effective === true && cardAfterRegrant.consent.frozen === false, 'card DTO: effective + unfrozen');
check(cardAfterRegrant.consent.effective_since === S.isoOf(state().conversations[convId].consent.u_a.day, state().conversations[convId].consent.u_a.time), 'effective_since = newer grant epoch start');

/* ================================================================
 * 9. Friend flow (two-sided), pinned, contacts, excluded from recs
 * ================================================================ */
section('9. friends: two-sided confirm, pinned, contacts');
A.switchAccount('u_a');
const req = A.requestFriend('u_a', convId);
check(req.ok && state().conversations[convId].friend.status === 'pending' && state().conversations[convId].friend.requester === 'u_a', 'A requests friend → pending');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('好友邀请已发出') && chatHtml.includes('切换为 周屿'), 'A sees pending-out banner with demo switch');
check(S.friendStateFor(state().conversations[convId], 'u_a') === 'pending_out', 'friend_state pending_out for A');
const friendSheetPendingOut = sheet({ type: 'friend', convId });
checkHtml(friendSheetPendingOut, 'friend sheet pending-out');
A.switchAccount('u_b');
check(S.friendStateFor(state().conversations[convId], 'u_b') === 'pending_in', 'friend_state pending_in for B');
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('想和你成为好友') && chatHtml.includes('加好友需要双方确认'), 'B sees incoming request banner');
check(chatHtml.includes('和「用于匹配」是两件事'), 'friend confirm explicitly separate from matching consent');
const friendSheetIn = sheet({ type: 'friend', convId });
checkHtml(friendSheetIn, 'friend sheet pending-in');
A.acceptFriend('u_b', convId);
conv = state().conversations[convId];
check(conv.friend.status === 'friends', 'B confirms → friends');
A.switchAccount('u_a'); /* back to A for A-perspective views */
chatHtml = view({ name: 'chat', convId });
check(chatHtml.includes('好友 · 一直保留') && chatHtml.includes('你们成为了好友'), 'chat shows friend status + system line');
check(S.listContacts(state(), 'u_a').map((c) => c.peerId).sort().join(',') === 'u_b,u_e', 'A contacts include 周屿 + 苏小满');
check(S.listContacts(state(), 'u_b').map((c) => c.peerId).join(',') === 'u_a', 'B contacts include 林夏');
let listA = S.listChats(state(), 'u_a');
check(listA[0].isFriend && listA[1].isFriend && listA[0].opacity === 1 && listA[1].opacity === 1, 'two friend cards are pinned at top with opacity 1');
check(listA[0].peerId === 'u_b' || listA[0].peerId === 'u_e', 'friends at top');
chatList = S.listChats(state(), 'u_a');
const abCard = chatList.find((c) => c.convId === convId);
check(abCard.isFriend && abCard.pinned && abCard.opacity === 1 && abCard.presence === 1 && abCard.dynamicsState === 'friend', 'A–B card pinned, presence 1, opacity 1, state friend');
check(S.listRecommendations(state(), 'u_a').every((r) => r.candidate_id !== 'u_b'), 'friend not in recommendations');
const hideFriend = A.hideConversation('u_a', convId);
check(hideFriend.ok === false && /好友会话/.test(hideFriend.reason || ''), 'friend conversation cannot be hidden');
/* friend + effective: still participates in settlement; card stays pinned / 1.00 (no skipped_friend) */
A.adminAdvanceDay(1); /* day 4 */
let settle4 = A.adminSettle();
abItem = settle4.run.items.find((it) => it.conv_id === convId);
check(abItem.code === 'skipped_no_messages', 'friend + effective, no new messages → skipped_no_messages (never skipped_friend)');
check(/好友关系不改变匹配同意/.test(abItem.lines.join(' ')) && /好友置顶，卡片透明度保持 1\.00/.test(abItem.lines.join(' ')), 'friend log: still settled under effective consent; pinned card stays 1.00');
chatList = S.listChats(state(), 'u_a');
const abCardFriend1 = chatList.find((c) => c.convId === convId);
check(abCardFriend1.isFriend && abCardFriend1.opacity === 1 && abCardFriend1.presence === 1 && abCardFriend1.dynamicsState === 'friend', 'friend card remains full opacity / pinned while still in settlement');
/* friend messages are eligible while both consent */
const abMsgA = A.sendMessage('u_a', convId, '好朋友之间也继续慢慢聊。');
A.switchAccount('u_b');
const abMsgB = A.sendMessage('u_b', convId, '好呀，周末一起走走。');
check(abMsgA.ok && abMsgB.ok && abMsgA.message.eligible === true && abMsgB.message.eligible === true, 'messages between friends are eligible when both granted (friend does not change consent)');
A.switchAccount('u_a');
A.adminAdvanceDay(1); /* day 5 */
let settle5 = A.adminSettle();
abItem = settle5.run.items.find((it) => it.conv_id === convId);
check(abItem.code === 'processed' && /本次处理同意后新增的消息 2 条/.test(abItem.lines.join(' ')) && /好友关系不改变匹配同意/.test(abItem.lines.join(' ')), 'friend + effective + new messages → processed (friend still extracted / settled)');
/* revoke after friendship: consent frozen (revoked only) but friend card stays pinned / 1.00 */
A.revokeConsent('u_b', convId);
conv = state().conversations[convId];
check(conv.consent.u_b.status === 'revoked', 'B revokes consent after friendship');
A.adminAdvanceDay(1); /* day 6 */
let settle6 = A.adminSettle();
abItem = settle6.run.items.find((it) => it.conv_id === convId);
check(abItem.code === 'frozen', 'friend + revoked peer consent → frozen (no skipped_friend)');
const frzText = abItem.lines.join(' ');
check(/好友关系不改变匹配同意：本段未达有效同意，不抽取；卡片仍置顶、不淡化/.test(frzText) && /好友置顶，卡片透明度保持 1\.00/.test(frzText), 'frozen friend log: consent frozen, card still pinned / not faded');
chatList = S.listChats(state(), 'u_a');
const abCardFriend2 = chatList.find((c) => c.convId === convId);
check(abCardFriend2.isFriend && abCardFriend2.opacity === 1 && abCardFriend2.presence === 1 && abCardFriend2.dynamicsState === 'friend', 'friend card remains full opacity / pinned even with revoked consent');
const cardFriend = api.conversationCard(state(), conv, 'u_a');
check(cardFriend.pinned === true && cardFriend.is_friend === true && cardFriend.friend_state === 'friends' && cardFriend.dynamics.state === 'friend', 'card DTO: friend is pinned, dynamics state friend, presence/opacity 1');
check(cardFriend.consent.my_status === 'granted' && cardFriend.consent.peer_status === 'revoked' && cardFriend.consent.frozen === true && cardFriend.consent.effective === false, 'card DTO: revoked peer consent frozen independently from friendship');
const cardFriendB = api.conversationCard(state(), conv, 'u_b');
check(cardFriendB.consent.my_status === 'revoked' && cardFriendB.consent.peer_status === 'granted' && cardFriendB.dynamics.state === 'friend', 'card DTO (B view): own revoked consent while friend card stays pinned');
const settleAllCodes = state().runs.reduce((acc, r) => acc.concat(r.items.map((it) => it.code)), []);
check(settleAllCodes.every((c) => OUTCOMES.indexOf(c) !== -1), 'all runs so far use API outcome codes only (' + Array.from(new Set(settleAllCodes)).join(', ') + ')');
chatsHtml = view({ name: 'chats' });
checkHtml(chatsHtml, 'chats view after friend');
check(chatsHtml.includes('好友 · 置顶'), 'friend badge visible in list');
const contactsHtml = view({ name: 'contacts' });
checkHtml(contactsHtml, 'contacts view');
check(contactsHtml.includes('周屿') && contactsHtml.includes('苏小满') && contactsHtml.includes('不再被淡化'), 'contacts page lists friends & permanence copy');

/* ================================================================
 * 10. Hide / end / restore, history (only self)
 * ================================================================ */
section('10. hide / end / restore / history');
A.switchAccount('u_a');
let hist = S.listHistory(state(), 'u_a');
check(hist.map((h) => h.kind).sort().join(',') === 'ended,hidden', 'history contains 江晚(hidden) + 陈予安(ended)');
const hideSheet = sheet({ type: 'confirm-hide', convId: 'conv_u_a_u_j' });
checkHtml(hideSheet, 'confirm-hide sheet');
check(hideSheet.includes('不会自动把它放回来') && hideSheet.includes('只有你可以从历史恢复'), 'hide confirmation explains no auto-return + self-only restore');
const hideRes = A.hideConversation('u_a', 'conv_u_a_u_j');
check(hideRes.ok === true, 'A hides 许青禾 conversation');
check(S.listChats(state(), 'u_a').every((c) => c.convId !== 'conv_u_a_u_j'), 'hidden conversation disappears from A list');
check(S.listHistory(state(), 'u_a').some((h) => h.convId === 'conv_u_a_u_j' && h.kind === 'hidden'), 'hidden conversation appears in A history');
const endRes = A.endConversation('u_a', 'conv_u_a_u_f');
check(endRes.ok === true, 'A ends 顾青柠 conversation');
check(S.listChats(state(), 'u_a').every((c) => c.convId !== 'conv_u_a_u_f'), 'ended conversation leaves A list');
let historyHtml = view({ name: 'history' });
checkHtml(historyHtml, 'history view');
check(historyHtml.includes('江晚') && historyHtml.includes('陈予安') && historyHtml.includes('许青禾') && historyHtml.includes('顾青柠'), 'history lists all hidden/ended conversations');
check(historyHtml.includes('已隐藏') && historyHtml.includes('已结束') && historyHtml.includes('恢复到会话列表'), 'history shows badges + restore actions');
check(historyHtml.includes('只有你可以恢复') && historyHtml.includes('不会主动把对方再推荐给你'), 'history copy explains self-only restore & no re-recommendation');
const restoreRes = A.restoreConversation('u_a', 'conv_u_a_u_j');
check(restoreRes.ok && S.listChats(state(), 'u_a').some((c) => c.convId === 'conv_u_a_u_j'), 'restore puts conversation back into A chat list');
check(S.listHistory(state(), 'u_a').every((h) => h.convId !== 'conv_u_a_u_j'), 'restored conversation leaves history');
check(S.listRecommendations(state(), 'u_a').every((r) => r.candidate_id !== 'u_j'), 'restored person is NOT re-added to recommendations');
A.restoreConversation('u_a', 'conv_u_a_u_f');
check(A.restoreConversation('u_b', 'conv_u_a_u_g').ok === false, 'B cannot restore A-only ended conversation (B is not participant of conv_u_a_u_g)');
/* settlement after time travel keeps hidden/ended conversations out of ranking */
check(state().currentDay === 6, 'time travel state: day 6 before final check');
A.adminAdvanceDay(1);
const settleH = A.adminSettle();
const hidItem = settleH.run.items.find((it) => it.conv_id === 'conv_u_a_u_c');
check(!!hidItem, 'settlement includes all conversations after time travel');

/* ================================================================
 * 11. Relationship expectations, block / report, rec pool
 * ================================================================ */
section('11. expectations, block, report, rec filters');
A.switchAccount('u_a');
let meHtml = view({ name: 'me' });
checkHtml(meHtml, 'me view');
check(meHtml.includes('顺其自然') && meHtml.includes('只交朋友') && meHtml.includes('只想恋爱') && meHtml.includes('仅作参考'), 'me shows expectation options + soft default');
check(meHtml.includes('隐私与同意记录') && meHtml.includes('按对话进行'), 'me has privacy/consent records section (per conversation)');
check(meHtml.includes('你已撤回同意') && meHtml.includes('对方已撤回同意') && meHtml.includes('双方已同意'), 'me consent records reflect own revocation (温以宁), peer revocation (周屿), and effective consent (沈知夏)');
check(meHtml.includes('只停止后续更新') && meHtml.includes('不删除、不回溯'), 'me explains stop-update + retained-derived rule');
check(meHtml.includes('只读'), 'me has read-only profile entry');
/* matching preference: slider aligned to matching_preference.stated_similarity (0 相近 · 0.5 中性 · 1 互补) */
check(meHtml.includes('id="matching-pref"') && meHtml.includes('type="range"') && meHtml.includes('value="0.5"') && meHtml.includes('都可以，看缘分（中性）'), 'me shows 相近↔互补 slider mapped to stated_similarity (default 0.5)');
const prefView = api.profileMe(state(), 'u_a').matching_preference;
check(prefView && prefView.stated_similarity === 0.5 && prefView.updated_at === null, 'GET /me DTO matching_preference default {stated_similarity:0.5, updated_at:null}');
check(A.setMatchingPreference('u_a', 0.8) === true, 'setMatchingPreference accepts 0..1 (0.8)');
const prefAfter = api.matchingPreference(state(), 'u_a');
check(prefAfter.stated_similarity === 0.8 && typeof prefAfter.updated_at === 'string' && prefAfter.updated_at.length > 0, 'matching_preference returns stated_similarity + updated_at after PUT');
const mePrefHtml = view({ name: 'me' });
check(/id="matching-pref"[^>]*value="0\.8"/.test(mePrefHtml) && mePrefHtml.includes('略偏互补'), 'me slider reflects 0.8 and label 略偏互补');
check(A.setMatchingPreference('u_a', 1.2) === false && A.setMatchingPreference('u_a', -0.1) === false, 'setMatchingPreference rejects out-of-range values (422-like guard)');
const meDto = api.profileMe(state(), 'u_a');
check(Object.keys(meDto).includes('matching_preference') && Object.keys(meDto.matching_preference).sort().join(',') === 'stated_similarity,updated_at', 'MeResponse includes matching_preference{stated_similarity, updated_at}');
check(meDto.onboarding && meDto.onboarding.completed === true && meDto.onboarding.total_questions === 11, 'MeResponse includes onboarding progress summary (11 illustrative questions)');
check(A.setMatchingPreference('u_a', 0.5) === true, 'reset matching preference to neutral 0.5');
check(S.listRecommendations(state(), 'u_a').length === 3, 'stated_similarity does not change the prototype recommendation pool (only a prior)');

A.setExpectation('u_a', 'romance_only');
let recNow = S.listRecommendations(state(), 'u_a').map((r) => r.candidate_id);
check(recNow.indexOf('u_k') === -1 && recNow.indexOf('u_d') !== -1 && recNow.indexOf('u_l') !== -1, 'romance_only excludes 白露 (friend_only), keeps 陆澈 / 闻川');
recsHtml = view({ name: 'recommendations' });
check(recsHtml.includes('只想恋爱') && recsHtml.includes('明确条件') && recsHtml.includes('暂时不会出现在这里'), 'rec list explains explicit hard condition without naming excluded person');
A.setExpectation('u_a', 'friend_only');
recNow = S.listRecommendations(state(), 'u_a').map((r) => r.candidate_id);
check(recNow.indexOf('u_l') === -1 && recNow.indexOf('u_k') !== -1, 'friend_only excludes 闻川 (romance_only), keeps 白露');
meHtml = view({ name: 'me' });
check(meHtml.includes('只交朋友') && meHtml.includes('会作为明确的匹配条件'), 'me shows explicit hard condition note after switch');
A.setExpectation('u_a', 'open');
recNow = S.listRecommendations(state(), 'u_a').map((r) => r.candidate_id);
check(recNow.sort().join(',') === ['u_d', 'u_k', 'u_l'].sort().join(','), 'open → 3 remaining candidates (周屿 already chatting)');

/* block from recommendation detail — 48h default: only removes from recommendations / gate; no unblock in UI */
const blockSheet = sheet({ type: 'confirm-block', targetId: 'u_k', convId: null, from: 'detail' });
checkHtml(blockSheet, 'confirm-block sheet');
check(blockSheet.includes('对方不会收到通知') && blockSheet.includes('不提供解除屏蔽') && blockSheet.includes('会话和消息都会保留'), 'block confirmation: silent, keeps conversation, no unblock in 48h');
check(!blockSheet.includes('移入「历史恢复」'), 'block confirmation no longer claims it hides the conversation');
A.blockUser('u_a', 'u_k');
recNow = S.listRecommendations(state(), 'u_a').map((r) => r.candidate_id);
check(recNow.indexOf('u_k') === -1 && recNow.indexOf('u_d') !== -1, 'blocking 白露 removes immediately from rec list');
meHtml = view({ name: 'me' });
check(meHtml.includes('白露') && meHtml.includes('48 小时演示内不提供解除屏蔽'), 'blocked list in 我的 is read-only (no unblock) and explains 48h rule');
check(!meHtml.includes('data-action="unblock-user"'), 'no unblock action rendered in 我的');
check(typeof A.unblockUser === 'undefined', 'unblock action removed from store (48h no unblock)');
const blockedDetailGuard = S.listRecommendations(state(), 'u_a').every((r) => r.candidate_id !== 'u_k');
check(blockedDetailGuard, 'blocked candidate excluded from DTO rec list');

/* report */
const reportSheet = sheet({ type: 'report', targetId: 'u_l', convId: null, from: 'detail', reasons: [], note: '', alsoBlock: false });
checkHtml(reportSheet, 'report sheet');
check(reportSheet.includes('对方不会收到通知') && reportSheet.includes('最接近的原因'), 'report sheet explains privacy + reasons');
check(reportSheet.includes('提交反馈') && /disabled/.test(reportSheet), 'report submit disabled until a reason is chosen');
ui.sheet = { type: 'report', targetId: 'u_l', convId: null, from: 'detail', reasons: ['让我觉得不舒服的表达'], note: '演示用', alsoBlock: false };
const reportSheet2 = V.renderSheet(state(), ui, { name: 'rec', peerId: 'u_l' });
ui.sheet = null;
checkHtml(reportSheet2, 'report sheet selected');
check(!/disabled/.test(reportSheet2.match(/<button class="btn" data-action="submit-report"[^>]*>/)[0] || ''), 'report submit enabled after choosing a reason');
A.reportUser('u_a', 'u_l', { reasons: ['让我觉得不舒服的表达'], note: '演示用', alsoBlock: false });
recNow = S.listRecommendations(state(), 'u_a').map((r) => r.candidate_id);
check(recNow.indexOf('u_l') === -1 && recNow.indexOf('u_d') !== -1, 'reporting 闻川 removes from rec list (safety baseline)');
const auditText = state().audit.map((a) => a.text).join(' | ');
check(/提交了对 闻川 的反馈/.test(auditText) && /屏蔽了 白露/.test(auditText) && !/解除了/.test(auditText), 'audit log records safety events (no unblock event)');
const adminFinal = view({ name: 'admin' });
checkHtml(adminFinal, 'admin final view');
check(adminFinal.includes('最近同意 / 好友 / 安全事件') && adminFinal.includes('屏蔽') && adminFinal.includes('反馈'), 'admin audit section shows safety events');

/* block from chat: keeps entry visible, composer usable, consent/dynamics untouched (契约 §9.2 / T10) */
const blockInChat = A.blockUser('u_a', 'u_i'); /* 温以宁 existing conv (already frozen by revoke) */
check(blockInChat.ok, 'block 温以宁 from chat');
check(state().conversations['conv_u_a_u_i'].visibility.u_a === 'active', 'block does not hide the conversation');
check(S.listChats(state(), 'u_a').some((c) => c.convId === 'conv_u_a_u_i'), 'blocked conversation stays in chat list');
check(!S.listHistory(state(), 'u_a').some((h) => h.convId === 'conv_u_a_u_i'), 'blocked conversation is not moved into history');
const blockedChatHtml = view({ name: 'chat', convId: 'conv_u_a_u_i' });
checkHtml(blockedChatHtml, 'blocked chat view');
check(blockedChatHtml.includes('你已屏蔽对方') && blockedChatHtml.includes('48 小时演示内不提供解除屏蔽') && blockedChatHtml.includes('普通聊天照常'), 'blocked chat banner explains scope + no unblock');
check(!blockedChatHtml.includes('data-action="unblock-user"') && !/id="chat-input"[^>]*disabled/.test(blockedChatHtml), 'blocked chat: no unblock button, composer not disabled');
const blockedSend = A.sendMessage('u_a', 'conv_u_a_u_i', '屏蔽之后，普通聊天仍然可以继续。');
check(blockedSend.ok && blockedSend.message.eligible === false, 'blocked chat still allows sending; revoked consent keeps the message ineligible');
check(state().conversations['conv_u_a_u_i'].dynamics.presence === 0.249 && state().conversations['conv_u_a_u_i'].consent.u_a.status === 'revoked', 'block does not touch dynamics/consent; frozen comes only from the earlier revoke');

/* block on an effective friend conversation: consent stays effective, no frozen, still settles */
const sxBefore = JSON.stringify({ c: state().conversations['conv_u_a_u_e'].consent.u_a.status, d: state().conversations['conv_u_a_u_e'].dynamics.state, p: state().conversations['conv_u_a_u_e'].dynamics.presence, o: state().conversations['conv_u_a_u_e'].dynamics.opacity });
A.blockUser('u_a', 'u_e');
const se = state().conversations['conv_u_a_u_e'];
const sxAfter = JSON.stringify({ c: se.consent.u_a.status, d: se.dynamics.state, p: se.dynamics.presence, o: se.dynamics.opacity });
check(sxBefore === sxAfter && S.consentView(se, 'u_a').effective === true && S.consentView(se, 'u_a').frozen === false, 'block does not change consent / dynamics / frozen on an effective friend conversation');
check(S.listChats(state(), 'u_a').some((c) => c.convId === 'conv_u_a_u_e' && c.pinned && c.opacity === 1), 'blocked friend conversation stays pinned / opacity 1');
check(S.listContacts(state(), 'u_a').some((c) => c.peerId === 'u_e'), 'block does not remove the friend from contacts / 通讯录');
const blockedFriendSend = A.sendMessage('u_a', 'conv_u_a_u_e', '屏蔽不影响好友会话的普通聊天。');
check(blockedFriendSend.ok && blockedFriendSend.message.eligible === true, 'block does not forbid sending; friend + effective consent → eligible');
A.adminAdvanceDay(1);
const settleBlocked = A.adminSettle();
const seItem = settleBlocked.run.items.find((it) => it.conv_id === 'conv_u_a_u_e');
check(seItem.code === 'processed' && /存在屏蔽：只影响推荐池与匹配底线 gate/.test(seItem.lines.join(' ')) && /好友关系不改变匹配同意/.test(seItem.lines.join(' ')), 'blocked + effective friend still processed by settlement (no skipped_blocked / skipped_friend)');
check(/好友置顶，卡片透明度保持 1\.00/.test(seItem.lines.slice(-1)[0]), 'blocked friend order line stays pinned 1.00');

/* all sheet types render clean */
['account', 'reset', 'more'].forEach((t) => {
  const html = sheet(t === 'account' ? { type: 'account' } : t === 'reset' ? { type: 'reset' } : { type: 'more', convId: 'conv_u_a_u_i' });
  checkHtml(html, 'sheet ' + t);
});
const moreFriend = sheet({ type: 'more', convId: convId });
checkHtml(moreFriend, 'sheet more (friend)');
check(moreFriend.includes('好友会话会一直保留') && !moreFriend.includes('隐藏这段对话'), 'friend more-sheet hides hide/end options');

/* ================================================================
 * 12. Reset → skip-round onboarding path → sparse reasons fallback
 * ================================================================ */
section('12. reset, skip-round path & sparse reasons');
A.adminReset();
s = state();
check(s.currentUser === null && Object.keys(s.conversations).length === 7 && s.runs.length === 1, 'admin reset restores seeds');
A.login('u_a');
obHtml = view({ name: 'onboarding' });
A.onboardingSelect('u_a', 'q1', 'q1_growth');
A.onboardingNext('u_a');
check(state().onboarding.u_a.index === 1 && state().onboarding.u_a.answers.q1 === 'q1_growth', 'answering q1 then 下一题 moves to q2 and keeps the answer');
/* test skipping current question */
A.onboardingSkipCurrent('u_a'); /* skips q2, index → 2 */
check(state().onboarding.u_a.index === 2 && state().onboarding.u_a.skipped.q2 === true && state().onboarding.u_a.answers.q2 === undefined, '跳过这题 marks q2 skipped without an answer and advances');
check(state().onboarding.u_a.completed === false, 'still in progress after partial answers');
A.onboardingSkipRound('u_a');
s = state();
check(s.onboarding.u_a.completed === true, '先跳过这一轮 completes onboarding');
check(s.profiles.u_a.traits.length === 1 && s.profiles.u_a.traits[0] === 'values.growth', 'profile built only from answered question (q1); skipped q2 adds nothing');
profileHtml = view({ name: 'profile' });
checkHtml(profileHtml, 'profile (partial answers)');
check(profileHtml.includes('一起成长') && profileHtml.includes('还没聊到'), 'partial profile shows known tag and gentle empty groups');
const sparseDetail = api.recommendationDetail(state(), 'u_a', 'u_b');
check(sparseDetail.reasons.every((r) => r.type === 'common'), 'sparse answers → only justified common reason, no fabricated complement');
const sparseRecs = view({ name: 'recommendations' });
checkHtml(sparseRecs, 'recommendations (sparse)');
const fallbackAfterReset = A.onboardingSkipRound('u_b'); /* B already completed: no-op */
A.adminReset();
A.login('u_a');
A.onboardingSkipRound('u_a');
s = state();
check(s.profiles.u_a.traits.length === 0 && s.profiles.u_a.line === '还有很多地方，等以后慢慢了解。', 'skip-round with no answers → honest fallback profile');
const emptyDetail = api.recommendationDetail(state(), 'u_a', 'u_b');
check(emptyDetail.reasons.length === 0 && emptyDetail.note === MOCK.reasonTemplates.fallback.noTraits, 'no traits → no fabricated reasons, gentle fallback note');
let emptyDetailHtml = view({ name: 'rec', peerId: 'u_b' });
checkHtml(emptyDetailHtml, 'detail (no reasons)');
check(emptyDetailHtml.includes(MOCK.reasonTemplates.fallback.noTraits), 'empty reasons show honest fallback text');
let emptyRecsHtml = view({ name: 'recommendations' });
check(emptyRecsHtml.includes('周屿') && emptyRecsHtml.includes('陆澈'), 'recommendations still appear when profile is sparse (exploration)');
A.adminReset();
A.login('u_a');
A.onboardingSkipRound('u_a');
const skipConv = A.ensureConversation('u_a', 'u_b');
const skipChatHtml = view({ name: 'chat', convId: skipConv });
checkHtml(skipChatHtml, 'chat after skip-round');
check(countClass(skipChatHtml, 'topic') === 3, 'skipped onboarding still allows direct chat + topics');

/* T7: revoke after only one-sided consent, before ever becoming effective → no dynamics row, no freeze */
const t7ConvId = A.ensureConversation('u_a', 'u_d'); /* both none */
A.grantConsent('u_a', t7ConvId); /* B never grants */
A.revokeConsent('u_a', t7ConvId);
const t7Conv = state().conversations[t7ConvId];
check(S.consentView(t7Conv, 'u_a').effective === false && S.consentView(t7Conv, 'u_a').frozen === false && t7Conv.dynamics.frozen === false && t7Conv.dynamics.state === 'default', 'T7: revoke before any effective epoch → no dynamics row, frozen=false, state default');
A.adminAdvanceDay(1);
const settleT7 = A.adminSettle();
const t7Item = settleT7.run.items.find((it) => it.conv_id === t7ConvId);
const t7Text = t7Item.lines.join(' ');
check(t7Item.code === 'skipped_not_effective' && /撤回发生在首次双方有效同意 \/ 结算之前/.test(t7Text) && !/动态冻结在最后一次结算结果/.test(t7Text), 'T7: settle → skipped_not_effective (not frozen), explains no dynamics to freeze');
check(state().conversations[t7ConvId].dynamics.frozen === false && state().conversations[t7ConvId].dynamics.state === 'default', 'T7: conversation stays unfrozen/default after settlement');
check(settleT7.run.items.every((it) => OUTCOMES.indexOf(it.code) !== -1), 'T7 run outcomes use API enum only');

/* ================================================================
 * 13. Static wiring & no-network checks
 * ================================================================ */
section('13. static wiring, no answers/score, no network');
const appSrc = fs.readFileSync(path.join(ROOT, 'js/app.js'), 'utf8');
const viewsSrc = fs.readFileSync(path.join(ROOT, 'js/views.js'), 'utf8');
const storeSrc = fs.readFileSync(path.join(ROOT, 'js/store.js'), 'utf8');
const mockSrc = fs.readFileSync(path.join(ROOT, 'js/mock-data.js'), 'utf8');
const htmlSrc = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const cssSrc = fs.readFileSync(path.join(ROOT, 'css/app.css'), 'utf8');

const handlerKeys = new Set();
Array.from(appSrc.matchAll(/^    '([a-z][a-z0-9-]*)': function/gm)).forEach((m) => handlerKeys.add(m[1]));
const actionKeys = new Set();
Array.from(viewsSrc.matchAll(/data-action="([a-z][a-z0-9-]*)"/g)).forEach((m) => actionKeys.add(m[1]));
['do-hide', 'do-end'].forEach((a) => actionKeys.add(a)); /* built dynamically in the confirm sheet */
const missing = Array.from(actionKeys).filter((a) => !handlerKeys.has(a));
check(missing.length === 0, 'every data-action in views has a handler in app.js' + (missing.length ? ' → missing: ' + missing.join(', ') : ''));
const unusedHandlers = Array.from(handlerKeys).filter((k) => !actionKeys.has(k));
console.log('  (info) handlers not statically referenced in views: ' + (unusedHandlers.join(', ') || 'none') + ' [handled by keydown/enter or aliases]');
check(handlerKeys.has('send-message') && handlerKeys.has('grant-consent') && handlerKeys.has('do-revoke') && handlerKeys.has('admin-settle'), 'key handlers present in app.js');
/* alignment guards: no unblock UI/action, no legacy outcome codes, new outcome codes + preference slider wired */
check(!/unblock-user|unblockUser/.test(appSrc + viewsSrc + storeSrc), 'no unblock action / handler / label left in code (48h no unblock)');
['skipped_not_consented', 'skipped_revoked', 'skipped_friend', 'skipped_blocked'].forEach((c) => {
  check(appSrc.indexOf(c) === -1 && viewsSrc.indexOf(c) === -1 && storeSrc.indexOf(c) === -1 && mockSrc.indexOf(c) === -1, 'legacy outcome code absent: ' + c);
});
check(!/'grace'/.test(appSrc) && !/'grace'/.test(viewsSrc) && !/'grace'/.test(storeSrc) && !/'grace'/.test(mockSrc), 'legacy outcome code absent: grace (grace is only a note / constant now)');
OUTCOMES.forEach((c) => check(storeSrc.indexOf(c) !== -1 && viewsSrc.indexOf(c) !== -1, 'API outcome code wired in store + views: ' + c));
check(viewsSrc.includes('data-field="matching-pref"') && appSrc.includes("'matching-pref'") && appSrc.includes('setMatchingPreference'), 'matching preference slider is wired (view data-field + change listener + action)');
check(!/data-action="set-matching-pref"/.test(viewsSrc) && !viewsSrc.includes('leanOptions'), 'old leaning buttons removed');
check(viewsSrc.includes('matching-pref-label') && cssSrc.includes('.pref-range'), 'slider label + CSS present');
check(storeSrc.includes('state.matching_preference') && storeSrc.includes('matchingPreferenceOf'), 'matching_preference state + helper present');

const sheetKeys = new Set();
Array.from(viewsSrc.matchAll(/data-sheet="([a-z][a-z0-9-]*)"/g)).forEach((m) => sheetKeys.add(m[1]));
const allowedSheets = ['account', 'reset', 'consent', 'confirm-revoke', 'friend', 'more', 'confirm-hide', 'confirm-end', 'confirm-block', 'report'];
check(Array.from(sheetKeys).every((k) => allowedSheets.indexOf(k) !== -1), 'every data-sheet type is handled: ' + Array.from(sheetKeys).join(', '));
const appSheetHandled = ['account', 'reset', 'consent', 'confirm-revoke', 'friend', 'more', 'confirm-hide', 'confirm-end', 'confirm-block', 'report'].every((k) => appSrc.indexOf("'" + k + "'") !== -1 && (viewsSrc.indexOf("sh.type === '" + k + "'") !== -1 || k === 'confirm-end' || k === 'reset'));
check(appSheetHandled, 'all sheet types are wired in app.js + renderSheet');

const networkPatterns = [/fetch\s*\(/, /XMLHttpRequest/, /new\s+WebSocket/, /sendBeacon/, /EventSource/, /import\s*\(/, /type="module"/];
[htmlSrc, cssSrc, appSrc, viewsSrc, storeSrc, mockSrc].forEach((src, idx) => {
  networkPatterns.forEach((re) => check(!re.test(src), 'no network/module API in ' + ['index.html', 'app.css', 'app.js', 'views.js', 'store.js', 'mock-data.js'][idx] + ' (' + re + ')'));
});
const extUrls = (htmlSrc + cssSrc + appSrc + viewsSrc + storeSrc + mockSrc).match(/https?:\/\/[^\s"'<>)]+/g) || [];
const nonXmlnsUrls = extUrls.filter((u) => u.indexOf('http://www.w3.org/') !== 0);
check(nonXmlnsUrls.length === 0, 'no external http(s) URLs in prototype files' + (nonXmlnsUrls.length ? ' → ' + nonXmlnsUrls.slice(0, 4).join(', ') : ''));
check(htmlSrc.indexOf('src="http') === -1 && htmlSrc.indexOf('href="http') === -1 && cssSrc.indexOf('@import') === -1 && cssSrc.indexOf('url(http') === -1, 'index/css reference no external assets');
check(cssSrc.indexOf('opacity: 1; /* messages are never faded by presence */') !== -1, 'CSS pins .bubble opacity to 1 (messages are never faded)');
check(/\.conv-wrap:hover,\s*\.conv-wrap:focus-within\s*\{\s*opacity:\s*1/.test(cssSrc), 'faded cards become fully readable on hover / keyboard focus');

/* admin/user separation of numbers: user-facing pages must not show "存在感" or "透明度" values */
['chats', 'recommendations', 'me', 'contacts', 'history'].forEach((name) => {
  const h = view({ name });
  check(!/存在感\s*[:：]?\s*\d/.test(h), 'user view ' + name + ' shows no presence numbers');
  check(!/透明度\s*[:：]?\s*\d/.test(h), 'user view ' + name + ' shows no opacity numbers');
  check(!/score|percent|排名第|分数\s*[:：]?\s*\d/i.test(h), 'user view ' + name + ' has no score/percent text');
});
const chatUserHtml = view({ name: 'chat', convId: 'conv_u_a_u_b' });
check(chatUserHtml.length > 100, 'chat view renders for final state');
check(!/存在感\s*[:：]?\s*\d/.test(chatUserHtml), 'chat shows no numeric presence');
const userFacingViews = ['login', 'onboarding', 'profile', 'recommendations', 'rec', 'chats', 'chat', 'contacts', 'me', 'history'];
userFacingViews.forEach((n) => {
  const route = n === 'rec' ? { name: 'rec', peerId: 'u_c' } : n === 'chat' ? { name: 'chat', convId: 'conv_u_a_u_c' } : { name: n };
  const h = V.renderView(route, state(), ui).html;
  checkHtml(h, 'final render: ' + n);
});

/* raw answers / other users' answers never appear outside onboarding */
const sensitiveRaw = ['先缓一缓，等情绪落地再慢慢聊', '窝在家里看点什么', '睡到自然醒，好好休息'];
['recommendations', 'chats', 'contacts', 'me', 'history', 'admin'].forEach((name) => {
  const h = view({ name });
  sensitiveRaw.forEach((raw) => check(!h.includes(raw), name + ' does not expose raw option text: ' + raw));
});
check(!/番茄牛腩/.test(view({ name: 'admin' })) && !/番茄牛腩/.test(view({ name: 'recommendations' })) && !/番茄牛腩/.test(view({ name: 'chats' })), 'chat content does not leak into admin/recs/chats');
check(!/raw_answer|answers\s*:/i.test(JSON.stringify(api.recommendationList(state(), 'u_a'))) && !/raw_answer/.test(JSON.stringify(api.recommendationDetail(state(), 'u_a', 'u_b'))), 'DTOs carry no answer fields');

/* scenario: expectation hard filter + block/report in fresh state */
A.adminReset();
A.login('u_a');
A.onboardingSkipRound('u_a');
check(S.listRecommendations(state(), 'u_a').length === 4, 'fresh rec pool length 4');
A.setExpectation('u_a', 'romance_only');
check(S.listRecommendations(state(), 'u_a').map((r) => r.candidate_id).indexOf('u_k') === -1, 'fresh: romance_only excludes 白露');
A.setExpectation('u_a', 'friend_only');
check(S.listRecommendations(state(), 'u_a').map((r) => r.candidate_id).indexOf('u_l') === -1, 'fresh: friend_only excludes 闻川');

/* R1: conversation-list tie-break = latest message time (messages only, no system events) → conversation_id asc; no message = oldest */
const r1Lu = A.ensureConversation('u_a', 'u_d'); /* 陆澈：无消息、presence .500 */
const r1Bai = A.ensureConversation('u_a', 'u_k'); /* 白露：无消息、presence .500 */
let r1Order = S.listChats(state(), 'u_a');
const r1Idx = (id) => r1Order.findIndex((c) => c.convId === id);
check(r1Idx('conv_u_a_u_f') < r1Idx(r1Lu) && r1Idx(r1Lu) < r1Idx(r1Bai),
  'R1: at equal presence, 顾青柠 (has messages) ranks before no-message 陆澈/白露; no-message ties resolve by conversation_id (u_d < u_k)');
const r1Sent = A.sendMessage('u_a', r1Bai, '白露你好，想认识一下。');
const r1Req = A.requestFriend('u_a', r1Lu); /* adds a day-0 system event to the still-empty 陆澈 conversation */
r1Order = S.listChats(state(), 'u_a');
const r1Idx2 = (id) => r1Order.findIndex((c) => c.convId === id);
check(r1Sent.ok && r1Req.ok && r1Idx2(r1Bai) < r1Idx2('conv_u_a_u_f') && r1Idx2('conv_u_a_u_f') < r1Idx2(r1Lu),
  'R1: latest message time (白露 day 0 > 顾青柠 seed > no-message 陆澈) breaks ties; day-0 system event / created_day on 陆澈 does not lift it');
check(typeof S.lastMessageTimeKey === 'function'
  && S.lastMessageTimeKey(state().conversations['conv_u_a_u_f']) < S.lastMessageTimeKey(state().conversations[r1Bai])
  && S.lastMessageTimeKey(state().conversations[r1Lu]) === null
  && S.lastActivityKey(state().conversations[r1Lu]) !== null,
  'R1 helper: lastMessageTimeKey = latest message only (null when no messages), excludes system events; lastActivityKey kept for contacts/history/me');

/* ================================================================
 * summary
 * ================================================================ */
const passed = results.filter((r) => r.ok).length;
console.log('\n============================================');
console.log('pi-love prototype self-test: ' + passed + ' passed, ' + failures + ' failed');
if (failures === 0) console.log('ALL CHECKS PASSED');
else console.log('FAILED CHECKS:\n' + results.filter((r) => !r.ok).map((r) => ' - ' + r.msg).join('\n'));
process.exitCode = failures ? 1 : 0;
