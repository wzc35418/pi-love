/* pi-love prototype — local state, mock domain rules, and API-shaped DTO builders.
 * Pure vanilla JS, no network. All data stays in localStorage (fallback: memory).
 */
(function () {
  'use strict';

  const MOCK = window.PILOVE_MOCK;
  const C = MOCK.constants;
  const NS = (window.PILove = window.PILove || {});

  let state = null;
  let storageOk = true;

  /* ---------------- small utilities ---------------- */

  function clone(x) { return JSON.parse(JSON.stringify(x)); }
  function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
  function round2(v) { return Math.round(v * 100) / 100; }
  function round3(v) { return Math.round(v * 1000) / 1000; }
  function sigmoid(z) { return 1 / (1 + Math.exp(-z)); }
  function pad2(n) { return String(n).padStart(2, '0'); }
  function nowTime() { const d = new Date(); return pad2(d.getHours()) + ':' + pad2(d.getMinutes()); }
  function minOfTime(t) { const p = String(t || '00:00').split(':'); return (parseInt(p[0], 10) || 0) * 60 + (parseInt(p[1], 10) || 0); }
  function dayOfTime(day, time) { return day * 1440 + minOfTime(time); }

  function dayLabel(dayIndex) {
    const cal = MOCK.calendar;
    const dt = new Date(cal.baseYear, cal.baseMonth - 1, cal.baseDay + (dayIndex - cal.baseDayIndex));
    return (dt.getMonth() + 1) + '月' + dt.getDate() + '日';
  }
  function windowLabel(day) { return dayLabel(day - C.window_days) + ' – ' + dayLabel(day - 1); }
  function timeOfDayLabel(day, time) {
    return dayLabel(day) + ' ' + time;
  }
  function dateObjOfDay(dayIndex) {
    const cal = MOCK.calendar;
    return new Date(cal.baseYear, cal.baseMonth - 1, cal.baseDay + (dayIndex - cal.baseDayIndex));
  }
  /* YYYY-MM-DD (mock logical date; aligns with date fields in docs/prototype/api) */
  function dateOfDay(dayIndex) {
    if (dayIndex === null || dayIndex === undefined) return null;
    const dt = dateObjOfDay(dayIndex);
    return dt.getFullYear() + '-' + pad2(dt.getMonth() + 1) + '-' + pad2(dt.getDate());
  }
  /* mock ISO-ish timestamp for a logical day + HH:MM (for DTO fields like effective_since / created_at) */
  function isoOf(dayIndex, time) {
    const dt = dateObjOfDay(dayIndex);
    const mins = minOfTime(time);
    dt.setHours(Math.floor(mins / 60), mins % 60, 0, 0);
    return dt.toISOString();
  }
  /* effective consent epoch start = max(granted_at of both users); null unless both are granted.
     Re-grant advances this epoch; messages before it do not enter matching (withdraw gap not back-filled). */
  function effectiveSinceOf(conv) {
    const granted = conv.users.map(function (u) { return conv.consent[u]; }).filter(function (c) { return c && c.status === 'granted'; });
    if (granted.length !== 2) return null;
    let latest = granted[0];
    granted.forEach(function (c) {
      if (c.day === null || c.day === undefined) return;
      if (latest.day === null || latest.day === undefined || dayOfTime(c.day, c.time) > dayOfTime(latest.day, latest.time)) latest = c;
    });
    if (latest.day === null || latest.day === undefined) return null;
    return isoOf(latest.day, latest.time);
  }

  function nameOf(userId) { return (MOCK.users[userId] && MOCK.users[userId].display_name) || userId; }
  function userOf(userId) { return MOCK.users[userId] || null; }
  function otherUser(conv, me) { return conv.users.find(function (u) { return u !== me; }); }
  function isParticipant(conv, me) { return !!conv && conv.users.indexOf(me) !== -1; }
  function pairLabel(conv) { return conv.users.map(nameOf).join(' ↔ '); }

  function avatarUrl(user) { return 'mock://avatar/' + user.tone + '/' + encodeURIComponent(user.initial); }
  function toUserDto(user) {
    if (!user) return null;
    return { id: user.id, display_name: user.display_name, avatar_url: avatarUrl(user) };
  }

  /* ---------------- storage ---------------- */

  function loadState() {
    try {
      const raw = window.localStorage.getItem(MOCK.storageKey);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && parsed.version === MOCK.version && parsed.conversations && parsed.onboarding) return parsed;
      }
    } catch (e) {
      storageOk = false;
    }
    const fresh = createInitialState();
    persist(fresh);
    return fresh;
  }

  function persist(next) {
    try { window.localStorage.setItem(MOCK.storageKey, JSON.stringify(next)); }
    catch (e) { storageOk = false; }
  }

  function save() { persist(state); }

  /* ---------------- profile helpers ---------------- */

  function profileOf(st, userId) {
    if (userId === 'u_a') return st.profiles.u_a || null;
    return st.profiles[userId] || MOCK.profiles[userId] || null;
  }

  function keyFamily(key) {
    const meta = MOCK.dimensionMeta[key];
    if (!meta) return '';
    if (meta.family === 'values') return 'values';
    if (meta.family === 'interests') return 'interests';
    return 'traits';
  }

  function buildProfileFromAnswers(answers) {
    const qs = MOCK.questionTree.questions;
    const keys = [];
    qs.forEach(function (q) {
      const a = answers[q.id];
      if (a === undefined || a === null) return;
      const ids = Array.isArray(a) ? a : [a];
      ids.forEach(function (oid) {
        const opt = q.options.find(function (o) { return o.id === oid; });
        if (!opt) return;
        opt.resolves.forEach(function (k) { if (keys.indexOf(k) === -1) keys.push(k); });
      });
    });
    const groups = { values: [], interests: [], style: [] };
    keys.forEach(function (k) {
      const meta = MOCK.dimensionMeta[k];
      const phrase = MOCK.phraseByKey[k];
      if (!meta || !phrase) return;
      if (meta.family === 'values') groups.values.push(phrase);
      else if (meta.family === 'interests') groups.interests.push(phrase);
      else if (meta.family === 'style' || meta.family === 'pace') groups.style.push(phrase);
    });
    const traits = keys.filter(function (k) {
      const meta = MOCK.dimensionMeta[k];
      return meta && meta.explainable && meta.family !== 'preference';
    });
    let line;
    if (!traits.length && !keys.length) {
      line = '还有很多地方，等以后慢慢了解。';
    } else {
      const parts = [];
      if (groups.values.length) parts.push('把「' + groups.values[0] + '」放在心上');
      if (groups.interests.length) {
        const ints = groups.interests.slice(0, 2);
        parts.push('喜欢' + ints.join('，也喜欢'));
      }
      if (groups.style.length) parts.push('相处时习惯' + groups.style[0]);
      line = parts.length ? parts.join('，') + '。' : '还有很多地方，等以后慢慢了解。';
    }
    const tags = groups.values.slice(0, 2).concat(groups.interests.slice(0, 2)).concat(groups.style.slice(0, 1));
    return {
      line: line,
      tags: tags,
      traits: traits,
      groups: {
        values: groups.values.slice(0, 3),
        interests: groups.interests.slice(0, 3),
        style: groups.style.slice(0, 3)
      },
      built_from_round: 1
    };
  }

  function profileSummaryOf(st, userId) {
    const p = profileOf(st, userId);
    if (!p) return { public_tags: [], public_line: '还没有太多介绍。' };
    return { public_tags: (p.tags || []).slice(0, 5), public_line: p.line || '' };
  }

  /* ---------------- explainable reasons (templates only; never numbers / answers / sensitive dims) ---------------- */

  function buildReasons(st, me, peerId) {
    const meP = profileOf(st, me);
    const peerP = profileOf(st, peerId);
    const myTraits = (meP && meP.traits) || [];
    const peerTraits = (peerP && peerP.traits) || [];
    const T = MOCK.reasonTemplates;
    if (!myTraits.length) return { reasons: [], note: T.fallback.noTraits };
    const reasons = [];
    const fams = ['values', 'interests', 'traits'];
    for (let i = 0; i < fams.length && reasons.length < 2; i++) {
      const fam = fams[i];
      const key = peerTraits.find(function (k) { return keyFamily(k) === fam && myTraits.indexOf(k) !== -1 && T.common[k]; });
      if (key) reasons.push({ type: 'common', label: T.labels.common, text: T.common[key], _key: key });
    }
    let complement = null;
    for (let i = 0; i < T.complement.length; i++) {
      const pat = T.complement[i];
      const aInB = myTraits.some(function (k) { return pat.keysA.indexOf(k) !== -1; }) && peerTraits.some(function (k) { return pat.keysB.indexOf(k) !== -1; });
      const bInA = myTraits.some(function (k) { return pat.keysB.indexOf(k) !== -1; }) && peerTraits.some(function (k) { return pat.keysA.indexOf(k) !== -1; });
      if (aInB || bInA) { complement = { type: 'complement', label: T.labels.complement, text: pat.text }; break; }
    }
    if (complement) reasons.push(complement);
    const cleaned = reasons.map(function (r) { return { type: r.type, label: r.label, text: r.text }; });
    return { reasons: cleaned, note: cleaned.length ? null : T.fallback.noCommonOrComplement };
  }

  /* ---------------- conversation helpers ---------------- */

  function findConvBetween(st, u1, u2) {
    const ids = Object.keys(st.conversations);
    for (let i = 0; i < ids.length; i++) {
      const c = st.conversations[ids[i]];
      if (c.users.indexOf(u1) !== -1 && c.users.indexOf(u2) !== -1) return c;
    }
    return null;
  }

  function hasConversationBetween(st, u1, u2) { return !!findConvBetween(st, u1, u2); }

  function isBlockedBy(st, by, target) {
    return st.blocks.some(function (b) { return b.by === by && b.target === target; });
  }
  function isBlockedPair(st, u1, u2) { return isBlockedBy(st, u1, u2) || isBlockedBy(st, u2, u1); }
  function hasReported(st, by, target) {
    return st.reports.some(function (r) { return r.by === by && r.target === target; });
  }
  function isReportedPair(st, u1, u2) { return hasReported(st, u1, u2) || hasReported(st, u2, u1); }

  /* matching_preference：{stated_similarity: 0..1, updated_at: ISO|null}
     0 = 更想认识相近的人，0.5 = 中性（默认），1 = 更想认识互补的人；只作先验，不进入画像 / 硬条件 / 推荐结果。
     字段名对齐 API 1.1.0-prototype（GET /me 必返 + GET/PUT /me/matching-preference）。 */
  function matchingPreferenceOf(st, me) {
    const pref = st.matching_preference && st.matching_preference[me];
    const v = pref && typeof pref.stated_similarity === 'number' && pref.stated_similarity >= 0 && pref.stated_similarity <= 1 ? pref.stated_similarity : 0.5;
    return { stated_similarity: v, updated_at: pref && pref.updated_at ? pref.updated_at : null };
  }

  function statedSimilarityOf(st, me) {
    return matchingPreferenceOf(st, me).stated_similarity;
  }

  function expectationConflict(st, u1, u2) {
    const e1 = st.expectations[u1] || 'open';
    const e2 = st.expectations[u2] || 'open';
    return (e1 === 'friend_only' && e2 === 'romance_only') || (e1 === 'romance_only' && e2 === 'friend_only');
  }

  function statusLabel(s) { return s === 'granted' ? '已同意' : s === 'revoked' ? '已撤回' : '未同意'; }
  function consentSummary(conv) {
    return conv.users.map(function (u) { return nameOf(u) + ' ' + statusLabel((conv.consent[u] || {}).status || 'none'); }).join(' / ');
  }

  function consentView(conv, me) {
    const peer = otherUser(conv, me);
    const my = (conv.consent[me] && conv.consent[me].status) || 'none';
    const peerStatus = (conv.consent[peer] && conv.consent[peer].status) || 'none';
    const effective = my === 'granted' && peerStatus === 'granted';
    return {
      conversation_id: conv.id,
      my_status: my,
      peer_status: peerStatus,
      effective: effective,
      effective_since: effective ? effectiveSinceOf(conv) : null,
      /* frozen = revocation freeze only: revoked → frozen until the next successful settlement after re-consent.
         block never pauses or freezes dynamics (契约 §9.2 / T10). Re-granted effective consent can still be frozen before settlement. */
      frozen: !!conv.dynamics.frozen
    };
  }

  function friendStateFor(conv, me) {
    if (conv.friend.status === 'friends') return 'friends';
    if (conv.friend.status === 'pending') return conv.friend.requester === me ? 'pending_out' : 'pending_in';
    return 'none';
  }

  function opacityFor(presence) { return clamp(C.opacity_floor + (1 - C.opacity_floor) * presence, 0, 1); }

  /* Simplified demo-only presence formula (the reference implementation lives in prototype/algo_ref). */
  function presenceFromSignals(sig) {
    const w = C.weights;
    const z = w.a7 * clamp(sig.a7 || 0, 0, 1)
      + w.l7 * clamp(sig.l7 || 0, 0, 1)
      + w.recency * clamp(sig.recency || 0, 0, 1)
      + w.mutual * clamp(sig.mutual || 0, 0, 1)
      - w.silent * Math.max(0, sig.silent || 0)
      - w.intercept;
    let p = clamp(C.presence_floor + (1 - C.presence_floor) * sigmoid(z), C.presence_floor, 0.97);
    if (sig.graceActive) p = Math.max(p, C.grace_presence);
    return { presence: round3(p), opacity: round2(opacityFor(p)) };
  }

  function syncDynamics(conv, st) {
    /* ConsentView.frozen 专指「撤回冻结」（契约 §6.1 / T10）：block 不改变 consent / 好友 / 可见性 / dynamics。 */
    conv.dynamics.frozen = !!conv.dynamics.frozen_revoked;
    if (conv.friend.status === 'friends') conv.dynamics.state = 'friend';
    else if (conv.dynamics.frozen) conv.dynamics.state = 'frozen';
    else if (conv.dynamics.settled_once) conv.dynamics.state = 'active';
    else conv.dynamics.state = 'default';
  }

  /* Card-facing dynamics: friend overrides, frozen uses last settled result, default is not faded;
     new eligible messages after the last settled interaction give an immediate recency lift
     (下一次结算时正式重算). Chat bubbles never use these values. */
  function displayDynamics(conv, st) {
    const s = st || state;
    const isFriend = conv.friend.status === 'friends';
    const base = {
      settled_once: !!conv.dynamics.settled_once,
      settled_day: conv.dynamics.settled_day === undefined ? null : conv.dynamics.settled_day
    };
    if (isFriend) return Object.assign({ presence: 1, opacity: 1, state: 'friend' }, base);
    const frozen = !!conv.dynamics.frozen;
    if (frozen) return Object.assign({ presence: conv.dynamics.presence, opacity: conv.dynamics.opacity, state: 'frozen' }, base);
    const effective = conv.users.every(function (u) { return conv.consent[u] && conv.consent[u].status === 'granted'; });
    if (!conv.dynamics.settled_once) {
      /* 未进入匹配（未双方同意 / 尚未结算）：不淡化。presence 中性、opacity = 1。 */
      return Object.assign({ presence: conv.dynamics.presence, opacity: conv.dynamics.opacity, state: 'default' }, base);
    }
    let presence = conv.dynamics.presence;
    let opacity = conv.dynamics.opacity;
    if (effective) {
      let latest = null;
      conv.messages.forEach(function (m) { if (m.eligible && (latest === null || m.day > latest)) latest = m.day; });
      const lastDay = (conv.dynamics.last_message_day === undefined) ? null : conv.dynamics.last_message_day;
      if (latest !== null && (lastDay === null || latest > lastDay)) {
        const today = s.currentDay;
        const silent = Math.max(0, today - latest);
        const recency = clamp(1 - silent / C.window_days, 0, 1);
        const graceActive = (today - conv.created_day) < C.grace_days;
        const lifted = presenceFromSignals({
          a7: conv.dynamics.a7 || 0,
          l7: conv.dynamics.l7 || 0,
          recency: recency,
          mutual: conv.dynamics.mutual_score || 0,
          silent: silent,
          graceActive: graceActive
        });
        presence = lifted.presence;
        opacity = lifted.opacity;
      }
    }
    return Object.assign({ presence: round3(presence), opacity: round2(opacity), state: 'active' }, base);
  }

  function lastMessageOf(conv) {
    let last = null;
    conv.messages.forEach(function (m) { if (!last || m.seq > last.seq) last = m; });
    return last;
  }

  function lastSystemEventOf(conv) {
    let last = null;
    conv.system_events.forEach(function (e) { if (!last || e.seq > last.seq) last = e; });
    return last;
  }

  function lastActivityKey(conv) {
    let key = conv.created_day * 1440;
    conv.messages.concat(conv.system_events).forEach(function (m) {
      const k = dayOfTime(m.day, m.time);
      if (k > key) key = k;
    });
    return key;
  }

  /* 会话列表平局次级键（R1 / API 1.1.1-prototype T10）：只取最新一条**消息**的时间（不含系统事件、created_day）；
     无消息视为最旧（返回 null → 排序时排在所有有消息的会话之后），之后按 conversation_id 升序。
     注意：lastActivityKey（消息 + 系统事件，回退 created_day）仍用于通讯录、历史恢复、我的页同意记录排序，不用于会话列表平局。 */
  function lastMessageTimeKey(conv) {
    let key = null;
    conv.messages.forEach(function (m) {
      const k = dayOfTime(m.day, m.time);
      if (key === null || k > key) key = k;
    });
    return key;
  }

  function derivedDays(conv) {
    return Object.keys(conv.daily || {}).filter(function (k) {
      const e = conv.daily[k];
      return e && (e.a + e.b) > 0 && typeof e.l === 'number';
    }).length;
  }

  function hasDailyData(conv) {
    return Object.keys(conv.daily || {}).some(function (k) {
      const e = conv.daily[k];
      return e && (e.a + e.b) > 0;
    });
  }

  function isBlockedByMeForConv(st, conv, me) {
    return isBlockedBy(st, me, otherUser(conv, me));
  }

  function listChats(st, me) {
    const out = [];
    Object.keys(st.conversations).forEach(function (id) {
      const conv = st.conversations[id];
      if (!isParticipant(conv, me)) return;
      const peerId = otherUser(conv, me);
      const isFriend = conv.friend.status === 'friends';
      const blockedByMe = isBlockedBy(st, me, peerId);
      const blockedByOther = isBlockedBy(st, peerId, me);
      const vis = conv.visibility[me] || 'active';
      /* block 只影响推荐池与匹配 gate；不改变可见性，也不把会话移出列表（契约 §9.2 / §15.2 / T10）。 */
      if (!isFriend && vis !== 'active') return;
      const dyn = displayDynamics(conv, st);
      out.push({
        conv: conv,
        convId: conv.id,
        peerId: peerId,
        peer: userOf(peerId),
        pinned: isFriend,
        isFriend: isFriend,
        friendState: friendStateFor(conv, me),
        consent: consentView(conv, me),
        blockedByMe: blockedByMe,
        blockedByOther: blockedByOther,
        state: isFriend ? 'active' : vis,
        presence: dyn.presence,
        opacity: dyn.opacity,
        dynamicsState: dyn.state,
        lastMessage: lastMessageOf(conv),
        lastSystemEvent: lastSystemEventOf(conv),
        lastActivity: lastActivityKey(conv),
        lastMessageTime: lastMessageTimeKey(conv),
        topics: MOCK.topics[peerId] || MOCK.fallbackTopics
      });
    });
    out.sort(function (a, b) {
      if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
      if (b.presence !== a.presence) return b.presence - a.presence;
      /* 平局：最新消息时间降序（仅 messages；无消息视为最旧）→ conversation_id 升序（契约 / API 1.1.1 T10 + R1）。 */
      const am = a.lastMessageTime, bm = b.lastMessageTime;
      if (am !== bm) {
        if (am === null) return 1;
        if (bm === null) return -1;
        return bm - am;
      }
      if (a.convId === b.convId) return 0;
      return a.convId < b.convId ? -1 : 1;
    });
    return out;
  }

  function rankMap(st, me) {
    const map = {};
    listChats(st, me).forEach(function (item, idx) {
      map[item.convId] = { rank: idx + 1, presence: item.presence, opacity: item.opacity };
    });
    return map;
  }

  function listHistory(st, me) {
    const out = [];
    Object.keys(st.conversations).forEach(function (id) {
      const conv = st.conversations[id];
      if (!isParticipant(conv, me)) return;
      const peerId = otherUser(conv, me);
      const isFriend = conv.friend.status === 'friends';
      const vis = conv.visibility[me] || 'active';
      /* 历史恢复只包含本人主动隐藏 / 结束的会话；block 不再自动隐藏，也不产生「已屏蔽」历史。 */
      if (isFriend || vis === 'active') return;
      const kind = vis === 'ended' ? 'ended' : 'hidden';
      const meta = (conv.visibility_meta && conv.visibility_meta[me]) || {};
      out.push({
        conv: conv,
        convId: conv.id,
        peerId: peerId,
        peer: userOf(peerId),
        kind: kind,
        meta: meta,
        lastMessage: lastMessageOf(conv),
        lastActivity: lastActivityKey(conv)
      });
    });
    out.sort(function (a, b) { return b.lastActivity - a.lastActivity; });
    return out;
  }

  function listContacts(st, me) {
    const out = [];
    Object.keys(st.conversations).forEach(function (id) {
      const conv = st.conversations[id];
      if (!isParticipant(conv, me) || conv.friend.status !== 'friends') return;
      const peerId = otherUser(conv, me);
      /* block 不改变好友 / 通讯录（契约 §9.2 / T10）。 */
      out.push({ conv: conv, convId: conv.id, peerId: peerId, peer: userOf(peerId), lastActivity: lastActivityKey(conv) });
    });
    out.sort(function (a, b) { return b.lastActivity - a.lastActivity; });
    return out;
  }

  function listRecommendations(st, me) {
    const pool = MOCK.seedRecs[me] || [];
    const out = [];
    pool.forEach(function (peerId) {
      if (!userOf(peerId) || peerId === me) return;
      if (hasConversationBetween(st, me, peerId)) return;
      if (isBlockedPair(st, me, peerId)) return;
      if (isReportedPair(st, me, peerId)) return;
      if (expectationConflict(st, me, peerId)) return;
      const profile = profileOf(st, peerId);
      out.push({
        candidate_id: peerId,
        user: userOf(peerId),
        profile: profile,
        profile_summary: profileSummaryOf(st, peerId)
      });
    });
    return out;
  }

  /* ---------------- dynamics (simplified demo-only formula) ---------------- */

  function qualityFromCounts(a, b) {
    const total = a + b;
    if (total <= 0) return null;
    if (a > 0 && b > 0) {
      const q = C.quality.both_base + C.quality.both_per_min * Math.min(a, b);
      return round2(clamp(q, 0, C.quality.both_max));
    }
    return C.quality.one_side;
  }

  function computeDynamics(conv, day) {
    const W = C.window_days;
    let sumBehavior = 0, lSum = 0, lN = 0, activeDays = 0, bothDays = 0, lastActive = null, silent = 0;
    for (let d = day - W; d <= day - 1; d++) {
      const e = conv.daily[String(d)];
      const a = e ? (e.a || 0) : 0;
      const b = e ? (e.b || 0) : 0;
      const total = a + b;
      if (total > 0) {
        activeDays++;
        if (a > 0 && b > 0) bothDays++;
        const balance = (2 * Math.min(a, b)) / total;
        const behavior = (0.35 + 0.65 * balance) * (1 - Math.exp(-total / 3));
        sumBehavior += behavior;
        if (typeof e.l === 'number') { lSum += e.l; lN++; }
        lastActive = d;
      } else {
        silent++;
      }
    }
    const A7 = sumBehavior / W;
    const L7 = lN ? lSum / lN : 0;
    const recency = lastActive !== null ? clamp(1 - ((day - 1) - lastActive) / W, 0, 1) : 0;
    const mutual = activeDays ? bothDays / activeDays : 0;
    const p = presenceFromSignals({ a7: A7, l7: L7, recency: recency, mutual: mutual, silent: silent, graceActive: false });
    return {
      presence: p.presence,
      opacity: p.opacity,
      A7: A7, L7: L7, recency: recency, mutual: mutual,
      silent_days: silent, active_days: activeDays, last_active_day: lastActive
    };
  }

  function processConversationMessages(conv, windowStart, windowEnd) {
    const eligible = [];
    let tooOld = 0, future = 0, preConsentInWindow = 0;
    conv.messages.forEach(function (m) {
      if (m.eligible && !m.processed) {
        if (m.day >= windowStart && m.day <= windowEnd) eligible.push(m);
        else if (m.day < windowStart) tooOld++;
        else if (m.day > windowEnd) future++;
      } else if (!m.eligible && m.day >= windowStart && m.day <= windowEnd) {
        preConsentInWindow++;
      }
    });
    const byDay = {};
    eligible.forEach(function (m) {
      const k = String(m.day);
      if (!byDay[k]) byDay[k] = { a: 0, b: 0 };
      if (m.sender === conv.users[0]) byDay[k].a++; else byDay[k].b++;
    });
    Object.keys(byDay).forEach(function (k) {
      const c = byDay[k];
      if (!conv.daily[k]) {
        conv.daily[k] = { a: c.a, b: c.b, l: qualityFromCounts(c.a, c.b) };
      } else {
        conv.daily[k].a += c.a;
        conv.daily[k].b += c.b;
        conv.daily[k].l = qualityFromCounts(conv.daily[k].a, conv.daily[k].b);
      }
    });
    eligible.forEach(function (m) { m.processed = true; });
    return { count: eligible.length, byDay: byDay, tooOld: tooOld, future: future, preConsentInWindow: preConsentInWindow };
  }

  function addSystemEvent(conv, text, day, time) {
    conv.seq += 1;
    conv.system_events.push({ seq: conv.seq, day: day === undefined ? state.currentDay : day, time: time || nowTime(), text: text });
  }

  function addAudit(kind, text, extra) {
    const entry = Object.assign({ kind: kind, text: text, day: state.currentDay, time: nowTime() }, extra || {});
    state.audit.push(entry);
    if (state.audit.length > 300) state.audit.splice(0, state.audit.length - 300);
  }

  /* ---------------- seeding ---------------- */

  function buildSeedConversation(def) {
    const conv = {
      id: def.id,
      users: def.users.slice(),
      created_day: def.created_day,
      consent: clone(def.consent),
      friend: clone(def.friend),
      visibility: clone(def.visibility),
      visibility_meta: clone(def.visibility_meta || {}),
      daily: clone(def.daily || {}),
      messages: [],
      system_events: [],
      seq: 0,
      dynamics: baseDynamicsDefault()
    };
    (def.timeline || []).forEach(function (item) {
      conv.seq += 1;
      if (item.kind === 'system') {
        conv.system_events.push({ seq: conv.seq, day: item.day, time: item.time, text: item.text });
      } else {
        conv.messages.push({
          id: conv.id + '_m' + conv.seq,
          seq: conv.seq,
          sender: item.sender,
          text: item.text,
          day: item.day,
          time: item.time,
          eligible: !!item.eligible,
          processed: !!item.processed
        });
      }
    });
    if (def.initial_mode === 'settle') {
      const d = computeDynamics(conv, def.settle_day);
      conv.dynamics = {
        presence: d.presence, opacity: d.opacity, state: 'active', settled_once: true, settled_day: def.settle_day,
        frozen: false, frozen_revoked: false,
        a7: d.A7, l7: d.L7, mutual_score: d.mutual, last_message_day: d.last_active_day
      };
    } else if (def.initial_mode === 'friend') {
      conv.dynamics = {
        presence: 1, opacity: 1, state: 'friend', settled_once: true, settled_day: -1,
        frozen: false, frozen_revoked: false, a7: 0, l7: 0, mutual_score: 0, last_message_day: null
      };
    } else {
      conv.dynamics = baseDynamicsDefault();
    }
    /* 只有曾经形成结算动态（settled_once）时，撤回才产生冻结；从未 effective 的撤回不冻结（契约 T7 / §6.1）。 */
    conv.dynamics.frozen_revoked = !!conv.dynamics.settled_once && conv.users.some(function (u) { return conv.consent[u] && conv.consent[u].status === 'revoked'; });
    return conv;
  }

  function baseDynamicsDefault() {
    return {
      presence: C.unconsented_presence,
      opacity: 1.0, /* 未进入匹配时不淡化 */
      state: 'default',
      settled_once: false,
      settled_day: null,
      frozen: false,
      frozen_revoked: false,
      a7: 0, l7: 0, mutual_score: 0, last_message_day: null
    };
  }

  function auditFromSeed(st) {
    // Build a readable seed timeline for the admin "最近事件" list.
    const entries = [];
    Object.keys(st.conversations).forEach(function (id) {
      const conv = st.conversations[id];
      const peerText = pairLabel(conv);
      conv.users.forEach(function (u) {
        const c = conv.consent[u];
        if (!c) return;
        if (c.status === 'granted') {
          entries.push({ kind: 'consent', day: c.day, time: c.time, by: u, conv_id: id, text: nameOf(u) + ' 同意了与 ' + peerText.replace(nameOf(u) + ' ↔ ', '').replace(' ↔ ' + nameOf(u), '') + ' 的对话用于匹配' });
        }
        if (c.status === 'revoked') {
          entries.push({ kind: 'consent', day: c.day, time: c.time, by: u, conv_id: id, text: nameOf(u) + ' 撤回了与 ' + peerText.replace(nameOf(u) + ' ↔ ', '').replace(' ↔ ' + nameOf(u), '') + ' 的对话用于匹配（停止更新 / 动态冻结）' });
        }
      });
      if (conv.friend.status === 'friends' && conv.friend.day !== null && conv.friend.day !== undefined) {
        entries.push({ kind: 'friend', day: conv.friend.day, time: conv.friend.time, by: conv.friend.requester, conv_id: id, text: pairLabel(conv) + ' 成为好友（双方确认）' });
      }
      Object.keys(conv.visibility_meta || {}).forEach(function (u) {
        const meta = conv.visibility_meta[u];
        const action = meta.reason === 'ended' ? '结束了' : '隐藏了';
        entries.push({ kind: 'visibility', day: meta.day, time: meta.time, by: u, conv_id: id, text: nameOf(u) + ' ' + action + '与 ' + nameOf(otherUser(conv, u)) + ' 的对话（仅本人可见，可从历史恢复）' });
      });
    });
    entries.sort(function (a, b) { return dayOfTime(b.day, b.time) - dayOfTime(a.day, a.time); });
    st.audit = entries.slice(0, 60);
  }

  function buildBaselineRun(st) {
    const spec = MOCK.seed.baseline;
    const ranks = rankMap(st, 'u_a');
    const items = spec.items.map(function (it) {
      const conv = st.conversations[it.conv_id];
      const r = ranks[it.conv_id];
      const lines = it.lines.slice();
      const isFriend = conv.friend.status === 'friends';
      const storedPresence = isFriend ? 1 : conv.dynamics.presence;
      const storedOpacity = isFriend ? 1 : conv.dynamics.opacity;
      if (r) {
        /* rank = current card order; stored* = baseline dynamics written by the seed settlement;
           r.presence / r.opacity = current card display (live recency view — may differ from stored, e.g. 沈知夏 0.920/0.94 vs stored 0.956/0.97). */
        lines.push('基线值（内部，仅管理端）：会话列表（林夏）第 ' + r.rank + ' 位；存储存在感 ' + storedPresence.toFixed(3) + '；存储卡片透明度 ' + storedOpacity.toFixed(2) + '；当前卡片显示存在感 ' + r.presence.toFixed(3) + '、卡片显示透明度 ' + r.opacity.toFixed(2) + '（即时 recency 视图，可能与存储值不同）。');
      } else {
        lines.push('林夏 的会话列表：不在列表中（已隐藏 / 已结束）。');
      }
      return {
        conv_id: it.conv_id,
        pair: pairLabel(conv),
        code: it.code,
        lines: lines,
        before: null,
        after: r ? { rank: r.rank, presence: storedPresence, opacity: storedOpacity } : null
      };
    });
    items.sort(function (a, b) { return codePriority(a.code) - codePriority(b.code); });
    return {
      id: 'run_seed_baseline',
      day: spec.day,
      date_label: dayLabel(spec.day),
      window_label: windowLabel(spec.day),
      time: spec.time,
      created_time: '种子',
      seeded: true,
      note: spec.note,
      items: items,
      summary: summarizeItems(items),
      conv_count: items.length
    };
  }

  function createInitialState() {
    const st = {
      version: MOCK.version,
      currentUser: null,
      currentDay: 0,
      profiles: { u_a: null },
      expectations: clone(MOCK.expectationsByUser),
      /* matching_preference：0 相近 · 0.5 中性（默认，updated_at=null）· 1 互补；仅作先验。 */
      matching_preference: {
        u_a: { stated_similarity: 0.5, updated_at: null },
        u_b: { stated_similarity: 0.5, updated_at: null }
      },
      onboarding: {
        u_a: { index: 0, answers: {}, skipped: {}, completed: false },
        u_b: { index: 0, answers: {}, skipped: {}, completed: true, seeded: true }
      },
      conversations: {},
      blocks: [],
      reports: [],
      runs: [],
      settled: {},
      audit: [],
      seq: 1
    };
    MOCK.seed.conversations.forEach(function (def) {
      const conv = buildSeedConversation(def);
      st.conversations[conv.id] = conv;
    });
    Object.keys(st.conversations).forEach(function (id) { syncDynamics(st.conversations[id], st); });
    auditFromSeed(st);
    st.runs.push(buildBaselineRun(st));
    return st;
  }

  /* ---------------- actions ---------------- */

  function currentQuestionFor(me) {
    const ob = state.onboarding[me];
    if (!ob || ob.completed) return null;
    const qs = MOCK.questionTree.questions;
    if (ob.index < 0) ob.index = 0;
    if (ob.index >= qs.length) return null;
    return qs[ob.index];
  }

  const actions = {
    login: function (userId) {
      if (!userOf(userId)) return false;
      state.currentUser = userId;
      save();
      return true;
    },
    logout: function () { state.currentUser = null; save(); },
    switchAccount: function (userId) {
      if (!userOf(userId)) return false;
      state.currentUser = userId;
      save();
      return true;
    },

    onboardingSelect: function (me, qid, optionId) {
      const ob = state.onboarding[me];
      if (!ob || ob.completed) return;
      const q = MOCK.questionTree.questions.find(function (x) { return x.id === qid; });
      if (!q) return;
      const opt = q.options.find(function (o) { return o.id === optionId; });
      if (!opt) return;
      if (q.kind === 'multi') {
        let arr = Array.isArray(ob.answers[qid]) ? ob.answers[qid].slice() : [];
        if (arr.indexOf(optionId) !== -1) arr = arr.filter(function (x) { return x !== optionId; });
        else if (arr.length < (q.max_select || 4)) arr.push(optionId);
        ob.answers[qid] = arr;
      } else {
        ob.answers[qid] = optionId;
      }
      delete ob.skipped[qid];
      save();
    },
    onboardingSkipCurrent: function (me) {
      const ob = state.onboarding[me];
      const q = currentQuestionFor(me);
      if (!ob || ob.completed || !q) return;
      ob.skipped[q.id] = true;
      delete ob.answers[q.id];
      actions.onboardingNext(me);
    },
    onboardingNext: function (me) {
      const ob = state.onboarding[me];
      if (!ob || ob.completed) return;
      const qs = MOCK.questionTree.questions;
      const q = currentQuestionFor(me);
      const done = !q || ob.index >= qs.length - 1;
      if (done) {
        if (q && q.id && ob.answers[q.id] === undefined && !ob.skipped[q.id]) {
          // last question unanswered: treat as skipped when pressing finish is not allowed; UI only enables when answered
          return;
        }
        ob.completed = true;
        state.profiles[me] = buildProfileFromAnswers(ob.answers);
        save();
        return;
      }
      ob.index += 1;
      save();
    },
    onboardingSkipRound: function (me) {
      const ob = state.onboarding[me];
      if (!ob || ob.completed) return;
      ob.completed = true;
      state.profiles[me] = buildProfileFromAnswers(ob.answers);
      save();
    },
    onboardingPrev: function (me) {
      const ob = state.onboarding[me];
      if (!ob || ob.completed) return;
      if (ob.index > 0) { ob.index -= 1; save(); }
    },

    setExpectation: function (me, key) {
      if (!MOCK.expectations.some(function (e) { return e.key === key; })) return false;
      state.expectations[me] = key;
      addAudit('settings', nameOf(me) + ' 将关系预期设为「' + (MOCK.expectations.find(function (e) { return e.key === key; }).label) + '」', { by: me });
      save();
      return true;
    },
    setMatchingPreference: function (me, statedSimilarity) {
      const raw = Number(statedSimilarity);
      if (!isFinite(raw) || raw < 0 || raw > 1) return false;
      const v = Math.round(raw * 100) / 100;
      state.matching_preference[me] = { stated_similarity: v, updated_at: isoOf(state.currentDay, nowTime()) };
      addAudit('settings', nameOf(me) + ' 更新了「更想认识」倾向 stated_similarity=' + v + '（0 更想相近 / 0.5 中性 / 1 更想互补；仅作先验）', { by: me });
      save();
      return true;
    },

    ensureConversation: function (me, peerId) {
      if (!userOf(peerId) || peerId === me) return null;
      const existing = findConvBetween(state, me, peerId);
      if (existing) return existing.id;
      if (isBlockedPair(state, me, peerId)) return null;
      const users = [me, peerId].sort();
      const id = 'conv_' + users.join('_');
      const conv = {
        id: id,
        users: users,
        created_day: state.currentDay,
        consent: {},
        friend: { status: 'none', requester: null, day: null, time: null },
        visibility: {},
        visibility_meta: {},
        daily: {},
        messages: [],
        system_events: [],
        seq: 0,
        dynamics: baseDynamicsDefault()
      };
      users.forEach(function (u) { conv.consent[u] = { status: 'none', day: null, time: null }; conv.visibility[u] = 'active'; });
      state.conversations[id] = conv;
      syncDynamics(conv, state);
      save();
      return id;
    },

    sendMessage: function (me, convId, rawText) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false, reason: '找不到这段对话' };
      const text = String(rawText == null ? '' : rawText).replace(/\s+$/, '');
      if (!text.trim()) return { ok: false, reason: '写点什么再发送吧' };
      if (text.length > 600) return { ok: false, reason: '这段话有点长，分几次发吧' };
      /* 资格只看发送时的有效同意（契约 §6）：好友关系 / 屏蔽都不改变同意，也不禁止发送；
         撤回由 revokeConsent 关掉在途资格。 */
      const both = conv.users.every(function (u) { return conv.consent[u] && conv.consent[u].status === 'granted'; });
      const eligible = both;
      conv.seq += 1;
      const msg = {
        id: conv.id + '_m' + conv.seq,
        seq: conv.seq,
        sender: me,
        text: text,
        day: state.currentDay,
        time: nowTime(),
        eligible: eligible,
        processed: false
      };
      conv.messages.push(msg);
      save();
      return { ok: true, message: msg };
    },

    grantConsent: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      const peer = otherUser(conv, me);
      const prev = conv.consent[me].status;
      if (prev === 'granted') return { ok: true, already: true };
      conv.consent[me] = { status: 'granted', day: state.currentDay, time: nowTime() };
      const otherGranted = conv.consent[peer].status === 'granted';
      if (prev === 'revoked') {
        if (otherGranted) addSystemEvent(conv, '双方重新同意了这段对话用于匹配。恢复更新，只处理此后的新消息。');
        else addSystemEvent(conv, nameOf(me) + ' 重新同意了这段对话用于匹配。');
      } else {
        if (otherGranted) addSystemEvent(conv, '双方都已同意，这段对话会用于匹配。');
        else addSystemEvent(conv, nameOf(me) + ' 同意了这段对话用于匹配；等对方也同意后，才会进入匹配。');
      }
      syncDynamics(conv, state);
      addAudit('consent', nameOf(me) + (prev === 'revoked' ? ' 重新同意了' : ' 同意了') + '与 ' + nameOf(peer) + ' 的对话用于匹配' + (otherGranted ? '（双方已同意，生效）' : '（等待对方）'), { by: me, conv_id: conv.id });
      save();
      return { ok: true, effective: otherGranted, peer: peer, prev: prev };
    },

    revokeConsent: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      if (conv.consent[me].status !== 'granted') return { ok: false, reason: '当前没有可撤回的同意' };
      const peer = otherUser(conv, me);
      let voided = 0;
      conv.messages.forEach(function (m) {
        if (m.eligible && !m.processed) { m.eligible = false; voided++; }
      });
      conv.consent[me] = { status: 'revoked', day: state.currentDay, time: nowTime() };
      /* T7：从未 effective 的撤回没有可冻结的 dynamics → ConsentView.frozen=false。
         只有已形成结算动态时才冻结；冻结是粘性的，重新同意后要等下一次成功结算才解除。 */
      const hadDynamics = !!conv.dynamics.settled_once;
      addSystemEvent(conv, nameOf(me) + ' 撤回了同意用于匹配。' + (hadDynamics
        ? '这段对话的动态停在撤回前，不再更新，已有画像证据保留。'
        : '这段对话还没有形成结算动态；普通聊天照常。'));
      conv.consent[me].seq = conv.seq;
      conv.dynamics.frozen_revoked = hadDynamics;
      syncDynamics(conv, state);
      addAudit('consent', nameOf(me) + ' 撤回了与 ' + nameOf(peer) + ' 的对话匹配同意（停止更新；' + (hadDynamics ? '动态冻结' : '从未形成结算动态，不冻结') + '；已有派生保留）', { by: me, conv_id: conv.id });
      save();
      return { ok: true, peer: peer, voided: voided };
    },

    requestFriend: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      const peer = otherUser(conv, me);
      if (conv.friend.status === 'friends') return { ok: true, already: true };
      if (conv.friend.status === 'pending') {
        if (conv.friend.requester === me) return { ok: true, already: true };
        return actions.acceptFriend(me, convId);
      }
      conv.friend = { status: 'pending', requester: me, day: state.currentDay, time: nowTime() };
      addSystemEvent(conv, nameOf(me) + ' 向 ' + nameOf(peer) + ' 发出了好友邀请。');
      addAudit('friend', nameOf(me) + ' 向 ' + nameOf(peer) + ' 发出好友邀请（等待对方确认）', { by: me, conv_id: conv.id });
      save();
      return { ok: true, pending: true, peer: peer };
    },

    acceptFriend: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      const peer = otherUser(conv, me);
      if (conv.friend.status !== 'pending' || conv.friend.requester === me) return { ok: false, reason: '没有待确认的好友邀请' };
      conv.friend = { status: 'friends', requester: conv.friend.requester, day: state.currentDay, time: nowTime() };
      /* 好友确认不改变匹配同意、可见性与屏蔽（契约 T9 / §9.3）：只体现为置顶、不淡化、退出推荐池。 */
      addSystemEvent(conv, '你们成为了好友。这段对话会一直保留，不再被淡化。');
      syncDynamics(conv, state);
      addAudit('friend', nameOf(me) + ' 确认了与 ' + nameOf(peer) + ' 的好友邀请（双方确认，成为好友）', { by: me, conv_id: conv.id });
      save();
      return { ok: true, peer: peer };
    },

    declineFriend: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      if (conv.friend.status !== 'pending' || conv.friend.requester === me) return { ok: false };
      const peer = otherUser(conv, me);
      conv.friend = { status: 'none', requester: null, day: null, time: null };
      addSystemEvent(conv, nameOf(me) + ' 婉拒了这次好友邀请。');
      addAudit('friend', nameOf(me) + ' 婉拒了 ' + nameOf(peer) + ' 的好友邀请', { by: me, conv_id: conv.id });
      save();
      return { ok: true };
    },

    cancelFriendRequest: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      if (conv.friend.status !== 'pending' || conv.friend.requester !== me) return { ok: false };
      const peer = otherUser(conv, me);
      conv.friend = { status: 'none', requester: null, day: null, time: null };
      addSystemEvent(conv, nameOf(me) + ' 收回了好友邀请。');
      addAudit('friend', nameOf(me) + ' 收回了给 ' + nameOf(peer) + ' 的好友邀请', { by: me, conv_id: conv.id });
      save();
      return { ok: true };
    },

    hideConversation: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      if (conv.friend.status === 'friends') return { ok: false, reason: '好友会话会一直保留，不会被隐藏或淡化' };
      conv.visibility[me] = 'hidden';
      conv.visibility_meta = conv.visibility_meta || {};
      conv.visibility_meta[me] = { day: state.currentDay, time: nowTime(), reason: 'hidden' };
      addAudit('visibility', nameOf(me) + ' 隐藏了与 ' + nameOf(otherUser(conv, me)) + ' 的对话（仅本人可见，可从历史恢复）', { by: me, conv_id: conv.id });
      save();
      return { ok: true };
    },

    endConversation: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      if (conv.friend.status === 'friends') return { ok: false, reason: '好友会话会一直保留，不会被隐藏或淡化' };
      conv.visibility[me] = 'ended';
      conv.visibility_meta = conv.visibility_meta || {};
      conv.visibility_meta[me] = { day: state.currentDay, time: nowTime(), reason: 'ended' };
      addAudit('visibility', nameOf(me) + ' 结束了与 ' + nameOf(otherUser(conv, me)) + ' 的对话（仅本人可见，可从历史恢复）', { by: me, conv_id: conv.id });
      save();
      return { ok: true };
    },

    restoreConversation: function (me, convId) {
      const conv = state.conversations[convId];
      if (!conv || !isParticipant(conv, me)) return { ok: false };
      const peer = otherUser(conv, me);
      conv.visibility[me] = 'active';
      if (conv.visibility_meta && conv.visibility_meta[me]) delete conv.visibility_meta[me];
      addAudit('visibility', nameOf(me) + ' 从历史恢复了与 ' + nameOf(peer) + ' 的对话', { by: me, conv_id: conv.id });
      save();
      return { ok: true };
    },

    blockUser: function (me, targetId, opts) {
      if (!userOf(targetId) || targetId === me) return { ok: false };
      opts = opts || {};
      let added = false;
      if (!isBlockedBy(state, me, targetId)) {
        state.blocks.push({ by: me, target: targetId, day: state.currentDay, time: nowTime() });
        added = true;
      }
      const conv = findConvBetween(state, me, targetId);
      /* 契约 §9.2 / §15.2 / T10：block 只影响推荐池与匹配底线 gate；不通知对方、保留会话与消息、
         不自动隐藏入口、不禁止发送、48h 不解除屏蔽、不改 consent / 好友 / 可见性 / dynamics。
         因此这里不触碰会话与动态；ConsentView.frozen 只由撤回置位。 */
      if (added) addAudit('safety', nameOf(me) + ' 屏蔽了 ' + nameOf(targetId) + '（立即生效，对方不会收到通知；双方退出推荐池；会话与消息保留，不改变同意与动态；48h 演示内不提供解除）', { by: me, target: targetId, conv_id: conv ? conv.id : null });
      save();
      return { ok: true, added: added, peer: targetId, convId: conv ? conv.id : null };
    },

    reportUser: function (me, targetId, payload) {
      if (!userOf(targetId) || targetId === me) return { ok: false };
      payload = payload || {};
      const reasons = Array.isArray(payload.reasons) ? payload.reasons.slice() : [];
      const note = String(payload.note || '').trim().slice(0, 300);
      state.reports.push({ id: 'report_' + (state.seq++), by: me, target: targetId, reasons: reasons, note: note, day: state.currentDay, time: nowTime() });
      addAudit('safety', nameOf(me) + ' 提交了对 ' + nameOf(targetId) + ' 的反馈（举报），对方不会收到通知；按底线规则排除匹配', { by: me, target: targetId });
      let blocked = false;
      if (payload.alsoBlock) {
        const r = actions.blockUser(me, targetId, { fromReport: true });
        blocked = !!r.ok;
      }
      save();
      return { ok: true, alsoBlocked: blocked };
    },

    /* ---------- admin ---------- */

    adminAdvanceDay: function (n) {
      const step = typeof n === 'number' && n > 0 ? n : 1;
      state.currentDay += step;
      save();
      return state.currentDay;
    },

    adminSettle: function () {
      if (state.settled[String(state.currentDay)]) {
        const run = state.runs.find(function (r) { return r.id === state.settled[String(state.currentDay)]; });
        return { ok: true, duplicate: true, run: run || null, day: state.currentDay };
      }
      const result = settleDay(state);
      save();
      return Object.assign({ ok: true, duplicate: false }, result);
    },

    adminReset: function () {
      state = createInitialState();
      persist(state);
      return { ok: true };
    }
  };

  /* ---------------- settlement (manual trigger; 7-day window; consent-gated; idempotent per day) ---------------- */

  /* Outcome codes follow docs/prototype/api SettlementConversationOutcome:
     processed / skipped_no_messages / skipped_not_effective / frozen / failed.
     原型没有真实 LLM / 后端失败路径，因此 failed 仅保留计数位（未产生）。 */
  function codePriority(code) {
    const order = { processed: 0, skipped_no_messages: 1, frozen: 2, skipped_not_effective: 3, failed: 4 };
    return order[code] === undefined ? 9 : order[code];
  }

  function summarizeItems(items) {
    const s = { processed: 0, skipped_no_messages: 0, skipped_not_effective: 0, frozen: 0, failed: 0 };
    items.forEach(function (it) { if (s[it.code] !== undefined) s[it.code]++; });
    return s;
  }

  function latestRevokeOf(conv) {
    let best = null;
    conv.users.forEach(function (u) {
      const c = conv.consent[u];
      if (c && c.status === 'revoked') {
        if (!best || dayOfTime(c.day, c.time) > dayOfTime(best.day, best.time)) best = { user: u, day: c.day, time: c.time, seq: typeof c.seq === 'number' ? c.seq : null };
      }
    });
    return best;
  }

  function settleDay(st) {
    const day = st.currentDay;
    const windowStart = day - C.window_days;
    const windowEnd = day - 1;
    const beforeRanks = rankMap(st, 'u_a');
    const convs = Object.keys(st.conversations).map(function (id) { return st.conversations[id]; });
    const items = [];

    convs.forEach(function (conv) {
      const bothGranted = conv.users.every(function (u) { return conv.consent[u] && conv.consent[u].status === 'granted'; });
      const anyRevoked = conv.users.some(function (u) { return conv.consent[u] && conv.consent[u].status === 'revoked'; });
      const friends = conv.friend.status === 'friends';
      const blocked = isBlockedPair(st, conv.users[0], conv.users[1]);
      const peer = pairLabel(conv);
      const item = { conv_id: conv.id, pair: peer, code: '', lines: [], before: null, after: null };
      const prevPresence = conv.dynamics.presence;
      const prevOpacity = conv.dynamics.opacity;

      if (!bothGranted) {
        if (anyRevoked && conv.dynamics.frozen_revoked) {
          const rev = latestRevokeOf(conv);
          item.code = 'frozen';
          item.lines.push('匹配同意：' + consentSummary(conv) + ' → 未达到双方有效同意。');
          item.lines.push('已撤回：只停止更新。不再抽取、不再更新画像与会话动态。');
          item.lines.push('已有派生保留，不删除、不回溯重算：现有 ' + derivedDays(conv) + ' 个观察日的画像证据继续作为证据。');
          item.lines.push('动态冻结在最后一次结算结果：存储存在感 ' + prevPresence.toFixed(3) + '；存储卡片透明度 ' + prevOpacity.toFixed(2) + '。');
          if (rev) {
            let afterRevoke = 0;
            conv.messages.forEach(function (m) {
              const after = rev.seq !== null ? (m.seq > rev.seq) : (dayOfTime(m.day, m.time) > dayOfTime(rev.day, rev.time));
              if (after) afterRevoke++;
            });
            item.lines.push(nameOf(rev.user) + ' 撤回后新增消息 ' + afterRevoke + ' 条：普通聊天照常，但不参与抽取与匹配更新；撤回期间的消息不补算。');
          }
        } else {
          item.code = 'skipped_not_effective';
          item.lines.push('匹配同意：' + consentSummary(conv) + ' → 未达到双方同意。');
          item.lines.push('未双方同意：不抽取、不进入匹配结算；普通聊天照常。');
          item.lines.push('已有派生保留：' + derivedDays(conv) + ' 个观察日（不新增、不删除）。');
          if (anyRevoked) item.lines.push('撤回发生在首次双方有效同意 / 结算之前：没有形成 dynamics，不置冻结（ConsentView.frozen=false）。');
        }
        if (friends) item.lines.push('好友关系不改变匹配同意：本段未达有效同意，不抽取；卡片仍置顶、不淡化。');
        if (blocked) item.lines.push('存在屏蔽：只影响推荐池与匹配底线 gate，不改同意 / 好友 / 可见性 / 动态。');
        syncDynamics(conv, st);
        items.push(item);
        return;
      }

      /* 双方有效同意：好友关系与屏蔽都不改变同意，因此仍参与抽取与结算（契约 §9.2 / §9.3 / T9 / T10）。 */
      const derivedBefore = derivedDays(conv);
      const processed = processConversationMessages(conv, windowStart, windowEnd);
      const hasData = hasDailyData(conv);
      const age = day - conv.created_day;
      const derivedAfter = derivedDays(conv);
      const computed = computeDynamics(conv, day);
      const graceActive = age < C.grace_days;
      let newPresence = computed.presence;
      let newOpacity = computed.opacity;
      let graceApplied = false;
      if (graceActive && newPresence < C.grace_presence) {
        newPresence = C.grace_presence;
        newOpacity = round2(opacityFor(newPresence));
        graceApplied = true;
      }
      conv.dynamics.presence = round3(newPresence);
      conv.dynamics.opacity = round2(newOpacity);
      conv.dynamics.settled_once = true;
      conv.dynamics.settled_day = day;
      conv.dynamics.a7 = computed.A7;
      conv.dynamics.l7 = computed.L7;
      conv.dynamics.mutual_score = computed.mutual;
      conv.dynamics.last_message_day = computed.last_active_day;
      /* 本次结算成功（双方有效同意）：解除撤回留下的冻结；重新同意后只处理此后的新消息。 */
      conv.dynamics.frozen_revoked = false;
      /* outcome 采用契约枚举：本次处理到新增合格消息 → processed；窗口内无新增合格消息 → skipped_no_messages
         （原型仍按窗口已有观察 / 宽限期重算动态，因此 skipped_no_messages 也可能更新存在感）。 */
      item.code = processed.count > 0 ? 'processed' : 'skipped_no_messages';
      item.lines.push('匹配同意：' + consentSummary(conv) + ' → 双方有效同意，进入结算。');
      if (friends) item.lines.push('好友关系不改变匹配同意：好友会话仍按有效同意参与抽取/结算；卡片始终置顶、不参与淡化（用户端显示 1.00）。');
      if (blocked) item.lines.push('存在屏蔽：只影响推荐池与匹配底线 gate，不改同意 / 好友 / 可见性 / 动态；本次仍按有效同意结算。');
      if (!hasData) {
        if (graceActive) {
          item.lines.push('新会话宽限期（' + C.grace_days + ' 天内）：窗口里还没有可用的同意后观察，保持初始存在感、不淡化。');
          item.lines.push('同意后的新消息会在下一次结算进入 7 天窗口。');
        } else {
          item.lines.push('双方已同意，但窗口内没有可用的同意后消息：不抽取；沉默日按 0 计入 7 天平均。');
        }
      } else if (processed.count > 0) {
        const dayList = Object.keys(processed.byDay).map(function (k) { return dayLabel(parseInt(k, 10)); }).join('、');
        item.lines.push('双方已同意：本次处理同意后新增的消息 ' + processed.count + ' 条（' + dayList + '）。');
      } else {
        item.lines.push('双方已同意：本次窗口内没有新增的同意后消息，不抽取；使用窗口内已有观察重算 7 天平均。');
      }
      if (processed.preConsentInWindow > 0) {
        item.lines.push('窗口内另有 ' + processed.preConsentInWindow + ' 条消息未处于双方有效同意：不计入、不抽取。');
      }
      if (processed.tooOld > 0) item.lines.push('有 ' + processed.tooOld + ' 条更早的同意后消息落在 7 天窗口之外，未纳入本次结算。');
      if (processed.future > 0) item.lines.push('今天新发的 ' + processed.future + ' 条消息要在后续结算窗口才会被计入。');
      if (graceApplied) item.lines.push('新会话宽限期内：存储存在感不低于 ' + C.grace_presence.toFixed(2) + '（当前 ' + conv.dynamics.presence.toFixed(3) + '）。');
      item.lines.push('派生观察日：' + derivedBefore + ' → ' + derivedAfter + '（只存结构化特征与置信度，不复制聊天原文）。');
      item.lines.push('存储存在感 ' + prevPresence.toFixed(3) + ' → ' + conv.dynamics.presence.toFixed(3) + '；存储卡片透明度 ' + prevOpacity.toFixed(2) + ' → ' + conv.dynamics.opacity.toFixed(2) + '（结算写入的存储值，仅管理端可见）。');

      syncDynamics(conv, st);
      items.push(item);
    });

    const afterRanks = rankMap(st, 'u_a');
    items.forEach(function (item) {
      const conv = st.conversations[item.conv_id];
      const b = beforeRanks[item.conv_id] || null;
      const a = afterRanks[item.conv_id] || null;
      item.before = b;
      item.after = a;
      const inA = conv.users.indexOf('u_a') !== -1;
      if (b && a) {
        if (conv.friend.status === 'friends') {
          item.lines.push('会话列表（林夏）：好友置顶，卡片透明度保持 1.00，不参与淡化。');
        } else if (item.code === 'processed' || item.code === 'skipped_no_messages') {
          const rankText = a.rank === b.rank ? ('第 ' + a.rank + ' 位不变') : ('第 ' + b.rank + ' 位 → 第 ' + a.rank + ' 位');
          item.lines.push('会话列表（林夏）：' + rankText + '；卡片显示存在感 ' + b.presence.toFixed(3) + ' → ' + a.presence.toFixed(3) + '、卡片显示透明度 ' + b.opacity.toFixed(2) + ' → ' + a.opacity.toFixed(2) + '（当前显示值，含即时 recency 视图；结算后与存储值对齐，仅管理端可见）。');
        } else {
          item.lines.push('会话列表（林夏）：保持第 ' + a.rank + ' 位、卡片显示存在感 ' + a.presence.toFixed(3) + '、卡片显示透明度 ' + a.opacity.toFixed(2) + '；排序与透明度不更新。');
        }
      } else if (!b && !a && inA) {
        const vis = conv.visibility['u_a'];
        item.lines.push('林夏 的列表：已' + (vis === 'ended' ? '结束' : '隐藏') + '（不参与排序，可在历史恢复里找回）。');
      }
    });

    items.sort(function (a, b) { return codePriority(a.code) - codePriority(b.code); });

    const run = {
      id: 'run_' + (st.seq++),
      day: day,
      date_label: dayLabel(day),
      window_label: windowLabel(day),
      time: nowTime(),
      created_time: nowTime(),
      seeded: false,
      note: null,
      items: items,
      summary: summarizeItems(items),
      conv_count: items.length
    };
    st.runs.unshift(run);
    st.settled[String(day)] = run.id;
    return { run: run, day: day };
  }

  /* ---------------- API-shaped DTOs (for handoff / tests; no scores, no answers) ---------------- */

  const api = {
    toUserDto: toUserDto,
    avatarUrl: avatarUrl,
    recommendationList: function (st, me) {
      return {
        items: listRecommendations(st, me).map(function (r) {
          const u = r.user;
          const ps = profileSummaryOf(st, r.candidate_id);
          return {
            candidate_id: r.candidate_id,
            display_name: u.display_name,
            avatar_url: avatarUrl(u),
            profile_summary: { public_tags: ps.public_tags, public_line: ps.public_line }
          };
        })
      };
    },
    recommendationDetail: function (st, me, peerId) {
      const u = userOf(peerId);
      if (!u) return null;
      const ps = profileSummaryOf(st, peerId);
      const rr = buildReasons(st, me, peerId);
      return {
        candidate_id: peerId,
        display_name: u.display_name,
        avatar_url: avatarUrl(u),
        profile_summary: { public_tags: ps.public_tags, public_line: ps.public_line },
        reasons: rr.reasons,
        note: rr.note
      };
    },
    conversationCard: function (st, conv, viewerId) {
      const peerId = otherUser(conv, viewerId);
      const peer = userOf(peerId);
      const dyn = displayDynamics(conv, st);
      const isFriend = conv.friend.status === 'friends';
      const last = lastMessageOf(conv);
      const vis = conv.visibility[viewerId] || 'active';
      return {
        conversation_id: conv.id,
        peer: { id: peer.id, display_name: peer.display_name, avatar_url: avatarUrl(peer) },
        state: vis,
        friend_state: friendStateFor(conv, viewerId),
        friend_request_id: conv.friend.status === 'pending' ? ('fr_' + conv.id) : null,
        consent: consentView(conv, viewerId),
        dynamics: {
          presence: dyn.presence,
          opacity: dyn.opacity,
          state: dyn.state,
          computed_for_date: dateOfDay(dyn.settled_day)
        },
        pinned: isFriend,
        is_friend: isFriend,
        last_message: last ? {
          sender_user_id: last.sender,
          body_preview: last.text.slice(0, 80),
          seq: last.seq,
          created_at: isoOf(last.day, last.time)
        } : null
      };
    },
    topicsForPeer: function (peerId) {
      const list = MOCK.topics[peerId] || MOCK.fallbackTopics;
      return {
        topics: list.slice(0, 3).map(function (text, idx) {
          return { id: 'topic_' + peerId + '_' + (idx + 1), position: idx + 1, text: text };
        })
      };
    },
    conversationList: function (st, me, stateParam) {
      const mode = stateParam || 'active';
      let cards;
      if (mode === 'active') cards = listChats(st, me).map(function (it) { return api.conversationCard(st, it.conv, me); });
      else if (mode === 'all') cards = Object.keys(st.conversations).filter(function (id) { return isParticipant(st.conversations[id], me); }).map(function (id) { return api.conversationCard(st, st.conversations[id], me); });
      else cards = listHistory(st, me).filter(function (h) { return h.kind === mode; }).map(function (h) { return api.conversationCard(st, h.conv, me); });
      return { cards: cards };
    },
    contacts: function (st, me) {
      return {
        contacts: listContacts(st, me).map(function (c) {
          const ps = profileSummaryOf(st, c.peerId);
          return { user: toUserDto(c.peer), conversation_id: c.convId, profile_summary: { public_tags: ps.public_tags, public_line: ps.public_line } };
        })
      };
    },
    matchingPreference: function (st, me) { return matchingPreferenceOf(st, me); },
    profileMe: function (st, me) {
      const u = userOf(me);
      const p = profileOf(st, me);
      const ps = profileSummaryOf(st, me);
      const exp = MOCK.expectations.find(function (e) { return e.key === (st.expectations[me] || 'open'); });
      return {
        user: toUserDto(u),
        profile_summary: {
          public_tags: ps.public_tags,
          public_line: ps.public_line,
          groups: p && p.groups ? p.groups : { values: [], interests: [], style: [] }
        },
        readonly: true,
        relationship_expectation: { mode: exp ? exp.key : 'open', hard: exp ? exp.hard : false },
        /* GET /me 必返 matching_preference{stated_similarity, updated_at}（默认 0.5 / null）；只作先验。 */
        matching_preference: matchingPreferenceOf(st, me),
        /* onboarding 摘要参考 API MeResponse；原型 11 题为示意题库，故 total_questions 为当前 mock 长度。 */
        onboarding: {
          round: 1,
          total_questions: MOCK.questionTree.questions.length,
          answered_count: Object.keys((st.onboarding[me] && st.onboarding[me].answers) || {}).length,
          skipped_count: Object.keys((st.onboarding[me] && st.onboarding[me].skipped) || {}).length,
          completed: !!(st.onboarding[me] && st.onboarding[me].completed)
        }
      };
    }
  };

  /* ---------------- init & export ---------------- */

  state = loadState();

  NS.store = {
    C: C,
    MOCK: MOCK,
    getState: function () { return state; },
    save: save,
    storageOk: function () { return storageOk; },
    dayLabel: dayLabel,
    windowLabel: windowLabel,
    timeOfDayLabel: timeOfDayLabel,
    nowTime: nowTime,
    dateOfDay: dateOfDay,
    isoOf: isoOf,
    effectiveSinceOf: effectiveSinceOf,
    presenceFromSignals: presenceFromSignals,
    topicsForPeer: function (peerId) {
      const list = MOCK.topics[peerId] || MOCK.fallbackTopics;
      return list.slice(0, 3).map(function (text, idx) { return { id: 'topic_' + peerId + '_' + (idx + 1), position: idx + 1, text: text }; });
    },
    nameOf: nameOf,
    userOf: userOf,
    otherUser: otherUser,
    isParticipant: isParticipant,
    pairLabel: pairLabel,
    avatarUrl: avatarUrl,
    toUserDto: toUserDto,
    profileOf: profileOf,
    profileSummaryOf: profileSummaryOf,
    buildProfileFromAnswers: buildProfileFromAnswers,
    buildReasons: buildReasons,
    consentSummary: consentSummary,
    statusLabel: statusLabel,
    consentView: consentView,
    friendStateFor: friendStateFor,
    displayDynamics: displayDynamics,
    opacityFor: opacityFor,
    listChats: listChats,
    listHistory: listHistory,
    listContacts: listContacts,
    listRecommendations: listRecommendations,
    findConvBetween: findConvBetween,
    hasConversationBetween: hasConversationBetween,
    isBlockedBy: isBlockedBy,
    isBlockedPair: isBlockedPair,
    isReportedPair: isReportedPair,
    expectationConflict: expectationConflict,
    statedSimilarityOf: statedSimilarityOf,
    matchingPreferenceOf: matchingPreferenceOf,
    lastMessageOf: lastMessageOf,
    lastSystemEventOf: lastSystemEventOf,
    lastActivityKey: lastActivityKey,
    lastMessageTimeKey: lastMessageTimeKey,
    derivedDays: derivedDays,
    computeDynamics: computeDynamics,
    currentQuestionFor: currentQuestionFor,
    rankMap: rankMap,
    codePriority: codePriority,
    summarizeItems: summarizeItems
  };
  NS.actions = actions;
  NS.api = api;
})();
