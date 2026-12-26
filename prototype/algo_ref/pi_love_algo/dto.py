"""对外 DTO 构建与「无分数 / 无答案」自检（参考实现）。

对应 algorithm-spec.md 第 12 节，计划书 1.3 红线 1、6.9、6.12。

- 推荐列表：只展示头像、基本画像摘要（公开标签 + 一句模板自述）、私聊入口（由 API 层加路由）。
- 推荐详情：在列表基础上加 reasons（模板理由，无数字、无答案、无敏感维度）；
  每条 reason = `{type, label, text}`，`label` 是分类展示标签（「可能的共同点」/「可能的互补点」），
  维度短名只出现在 `text` 中（对齐 API 1.1.1 / UX；不返回维度展示名字段）。
- 会话列表：嵌套结构（对齐 api-architect 契约）：consent / dynamics（presence、opacity、state）/
  pinned / is_friend / friend_state / friend_request_id / last_message。
- 所有对外 DTO 在返回前通过 `assert_public_dto_clean` 自检：
  key 不得包含 score / answer / confidence / rank_key / order_key / compatibility 等，
  - 好友置顶：presence = 1、opacity = 1，不参与淡化公式；
  - 未进入匹配（无 dynamics）的会话：中性存在感、透明度 1，不淡化；
  - 撤回 / 冻结：读最后一次结果，重新互动也不刷新。
- 所有对外 DTO 在返回前通过 `assert_public_dto_clean` 自检：
  key 不得包含 score / answer / confidence / rank_key / order_key / compatibility 等，
  且不得出现内部 MatchScore / Dynamics.a7 / l7 字段。
"""
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG
from .consent import ConsentRecord, effective_consent
from .dimensions import REGISTRY, DimensionDef, clamp, interests_dims, style_dims
from .dynamics import CardView, Dynamics, presence_view
from .explanations import public_reasons
from .profile import ProfileState, profile_summary
from .questions import onboarding_dimension_keys
from .ranking import RecommendationPlan
from .scoring import GateContext
from .text_safety import ensure_safe_public_text


class DtoLeakError(AssertionError):
    """对外 DTO 出现禁出字段时抛出。"""


FORBIDDEN_KEY_TOKENS: Tuple[str, ...] = (
    "score",
    "answer",
    "confidence",
    "rank_key",
    "order_key",
    "compatibility",
    "complementarity",
)
FORBIDDEN_EXACT_KEYS = {"c", "k", "s", "pi", "a7", "l7", "c_raw", "k_raw", "c_values"}


def _check_keys(obj: Any, path: str, found: List[str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            key_str = str(key)
            lower = key_str.lower()
            if lower in FORBIDDEN_EXACT_KEYS or any(token in lower for token in FORBIDDEN_KEY_TOKENS):
                found.append("%s.%s" % (path or "$", key_str))
            _check_keys(value, "%s.%s" % (path, key_str) if path else key_str, found)
    elif isinstance(obj, (list, tuple)):
        for idx, value in enumerate(obj):
            _check_keys(value, "%s[%d]" % (path, idx), found)


def find_forbidden_fields(obj: Any) -> Tuple[str, ...]:
    """递归检查 DTO 是否含禁出 key；返回违规路径列表（空 = 干净）。"""
    found: List[str] = []
    _check_keys(obj, "", found)
    return tuple(found)


def assert_public_dto_clean(obj: Any) -> Any:
    found = find_forbidden_fields(obj)
    if found:
        raise DtoLeakError("public DTO leaks forbidden fields: %s" % ", ".join(found))
    return obj


# ---------------------------------------------------------------------------
# 公开画像摘要
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PublicUser:
    display_name: str
    avatar_url: str = ""


def public_tags(
    profile: ProfileState,
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
    max_tags: int = 5,
) -> List[str]:
    """3～5 个非敏感公开标签：只从兴趣 / 风格等 explainable 维度取。"""
    reg = REGISTRY if registry is None else registry
    tags: List[Tuple[float, int, str]] = []
    order = 0
    for dim in interests_dims(reg):
        if not dim.explainable or not dim.label:
            continue
        entry = profile.get(dim.key)
        if entry is None:
            continue
        if entry.confidence < cfg.reason_complement_min_conf:
            continue
        if entry.value >= 0.5:
            tags.append((entry.confidence, order, dim.tag_high or dim.label))
        order += 1
    for dim in style_dims(reg):
        if not dim.explainable:
            continue
        entry = profile.get(dim.key)
        if entry is None:
            continue
        if entry.confidence < cfg.reason_min_conf:
            continue
        if entry.value >= 0.65 and dim.tag_high:
            tags.append((entry.confidence * (entry.value - 0.5), order, dim.tag_high))
        elif entry.value <= 0.35 and dim.tag_low:
            tags.append((entry.confidence * (0.5 - entry.value), order, dim.tag_low))
        order += 1
    tags.sort(key=lambda item: (-item[0], item[1]))
    result: List[str] = []
    for _, _, tag in tags:
        if tag in result:
            continue
        ensure_safe_public_text(tag)
        result.append(tag)
        if len(result) >= max_tags:
            break
    return result


def public_line(tags: Sequence[str]) -> str:
    if tags:
        text = "平时喜欢%s，也愿意认识新朋友。" % "、".join(tags[:3])
    else:
        text = "刚来这里，想慢慢认识新朋友。"
    return ensure_safe_public_text(text)


def public_profile_summary(
    profile: ProfileState,
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    onboarding_keys: Optional[Sequence[str]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Dict[str, Any]:
    """返回对外可见的画像摘要：public_tags / public_line（不含 coverage 等内部量）。"""
    reg = REGISTRY if registry is None else registry
    tags = public_tags(profile, registry=reg, cfg=cfg)
    return {"public_tags": tags, "public_line": public_line(tags)}


def internal_summary(
    profile: ProfileState,
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    onboarding_keys: Optional[Sequence[str]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Dict[str, Any]:
    """内部摘要（coverage / mean_confidence / profile_confidence）+ 公开字段。"""
    reg = REGISTRY if registry is None else registry
    keys = tuple(onboarding_keys) if onboarding_keys is not None else onboarding_dimension_keys(reg)
    summary = profile_summary(profile, registry=reg, onboarding_keys=keys, cfg=cfg)
    summary.update(public_profile_summary(profile, registry=reg, onboarding_keys=keys, cfg=cfg))
    return summary


# ---------------------------------------------------------------------------
# 推荐 DTO
# ---------------------------------------------------------------------------
def _user_info(public_users: Mapping[str, PublicUser], user_id: str) -> Tuple[str, str]:
    info = public_users.get(user_id)
    if info is None:
        return (user_id, "")
    return (info.display_name, info.avatar_url)


def recommendation_list_dto(
    plan: RecommendationPlan,
    profiles: Mapping[str, ProfileState],
    public_users: Mapping[str, PublicUser],
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Dict[str, Any]:
    """推荐列表 DTO：只有头像、公开画像摘要与私聊入口（入口由 API 层添加）；无分数、无答案。"""
    reg = REGISTRY if registry is None else registry
    keys = onboarding_dimension_keys(reg)
    items = []
    for ranked in plan.items:
        name, avatar = _user_info(public_users, ranked.candidate_id)
        profile = profiles.get(ranked.candidate_id) or ProfileState(ranked.candidate_id)
        items.append(
            {
                "candidate_id": ranked.candidate_id,
                "display_name": name,
                "avatar_url": avatar,
                "profile_summary": public_profile_summary(
                    profile, registry=reg, onboarding_keys=keys, cfg=cfg
                ),
            }
        )
    dto = {"items": items}
    return assert_public_dto_clean(dto)


def recommendation_detail_dto(
    viewer_id: str,
    candidate_id: str,
    profiles: Mapping[str, ProfileState],
    ctx: GateContext,
    public_users: Mapping[str, PublicUser],
    *,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
    include_visibility: bool = False,
) -> Dict[str, Any]:
    """推荐详情 DTO：列表字段 + reasons（仅文案，无分数、无答案）。

    reasons 对齐 API `RecommendationReason`：`{type, label, text}`；
    `label` 为分类展示标签「可能的共同点」/「可能的互补点」（与 type 对应，不是维度名）；
    维度短名只出现在 `text` 模板句里；48h 不额外返回维度展示名字段。
    """
    reg = REGISTRY if registry is None else registry
    keys = onboarding_dimension_keys(reg)
    name, avatar = _user_info(public_users, candidate_id)
    profile = profiles.get(candidate_id) or ProfileState(candidate_id)
    dto = {
        "candidate_id": candidate_id,
        "display_name": name,
        "avatar_url": avatar,
        "profile_summary": public_profile_summary(
            profile, registry=reg, onboarding_keys=keys, cfg=cfg
        ),
        "reasons": public_reasons(
            viewer_id,
            candidate_id,
            profiles,
            ctx,
            include_visibility=include_visibility,
            registry=reg,
            cfg=cfg,
        ),
    }
    return assert_public_dto_clean(dto)


# ---------------------------------------------------------------------------
# 会话列表 DTO
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ConversationCardInput:
    conversation_id: str
    peer_id: str
    created_at: datetime
    state: str = "active"                 # active | hidden | ended
    is_friend: bool = False
    friend_state: str = "none"            # none | pending_out | pending_in | friends
    friend_request_id: Optional[str] = None
    consents: Mapping[str, ConsentRecord] = field(default_factory=dict)
    latest_message_at: Optional[datetime] = None
    last_message: Optional[Mapping[str, Any]] = None


def _consent_side(
    viewer_id: str,
    peer_id: str,
    consents: Mapping[str, ConsentRecord],
) -> Tuple[str, str]:
    my = consents.get(viewer_id)
    peer = consents.get(peer_id)
    return (
        my.status if my is not None else "none",
        peer.status if peer is not None else "none",
    )


def conversation_list_dto(
    viewer_id: str,
    cards: Sequence[ConversationCardInput],
    *,
    dynamics: Mapping[str, Dynamics],
    now: datetime,
    public_users: Mapping[str, PublicUser],
    today: Optional[date] = None,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Dict[str, Any]:
    """会话列表卡片 DTO：排序 + presence / opacity；好友置顶；隐藏 / 结束不出现。

    - 淡化只作用于卡片排序与透明度；消息气泡不在本 DTO 内。
    - 已有会话排序只用动态强度（presence）；不叠加静态匹配先验（order_key = presence）。
    - 输出结构与 api-architect 冻结契约一致（嵌套 dynamics / consent）。
    """
    today = today or now.date()
    rows: List[Tuple[Tuple, Dict[str, Any]]] = []

    for card in cards:
        if card.state in ("hidden", "ended"):
            # 手动隐藏 / 结束：只在历史里出现，系统不主动再推荐
            continue
        name, avatar = _user_info(public_users, card.peer_id)
        my_status, peer_status = _consent_side(viewer_id, card.peer_id, card.consents)
        consent_status = effective_consent(
            (viewer_id, card.peer_id), card.consents, now
        )
        dyn = dynamics.get(card.conversation_id)
        view: CardView = presence_view(
            dyn,
            today=today,
            latest_message_at=card.latest_message_at,
            friend=card.is_friend,
            active_consent=consent_status.effective,
            cfg=cfg,
        )
        # 与 API/DB 对齐：consent.frozen 只由撤回触发（dynamics 冻结）；
        # 好友关系、block、同意未生效都不置 frozen。
        consent_frozen = bool(dyn is not None and (dyn.is_frozen or consent_status.revoked))
        effective_since = (
            consent_status.since.isoformat()
            if consent_status.effective and consent_status.since is not None
            else None
        )
        computed_for_date = dyn.computed_for_date.isoformat() if dyn is not None else None
        last_ts = card.latest_message_at.timestamp() if card.latest_message_at else 0.0
        if card.is_friend:
            sort_key = (0, 0.0, -last_ts, card.conversation_id)
        else:
            # 已有会话排序只用动态强度，不叠加静态匹配先验
            sort_key = (1, -view.presence, -last_ts, card.conversation_id)
        item = {
            "conversation_id": card.conversation_id,
            "peer": {"id": card.peer_id, "display_name": name, "avatar_url": avatar},
            "state": card.state,
            "friend_state": card.friend_state,
            "friend_request_id": card.friend_request_id,
            "consent": {
                "conversation_id": card.conversation_id,
                "my_status": my_status,
                "peer_status": peer_status,
                "effective": bool(consent_status.effective),
                "effective_since": effective_since,
                "frozen": consent_frozen,
            },
            "dynamics": {
                "presence": round(view.presence, 4),
                "opacity": round(view.opacity, 4),
                "state": view.state,
                "computed_for_date": computed_for_date,
            },
            "pinned": bool(card.is_friend),
            "is_friend": bool(card.is_friend),
            "last_message": dict(card.last_message) if card.last_message is not None else None,
        }
        rows.append((sort_key, item))

    rows.sort(key=lambda pair: pair[0])
    dto = {"items": [item for _, item in rows]}
    return assert_public_dto_clean(dto)


def public_json(dto: Mapping[str, Any]) -> str:
    """序列化辅助（测试用：确认 JSON 文本里不出现 score / answer 等禁出字段）。"""
    assert_public_dto_clean(dto)
    return json.dumps(dto, ensure_ascii=False, sort_keys=True)


__all__ = [
    "ConversationCardInput",
    "DtoLeakError",
    "FORBIDDEN_EXACT_KEYS",
    "FORBIDDEN_KEY_TOKENS",
    "PublicUser",
    "assert_public_dto_clean",
    "conversation_list_dto",
    "find_forbidden_fields",
    "internal_summary",
    "public_json",
    "public_line",
    "public_profile_summary",
    "public_tags",
    "recommendation_detail_dto",
    "recommendation_list_dto",
]
