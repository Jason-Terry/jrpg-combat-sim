"""Batch combat simulation — run many fights, log results.

Usage: python -m combat_sim.batch [--count N] [--encounter ID] [--party a,b,c] [--level L]

Runs N simulated combats with smart party AI controlling the party,
logs each to a file, and prints detailed statistics.
"""

from __future__ import annotations
import argparse
import sys
import os
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from combat_sim.config import build_combat, list_party_actors, list_encounters, load_party_actor
from combat_sim.game import GameController
from combat_sim.ai_party import PartyAI


class FightStats:
    """Tracks detailed stats for one fight."""

    def __init__(self, party_names: list[str]):
        self.party_names = party_names
        self.hp_start: dict[str, tuple[int, int]] = {}  # name -> (hp, max_hp)
        self.hp_end: dict[str, tuple[int, int]] = {}
        self.damage_taken: dict[str, int] = defaultdict(int)
        self.skills_used: dict[str, dict[str, int]] = {n: defaultdict(int) for n in party_names}
        self.memoriam_spent: dict[str, int] = defaultdict(int)
        self.resonance_gained: dict[str, float] = defaultdict(float)
        self.turns = 0
        self.won = False
        self.first_kill_turn: int | None = None
        self.party_deaths: int = 0


def run_batch(count: int = 100, party_ids: list[str] | None = None,
              encounter_id: str | None = None, level: int = 1):
    """Run multiple simulated combats and print summary."""
    if party_ids is None:
        party_ids = list_party_actors()
    if encounter_id is None:
        encounters = list_encounters()
        if not encounters:
            print("No encounters found in configs/encounters/")
            return
        encounter_id = encounters[0]["id"]

    # Generate ledgers for each party member if level > 1
    actor_overrides = None
    if level > 1:
        from combat_sim.scaling import generate_ledger
        actor_overrides = {}
        for pid in party_ids:
            import copy
            actor = copy.deepcopy(load_party_actor(pid))
            growth = actor.get("growth", {})
            archives = actor.get("archives", {})
            archive_plan = []
            primary = archives.get("primary")
            if primary:
                archive_plan.append({"archive": primary, "slot": "primary", "from": 1, "to": level})
            for sec_id in archives.get("secondary", []):
                if sec_id:
                    archive_plan.append({"archive": sec_id, "slot": "secondary", "from": 1, "to": level})
            actor["ledger"] = generate_ledger(level, growth, archive_plan)
            actor_overrides[pid] = actor

    print(f"Party: {', '.join(party_ids)} (L{level})")
    print(f"Encounter: {encounter_id}")
    print(f"Running {count} simulations...\n")

    all_stats: list[FightStats] = []

    for i in range(count):
        state = build_combat(party_ids, encounter_id, actor_overrides=actor_overrides)
        game = GameController(state, label=f"batch_{i:04d}")
        party_ai = PartyAI(state)

        # Init fight stats
        fs = FightStats([c.name for c in state.party])
        for c in state.party:
            fs.hp_start[c.name] = (c.stats.hp, c.stats.max_hp)
        enemy_count = len(state.alive_enemies)

        while not state.is_over:
            actor, is_player = game.advance()
            if actor is None:
                break
            if is_player:
                # Track pre-action state
                pre_mem = actor.memoriam
                pre_res = {a.name: a.resonance for a in actor.archives}

                skill, targets = party_ai.choose_action(actor)
                game.engine.execute_action(actor, skill, targets)

                # Track skill usage
                fs.skills_used[actor.name][skill.name] += 1

                # Track memoriam spent
                if skill.memoriam_cost > 0:
                    spent = pre_mem - actor.memoriam
                    if spent > 0:
                        fs.memoriam_spent[actor.name] += spent

                # Track resonance gained
                for a in actor.archives:
                    old_res = pre_res.get(a.name, 0.0)
                    if a.resonance > old_res:
                        fs.resonance_gained[actor.name] += a.resonance - old_res

            # Check for first kill
            if fs.first_kill_turn is None:
                alive_enemies = len(state.alive_enemies)
                if alive_enemies < enemy_count:
                    fs.first_kill_turn = state.turn_number

        game.finish()

        # Record end state
        fs.turns = state.turn_number
        fs.won = state.party_won
        for c in state.party:
            fs.hp_end[c.name] = (c.stats.hp, c.stats.max_hp)
            damage = fs.hp_start[c.name][0] - c.stats.hp
            fs.damage_taken[c.name] = max(0, damage)
            if not c.is_alive:
                fs.party_deaths += 1

        all_stats.append(fs)

        if (i + 1) % 100 == 0:
            print(f"  {i+1}/{count} complete...")

    _print_report(all_stats, count, party_ids, encounter_id, level)


def _print_report(all_stats: list[FightStats], count: int,
                  party_ids: list[str], encounter_id: str, level: int):
    wins = sum(1 for fs in all_stats if fs.won)
    losses = count - wins
    avg_turns = sum(fs.turns for fs in all_stats) / count

    print(f"\n{'=' * 60}")
    print(f"BATCH REPORT: {count} fights")
    print(f"Party: {', '.join(party_ids)} (L{level}) vs {encounter_id}")
    print(f"{'=' * 60}")

    print(f"\n  Win rate: {wins}/{count} ({wins / count * 100:.1f}%)")
    print(f"  Avg turns: {avg_turns:.1f}")

    # First kill timing
    first_kills = [fs.first_kill_turn for fs in all_stats if fs.first_kill_turn is not None]
    if first_kills:
        print(f"  Avg turns to first kill: {sum(first_kills) / len(first_kills):.1f}")

    # Party deaths
    total_deaths = sum(fs.party_deaths for fs in all_stats)
    fights_with_deaths = sum(1 for fs in all_stats if fs.party_deaths > 0)
    print(f"  Party deaths: {total_deaths} total across {fights_with_deaths} fights ({fights_with_deaths / count * 100:.1f}%)")

    # Per-character breakdown
    party_names = all_stats[0].party_names if all_stats else []

    print(f"\n{'-' * 60}")
    print("  PER-CHARACTER BREAKDOWN")
    print(f"{'-' * 60}")

    for name in party_names:
        print(f"\n  {name}:")

        # HP tax
        hp_taxes = []
        for fs in all_stats:
            start_hp, max_hp = fs.hp_start[name]
            end_hp, _ = fs.hp_end[name]
            tax = (start_hp - end_hp) / max_hp * 100
            hp_taxes.append(max(0, tax))
        avg_tax = sum(hp_taxes) / len(hp_taxes)
        avg_remaining = 100 - avg_tax
        print(f"    HP tax: {avg_tax:.1f}% avg (remaining: {avg_remaining:.1f}%)")

        # Damage taken
        damages = [fs.damage_taken[name] for fs in all_stats]
        avg_dmg = sum(damages) / len(damages)
        max_dmg = max(damages)
        print(f"    Damage taken: {avg_dmg:.0f} avg, {max_dmg} max")

        # Memoriam spent
        mem_spent = [fs.memoriam_spent.get(name, 0) for fs in all_stats]
        avg_mem = sum(mem_spent) / len(mem_spent)
        print(f"    Memoriam spent: {avg_mem:.1f} avg")

        # Resonance gained
        res_gained = [fs.resonance_gained.get(name, 0.0) for fs in all_stats]
        avg_res = sum(res_gained) / len(res_gained)
        if avg_res > 0:
            print(f"    Resonance gained: {avg_res:.1f}% avg")

        # Skill usage
        skill_totals: dict[str, int] = defaultdict(int)
        for fs in all_stats:
            for skill_name, uses in fs.skills_used.get(name, {}).items():
                skill_totals[skill_name] += uses
        total_actions = sum(skill_totals.values())
        if total_actions > 0:
            print(f"    Actions ({total_actions} total):")
            for skill_name, uses in sorted(skill_totals.items(), key=lambda x: -x[1]):
                pct = uses / total_actions * 100
                avg_per_fight = uses / count
                print(f"      {skill_name}: {uses} ({pct:.0f}%) ~{avg_per_fight:.1f}/fight")

    # Damage distribution (who's tanking?)
    print(f"\n{'-' * 60}")
    print("  DAMAGE DISTRIBUTION")
    print(f"{'-' * 60}")
    total_dmg_all = {name: sum(fs.damage_taken[name] for fs in all_stats) for name in party_names}
    grand_total = sum(total_dmg_all.values())
    if grand_total > 0:
        for name in party_names:
            pct = total_dmg_all[name] / grand_total * 100
            print(f"    {name}: {pct:.1f}% of all damage taken")

    print(f"\n{'=' * 60}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run batch combat simulations")
    parser.add_argument("--count", type=int, default=100, help="Number of fights")
    parser.add_argument("--encounter", default=None, help="Encounter ID")
    parser.add_argument("--party", default=None, help="Comma-separated party actor IDs")
    parser.add_argument("--level", type=int, default=1, help="Party level")
    args = parser.parse_args()

    party = args.party.split(",") if args.party else None
    run_batch(args.count, party, args.encounter, args.level)
