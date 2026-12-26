"""测试公共辅助（固定样例读取、画像 / 消息 / 抽取构造器）。"""
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from pi_love_algo.config import AlgoConfig, DEFAULT_CONFIG
from pi_love_algo.consent import ConsentRecord, granted_record, revoked_record
from pi_love_algo.daily_signals import Message
from pi_love_algo.profile import ProfileState
from pi_love_algo.questions import build_initial_profile

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"


def load_fixture(name: str) -> Dict[str, Any]:
    with (FIXTURES / name).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def fixture_profile(user_id: str, day: date = date(2026, 1, 1)):
    fixtures = {"lin": "answers_lin.json", "zhou": "answers_zhou.json"}
    data = load_fixture(fixtures[user_id])
    profile, report = build_initial_profile(user_id, data["answers"], day=day)
    return profile, report


def lin_zhou_profiles(day: date = date(2026, 1, 1)) -> Dict[str, ProfileState]:
    lin, _ = fixture_profile("lin", day)
    zhou, _ = fixture_profile("zhou", day)
    return {"lin": lin, "zhou": zhou}


def at(day: date, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute)


def make_messages(
    conversation_id: str,
    day: date,
    senders: Sequence[str],
    *,
    prefix: str = "msg",
    start_hour: int = 9,
    char_len: int = 24,
    asks: Optional[Iterable[int]] = None,
) -> List[Message]:
    """按 senders 顺序生成当天的消息（时间递增）。"""
    ask_set = set(asks or ())
    messages = []
    for idx, sender in enumerate(senders):
        msg = Message(
            id="%s_%s_%d" % (prefix, day.strftime("%m%d"), idx + 1),
            conversation_id=conversation_id,
            sender_id=sender,
            created_at=datetime(day.year, day.month, day.day, start_hour, idx % 60),
            char_len=char_len,
            is_question=(idx in ask_set),
        )
        messages.append(msg)
    return messages


def extraction(
    observations: Sequence[Dict[str, Any]] = (),
    *,
    engagement: float = 0.75,
    emotional_tone: float = 0.3,
    conflict_risk: float = 0.05,
    topics: Sequence[str] = (),
    evidence_message_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    state: Dict[str, Any] = {
        "engagement": engagement,
        "emotional_tone": emotional_tone,
        "conflict_risk": conflict_risk,
    }
    if evidence_message_ids is not None:
        state["evidence_message_ids"] = list(evidence_message_ids)
    out: Dict[str, Any] = {
        "schema_version": "extraction.v1",
        "observations": list(observations),
        "conversation_state": state,
    }
    if topics:
        out["topics"] = list(topics)
    return out


def observation(
    subject: str,
    dim: str,
    value: float,
    confidence: float,
    message_ids: Sequence[str],
    kind: str,
) -> Dict[str, Any]:
    return {
        "subject_user_id": subject,
        "dimension_key": dim,
        "value": value,
        "confidence": confidence,
        "evidence_message_ids": list(message_ids),
        "kind": kind,
    }


def both_granted(
    u1: str,
    u2: str,
    at_time: datetime,
) -> Dict[str, ConsentRecord]:
    return {
        u1: granted_record(u1, at_time),
        u2: granted_record(u2, at_time),
    }


__all__ = [
    "FIXTURES",
    "at",
    "both_granted",
    "extraction",
    "fixture_profile",
    "lin_zhou_profiles",
    "load_fixture",
    "make_messages",
    "observation",
    "revoked_record",
    "granted_record",
]
