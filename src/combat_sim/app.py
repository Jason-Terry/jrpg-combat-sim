"""IMO Combat Simulator — Textual TUI entry point."""

from __future__ import annotations
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from textual.app import App
from .screens import MainMenuScreen
from .config import list_party_actors, load_party_actor


class CombatApp(App):
    CSS = """
    *:focus { text-style: none; }
    Vertical:focus { border: none; }
    """

    BINDINGS = [("q", "quit", "Quit")]

    def __init__(self):
        super().__init__()
        self.encounter_playlist: list[str] = []
        self.current_fight_index: int | None = None
        # Session state for party customization (survives screen transitions)
        self.actor_overrides: dict[str, dict] = {}
        for aid in list_party_actors():
            self.actor_overrides[aid] = load_party_actor(aid)
        # Persistent party combatants (HP/Resonance carry over between fights)
        self.persistent_party: list | None = None

    def on_mount(self) -> None:
        self.push_screen(MainMenuScreen())


def main():
    app = CombatApp()
    app.run()


if __name__ == "__main__":
    main()
