"""Pure data models for the IMO combat system.

No game logic, no formulas, no side effects. Just data structures.
All math lives in formulas.py. All behavior lives in engine.py / game.py.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from .status import StatusTracker


class Side(Enum):
    PARTY = "party"
    ENEMY = "enemy"


class SkillTarget(Enum):
    SINGLE_ENEMY = "single_enemy"
    ALL_ENEMIES = "all_enemies"
    SELF = "self"
    SINGLE_ALLY = "single_ally"
    SINGLE_ALLY_OTHER = "single_ally_other"
    ALL_ALLIES = "all_allies"
    ALL_ALLIES_OTHER = "all_allies_other"
    EVERYONE = "everyone"
    EVERYONE_ELSE = "everyone_else"


class SkillType(Enum):
    PHYSICAL = "physical"
    RECALL = "recall"
    HEAL = "heal"
    BUFF = "buff"
    DEBUFF = "debuff"


@dataclass
class Skill:
    name: str
    skill_type: SkillType
    target: SkillTarget
    multiplier: float
    delay: int
    memoriam_cost: int = 0
    resonance_gain: float = 0.0
    description: str = ""
    is_archive: bool = False
    delay_push: int = 0
    buff_stats: dict[str, int] | None = None
    buff_duration: int = 0
    buff_tier: int = 1


@dataclass
class Stats:
    hp: int
    max_hp: int
    might: int
    vigor: int
    mind: int
    ward: int
    grace: int
    fortune: int
    presence: int

    @classmethod
    def from_dict(cls, d: dict) -> Stats:
        hp = d["hp"]
        return cls(
            hp=hp, max_hp=hp,
            might=d["might"], vigor=d["vigor"],
            mind=d["mind"], ward=d["ward"],
            grace=d["grace"], fortune=d["fortune"],
            presence=d["presence"],
        )

    def get(self, stat_name: str) -> int:
        """Get a stat value by name string."""
        return getattr(self, stat_name, 0)


@dataclass
class ArchiveState:
    """Runtime state for an equipped archive on a combatant."""
    archive_id: str
    name: str
    is_primary: bool
    level: int = 1
    xp: int = 0
    resonance: float = 0.0        # 0-100%
    is_draining: bool = False     # True after Communion, locks archive until 0%
    skills: list[Skill] = field(default_factory=list)  # currently unlocked skills
    max_level: int = 5
    exp_curve: list[int] = field(default_factory=list)
    exp_per_recall: int = 25
    communion_data: dict = field(default_factory=dict)

    @property
    def can_recall(self) -> bool:
        return not self.is_draining

    @property
    def can_commune(self) -> bool:
        return (self.resonance >= 100.0
                and self.level >= self.max_level
                and not self.is_draining)

    def add_xp(self, amount: int) -> bool:
        """Add XP, return True if leveled up."""
        if self.level >= self.max_level:
            return False
        self.xp += amount
        if self.xp >= self.exp_curve[self.level]:
            self.level += 1
            return True
        return False

    def drain_tick(self):
        """Drain 20% resonance per turn after Communion."""
        if self.is_draining:
            self.resonance = max(0.0, self.resonance - 20.0)
            if self.resonance <= 0.0:
                self.is_draining = False


@dataclass
class Combatant:
    name: str
    side: Side
    stats: Stats
    skills: list[Skill] = field(default_factory=list)

    # AI rules (DSL, enemy only — None means use default AI)
    ai_rules: list[dict] | None = None

    # Equipment bonuses (flat stat adds, computed at load)
    equipment_bonuses: dict[str, int] = field(default_factory=dict)

    # Archive state (party only)
    archives: list[ArchiveState] = field(default_factory=list)

    # Combat state
    memoriam: int = 0
    memoriam_max: int = 10
    delay_counter: int = 0
    is_braced: bool = False
    is_alive: bool = True
    communion_turns: int = 0
    communion_archive: ArchiveState | None = None
    statuses: StatusTracker = field(default_factory=StatusTracker)

    # Built-in skills (created in __post_init__)
    brace_skill: Skill | None = field(default=None, init=False)
    idle_skill: Skill | None = field(default=None, init=False)

    def __post_init__(self):
        from .formulas import get_config
        cfg = get_config()
        self.memoriam_max = cfg.memoriam_max
        self.brace_skill = Skill(
            name="Brace",
            skill_type=SkillType.BUFF,
            target=SkillTarget.SELF,
            multiplier=0,
            delay=cfg.brace_delay,
            description="Reduce incoming damage by 75% until next turn.",
        )
        self.idle_skill = Skill(
            name="Idle",
            skill_type=SkillType.BUFF,
            target=SkillTarget.SELF,
            multiplier=0,
            delay=20,
            description="Does nothing.",
        )

    @property
    def is_party(self) -> bool:
        return self.side == Side.PARTY

    def reset_for_new_fight(self):
        """Reset per-fight state. HP and Resonance carry over."""
        self.memoriam = 0
        self.delay_counter = 0
        self.is_braced = False
        self.is_alive = self.stats.hp > 0
        self.communion_turns = 0
        self.communion_archive = None
        self.statuses = StatusTracker()
        # Resonance draining completes between fights
        for archive in self.archives:
            if archive.is_draining:
                archive.is_draining = False
                archive.resonance = 0.0

    def effective_stat(self, stat_name: str) -> int:
        """Get a stat: (base + equipment) * buff multiplier."""
        import math
        base = self.stats.get(stat_name)
        equip = self.equipment_bonuses.get(stat_name, 0)
        multiplier = self.statuses.get_stat_multiplier(stat_name)
        return max(0, math.floor((base + equip) * multiplier))


@dataclass
class CombatState:
    """Full state of a combat encounter."""
    party: list[Combatant] = field(default_factory=list)
    enemies: list[Combatant] = field(default_factory=list)
    turn_number: int = 0
    log: list[str] = field(default_factory=list)

    @property
    def all_combatants(self) -> list[Combatant]:
        return self.party + self.enemies

    @property
    def alive_party(self) -> list[Combatant]:
        return [c for c in self.party if c.is_alive]

    @property
    def alive_enemies(self) -> list[Combatant]:
        return [c for c in self.enemies if c.is_alive]

    @property
    def is_over(self) -> bool:
        return len(self.alive_party) == 0 or len(self.alive_enemies) == 0

    @property
    def party_won(self) -> bool:
        return len(self.alive_enemies) == 0

    def get_turn_order(self, count: int = 8) -> list[Combatant]:
        """Return next N combatants to act, sorted by delay_counter.
        Tiebreaker: party acts before enemies."""
        alive = [c for c in self.all_combatants if c.is_alive]
        alive.sort(key=lambda c: (c.delay_counter, 0 if c.is_party else 1))
        return alive[:count]

    def get_next_actor(self) -> Combatant | None:
        alive = [c for c in self.all_combatants if c.is_alive]
        if not alive:
            return None
        return min(alive, key=lambda c: (c.delay_counter, 0 if c.is_party else 1))

    def advance_time(self):
        """Advance time to the next actor's turn."""
        actor = self.get_next_actor()
        if actor is None:
            return
        elapsed = actor.delay_counter
        if elapsed <= 0:
            elapsed = 0
        for c in self.all_combatants:
            if c.is_alive:
                c.delay_counter -= elapsed
