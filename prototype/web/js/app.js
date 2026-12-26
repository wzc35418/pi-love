/* pi-love prototype — router, event delegation, scroll & toast handling. */
(function () {
  'use strict';

  const MOCK = window.PILOVE_MOCK;
  const S = window.PILove.store;
  const A = window.PILove.actions;
  const V = window.PILove.views;
  const esc = V.esc;

  const ui = {
    sheet: null,
    toast: null,
    toastTimer: null,
    chatDraft: {},
    topicsOpen: {},
    lastRouteKey: null,
    focusChat: false,
    scrollToBottom: false,
    forceTop: false,
    scrollToSelector: null
  };

  /* ---------------- routing ---------------- */

  function prefLabelText(v) {
    if (v <= 0.05) return '更想认识相近的人';
    if (v >= 0.95) return '更想认识互补的人';
    if (Math.abs(v - 0.5) < 0.05) return '都可以，看缘分（中性）';
    return v < 0.5 ? '略偏相近' : '略偏互补';
  }

  function readRoute() {
    let raw = location.hash || '';
    if (!raw || raw === '#') {
      try { history.replaceState(null, '', '#/login'); } catch (e) { /* file:// may refuse; harmless */ }
      raw = '#/login';
    }
    const parts = raw.replace(/^#\/?/, '').split('/').filter(Boolean);
    const n = parts[0] || 'login';
    if (n === 'rec') return { name: 'rec', peerId: parts[1] ? decodeURIComponent(parts[1]) : null };
    if (n === 'chat') return { name: 'chat', convId: parts[1] ? decodeURIComponent(parts[1]) : null };
    const known = ['login', 'onboarding', 'profile', 'recommendations', 'chats', 'contacts', 'me', 'history', 'admin'];
    if (known.indexOf(n) !== -1) return { name: n };
    return { name: 'login', unknown: true };
  }
  function routeKey(r) { return r.name + '|' + (r.peerId || r.convId || ''); }

  function resolveRoute(s) {
    const r = readRoute();
    const u = s.currentUser;
    if (r.name === 'admin') return { route: r };
    if (!u) {
      if (r.name === 'login') return { route: r };
      return { route: r, redirect: '#/login' };
    }
    const ob = s.onboarding[u] || { completed: true };
    const done = !!ob.completed;
    if (r.name === 'login') return { route: r, redirect: done ? '#/recommendations' : '#/onboarding' };
    if (!done && r.name !== 'onboarding') return { route: r, redirect: '#/onboarding' };
    if (done && r.name === 'onboarding') return { route: r, redirect: '#/profile' };
    if (r.name === 'rec') {
      if (!r.peerId || r.peerId === u || !S.userOf(r.peerId)) return { route: r, redirect: '#/recommendations' };
      if (S.isBlockedPair(s, u, r.peerId) || S.isReportedPair(s, u, r.peerId)) {
        return { route: r, redirect: '#/recommendations', toast: '这位朋友暂时不会出现在推荐里。' };
      }
    }
    if (r.name === 'chat') {
      const conv = s.conversations[r.convId];
      if (!conv || !S.isParticipant(conv, u)) return { route: r, redirect: '#/chats', toast: '这段对话不在这里，可能被收起来了。' };
    }
    return { route: r };
  }

  function go(hash) {
    if (location.hash === hash) render();
    else location.hash = hash;
  }

  /* ---------------- toast ---------------- */

  function paintToast() {
    const root = document.getElementById('toast-root');
    if (!root) return;
    root.innerHTML = ui.toast ? '<div class="toast" role="status">' + esc(ui.toast) + '</div>' : '';
  }
  function showToast(msg) {
    ui.toast = msg;
    paintToast();
    if (ui.toastTimer) clearTimeout(ui.toastTimer);
    ui.toastTimer = setTimeout(function () { ui.toast = null; paintToast(); }, 3000);
  }

  /* ---------------- render ---------------- */

  function render() {
    const s = S.getState();
    const g = resolveRoute(s);
    if (g.redirect) {
      if (g.toast) showToast(g.toast);
      if (location.hash !== g.redirect) { location.hash = g.redirect; return; }
    }
    const route = g.route;
    const key = routeKey(route);
    const same = key === ui.lastRouteKey;
    const scrollBefore = window.scrollY;
    const view = V.renderView(route, s, ui);
    const appEl = document.getElementById('app');
    appEl.className = 'app' + (route.name === 'admin' ? ' app--admin' : '');
    appEl.innerHTML = view.html;
    document.getElementById('overlay-root').innerHTML = V.renderSheet(s, ui, route);
    paintToast();
    document.title = (view.title ? view.title + ' · ' : '') + 'pi-love';

    /* auto-grow the chat textarea */
    const chatInput = document.getElementById('chat-input');
    if (chatInput) {
      chatInput.style.height = 'auto';
      chatInput.style.height = Math.min(chatInput.scrollHeight, 96) + 'px';
    }

    if (!same) {
      if (route.name === 'chat') {
        requestAnimationFrame(function () { window.scrollTo(0, document.body.scrollHeight); });
      } else {
        window.scrollTo(0, 0);
      }
    } else if (ui.scrollToSelector) {
      const sel = ui.scrollToSelector;
      ui.scrollToSelector = null;
      requestAnimationFrame(function () {
        const el = document.querySelector(sel);
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    } else if (ui.scrollToBottom) {
      ui.scrollToBottom = false;
      requestAnimationFrame(function () { window.scrollTo(0, document.body.scrollHeight); });
    } else if (ui.forceTop) {
      ui.forceTop = false;
      window.scrollTo(0, 0);
    } else {
      window.scrollTo(0, scrollBefore);
    }

    if (ui.focusChat) {
      ui.focusChat = false;
      requestAnimationFrame(function () {
        const el = document.getElementById('chat-input');
        if (el && !el.disabled) {
          el.focus();
          const len = el.value.length;
          try { el.setSelectionRange(len, len); } catch (e) { /* noop */ }
        }
      });
    }
    ui.lastRouteKey = key;
  }

  /* ---------------- action handlers ---------------- */

  function currentMe() { return S.getState().currentUser; }

  function sendFromInput(convId) {
    const me = currentMe();
    const s = S.getState();
    const conv = s.conversations[convId];
    const input = document.getElementById('chat-input');
    const text = input ? input.value : (ui.chatDraft[convId] || '');
    if (!conv) return;
    const before = S.displayDynamics(conv);
    const consentBefore = S.consentView(conv, me);
    const lowBefore = consentBefore.effective && !consentBefore.frozen && conv.friend.status !== 'friends' && before.presence < 0.42;
    const res = A.sendMessage(me, convId, text);
    if (!res.ok) { showToast(res.reason || '发送失败'); return; }
    ui.chatDraft[convId] = '';
    ui.focusChat = true;
    ui.scrollToBottom = true;
    render();
    if (lowBefore) showToast('已发送。这段对话会先亮一点，下一次结算后正式重算。');
  }

  const handlers = {
    'login': function (ds) {
      if (!A.login(ds.user)) return;
      const s = S.getState();
      const done = s.onboarding[ds.user] && s.onboarding[ds.user].completed;
      ui.lastRouteKey = null;
      go(done ? '#/recommendations' : '#/onboarding');
    },
    'logout': function () {
      A.logout();
      ui.sheet = null;
      ui.lastRouteKey = null;
      go('#/login');
    },
    'goto': function (ds) {
      if (!ds.href) return;
      ui.sheet = null;
      go(ds.href);
    },
    'open-sheet': function (ds) {
      const type = ds.sheet;
      if (type === 'account') ui.sheet = { type: 'account' };
      else if (type === 'reset') ui.sheet = { type: 'reset' };
      else if (type === 'consent') ui.sheet = { type: 'consent', convId: ds.conv };
      else if (type === 'confirm-revoke') ui.sheet = { type: 'confirm-revoke', convId: ds.conv };
      else if (type === 'friend') ui.sheet = { type: 'friend', convId: ds.conv };
      else if (type === 'more') ui.sheet = { type: 'more', convId: ds.conv };
      else if (type === 'confirm-hide' || type === 'confirm-end') ui.sheet = { type: type, convId: ds.conv };
      else if (type === 'confirm-block') ui.sheet = { type: 'confirm-block', targetId: ds.target, convId: ds.conv || null, from: ds.from || 'chat' };
      else if (type === 'report') ui.sheet = { type: 'report', targetId: ds.target, convId: ds.conv || null, from: ds.from || 'chat', reasons: [], note: '', alsoBlock: false };
      else return;
      render();
    },
    'close-sheet': function () { ui.sheet = null; render(); },

    'switch-account': function (ds) {
      if (!A.switchAccount(ds.user)) return;
      ui.sheet = null;
      ui.lastRouteKey = null;
      const s = S.getState();
      const done = s.onboarding[ds.user] && s.onboarding[ds.user].completed;
      go(done ? '#/recommendations' : '#/onboarding');
    },
    'switch-peer-view': function (ds) {
      if (!A.switchAccount(ds.user)) return;
      ui.sheet = null;
      ui.topicsOpen = {};
      const target = S.userOf(ds.user);
      render();
      showToast('已切换为 ' + target.display_name + ' 的视角（演示账号 ' + (target.demo_key || '') + '）');
      if (ds.conv && location.hash !== '#/chat/' + ds.conv) go('#/chat/' + ds.conv);
    },

    /* onboarding */
    'onb-select': function (ds) {
      A.onboardingSelect(currentMe(), ds.qid, ds.oid);
      render();
    },
    'onb-next': function () {
      const me = currentMe();
      const ob = S.getState().onboarding[me];
      A.onboardingNext(me);
      if (ob.completed) { go('#/profile'); }
      else { ui.forceTop = true; render(); }
    },
    'onb-skip-current': function () {
      const me = currentMe();
      const ob = S.getState().onboarding[me];
      A.onboardingSkipCurrent(me);
      if (ob.completed) { go('#/profile'); }
      else { ui.forceTop = true; render(); }
    },
    'onb-skip-round': function () {
      const me = currentMe();
      A.onboardingSkipRound(me);
      go('#/profile');
    },
    'onb-prev': function () {
      A.onboardingPrev(currentMe());
      ui.forceTop = true;
      render();
    },

    /* settings */
    'set-expectation': function (ds) {
      if (!A.setExpectation(currentMe(), ds.key)) return;
      const def = MOCK.expectations.find(function (e) { return e.key === ds.key; });
      render();
      showToast(def && def.hard ? '已保存。「' + def.label + '」现在会作为明确的匹配条件。' : '已保存。顺其自然，只作为轻轻的参考。');
    },
    /* conversations */
    'open-chat': function (ds) {
      const me = currentMe();
      const s = S.getState();
      if (!me) return;
      const convId = A.ensureConversation(me, ds.user);
      if (!convId) { showToast('现在不能打开这段对话（可能已被屏蔽）。'); return; }
      ui.sheet = null;
      ui.lastRouteKey = null;
      go('#/chat/' + convId);
    },
    'send-message': function (ds) { sendFromInput(ds.conv); },
    'use-topic': function (ds) {
      const s = S.getState();
      const me = currentMe();
      const conv = s.conversations[ds.conv];
      if (!conv) return;
      const peerId = S.otherUser(conv, me);
      const topics = MOCK.topics[peerId] || MOCK.fallbackTopics;
      const t = topics[Number(ds.index)];
      if (!t) return;
      ui.chatDraft[ds.conv] = t;
      ui.focusChat = true;
      render();
    },
    'toggle-topics': function (ds) {
      const s = S.getState();
      const conv = s.conversations[ds.conv];
      if (!conv) return;
      const cur = ui.topicsOpen[ds.conv] !== undefined ? ui.topicsOpen[ds.conv] : conv.messages.length <= 4;
      ui.topicsOpen[ds.conv] = !cur;
      render();
    },
    'grant-consent': function (ds) {
      const me = currentMe();
      const res = A.grantConsent(me, ds.conv);
      if (!res.ok) { showToast(res.reason || '现在不能修改同意'); return; }
      ui.sheet = null;
      render();
      let msg;
      if (res.effective && res.prev === 'revoked') msg = '双方重新同意了：恢复更新，只处理此后的新消息。';
      else if (res.effective) msg = '双方都已同意，这段对话会进入每日结算。';
      else if (res.prev === 'revoked') msg = '已重新同意。等对方也同意后恢复更新。';
      else msg = '已同意。等对方也同意后才会进入匹配。';
      showToast(msg);
    },
    'do-revoke': function (ds) {
      const res = A.revokeConsent(currentMe(), ds.conv);
      if (!res.ok) { showToast(res.reason || '撤回没有成功'); return; }
      ui.sheet = null;
      render();
      showToast('已撤回同意。动态停在撤回前，已有画像证据保留，聊天照常。');
    },
    'do-hide': function (ds) {
      const res = A.hideConversation(currentMe(), ds.conv);
      if (!res.ok) { showToast(res.reason || '没有成功'); return; }
      ui.sheet = null;
      showToast('已隐藏。可以在「我的 › 历史恢复」找回。');
      go('#/chats');
    },
    'do-end': function (ds) {
      const res = A.endConversation(currentMe(), ds.conv);
      if (!res.ok) { showToast(res.reason || '没有成功'); return; }
      ui.sheet = null;
      showToast('已结束。只有你能从「历史恢复」里找回它。');
      go('#/chats');
    },
    'restore-conv': function (ds) {
      const res = A.restoreConversation(currentMe(), ds.conv);
      if (!res.ok) { showToast(res.reason || '现在不能恢复'); return; }
      render();
      showToast('已恢复到会话列表。');
    },

    /* friends */
    'do-friend-request': function (ds) {
      const res = A.requestFriend(currentMe(), ds.conv);
      if (!res.ok) { showToast(res.reason || '没有成功'); return; }
      ui.sheet = null;
      if (res.already) { render(); return; }
      render();
      showToast('好友邀请已发出，等对方确认。');
    },
    'friend-accept': function (ds) {
      const res = A.acceptFriend(currentMe(), ds.conv);
      if (!res.ok) { showToast(res.reason || '没有成功'); return; }
      ui.sheet = null;
      render();
      showToast('你们成为好友了。这段对话会一直保留，不再被淡化。');
    },
    'friend-decline': function (ds) {
      const res = A.declineFriend(currentMe(), ds.conv);
      if (!res.ok) { showToast(res.reason || '没有成功'); return; }
      ui.sheet = null;
      render();
      showToast('已婉拒这次好友邀请。');
    },
    'friend-cancel': function (ds) {
      const res = A.cancelFriendRequest(currentMe(), ds.conv);
      if (!res.ok) { showToast(res.reason || '没有成功'); return; }
      ui.sheet = null;
      render();
      showToast('已收回好友邀请。');
    },

    /* safety */
    'do-block': function (ds) {
      const res = A.blockUser(currentMe(), ds.target);
      if (!res.ok) { showToast('没有成功'); return; }
      const from = ds.from;
      ui.sheet = null;
      showToast('已屏蔽。对方不会收到通知；会话与消息保留。');
      if (from === 'detail') go('#/recommendations');
      else render();
    },
    'toggle-report-reason': function (ds) {
      if (!ui.sheet || ui.sheet.type !== 'report') return;
      const r = ds.reason;
      const arr = ui.sheet.reasons;
      const i = arr.indexOf(r);
      if (i === -1) arr.push(r); else arr.splice(i, 1);
      render();
    },
    'toggle-report-block': function () {
      if (!ui.sheet || ui.sheet.type !== 'report') return;
      ui.sheet.alsoBlock = !ui.sheet.alsoBlock;
      render();
    },
    'submit-report': function (ds) {
      if (!ui.sheet || ui.sheet.type !== 'report') return;
      if (!ui.sheet.reasons.length) { showToast('选一个最接近的原因就可以。'); return; }
      const res = A.reportUser(currentMe(), ds.target, { reasons: ui.sheet.reasons, note: ui.sheet.note, alsoBlock: ui.sheet.alsoBlock });
      if (!res.ok) { showToast('没有成功'); return; }
      const from = ui.sheet.from;
      ui.sheet = null;
      showToast('已收到你的反馈。对方不会收到通知。');
      if (from === 'detail') go('#/recommendations');
      else render();
    },

    /* admin */
    'admin-settle': function () {
      const res = A.adminSettle();
      const label = S.dayLabel(res.day);
      ui.scrollToSelector = '#admin-runs';
      render();
      if (res.duplicate) showToast(label + ' 已结算过：同一天重复触发不会重复计算（幂等）。');
      else {
        const sm = res.run.summary;
        const skipped = (sm.skipped_no_messages || 0) + (sm.skipped_not_effective || 0) + (sm.frozen || 0) + (sm.failed || 0);
        showToast('已结算 ' + label + '：处理 ' + sm.processed + ' 段，跳过 / 冻结 ' + skipped + ' 段。日志已更新。');
      }
    },
    'admin-advance': function () {
      A.adminAdvanceDay(1);
      const label = S.dayLabel(S.getState().currentDay);
      render();
      showToast('时间旅行：已推进到 ' + label + '（尚未结算）。');
    },
    'admin-advance-settle': function () {
      A.adminAdvanceDay(1);
      const res = A.adminSettle();
      const label = S.dayLabel(res.day);
      ui.scrollToSelector = '#admin-runs';
      render();
      if (res.duplicate) showToast(label + ' 已结算过：重复触发不会重复计算（幂等）。');
      else {
        const sm = res.run.summary;
        const skipped = (sm.skipped_no_messages || 0) + (sm.skipped_not_effective || 0) + (sm.frozen || 0) + (sm.failed || 0);
        showToast('已推进到 ' + label + ' 并结算：处理 ' + sm.processed + ' 段，跳过 / 冻结 ' + skipped + ' 段。');
      }
    },
    'confirm-reset': function () {
      const onAdmin = readRoute().name === 'admin';
      A.adminReset();
      ui.sheet = null;
      ui.lastRouteKey = null;
      ui.topicsOpen = {};
      ui.chatDraft = {};
      if (onAdmin) {
        render();
        showToast('已重新载入种子数据。');
      } else {
        showToast('已重新载入种子数据。');
        go('#/login');
      }
    }
  };

  /* ---------------- events ---------------- */

  document.addEventListener('click', function (e) {
    const t = e.target;
    if (!t || !t.closest) return;
    const el = t.closest('[data-action]');
    if (!el) return;
    const action = el.getAttribute('data-action');
    const fn = handlers[action];
    if (!fn) return;
    if (el.tagName === 'A' || el.tagName === 'BUTTON') e.preventDefault();
    try {
      fn(el.dataset || {}, e, el);
    } catch (err) {
      if (window.console && console.error) console.error('[pi-love] action failed', action, err);
      showToast('这一步没有成功，可以再试一次。');
    }
  });

  document.addEventListener('input', function (e) {
    const t = e.target;
    if (!t || !t.getAttribute) return;
    if (t.id === 'chat-input') {
      const convId = t.getAttribute('data-conv');
      ui.chatDraft[convId] = t.value;
      t.style.height = 'auto';
      t.style.height = Math.min(t.scrollHeight, 96) + 'px';
    } else if (t.getAttribute('data-field') === 'matching-pref') {
      /* live label while dragging the slider; persistence happens on change */
      const label = document.getElementById('matching-pref-label');
      const txt = prefLabelText(Number(t.value));
      if (label) label.textContent = txt;
      t.setAttribute('aria-valuetext', txt);
    } else if (t.getAttribute('data-field') === 'report-note' && ui.sheet && ui.sheet.type === 'report') {
      ui.sheet.note = t.value;
    }
  });

  document.addEventListener('change', function (e) {
    const t = e.target;
    if (!t || !t.getAttribute) return;
    if (t.getAttribute('data-field') !== 'matching-pref') return;
    const me = currentMe();
    if (!me) return;
    if (!A.setMatchingPreference(me, t.value)) { showToast('没有保存成功，再试一次。'); return; }
    render();
    showToast('已记下，只作参考。');
  });

  document.addEventListener('keydown', function (e) {
    const t = e.target;
    if (!t || t.id !== 'chat-input') return;
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      sendFromInput(t.getAttribute('data-conv'));
    }
  });

  window.addEventListener('hashchange', function () {
    ui.sheet = null;
    ui.forceTop = false;
    render();
  });

  /* expose for manual QA / tests */
  window.PILove.app = { render: render, ui: ui, go: go };

  render();
})();
