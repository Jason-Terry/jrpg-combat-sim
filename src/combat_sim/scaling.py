"""Stat scaling — generates ledgers from build plans and computes scaled stats.

Pure functions, no side effects. Used by config.py when building combatants
with a level > 1.

Growth model:
  - Characters have per-stat growth tiers (E through A)
  - Each level-up produces character gains based on tier + level
  - Archive gains are flat per-level, looked up from archive definitions
  - A ledger records what was equipped at each level-up
  - Stats = base + sum(all ledger gains) + equipment

Build plan (sim-only):
  Defines a target level and archive equipment history.
  The sim generates the ledger from this, never stores it.

Ledger format:
  [
    {"level": 2, "entries": [
      {"source": "character"},
      {"source": "archive", "id": "the_warrior", "slot": "primary"}
    ]},
    ...
  ]
"""

from __future__ import annotations
import math

from .config import load_archive


# Growth tier multipliers
TIER_MULTIPLIERS = {
    "E": 0.5,
    "D": 0.8,
    "C": 1.0,
    "B": 1.3,
    "A": 1.7,
}

# Base growth constants (tunable)
# gain = floor(tier_mult * (LINEAR + QUAD * 2 * (level - 1)))
# At L1->L2: tier_mult * LINEAR
# At L50->L51: tier_mult * (LINEAR + QUAD * 98)
# These produce moderate early growth that accelerates
GROWTH_LINEAR = 1.5
GROWTH_QUAD = 0.02

# HP uses separate (larger) constants
HP_LINEAR = 8.0
HP_QUAD = 0.08


def calc_character_gain(stat_name: str, tier: str, level: int) -> int:
    """Calculate character growth gain for one stat at one level-up.

    Args:
        stat_name: The stat being calculated
        tier: Growth tier (E through A)
        level: The level being gained (e.g., 2 means leveling from 1 to 2)
    """
    mult = TIER_MULTIPLIERS.get(tier, 1.0)
    if stat_name == "hp":
        linear, quad = HP_LINEAR, HP_QUAD
    else:
        linear, quad = GROWTH_LINEAR, GROWTH_QUAD
    raw = mult * (linear + quad * 2 * (level - 1))
    return max(1, math.floor(raw))


def calc_archive_gain(archive_id: str, slot: str) -> dict[str, int]:
    """Look up flat per-level gains from an archive definition.

    Args:
        archive_id: Archive ID to look up
        slot: "primary" or "secondary"

    Returns:
        Dict of stat_name -> gain value
    """
    archive = load_archive(archive_id)
    key = "primary_growth" if slot == "primary" else "secondary_growth"
    return archive.get(key, {})


def generate_ledger(level: int, growth_tiers: dict[str, str],
                    archive_plan: list[dict] | None = None) -> list[dict]:
    """Generate a full ledger from a build plan.

    Args:
        level: Target level (ledger covers L2 through level)
        growth_tiers: Character's per-stat growth tiers {"might": "A", ...}
        archive_plan: List of archive assignments, each with:
            {"archive": "the_warrior", "slot": "primary", "from": 1, "to": 30}
            "from"/"to" are level ranges (inclusive)

    Returns:
        Ledger: list of level-up events
    """
    if archive_plan is None:
        archive_plan = []

    ledger = []
    for lvl in range(2, level + 1):
        entries = [{"source": "character"}]

        for plan in archive_plan:
            if plan.get("from", 1) <= lvl <= plan.get("to", 999):
                entries.append({
                    "source": "archive",
                    "id": plan["archive"],
                    "slot": plan["slot"],
                })

        ledger.append({"level": lvl, "entries": entries})

    return ledger


def compute_stats_from_ledger(base_stats: dict[str, int],
                               growth_tiers: dict[str, str],
                               ledger: list[dict]) -> dict[str, int]:
    """Compute final stats from base + ledger.

    Does NOT include equipment (that's applied separately).

    Args:
        base_stats: Raw L1 stats {"hp": 120, "might": 28, ...}
        growth_tiers: Per-stat growth tiers {"might": "A", ...}
        ledger: List of level-up events

    Returns:
        Computed stats dict
    """
    stats = dict(base_stats)

    for level_up in ledger:
        lvl = level_up["level"]

        for entry in level_up["entries"]:
            if entry["source"] == "character":
                # Character growth
                for stat_name, tier in growth_tiers.items():
                    gain = calc_character_gain(stat_name, tier, lvl)
                    stats[stat_name] = stats.get(stat_name, 0) + gain

            elif entry["source"] == "archive":
                # Archive growth (looked up from definition)
                gains = calc_archive_gain(entry["id"], entry["slot"])
                for stat_name, gain in gains.items():
                    stats[stat_name] = stats.get(stat_name, 0) + gain

    return stats


def compute_level_from_ledger(ledger: list[dict]) -> int:
    """Get the character's level from their ledger."""
    if not ledger:
        return 1
    return max(entry["level"] for entry in ledger)


def preview_stat_at_level(base_stats: dict[str, int],
                          growth_tiers: dict[str, str],
                          level: int,
                          archive_plan: list[dict] | None = None) -> dict[str, int]:
    """Quick preview: generate ledger + compute stats in one call.

    Convenience function for the sim UI.
    """
    ledger = generate_ledger(level, growth_tiers, archive_plan)
    return compute_stats_from_ledger(base_stats, growth_tiers, ledger)
