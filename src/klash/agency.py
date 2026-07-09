"""Single choke point controlling whether klash may act on its own.

Every level implemented today returns False from can_auto_execute(). Raising
the level unlocks nothing by itself — new autonomous code paths have to be
written and wired through this function explicitly. That's intentional: the
user decides when the agent gets more agency, not the other way around.
"""

from enum import IntEnum


class AgencyLevel(IntEnum):
    SUGGEST_ONLY = 0  # agent analyzes and suggests; user executes manually with confirmation


MAX_IMPLEMENTED_LEVEL = AgencyLevel.SUGGEST_ONLY


def can_auto_execute(level: int) -> bool:
    """Whether the agent may place an order without an explicit, per-order
    user confirmation at the given agency level. Always False in v1."""
    return False


def validate_level(level: int) -> AgencyLevel:
    if level > MAX_IMPLEMENTED_LEVEL:
        raise NotImplementedError(
            f"Agency level {level} is not implemented yet. "
            f"Highest implemented level is {int(MAX_IMPLEMENTED_LEVEL)} "
            f"({AgencyLevel.SUGGEST_ONLY.name}) — all execution requires "
            f"manual confirmation via `klash execute`."
        )
    return AgencyLevel(level)
