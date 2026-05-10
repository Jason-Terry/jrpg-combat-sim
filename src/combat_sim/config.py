"""Load combat configuration from JSON files.

Resolves skills by ID from configs/skills/, equipment from configs/equipment/,
archives from configs/archives/, actors from configs/actors/.
"""

from __future__ import annotations
import json
import os
from .models import Combatant, Stats, Skill, SkillType, SkillTarget, Side, CombatState, ArchiveState

CONFIG_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "configs")
ACTORS_DIR = os.path.join(CONFIG_DIR, "actors")
PARTY_DIR = os.path.join(ACTORS_DIR, "party")
ENEMY_DIR = os.path.join(ACTORS_DIR, "enemy")
ENCOUNTERS_DIR = os.path.join(CONFIG_DIR, "encounters")
SKILLS_DIR = os.path.join(CONFIG_DIR, "skills")
EQUIPMENT_DIR = os.path.join(CONFIG_DIR, "equipment")
ARCHIVES_DIR = os.path.join(CONFIG_DIR, "archives")

SKILL_TYPE_MAP = {
    "physical": SkillType.PHYSICAL,
    "recall": SkillType.RECALL,
    "heal": SkillType.HEAL,
    "buff": SkillType.BUFF,
    "debuff": SkillType.DEBUFF,
}

TARGET_MAP = {
    "single_enemy": SkillTarget.SINGLE_ENEMY,
    "all_enemies": SkillTarget.ALL_ENEMIES,
    "self": SkillTarget.SELF,
    "single_ally": SkillTarget.SINGLE_ALLY,
    "single_ally_other": SkillTarget.SINGLE_ALLY_OTHER,
    "all_allies": SkillTarget.ALL_ALLIES,
    "all_allies_other": SkillTarget.ALL_ALLIES_OTHER,
    "everyone": SkillTarget.EVERYONE,
    "everyone_else": SkillTarget.EVERYONE_ELSE,
}


def _load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------- Skill loading ----------

def _find_skill_file(skill_id: str) -> str | None:
    """Search all skill subdirectories for a skill by ID."""
    for subdir in ("personal", "archive", "enemy"):
        path = os.path.join(SKILLS_DIR, subdir, f"{skill_id}.json")
        if os.path.isfile(path):
            return path
    # Also check root skills dir
    path = os.path.join(SKILLS_DIR, f"{skill_id}.json")
    if os.path.isfile(path):
        return path
    return None


def _parse_skill_data(d: dict) -> Skill:
    """Parse a skill dict (from file or inline) into a Skill object."""
    return Skill(
        name=d["name"],
        skill_type=SKILL_TYPE_MAP[d["type"]],
        target=TARGET_MAP[d["target"]],
        multiplier=d.get("multiplier", 1.0),
        delay=d.get("delay", 40),
        memoriam_cost=d.get("memoriam_cost", 0),
        resonance_gain=d.get("resonance_gain", 0.0),
        description=d.get("description", ""),
        is_archive=d.get("type") == "recall",
        delay_push=d.get("delay_push", 0),
        buff_stats=d.get("buff_stats", None),
        buff_duration=d.get("buff_duration", 0),
        buff_tier=d.get("buff_tier", 1),
    )


def load_skill(skill_id: str) -> Skill:
    """Load a skill by ID from the skills directory."""
    path = _find_skill_file(skill_id)
    if path is None:
        raise FileNotFoundError(f"Skill not found: {skill_id}")
    data = _load_json(path)
    return _parse_skill_data(data)


def _resolve_skills(skill_refs) -> list[Skill]:
    """Resolve a list of skill references.

    Accepts either:
      - List of string IDs: ["slash", "heavy_strike"]
      - List of inline dicts: [{"name": "Slash", "type": "physical", ...}]
      - Mixed
    """
    skills = []
    for ref in skill_refs:
        if isinstance(ref, str):
            skills.append(load_skill(ref))
        elif isinstance(ref, dict):
            if "skill" in ref:
                # Archive skill reference: {"skill": "power_strike", "unlock_level": 1}
                skills.append(load_skill(ref["skill"]))
            else:
                # Inline skill definition (legacy support)
                skills.append(_parse_skill_data(ref))
    return skills


# ---------- Equipment loading ----------

def _find_equipment_file(equip_id: str) -> str | None:
    """Search equipment subdirectories for an item by ID."""
    for subdir in ("weapons", "armor", "helms", "accessories"):
        path = os.path.join(EQUIPMENT_DIR, subdir, f"{equip_id}.json")
        if os.path.isfile(path):
            return path
    path = os.path.join(EQUIPMENT_DIR, f"{equip_id}.json")
    if os.path.isfile(path):
        return path
    return None


def load_equipment(equip_id: str) -> dict:
    """Load an equipment item by ID."""
    path = _find_equipment_file(equip_id)
    if path is None:
        raise FileNotFoundError(f"Equipment not found: {equip_id}")
    return _load_json(path)


def _resolve_equipment_bonuses(equipment_block: dict | None) -> dict[str, int]:
    """Sum all stat bonuses from equipped items."""
    if not equipment_block:
        return {}
    bonuses: dict[str, int] = {}
    for slot, equip_id in equipment_block.items():
        if equip_id is None:
            continue
        try:
            item = load_equipment(equip_id)
            for stat, value in item.get("stat_bonuses", {}).items():
                bonuses[stat] = bonuses.get(stat, 0) + value
        except FileNotFoundError:
            pass
    return bonuses


def list_equipment(slot: str | None = None) -> list[dict]:
    """List available equipment, optionally filtered by slot."""
    items = []
    for subdir in ("weapons", "armor", "helms", "accessories"):
        dirpath = os.path.join(EQUIPMENT_DIR, subdir)
        if not os.path.isdir(dirpath):
            continue
        for f in sorted(os.listdir(dirpath)):
            if f.endswith(".json"):
                data = _load_json(os.path.join(dirpath, f))
                data["id"] = f[:-5]
                if slot is None or data.get("slot") == slot:
                    items.append(data)
    return items


# ---------- Archive loading ----------

def load_archive(archive_id: str) -> dict:
    """Load an archive definition by ID."""
    path = os.path.join(ARCHIVES_DIR, f"{archive_id}.json")
    return _load_json(path)


def list_archives() -> list[dict]:
    """List all available archives."""
    if not os.path.isdir(ARCHIVES_DIR):
        return []
    archives = []
    for f in sorted(os.listdir(ARCHIVES_DIR)):
        if f.endswith(".json"):
            data = _load_json(os.path.join(ARCHIVES_DIR, f))
            data["id"] = f[:-5]
            archives.append(data)
    return archives


def resolve_archive_skills(archive_data: dict, archive_level: int = 1) -> list[Skill]:
    """Load and return skills unlocked at the given archive level."""
    skills = []
    for entry in archive_data.get("skills", []):
        if entry.get("unlock_level", 1) <= archive_level:
            skill = load_skill(entry["skill"])
            skill.is_archive = True
            skills.append(skill)
    return skills


# ---------- Archive state building ----------

def _build_archive_state(archive_id: str, is_primary: bool,
                         level: int = 1, xp: int = 0,
                         resonance: float = 0.0) -> ArchiveState:
    """Build an ArchiveState from an archive definition."""
    data = load_archive(archive_id)
    skills = resolve_archive_skills(data, level)
    return ArchiveState(
        archive_id=archive_id,
        name=data["name"],
        is_primary=is_primary,
        level=level,
        xp=xp,
        resonance=resonance,
        skills=skills,
        max_level=data.get("max_level", 5),
        exp_curve=data.get("exp_curve", [0, 100, 300, 600, 1000]),
        exp_per_recall=data.get("exp_per_recall", 25),
        communion_data=data.get("communion", {}),
    )


def _resolve_archives(d: dict) -> list[ArchiveState]:
    """Build ArchiveState list from actor's archives block."""
    archives_block = d.get("archives")
    if not archives_block:
        return []

    result = []
    primary_id = archives_block.get("primary")
    if primary_id:
        result.append(_build_archive_state(primary_id, is_primary=True))

    for sec_id in archives_block.get("secondary", []):
        if sec_id:
            result.append(_build_archive_state(sec_id, is_primary=False))

    return result


# ---------- Actor loading ----------

def _parse_combatant(d: dict, side: Side) -> Combatant:
    """Parse an actor dict into a Combatant.

    If the actor data contains a ledger, computes scaled stats from it.
    """
    base_stats = d["stats"]
    growth_tiers = d.get("growth")
    ledger = d.get("ledger")

    if ledger and growth_tiers:
        from .scaling import compute_stats_from_ledger
        scaled = compute_stats_from_ledger(base_stats, growth_tiers, ledger)
        stats = Stats.from_dict(scaled)
    else:
        stats = Stats.from_dict(base_stats)

    # Resolve skills (ID references or inline)
    skill_refs = d.get("skills", [])
    skills = _resolve_skills(skill_refs)

    # Resolve equipment bonuses
    equipment_block = d.get("equipment", None)
    equip_bonuses = _resolve_equipment_bonuses(equipment_block)

    # AI rules
    ai_rules = d.get("ai", None)

    # Resolve archives (party only)
    archives = _resolve_archives(d) if side == Side.PARTY else []

    combatant = Combatant(
        name=d["name"],
        side=side,
        stats=stats,
        skills=skills,
        ai_rules=ai_rules,
        archives=archives,
    )

    # Store equipment bonuses on the combatant
    combatant.equipment_bonuses = equip_bonuses

    # Apply HP bonus from equipment
    hp_bonus = equip_bonuses.get("hp", 0)
    if hp_bonus > 0:
        combatant.stats.max_hp += hp_bonus
        combatant.stats.hp += hp_bonus

    return combatant


# ---------- Listing ----------

def list_party_actors() -> list[str]:
    if not os.path.isdir(PARTY_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(PARTY_DIR) if f.endswith(".json"))


def list_enemy_actors() -> list[str]:
    if not os.path.isdir(ENEMY_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(ENEMY_DIR) if f.endswith(".json"))


def list_encounters() -> list[dict]:
    if not os.path.isdir(ENCOUNTERS_DIR):
        return []
    encounters = []
    for f in sorted(os.listdir(ENCOUNTERS_DIR)):
        if f.endswith(".json"):
            path = os.path.join(ENCOUNTERS_DIR, f)
            data = _load_json(path)
            data["id"] = f[:-5]
            encounters.append(data)
    return encounters


def load_party_actor(actor_id: str) -> dict:
    path = os.path.join(PARTY_DIR, f"{actor_id}.json")
    return _load_json(path)


def load_enemy_actor(actor_id: str) -> dict:
    path = os.path.join(ENEMY_DIR, f"{actor_id}.json")
    return _load_json(path)


def load_encounter(encounter_id: str) -> dict:
    path = os.path.join(ENCOUNTERS_DIR, f"{encounter_id}.json")
    return _load_json(path)


# ---------- Combat building ----------

def build_combat(party_ids: list[str], encounter_id: str,
                  actor_overrides: dict[str, dict] | None = None) -> CombatState:
    """Build a CombatState from party actor IDs and an encounter ID.

    Actor overrides may contain ledger data for scaling.
    """
    party = []
    for actor_id in party_ids:
        if actor_overrides and actor_id in actor_overrides:
            data = actor_overrides[actor_id]
        else:
            data = load_party_actor(actor_id)
        party.append(_parse_combatant(data, Side.PARTY))

    encounter = load_encounter(encounter_id)
    enemy_ids = encounter["enemies"]

    name_counts: dict[str, int] = {}
    for eid in enemy_ids:
        name_counts[eid] = name_counts.get(eid, 0) + 1

    name_indices: dict[str, int] = {}
    enemies = []
    for eid in enemy_ids:
        data = load_enemy_actor(eid)
        combatant = _parse_combatant(data, Side.ENEMY)

        if name_counts[eid] > 1:
            name_indices[eid] = name_indices.get(eid, 0) + 1
            suffix = chr(64 + name_indices[eid])
            combatant.name = f"{combatant.name} {suffix}"

        enemies.append(combatant)

    return CombatState(party=party, enemies=enemies)
