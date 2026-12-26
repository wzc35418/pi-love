"""固定问题树（首轮静态）与题目 -> 维度特征映射（参考实现）。

对应 algorithm-spec.md 第 4 节，计划书 6.3 / 6.13。

- 首轮共 11 题（计划书建议 8～12 题），覆盖起始四个角度：
  价值观 / 理念 3 题、性格 / 认知 2 题、兴趣 / 喜好 3 题、互动风格 3 题。
- 以 Likert 1–7 / 滑杆 0–1 / 多选为主，1 道开放题（不计分，供后续标签候选，MVP 不用）。
- 题目允许跳过：缺失或 None 视为跳过 -> 对应维度「未知」（不是 0 分）。
- 作答不可编辑（由 API / 数据层保证；本模块只做一次性计分）。
- 不把任何题做成「你是哪种人」的类型判定。
- 置信度是**建议初始值**：自述 Likert（1–7）约 0.60，权衡滑杆拆两维 0.58，
  性格参考特征 0.50～0.52（低权重），多选选中 0.70 / 未选 0.45（未选只是弱证据），
  Q07 复选再加一条 0.65 的观测。
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG, QUESTIONNAIRE_VERSION
from .dimensions import REGISTRY, DimensionDef, clamp
from .profile import DimensionObservation, ProfileEntry, ProfileState, noisy_or


class AnswerValidationError(ValueError):
    """答案不合法（上层可记录为 error 并跳过该题）。"""


@dataclass(frozen=True)
class Option:
    id: str
    label: str


@dataclass(frozen=True)
class Question:
    id: str
    angle: str                 # values | traits | interests | style
    kind: str                  # likert | slider | multi_select | multi_select_selected_only | open_text
    prompt: str
    scoring: Mapping[str, Any] = field(default_factory=dict)
    options: Tuple[Option, ...] = ()
    low_label: str = ""
    high_label: str = ""
    scorable: bool = True
    version: str = QUESTIONNAIRE_VERSION


INTEREST_OPTIONS: Tuple[Option, ...] = (
    Option("interests.outdoors", "户外"),
    Option("interests.sports", "运动"),
    Option("interests.reading", "阅读"),
    Option("interests.writing", "写作"),
    Option("interests.music", "音乐"),
    Option("interests.art", "艺术"),
    Option("interests.tech", "科技"),
    Option("interests.coding", "编程"),
    Option("interests.gaming", "游戏"),
    Option("interests.cooking", "烹饪"),
    Option("interests.travel", "旅行"),
    Option("interests.pets", "宠物"),
    Option("interests.film", "影视"),
    Option("interests.learning", "学习"),
)

RECENT_INTEREST_OPTIONS: Tuple[Option, ...] = tuple(
    opt for opt in INTEREST_OPTIONS
    if opt.id in {
        "interests.reading",
        "interests.coding",
        "interests.sports",
        "interests.music",
        "interests.film",
        "interests.learning",
        "interests.travel",
        "interests.cooking",
    }
)

QUESTIONNAIRE: Tuple[Question, ...] = (
    Question(
        id="Q01",
        angle="values",
        kind="likert",
        prompt="家庭与亲密关系在你心里的优先级如何？",
        scoring={"type": "likert7", "dim": "values.family", "confidence": 0.60},
        low_label="不是优先项",
        high_label="非常重要",
    ),
    Question(
        id="Q02",
        angle="values",
        kind="likert",
        prompt="个人成长与自我实现对你有多重要？",
        scoring={"type": "likert7", "dim": "values.growth", "confidence": 0.60},
        low_label="不太在意",
        high_label="非常重要",
    ),
    Question(
        id="Q03",
        angle="values",
        kind="slider",
        prompt="在人生选择上，你更看重哪一边？",
        scoring={
            "type": "slider",
            "dim_high": "values.freedom",
            "dim_low": "values.security",
            "confidence": 0.58,
        },
        low_label="安全与稳定",
        high_label="自由与独立",
    ),
    Question(
        id="Q04",
        angle="traits",
        kind="slider",
        prompt="接触新事物时，你更接近哪一种？",
        scoring={
            "type": "slider",
            "dim_high": "traits.ne",
            "dim_low": "traits.si",
            "confidence": 0.50,
        },
        low_label="先沿用已经验证过的经验",
        high_label="先发散、联想多种可能",
        # 仅作参考特征，不做类型判定
    ),
    Question(
        id="Q05",
        angle="traits",
        kind="slider",
        prompt="做决定时，你通常先依靠什么？",
        scoring={"type": "slider", "dim_high": "traits.rationality", "confidence": 0.52},
        low_label="感受与在意的人",
        high_label="逻辑、利弊与原则",
    ),
    Question(
        id="Q06",
        angle="interests",
        kind="multi_select",
        prompt="平时你真正喜欢做的事有哪些？（选 3～6 项；也可以跳过）",
        scoring={
            "type": "multi_select",
            "confidence_selected": 0.70,
            "confidence_unselected": 0.45,
            "value_selected": 1.0,
            "value_unselected": 0.0,
            "min_select": 1,
            "max_select": 6,
        },
        options=INTEREST_OPTIONS,
    ),
    Question(
        id="Q07",
        angle="interests",
        kind="multi_select_selected_only",
        prompt="最近三个月里，你主动投入过哪些领域？（最多 3 项）",
        scoring={
            "type": "multi_select_selected_only",
            "confidence": 0.65,
            "min_select": 1,
            "max_select": 3,
        },
        options=RECENT_INTEREST_OPTIONS,
    ),
    Question(
        id="Q08",
        angle="style",
        kind="likert",
        prompt="沟通时，我通常更倾向于把想法直接说出来，而不是委婉表达。",
        scoring={"type": "likert7", "dim": "style.communication", "confidence": 0.62},
        low_label="完全不像我",
        high_label="非常像我",
    ),
    Question(
        id="Q09",
        angle="style",
        kind="slider",
        prompt="安排周末或出行时，你更接近哪一种？",
        scoring={"type": "slider", "dim_high": "style.planning", "confidence": 0.62},
        low_label="随性即兴",
        high_label="提前计划",
    ),
    Question(
        id="Q10",
        angle="style",
        kind="slider",
        prompt="忙碌之后，你更想怎么恢复能量？",
        scoring={"type": "slider", "dim_high": "style.solitude", "confidence": 0.60},
        low_label="独处恢复",
        high_label="与人相处恢复",
    ),
    Question(
        id="Q11",
        angle="interests",
        kind="open_text",
        prompt="最近让你投入的一件事，或你喜欢的一样东西？（可选，不计分）",
        scoring={"type": "open_text"},
        scorable=False,
    ),
)

QUESTIONS_BY_ID: Dict[str, Question] = {q.id: q for q in QUESTIONNAIRE}


def get_question(question_id: str) -> Question:
    try:
        return QUESTIONS_BY_ID[question_id]
    except KeyError as exc:
        raise KeyError("unknown question id: %r" % (question_id,)) from exc


def onboarding_dimension_keys(registry: Optional[Mapping[str, DimensionDef]] = None) -> Tuple[str, ...]:
    """首轮问卷覆盖的维度 key（用于 coverage 分母），按注册表顺序返回。"""
    reg = REGISTRY if registry is None else registry
    covered: List[str] = []
    for q in QUESTIONNAIRE:
        if not q.scorable:
            continue
        if q.options:
            for opt in q.options:
                if opt.id not in covered:
                    covered.append(opt.id)
        else:
            scoring = q.scoring
            for k in ("dim", "dim_high", "dim_low"):
                key = scoring.get(k)
                if key and key not in covered:
                    covered.append(key)
    ordered = [key for key in reg.keys() if key in covered]
    return tuple(ordered)


# ---------------------------------------------------------------------------
# 计分
# ---------------------------------------------------------------------------
def _require_choice_ids(question: Question, raw: Any) -> List[str]:
    if not isinstance(raw, (list, tuple)):
        raise AnswerValidationError("%s expects a list of option ids" % question.id)
    if any(not isinstance(x, str) for x in raw):
        raise AnswerValidationError("%s option ids must be strings" % question.id)
    valid_ids = {opt.id for opt in question.options}
    unknown = [x for x in raw if x not in valid_ids]
    if unknown:
        raise AnswerValidationError("%s unknown options: %r" % (question.id, unknown))
    if len(set(raw)) != len(raw):
        raise AnswerValidationError("%s duplicate options" % question.id)
    return list(raw)


def _obs(
    user_id: str,
    dim_key: str,
    value: float,
    confidence: float,
    day: Optional[date],
    registry: Mapping[str, DimensionDef],
) -> DimensionObservation:
    dim = registry[dim_key]
    return DimensionObservation(
        user_id=user_id,
        dimension_key=dim_key,
        value=clamp(value, 0.0, 1.0),
        confidence=clamp(confidence, 0.0, 1.0),
        day=day,
        source="questionnaire",
        conversation_id=None,
        evidence_message_ids=(),
        kind=dim.kind,
    )


def score_answer(
    question: Question,
    raw: Any,
    *,
    user_id: str,
    day: Optional[date] = None,
    registry: Optional[Mapping[str, DimensionDef]] = None,
) -> List[DimensionObservation]:
    """把单题答案映射为维度观测（纯函数、确定性）。

    - raw 为 None -> 跳过，返回 []。
    - 非法答案抛 AnswerValidationError（上层记录 error，不写入画像）。
    - 开放题返回 []（不计分，不进入画像；原文由问卷模块保存，不进算法层）。
    """
    reg = REGISTRY if registry is None else registry
    if raw is None:
        return []
    scoring = question.scoring
    stype = scoring.get("type")

    if stype == "likert7":
        if not (isinstance(raw, int) and not isinstance(raw, bool)) or not (1 <= raw <= 7):
            raise AnswerValidationError("%s expects Likert 1..7" % question.id)
        dim_key = scoring["dim"]
        value = (raw - 1) / 6.0
        return [_obs(user_id, dim_key, value, scoring["confidence"], day, reg)]

    if stype == "slider":
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise AnswerValidationError("%s expects number in [0,1]" % question.id)
        x = float(raw)
        if not (0.0 <= x <= 1.0):
            raise AnswerValidationError("%s slider out of [0,1]" % question.id)
        conf = scoring["confidence"]
        result = [_obs(user_id, scoring["dim_high"], x, conf, day, reg)]
        dim_low = scoring.get("dim_low")
        if dim_low:
            result.append(_obs(user_id, dim_low, 1.0 - x, conf, day, reg))
        return result

    if stype == "multi_select":
        selected = _require_choice_ids(question, raw)
        min_sel = int(scoring.get("min_select", 1))
        max_sel = int(scoring.get("max_select", len(question.options)))
        if not (min_sel <= len(selected) <= max_sel):
            raise AnswerValidationError(
                "%s expects %d..%d selections, got %d" % (question.id, min_sel, max_sel, len(selected))
            )
        c_sel = scoring["confidence_selected"]
        c_unsel = scoring["confidence_unselected"]
        v_sel = scoring["value_selected"]
        v_unsel = scoring["value_unselected"]
        obs = []
        for opt in question.options:
            if opt.id in selected:
                obs.append(_obs(user_id, opt.id, v_sel, c_sel, day, reg))
            else:
                obs.append(_obs(user_id, opt.id, v_unsel, c_unsel, day, reg))
        return obs

    if stype == "multi_select_selected_only":
        selected = _require_choice_ids(question, raw)
        min_sel = int(scoring.get("min_select", 1))
        max_sel = int(scoring.get("max_select", len(question.options)))
        if not (min_sel <= len(selected) <= max_sel):
            raise AnswerValidationError(
                "%s expects %d..%d selections, got %d" % (question.id, min_sel, max_sel, len(selected))
            )
        conf = scoring["confidence"]
        return [
            _obs(user_id, opt.id, 1.0, conf, day, reg)
            for opt in question.options
            if opt.id in selected
        ]

    if stype == "open_text":
        if not isinstance(raw, str):
            raise AnswerValidationError("%s expects a string" % question.id)
        if len(raw) > 2000:
            raise AnswerValidationError("%s answer too long" % question.id)
        return []

    raise AnswerValidationError("unsupported scoring type: %r" % (stype,))


# ---------------------------------------------------------------------------
# 初始画像
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class InitReport:
    answered: Tuple[str, ...]
    skipped: Tuple[str, ...]
    errors: Tuple[Tuple[str, str], ...]
    observation_count: int


def build_initial_profile(
    user_id: str,
    answers: Mapping[str, Any],
    *,
    day: Optional[date] = None,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Tuple[ProfileState, InitReport]:
    """由首轮问卷答案建立初始长期画像。

    - 缺失 / None 的题 -> 跳过，对应维度保持「未知」；
    - 非法答案 -> 记 error 并跳过该题（不崩溃）；
    - 同一维度多来源（如 Q06 + Q07）按置信度加权合并，置信度 noisy-or（上限 0.95）；
    - 开放题不计分。
    """
    reg = REGISTRY if registry is None else registry
    answered: List[str] = []
    skipped: List[str] = []
    errors: List[Tuple[str, str]] = []
    observations: List[DimensionObservation] = []

    for question in QUESTIONNAIRE:
        if question.id not in answers or answers[question.id] is None:
            skipped.append(question.id)
            continue
        raw = answers[question.id]
        try:
            obs = score_answer(question, raw, user_id=user_id, day=day, registry=reg)
        except AnswerValidationError as exc:
            errors.append((question.id, str(exc)))
            continue
        answered.append(question.id)
        observations.extend(obs)

    grouped: Dict[str, List[DimensionObservation]] = {}
    for obs in observations:
        grouped.setdefault(obs.dimension_key, []).append(obs)

    state = ProfileState(user_id=user_id)
    for dim_key, obs_list in grouped.items():
        dim = reg[dim_key]
        total_w = sum(o.confidence for o in obs_list)
        if total_w <= 0:
            continue
        value = sum(o.confidence * o.value for o in obs_list) / total_w
        confidence = noisy_or([o.confidence for o in obs_list], cap=cfg.questionnaire_conf_cap)
        state.entries[dim_key] = ProfileEntry(
            value=clamp(value, 0.0, 1.0),
            confidence=clamp(confidence),
            n_obs=len(obs_list),
            days={day} if day is not None else set(),
            updated_day=day,
            half_life_days=dim.half_life_days,
        )
    return state, InitReport(
        answered=tuple(answered),
        skipped=tuple(skipped),
        errors=tuple(errors),
        observation_count=len(observations),
    )


__all__ = [
    "AnswerValidationError",
    "INTEREST_OPTIONS",
    "InitReport",
    "Option",
    "QUESTIONNAIRE",
    "QUESTIONS_BY_ID",
    "Question",
    "build_initial_profile",
    "get_question",
    "onboarding_dimension_keys",
    "score_answer",
]
