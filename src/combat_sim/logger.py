"""Combat logging — writes detailed combat logs to individual flat files."""

from __future__ import annotations
import os
from datetime import datetime
from .models import CombatState, Combatant


LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "logs")


class CombatLogger:
    """Logs combat events to a timestamped flat file."""

    def __init__(self, label: str = "combat"):
        os.makedirs(LOG_DIR, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.filepath = os.path.join(LOG_DIR, f"{label}_{ts}.log")
        self.lines: list[str] = []

    def log(self, msg: str):
        self.lines.append(msg)

    def log_header(self, state: CombatState):
        self.log("=" * 60)
        self.log(f"COMBAT LOG — {datetime.now().isoformat()}")
        self.log("=" * 60)
        self.log("")
        self.log("PARTY:")
        for c in state.party:
            self._log_combatant(c)
        self.log("")
        self.log("ENEMIES:")
        for c in state.enemies:
            self._log_combatant(c)
        self.log("")
        self.log("-" * 60)

    def _log_combatant(self, c: Combatant):
        s = c.stats
        self.log(
            f"  {c.name:12s}  HP:{s.max_hp:>5}  "
            f"MIG:{s.might:>4}  VIG:{s.vigor:>4}  "
            f"MND:{s.mind:>4}  WRD:{s.ward:>4}  "
            f"GRC:{s.grace:>4}  FOR:{s.fortune:>4}  "
            f"PRS:{s.presence:>4}"
        )

    def log_turn(self, turn: int, actor: Combatant):
        self.log(f"\n--- Turn {turn} | {actor.name} ({actor.side.value}) ---")
        self.log(f"  HP: {actor.stats.hp}/{actor.stats.max_hp}  "
                 f"Memoriam: {actor.memoriam}/{actor.memoriam_max}  "
                 f"Delay: {actor.delay_counter}  "
                 f"Braced: {actor.is_braced}")

    def log_action(self, messages: list[str]):
        for msg in messages:
            self.log(f"  {msg}")

    def log_state_snapshot(self, state: CombatState):
        self.log("\n  [State Snapshot]")
        for c in state.all_combatants:
            status = "ALIVE" if c.is_alive else "DOWN"
            mem_str = f"  Mem:{c.memoriam:>2}/{c.memoriam_max}" if c.is_party else ""
            self.log(
                f"    {c.name:12s} {status:5s}  "
                f"HP:{c.stats.hp:>5}/{c.stats.max_hp:<5}"
                f"{mem_str}  "
                f"Delay:{c.delay_counter:>3}"
            )

    def log_turn_order(self, state: CombatState):
        order = state.get_turn_order(8)
        names = [f"{c.name}({c.delay_counter})" for c in order]
        self.log(f"  Turn order: {' > '.join(names)}")

    def log_result(self, state: CombatState):
        self.log("\n" + "=" * 60)
        if state.party_won:
            self.log(f"VICTORY after {state.turn_number} turns!")
        else:
            self.log(f"DEFEAT after {state.turn_number} turns.")
        self.log("=" * 60)

    def flush(self):
        with open(self.filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(self.lines))
        return self.filepath
