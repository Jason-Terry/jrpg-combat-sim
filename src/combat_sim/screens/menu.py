"""Main menu screen."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Button
from textual import on


class MainMenuScreen(Screen):
    CSS = """
    MainMenuScreen { align: center middle; }
    #menu-box { width: 50; height: auto; border: solid cyan; padding: 2 4; }
    #menu-box Static { text-align: center; }
    .menu-title { text-style: bold; text-align: center; }
    .menu-btn { margin: 1 0; width: 100%; }
    """

    BINDINGS = [("escape", "quit_app", "Quit")]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="menu-box"):
            yield Static("IMO Combat Simulator", classes="menu-title")
            yield Static("")
            yield Button("Party Setup", name="party", classes="menu-btn")
            yield Button("Encounters", name="encounters", classes="menu-btn")
            yield Button("Fight", name="fight", classes="menu-btn")
        yield Footer()

    @on(Button.Pressed)
    def on_button(self, event: Button.Pressed) -> None:
        from .party import PartySetupScreen
        from .encounters import EncounterPlaylistScreen, EncounterSelectScreen

        match event.button.name:
            case "party":
                self.app.push_screen(PartySetupScreen())
            case "encounters":
                self.app.push_screen(EncounterPlaylistScreen())
            case "fight":
                if not self.app.encounter_playlist:
                    return
                self.app.push_screen(EncounterSelectScreen())

    def action_quit_app(self) -> None:
        self.app.exit()
