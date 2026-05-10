"""AI Decision DSL — data-driven enemy behavior.

Reads a rule array from actor JSON and evaluates it each turn.
Rules are checked top to bottom; first match fires.

Rule format:
  {"do": "Skill Name", "if": "condition", "and": "condition2",
   "value": 0.25, "target": "aggro_weighted", "chance": 0.7}

See spec in project docs for full condition/target reference.
"""

from __future__ import annotations
import random
from .models import Combatant, Skill, CombatState


class DSLEvaluator:
    """Evaluates an AI rule array for a single combatant across a combat."""

    def __init__(self, rules: list[dict], state: CombatState):
        self.rules = rules
        self.state = state
        # Track do_once / do_times usage per rule index
        self._use_counts: dict[int, int] = {}

    def choose_action(self, actor: Combatant) -> tuple[Skill, list[Combatant]] | None:
        """Evaluate rules and return (skill, targets) or None if no rule matches."""
        from .engine import CombatEngine
        engine = CombatEngine(self.state)

        for i, rule in enumerate(self.rules):
            # Check do_once / do_times limits
            max_uses = self._get_max_uses(rule)
            if max_uses is not None:
                used = self._use_counts.get(i, 0)
                if used >= max_uses:
                    continue

            # Evaluate conditions
            if not self._check_conditions(rule, actor):
                continue

            # Roll chance
            chance = rule.get("chance", 1.0)
            if random.random() > chance:
                continue

            # Resolve skill
            skill_name = self._get_skill_name(rule)
            skill = self._find_skill(actor, skill_name)
            if skill is None:
                continue

            # Resolve targets
            targets = self._resolve_targets(rule, actor, skill, engine)
            if not targets:
                continue

            # Success — track usage
            if max_uses is not None:
                self._use_counts[i] = self._use_counts.get(i, 0) + 1

            return skill, targets

        return None

    # ---------- rule parsing ----------

    def _get_skill_name(self, rule: dict) -> str:
        if "do" in rule:
            return rule["do"]
        elif "do_once" in rule:
            return rule["do_once"]
        elif "do_times" in rule:
            return rule["do_times"]["skill"]
        return ""

    def _get_max_uses(self, rule: dict) -> int | None:
        if "do_once" in rule:
            return 1
        elif "do_times" in rule:
            return rule["do_times"]["uses"]
        return None

    # ---------- condition evaluation ----------

    def _check_conditions(self, rule: dict, actor: Combatant) -> bool:
        primary = rule.get("if")
        if primary is not None:
            if not self._eval_condition(primary, rule, actor):
                return False

        secondary = rule.get("and")
        if secondary is not None:
            if not self._eval_condition(secondary, rule, actor):
                return False

        return True

    def _eval_condition(self, condition: str, rule: dict, actor: Combatant) -> bool:
        value = rule.get("value")
        allies = [c for c in self.state.alive_enemies if c is not actor]
        foes = self.state.alive_party

        match condition:
            case "allies_alive":
                return len(allies) > 0

            case "no_allies":
                return len(allies) == 0

            case "allies_count_below":
                return len(allies) < (value or 1)

            case "hp_below":
                return (actor.stats.hp / actor.stats.max_hp) < (value or 0.5)

            case "hp_above":
                return (actor.stats.hp / actor.stats.max_hp) > (value or 0.5)

            case "target_hp_below":
                threshold = value or 0.5
                return any(
                    (c.stats.hp / c.stats.max_hp) < threshold for c in foes
                )

            case "no_active_buff_on_allies":
                skill_name = self._get_skill_name(rule)
                for ally in allies:
                    if ally.statuses.has(skill_name):
                        return False
                return True

            case "buff_active_on_self":
                buff_name = value if isinstance(value, str) else self._get_skill_name(rule)
                return actor.statuses.has(buff_name)

            case "no_buff_on_self":
                buff_name = value if isinstance(value, str) else self._get_skill_name(rule)
                return not actor.statuses.has(buff_name)

            case "turn_number_above":
                return self.state.turn_number > (value or 0)

            case "turn_number_below":
                return self.state.turn_number < (value or 999)

        return False

    # ---------- skill resolution ----------

    def _find_skill(self, actor: Combatant, skill_name: str) -> Skill | None:
        for skill in actor.skills:
            if skill.name == skill_name:
                return skill
        return None

    # ---------- target resolution ----------

    def _resolve_targets(self, rule: dict, actor: Combatant,
                         skill: Skill, engine) -> list[Combatant]:
        """Resolve targets using the DSL selector, falling back to skill target type."""
        selector = rule.get("target")

        if selector:
            targets = self._select_targets(selector, actor, skill, engine)
            if targets:
                return targets

        # Fallback: use the skill's built-in target type
        valid = engine.get_valid_targets(actor, skill)
        if not valid:
            return []

        # For single-target skills, pick one from valid targets
        from .models import SkillTarget
        if skill.target in (SkillTarget.SINGLE_ENEMY, SkillTarget.SINGLE_ALLY,
                            SkillTarget.SINGLE_ALLY_OTHER):
            return [random.choice(valid)]
        return valid

    def _select_targets(self, selector: str, actor: Combatant,
                        skill: Skill, engine) -> list[Combatant]:
        allies_all = (self.state.alive_party if actor.is_party
                      else self.state.alive_enemies)
        foes = (self.state.alive_enemies if actor.is_party
                else self.state.alive_party)

        match selector:
            case "aggro_weighted":
                if not foes:
                    return []
                weights = [max(1, t.stats.presence) for t in foes]
                return [random.choices(foes, weights=weights, k=1)[0]]

            case "lowest_hp_enemy":
                if not foes:
                    return []
                return [min(foes, key=lambda c: c.stats.hp)]

            case "highest_hp_enemy":
                if not foes:
                    return []
                return [max(foes, key=lambda c: c.stats.hp)]

            case "lowest_hp_ally" | "weakest_ally":
                if not allies_all:
                    return []
                return [min(allies_all, key=lambda c: c.stats.hp)]

            case "random_ally":
                if not allies_all:
                    return []
                return [random.choice(allies_all)]

            case "random_ally_other":
                pool = [a for a in allies_all if a is not actor]
                if not pool:
                    return []
                return [random.choice(pool)]

            case "self":
                return [actor]

        return []
