"""Combat engine — action resolution and state mutation.

Uses formulas.py for all math. Emits events via EventBus.
Does NOT handle turn flow or player input — that's game.py's job.
"""

from __future__ import annotations
from .models import Combatant, CombatState, Skill, SkillType, SkillTarget
from .events import EventBus
from . import formulas


class CombatEngine:
    """Resolves combat actions and mutates state."""

    def __init__(self, state: CombatState, events: EventBus | None = None):
        self.state = state
        self.events = events or EventBus()

    def initialize_delays(self):
        """Set initial delay counters based on Grace."""
        import random
        cfg = formulas.get_config()
        for c in self.state.all_combatants:
            base = formulas.calc_base_delay(c.effective_stat("grace"))
            variance = random.randint(-cfg.delay_variance, cfg.delay_variance)
            c.delay_counter = base + variance

    def get_available_actions(self, actor: Combatant) -> list[Skill]:
        """Return skills the actor can use right now.

        For party members: personal skills + affordable archive Recall skills + Brace.
        During Communion: communion archive skills (free) + other archive Recalls.
        Personal skills locked during Communion.
        """
        actions = []

        if not actor.is_party:
            for skill in actor.skills:
                actions.append(skill)
            return actions

        # Communion: personal skills locked, communion archive skills are free
        in_communion = actor.communion_turns > 0 and actor.communion_archive is not None

        if not in_communion:
            # Personal (martial) skills — always available
            for skill in actor.skills:
                actions.append(skill)

        # Archive Recall skills
        for archive in actor.archives:
            if not archive.can_recall:
                continue
            for skill in archive.skills:
                if in_communion and archive is actor.communion_archive:
                    # Communion: this archive's skills are free
                    actions.append(skill)
                elif actor.memoriam >= skill.memoriam_cost:
                    actions.append(skill)

        if not in_communion:
            actions.append(actor.brace_skill)

        return actions

    def get_valid_targets(self, actor: Combatant, skill: Skill) -> list[Combatant]:
        """Return valid targets for a skill."""
        allies = (self.state.alive_party if actor.is_party
                  else self.state.alive_enemies)
        foes = (self.state.alive_enemies if actor.is_party
                else self.state.alive_party)
        match skill.target:
            case SkillTarget.SINGLE_ENEMY:
                return foes
            case SkillTarget.ALL_ENEMIES:
                return foes
            case SkillTarget.SELF:
                return [actor]
            case SkillTarget.SINGLE_ALLY:
                return allies
            case SkillTarget.SINGLE_ALLY_OTHER:
                return [a for a in allies if a is not actor]
            case SkillTarget.ALL_ALLIES:
                return allies
            case SkillTarget.ALL_ALLIES_OTHER:
                return [a for a in allies if a is not actor]
            case SkillTarget.EVERYONE:
                return [c for c in self.state.all_combatants if c.is_alive]
            case SkillTarget.EVERYONE_ELSE:
                return [c for c in self.state.all_combatants if c.is_alive and c is not actor]
        return []

    def execute_action(self, actor: Combatant, skill: Skill,
                       targets: list[Combatant]) -> list[str]:
        """Execute a skill. Returns log messages. Mutates state."""
        messages = []

        # Clear brace from previous turn
        actor.is_braced = False

        # Emit action event
        self.events.emit("action_chosen", actor=actor, skill=skill, targets=targets)

        # Check if this is a Communion-free skill (no Memoriam cost during Communion)
        in_communion = actor.communion_turns > 0 and actor.communion_archive is not None
        is_communion_free = (in_communion and skill.is_archive
                             and any(skill in a.skills for a in actor.archives
                                     if a is actor.communion_archive))

        # Spend memoriam if needed (party only, skip if Communion-free)
        if actor.is_party and skill.memoriam_cost > 0 and not is_communion_free:
            if actor.memoriam < skill.memoriam_cost:
                messages.append(f"{actor.name} doesn't have enough Memoriam!")
                return messages
            actor.memoriam -= skill.memoriam_cost
            self.events.emit("memoriam_spent", combatant=actor,
                             amount=skill.memoriam_cost, new_total=actor.memoriam)

        # Resolve by skill type
        match skill.skill_type:
            case SkillType.PHYSICAL:
                messages.extend(self._resolve_physical(actor, skill, targets))
            case SkillType.RECALL:
                messages.extend(self._resolve_recall(actor, skill, targets))
            case SkillType.HEAL:
                messages.extend(self._resolve_heal(actor, skill, targets))
            case SkillType.BUFF:
                messages.extend(self._resolve_buff(actor, skill, targets))
            case SkillType.DEBUFF:
                messages.extend(self._resolve_debuff(actor, skill, targets))

        # Gain memoriam from acting (party only, non-archive skills)
        if actor.is_party and not skill.is_archive:
            gain = formulas.calc_memoriam_gain_action()
            actor.memoriam = formulas.clamp_memoriam(actor.memoriam + gain)
            self.events.emit("memoriam_gained", combatant=actor,
                             amount=gain, new_total=actor.memoriam)
            messages.append(
                f"  {actor.name} Memoriam: {actor.memoriam}/{actor.memoriam_max}"
            )

        # Archive XP and Resonance from Recall (party only)
        if actor.is_party and skill.is_archive:
            source_archive = self._find_skill_archive(actor, skill)
            if source_archive and not is_communion_free:
                # Gain Resonance
                source_archive.resonance = min(100.0, source_archive.resonance + 20.0)
                messages.append(
                    f"  Resonance ({source_archive.name}): {source_archive.resonance:.0f}%"
                )
                # Gain XP
                leveled = source_archive.add_xp(source_archive.exp_per_recall)
                if leveled:
                    # Refresh unlocked skills
                    from .config import load_archive, resolve_archive_skills
                    archive_data = load_archive(source_archive.archive_id)
                    source_archive.skills = resolve_archive_skills(
                        archive_data, source_archive.level
                    )
                    messages.append(
                        f"  {source_archive.name} leveled up to L{source_archive.level}!"
                    )
                    if source_archive.level >= source_archive.max_level:
                        messages.append(
                            f"  {source_archive.name} is fully awakened! Communion available."
                        )

        # Apply delay
        delay = formulas.calc_action_delay(
            actor.effective_stat("grace"), skill.delay
        )
        actor.delay_counter = delay

        # Tick status effects at end of turn
        expired = actor.statuses.tick_all()
        for e in expired:
            self.events.emit("status_expired", target=actor, status=e)

        # Tick Communion duration
        if actor.communion_turns > 0:
            actor.communion_turns -= 1
            if actor.communion_turns == 0:
                messages.extend(self._end_communion(actor))

        # Tick archive Resonance drain
        for archive in actor.archives:
            if archive.is_draining:
                old_res = archive.resonance
                archive.drain_tick()
                if old_res > 0 and archive.resonance <= 0:
                    messages.append(
                        f"  {archive.name} is available again."
                    )

        return messages

    def _find_skill_archive(self, actor: Combatant, skill: Skill):
        """Find which ArchiveState contains a given skill."""
        for archive in actor.archives:
            if skill in archive.skills:
                return archive
        return None

    def get_communable_archives(self, actor: Combatant) -> list:
        """Return archives that can be communed with right now."""
        if actor.memoriam < 5:
            return []
        return [a for a in actor.archives if a.can_commune]

    def start_communion(self, actor: Combatant, archive) -> list[str]:
        """Start Communion with an archive. Costs 5 Memoriam."""
        from .status import StatusEffect, StatusType, BUFF_TIER_MULTIPLIERS
        messages = []

        # Spend Memoriam
        actor.memoriam -= 5
        messages.append(
            f"{actor.name} enters Communion with {archive.name}!"
        )

        # Set Communion state
        actor.communion_turns = archive.communion_data.get("duration", 3)
        actor.communion_archive = archive

        # Apply Communion buffs
        comm_buffs = archive.communion_data.get("buffs", {})
        if comm_buffs:
            for stat_name, tier_count in comm_buffs.items():
                for _ in range(tier_count):
                    effect = StatusEffect(
                        name=f"Communion: {archive.name}",
                        status_type=StatusType.BUFF,
                        duration=actor.communion_turns,
                        affected_stats=[stat_name],
                    )
                    actor.statuses.add(effect)
            stat_parts = []
            for stat_name, tier_count in comm_buffs.items():
                tier = actor.statuses.get_buff_tier(
                    f"Communion: {archive.name}", stat_name
                )
                mult = BUFF_TIER_MULTIPLIERS.get(tier, 2.0)
                stat_parts.append(f"{stat_name.upper()} T{tier} (x{mult})")
            messages.append(f"  Buffs: {', '.join(stat_parts)}")
            messages.append(
                f"  Personal skills locked for {actor.communion_turns} turns."
            )
            messages.append(
                f"  All {archive.name} skills are free!"
            )

        # Apply delay (use a standard delay for the Communion action)
        delay = formulas.calc_action_delay(actor.effective_stat("grace"), 30)
        actor.delay_counter = delay

        self.events.emit("communion_started", combatant=actor,
                         archive=archive.name)
        return messages

    def _end_communion(self, actor: Combatant) -> list[str]:
        """End Communion state, start Resonance drain."""
        messages = []
        archive = actor.communion_archive
        if archive:
            archive.is_draining = True
            messages.append(
                f"  Communion with {archive.name} has ended. "
                f"Archive is locked until Resonance drains."
            )
        actor.communion_archive = None
        return messages

    def _resolve_physical(self, actor: Combatant, skill: Skill,
                          targets: list[Combatant]) -> list[str]:
        messages = []
        for target in targets:
            raw = formulas.calc_physical_damage(
                actor.effective_stat("might"),
                target.effective_stat("vigor"),
                skill.multiplier,
            )
            actual = self._apply_damage(target, raw, actor, skill)
            messages.append(
                f"{actor.name} uses {skill.name} on {target.name} "
                f"for {actual} damage! "
                f"({target.name} HP: {target.stats.hp}/{target.stats.max_hp})"
            )
            if not target.is_alive:
                messages.append(f"  {target.name} is defeated!")
            elif skill.delay_push > 0:
                target.delay_counter += skill.delay_push
                messages.append(
                    f"  {target.name} is knocked back! (+{skill.delay_push} delay)"
                )
        return messages

    def _resolve_recall(self, actor: Combatant, skill: Skill,
                        targets: list[Combatant]) -> list[str]:
        messages = []
        for target in targets:
            raw = formulas.calc_recall_damage(
                actor.effective_stat("mind"),
                target.effective_stat("ward"),
                skill.multiplier,
            )
            actual = self._apply_damage(target, raw, actor, skill)
            messages.append(
                f"{actor.name} recalls {skill.name} on {target.name} "
                f"for {actual} damage! "
                f"({target.name} HP: {target.stats.hp}/{target.stats.max_hp})"
            )
            if not target.is_alive:
                messages.append(f"  {target.name} is defeated!")
        return messages

    def _resolve_heal(self, actor: Combatant, skill: Skill,
                      targets: list[Combatant]) -> list[str]:
        messages = []
        for target in targets:
            heal = formulas.calc_heal(
                actor.effective_stat("mind"), skill.multiplier
            )
            old_hp = target.stats.hp
            target.stats.hp = min(target.stats.max_hp, target.stats.hp + heal)
            actual = target.stats.hp - old_hp
            self.events.emit("healing_done", healer=actor, target=target,
                             amount=actual, skill=skill)
            messages.append(
                f"{actor.name} uses {skill.name} on {target.name}, "
                f"restoring {actual} HP! "
                f"({target.name} HP: {target.stats.hp}/{target.stats.max_hp})"
            )
        return messages

    def _resolve_buff(self, actor: Combatant, skill: Skill,
                      targets: list[Combatant]) -> list[str]:
        from .status import StatusEffect, StatusType, BUFF_TIER_MULTIPLIERS
        messages = []
        if skill.name == "Brace":
            actor.is_braced = True
            self.events.emit("brace_activated", combatant=actor)
            messages.append(
                f"{actor.name} braces! (75% damage reduction until next turn)"
            )
        elif skill.name == "Idle":
            messages.append(f"{actor.name} does nothing.")
        elif skill.buff_stats:
            affected = list(skill.buff_stats.keys()) if isinstance(skill.buff_stats, dict) else skill.buff_stats
            for target in targets:
                # Apply buff_tier stacks
                for _ in range(skill.buff_tier):
                    effect = StatusEffect(
                        name=skill.name,
                        status_type=StatusType.BUFF,
                        duration=skill.buff_duration,
                        affected_stats=affected,
                        description=skill.description,
                    )
                    target.statuses.add(effect)
                # Show tier info
                stat_parts = []
                for stat_name in affected:
                    tier = target.statuses.get_buff_tier(skill.name, stat_name)
                    mult = BUFF_TIER_MULTIPLIERS.get(tier, 2.0)
                    stat_parts.append(f"{stat_name.upper()} T{tier} (x{mult})")
                stat_desc = ", ".join(stat_parts)
                messages.append(
                    f"{actor.name} uses {skill.name} on {target.name}! "
                    f"{stat_desc} for {skill.buff_duration} turns"
                )
                # Apply delay push/pull
                if skill.delay_push != 0:
                    target.delay_counter = max(-1, target.delay_counter + skill.delay_push)
                    if skill.delay_push < 0:
                        messages.append(
                            f"  {target.name} is hastened! ({skill.delay_push} delay)"
                        )
                    else:
                        messages.append(
                            f"  {target.name} is slowed! (+{skill.delay_push} delay)"
                        )
                self.events.emit("status_applied", target=target,
                                 status=effect, source=actor)
        else:
            messages.append(f"{actor.name} uses {skill.name}!")
        return messages

    def _resolve_debuff(self, actor: Combatant, skill: Skill,
                        targets: list[Combatant]) -> list[str]:
        messages = []
        for target in targets:
            messages.append(f"{actor.name} uses {skill.name} on {target.name}!")
        return messages

    def _apply_damage(self, target: Combatant, raw_damage: int,
                      attacker: Combatant, skill: Skill) -> int:
        """Apply damage to target, handling brace. Returns actual damage."""
        if target.is_braced:
            raw_damage = formulas.apply_brace_reduction(raw_damage)

        target.stats.hp = max(0, target.stats.hp - raw_damage)
        if target.stats.hp == 0:
            target.is_alive = False
            self.events.emit("combatant_defeated", combatant=target, killer=attacker)

        # Target gains memoriam and resonance from being hit (party only)
        if target.is_party:
            hit_gain = formulas.calc_memoriam_gain_hit()
            target.memoriam = formulas.clamp_memoriam(target.memoriam + hit_gain)
            self.events.emit("memoriam_gained", combatant=target,
                             amount=hit_gain, new_total=target.memoriam)

            # Resonance gain from taking damage (+5% to all equipped archives)
            for archive in target.archives:
                if archive.can_recall:
                    archive.resonance = min(100.0, archive.resonance + 5.0)

        self.events.emit("damage_dealt", attacker=attacker, target=target,
                         amount=raw_damage, skill=skill)
        self.events.emit("damage_taken", target=target, amount=raw_damage,
                         attacker=attacker)

        return raw_damage
