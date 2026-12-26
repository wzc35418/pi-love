/* pi-love prototype — local mock data.
 * No network, no API keys, no raw answers of other users.
 * Field names follow docs/prototype/api/openapi.yaml (api-architect) where practical:
 *   recommendation item: {candidate_id, display_name, avatar_url, profile_summary:{public_tags, public_line}}
 *   reason: {type:'common'|'complement', label, text}
 *   conversation card: see store.js toConversationCardDto()
 * Everything here is demo fixture data.
 */
(function () {
  'use strict';

  const MOCK = {
    version: '2026.06.08-demo.3',
    storageKey: 'pi-love-proto-v1',

    /* Demo calendar: day index -8 = 5月31日, -1 = 6月7日, 0 = 6月8日（今天）, 1 = 6月9日 … */
    calendar: { baseYear: 2026, baseMonth: 5, baseDay: 31, baseDayIndex: -8 },

    /* UI / dynamics constants — mirrors docs/prototype/algorithm (suggested defaults). */
    constants: {
      presence_floor: 0.15,
      opacity_floor: 0.20,
      /* 未进入匹配（未双方同意 / 从未结算）：中性存在感、不淡化（对齐 algo_ref.dynamics.presence_view）。 */
      unconsented_presence: 0.50,
      initial_presence: 0.50,
      /* 新会话宽限期：settle day - created_day < grace_days → presence 不低于 grace_presence。
         与参考实现 config.py 对齐：unconsented_presence=0.50、grace_presence=0.60、grace_days=3；
         权重/质量公式仍为演示简化（参考实现 w_l7=1.2, w_recency=1.0, w_mutual=1.0, w_silent=0.5 等）。 */
      grace_presence: 0.60,
      grace_days: 3,
      window_days: 7,
      settle_time: '04:00',
      /* Simplified demo-only presence formula; the real algorithm lives on the server. */
      weights: { a7: 1.8, l7: 1.5, recency: 2.8, mutual: 0.5, silent: 0.25, intercept: 2.5 },
      quality: { one_side: 0.35, both_base: 0.55, both_per_min: 0.05, both_max: 0.80 }
    },

    expectations: [
      { key: 'open', label: '顺其自然', hint: '先认识，再看会走到哪里', hard: false },
      { key: 'friend_only', label: '只交朋友', hint: '会作为明确的匹配条件', hard: true },
      { key: 'romance_only', label: '只想恋爱', hint: '会作为明确的匹配条件', hard: true }
    ],

    /* Explainable dimensions used by the first-round question tree + mock reasons. */
    dimensionMeta: {
      'values.growth': { family: 'values', layer: 'long', explainable: true, complement: false, label: '成长与自我实现' },
      'values.connection': { family: 'values', layer: 'long', explainable: true, complement: false, label: '关系与陪伴' },
      'values.peace': { family: 'values', layer: 'long', explainable: true, complement: false, label: '安稳与节奏' },
      'values.freedom': { family: 'values', layer: 'long', explainable: true, complement: false, label: '自由与独立' },
      'values.understanding': { family: 'values', layer: 'long', explainable: true, complement: false, label: '理解与同理' },
      'values.curiosity': { family: 'values', layer: 'long', explainable: true, complement: false, label: '好奇与开放' },
      'values.security': { family: 'values', layer: 'long', explainable: true, complement: false, label: '稳定与安全' },
      'values.faith': { family: 'values', layer: 'long', explainable: false, complement: false, label: '信仰 / 人生意义（仅注册表示意，永不进入理由与摘要）' },

      'cognition.reason': { family: 'traits', layer: 'long', explainable: true, complement: false, label: '理性思考' },
      'cognition.intuition': { family: 'traits', layer: 'long', explainable: true, complement: false, label: '直觉感受' },
      'cognition.consult': { family: 'traits', layer: 'long', explainable: true, complement: false, label: '与人商量' },
      'cognition.try': { family: 'traits', layer: 'long', explainable: true, complement: false, label: '先试再说' },
      'cognition.depth': { family: 'traits', layer: 'long', explainable: true, complement: false, label: '想深一点' },
      'cognition.action': { family: 'traits', layer: 'long', explainable: true, complement: false, label: '马上动手' },
      'cognition.dialogue': { family: 'traits', layer: 'long', explainable: true, complement: false, label: '对话交流' },
      'cognition.link': { family: 'traits', layer: 'long', explainable: true, complement: false, label: '建立联系' },

      'interests.reading_film': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '阅读与电影' },
      'interests.outdoors': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '户外与山野' },
      'interests.music': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '音乐与现场' },
      'interests.cooking': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '做饭与食物' },
      'interests.craft': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '手作与画画' },
      'interests.sports': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '运动与身体' },
      'interests.writing': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '写点东西' },
      'interests.tech': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '科技与新奇' },
      'interests.explore': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '去没去过的地方' },
      'interests.cozy': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '窝在家里' },
      'interests.social': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '和朋友吃饭' },
      'interests.solitude': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '一个人散步' },
      'interests.make': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '做点小东西' },
      'interests.rest': { family: 'interests', layer: 'mid', explainable: true, complement: true, label: '好好休息' },

      'style.observe': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '先听，再慢慢加入' },
      'style.warm': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '很快热络起来' },
      'style.flow': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '跟着氛围走' },
      'style.one_on_one': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '和熟人深聊' },
      'style.direct': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '直接一点' },
      'style.gentle': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '委婉温和' },
      'style.find_common': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '先找共同话题' },
      'style.listen_first': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '让对方先说' },
      'style.space': { family: 'style', layer: 'mid', explainable: true, complement: true, label: '先自己待一会儿' },

      'pace.steady': { family: 'pace', layer: 'mid', explainable: true, complement: true, label: '慢一点，但认真回' },
      'pace.spontaneous': { family: 'pace', layer: 'mid', explainable: true, complement: true, label: '想到就发' },
      'pace.scheduled': { family: 'pace', layer: 'mid', explainable: true, complement: true, label: '固定时间聊' },
      'pace.mood': { family: 'pace', layer: 'mid', explainable: true, complement: true, label: '看心情和状态' },

      'pref.near': { family: 'preference', layer: 'static', explainable: false, complement: false, label: '更想认识相近的人（只作参考）' },
      'pref.complement': { family: 'preference', layer: 'static', explainable: false, complement: false, label: '更想认识互补的人（只作参考）' },
      'pref.open': { family: 'preference', layer: 'static', explainable: false, complement: false, label: '都可以（只作参考）' }
    },

    /* ---------- first-round fixed question tree: 11 questions, skippable, non-editable once submitted ---------- */
    questionTree: {
      round: 1,
      title: '先认识一下你',
      intro: '这一轮是固定的几道题，没有标准答案，也没有“类型”。不想回答的可以跳过，之后慢慢补充。',
      questions: [
        {
          id: 'q1', family: 'values', family_label: '你在意的事', kind: 'single',
          prompt: '在一段重要关系里，你最看重的是？',
          helper: '选一个此刻最贴近你的。',
          options: [
            { id: 'q1_growth', label: '一起慢慢变好', resolves: ['values.growth'] },
            { id: 'q1_connection', label: '和在意的人认真相处', resolves: ['values.connection'] },
            { id: 'q1_peace', label: '安稳、不被打扰的日常', resolves: ['values.peace'] },
            { id: 'q1_freedom', label: '自由地安排时间和空间', resolves: ['values.freedom'] }
          ]
        },
        {
          id: 'q2', family: 'style', family_label: '你相处的方式', kind: 'single',
          prompt: '如果和在乎的人有了分歧，你更常怎么做？',
          options: [
            { id: 'q2_direct', label: '先把感受说出来，哪怕有点乱', resolves: ['style.direct'] },
            { id: 'q2_gentle', label: '先缓一缓，等情绪落地再慢慢聊', resolves: ['style.gentle'] },
            { id: 'q2_common', label: '一起找一个两个人都舒服的办法', resolves: ['style.find_common'] },
            { id: 'q2_space', label: '先各自待一会儿，想明白再说', resolves: ['style.space'] }
          ]
        },
        {
          id: 'q3', family: 'values', family_label: '你在意的事', kind: 'single',
          prompt: '怎样的一天，会让你觉得“过得挺好”？',
          options: [
            { id: 'q3_growth', label: '做完了一件有意义的事', resolves: ['values.growth'] },
            { id: 'q3_conn', label: '和在意的人好好聊了聊', resolves: ['values.connection'] },
            { id: 'q3_curious', label: '学到或看到了新的东西', resolves: ['values.curiosity'] },
            { id: 'q3_peace', label: '安安静静地休息好了', resolves: ['values.peace'] }
          ]
        },
        {
          id: 'q4', family: 'interests', family_label: '让你眼睛一亮的事', kind: 'multi', max_select: 4,
          prompt: '最近让你眼睛一亮的事，比较接近哪些？',
          helper: '可以选几个（最多四个）。',
          options: [
            { id: 'q4_book', label: '一本书或一部电影', resolves: ['interests.reading_film'] },
            { id: 'q4_outdoor', label: '去户外走走', resolves: ['interests.outdoors'] },
            { id: 'q4_music', label: '音乐、现场或耳机里的歌', resolves: ['interests.music'] },
            { id: 'q4_cook', label: '做饭，或者认真吃一顿', resolves: ['interests.cooking'] },
            { id: 'q4_craft', label: '手作、画画或做点小东西', resolves: ['interests.craft'] },
            { id: 'q4_sport', label: '运动或跑步', resolves: ['interests.sports'] },
            { id: 'q4_write', label: '写点东西', resolves: ['interests.writing'] },
            { id: 'q4_tech', label: '科技、编程或新鲜工具', resolves: ['interests.tech'] }
          ]
        },
        {
          id: 'q5', family: 'interests', family_label: '让你眼睛一亮的事', kind: 'single',
          prompt: '周末如果完全属于你，你会想做什么？',
          options: [
            { id: 'q5_explore', label: '去没去过的地方看看', resolves: ['interests.explore'] },
            { id: 'q5_cozy', label: '窝在家里看点什么', resolves: ['interests.cozy'] },
            { id: 'q5_social', label: '约朋友吃饭聊天', resolves: ['interests.social'] },
            { id: 'q5_solitude', label: '一个人散步、放空', resolves: ['interests.solitude'] },
            { id: 'q5_make', label: '做点小东西', resolves: ['interests.make'] },
            { id: 'q5_rest', label: '睡到自然醒，好好休息', resolves: ['interests.rest'] }
          ]
        },
        {
          id: 'q6', family: 'traits', family_label: '你的思考方式', kind: 'single',
          prompt: '做决定的时候，你更常依靠什么？',
          options: [
            { id: 'q6_reason', label: '先理性地想一想', resolves: ['cognition.reason'] },
            { id: 'q6_intuit', label: '跟着直觉和感受', resolves: ['cognition.intuition'] },
            { id: 'q6_consult', label: '先问问身边的人', resolves: ['cognition.consult'] },
            { id: 'q6_try', label: '先做起来再说', resolves: ['cognition.try'] }
          ]
        },
        {
          id: 'q7', family: 'traits', family_label: '你的思考方式', kind: 'single',
          prompt: '遇到一个新鲜的想法，你更兴奋的是？',
          options: [
            { id: 'q7_depth', label: '把它想得更深一点', resolves: ['cognition.depth'] },
            { id: 'q7_action', label: '马上动手试一试', resolves: ['cognition.action'] },
            { id: 'q7_dialogue', label: '和不同的人聊一聊', resolves: ['cognition.dialogue'] },
            { id: 'q7_link', label: '看看它和别的东西有什么联系', resolves: ['cognition.link'] }
          ]
        },
        {
          id: 'q8', family: 'style', family_label: '你相处的方式', kind: 'single',
          prompt: '在一群人里，你通常是什么样子？',
          options: [
            { id: 'q8_observe', label: '先听，再慢慢加入', resolves: ['style.observe'] },
            { id: 'q8_warm', label: '很快就热络起来', resolves: ['style.warm'] },
            { id: 'q8_flow', label: '看当时的氛围', resolves: ['style.flow'] },
            { id: 'q8_one', label: '更愿意和一个熟人聊', resolves: ['style.one_on_one'] }
          ]
        },
        {
          id: 'q9', family: 'style', family_label: '你相处的方式', kind: 'single',
          prompt: '和刚认识的人聊天，你更喜欢？',
          options: [
            { id: 'q9_direct', label: '直接一点，想到什么说什么', resolves: ['style.direct'] },
            { id: 'q9_gentle', label: '委婉一点，多留些余地', resolves: ['style.gentle'] },
            { id: 'q9_common', label: '先找到共同的话题', resolves: ['style.find_common'] },
            { id: 'q9_listen', label: '让对方先说', resolves: ['style.listen_first'] }
          ]
        },
        {
          id: 'q10', family: 'pace', family_label: '聊天的节奏', kind: 'single',
          prompt: '你理想的聊天节奏是？',
          options: [
            { id: 'q10_steady', label: '不用秒回，但会认真回', resolves: ['pace.steady'] },
            { id: 'q10_spont', label: '想到就发', resolves: ['pace.spontaneous'] },
            { id: 'q10_sched', label: '约一段完整的时间好好聊', resolves: ['pace.scheduled'] },
            { id: 'q10_mood', label: '看心情和状态', resolves: ['pace.mood'] }
          ]
        },
        {
          id: 'q11', family: 'preference', family_label: '想认识怎样的人', kind: 'single',
          prompt: '你更想认识怎样的人？',
          helper: '这只是一个轻轻的参考，不会决定你会遇见谁。',
          options: [
            { id: 'q11_near', label: '相近的人——相似让我更安心', resolves: ['pref.near'] },
            { id: 'q11_comp', label: '互补的人——不同让我好奇', resolves: ['pref.complement'] },
            { id: 'q11_open', label: '都可以，看缘分', resolves: ['pref.open'] }
          ]
        }
      ]
    },

    /* ---------- users (display only; no other user's raw answers exist in the prototype) ---------- */
    users: {
      u_a: { id: 'u_a', display_name: '林夏', initial: '夏', tone: 'rose', is_demo: true, demo_key: 'A', login_hint: '新来的朋友 · 先回答几个问题' },
      u_b: { id: 'u_b', display_name: '周屿', initial: '屿', tone: 'sage', is_demo: true, demo_key: 'B', login_hint: '可以切换过来配合演示' },
      u_c: { id: 'u_c', display_name: '沈知夏', initial: '夏', tone: 'lilac', is_demo: false },
      u_d: { id: 'u_d', display_name: '陆澈', initial: '澈', tone: 'sand', is_demo: false },
      u_e: { id: 'u_e', display_name: '苏小满', initial: '满', tone: 'clay', is_demo: false },
      u_f: { id: 'u_f', display_name: '顾青柠', initial: '柠', tone: 'mist', is_demo: false },
      u_g: { id: 'u_g', display_name: '陈予安', initial: '安', tone: 'sage', is_demo: false },
      u_h: { id: 'u_h', display_name: '江晚', initial: '晚', tone: 'sand', is_demo: false },
      u_i: { id: 'u_i', display_name: '温以宁', initial: '宁', tone: 'lilac', is_demo: false },
      u_j: { id: 'u_j', display_name: '许青禾', initial: '禾', tone: 'mist', is_demo: false },
      u_k: { id: 'u_k', display_name: '白露', initial: '露', tone: 'sage', is_demo: false },
      u_l: { id: 'u_l', display_name: '闻川', initial: '川', tone: 'sand', is_demo: false }
    },

    /* ---------- seeded profiles (read-only summaries + sparse traits used by explainable reasons) ---------- */
    profiles: {
      u_a: null, /* filled by the question tree */
      u_b: {
        line: '周末喜欢往山里走，也爱在厨房里认真做一顿饭，聊天时更习惯先听一听。',
        tags: ['一起成长', '认真对待在意的人', '户外与山野', '做饭与食物', '先听再说'],
        traits: ['values.growth', 'values.connection', 'interests.outdoors', 'interests.cooking', 'style.observe', 'style.listen_first', 'pace.steady', 'cognition.intuition'],
        groups: {
          values: ['一起成长', '认真对待在意的人'],
          interests: ['户外与山野', '做饭与食物'],
          style: ['先听，再慢慢加入', '慢慢回，认真回']
        }
      },
      u_c: {
        line: '喜欢在书和电影里待久一点，夜里散步时想事情。',
        tags: ['阅读与电影', '被理解，也愿意理解', '安静的节奏', '一个人散步', '委婉温和'],
        traits: ['values.understanding', 'values.peace', 'interests.reading_film', 'interests.solitude', 'style.gentle', 'pace.steady', 'cognition.depth']
      },
      u_d: {
        line: '爱现场音乐和说走就走的周末，也愿意为一场展览坐很远的车。',
        tags: ['音乐与现场', '去没去过的地方', '自由呼吸的空间', '很快热络起来', '手作与画画'],
        traits: ['values.freedom', 'values.curiosity', 'interests.music', 'interests.explore', 'interests.craft', 'style.warm', 'pace.spontaneous', 'cognition.try']
      },
      u_e: {
        line: '在阳台种香草，喜欢手冲咖啡和长长的聊天。',
        tags: ['做饭与食物', '阳台香草', '手冲咖啡', '认真对待在意的人'],
        traits: ['values.connection', 'values.growth', 'interests.cooking', 'interests.craft', 'interests.reading_film', 'style.warm', 'pace.steady', 'cognition.dialogue']
      },
      u_f: {
        line: '写一点东西，喜欢旧电影和下雨天。',
        tags: ['写点东西', '旧电影', '自由呼吸的空间', '委婉温和'],
        traits: ['values.freedom', 'values.understanding', 'interests.reading_film', 'interests.writing', 'style.gentle', 'pace.mood', 'cognition.intuition']
      },
      u_g: {
        line: '清晨跑步，晚上读几页书，把日子过得有规律。',
        tags: ['运动与身体', '阅读与电影', '安稳的日常', '一起成长'],
        traits: ['values.growth', 'values.security', 'interests.sports', 'interests.reading_film', 'style.observe', 'pace.scheduled', 'cognition.reason']
      },
      u_h: {
        line: '收集城市的落日，喜欢给朋友做饭。',
        tags: ['做饭与食物', '手作与画画', '收集落日', '认真对待在意的人'],
        traits: ['values.connection', 'values.peace', 'interests.cooking', 'interests.craft', 'interests.solitude', 'style.warm', 'pace.spontaneous']
      },
      u_i: {
        line: '做陶，听歌，偶尔一个人旅行。',
        tags: ['手作与画画', '音乐与现场', '一个人散步', '自由呼吸的空间'],
        traits: ['values.freedom', 'values.curiosity', 'interests.craft', 'interests.music', 'interests.rest', 'style.gentle', 'pace.mood']
      },
      u_j: {
        line: '最近在写一些短短的句子，也在练习把日子过慢一点。',
        tags: ['写点东西', '阅读与电影', '安静的节奏', '慢慢回，认真回'],
        traits: ['values.peace', 'values.connection', 'interests.reading_film', 'interests.writing', 'style.one_on_one', 'pace.steady', 'cognition.depth']
      },
      u_k: {
        line: '喜欢背着相机爬山，也爱煮一壶茶等朋友来。',
        tags: ['户外与山野', '做饭与食物', '安静的节奏', '先听再说'],
        traits: ['values.curiosity', 'values.peace', 'interests.outdoors', 'interests.craft', 'interests.cooking', 'style.observe', 'pace.steady']
      },
      u_l: {
        line: '白天写代码，晚上弹吉他，想到什么就立刻去试。',
        tags: ['科技与新奇', '音乐与现场', '想到就发', '直接一点'],
        traits: ['values.freedom', 'values.growth', 'interests.tech', 'interests.music', 'cognition.depth', 'cognition.action', 'style.direct', 'pace.spontaneous']
      }
    },

    /* Curated mock recommendation pools (the real ranking is server-side; the front end only consumes order). */
    seedRecs: {
      u_a: ['u_b', 'u_d', 'u_k', 'u_l'],
      u_b: ['u_a', 'u_c', 'u_e', 'u_j']
    },

    /* Relationship expectations. Only friend_only / romance_only are hard conditions (API enum names). */
    expectationsByUser: {
      u_a: 'open', u_b: 'open', u_c: 'open', u_d: 'open', u_e: 'open', u_f: 'open',
      u_g: 'open', u_h: 'open', u_i: 'open', u_j: 'open', u_k: 'friend_only', u_l: 'romance_only'
    },

    /* Internal phrase map used to build the read-only profile summary tags. Never shows raw answers. */
    phraseByKey: {
      'values.growth': '一起成长',
      'values.connection': '认真对待在意的人',
      'values.peace': '安静的节奏',
      'values.freedom': '自由呼吸的空间',
      'values.understanding': '被理解，也愿意理解',
      'values.curiosity': '对新事物的好奇',
      'values.security': '安稳的日常',
      'interests.reading_film': '阅读与电影',
      'interests.outdoors': '户外与山野',
      'interests.music': '音乐与现场',
      'interests.cooking': '做饭与食物',
      'interests.craft': '手作与画画',
      'interests.sports': '运动与身体',
      'interests.writing': '写点东西',
      'interests.tech': '科技与新奇',
      'interests.explore': '去没去过的地方',
      'interests.cozy': '窝在家里',
      'interests.social': '和朋友吃饭',
      'interests.solitude': '一个人散步',
      'interests.make': '做点小东西',
      'interests.rest': '好好休息',
      'style.observe': '先听，再慢慢加入',
      'style.warm': '很快热络起来',
      'style.flow': '跟着氛围走',
      'style.one_on_one': '更愿意和熟人深聊',
      'style.direct': '直接一点',
      'style.gentle': '委婉一点，多留些余地',
      'style.find_common': '先找到共同话题',
      'style.listen_first': '让对方先说',
      'style.space': '先自己待一会儿',
      'pace.steady': '慢慢回，认真回',
      'pace.spontaneous': '想到就发',
      'pace.scheduled': '约一段完整的时间好好聊',
      'pace.mood': '看心情和状态'
    },

    /* ---------- explainable reason templates (no numbers, no answers, no sensitive dimensions) ---------- */
    reasonTemplates: {
      common: {
        'values.growth': '你们都愿意把时间花在让自己慢慢变好的事情上。',
        'values.connection': '都把「和在意的人好好相处」放得很重。',
        'values.peace': '都希望日子里有自己的节奏，不被催着走。',
        'values.freedom': '都很珍惜能自由呼吸的空间。',
        'values.understanding': '都希望被理解，也愿意去理解别人。',
        'values.curiosity': '对新鲜的事物都有一点按捺不住的好奇。',
        'values.security': '都看重安稳、可预期的日常。',
        'interests.reading_film': '都喜欢在一本书或一部电影里待久一点。',
        'interests.outdoors': '都喜欢往户外走一走，也许可以交换一条喜欢的路线。',
        'interests.music': '都会被音乐打动，也许可以交换最近单曲循环的歌。',
        'interests.cooking': '都愿意在厨房里花点时间，好好吃一顿饭。',
        'interests.craft': '都喜欢动手做点东西，享受一点点完成的过程。',
        'interests.sports': '都喜欢用运动照顾自己的身体和心情。',
        'interests.writing': '都有写点东西的习惯，把心里的想法落下来。',
        'interests.tech': '都对科技和新鲜的工具保持着兴趣。',
        'interests.explore': '都愿意去没去过的地方看看。',
        'interests.cozy': '都享受窝在家里、把时间过慢一点的感觉。',
        'interests.social': '都喜欢约上朋友，坐下来好好吃顿饭、聊聊天。',
        'interests.solitude': '都享受一个人散步、把思绪放空的时刻。',
        'interests.make': '都喜欢动手做点小东西。',
        'interests.rest': '都懂得好好休息，也愿意把周末留一点给自己。',
        'cognition.reason': '做决定时，你们都习惯先认真地想一想。',
        'cognition.intuition': '做决定时，你们都会听一听自己的直觉。',
        'cognition.consult': '拿不准的时候，你们都愿意问问身边信任的人。',
        'cognition.try': '面对想做的事，你们都更愿意先做起来再说。',
        'cognition.depth': '遇到新想法，你们都愿意先把它想深一点。',
        'cognition.action': '有新想法时，你们都更想先动手试试。',
        'cognition.dialogue': '遇到有意思的事，你们都爱和不同的人聊一聊。',
        'cognition.link': '你们都习惯把新东西和已有的经验联系起来。',
        'style.observe': '刚认识时，你们都更习惯先听一听，再慢慢加入。',
        'style.warm': '在一群人里，你们都愿意先热络起来。',
        'style.flow': '在人群里，你们都更愿意跟着当时的氛围走。',
        'style.one_on_one': '比起热闹，你们都更享受和一个熟的人好好聊。',
        'style.direct': '说话时，你们都更习惯直接一点，想到什么说什么。',
        'style.gentle': '说话时，你们都习惯给彼此留一点余地。',
        'style.find_common': '和新朋友聊天时，你们都愿意先找到共同的话题。',
        'style.listen_first': '聊天时，你们都愿意先听对方说完，再表达自己。',
        'style.space': '需要空间的时候，你们都习惯先照顾好自己再回来。',
        'pace.steady': '都习惯不紧不慢地回消息，但会认真回。',
        'pace.spontaneous': '想到什么就发什么，是你们都舒服的聊天方式。',
        'pace.scheduled': '都更喜欢约一段完整的时间，好好聊一聊。',
        'pace.mood': '聊天的节奏，你们都更看当时的心情和状态。'
      },
      complement: [
        { keysA: ['interests.outdoors', 'interests.explore'], keysB: ['interests.cozy', 'interests.solitude', 'interests.rest', 'interests.craft'], text: '一个更愿意往户外走、去没去过的地方，一个更享受窝在自己的小世界里。这样的不同，也许会互相带来新的体验。' },
        { keysA: ['style.direct'], keysB: ['style.gentle', 'style.listen_first', 'style.observe'], text: '一个说话更直接一些，一个更习惯先听一听、留一点余地。表达方式不同，也许会带来新的视角。' },
        { keysA: ['pace.spontaneous', 'pace.mood'], keysB: ['pace.steady', 'pace.scheduled'], text: '一个想到什么就发什么，一个更喜欢慢慢地、认真地回。快慢不同，也许刚好能互相补上。' },
        { keysA: ['style.warm', 'interests.social'], keysB: ['style.one_on_one', 'interests.solitude', 'interests.cozy'], text: '一个更容易在人群里热络起来，一个更享受安安静静的相处。也许能带对方去看看不一样的风景。' }
      ],
      labels: { common: '可能的共同点', complement: '可能的互补点' },
      fallback: {
        noTraits: '现在了解得还不多。先聊一聊，也许会发现一些共同点。',
        noCommonOrComplement: '从现在的了解里，还没找到特别明显的共同点。聊起来的感觉，比标签更能说明问题。',
        complementNote: '互补是不是真的成立，还要看聊起来的感觉。'
      }
    },

    /* 2–3 template topics per peer; safe, non-sensitive, no profile details or answer quotes. */
    topics: {
      u_a: ['你最近一次认真做饭是什么时候？', '你平时喜欢读什么样的书？', '周末你更想出门，还是窝在家里？'],
      u_b: ['你最近一次出门走走，是去了哪里？', '有没有一家你会想带朋友去的小店或者咖啡馆？', '最近在看的书或电影，有什么想推荐的吗？'],
      u_c: ['最近在读什么？', '你更喜欢白天散步，还是夜里散步？', '有没有一部你会反复看的电影？'],
      u_d: ['你最近有去听现场或者看展吗？', '如果周末说走就走，你会想去哪里？', '最近有没有单曲循环的歌？'],
      u_e: ['最近阳台上的香草长得怎么样？', '你最近有喝到好喝的手冲吗？', '周末有什么让你期待的小事？'],
      u_f: ['你最近写了什么，或者想写什么？', '下雨天你一般会做点什么？', '有没有一部旧电影，是你想推荐给别人的？'],
      u_g: ['你跑步的时候会听什么？', '早上还是晚上运动，让你更舒服？', '最近有没有读到自己喜欢的一段话？'],
      u_h: ['你最近做过什么让自己开心的饭？', '你手机里最近一张落日照片，是在哪里拍的？', '如果朋友来家里，你会准备什么？'],
      u_i: ['做陶的时候，你一般会想些什么？', '你最近单曲循环的歌是哪首？', '一个人旅行的时候，你喜欢去哪里？'],
      u_j: ['你最近在写什么？', '你一般喜欢在什么时间读书？', '有没有一段文字，最近一直留在你心里？'],
      u_k: ['你拍照的时候，更喜欢拍风景，还是拍人？', '你最近一次爬山是去哪里？', '你平时喜欢喝什么茶或者咖啡？'],
      u_l: ['你最近在折腾什么好玩的小东西吗？', '你一般什么时候弹吉他？', '最近有没有看到什么让你眼前一亮的新东西？']
    },
    fallbackTopics: ['你最近过得怎么样？', '最近有什么让你开心的小事吗？', '你周末一般都怎么过？'],

    /* ---------- seed conversations ---------- */
    seed: {
      /* baseline run shown in admin before the first manual settlement (illustrative, from seed history) */
      baseline: {
        day: -1,
        time: '04:00',
        note: '种子基线：来自 6月7日 04:00 的自动结算。之后林夏在 09:12 撤回了与温以宁 的匹配同意。',
        items: [
          { conv_id: 'conv_u_a_u_e', code: 'processed', lines: ['双方已同意：窗口内历史信号已处理（种子基线）；好友关系不改变匹配同意，好友会话仍按有效同意参与抽取/结算，卡片置顶、不淡化。'] },
          { conv_id: 'conv_u_a_u_c', code: 'processed', lines: ['双方已同意：窗口内历史信号已处理（种子基线）。'] },
          { conv_id: 'conv_u_a_u_f', code: 'skipped_not_effective', lines: ['仅一方同意（林夏 已同意 / 顾青柠 未同意）：不抽取，不进入匹配。'] },
          { conv_id: 'conv_u_a_u_j', code: 'processed', lines: ['双方已同意：窗口内历史信号已处理（种子基线）。'] },
          { conv_id: 'conv_u_a_u_i', code: 'processed', lines: ['双方已同意：窗口内历史信号已处理（种子基线）；随后 6月7日 09:12 林夏 撤回同意，动态冻结在此值。'] },
          { conv_id: 'conv_u_a_u_h', code: 'skipped_not_effective', lines: ['未双方同意；这段对话被林夏隐藏，不参与排序。'] },
          { conv_id: 'conv_u_a_u_g', code: 'skipped_not_effective', lines: ['未双方同意；这段对话被林夏结束，不参与排序。'] }
        ]
      },

      conversations: [
        /* --- 沈知夏：双方同意、互动稳定，有一批 6月7日 的消息等待本次结算处理 --- */
        {
          id: 'conv_u_a_u_c',
          users: ['u_a', 'u_c'],
          created_day: -8,
          consent: {
            u_a: { status: 'granted', day: -8, time: '20:10' },
            u_c: { status: 'granted', day: -8, time: '20:26' }
          },
          friend: { status: 'none', requester: null, day: null, time: null },
          visibility: { u_a: 'active', u_c: 'active' },
          initial_mode: 'settle',
          settle_day: -1,
          daily: {
            '-8': { a: 1, b: 1, l: 0.50 },
            '-7': { a: 1, b: 1, l: 0.50 },
            '-6': { a: 2, b: 2, l: 0.66 },
            '-5': { a: 2, b: 2, l: 0.66 },
            '-4': { a: 2, b: 2, l: 0.66 },
            '-3': { a: 2, b: 2, l: 0.66 },
            '-2': { a: 2, b: 2, l: 0.66 }
          },
          timeline: [
            { kind: 'system', day: -8, time: '20:26', text: '双方都已同意，这段对话会用于匹配。' },
            { kind: 'message', sender: 'u_a', day: -5, time: '21:10', text: '你上次说的那本书，我找到了。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_c', day: -5, time: '21:18', text: '真的呀，读到喜欢的那一段可以发给我。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_c', day: -3, time: '20:40', text: '今天下班绕路去散步，看到一棵开得很好的树。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_a', day: -2, time: '19:30', text: '听起来好安静。我最近也开始喜欢傍晚走一走。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_a', day: -1, time: '20:05', text: '晚上好呀。今天过得怎么样？', eligible: true, processed: false },
            { kind: 'message', sender: 'u_a', day: -1, time: '20:07', text: '我刚刚把晚饭做好了，番茄牛腩。', eligible: true, processed: false },
            { kind: 'message', sender: 'u_a', day: -1, time: '20:10', text: '你那边下雨了吗？', eligible: true, processed: false },
            { kind: 'message', sender: 'u_c', day: -1, time: '20:22', text: '刚看完一章书，抬头发现天都黑了。', eligible: true, processed: false },
            { kind: 'message', sender: 'u_c', day: -1, time: '20:24', text: '番茄牛腩听起来很棒，下次教教我。', eligible: true, processed: false },
            { kind: 'message', sender: 'u_c', day: -1, time: '20:26', text: '这边没下雨，风很凉快。', eligible: true, processed: false }
          ]
        },

        /* --- 苏小满：好友，置顶、不淡化；匹配同意与好友是两套独立状态 --- */
        {
          id: 'conv_u_a_u_e',
          users: ['u_a', 'u_e'],
          created_day: -8,
          consent: {
            u_a: { status: 'granted', day: -8, time: '20:00' },
            u_e: { status: 'granted', day: -8, time: '20:05' }
          },
          friend: { status: 'friends', requester: 'u_e', day: -6, time: '18:00' },
          visibility: { u_a: 'active', u_e: 'active' },
          initial_mode: 'friend',
          daily: {
            '-8': { a: 2, b: 1, l: 0.50 },
            '-7': { a: 1, b: 1, l: 0.50 }
          },
          timeline: [
            { kind: 'system', day: -8, time: '20:05', text: '双方都已同意，这段对话会用于匹配。' },
            { kind: 'message', sender: 'u_a', day: -8, time: '20:30', text: '阳台上的香草最近还好吗？', eligible: true, processed: true },
            { kind: 'message', sender: 'u_e', day: -8, time: '20:33', text: '疯长，已经开始送人了哈哈。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_e', day: -7, time: '19:40', text: '你周末有空吗？来拿一点香草吧。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_a', day: -7, time: '19:45', text: '好呀，我带点自己烤的面包。', eligible: true, processed: true },
            { kind: 'system', day: -6, time: '18:00', text: '你们成为了好友。这段对话会一直保留，不再被淡化。' },
            { kind: 'message', sender: 'u_a', day: -2, time: '12:10', text: '面包烤好了，是咸口的。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_e', day: -2, time: '12:16', text: '那我准备手冲等你。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_e', day: -1, time: '18:20', text: '周末见呀，给你留了一小盆薄荷。', eligible: true, processed: false },
            { kind: 'message', sender: 'u_a', day: -1, time: '18:25', text: '好期待，谢谢小满。', eligible: true, processed: false }
          ]
        },

        /* --- 顾青柠：只有林夏同意（单方同意）→ 不抽取、不进入匹配 --- */
        {
          id: 'conv_u_a_u_f',
          users: ['u_a', 'u_f'],
          created_day: -2,
          consent: {
            u_a: { status: 'granted', day: -2, time: '20:30' },
            u_f: { status: 'none', day: null, time: null }
          },
          friend: { status: 'none', requester: null, day: null, time: null },
          visibility: { u_a: 'active', u_f: 'active' },
          initial_mode: 'initial',
          daily: {},
          timeline: [
            { kind: 'system', day: -2, time: '20:30', text: '林夏 同意了这段对话用于匹配；等对方也同意后，才会进入匹配。' },
            { kind: 'message', sender: 'u_a', day: -2, time: '20:34', text: '嗨，看到你也喜欢写东西，想来打个招呼。' },
            { kind: 'message', sender: 'u_a', day: -2, time: '20:36', text: '你平时会写些什么呀？' },
            { kind: 'message', sender: 'u_a', day: -1, time: '16:50', text: '今天路过一家旧书店，突然想起你。' }
          ]
        },

        /* --- 温以宁：林夏已撤回 → 停止更新、动态冻结；已有派生保留；普通聊天照常 --- */
        {
          id: 'conv_u_a_u_i',
          users: ['u_a', 'u_i'],
          created_day: -8,
          consent: {
            u_a: { status: 'revoked', day: -1, time: '09:12', seq: 5 },
            u_i: { status: 'granted', day: -8, time: '20:03' }
          },
          friend: { status: 'none', requester: null, day: null, time: null },
          visibility: { u_a: 'active', u_i: 'active' },
          initial_mode: 'settle',
          settle_day: -1,
          daily: {
            '-8': { a: 1, b: 1, l: 0.40 },
            '-7': { a: 1, b: 0, l: 0.30 }
          },
          timeline: [
            { kind: 'system', day: -8, time: '20:03', text: '双方都已同意，这段对话会用于匹配。' },
            { kind: 'message', sender: 'u_a', day: -8, time: '20:20', text: '你做的陶器是什么样的？好想看看。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_i', day: -8, time: '20:26', text: '是一些歪歪的小杯子，拿在手里刚刚好。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_a', day: -7, time: '21:02', text: '听起来很可爱。你最近还在听歌吗？', eligible: true, processed: true },
            { kind: 'system', day: -1, time: '09:12', text: '林夏 撤回了同意用于匹配。这段对话的动态停在撤回前，已有画像证据保留。' },
            { kind: 'message', sender: 'u_a', day: -1, time: '10:40', text: '上次说的那首歌，我找到了。' }
          ]
        },

        /* --- 许青禾：双方同意但安静了一阵的会话；可以重新互动、下一次结算恢复 --- */
        {
          id: 'conv_u_a_u_j',
          users: ['u_a', 'u_j'],
          created_day: -8,
          consent: {
            u_a: { status: 'granted', day: -8, time: '20:10' },
            u_j: { status: 'granted', day: -8, time: '20:15' }
          },
          friend: { status: 'none', requester: null, day: null, time: null },
          visibility: { u_a: 'active', u_j: 'active' },
          initial_mode: 'settle',
          settle_day: -1,
          daily: {
            '-8': { a: 2, b: 2, l: 0.55 },
            '-7': { a: 1, b: 1, l: 0.50 }
          },
          timeline: [
            { kind: 'system', day: -8, time: '20:15', text: '双方都已同意，这段对话会用于匹配。' },
            { kind: 'message', sender: 'u_j', day: -8, time: '20:40', text: '你好呀，看到你也喜欢读书。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_a', day: -8, time: '20:44', text: '是呀，最近在读一本讲散步的书。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_j', day: -8, time: '20:50', text: '听起来很舒服。我平时也喜欢傍晚去走走。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_a', day: -7, time: '21:10', text: '同好。有机会交换一下书单。', eligible: true, processed: true },
            { kind: 'message', sender: 'u_j', day: -7, time: '21:20', text: '好呀，我整理一下。', eligible: true, processed: true }
          ]
        },

        /* --- 江晚：被林夏隐藏 → 只在历史恢复里出现 --- */
        {
          id: 'conv_u_a_u_h',
          users: ['u_a', 'u_h'],
          created_day: -7,
          consent: {
            u_a: { status: 'none', day: null, time: null },
            u_h: { status: 'none', day: null, time: null }
          },
          friend: { status: 'none', requester: null, day: null, time: null },
          visibility: { u_a: 'hidden', u_h: 'active' },
          visibility_meta: { u_a: { day: -4, time: '22:10', reason: 'hidden' } },
          initial_mode: 'initial',
          daily: {},
          timeline: [
            { kind: 'message', sender: 'u_a', day: -6, time: '20:10', text: '我也收集过一阵落日照片。' },
            { kind: 'message', sender: 'u_h', day: -6, time: '20:14', text: '那一定要交换一下！' },
            { kind: 'message', sender: 'u_a', day: -5, time: '18:50', text: '今天的晚霞很好看。' },
            { kind: 'message', sender: 'u_h', day: -5, time: '18:58', text: '我也看到了，像橘子汽水。' }
          ]
        },

        /* --- 陈予安：被林夏结束 → 只在历史恢复里出现 --- */
        {
          id: 'conv_u_a_u_g',
          users: ['u_a', 'u_g'],
          created_day: -7,
          consent: {
            u_a: { status: 'none', day: null, time: null },
            u_g: { status: 'none', day: null, time: null }
          },
          friend: { status: 'none', requester: null, day: null, time: null },
          visibility: { u_a: 'ended', u_g: 'active' },
          visibility_meta: { u_a: { day: -3, time: '21:00', reason: 'ended' } },
          initial_mode: 'initial',
          daily: {},
          timeline: [
            { kind: 'message', sender: 'u_g', day: -7, time: '07:30', text: '早上跑完步，整个人都清醒了。' },
            { kind: 'message', sender: 'u_a', day: -7, time: '07:40', text: '好厉害，我最多散步。' },
            { kind: 'message', sender: 'u_g', day: -6, time: '08:10', text: '散步也很好呀，慢慢走能看到很多。' }
          ]
        }
      ]
    }
  };

  window.PILOVE_MOCK = MOCK;
})();
