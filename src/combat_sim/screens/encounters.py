"""Encounter playlist and selection screens."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Button
from textual import on

from combat_sim.config import list_party_actors, list_encounters, load_encounter


class EncounterPlaylistScreen(Screen):
    CSS = """
    EncounterPlaylistScreen {
        layout: grid;
        grid-size: 2 1;
        grid-columns: 1fr 1fr;
    }
    #available-panel { border: solid green; padding: 1 2; }
    #playlist-panel { border: solid yellow; padding: 1 2; }
    .panel-title { text-style: bold; margin-bottom: 1; }
    .enc-btn { margin: 0 0 0 1; height: 3; }
    .enc-btn:hover { background: transparent; }
    .enc-btn:focus { text-style: none; }
    """

    BINDINGS = [("escape", "go_back", "Back")]

    def __init__(self):
        super().__init__()
        self._encounters = list_encounters()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)

        with Vertical(id="available-panel"):
            yield Static(" Available Encounters", classes="panel-title")
            for enc in self._encounters:
                enemies = ", ".join(enc.get("enemies", []))
                label = f"  {enc['name']}  ({enemies})"
                yield Button(label, name=f"add-{enc['id']}", classes="enc-btn")

        with Vertical(id="playlist-panel"):
            yield Static(" Fight Playlist", classes="panel-title")
            yield Static("", id="playlist-display")
            yield Static("")
            yield Button("Clear Playlist", name="clear", classes="enc-btn")

        yield Footer()

    def on_mount(self) -> None:
        self._refresh_playlist()

    @on(Button.Pressed)
    def on_button(self, event: Button.Pressed) -> None:
        name = event.button.name or ""
        if name.startswith("add-"):
            enc_id = name[4:]
            self.app.encounter_playlist.append(enc_id)
            self._refresh_playlist()
        elif name == "clear":
            self.app.encounter_playlist.clear()
            self._refresh_playlist()

    def _refresh_playlist(self):
        playlist = self.app.encounter_playlist
        if not playlist:
            text = "  (empty)\n\n  Add encounters from the left panel."
        else:
            lines = []
            for i, enc_id in enumerate(playlist):
                enc = load_encounter(enc_id)
                lines.append(f"  {i+1}. {enc['name']}")
            text = "\n".join(lines)
        try:
            self.query_one("#playlist-display", Static).update(text)
        except NoMatches:
            pass

    def action_go_back(self) -> None:
        self.app.pop_screen()


class EncounterSelectScreen(Screen):
    CSS = """
    EncounterSelectScreen { align: center middle; }
    #select-box { width: 60; height: auto; border: solid green; padding: 2 4; }
    .select-title { text-style: bold; text-align: center; }
    .fight-btn { margin: 1 0; width: 100%; height: 3; }
    .fight-btn:hover { background: transparent; }
    .fight-btn:focus { text-style: none; }
    """

    BINDINGS = [("escape", "go_back", "Back")]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="select-box"):
            yield Static("Select Encounter", classes="select-title")
            yield Static("")
            playlist = self.app.encounter_playlist
            for i, enc_id in enumerate(playlist):
                enc = load_encounter(enc_id)
                enemies = ", ".join(enc.get("enemies", []))
                label = f"{i+1}. {enc['name']}  ({enemies})"
                yield Button(label, name=f"fight-{i}", classes="fight-btn")
        yield Footer()

    @on(Button.Pressed)
    def on_button(self, event: Button.Pressed) -> None:
        name = event.button.name or ""
        if name.startswith("fight-"):
            from .combat import CombatScreen
            idx = int(name[6:])
            self.app.current_fight_index = idx
            enc_id = self.app.encounter_playlist[idx]
            party_ids = list_party_actors()
            self.app.push_screen(CombatScreen(party_ids, enc_id,
                                              self.app.actor_overrides,
                                              self.app.persistent_party))

    def action_go_back(self) -> None:
        self.app.pop_screen()
