"""对外文案的安全检查（理由 / 话题 / 画像摘要）。

对应 algorithm-spec.md 第 11 节与计划书 6.9 / 6.10：
- 不出现分数、百分比、算法结论、对他人的定性；
- 不出现敏感维度内容（信仰、健康、政治倾向等）；
- 文案必须温和、不惩罚；互补只能说「可能的互补点」。
"""
import re
from typing import Iterable, Tuple

# 任何对外生成的文本（理由 / 话题 / 公开摘要）都不得包含这些内容。
FORBIDDEN_PUBLIC_TERMS: Tuple[str, ...] = (
    "分数",
    "打分",
    "评分",
    "匹配度",
    "匹配分",
    "契合度",
    "相关性",
    "百分比",
    "%",
    "算法认为",
    "算法认定",
    "系统觉得",
    "系统认为",
    "你们不合适",
    "不合适",
    "匹配失败",
    "排行榜",
    "信仰",
    "宗教",
    "政治",
    "党派",
    "健康",
    "疾病",
    "病史",
    "性取向",
    "性倾向",
    "收入",
    "工资",
    "学历",
    "存款",
    "抑郁",
    "焦虑症",
    "诊断",
    "人格类型",
    "你是哪种人",
    "TA 是一个",
    "TA是一个",
)

# 话题候选来自第三方模型时的额外过滤词（更严格，宁可换一个话题）。
TOPIC_FILTER_TERMS: Tuple[str, ...] = FORBIDDEN_PUBLIC_TERMS + (
    "自杀",
    "自残",
    "毒品",
    "赌博",
    "色情",
    "裸聊",
    "约炮",
    "家暴",
    "隐私",
    "手机号",
    "身份证",
    "住址",
    "密码",
    "政治立场",
    "宗教信仰",
)


class UnsafePublicTextError(ValueError):
    """对外文案触及红线时抛出。"""


def _has_digit(text: str) -> bool:
    return bool(re.search(r"\d", text))


def public_text_problems(text: str, *, allow_digits: bool = False) -> Tuple[str, ...]:
    problems = []
    if not isinstance(text, str):
        return ("not_a_string",)
    stripped = text.strip()
    if not stripped:
        problems.append("empty")
    if not allow_digits and _has_digit(stripped):
        problems.append("contains_digit")
    if "\n" in stripped or "\r" in stripped:
        problems.append("contains_newline")
    for term in FORBIDDEN_PUBLIC_TERMS:
        if term in stripped:
            problems.append("forbidden_term:%s" % term)
    if "一个更" in stripped and "可能" not in stripped and "不太一样" not in stripped:
        # 仅作提醒：避免把互补 / 差异写成确定性结论；不直接拒绝模板外文本。
        pass
    return tuple(problems)


def ensure_safe_public_text(text: str, *, allow_digits: bool = False) -> str:
    problems = public_text_problems(text, allow_digits=allow_digits)
    if problems:
        raise UnsafePublicTextError("unsafe public text (%s): %r" % (", ".join(problems), text))
    return text


def is_safe_topic_candidate(text: str, *, max_len: int = 40) -> bool:
    if not isinstance(text, str):
        return False
    stripped = text.strip()
    if not stripped or len(stripped) > max_len:
        return False
    if "\n" in stripped or "\r" in stripped:
        return False
    if _has_digit(stripped):
        return False
    for term in TOPIC_FILTER_TERMS:
        if term in stripped:
            return False
    return True


def find_forbidden_text(texts: Iterable[str]) -> Tuple[str, ...]:
    """测试辅助：返回不合法文本列表。"""
    bad = []
    for text in texts:
        if public_text_problems(text):
            bad.append(text)
    return tuple(bad)


__all__ = [
    "FORBIDDEN_PUBLIC_TERMS",
    "TOPIC_FILTER_TERMS",
    "UnsafePublicTextError",
    "ensure_safe_public_text",
    "find_forbidden_text",
    "is_safe_topic_candidate",
    "public_text_problems",
]
