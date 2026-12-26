/* pi-love v1 API client — same-origin fetch, HttpOnly cookie session. No mock data. */
(function (root) {
  'use strict';

  function ApiError(message, code, status, payload) {
    this.name = 'ApiError';
    this.message = message || '请求没有成功，请稍后再试。';
    this.code = code || 'request_failed';
    this.status = status || 0;
    this.payload = payload === undefined ? null : payload;
  }
  ApiError.prototype = Object.create(Error.prototype);
  ApiError.prototype.constructor = ApiError;

  function statusMessage(status) {
    if (status === 400) return '请求内容有误，请检查后再试。';
    if (status === 401) return '登录已过期，请重新登录。';
    if (status === 403) return '当前账号没有执行这个操作的权限。';
    if (status === 404) return '没有找到对应的内容。';
    if (status === 409) return '当前状态不允许这个操作，请刷新后再试。';
    if (status === 422) return '提交的内容不符合要求，请检查后再试。';
    if (status >= 500) return '服务暂时不可用，请稍后再试。';
    return '请求没有成功，请稍后再试。';
  }

  async function request(method, path, opts) {
    opts = opts || {};
    var fetchFn = root.fetch || (typeof fetch === 'function' ? fetch : null);
    if (!fetchFn) {
      throw new ApiError('当前环境不支持网络请求。', 'fetch_unavailable', 0, null);
    }
    var headers = { 'Accept': 'application/json' };
    var init = {
      method: method,
      credentials: 'same-origin',
      headers: headers,
      cache: 'no-store'
    };
    if (opts.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    if (opts.signal) init.signal = opts.signal;
    var res;
    try {
      res = await fetchFn(path, init);
    } catch (e) {
      throw new ApiError('网络暂时不可用，请检查本地服务后重试。', 'network_error', 0, null);
    }
    var text = '';
    try {
      text = await res.text();
    } catch (e) {
      text = '';
    }
    var data = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch (e) {
        data = null;
      }
    }
    if (!res.ok) {
      var err = data && data.error ? data.error : null;
      throw new ApiError(
        (err && err.message) || statusMessage(res.status),
        (err && err.code) || ('http_' + res.status),
        res.status,
        data
      );
    }
    return data === null || data === undefined ? {} : data;
  }

  function qid(id) { return encodeURIComponent(String(id)); }

  var api = {
    request: request,

    /* auth + me */
    getDemoUsers: function () { return request('GET', '/api/demo/users'); },
    login: function (email, password) { return request('POST', '/api/auth/login', { body: { email: email, password: password } }); },
    register: function (payload) { return request('POST', '/api/auth/register', { body: payload }); },
    demoLogin: function (userId) { return request('POST', '/api/auth/demo', { body: { user_id: userId } }); },
    logout: function () { return request('POST', '/api/auth/logout'); },
    getMe: function () { return request('GET', '/api/me'); },
    setExpectation: function (mode) { return request('PUT', '/api/me/relationship-expectation', { body: { mode: mode } }); },
    getMatchingPreference: function () { return request('GET', '/api/me/matching-preference'); },
    setMatchingPreference: function (statedSimilarity) {
      return request('PUT', '/api/me/matching-preference', { body: { stated_similarity: statedSimilarity } });
    },
    setMatchingEnabled: function (enabled) {
      return request('PUT', '/api/me/matching-enabled', { body: { enabled: !!enabled } });
    },
    enableAi: function (apiKey) {
      return request('POST', '/api/me/ai/enable', { body: { api_key: apiKey } });
    },
    disableAi: function () { return request('POST', '/api/me/ai/disable'); },
    selectRoleCard: function (cardId) {
      return request('PUT', '/api/me/ai/role-card', { body: { card_id: cardId } });
    },
    addRoleCard: function (payload) {
      return request('POST', '/api/me/ai/role-cards', { body: payload });
    },
    deleteRoleCard: function (cardId) {
      return request('DELETE', '/api/me/ai/role-cards/' + qid(cardId));
    },
    getAiMemory: function () { return request('GET', '/api/me/ai/memory'); },
    importAiMemory: function (content) {
      return request('POST', '/api/me/ai/memory/import', { body: { content: content } });
    },
    clearAiMemory: function () { return request('POST', '/api/me/ai/memory/clear'); },
    getBlocks: function () { return request('GET', '/api/me/blocks'); },

    /* questions */
    getQuestions: function () { return request('GET', '/api/questions'); },
    submitAnswers: function (answers) { return request('POST', '/api/questions/answers', { body: { answers: answers } }); },

    /* recommendations */
    getRecommendations: function () { return request('GET', '/api/recommendations'); },
    getRecommendation: function (candidateId) { return request('GET', '/api/recommendations/' + qid(candidateId)); },

    /* conversations + chat */
    createConversation: function (targetUserId) { return request('POST', '/api/conversations', { body: { target_user_id: targetUserId } }); },
    getConversations: function (scope) { return request('GET', '/api/conversations?scope=' + qid(scope || 'active')); },
    getConversation: function (conversationId) { return request('GET', '/api/conversations/' + qid(conversationId)); },
    getMessages: function (conversationId, afterSeq, limit) {
      return request('GET', '/api/conversations/' + qid(conversationId) + '/messages?after_seq=' + encodeURIComponent(String(afterSeq || 0)) + '&limit=' + encodeURIComponent(String(limit || 200)));
    },
    sendMessage: function (conversationId, body, clientMessageId) {
      var payload = { body: body };
      if (clientMessageId) payload.client_message_id = clientMessageId;
      return request('POST', '/api/conversations/' + qid(conversationId) + '/messages', { body: payload });
    },
    grantConsent: function (conversationId) { return request('PUT', '/api/conversations/' + qid(conversationId) + '/match-consent'); },
    revokeConsent: function (conversationId) { return request('DELETE', '/api/conversations/' + qid(conversationId) + '/match-consent'); },
    getTopics: function (conversationId) { return request('GET', '/api/conversations/' + qid(conversationId) + '/topics'); },

    /* friends */
    requestFriend: function (conversationId) { return request('POST', '/api/conversations/' + qid(conversationId) + '/friend-request'); },
    cancelFriendRequest: function (conversationId) { return request('POST', '/api/conversations/' + qid(conversationId) + '/friend-request/cancel'); },
    acceptFriendRequest: function (requestId) { return request('POST', '/api/friend-requests/' + qid(requestId) + '/accept'); },
    declineFriendRequest: function (requestId) { return request('POST', '/api/friend-requests/' + qid(requestId) + '/decline'); },
    unfriend: function (conversationId) { return request('DELETE', '/api/conversations/' + qid(conversationId) + '/friend'); },

    /* visibility */
    hideConversation: function (conversationId) { return request('POST', '/api/conversations/' + qid(conversationId) + '/hide'); },
    restoreConversation: function (conversationId) { return request('POST', '/api/conversations/' + qid(conversationId) + '/restore'); },
    endConversation: function (conversationId, mode) {
      return request('POST', '/api/conversations/' + qid(conversationId) + '/end', mode ? { body: { mode: mode } } : undefined);
    },
    setEndMode: function (conversationId, mode) {
      return request('PUT', '/api/conversations/' + qid(conversationId) + '/end-mode', { body: { mode: mode } });
    },
    markRead: function (conversationId) {
      return request('POST', '/api/conversations/' + qid(conversationId) + '/read');
    },

    /* contacts + safety */
    getContacts: function () { return request('GET', '/api/contacts'); },
    blockUser: function (targetUserId) { return request('POST', '/api/blocks', { body: { target_user_id: targetUserId } }); },
    reportUser: function (payload) { return request('POST', '/api/reports', { body: payload }); },

    /* admin */
getAdminState: function () { return request('GET', '/api/admin/state'); },
setAiHaremMode: function (enabled) { return request('POST', '/api/admin/ai-harem-mode', { body: { enabled: enabled } }); },
adminTimeTravel: function (date) { return request('POST', '/api/admin/time-travel', { body: { date: date } }); },
    adminSettle: function (day) { return request('POST', '/api/admin/settlement', { body: day ? { day: day } : {} }); },
    adminJobs: function () { return request('GET', '/api/admin/jobs'); },
    adminReset: function () { return request('POST', '/api/admin/reset'); },

    /* avatars are served by the API as SVG */
    avatarUrl: function (userId) { return '/api/avatars/' + qid(userId); }
  };

  root.PILoveAPI = { api: api, ApiError: ApiError, request: request };
})(typeof window !== 'undefined' ? window : (typeof globalThis !== 'undefined' ? globalThis : this));
