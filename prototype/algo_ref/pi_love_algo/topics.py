"""开场话题模板（2～3 个）——参考实现。

对应 algorithm-spec.md 第 11 节，计划书 6.9。

素材优先级：
1. 共享兴趣标签（双方都选中、可解释）-> 自然开场；
2. 互补兴趣（一方选中、另一方未选）-> 邀请分享口吻，不直接暴露对方画像；
3. 最近一次抽取得到的对话话题（经敏感词 / 数字过滤后才允许使用）；
4. 固定通用话题兜底，保证产出 2～3 个。

约束：不暴露画像细节、不说「系统觉得你们匹配」、不涉及敏感维度、不引用聊天原文、
不包含数字 / 百分比。
"""
from dataclasses import dataclass
from typing import List, Mapping, Optional, Sequence, Tuple

from .config import AlgoConfig, DEFAULT_CONFIG
from .dimensions import REGISTRY, DimensionDef, interests_dims
from .profile import ProfileState
from .text_safety import ensure_safe_public_text, is_safe_topic_candidate

FALLBACK_TOPICS: Tuple[str, ...] = (
    "最近有什么让你觉得很值得的小事？",
    "周末一般喜欢怎么安排？",
    "最近有没有想尝试的新东西？",
    "平时忙碌之后，你喜欢怎么放松？",
)

SHARED_INTEREST_TEMPLATES: Tuple[str, ...] = (
    "最近在%s上有什么新发现吗？",
    "如果要给对方推荐一件和%s有关的事，你会选什么？",
)

COMPLEMENT_INTEREST_TEMPLATE = "有没有一件和%s有关、一直想尝试但还没开始的事？"
RECENT_TOPIC_TEMPLATE = "接着上次聊到的「%s」，还有哪些想继续聊的？"


def _entry(profile: Optional[ProfileState], key: str):
    return None if profile is None else profile.get(key)


def suggest_topics(
    profile_viewer: ProfileState,
    profile_peer: ProfileState,
    *,
    recent_topics: Optional[Sequence[str]] = None,
    registry: Optional[Mapping[str, DimensionDef]] = None,
    cfg: AlgoConfig = DEFAULT_CONFIG,
) -> List[str]:
    """生成 2～3 个安全的开场话题（确定性、模板化）。"""
    reg = REGISTRY if registry is None else registry
    target = max(2, min(3, int(cfg.topics_count)))
    topics: List[str] = []

    def add(text: str) -> None:
        if text in topics:
            return
        ensure_safe_public_text(text)
        topics.append(text)

    # 1) 共享兴趣
    shared = []
    for dim in interests_dims(reg):
        if not dim.explainable or not dim.reason_label:
            continue
        eu = _entry(profile_viewer, dim.key)
        ev = _entry(profile_peer, dim.key)
        if eu is None or ev is None:
            continue
        if eu.confidence < cfg.reason_complement_min_conf or ev.confidence < cfg.reason_complement_min_conf:
            continue
        if eu.value >= 0.5 and ev.value >= 0.5:
            shared.append((eu.confidence * ev.confidence, dim))
    shared.sort(key=lambda item: (-item[0], item[1].key))
    for idx, (_, dim) in enumerate(shared[:2]):
        template = SHARED_INTEREST_TEMPLATES[idx % len(SHARED_INTEREST_TEMPLATES)]
        add(template % dim.reason_label)

    if len(topics) < target:
        # 2) 互补兴趣（邀请分享口吻，不直接说对方喜欢什么）
        complement = []
        for dim in interests_dims(reg):
            if not dim.explainable or not dim.reason_label:
                continue
            eu = _entry(profile_viewer, dim.key)
            ev = _entry(profile_peer, dim.key)
            if eu is None or ev is None:
                continue
            if eu.confidence < cfg.reason_complement_min_conf or ev.confidence < cfg.reason_complement_min_conf:
                continue
            hi, lo = max(eu.value, ev.value), min(eu.value, ev.value)
            if hi >= 0.5 and lo < 0.5:
                complement.append((eu.confidence * ev.confidence * (hi - lo), dim))
        complement.sort(key=lambda item: (-item[0], item[1].key))
        if complement:
            add(COMPLEMENT_INTEREST_TEMPLATE % complement[0][1].reason_label)

    if len(topics) < target and recent_topics:
        # 3) 最近对话话题（来自抽取 topics；过滤敏感 / 数字 / 过长）
        for raw in recent_topics:
            if not is_safe_topic_candidate(raw, max_len=cfg.topic_max_len):
                continue
            text = RECENT_TOPIC_TEMPLATE % raw.strip()
            if is_safe_topic_candidate(text, max_len=max(cfg.topic_max_len + 20, 60)):
                add(text)
                break

    # 4) 通用兜底
    for text in FALLBACK_TOPICS:
        if len(topics) >= target:
            break
        add(text)

    return topics[:target]


__all__ = ["FALLBACK_TOPICS", "suggest_topics"]
