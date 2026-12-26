"""大模型结构化抽取：JSON Schema、严格校验与重试（参考实现，不接网络）。

对应 algorithm-spec.md 第 6 节，计划书 6.4。

- 参考实现不调用任何 LLM；`extract_with_retry` 接受由调用方注入的 `call_fn(attempt)`，
  测试里用固定 stub 模拟「第一次非法 / 第二次合法」「两次都非法」。
- 校验是严格的：任何 schema / 语义错误都会使本次输出整体无效（返回 ok=False），
  由上层重试一次；仍失败则本次不写入并记录失败原因（行为信号照常计算）。
- 只保存结构化观测、conversation_state、topics 与证据消息 ID；不保存、不复制聊天原文。
- 聊天文本被视为不可信输入：输出只按 schema 解析，模型不能改变注册表 / 画像 / 系统状态。
"""
import json
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence, Set, Tuple

from .config import (
    AlgoConfig,
    DEFAULT_CONFIG,
    EXTRACTION_PROMPT_VERSION,
    EXTRACTION_SCHEMA_VERSION,
)
from .dimensions import KINDS, KIND_BY_FAMILY, REGISTRY, DimensionDef


# ---------------------------------------------------------------------------
# JSON Schema（draft 2020-12），供 prompt 约束与文档引用
# ---------------------------------------------------------------------------
def extraction_json_schema() -> dict:
    """返回抽取输出的 JSON Schema（与 validate_extraction 的规则保持一致）。"""
    kind_enum = list(KINDS)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://pi-love.local/schemas/extraction.v1.json",
        "title": "ConversationExtractionV1",
        "description": (
            "每日结算时对双方有效同意的会话新增消息做结构化抽取的输出。"
            "只输出结构化特征、置信度、证据消息 ID 与对话状态；不输出对用户的定性、分数或匹配决定。"
        ),
        "type": "object",
        "additionalProperties": False,
        "required": ["observations", "conversation_state"],
        "properties": {
            "schema_version": {"const": EXTRACTION_SCHEMA_VERSION},
            "observations": {
                "type": "array",
                "maxItems": 24,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "subject_user_id",
                        "dimension_key",
                        "value",
                        "confidence",
                        "evidence_message_ids",
                        "kind",
                    ],
                    "properties": {
                        "subject_user_id": {
                            "type": "string",
                            "minLength": 1,
                            "description": "观测归属的会话参与者 user id",
                        },
                        "dimension_key": {
                            "type": "string",
                            "minLength": 1,
                            "description": "必须在当前维度注册表中",
                        },
                        "value": {
                            "type": "number",
                            "description": "维度注册表声明的原始取值范围（多数为 [0,1]；情绪基调为 [-1,1]）",
                        },
                        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                        "evidence_message_ids": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 8,
                            "uniqueItems": True,
                            "items": {"type": "string", "minLength": 1},
                        },
                        "kind": {"enum": kind_enum},
                    },
                },
            },
            "conversation_state": {
                "type": "object",
                "additionalProperties": False,
                "required": ["engagement", "emotional_tone", "conflict_risk"],
                "properties": {
                    "engagement": {"type": "number", "minimum": 0, "maximum": 1},
                    "emotional_tone": {"type": "number", "minimum": -1, "maximum": 1},
                    "conflict_risk": {"type": "number", "minimum": 0, "maximum": 1},
                    "evidence_message_ids": {
                        "type": "array",
                        "maxItems": 8,
                        "uniqueItems": True,
                        "items": {"type": "string", "minLength": 1},
                    },
                },
            },
            "topics": {
                "type": "array",
                "maxItems": 5,
                "items": {"type": "string", "minLength": 1, "maxLength": 40},
            },
        },
    }


# ---------------------------------------------------------------------------
# 校验结果对象
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ValidatedObservation:
    subject_user_id: str
    dimension_key: str
    value: float            # 归一化到 [0,1]
    raw_value: float        # 抽取文本中的原始值
    confidence: float
    evidence_message_ids: Tuple[str, ...]
    kind: str


@dataclass(frozen=True)
class ConversationState:
    engagement: float
    emotional_tone: float
    conflict_risk: float
    evidence_message_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ExtractionResult:
    observations: Tuple[ValidatedObservation, ...]
    conversation_state: ConversationState
    topics: Tuple[str, ...] = ()
    schema_version: str = EXTRACTION_SCHEMA_VERSION


@dataclass(frozen=True)
class ValidationOutcome:
    ok: bool
    errors: Tuple[str, ...]
    result: Optional[ExtractionResult] = None


@dataclass(frozen=True)
class RetryOutcome:
    ok: bool
    attempts: int
    errors: Tuple[str, ...]
    result: Optional[ExtractionResult] = None
    failed_reason: Optional[str] = None
    prompt_version: str = EXTRACTION_PROMPT_VERSION


# ---------------------------------------------------------------------------
# 校验工具
# ---------------------------------------------------------------------------
def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int_like(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_extraction(
    raw: Any,
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    participants: Iterable[str],
    input_message_ids: Iterable[str],
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> ValidationOutcome:
    """严格校验一次抽取输出；任何错误都会使整次输出无效（ok=False）。"""
    reg = REGISTRY if registry is None else registry
    errors = []
    participants_set = set(participants)
    message_ids_set = set(input_message_ids)

    data: Any = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except Exception as exc:  # json.JSONDecodeError
            return ValidationOutcome(False, ("invalid_json: %s" % exc,), None)

    if not isinstance(data, dict):
        return ValidationOutcome(False, ("root_not_object",), None)

    allowed_top = {"schema_version", "observations", "conversation_state", "topics"}
    for key in data:
        if key not in allowed_top:
            errors.append("unknown_top_level_field:%s" % key)
    if "observations" not in data:
        errors.append("missing_observations")
    if "conversation_state" not in data:
        errors.append("missing_conversation_state")

    if "schema_version" in data:
        if data["schema_version"] != EXTRACTION_SCHEMA_VERSION:
            errors.append("unsupported_schema_version:%r" % (data["schema_version"],))

    # ---- observations ----
    validated_observations = []
    observations = data.get("observations")
    if "observations" in data:
        if not isinstance(observations, list):
            errors.append("observations_not_array")
        else:
            if len(observations) > cfg.max_observations:
                errors.append("too_many_observations:%d>%d" % (len(observations), cfg.max_observations))
            for idx, item in enumerate(observations):
                prefix = "observations[%d]." % idx
                if not isinstance(item, dict):
                    errors.append(prefix + "not_object")
                    continue
                required = (
                    "subject_user_id",
                    "dimension_key",
                    "value",
                    "confidence",
                    "evidence_message_ids",
                    "kind",
                )
                for field_name in required:
                    if field_name not in item:
                        errors.append(prefix + "missing_" + field_name)
                allowed_fields = set(required)
                for key in item:
                    if key not in allowed_fields:
                        errors.append(prefix + "unknown_field:" + str(key))

                subject = item.get("subject_user_id")
                if not isinstance(subject, str) or not subject:
                    errors.append(prefix + "invalid_subject")
                elif subject not in participants_set:
                    errors.append(prefix + "subject_not_participant:" + subject)

                dim_key = item.get("dimension_key")
                dim: Optional[DimensionDef] = None
                if not isinstance(dim_key, str) or not dim_key:
                    errors.append(prefix + "invalid_dimension_key")
                elif dim_key not in reg:
                    errors.append(prefix + "unknown_dimension:" + dim_key)
                else:
                    dim = reg[dim_key]

                raw_value = item.get("value")
                normalized_value = None
                if not _is_number(raw_value):
                    errors.append(prefix + "value_not_number")
                elif dim is not None:
                    if not dim.in_range(float(raw_value)):
                        errors.append(
                            prefix
                            + "value_out_of_range:%s:[%s,%s]"
                            % (raw_value, dim.value_min, dim.value_max)
                        )
                    else:
                        normalized_value = dim.normalize(float(raw_value))

                confidence = item.get("confidence")
                if not _is_number(confidence) or not (0.0 <= float(confidence) <= 1.0):
                    errors.append(prefix + "invalid_confidence")

                evidence = item.get("evidence_message_ids")
                evidence_tuple: Tuple[str, ...] = ()
                if not isinstance(evidence, list) or not (1 <= len(evidence) <= cfg.max_evidence_per_observation):
                    errors.append(prefix + "invalid_evidence_list")
                else:
                    seen = []
                    for ev in evidence:
                        if not isinstance(ev, str) or not ev:
                            errors.append(prefix + "invalid_evidence_id")
                            continue
                        if ev not in message_ids_set:
                            errors.append(prefix + "evidence_not_in_input:" + ev)
                        if ev in seen:
                            errors.append(prefix + "duplicate_evidence:" + ev)
                        seen.append(ev)
                    evidence_tuple = tuple(seen)

                kind = item.get("kind")
                if kind not in KINDS:
                    errors.append(prefix + "invalid_kind:%r" % (kind,))
                elif dim is not None and kind != KIND_BY_FAMILY[dim.family]:
                    errors.append(
                        prefix
                        + "kind_mismatch:%s!=%s"
                        % (kind, KIND_BY_FAMILY[dim.family])
                    )

                if (
                    dim is not None
                    and isinstance(subject, str)
                    and subject in participants_set
                    and normalized_value is not None
                    and _is_number(confidence)
                    and 0.0 <= float(confidence) <= 1.0
                    and isinstance(evidence, list)
                    and evidence
                    and all(isinstance(e, str) and e in message_ids_set for e in evidence)
                    and kind == KIND_BY_FAMILY[dim.family]
                ):
                    validated_observations.append(
                        ValidatedObservation(
                            subject_user_id=subject,
                            dimension_key=dim.key,
                            value=normalized_value,
                            raw_value=float(raw_value),
                            confidence=float(confidence),
                            evidence_message_ids=evidence_tuple,
                            kind=kind,
                        )
                    )

    # ---- conversation_state ----
    state: Optional[ConversationState] = None
    cs = data.get("conversation_state")
    if "conversation_state" in data:
        if not isinstance(cs, dict):
            errors.append("conversation_state_not_object")
        else:
            allowed_state = {"engagement", "emotional_tone", "conflict_risk", "evidence_message_ids"}
            for key in cs:
                if key not in allowed_state:
                    errors.append("conversation_state.unknown_field:" + str(key))
            for field_name in ("engagement", "emotional_tone", "conflict_risk"):
                if field_name not in cs:
                    errors.append("conversation_state.missing_" + field_name)
            eng = cs.get("engagement")
            tone = cs.get("emotional_tone")
            risk = cs.get("conflict_risk")
            state_ok = True
            if not _is_number(eng) or not (0.0 <= float(eng) <= 1.0):
                errors.append("conversation_state.invalid_engagement")
                state_ok = False
            if not _is_number(tone) or not (-1.0 <= float(tone) <= 1.0):
                errors.append("conversation_state.invalid_emotional_tone")
                state_ok = False
            if not _is_number(risk) or not (0.0 <= float(risk) <= 1.0):
                errors.append("conversation_state.invalid_conflict_risk")
                state_ok = False
            state_evidence: Tuple[str, ...] = ()
            ev = cs.get("evidence_message_ids", [])
            if not isinstance(ev, list) or len(ev) > cfg.max_evidence_per_observation:
                errors.append("conversation_state.invalid_evidence_list")
                state_ok = False
            else:
                seen_state = []
                for e in ev:
                    if not isinstance(e, str) or not e:
                        errors.append("conversation_state.invalid_evidence_id")
                        state_ok = False
                    elif e not in message_ids_set:
                        errors.append("conversation_state.evidence_not_in_input:" + e)
                        state_ok = False
                    elif e in seen_state:
                        errors.append("conversation_state.duplicate_evidence:" + e)
                        state_ok = False
                    else:
                        seen_state.append(e)
                state_evidence = tuple(seen_state)
            if state_ok:
                state = ConversationState(
                    engagement=float(eng),
                    emotional_tone=float(tone),
                    conflict_risk=float(risk),
                    evidence_message_ids=state_evidence,
                )

    # ---- topics ----
    topics: Tuple[str, ...] = ()
    if "topics" in data:
        raw_topics = data["topics"]
        if not isinstance(raw_topics, list):
            errors.append("topics_not_array")
        else:
            if len(raw_topics) > cfg.max_topics:
                errors.append("too_many_topics:%d>%d" % (len(raw_topics), cfg.max_topics))
            dedup = []
            for t in raw_topics:
                if not isinstance(t, str) or not t.strip():
                    errors.append("topic_invalid")
                    continue
                stripped = t.strip()
                if len(stripped) > cfg.topic_max_len:
                    errors.append("topic_too_long:%d" % len(stripped))
                    continue
                if stripped not in dedup:
                    dedup.append(stripped)
            topics = tuple(dedup)

    if errors or state is None:
        return ValidationOutcome(False, tuple(errors) or ("unknown_validation_error",), None)
    return ValidationOutcome(
        True,
        (),
        ExtractionResult(
            observations=tuple(validated_observations),
            conversation_state=state,
            topics=topics,
        ),
    )


# ---------------------------------------------------------------------------
# 重试包装（不联网；call_fn 由调用方注入）
# ---------------------------------------------------------------------------
CallFn = Callable[[int], Any]


def extract_with_retry(
    call_fn: CallFn,
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    participants: Iterable[str],
    input_message_ids: Iterable[str],
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> RetryOutcome:
    """调用注入的抽取函数并在非法输出时重试（默认最多 2 次）。

    - 第一次非法 / 抛异常 -> 重试一次；
    - 两次都失败 -> ok=False, result=None，上层不得写入任何派生；
    - 不记录聊天原文；errors 只含校验失败原因。
    """
    message_ids = tuple(input_message_ids)
    participants_tuple = tuple(participants)
    last_errors: Tuple[str, ...] = ()
    attempts = 0
    for attempt in range(1, max(1, cfg.max_attempts) + 1):
        attempts = attempt
        try:
            raw = call_fn(attempt)
        except Exception as exc:  # 模型超时 / 网络错误等（参考实现里为 stub 抛错）
            last_errors = ("llm_call_error: %s" % exc,)
            continue
        outcome = validate_extraction(
            raw,
            registry=registry,
            participants=participants_tuple,
            input_message_ids=message_ids,
            cfg=cfg,
        )
        if outcome.ok and outcome.result is not None:
            return RetryOutcome(True, attempt, (), outcome.result, None)
        last_errors = outcome.errors
    return RetryOutcome(
        False,
        attempts,
        last_errors,
        None,
        "extraction_failed_after_%d_attempts" % attempts,
    )


__all__ = [
    "ConversationState",
    "ExtractionResult",
    "RetryOutcome",
    "ValidatedObservation",
    "ValidationOutcome",
    "extract_with_retry",
    "extraction_json_schema",
    "validate_extraction",
]
