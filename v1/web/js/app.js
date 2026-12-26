/* pi-love v1 app — API-driven static SPA (hash routing, same-origin fetch). */
(function () {
  'use strict';

  var API = window.PILoveAPI;
  var api = API.api;
  var R = window.PILoveRouter;
  var V = window.PILoveViews;
  var appEl = document.getElementById('app');
  var overlayEl = document.getElementById('overlay-root');
  var toastEl = document.getElementById('toast-root');
  var pollTimer = null;
  var toastTimer = null;
  var routeToken = 0;
  var sending = false;
  var lastRouteKey = null;

  var state = {
    me: null,
    route: { name: 'root' },
    login: { demoUsers: [], demoLoading: false, demoLoaded: false, demoUsersError: null, tab: 'login', error: null, busy: false, logicalDate: null },
    onboarding: { data: null, answers: {}, skipped: {}, error: null, busy: false },
    recs: { data: null, error: null },
    recDetail: { data: null, error: null },
    chatList: { data: null, error: null },
    chat: { card: null, messages: [], topics: [] },
    contacts: { data: null, error: null },
    history: { data: null, error: null },
    meBlocks: { data: null, error: null },
    admin: { data: null, error: null, busy: false },
    ui: { modal: null, routeError: null, chatDraft: '' }
  };

  /* ---------- small utilities ---------- */
  function readCachedDate() {
    try { return window.localStorage.getItem('pilove_v1_logical_date') || null; } catch (e) { return null; }
  }
  function cacheDate(date) {
    if (!date) return;
    try { window.localStorage.setItem('pilove_v1_logical_date', String(date)); } catch (e) { /* ignore */ }
  }
  function showToast(message, tone) {
    if (!toastEl) return;
    toastEl.innerHTML = '<div class="toast' + (tone ? ' toast--' + tone : '') + '" role="status">' + V.esc(message || '') + '</div>';
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.innerHTML = ''; }, 3400);
  }
  function downloadTextFile(filename, text) {
    var blob = new Blob([text || ''], { type: 'text/markdown;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = filename || 'memory.md';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }
  function readTextFile(file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result || '')); };
      reader.onerror = function () { reject(new Error('读取文件失败')); };
      reader.readAsText(file);
    });
  }
  function closeModal() {
    state.ui.modal = null;
    if (overlayEl) overlayEl.innerHTML = '';
  }
  function openModal(modal) {
    state.ui.modal = modal;
    if (overlayEl) overlayEl.innerHTML = V.modal(state);
  }
  function renderOverlay() {
    if (overlayEl) overlayEl.innerHTML = V.modal(state);
  }
  function mainEl() { return document.getElementById('main'); }
  function scrollY() {
    var m = mainEl();
    return m ? (m.scrollTop || 0) : (window.scrollY || window.pageYOffset || 0);
  }
  function setScrollY(y) {
    var m = mainEl();
    if (m) { m.scrollTop = y || 0; return; }
    try { window.scrollTo(0, y || 0); } catch (e) { /* ignore */ }
  }
  function render() {
    var name = state.route && state.route.name;
    var html;
    if (state.ui.routeError) html = V.errorPage(state, state.ui.routeError);
    else if (name === 'login') html = V.login(state);
    else if (name === 'onboarding') html = V.onboarding(state);
    else if (name === 'recommendations') html = V.recommendations(state);
    else if (name === 'rec') html = V.recDetail(state);
    else if (name === 'chats') html = V.chats(state);
    else if (name === 'chat') html = V.chat(state);
    else if (name === 'contacts') html = V.contacts(state);
    else if (name === 'history') html = V.history(state);
    else if (name === 'me') html = V.me(state);
    else if (name === 'admin') html = V.admin(state);
    else html = V.notFound(state);
    var keepScroll = scrollY();
    var routeKey = name + '|' + JSON.stringify(state.route || {});
    if (routeKey !== lastRouteKey) {
      keepScroll = 0;
      lastRouteKey = routeKey;
    }
    if (appEl) appEl.innerHTML = html;
    if (overlayEl) overlayEl.innerHTML = V.modal(state);
    /* #main is the only scroll container in the fixed panel; restore its position. */
    var nextMain = mainEl();
    if (nextMain) nextMain.scrollTop = keepScroll;
  }
  function renderPreserveScroll() {
    var y = scrollY();
    render();
    setScrollY(y);
  }
  function renderLoading(title) {
    if (appEl) appEl.innerHTML = V.loadingPage(state, title || 'pi-love');
    if (overlayEl) overlayEl.innerHTML = '';
  }
  function stopPolling() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  }
  function cacheMe(me) {
    state.me = me;
    if (me && me.logical_date) {
      cacheDate(me.logical_date);
      state.login.logicalDate = me.logical_date;
    }
  }
  async function refreshMe() {
    var me = await api.getMe();
    cacheMe(me);
    return me;
  }

  /* ---------- route loading ---------- */
  async function loadDemoUsers() {
    state.login.demoLoading = true;
    state.login.demoUsersError = null;
    try {
      var arr = await api.getDemoUsers();
      state.login.demoUsers = Array.isArray(arr) ? arr : (arr && Array.isArray(arr.users) ? arr.users : []);
      state.login.demoLoaded = true;
    } catch (e) {
      state.login.demoUsersError = e.message || '演示账号没有加载出来。';
      state.login.demoLoaded = false;
    }
    state.login.demoLoading = false;
  }

  async function handleRoute() {
    stopPolling();
    closeModal();
    var token = ++routeToken;
    var route = R.parseHash(window.location.hash);
    var g = R.guard(route, state.me);
    if (g) {
      var gh = R.hashFor(g.name);
      if (window.location.hash !== gh) { window.location.hash = gh; return; }
      route = g;
    }
    if (state.me && route.name !== 'login') {
      try {
        var fresh = await api.getMe();
        if (token !== routeToken) return;
        cacheMe(fresh);
      } catch (e) {
        if (token !== routeToken) return;
        if (e.status === 401) {
          state.me = null;
          state.login.logicalDate = readCachedDate();
          window.location.hash = '#/login';
          return;
        }
        /* keep previous me on transient failure; the loader below may retry/error */
      }
      var g2 = R.guard(route, state.me);
      if (g2) {
        var gh2 = R.hashFor(g2.name);
        if (window.location.hash !== gh2) { window.location.hash = gh2; return; }
        route = g2;
      }
    }
    state.route = route;
    state.ui.routeError = null;
    state.ui.chatDraft = '';
    document.title = 'pi-love · ' + R.routeTitle(route.name);

    if (route.name === 'login') {
      state.login.error = null;
      state.login.tab = 'login';
      state.login.logicalDate = readCachedDate() || state.login.logicalDate;
      state.login.demoLoading = !state.login.demoLoaded;
      render();
      if (!state.login.demoLoaded) {
        await loadDemoUsers();
        if (token !== routeToken) return;
        render();
      }
      return;
    }
    if (route.name === 'admin' && (!state.me || !state.me.user || !state.me.user.is_admin)) {
      if (appEl) appEl.innerHTML = V.adminDenied(state);
      if (overlayEl) overlayEl.innerHTML = '';
      return;
    }

    renderLoading(R.routeTitle(route.name));
    try {
      if (route.name === 'onboarding') {
        state.onboarding = { data: null, answers: {}, skipped: {}, error: null, busy: false };
        var qd = await api.getQuestions();
        if (token !== routeToken) return;
        if (qd && qd.completed) {
          try { await refreshMe(); } catch (e) { /* ignore */ }
          window.location.hash = '#/recommendations';
          return;
        }
        state.onboarding.data = qd;
        render();
      } else if (route.name === 'recommendations') {
        state.recs = { data: null, error: null };
        if (!(state.me && state.me.onboarding && state.me.onboarding.completed)) {
          render();
        } else {
          try {
            var rd = await api.getRecommendations();
            if (token !== routeToken) return;
            state.recs.data = rd;
          } catch (e) {
            if (token !== routeToken) return;
            if (e.status === 401) return handle401();
            if (e.code === 'onboarding_required' || e.status === 409) {
              showToast(e.message || '先完成问卷，再看推荐。', 'error');
              window.location.hash = '#/onboarding';
              return;
            }
            throw e;
          }
          render();
        }
      } else if (route.name === 'rec') {
        state.recDetail = { data: null, error: null };
        try {
          var cd = await api.getRecommendation(route.candidateId);
          if (token !== routeToken) return;
          state.recDetail.data = cd;
        } catch (e) {
          if (token !== routeToken) return;
          if (e.status === 401) return handle401();
          state.recDetail.error = e.message || '推荐详情没有加载出来。';
        }
        render();
      } else if (route.name === 'chats') {
        state.chatList = { data: null, error: null };
        try {
          var cl = await api.getConversations('active');
          if (token !== routeToken) return;
          state.chatList.data = cl;
        } catch (e) {
          if (token !== routeToken) return;
          if (e.status === 401) return handle401();
          state.chatList.error = e.message || '会话没有加载出来。';
        }
        render();
        if (!state.chatList.error) startChatsPolling();
      } else if (route.name === 'chat') {
        var cid = route.conversationId;
        state.chat = { card: null, messages: [], topics: [] };
        try {
          var results = await Promise.all([
            api.getConversation(cid),
            api.getMessages(cid, 0, 200),
            api.getTopics(cid).catch(function () { return { topics: [] }; })
          ]);
          if (token !== routeToken) return;
          state.chat.card = results[0];
          if (state.chat.card && state.chat.card.state === 'ended'
              && state.chat.card.end_mode === 'notify' && Number(state.chat.card.unread) > 0) {
            try {
              await api.markRead(cid);
              state.chat.card.unread = 0;
            } catch (e2) { /* read marker is best-effort */ }
          }
          state.chat.messages = (results[1] && Array.isArray(results[1].messages)) ? results[1].messages.slice().sort(function (a, b) { return Number(a.seq) - Number(b.seq); }) : [];
          state.chat.topics = (results[2] && Array.isArray(results[2].topics)) ? results[2].topics : [];
        } catch (e) {
          if (token !== routeToken) return;
          if (e.status === 401) return handle401();
          state.ui.routeError = e.message || '对话没有打开，请稍后再试。';
        }
        render();
        if (!state.ui.routeError) {
          startChatPolling();
          var chatMain = mainEl();
          if (chatMain) chatMain.scrollTop = chatMain.scrollHeight;
        }
      } else if (route.name === 'contacts') {
        state.contacts = { data: null, error: null };
        try {
          var cs = await api.getContacts();
          if (token !== routeToken) return;
          state.contacts.data = cs;
        } catch (e) {
          if (token !== routeToken) return;
          if (e.status === 401) return handle401();
          state.contacts.error = e.message || '通讯录没有加载出来。';
        }
        render();
      } else if (route.name === 'history') {
        state.history = { data: null, error: null };
        try {
          var hs = await api.getConversations('history');
          if (token !== routeToken) return;
          state.history.data = hs;
        } catch (e) {
          if (token !== routeToken) return;
          if (e.status === 401) return handle401();
          state.history.error = e.message || '历史记录没有加载出来。';
        }
        render();
      } else if (route.name === 'me') {
        state.meBlocks = { data: null, error: null };
        try {
          var blocks = await api.getBlocks();
          if (token !== routeToken) return;
          state.meBlocks.data = Array.isArray(blocks) ? blocks : [];
        } catch (e) {
          if (token !== routeToken) return;
          if (e.status === 401) return handle401();
          state.meBlocks.error = e.message || '屏蔽列表没有加载出来。';
        }
        render();
      } else if (route.name === 'admin') {
        state.admin = { data: null, error: null, busy: false };
        try {
          var ad = await api.getAdminState();
          if (token !== routeToken) return;
          state.admin.data = ad;
        } catch (e) {
          if (token !== routeToken) return;
          if (e.status === 401) return handle401();
          state.admin.error = e.message || '管理状态没有加载出来。';
        }
        render();
      } else {
        render();
      }
    } catch (err) {
      if (token !== routeToken) return;
      if (err && err.status === 401) return handle401();
      state.ui.routeError = (err && err.message) || '请求没有成功，请稍后再试。';
      render();
    }
  }

  function handle401() {
    state.me = null;
    stopPolling();
    closeModal();
    state.login.busy = false;
    state.login.logicalDate = readCachedDate();
    showToast('登录已过期，请重新登录。', 'error');
    if (window.location.hash === '#/login') handleRoute();
    else window.location.hash = '#/login';
  }

  /* ---------- polling ---------- */
  function maxSeq(messages) {
    return (messages || []).reduce(function (m, x) { return Math.max(m, Number(x.seq) || 0); }, 0);
  }
  function startChatsPolling() {
    stopPolling();
    pollTimer = setInterval(function () {
      if (!state.route || state.route.name !== 'chats') return;
      if (document.hidden) return;
      Promise.all([api.getConversations('active'), api.getMe()]).then(function (res) {
        if (!state.route || state.route.name !== 'chats') return;
        var data = res[0];
        var me = res[1];
        var changed = JSON.stringify(data) !== JSON.stringify(state.chatList.data)
          || ((state.me && state.me.unread_total) || 0) !== ((me && me.unread_total) || 0);
        cacheMe(me);
        if (changed) {
          state.chatList.data = data;
          renderPreserveScroll();
        }
      }).catch(function (err) {
        if (err && err.status === 401) handle401();
      });
    }, 2000);
  }
  function updateChatMessages() {
    var el = document.getElementById('chat-messages');
    if (!el || !state.chat.card) return;
    var meId = state.me && state.me.user ? state.me.user.id : '';
    var date = state.me ? state.me.logical_date : '';
    var page = mainEl();
    var nearBottom = page
      ? (page.scrollHeight - page.scrollTop - page.clientHeight < 180)
      : (window.innerHeight + scrollY() >= document.documentElement.scrollHeight - 180);
    el.innerHTML = V.renderMessages(state.chat.messages, meId, date);
    if (nearBottom && page) page.scrollTop = page.scrollHeight;
  }
  function updateChatChrome() {
    var card = state.chat.card;
    if (!card) return;
    var chrome = document.getElementById('chat-chrome');
    if (chrome) chrome.innerHTML = V.chatChrome(card, state);
    var ended = card.state === 'ended';
    var canSend = card.can_send !== false && !ended;
    var input = document.getElementById('chat-input');
    var send = document.querySelector('[data-action="send-message"]');
    var hint = document.getElementById('chat-composer-hint');
    if (input) {
      input.disabled = !canSend;
      if (canSend && state.ui.chatDraft) input.value = state.ui.chatDraft;
    }
    if (send) send.disabled = !canSend;
    if (hint) {
      hint.textContent = V.composerHint(card);
      hint.className = 'composer-hint' + ((!canSend || card.state === 'hidden') ? ' composer-hint--warn' : '');
    }
  }
  function startChatPolling() {
    stopPolling();
    pollTimer = setInterval(function () {
      pollChat().catch(function () { /* transient polling failure is retried silently */ });
    }, 1200);
  }
  async function pollChat(force) {
    if (sending && !force) return;
    if (!state.route || state.route.name !== 'chat' || !state.chat.card) return;
    if (document.hidden) return;
    var id = state.route.conversationId;
    var after = maxSeq(state.chat.messages);
    var results = await Promise.all([api.getConversation(id), api.getMessages(id, after, 200)]);
    if (!state.route || state.route.name !== 'chat' || state.route.conversationId !== id) return;
    if (sending && !force) return;
    var incoming = (results[1] && Array.isArray(results[1].messages)) ? results[1].messages : [];
    var merged = V.mergeMessages(state.chat.messages, incoming);
    if (merged.length !== state.chat.messages.length) {
      state.chat.messages = merged;
      updateChatMessages();
    }
    if (incoming.length > 0 && state.chat.card && state.chat.card.state === 'ended'
        && state.chat.card.end_mode === 'notify' && Number(state.chat.card.unread) > 0) {
      state.chat.card.unread = 0;
      api.markRead(id).catch(function () { /* best-effort */ });
      updateChatChrome();
    }
    if (JSON.stringify(results[0]) !== JSON.stringify(state.chat.card)) {
      state.chat.card = results[0];
      updateChatChrome();
    }
  }
  async function refreshChatCard() {
    if (!state.route || state.route.name !== 'chat') return;
    var id = state.route.conversationId;
    var card = await api.getConversation(id);
    if (!state.route || state.route.name !== 'chat' || state.route.conversationId !== id) return;
    state.chat.card = card;
    updateChatChrome();
  }

  /* ---------- chat helpers ---------- */
  function autoGrow(el) {
    if (!el) return;
    el.style.height = 'auto';
    var h = Math.min(el.scrollHeight || 40, 120);
    el.style.height = h + 'px';
  }
  function genClientId() {
    return 'c_' + Date.now() + '_' + Math.random().toString(36).slice(2, 10);
  }
  function bubbleDelay(text) {
    var length = String(text || '').replace(/\s/g, '').length;
    if (length > 50) return 3000 + Math.floor(Math.random() * 2001);
    if (length > 20) return 1000 + Math.floor(Math.random() * 2001);
    return 500 + Math.floor(Math.random() * 501);
  }
  function sleep(ms) {
    return new Promise(function (resolve) { setTimeout(resolve, ms); });
  }
  async function revealWhaleReplies(convId, replies) {
    for (var i = 0; i < replies.length; i++) {
      await sleep(bubbleDelay(replies[i].body));
      if (!(state.route && state.route.name === 'chat' && state.route.conversationId === convId)) return;
      state.chat.messages = V.mergeMessages(state.chat.messages, [replies[i]]);
      updateChatMessages();
      var main = mainEl();
      if (main) main.scrollTop = main.scrollHeight;
    }
  }
  function findQuestion(qid) {
    var qs = (state.onboarding.data && state.onboarding.data.questions) || [];
    for (var i = 0; i < qs.length; i++) if (qs[i].id === qid) return qs[i];
    return null;
  }
  function updateOnbProgress() {
    var el = document.querySelector('[data-onb-progress]');
    if (!el || !state.onboarding.data) return;
    var n = V.countAnswered(state.onboarding.data.questions, state.onboarding.answers, state.onboarding.skipped);
    el.textContent = '已回答 ' + n + ' 题';
  }

  /* ---------- auth / me actions ---------- */
  async function afterAuth() {
    var me = await refreshMe();
    state.login.busy = false;
    state.login.error = null;
    var target = (me.onboarding && me.onboarding.completed) ? '#/recommendations' : '#/onboarding';
    if (window.location.hash === target) await handleRoute();
    else window.location.hash = target;
  }
  function resetDataAfterLogout() {
    state.onboarding = { data: null, answers: {}, skipped: {}, error: null, busy: false };
    state.recs = { data: null, error: null };
    state.recDetail = { data: null, error: null };
    state.chatList = { data: null, error: null };
    state.chat = { card: null, messages: [], topics: [] };
    state.contacts = { data: null, error: null };
    state.history = { data: null, error: null };
    state.meBlocks = { data: null, error: null };
    state.admin = { data: null, error: null, busy: false };
    state.ui.chatDraft = '';
    state.ui.modal = null;
  }
  async function doSendMessage() {
    if (sending) return;
    var input = document.getElementById('chat-input');
    if (!input || input.disabled) return;
    var card = state.chat.card;
    if (!card) return;
    if (card.state === 'ended') { showToast('对话已结束，恢复后才能发送消息。', 'error'); return; }
    if (card.can_send === false) { showToast('对方已结束对话并设置为不接收消息，暂时无法发送。', 'error'); return; }
    var body = input.value.trim();
    if (!body) { showToast('写点什么再发送吧。', 'error'); input.focus(); return; }
    var id = state.route && state.route.conversationId;
    if (!id) return;
    sending = true;
    try {
      var res = await api.sendMessage(id, body, genClientId());
      if (!(state.route && state.route.name === 'chat' && state.route.conversationId === id)) { sending = false; return; }
      if (res && res.message) {
        var replyBatch = (Array.isArray(res.replies) ? res.replies : (res.reply ? [res.reply] : []))
          .filter(function (m) { return m && m.sender_id === 'whale'; });
        state.chat.messages = V.mergeMessages(state.chat.messages, [res.message]);
        state.ui.chatDraft = '';
        input.value = '';
        autoGrow(input);
        updateChatMessages();
        var sentMain = mainEl();
        if (sentMain) sentMain.scrollTop = sentMain.scrollHeight;
        if (replyBatch.length) await revealWhaleReplies(id, replyBatch);
        if (res.ai_error) showToast(res.ai_error, 'error');
      } else {
        await pollChat(true).catch(function () {});
        state.ui.chatDraft = '';
        input.value = '';
      }
      sending = false;
      input.focus();
    } catch (err) {
      sending = false;
      if (err && err.status === 409) {
        try { await refreshChatCard(); } catch (e2) { /* ignore */ }
      }
      throw err;
    }
  }
  function savePreference(value) {
    var v = Math.round(Number(value) * 100) / 100;
    if (!isFinite(v)) return;
    api.setMatchingPreference(v).then(function (res) {
      if (state.me) {
        state.me.matching_preference = {
          stated_similarity: (res && typeof res.stated_similarity === 'number') ? res.stated_similarity : v,
          updated_at: res ? res.updated_at : null
        };
      }
      showToast('已保存「更想认识」的倾向。', 'ok');
    }).catch(function (err) {
      if (err && err.status === 401) return handle401();
      showToast((err && err.message) || '保存没有成功，请稍后再试。', 'error');
      if (state.route.name === 'me') renderPreserveScroll();
    });
  }
  function saveHaremMode(enabled) {
    api.setAiHaremMode(!!enabled).then(function (res) {
      if (state.admin && state.admin.data) {
        state.admin.data.ai_harem_mode = !!(res && typeof res.ai_harem_mode === 'boolean' ? res.ai_harem_mode : enabled);
      }
      showToast(enabled ? '爽文模式已开启（仅管理端调试）。' : '爽文模式已关闭，AI 关系状态已重置。', 'ok');
      if (state.route && state.route.name === 'admin') renderPreserveScroll();
    }).catch(function (err) {
      if (err && err.status === 401) return handle401();
      showToast((err && err.message) || '爽文模式切换失败。', 'error');
      if (state.route && state.route.name === 'admin') render();
    });
  }

  /* ---------- action dispatcher ---------- */
  async function dispatch(action, el) {
    var me = state.me;
    var route = state.route || {};
    var convId = route.name === 'chat' ? route.conversationId : null;

    if (action === 'set-login-tab') {
      state.login.tab = el.getAttribute('data-tab') === 'register' ? 'register' : 'login';
      state.login.error = null;
      render();
      return;
    }
    if (action === 'demo-login') {
      if (state.login.busy) return;
      var uid = el.getAttribute('data-user-id');
      if (!uid) return;
      state.login.busy = true;
      state.login.error = null;
      render();
      try {
        await api.demoLogin(uid);
        await afterAuth();
      } catch (e) {
        state.login.busy = false;
        state.login.error = e.message || '登录没有成功，请稍后再试。';
        if (state.route.name === 'login') render();
        showToast(state.login.error, 'error');
      }
      return;
    }
    if (action === 'retry-demo-users') {
      state.login.demoLoaded = false;
      state.login.demoUsersError = null;
      state.login.demoLoading = true;
      render();
      await loadDemoUsers();
      if (state.route.name === 'login') render();
      return;
    }
    if (action === 'retry-route') {
      await handleRoute();
      return;
    }
    if (action === 'close-modal') {
      closeModal();
      return;
    }
    if (action === 'toggle-skip') {
      if (state.route.name !== 'onboarding' || !state.onboarding.data) return;
      var sq = el.getAttribute('data-qid');
      if (!sq) return;
      if (state.onboarding.skipped[sq]) delete state.onboarding.skipped[sq];
      else { state.onboarding.skipped[sq] = true; delete state.onboarding.answers[sq]; }
      renderPreserveScroll();
      return;
    }
    if (action === 'pick-likert') {
      if (state.route.name !== 'onboarding' || !state.onboarding.data) return;
      var lq = el.getAttribute('data-qid');
      var lv = Number(el.getAttribute('data-value'));
      if (!lq || state.onboarding.skipped[lq] || !isFinite(lv)) return;
      state.onboarding.answers[lq] = lv;
      renderPreserveScroll();
      return;
    }
    if (action === 'toggle-option') {
      if (state.route.name !== 'onboarding' || !state.onboarding.data) return;
      var mq = el.getAttribute('data-qid');
      var oid = el.getAttribute('data-option-id');
      if (!mq || oid === null || state.onboarding.skipped[mq]) return;
      var q = findQuestion(mq);
      if (!q) return;
      var cur = Array.isArray(state.onboarding.answers[mq]) ? state.onboarding.answers[mq].slice() : [];
      var idx = cur.indexOf(oid);
      if (idx !== -1) cur.splice(idx, 1);
      else {
        var max = (q.max_select === null || q.max_select === undefined) ? null : Number(q.max_select);
        if (max !== null && cur.length >= max) {
          showToast('这道题最多选择 ' + max + ' 项；想换的话先取消一项。', 'error');
          return;
        }
        cur.push(oid);
      }
      state.onboarding.answers[mq] = cur;
      renderPreserveScroll();
      return;
    }
    if (action === 'submit-onboarding') {
      if (state.route.name !== 'onboarding' || !state.onboarding.data || state.onboarding.busy) return;
      var payload = V.buildOnboardingPayload(state.onboarding.data, state.onboarding.answers, state.onboarding.skipped);
      if (!payload.ok) {
        state.onboarding.error = payload.message;
        renderPreserveScroll();
        showToast(payload.message, 'error');
        return;
      }
      state.onboarding.busy = true;
      state.onboarding.error = null;
      renderPreserveScroll();
      try {
        await api.submitAnswers(payload.answers);
        state.onboarding.busy = false;
        try { await refreshMe(); } catch (e1) { /* ignore */ }
        showToast('问卷已提交，公开摘要已经生成。', 'ok');
        if (window.location.hash === '#/recommendations') await handleRoute();
        else window.location.hash = '#/recommendations';
      } catch (e) {
        state.onboarding.busy = false;
        if (e && e.status === 401) return handle401();
        if (e && (e.status === 409 || e.code === 'answers_locked')) {
          try { await refreshMe(); } catch (e2) { /* ignore */ }
          showToast('问卷已经提交过了，不能重复提交。', 'error');
          if (window.location.hash === '#/recommendations') await handleRoute();
          else window.location.hash = '#/recommendations';
          return;
        }
        state.onboarding.error = e.message || '提交没有成功，请稍后再试。';
        renderPreserveScroll();
        showToast(state.onboarding.error, 'error');
      }
      return;
    }
    if (action === 'start-chat') {
      var target = el.getAttribute('data-target');
      if (!target) return;
      el.disabled = true;
      try {
        var res = await api.createConversation(target);
        if (res && res.conversation_id) {
          window.location.hash = '#/chat/' + encodeURIComponent(String(res.conversation_id));
        } else {
          throw { message: '没能打开聊天，请稍后再试。' };
        }
      } catch (e) {
        el.disabled = false;
        if (e && e.status === 409 && (e.code === 'onboarding_required' || !e.code)) {
          showToast(e.message || '先完成问卷，再看推荐。', 'error');
          if (e.code === 'onboarding_required') window.location.hash = '#/onboarding';
          return;
        }
        throw e;
      }
      return;
    }
    if (action === 'open-block' || action === 'open-report') {
      openModal({
        type: action === 'open-block' ? 'block' : 'report',
        userId: el.getAttribute('data-user-id') || '',
        name: el.getAttribute('data-name') || '对方',
        from: el.getAttribute('data-from') || 'chat',
        convId: el.getAttribute('data-from') === 'chat' ? convId : ''
      });
      return;
    }
    if (action === 'open-revoke') {
      openModal({ type: 'revoke' });
      return;
    }
    if (action === 'toggle-consent') {
      if (!convId) return;
      el.disabled = true;
      try {
        await api.grantConsent(convId);
        showToast('已同意用于匹配；等对方也同意后生效。', 'ok');
        await refreshChatCard();
      } catch (e) {
        el.disabled = false;
        throw e;
      }
      return;
    }
    if (action === 'confirm-revoke') {
      closeModal();
      if (!convId) return;
      try {
        await api.revokeConsent(convId);
        showToast('已撤回同意：只停止后续更新，已有画像证据保留。', 'ok');
        await refreshChatCard();
      } catch (e) {
        if (e && e.status === 409) { try { await refreshChatCard(); } catch (e2) { /* ignore */ } }
        throw e;
      }
      return;
    }
    if (action === 'toggle-matching') {
      var current = !(state.me && state.me.matching_enabled === false);
      try {
        var mr = await api.setMatchingEnabled(!current);
        await refreshMe();
        showToast(
          mr && mr.matching_enabled
            ? '已开启匹配；你之后发出的消息会用于更新自己的画像。'
            : '已关闭匹配；之后不再更新，重新开启会补算结算窗口内关闭期间的消息。',
          'ok'
        );
        if (state.route.name === 'chat') await refreshChatCard();
        else renderPreserveScroll();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'enable-ai') {
      var keyInput = document.getElementById('ai-api-key');
      var aiKey = keyInput ? keyInput.value.trim() : '';
      if (!aiKey) {
        showToast('请输入正确api', 'error');
        if (keyInput) keyInput.focus();
        return;
      }
      el.disabled = true;
      try {
        var aiRes = await api.enableAi(aiKey);
        await refreshMe();
        showToast((aiRes && aiRes.message) || '接入成功', 'ok');
        if (state.route.name === 'me') renderPreserveScroll();
      } catch (e) {
        el.disabled = false;
        showToast((e && e.message) || '请输入正确api', 'error');
      }
      return;
    }
    if (action === 'disable-ai') {
      try {
        await api.disableAi();
        await refreshMe();
        showToast('已关闭 AI 模拟；推荐中不再显示「鲸鱼」。', 'ok');
        if (state.route.name === 'me') renderPreserveScroll();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'select-role-card') {
      var cardId = el.getAttribute('data-card-id');
      if (!cardId) return;
      try {
        await api.selectRoleCard(cardId);
        await refreshMe();
        showToast('已切换角色卡；下一次对话会按新角色卡进行。', 'ok');
        if (state.route.name === 'me') renderPreserveScroll();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'add-role-card') {
      function pickValue(id) {
        var node = document.getElementById(id);
        return node ? node.value.trim() : '';
      }
      var cardPayload = {
        name: pickValue('role-card-name'),
        description: pickValue('role-card-description'),
        personality: pickValue('role-card-personality'),
        scenario: pickValue('role-card-scenario'),
        first_mes: pickValue('role-card-first-mes'),
        mes_example: pickValue('role-card-mes-example')
      };
      if (!cardPayload.name) {
        showToast('请填写角色名。', 'error');
        var nameNode = document.getElementById('role-card-name');
        if (nameNode) nameNode.focus();
        return;
      }
      el.disabled = true;
      try {
        await api.addRoleCard(cardPayload);
        await refreshMe();
        showToast('已添加并选中自定义角色卡。', 'ok');
        if (state.route.name === 'me') renderPreserveScroll();
      } catch (e) {
        el.disabled = false;
        showToast((e && e.message) || '角色卡没有添加成功。', 'error');
      }
      return;
    }
    if (action === 'open-delete-role-card') {
      openModal({
        type: 'delete-role-card',
        name: el.getAttribute('data-name') || '角色卡',
        cardId: el.getAttribute('data-card-id') || ''
      });
      return;
    }
    if (action === 'confirm-delete-role-card') {
      var drm = state.ui.modal || {};
      var delCardId = el.getAttribute('data-card-id') || drm.cardId || '';
      closeModal();
      if (!delCardId) return;
      try {
        await api.deleteRoleCard(delCardId);
        await refreshMe();
        showToast('已删除角色卡；aiconfig 已同步移除。', 'ok');
        if (state.route.name === 'me') renderPreserveScroll();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'open-clear-memory') {
      openModal({ type: 'clear-memory' });
      return;
    }
    if (action === 'confirm-clear-memory') {
      closeModal();
      try {
        await api.clearAiMemory();
        showToast('当前用户的 memory 和与鲸鱼的本地聊天记录已清除。', 'ok');
      } catch (e) { throw e; }
      return;
    }
    if (action === 'export-memory') {
      try {
        var memExport = await api.getAiMemory();
        downloadTextFile(
          (memExport && memExport.filename) || 'memory.md',
          (memExport && memExport.content) || ''
        );
        showToast('memory 已导出。', 'ok');
      } catch (e) { throw e; }
      return;
    }
    if (action === 'import-memory') {
      var memFileInput = document.getElementById('ai-memory-file');
      if (memFileInput) memFileInput.click();
      return;
    }
    if (action === 'friend-request') {
      if (!convId) return;
      try {
        var fr = await api.requestFriend(convId);
        showToast(fr && (fr.is_friend || fr.friend_state === 'friends') ? '你们已经成为好友。' : '好友邀请已发出，等对方确认。', 'ok');
        await refreshChatCard();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'friend-cancel') {
      if (!convId) return;
      try {
        await api.cancelFriendRequest(convId);
        showToast('已收回好友邀请。', 'ok');
        await refreshChatCard();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'friend-accept' || action === 'friend-decline') {
      var card = state.chat.card;
      var reqId = card ? card.friend_request_id : null;
      if (!reqId) { showToast('这份好友邀请已经失效，请刷新后再试。', 'error'); return; }
      try {
        if (action === 'friend-accept') await api.acceptFriendRequest(reqId);
        else await api.declineFriendRequest(reqId);
        showToast(action === 'friend-accept' ? '已接受好友邀请。' : '已婉拒好友邀请。', 'ok');
        await refreshChatCard();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'open-unfriend') {
      openModal({
        type: 'unfriend',
        name: el.getAttribute('data-name') || '对方',
        convId: el.getAttribute('data-conv-id') || convId || ''
      });
      return;
    }
    if (action === 'confirm-unfriend') {
      var um = state.ui.modal;
      closeModal();
      var ucid = (um && um.convId) || convId;
      if (!ucid) return;
      try {
        await api.unfriend(ucid);
        showToast('已删除好友；聊天记录和同意记录都保留。', 'ok');
        if (state.route.name === 'chat') await refreshChatCard();
        else if (state.route.name === 'contacts') {
          state.contacts.data = await api.getContacts();
          renderPreserveScroll();
        }
      } catch (e) { throw e; }
      return;
    }
    if (action === 'open-hide' || action === 'open-end') {
      var c0 = state.chat.card;
      if (!c0) return;
      if (c0.is_friend || c0.friend_state === 'friends') {
        showToast('好友会话会一直保留，不能隐藏或结束。', 'error');
        return;
      }
      openModal({ type: action === 'open-hide' ? 'hide' : 'end', name: (c0.peer && c0.peer.display_name) || '对方' });
      return;
    }
    if (action === 'confirm-hide' || action === 'confirm-end') {
      var endMode = el.getAttribute('data-mode') || 'notify';
      closeModal();
      if (!convId) return;
      try {
        if (action === 'confirm-hide') await api.hideConversation(convId);
        else await api.endConversation(convId, endMode);
        showToast(
          action === 'confirm-hide'
            ? '已隐藏，可在历史恢复中找到。'
            : (endMode === 'closed'
              ? '已结束：彻底不接收消息，可在历史恢复中找到并修改。'
              : '已结束：对方发消息时会出现在历史恢复的未读提示里。'),
          'ok'
        );
        if (window.location.hash === '#/history') await handleRoute();
        else window.location.hash = '#/history';
      } catch (e) {
        if (e && e.status === 409) {
          showToast(e.message || '好友会话不能隐藏或结束。', 'error');
          try { await refreshChatCard(); } catch (e2) { /* ignore */ }
          return;
        }
        throw e;
      }
      return;
    }
    if (action === 'set-end-mode') {
      var newMode = el.getAttribute('data-mode');
      if (!convId || (newMode !== 'closed' && newMode !== 'notify')) return;
      try {
        await api.setEndMode(convId, newMode);
        await refreshMe();
        showToast(
          newMode === 'closed'
            ? '已设置：结束后彻底不接收消息。'
            : '已设置：对方发消息时给未读提醒。',
          'ok'
        );
        await refreshChatCard();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'restore-conv') {
      var rid = el.getAttribute('data-conv-id') || convId;
      if (!rid) return;
      try {
        await api.restoreConversation(rid);
        showToast('已恢复到会话列表。', 'ok');
        if (state.route.name === 'history') {
          var hs = await api.getConversations('history');
          state.history.data = hs;
          renderPreserveScroll();
        } else if (state.route.name === 'chat') {
          await refreshChatCard();
        }
      } catch (e) { throw e; }
      return;
    }
    if (action === 'confirm-block') {
      var mb = state.ui.modal || {};
      var bid = el.getAttribute('data-user-id') || mb.userId;
      var bfrom = el.getAttribute('data-from') || mb.from || 'chat';
      closeModal();
      if (!bid) return;
      try {
        await api.blockUser(bid);
        showToast('已屏蔽；对方不会收到通知，会话与消息都会保留。', 'ok');
        if (bfrom === 'detail') {
          if (state.route.name === 'recommendations') await handleRoute();
          else window.location.hash = '#/recommendations';
        }
      } catch (e) { throw e; }
      return;
    }
    if (action === 'confirm-report') {
      var mr = state.ui.modal || {};
      var sel = document.getElementById('report-reason');
      var txt = document.getElementById('report-text');
      var code = sel ? String(sel.value || '') : '';
      var extra = txt ? String(txt.value || '').trim() : '';
      if (!code) { showToast('请选择一项原因，再提交。', 'error'); if (sel) sel.focus(); return; }
      var payloadR = { target_user_id: el.getAttribute('data-user-id') || mr.userId, reason_code: code };
      var rConv = el.getAttribute('data-conversation-id') || mr.convId;
      if (rConv) payloadR.conversation_id = rConv;
      if (extra) payloadR.reason_text = extra;
      var rfrom = el.getAttribute('data-from') || mr.from || 'chat';
      closeModal();
      try {
        await api.reportUser(payloadR);
        showToast('已收到你的反馈，对方不会收到通知。', 'ok');
        if (rfrom === 'detail') {
          if (state.route.name === 'recommendations') await handleRoute();
          else window.location.hash = '#/recommendations';
        }
      } catch (e) { throw e; }
      return;
    }
    if (action === 'use-topic') {
      var topic = el.getAttribute('data-text') || '';
      var ti = document.getElementById('chat-input');
      if (!ti) return;
      ti.value = topic;
      state.ui.chatDraft = topic;
      autoGrow(ti);
      ti.focus();
      return;
    }
    if (action === 'send-message') {
      await doSendMessage();
      return;
    }
    if (action === 'set-expectation') {
      var mode = el.getAttribute('data-mode');
      if (!mode) return;
      try {
        var er = await api.setExpectation(mode);
        if (state.me) state.me.relationship_expectation = (er && er.mode) || mode;
        showToast(
          mode === 'friend_only'
            ? '已设为「只交朋友」：推荐里不会出现期待发展关系的人。'
            : (mode === 'romance_only'
              ? '已设为「期待发展关系」：推荐里不会出现只交朋友的人。'
              : '已设为「顺其自然」：关系预期不再排除任何人。'),
          'ok'
        );
        if (state.route.name === 'me') renderPreserveScroll();
      } catch (e) { throw e; }
      return;
    }
    if (action === 'logout') {
      try { await api.logout(); } catch (e) { /* local logout regardless */ }
      stopPolling();
      closeModal();
      state.me = null;
      resetDataAfterLogout();
      state.login.busy = false;
      state.login.tab = 'login';
      state.login.error = null;
      state.login.logicalDate = readCachedDate();
      showToast('已退出登录。', 'ok');
      if (window.location.hash === '#/login') handleRoute();
      else window.location.hash = '#/login';
      return;
    }
    if (action === 'switch-peer') {
      var pid = el.getAttribute('data-user-id');
      if (!pid) return;
      el.disabled = true;
      try {
        await api.demoLogin(pid);
        await refreshMe();
        showToast('已切换为对方视角（演示）。', 'ok');
        await handleRoute();
      } catch (e) {
        el.disabled = false;
        if (e && e.status === 403) {
          showToast('这个账号不是演示账号，无法一键切换；请退出后用该账号登录。', 'error');
          return;
        }
        throw e;
      }
      return;
    }
    if (action === 'open-admin-reset') {
      openModal({ type: 'admin-reset' });
      return;
    }
    if (action === 'confirm-admin-reset') {
      closeModal();
      try {
        await api.adminReset();
        stopPolling();
        state.me = null;
        resetDataAfterLogout();
        state.login.logicalDate = readCachedDate();
        showToast('演示数据已重置，请重新登录。', 'ok');
        if (window.location.hash === '#/login') await handleRoute();
        else window.location.hash = '#/login';
      } catch (e) { throw e; }
      return;
    }
    if (action === 'admin-settle') {
      if (state.admin.busy || !state.admin.data) return;
      state.admin.busy = true;
      state.admin.error = null;
      renderPreserveScroll();
      try {
        var jobRes = await api.adminSettle(state.admin.data.logical_date);
        var job = jobRes && jobRes.job ? jobRes.job : null;
        var summary = '';
        if (job) {
          var cs = V.countsFor(job);
          summary = cs.map(function (c) { return c.label + ' ' + c.value; }).join(' · ');
        }
        try { await refreshMe(); } catch (e1) { /* ignore */ }
        state.admin.data = await api.getAdminState();
        state.admin.busy = false;
        renderPreserveScroll();
        showToast('结算完成：' + (summary || '已生成新的 job 日志。'), 'ok');
      } catch (e) {
        state.admin.busy = false;
        if (e && e.status === 401) return handle401();
        state.admin.error = e.message || '结算没有成功，请稍后再试。';
        renderPreserveScroll();
        showToast(state.admin.error, 'error');
      }
      return;
    }
    if (action === 'admin-time-travel') {
      if (state.admin.busy || !state.admin.data) return;
      var next = R.addDays(state.admin.data.logical_date, 1);
      if (!next) { showToast('当前逻辑日期格式不对，无法推进。', 'error'); return; }
      state.admin.busy = true;
      state.admin.error = null;
      renderPreserveScroll();
      try {
        await api.adminTimeTravel(next);
        try { await refreshMe(); } catch (e1) { /* ignore */ }
        state.admin.data = await api.getAdminState();
        state.admin.busy = false;
        renderPreserveScroll();
        showToast('逻辑日期已推进到 ' + next + '（还没有结算，先运行结算才会更新）。', 'ok');
      } catch (e) {
        state.admin.busy = false;
        if (e && e.status === 401) return handle401();
        state.admin.error = e.message || '时间旅行没有成功，请稍后再试。';
        renderPreserveScroll();
        showToast(state.admin.error, 'error');
      }
      return;
    }
    if (action === 'admin-refresh') {
      if (state.admin.busy) return;
      state.admin.busy = true;
      renderPreserveScroll();
      try {
        try { await refreshMe(); } catch (e1) { /* ignore */ }
        state.admin.data = await api.getAdminState();
        state.admin.busy = false;
        state.admin.error = null;
        renderPreserveScroll();
        showToast('已刷新。', 'ok');
      } catch (e) {
        state.admin.busy = false;
        state.admin.error = e.message || '刷新没有成功。';
        renderPreserveScroll();
        showToast(state.admin.error, 'error');
      }
      return;
    }
  }

  /* ---------- event wiring ---------- */
  async function onSubmit(event) {
    var form = event.target && event.target.closest ? event.target.closest('form[data-form]') : null;
    if (!form) return;
    event.preventDefault();
    if (state.login.busy) return;
    var kind = form.getAttribute('data-form');
    var fd = new FormData(form);
    try {
      if (kind === 'login') {
        var email = String(fd.get('email') || '').trim();
        var password = String(fd.get('password') || '');
        if (!email || !password) {
          state.login.error = '请填写邮箱和密码。';
          render();
          return;
        }
        state.login.busy = true;
        state.login.error = null;
        render();
        try {
          await api.login(email, password);
          await afterAuth();
        } catch (e) {
          state.login.busy = false;
          state.login.error = e.message || '登录没有成功，请检查邮箱和密码。';
          if (state.route.name === 'login') render();
          showToast(state.login.error, 'error');
        }
        return;
      }
      if (kind === 'register') {
        var name = String(fd.get('display_name') || '').trim();
        var remail = String(fd.get('email') || '').trim();
        var rpassword = String(fd.get('password') || '');
        if (!name || !remail || !rpassword) {
          state.login.error = '请把称呼、邮箱和密码都填上。';
          render();
          return;
        }
        if (rpassword.length < 6) {
          state.login.error = '密码至少需要 6 位。';
          render();
          return;
        }
        state.login.busy = true;
        state.login.error = null;
        render();
        try {
          await api.register({ display_name: name, email: remail, password: rpassword });
          await afterAuth();
        } catch (e) {
          state.login.busy = false;
          state.login.error = e.message || '注册没有成功，请稍后再试。';
          if (state.route.name === 'login') render();
          showToast(state.login.error, 'error');
        }
        return;
      }
    } catch (err) {
      state.login.busy = false;
      showToast((err && err.message) || '操作没有成功，请稍后再试。', 'error');
      if (state.route.name === 'login') render();
    }
  }

  document.addEventListener('click', function (event) {
    var el = event.target && event.target.closest ? event.target.closest('[data-action]') : null;
    if (!el) return;
    if (el.disabled) return;
    var action = el.getAttribute('data-action');
    if (!action) return;
    if (action === 'close-modal' && el.classList.contains('scrim') && event.target !== el) return;
    event.preventDefault();
    Promise.resolve(dispatch(action, el)).catch(function (err) {
      if (err && err.status === 401) { handle401(); return; }
      showToast((err && err.message) || '操作没有成功，请稍后再试。', 'error');
    });
  });

  document.addEventListener('input', function (event) {
    var t = event.target;
    if (!t) return;
    if (t.id === 'chat-input') {
      state.ui.chatDraft = t.value;
      autoGrow(t);
      return;
    }
    if (t.matches && t.matches('[data-input="onboarding-slider"]')) {
      if (state.route.name !== 'onboarding' || !state.onboarding.data) return;
      var qid = t.getAttribute('data-qid');
      if (!qid || state.onboarding.skipped[qid]) return;
      var q = findQuestion(qid);
      if (!q) return;
      var val = Number(t.value);
      state.onboarding.answers[qid] = val;
      var hint = V.sliderHint(val, q);
      var hintEl = document.querySelector('[data-slider-hint="' + qid + '"]');
      if (hintEl) hintEl.textContent = hint;
      t.setAttribute('aria-valuetext', hint);
      updateOnbProgress();
      return;
    }
    if (t.matches && t.matches('[data-input="onboarding-text"]')) {
      if (state.route.name !== 'onboarding' || !state.onboarding.data) return;
      var tq = t.getAttribute('data-qid');
      if (!tq || state.onboarding.skipped[tq]) return;
      state.onboarding.answers[tq] = t.value;
      updateOnbProgress();
      return;
    }
    if (t.matches && t.matches('[data-input="pref-slider"]')) {
      var pr = V.prefHint(Number(t.value));
      var pe = document.getElementById('pref-hint');
      if (pe) pe.textContent = pr;
      t.setAttribute('aria-valuetext', pr);
    }
  });

  document.addEventListener('change', function (event) {
    var t = event.target;
    if (!t || !t.matches) return;
    if (t.matches('[data-input="pref-slider"]')) {
      savePreference(t.value);
      return;
    }
    if (t.matches('[data-input="ai-harem-mode"]')) {
      saveHaremMode(!!t.checked);
      return;
    }
    if (t.id === 'ai-memory-file') {
      var memFile = t.files && t.files[0];
      t.value = '';
      if (!memFile) return;
      readTextFile(memFile).then(function (text) {
        return api.importAiMemory(text);
      }).then(function () {
        showToast('外部 memory 已读取并生效。', 'ok');
      }).catch(function (err) {
        if (err && err.status === 401) return handle401();
        showToast((err && err.message) || 'memory 导入失败。', 'error');
      });
    }
  });

  document.addEventListener('keydown', function (event) {
    var t = event.target;
    if (!t || t.id !== 'chat-input') return;
    if (event.key === 'Enter' && !event.shiftKey) {
      if (event.isComposing || event.keyCode === 229) return;
      event.preventDefault();
      doSendMessage().catch(function (err) {
        if (err && err.status === 401) return handle401();
        showToast((err && err.message) || '消息没有发出去，请稍后再试。', 'error');
      });
    }
  });

  document.addEventListener('submit', function (event) {
    onSubmit(event).catch(function (err) {
      if (err && err.status === 401) return handle401();
      showToast((err && err.message) || '操作没有成功，请稍后再试。', 'error');
    });
  });

  document.addEventListener('error', function (event) {
    var t = event.target;
    if (t && t.tagName === 'IMG' && t.getAttribute('data-avatar-img')) {
      t.style.display = 'none';
    }
  }, true);

  window.addEventListener('hashchange', function () { handleRoute(); });

  /* ---------- boot ---------- */
  async function boot() {
    state.login.logicalDate = readCachedDate();
    try {
      var me = await api.getMe();
      cacheMe(me);
    } catch (e) {
      state.me = null;
    }
    if (!window.location.hash) {
      var target = state.me ? ((state.me.onboarding && state.me.onboarding.completed) ? '#/recommendations' : '#/onboarding') : '#/login';
      if (window.history && window.history.replaceState) window.history.replaceState(null, '', target);
      else window.location.hash = target;
    }
    await handleRoute();
  }

  window.PILoveApp = { state: state, handleRoute: handleRoute };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
