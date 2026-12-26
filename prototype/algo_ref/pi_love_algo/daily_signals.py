"""日行为信号与对话质量分（参考实现）。

对应 algorithm-spec.md 第 7.3 / 7.4 节，计划书 6.5 步骤 4 / 5。

- 行为信号只用普通统计（消息数、平衡度、交替率、提问、长度），不依赖 LLM，
  也不把聊天原文传进算法层：Message 只带 char_len / is_question / 时间戳。
- A_d 是当日行为互动分（0..1）；沉默日 A_d = 0。
- L_d 只来自当日抽取结果 conversation_state（engagement / emotional_tone / conflict_risk）；
  没有抽取结果的日子没有 L_d（**不把沉默当作价值冲突**）。
"""
import math
from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, Iterable, Mapping, Optional, Sequence, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG
from .dimensions import clamp


@dataclass(frozen=True)
class Message:
    """算法层看到的消息元数据（不含正文）。"""

    id: str
    conversation_id: str
    sender_id: str
    created_at: datetime
    char_len: int = 0
    is_question: bool = False


@dataclass(frozen=True)
class BehaviorDay:
    day: date
    total: int
    per_user: Mapping[str, int]
    balance: float
    reply_rate: float
    question_component: float
    length_component: float
    active: bool
    mutual: bool
    score: float  # A_d


def daily_behavior(
    messages: Iterable[Message],
    day: date,
    participants: Sequence[str],
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> BehaviorDay:
    """计算某一天的行为特征与 A_d（只统计 participants 的消息）。"""
    parts = tuple(participants)
    day_msgs = [
        m for m in messages
        if m.created_at.date() == day and m.sender_id in parts
    ]
    day_msgs.sort(key=lambda m: (m.created_at, m.id))
    total = len(day_msgs)
    per_user: Dict[str, int] = {uid: 0 for uid in parts}
    for m in day_msgs:
        per_user[m.sender_id] += 1

    if total == 0:
        return BehaviorDay(
            day=day,
            total=0,
            per_user=per_user,
            balance=0.0,
            reply_rate=0.0,
            question_component=0.0,
            length_component=0.0,
            active=False,
            mutual=False,
            score=0.0,
        )

    counts = list(per_user.values())
    if len(counts) >= 2:
        hi, lo = max(counts[0], counts[1]), min(counts[0], counts[1])
        balance = 1.0 - abs(hi - lo) / total if total else 0.0
    else:
        balance = 0.0

    # 回复率 MVP 近似：相邻消息说话方不同的比例（跨日回复不计入当日）
    if total > 1:
        switches = sum(
            1 for i in range(1, total)
            if day_msgs[i].sender_id != day_msgs[i - 1].sender_id
        )
        reply_rate = switches / (total - 1)
    else:
        reply_rate = 0.0

    questions = sum(1 for m in day_msgs if m.is_question)
    question_component = clamp(questions / cfg.question_saturation) if cfg.question_saturation > 0 else 0.0
    avg_len = sum(max(0, m.char_len) for m in day_msgs) / total
    length_component = clamp(avg_len / cfg.length_saturation) if cfg.length_saturation > 0 else 0.0
    msg_component = clamp(total / cfg.msg_saturation) if cfg.msg_saturation > 0 else 0.0

    score = (
        cfg.w_msg * msg_component
        + cfg.w_balance * balance
        + cfg.w_reply * reply_rate
        + cfg.w_question * question_component
        + cfg.w_length * length_component
    )
    mutual = len(parts) >= 2 and all(per_user[uid] > 0 for uid in parts)
    return BehaviorDay(
        day=day,
        total=total,
        per_user=per_user,
        balance=clamp(balance),
        reply_rate=clamp(reply_rate),
        question_component=clamp(question_component),
        length_component=clamp(length_component),
        active=True,
        mutual=mutual,
        score=clamp(score),
    )


def daily_quality(state, cfg: AlgoConfig = DEFAULT_CONFIG) -> float:
    """由 conversation_state 计算当日对话质量分 L_d（0..1）。"""
    if state is None:
        return 0.0
    tone01 = clamp((float(state.emotional_tone) + 1.0) / 2.0)
    score = (
        cfg.w_l_engagement * clamp(float(state.engagement))
        + cfg.w_l_tone * tone01
        + cfg.w_l_conflict_free * (1.0 - clamp(float(state.conflict_risk)))
    )
    return clamp(score)


def recency_score(silent_days: int, cfg: AlgoConfig = DEFAULT_CONFIG) -> float:
    """最近互动时间分：exp(-days / tau)。"""
    days = max(0, int(silent_days))
    if cfg.recency_tau_days <= 0:
        return 1.0 if days == 0 else 0.0
    return clamp(math.exp(-days / cfg.recency_tau_days))


__all__ = [
    "BehaviorDay",
    "Message",
    "daily_behavior",
    "daily_quality",
    "recency_score",
]
