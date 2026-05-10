"""Status effect / buff / debuff framework.

Buff system uses percentage-based tiers:
  - Tier = count of active effects with the same name on a stat
  - Each application is a separate entry with its own duration
  - Multipliers: tier 1 = x1.2, tier 2 = x1.5, tier 3 = x1.8, tier 4 = x2.0
  - Multiple different buffs on the same stat multiply together

Example:
  Turn 0: Commanding Shout (might, 4 turns) → tier 1 (x1.2)
  Turn 2: Commanding Shout again (might, 4 turns) → tier 2 (x1.5)
  Turn 4: first expires → tier 1 (x1.2)
  Turn 6: second expires → tier 0 (x1.0)
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum


class StatusType(Enum):
    BUFF = "buff"
    DEBUFF = "debuff"


# Tier multiplier table — tier 0 is implicit (no buff active)
BUFF_TIER_MULTIPLIERS = {
    1: 1.2,
    2: 1.5,
    3: 1.8,
    4: 2.0,
}

MAX_BUFF_TIER = 4


@dataclass
class StatusEffect:
    name: str
    status_type: StatusType
    duration: int                         # turns remaining (-1 = permanent until removed)
    affected_stats: list[str] = field(default_factory=list)  # e.g., ["might", "vigor"]
    description: str = ""

    @property
    def is_expired(self) -> bool:
        return self.duration == 0

    def tick(self):
        """Advance one turn. Call at end of the affected combatant's turn."""
        if self.duration > 0:
            self.duration -= 1


@dataclass
class StatusTracker:
    """Manages active status effects on a combatant."""

    effects: list[StatusEffect] = field(default_factory=list)

    def add(self, effect: StatusEffect):
        """Add a status effect. Same-name buffs stack as separate entries (tier = count)."""
        self.effects.append(effect)

    def remove(self, name: str):
        """Remove all effects with this name."""
        self.effects = [e for e in self.effects if e.name != name]

    def tick_all(self) -> list[StatusEffect]:
        """Tick all effects, return list of expired ones."""
        expired = []
        for e in self.effects:
            e.tick()
            if e.is_expired:
                expired.append(e)
        self.effects = [e for e in self.effects if not e.is_expired]
        return expired

    def has(self, name: str) -> bool:
        return any(e.name == name for e in self.effects)

    def get_buff_tier(self, buff_name: str, stat_name: str) -> int:
        """Get the current tier of a named buff for a specific stat.

        Tier = number of active effects with that name affecting that stat, capped at MAX_BUFF_TIER.
        """
        count = sum(
            1 for e in self.effects
            if e.name == buff_name and stat_name in e.affected_stats
            and e.status_type == StatusType.BUFF
        )
        return min(count, MAX_BUFF_TIER)

    def get_stat_multiplier(self, stat_name: str) -> float:
        """Get the combined multiplier for a stat from all active buffs.

        Groups by buff name → tier per group → multiplier per group → product.
        """
        # Find all unique buff names that affect this stat
        buff_names: set[str] = set()
        for e in self.effects:
            if e.status_type == StatusType.BUFF and stat_name in e.affected_stats:
                buff_names.add(e.name)

        if not buff_names:
            return 1.0

        multiplier = 1.0
        for name in buff_names:
            tier = self.get_buff_tier(name, stat_name)
            if tier > 0:
                multiplier *= BUFF_TIER_MULTIPLIERS.get(tier, 2.0)

        return multiplier

    def get_stat_mod(self, stat_name: str) -> int:
        """Legacy flat stat mod — returns 0 now that buffs are multiplicative."""
        return 0

    def get_active_buffs_summary(self) -> list[tuple[str, list[str], int, int]]:
        """Return summary of active buffs: (name, stats, tier, max_remaining_turns)."""
        buff_groups: dict[str, dict] = {}
        for e in self.effects:
            if e.status_type != StatusType.BUFF:
                continue
            if e.name not in buff_groups:
                buff_groups[e.name] = {
                    "stats": set(e.affected_stats),
                    "count": 0,
                    "max_duration": 0,
                }
            group = buff_groups[e.name]
            group["count"] += 1
            group["max_duration"] = max(group["max_duration"], e.duration)

        result = []
        for name, info in buff_groups.items():
            tier = min(info["count"], MAX_BUFF_TIER)
            mult = BUFF_TIER_MULTIPLIERS.get(tier, 2.0)
            result.append((name, sorted(info["stats"]), tier, info["max_duration"]))
        return result
