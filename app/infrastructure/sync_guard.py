"""Safeguards against accidental data loss when terminals return empty or truncated data."""

from dataclasses import dataclass
import logging

log = logging.getLogger(__name__)


class DeletionBlockedError(RuntimeError):
    """Raised when a destructive sync or deletion lacks validation or confirmation."""


@dataclass(frozen=True, slots=True)
class SyncDecision:
    allowed: bool
    block_reason: str | None = None
    warnings: tuple[str, ...] = ()
    suspicious_drop: bool = False
    empty_wipe: bool = False


def evaluate_sync_safety(
    *,
    device_id: str,
    info: dict,
    prev_records: int,
    prev_users: int,
    stored_punches: int = 0,
    stored_employees: int = 0,
    confirmed_reset: bool = False,
) -> SyncDecision:
    """Validate terminal counts against prior state before staging or checkpointing.

    Empty responses or unexpected large drops are treated as potential terminal data loss
    rather than proof that stored records were intentionally deleted.
    """
    cur_records = int(info.get("records", 0))
    cur_users = int(info.get("users", 0))
    expected_records = max(0, int(prev_records))
    expected_users = max(0, int(prev_users), int(stored_employees))
    has_prior_data = expected_records > 0 or expected_users > 0 or stored_punches > 0

    if cur_records < 0 or cur_users < 0:
        reason = (
            f"Invalid negative terminal counts for device {device_id} "
            f"(records={cur_records}, users={cur_users}). Existing records preserved."
        )
        log.warning(reason)
        return SyncDecision(
            allowed=False,
            block_reason=reason,
            warnings=(reason,),
            suspicious_drop=True,
            empty_wipe=False,
        )

    # Guard against complete or single-table wipes when historical data exists.
    if not confirmed_reset and has_prior_data:
        if cur_records == 0 and cur_users == 0:
            reason = (
                f"Blocked empty sync on device {device_id}: terminal returned 0 records and 0 users "
                f"(expected records={expected_records}, users={expected_users}, stored_punches={stored_punches}). "
                "Existing database records preserved."
            )
            log.warning(reason)
            return SyncDecision(
                allowed=False,
                block_reason=reason,
                warnings=(reason,),
                suspicious_drop=True,
                empty_wipe=True,
            )

        if cur_users == 0 and expected_users > 0:
            reason = (
                f"Blocked sync on device {device_id}: terminal returned 0 users "
                f"(previously {expected_users}). Existing employees and records preserved."
            )
            log.warning(reason)
            return SyncDecision(
                allowed=False,
                block_reason=reason,
                warnings=(reason,),
                suspicious_drop=True,
                empty_wipe=True,
            )

        if cur_records == 0 and expected_records > 0:
            reason = (
                f"Blocked empty attendance sync on device {device_id}: terminal returned 0 records "
                f"(previously {expected_records}). Existing attendance records preserved."
            )
            log.warning(reason)
            return SyncDecision(
                allowed=False,
                block_reason=reason,
                warnings=(reason,),
                suspicious_drop=True,
                empty_wipe=True,
            )

        # Severe partial user wipe (>50% user loss when at least 4 users existed):
        # block to prevent mis-mapped UIDs on 8-byte formats or masking partial wipes.
        if 0 < cur_users < expected_users and expected_users >= 4 and cur_users * 2 < expected_users:
            reason = (
                f"Blocked suspicious sync on device {device_id}: user count dropped sharply "
                f"from {expected_users} to {cur_users}. Existing database records preserved."
            )
            log.warning(reason)
            return SyncDecision(
                allowed=False,
                block_reason=reason,
                warnings=(reason,),
                suspicious_drop=True,
                empty_wipe=False,
            )

    warnings: list[str] = []
    suspicious_drop = False

    if 0 < cur_users < expected_users:
        suspicious_drop = True
        msg = (
            f"Suspicious user count drop on device {device_id}: {expected_users} -> {cur_users}. "
            "Existing employees in database preserved."
        )
        log.warning(msg)
        warnings.append(msg)

    if 0 < cur_records < expected_records:
        suspicious_drop = True
        msg = (
            f"Attendance record count dropped on device {device_id}: {expected_records} -> {cur_records}. "
            "Existing database records preserved; only verified new records will be added."
        )
        log.warning(msg)
        warnings.append(msg)

    return SyncDecision(
        allowed=True,
        block_reason=None,
        warnings=tuple(warnings),
        suspicious_drop=suspicious_drop,
        empty_wipe=False,
    )


def require_confirmed_deletion(
    *,
    device_id: str,
    target: str,
    validation_ok: bool,
    confirmed: bool,
) -> None:
    """Block any record deletion unless machine validation and explicit confirmation both pass."""
    if not validation_ok:
        msg = f"Blocked deletion of {target} for device {device_id}: machine response is not validated."
        log.warning(msg)
        raise DeletionBlockedError(msg)
    if not confirmed:
        msg = f"Blocked deletion of {target} for device {device_id}: explicit deletion confirmation required."
        log.warning(msg)
        raise DeletionBlockedError(msg)
