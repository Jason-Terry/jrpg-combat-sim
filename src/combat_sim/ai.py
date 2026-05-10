"""Enemy AI — target selection and action choice.

Uses DSL rules when defined on the actor, falls back to default
random behavior otherwise.
"""

from __future__ import annotations
import random
from .models import Combatant, Skill, SkillTarget, CombatState
from .ai_dsl import DSLEvaluator


class EnemyAI:
    """Decides what an enemy combatant does on their turn."""

    def __init__(self, state: CombatState):
        self.state = state
        # Create DSL evaluators for enemies that have AI rules
        self._evaluators: dict[str, DSLEvaluator] = {}
        for c in state.enemies:
            if c.ai_rules:
                self._evaluators[c.name] = DSLEvaluator(c.ai_rules, state)

    def choose_action(self, actor: Combatant) -> tuple[Skill, list[Combatant]]:
        """Pick a skill and targets for an enemy actor."""
        # Try DSL first
        evaluator = self._evaluators.get(actor.name)
        if evaluator:
            result = evaluator.choose_action(actor)
            if result:
                return result

        # Fallback: default random behavior
        return self._default_action(actor)

    def _default_action(self, actor: Combatant) -> tuple[Skill, list[Combatant]]:
        """Original random AI as fallback."""
        from .engine import CombatEngine
        engine = CombatEngine(self.state)

        usable = []
        for s in actor.skills:
            targets = engine.get_valid_targets(actor, s)
            if targets:
                usable.append(s)

        if not usable:
            return actor.idle_skill, [actor]

        skill = self._pick_skill(usable)
        targets = self._pick_targets(actor, skill)

        if not targets:
            return actor.idle_skill, [actor]

        return skill, targets

    def _pick_skill(self, usable: list[Skill]) -> Skill:
        damage_skills = [s for s in usable
                         if s.skill_type.value in ("physical", "recall")]
        if damage_skills and random.random() < 0.7:
            return random.choice(damage_skills)
        return random.choice(usable)

    def _pick_targets(self, actor: Combatant, skill: Skill) -> list[Combatant]:
        allies = self.state.alive_enemies
        foes = self.state.alive_party
        match skill.target:
            case SkillTarget.SINGLE_ENEMY:
                return [self._aggro_pick(foes)] if foes else []
            case SkillTarget.ALL_ENEMIES:
                return foes
            case SkillTarget.SELF:
                return [actor]
            case SkillTarget.SINGLE_ALLY:
                return [random.choice(allies)] if allies else []
            case SkillTarget.SINGLE_ALLY_OTHER:
                pool = [a for a in allies if a is not actor]
                return [random.choice(pool)] if pool else []
            case SkillTarget.ALL_ALLIES:
                return allies
            case SkillTarget.ALL_ALLIES_OTHER:
                return [a for a in allies if a is not actor]
            case SkillTarget.EVERYONE:
                return [c for c in self.state.all_combatants if c.is_alive]
            case SkillTarget.EVERYONE_ELSE:
                return [c for c in self.state.all_combatants if c.is_alive and c is not actor]
        return []

    def _aggro_pick(self, targets: list[Combatant]) -> Combatant:
        weights = [max(1, t.stats.presence) for t in targets]
        return random.choices(targets, weights=weights, k=1)[0]
