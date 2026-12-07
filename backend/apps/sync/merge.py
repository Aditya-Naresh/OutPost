"""Field-level merge for updates whose base_version is behind the server.

Each editable field declares a policy:

- CONFLICT: if another user changed the field after base_version and the values differ,
  the field is not applied and is returned as a conflict. Used for status, assignee and
  priority, where last-write-wins would silently overwrite a teammate's decision.
- LAST_WRITE_WINS: the incoming value is applied even if another user changed it. Used
  for free text (title), where the latest edit is the useful one.

Fields nobody else changed since base_version are always applied (auto-merge).
Changes the same user made (for example earlier operations in the same offline queue)
do not count as concurrent edits.
"""

import enum
from dataclasses import dataclass, field
from typing import Any


class MergePolicy(enum.Enum):
    CONFLICT = "conflict"
    LAST_WRITE_WINS = "last_write_wins"


FIELD_POLICIES: dict[str, MergePolicy] = {
    "title": MergePolicy.LAST_WRITE_WINS,
    "status": MergePolicy.CONFLICT,
    "priority": MergePolicy.CONFLICT,
    "assignee_id": MergePolicy.CONFLICT,
}


@dataclass
class MergeResult:
    apply: dict[str, Any] = field(default_factory=dict)
    conflicts: list[dict[str, Any]] = field(default_factory=list)


def _comparable(value: Any) -> Any:
    return None if value is None else str(value)


def merge_patch(
    *,
    patch: dict[str, Any],
    current: dict[str, Any],
    base_version: int,
    server_version: int,
    changed_by_others: set[str],
) -> MergeResult:
    """Decide, field by field, what to apply and what to return as a conflict.

    patch and current are keyed by attribute name with cleaned values. A field whose
    incoming value equals the server value is neither applied nor a conflict.
    """
    result = MergeResult()
    stale = base_version < server_version
    for name, incoming in patch.items():
        if _comparable(incoming) == _comparable(current.get(name)):
            continue
        policy = FIELD_POLICIES[name]
        if stale and name in changed_by_others and policy is MergePolicy.CONFLICT:
            result.conflicts.append({
                "field": name,
                "base_version": base_version,
                "server_version": server_version,
                "server_value": _comparable(current.get(name)),
                "local_value": _comparable(incoming),
            })
        else:
            result.apply[name] = incoming
    return result
