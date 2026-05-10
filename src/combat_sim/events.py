"""Simple event bus for combat system.

Allows systems to subscribe to events (on_damage, on_defeat, etc.)
and react without tight coupling. Future-proofs for Archive passives,
status triggers, and positional effects.

Usage:
    bus = EventBus()
    bus.on("damage_dealt", my_handler)
    bus.emit("damage_dealt", attacker=a, target=t, amount=50)
"""

from __future__ import annotations
from collections import defaultdict
from typing import Callable


# Type alias for event handlers
EventHandler = Callable[..., None]


class EventBus:
    """Publish/subscribe event system."""

    def __init__(self):
        self._handlers: dict[str, list[EventHandler]] = defaultdict(list)

    def on(self, event_name: str, handler: EventHandler):
        """Subscribe a handler to an event."""
        self._handlers[event_name].append(handler)

    def off(self, event_name: str, handler: EventHandler):
        """Unsubscribe a handler."""
        if event_name in self._handlers:
            self._handlers[event_name] = [
                h for h in self._handlers[event_name] if h is not handler
            ]

    def emit(self, event_name: str, **kwargs):
        """Emit an event, calling all subscribed handlers."""
        for handler in self._handlers.get(event_name, []):
            handler(**kwargs)

    def clear(self):
        """Remove all handlers."""
        self._handlers.clear()


# Standard event names (referenced by convention, not enforced)
EVENTS = {
    "combat_start",
    "combat_end",
    "turn_start",         # actor=Combatant
    "turn_end",           # actor=Combatant
    "action_chosen",      # actor=Combatant, skill=Skill, targets=list[Combatant]
    "damage_dealt",       # attacker=Combatant, target=Combatant, amount=int, skill=Skill
    "damage_taken",       # target=Combatant, amount=int, attacker=Combatant
    "healing_done",       # healer=Combatant, target=Combatant, amount=int, skill=Skill
    "combatant_defeated", # combatant=Combatant, killer=Combatant
    "memoriam_gained",    # combatant=Combatant, amount=int, new_total=int
    "memoriam_spent",     # combatant=Combatant, amount=int, new_total=int
    "resonance_gained",   # combatant=Combatant, archive=str, amount=float, new_total=float
    "communion_started",  # combatant=Combatant, archive=str
    "communion_ended",    # combatant=Combatant, archive=str
    "brace_activated",    # combatant=Combatant
    "status_applied",     # target=Combatant, status=Status, source=Combatant
    "status_expired",     # target=Combatant, status=Status
}
