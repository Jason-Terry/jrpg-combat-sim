"""Game flow controller — manages the turn loop.

Bridges the engine (action resolution), AI (enemy decisions),
logger (combat recording), and the UI (player input).

The TUI (app.py) calls into this controller. This controller
calls the engine. Clean separation:
  app.py  → user sees things, clicks things
  game.py → decides what happens next
  engine.py → resolves actions and mutates state
"""

from __future__ import annotations
from .models import Combatant, Skill, CombatState
from .engine import CombatEngine
from .ai import EnemyAI
from .events import EventBus
from .logger import CombatLogger


class GameController:
    """Manages the combat turn loop."""

    def __init__(self, state: CombatState, label: str = "combat"):
        self.state = state
        self.events = EventBus()
        self.engine = CombatEngine(state, self.events)
        self.ai = EnemyAI(state)
        self.logger = CombatLogger(label)

        # Wire up logging to events
        self.events.on("combatant_defeated", self._on_defeat)

        # Initialize
        self.engine.initialize_delays()
        self.logger.log_header(state)

    def _on_defeat(self, **kwargs):
        combatant = kwargs.get("combatant")
        if combatant:
            self.logger.log(f"  ** {combatant.name} has been defeated! **")

    def start(self) -> tuple[Combatant | None, bool]:
        """Start combat. Returns first (actor, is_player_turn)."""
        self.events.emit("combat_start")
        return self.advance()

    def advance(self) -> tuple[Combatant | None, bool]:
        """Advance to the next actor's turn.

        Processes enemy turns automatically until a player turn comes up
        or combat ends.

        Returns:
            (actor, True) if it's a player's turn — UI should show action menu.
            (actor, False) if an enemy just acted — call advance() again or
                           check state.is_over.
            (None, False) if combat is over.
        """
        while not self.state.is_over:
            self.state.advance_time()
            actor = self.state.get_next_actor()
            if actor is None:
                break

            self.state.turn_number += 1
            self.logger.log_turn(self.state.turn_number, actor)
            self.logger.log_turn_order(self.state)
            self.events.emit("turn_start", actor=actor)

            if actor.is_party:
                return actor, True
            else:
                # Enemy turn — AI picks action, engine resolves
                skill, targets = self.ai.choose_action(actor)
                messages = self.engine.execute_action(actor, skill, targets)
                for msg in messages:
                    self.state.log.append(msg)
                self.logger.log_action(messages)
                self.logger.log_state_snapshot(self.state)
                self.events.emit("turn_end", actor=actor)
                return actor, False

        return None, False

    def execute_player_action(self, actor: Combatant, skill: Skill,
                              targets: list[Combatant]) -> list[str]:
        """Execute a player-chosen action. Returns log messages."""
        messages = self.engine.execute_action(actor, skill, targets)
        self.logger.log_action(messages)
        self.logger.log_state_snapshot(self.state)
        self.events.emit("turn_end", actor=actor)

        for msg in messages:
            self.state.log.append(msg)
        return messages

    def get_available_actions(self, actor: Combatant) -> list[Skill]:
        return self.engine.get_available_actions(actor)

    def get_valid_targets(self, actor: Combatant, skill: Skill) -> list[Combatant]:
        return self.engine.get_valid_targets(actor, skill)

    def finish(self) -> str:
        """End combat, flush logs, return log file path."""
        self.logger.log_result(self.state)
        self.events.emit("combat_end")
        return self.logger.flush()
