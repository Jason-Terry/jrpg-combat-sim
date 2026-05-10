"""All combat math in one place.

Every formula is a pure function that takes stats/config and returns a number.
No side effects, no state mutation. Easy to test, easy to tune.

Config values come from combat_config.json via the CombatConfig object.
"""

from __future__ import annotations
import json
import os
import math


CONFIG_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "configs", "combat_config.json"
)


class CombatConfig:
    """Loaded combat configuration — all tunable constants."""

    def __init__(self, path: str = CONFIG_PATH):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        mem = data["memoriam"]
        self.memoriam_max: int = mem["max"]
        self.memoriam_gain_per_action: int = mem["gain_per_action"]
        self.memoriam_gain_per_hit: int = mem["gain_per_hit_taken"]
        self.communion_cost: int = mem["communion_cost"]

        brace = data["brace"]
        self.brace_damage_mult: float = brace["damage_multiplier"]
        self.brace_delay: int = brace["delay"]

        delay = data["delay"]
        self.delay_base_constant: int = delay["base_constant"]
        self.delay_grace_factor: float = delay["grace_factor"]
        self.delay_floor: int = delay.get("delay_floor", 10)
        self.delay_variance: int = delay["variance"]

        dmg = data["damage"]
        self.def_divisor: int = dmg["def_divisor"]
        self.min_damage: int = dmg["min_damage"]

        comm = data["communion"]
        self.communion_duration: int = comm["duration_turns"]

        res = data["resonance"]
        self.resonance_max: float = res["max_percent"]


# Module-level singleton — loaded once, used everywhere
_config: CombatConfig | None = None


def get_config() -> CombatConfig:
    global _config
    if _config is None:
        _config = CombatConfig()
    return _config


def reload_config():
    """Force reload (useful after editing combat_config.json)."""
    global _config
    _config = CombatConfig()


# ---------- damage ----------

def calc_physical_damage(attacker_might: int, target_vigor: int,
                         multiplier: float) -> int:
    """Physical damage: max(min, (Might - Vigor/divisor) * mult)."""
    cfg = get_config()
    raw = attacker_might - (target_vigor // cfg.def_divisor)
    return max(cfg.min_damage, math.floor(raw * multiplier))


def calc_recall_damage(attacker_mind: int, target_ward: int,
                       multiplier: float) -> int:
    """Recall damage: max(min, (Mind - Ward/divisor) * mult)."""
    cfg = get_config()
    raw = attacker_mind - (target_ward // cfg.def_divisor)
    return max(cfg.min_damage, math.floor(raw * multiplier))


def calc_heal(caster_mind: int, multiplier: float) -> int:
    """Healing: Mind * multiplier. Both personal and archive heals use Mind."""
    return max(1, math.floor(caster_mind * multiplier))


# ---------- brace ----------

def apply_brace_reduction(damage: int) -> int:
    """Reduce damage by brace multiplier."""
    cfg = get_config()
    return max(cfg.min_damage, math.floor(damage * cfg.brace_damage_mult))


# ---------- delay ----------

def calc_base_delay(grace: int) -> int:
    """Base delay from Grace stat. Diminishing returns: constant / (1 + grace * factor)."""
    cfg = get_config()
    return max(cfg.delay_floor, math.floor(cfg.delay_base_constant / (1 + grace * cfg.delay_grace_factor)))


def calc_action_delay(grace: int, skill_delay: int) -> int:
    """Total delay after an action: base delay + skill's delay cost."""
    return calc_base_delay(grace) + skill_delay


# ---------- memoriam ----------

def calc_memoriam_gain_action() -> int:
    """Memoriam gained per action taken."""
    return get_config().memoriam_gain_per_action


def calc_memoriam_gain_hit() -> int:
    """Memoriam gained per hit received."""
    return get_config().memoriam_gain_per_hit


def clamp_memoriam(current: int) -> int:
    """Clamp memoriam to max."""
    return min(current, get_config().memoriam_max)
