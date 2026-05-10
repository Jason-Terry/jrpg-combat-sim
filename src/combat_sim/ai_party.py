"""Smart party AI for batch simulations.

Separate from enemy AI (ai.py / ai_dsl.py). Only used by batch.py.
Makes reasonable tactical decisions to produce meaningful sim data.

Strategy:
  1. Focus fire: always attack the enemy with lowest HP
  2. Buff before burst: use buffs when no enemy is below 50% HP
  3. Heal when hurt: use heals when any ally is below 30% HP
  4. Prefer high-damage skills when an enemy is low
  5. Use Recall skills when affordable and impactful
"""

from __future__ import annotations
import random
from .models import Combatant, Skill, SkillType, SkillTarget, CombatState
from .engine import CombatEngine


class PartyAI:
    """Tactical AI for party members in batch simulations."""

    def __init__(self, state: CombatState):
        self.state = state
        self.engine = CombatEngine(state)

    def choose_action(self, actor: Combatant) -> tuple[Skill, list[Combatant]]:
        actions = self.engine.get_available_actions(actor)
        if not actions:
            return actor.idle_skill, [actor]

        foes = self.state.alive_enemies
        allies = self.state.alive_party

        # Categorize available skills
        attacks = [s for s in actions if s.skill_type in (SkillType.PHYSICAL, SkillType.RECALL)
                   and s.target in (SkillTarget.SINGLE_ENEMY, SkillTarget.ALL_ENEMIES)]
        heals = [s for s in actions if s.skill_type == SkillType.HEAL]
        buffs = [s for s in actions if s.skill_type == SkillType.BUFF
                 and s.name != "Brace"]

        # Priority 1: Heal if any ally is below 30% HP
        hurt_allies = [a for a in allies if a.stats.hp / a.stats.max_hp < 0.3]
        if hurt_allies and heals:
            heal = max(heals, key=lambda s: s.multiplier)
            target = min(hurt_allies, key=lambda a: a.stats.hp)
            targets = self.engine.get_valid_targets(actor, heal)
            if target in targets:
                return heal, [target]
            elif targets:
                return heal, [targets[0]]

        # Priority 2: Buff if no enemy is below 50% and buffs available
        any_low_enemy = any(e.stats.hp / e.stats.max_hp < 0.5 for e in foes)
        if not any_low_enemy and buffs and not actor.statuses.effects:
            buff = buffs[0]
            targets = self.engine.get_valid_targets(actor, buff)
            if targets:
                # Buff the highest-damage ally
                best = max(targets, key=lambda t: t.effective_stat("might"))
                return buff, [best]

        # Priority 3: Attack — focus fire on lowest HP enemy
        if attacks and foes:
            target = min(foes, key=lambda e: e.stats.hp)

            # Pick best attack skill for the situation
            # If target is low HP, use cheapest skill that can finish them
            for atk in sorted(attacks, key=lambda s: s.delay):
                estimated = self._estimate_damage(actor, atk, target)
                if estimated >= target.stats.hp:
                    targets = self.engine.get_valid_targets(actor, atk)
                    if target in targets:
                        return atk, [target]

            # Otherwise use highest damage skill we can afford
            best_atk = max(attacks, key=lambda s: s.multiplier)
            targets = self.engine.get_valid_targets(actor, best_atk)
            if target in targets:
                return best_atk, [target]
            elif targets:
                return best_atk, [min(targets, key=lambda e: e.stats.hp)]

        # Fallback: pick any usable action
        skill = actions[0]
        targets = self.engine.get_valid_targets(actor, skill)
        if not targets:
            return actor.brace_skill, [actor]
        if skill.target in (SkillTarget.SINGLE_ENEMY, SkillTarget.SINGLE_ALLY,
                            SkillTarget.SINGLE_ALLY_OTHER):
            return skill, [targets[0]]
        return skill, targets

    def _estimate_damage(self, actor: Combatant, skill: Skill,
                         target: Combatant) -> int:
        """Rough damage estimate without actually applying."""
        if skill.skill_type == SkillType.PHYSICAL:
            raw = actor.effective_stat("might") - target.effective_stat("vigor") // 2
        elif skill.skill_type == SkillType.RECALL:
            raw = actor.effective_stat("mind") - target.effective_stat("ward") // 2
        else:
            return 0
        return max(1, int(raw * skill.multiplier))
