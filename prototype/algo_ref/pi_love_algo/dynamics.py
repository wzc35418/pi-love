"""会话动态强度：presence / opacity / 宽限期 / 地板 / 冻结（参考实现）。

对应 algorithm-spec.md 第 10 节，计划书 6.8。

- 只作用于**会话列表卡片**的排序与透明度；聊天内消息气泡不变。
- 动态强度输入：a7（7 天行为互动分，沉默日计 0）、l7（有观测日的对话质量分）、
  recency、mutual、silent_days；撤回后动态冻结在最后一次结算结果。
- presence = floor + (1 - floor) * sigmoid(a*A7 + b*L7 + c*recency + d*mutual - e*silent)
  永不低于 floor（默认 0.15），不会自动消失。
- opacity = opacity_floor + (1 - opacity_floor) * presence（默认 floor 0.2）。
- 新会话 grace_days 天内 presence 至少为 grace_presence。
- 好友：pinned 置顶、presence = 1、opacity = 1，不参与公式。
- 低存在感可通过重新互动即时抬高（presence_view 用最新消息日期重算 recency），
  下一次结算正式重算；不自动彻底消失。
- 未进入匹配（未双方同意 / 从未结算）的会话不做淡化：presence 取中性 0.5、opacity = 1。
"""
import math
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Mapping, Optional

from .config import AlgoConfig, DEFAULT_CONFIG, DYNAMICS_VERSION
from .daily_signals import BehaviorDay, recency_score
from .dimensions import clamp
from .profile import sigmoid


@dataclass(frozen=True)
class Dynamics:
    """会话动态结果（对齐 data-model 的 conversation_dynamics，值 = presence 时不存 S）。"""

    conversation_id: str
    computed_for_date: date
    window_start: date
    window_end: date
    a7: float
    l7: float
    presence: float
    opacity: float
    order_key: float
    mutual_score: float
    last_message_day: Optional[date]
    silent_days: int
    recency_score: float
    grace_active: bool
    created_day: date
    inputs: Mapping[str, object] = field(default_factory=dict)
    is_frozen: bool = False
    frozen_at: Optional[datetime] = None
    dynamics_version: str = DYNAMICS_VERSION

    def freeze(self, at: datetime) -> "Dynamics":
        """只标记冻结，不改 presence / opacity / order_key（冻结在最后一次结果）。"""
        if self.is_frozen:
            return self
        return replace(self, is_frozen=True, frozen_at=at)


@dataclass(frozen=True)
class CardView:
    presence: float
    opacity: float
    frozen: bool
    pinned: bool
    is_friend: bool
    state: str  # default | active | frozen | friend


def compute_presence(
    a7: float,
    l7: float,
    recency: float,
    mutual: float,
    silent_days: int,
    *,
    grace_active: bool = False,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> float:
    z = (
        cfg.w_a7 * clamp(a7)
        + cfg.w_l7 * clamp(l7)
        + cfg.w_recency * clamp(recency)
        + cfg.w_mutual * clamp(mutual)
        - cfg.w_silent * max(0, int(silent_days))
    )
    p = cfg.floor_presence + (1.0 - cfg.floor_presence) * sigmoid(z)
    if grace_active:
        p = max(p, cfg.grace_presence)
    return clamp(p, cfg.floor_presence, 1.0)


def opacity_from_presence(presence: float, cfg: AlgoConfig = DEFAULT_CONFIG) -> float:
    return clamp(cfg.opacity_floor + (1.0 - cfg.opacity_floor) * clamp(presence))


def build_dynamics(
    *,
    conversation_id: str,
    computed_for_date: date,
    window_days,
    created_day: date,
    a7: float,
    l7: float,
    mutual_score: float,
    last_message_day: Optional[date],
    behavior_by_day: Mapping[date, BehaviorDay],
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> Dynamics:
    """由窗口统计构建 Dynamics 对象（结算内部使用）。"""
    window = tuple(window_days)
    window_start = window[0]
    window_end = window[-1]
    if last_message_day is not None:
        silent_days = max(0, (computed_for_date - last_message_day).days)
        rec = recency_score(silent_days, cfg)
    else:
        silent_days = max(0, (computed_for_date - created_day).days)
        rec = 0.0  # 从未有过有意义互动
    grace_active = (computed_for_date - created_day).days < cfg.grace_days
    presence = compute_presence(
        a7, l7, rec, mutual_score, silent_days, grace_active=grace_active, cfg=cfg
    )
    opacity = opacity_from_presence(presence, cfg)
    inputs = {
        "mutual_score": round(mutual_score, 6),
        "silent_days": silent_days,
        "recency_score": round(rec, 6),
        "grace_active": grace_active,
        "last_message_day": last_message_day.isoformat() if last_message_day else None,
        "active_days": sum(1 for d in window if d in behavior_by_day and behavior_by_day[d].active),
    }
    return Dynamics(
        conversation_id=conversation_id,
        computed_for_date=computed_for_date,
        window_start=window_start,
        window_end=window_end,
        a7=clamp(a7),
        l7=clamp(l7),
        presence=presence,
        opacity=opacity,
        order_key=presence,
        mutual_score=clamp(mutual_score),
        last_message_day=last_message_day,
        silent_days=silent_days,
        recency_score=rec,
        grace_active=grace_active,
        created_day=created_day,
        inputs=inputs,
    )


def presence_view(
    dyn: Optional[Dynamics],
    *,
    today: date,
    latest_message_at: Optional[datetime] = None,
    friend: bool = False,
    active_consent: bool = True,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> CardView:
    """读取时的卡片视图：好友置顶不淡化；重新互动即时抬高 recency；冻结 / 撤回不再变化。"""
    if friend:
        return CardView(1.0, 1.0, False, True, True, "friend")
    if dyn is None:
        # 未进入匹配（未双方同意 / 从未结算）：不做淡化，中性存在感
        return CardView(clamp(cfg.unconsented_presence), 1.0, False, False, False, "default")
    if dyn.is_frozen or not active_consent:
        return CardView(dyn.presence, dyn.opacity, True, False, False, "frozen")

    # 重新互动：若最新消息发生在已结算的最后消息日之后，即时用新日期重算 recency
    if latest_message_at is not None and (
        dyn.last_message_day is None or latest_message_at.date() > dyn.last_message_day
    ):
        latest_day = latest_message_at.date()
        silent = max(0, (today - latest_day).days)
        rec = recency_score(silent, cfg)
        grace = (today - dyn.created_day).days < cfg.grace_days
        presence = compute_presence(
            dyn.a7, dyn.l7, rec, dyn.mutual_score, silent, grace_active=grace, cfg=cfg
        )
        return CardView(
            presence,
            opacity_from_presence(presence, cfg),
            False,
            False,
            False,
            "active",
        )
    return CardView(dyn.presence, dyn.opacity, False, False, False, "active")


__all__ = [
    "CardView",
    "Dynamics",
    "build_dynamics",
    "compute_presence",
    "opacity_from_presence",
    "presence_view",
]
