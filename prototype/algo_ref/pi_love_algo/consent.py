"""按对话的匹配同意（参考实现）。

对应 algorithm-spec.md 第 7.2 节、计划书 2.3 / 2.4 / 6.10、data-model 门控口径：

- 同意按对话、按用户记录；双方都 granted 才 effective。
- effective_since = max(两人 granted_at)；只有 created_at >= effective_since 的消息可被抽取 / 计行为。
- 任一方撤回：effective=False；后续结算冻结该对话动态、不新增 / 不更新派生；
  已生成派生保留、不删除、不回溯。
- 重新同意：产生新的 granted_at（撤回期间的消息不补算）。
- 加好友确认与匹配同意是两套独立状态，本模块只处理匹配同意。
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Optional, Sequence, Tuple

CONSENT_NONE = "none"
CONSENT_GRANTED = "granted"
CONSENT_REVOKED = "revoked"
CONSENT_STATUSES: Tuple[str, ...] = (CONSENT_NONE, CONSENT_GRANTED, CONSENT_REVOKED)


@dataclass(frozen=True)
class ConsentRecord:
    user_id: str
    status: str = CONSENT_NONE
    granted_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        if self.status not in CONSENT_STATUSES:
            raise ValueError("invalid consent status: %r" % (self.status,))


@dataclass(frozen=True)
class ConsentStatus:
    effective: bool
    revoked: bool
    since: Optional[datetime]
    reason: str  # effective | no_consent | not_yet_granted | revoked


def effective_consent(
    user_ids: Sequence[str],
    consents: Mapping[str, ConsentRecord],
    now: datetime,
) -> ConsentStatus:
    """按读取时的同意快照判断是否有效同意。

    时间比较使用 naive/aware 一致的 datetime（参考实现不处理时区转换；
    生产实现应统一到 Asia/Shanghai 或 UTC）。
    """
    records = [consents.get(uid) for uid in user_ids]
    # 任一已撤回 -> 立即冻结（即使另一方尚未同意）
    if any(rec is not None and rec.status == CONSENT_REVOKED for rec in records):
        return ConsentStatus(False, True, None, "revoked")
    if len(records) < 2 or any(rec is None for rec in records):
        return ConsentStatus(False, False, None, "no_consent")
    for rec in records:
        if rec.status != CONSENT_GRANTED or rec.granted_at is None:
            return ConsentStatus(False, False, None, "no_consent")
    if any(rec.granted_at > now for rec in records):  # type: ignore[operator]
        return ConsentStatus(False, False, None, "not_yet_granted")
    since = max(rec.granted_at for rec in records)  # type: ignore[type-var]
    return ConsentStatus(True, False, since, "effective")


def granted_record(user_id: str, at: datetime) -> ConsentRecord:
    return ConsentRecord(user_id=user_id, status=CONSENT_GRANTED, granted_at=at, revoked_at=None)


def revoked_record(user_id: str, at: datetime, *, previous_granted_at: Optional[datetime] = None) -> ConsentRecord:
    return ConsentRecord(
        user_id=user_id,
        status=CONSENT_REVOKED,
        granted_at=previous_granted_at,
        revoked_at=at,
    )


__all__ = [
    "CONSENT_GRANTED",
    "CONSENT_NONE",
    "CONSENT_REVOKED",
    "CONSENT_STATUSES",
    "ConsentRecord",
    "ConsentStatus",
    "effective_consent",
    "granted_record",
    "revoked_record",
]
