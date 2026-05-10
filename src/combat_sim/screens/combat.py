"""Combat screen — the actual fight TUI."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Button, RichLog
from textual import on, work
from rich.text import Text

from combat_sim.config import build_combat, list_party_actors
from combat_sim.game import GameController
from combat_sim.models import Combatant, Skill, SkillTarget
from .shared import STAT_NAMES, STAT_LABELS, slug


# ---------- Display widgets ----------

class CombatantPanel(Static):
    def __init__(self, combatant: Combatant, **kwargs):
        super().__init__(**kwargs)
        self.combatant = combatant

    def render(self) -> Text:
        c = self.combatant
        s = c.stats

        if not c.is_alive:
            return Text(f"  {c.name} — DEFEATED", style="dim red")

        hp_pct = s.hp / s.max_hp
        hp_color = "green" if hp_pct > 0.5 else "yellow" if hp_pct > 0.25 else "red"
        bar_len = 20
        filled = int(hp_pct * bar_len)
        hp_bar = "█" * filled + "░" * (bar_len - filled)

        mem_filled = "●" * c.memoriam
        mem_empty = "○" * (c.memoriam_max - c.memoriam)

        flags = []
        if c.is_braced:
            flags.append("[BRACED]")
        if c.communion_turns > 0:
            flags.append(f"[COMMUNION:{c.communion_turns}t]")
        flag_str = " ".join(flags)

        text = Text()
        text.append(f"  {c.name}", style="bold")
        if flag_str:
            text.append(f"  {flag_str}", style="cyan")
        text.append("\n")
        text.append(f"    HP: ", style="white")
        text.append(hp_bar, style=hp_color)
        text.append(f" {s.hp}/{s.max_hp}\n")

        if c.is_party:
            text.append(f"    Mem: {mem_filled}{mem_empty}\n", style="magenta")

        text.append("    ")
        for stat_name in STAT_NAMES:
            label = STAT_LABELS[stat_name]
            base = s.get(stat_name) + c.equipment_bonuses.get(stat_name, 0)
            effective = c.effective_stat(stat_name)
            mod = effective - base

            text.append(f"{label}:", style="dim")
            if mod > 0:
                text.append(f"{effective:>3}", style="bold green")
                text.append("\u2191", style="green")
            elif mod < 0:
                text.append(f"{effective:>3}", style="bold red")
                text.append("\u2193", style="red")
            else:
                text.append(f"{effective:>3}", style="dim")
                text.append(" ")
            text.append(" ")
        text.append("\n")

        text.append(f"    Delay: {c.delay_counter}", style="dim cyan")

        if c.is_party and c.archives:
            text.append("\n")
            for a in c.archives:
                res_bar_len = 10
                res_filled = int(a.resonance / 100.0 * res_bar_len)
                res_bar = "█" * res_filled + "░" * (res_bar_len - res_filled)
                p_marker = "P" if a.is_primary else "S"
                status = ""
                if a.is_draining:
                    status = " [LOCKED]"
                text.append(f"    [{p_marker}] {a.name} L{a.level}", style="cyan")
                text.append(f" Res:", style="dim")
                text.append(res_bar, style="magenta")
                text.append(f" {a.resonance:.0f}%", style="dim magenta")
                if status:
                    text.append(status, style="red")
                text.append("\n")

        buff_summary = c.statuses.get_active_buffs_summary()
        if buff_summary:
            from combat_sim.status import BUFF_TIER_MULTIPLIERS
            for name, stats, tier, max_dur in buff_summary:
                mult = BUFF_TIER_MULTIPLIERS.get(tier, 2.0)
                stat_str = ", ".join(s.upper() for s in stats)
                text.append(f"    {name}", style="green")
                text.append(f" T{tier} x{mult} ", style="bold green")
                text.append(f"{stat_str} ({max_dur}t)\n", style="dim")

        return text


class TurnQueueDisplay(Static):
    def __init__(self, game: GameController, **kwargs):
        super().__init__(**kwargs)
        self.game = game

    def render(self) -> Text:
        order = self.game.state.get_turn_order(8)
        text = Text()
        text.append("  Turn Order: ", style="bold underline")
        for i, c in enumerate(order):
            if i > 0:
                text.append(" > ", style="dim")
            if i == 0:
                text.append("\u25b6 ", style="white")
            color = "cyan" if c.is_party else "red"
            text.append(f"{c.name}", style=color)
            text.append(f"({c.delay_counter})", style="dim")
        return text


# ---------- Combat screen ----------

ENEMY_TURN_DELAY = 0.6


class CombatScreen(Screen):
    CSS = """
    CombatScreen {
        layout: grid;
        grid-size: 2 3;
        grid-columns: 1fr 1fr;
        grid-rows: auto 1fr 1fr;
    }
    #turn-queue { column-span: 2; border: solid green; padding: 0 1; height: auto; max-height: 3; }
    #party-panel { border: solid cyan; padding: 0 1; }
    #enemy-panel { border: solid red; padding: 0 1; }
    #action-panel { border: solid yellow; padding: 0 1; }
    #combat-log { border: solid white; padding: 0 1; }
    .panel-title { text-style: bold; }
    Button { margin: 0 1 0 0; min-width: 16; }
    .flash-damage { background: darkred; }
    .flash-heal { background: darkgreen; }
    .flash-buff { background: darkcyan; }
    """

    BINDINGS = [
        ("1", "pick(0)"), ("2", "pick(1)"),
        ("3", "pick(2)"), ("4", "pick(3)"),
        ("5", "pick(4)"), ("6", "pick(5)"),
        ("7", "pick(6)"), ("8", "pick(7)"),
        ("9", "pick(8)"),
        ("escape", "cancel", "Cancel"),
    ]

    def __init__(self, party_ids: list[str], encounter_id: str,
                 actor_overrides: dict[str, dict] | None = None,
                 persistent_party: list | None = None):
        super().__init__()
        state = build_combat(party_ids, encounter_id, actor_overrides)
        if persistent_party:
            for c in persistent_party:
                c.reset_for_new_fight()
            state.party = persistent_party
        self.game = GameController(state, label=encounter_id)
        self._actor: Combatant | None = None
        self._skills: list[Skill] = []
        self._mode: str = "waiting"
        self._pending_skill: Skill | None = None
        self._target_list: list[Combatant] = []
        self._log_cursor: int = 0

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="turn-queue"):
            yield TurnQueueDisplay(self.game, id="tq")
        with Vertical(id="party-panel"):
            yield Static(" Party", classes="panel-title")
            for c in self.game.state.party:
                yield CombatantPanel(c, id=f"panel-{slug(c.name)}")
        with Vertical(id="enemy-panel"):
            yield Static(" Enemies", classes="panel-title")
            for c in self.game.state.enemies:
                yield CombatantPanel(c, id=f"panel-{slug(c.name)}")
        with Vertical(id="action-panel"):
            yield Static(" Actions", classes="panel-title")
            yield Static("", id="action-prompt")
            with Vertical(id="btn-area"):
                pass
        with Vertical(id="combat-log"):
            yield Static(" Combat Log", classes="panel-title")
            yield RichLog(id="log", max_lines=300, wrap=True, markup=True)
        yield Footer()

    def on_mount(self) -> None:
        # Save party reference for next fight
        self.app.persistent_party = self.game.state.party

        self._log("[bold]Combat begins![/bold]")
        self._log("")
        self._advance_to_player()

    # ---------- display helpers ----------

    def _refresh_all(self):
        for c in self.game.state.all_combatants:
            try:
                self.query_one(f"#panel-{slug(c.name)}", CombatantPanel).refresh()
            except NoMatches:
                pass
        self.query_one("#tq", TurnQueueDisplay).refresh()

    def _log(self, msg: str):
        self.query_one("#log", RichLog).write(msg)

    def _flash(self, combatant: Combatant, flash_class: str):
        try:
            panel = self.query_one(f"#panel-{slug(combatant.name)}", CombatantPanel)
            panel.add_class(flash_class)
            self.set_timer(0.4, lambda: panel.remove_class(flash_class))
        except NoMatches:
            pass

    def _log_turn_header(self, actor: Combatant):
        if actor.is_party:
            self._log(f"\n[bold green]── {actor.name}'s turn ──[/bold green]")
        else:
            self._log(f"\n[bold red]── {actor.name}'s turn ──[/bold red]")

    def _log_message(self, msg: str, actor: Combatant):
        lower = msg.lower()
        if "defeated" in lower:
            self._log(f"  [bold yellow]{msg}[/bold yellow]")
        elif "damage" in lower:
            if actor.is_party:
                self._log(f"  [cyan]{msg}[/cyan]")
            else:
                self._log(f"  [italic]{msg}[/italic]")
        elif "restoring" in lower or "heal" in lower:
            self._log(f"  [green]{msg}[/green]")
        elif "memoriam" in lower:
            self._log(f"  [dim magenta]{msg}[/dim magenta]")
        elif "knocked back" in lower or "hastened" in lower:
            self._log(f"  [yellow]{msg}[/yellow]")
        elif "braces" in lower:
            self._log(f"  [bold blue]{msg}[/bold blue]")
        elif "does nothing" in lower:
            self._log(f"  [dim]{msg}[/dim]")
        elif "communion" in lower:
            self._log(f"  [bold magenta]{msg}[/bold magenta]")
        elif "leveled up" in lower or "awakened" in lower:
            self._log(f"  [bold yellow]{msg}[/bold yellow]")
        elif "resonance" in lower:
            self._log(f"  [dim magenta]{msg}[/dim magenta]")
        elif "t1" in lower or "t2" in lower or "t3" in lower or "t4" in lower:
            self._log(f"  [bold cyan]{msg}[/bold cyan]")
        else:
            self._log(f"  [dim white]{msg}[/dim white]")

    def _log_delay_info(self, actor: Combatant, skill):
        from combat_sim.formulas import calc_base_delay
        base = calc_base_delay(actor.effective_stat("grace"))
        total = actor.delay_counter
        self._log(f"  [dim]Delay: {skill.delay} skill + {base} base = {total} total[/dim]")
        order = self.game.state.get_turn_order(6)
        parts = []
        for c in order:
            color = "green" if c.is_party else "red"
            parts.append(f"[{color}]{c.name}[/{color}][dim]({c.delay_counter})[/dim]")
        self._log(f"  [dim]Next:[/dim] {' > '.join(parts)}")

    def _flash_from_messages(self, messages: list[str], actor: Combatant):
        for msg in messages:
            lower = msg.lower()
            if "defeated" in lower or "damage" in lower:
                targets = (self.game.state.enemies if actor.is_party
                           else self.game.state.party)
                for t in targets:
                    if t.name.lower() in lower:
                        self._flash(t, "flash-damage")
            if "restoring" in lower or "heal" in lower:
                allies = (self.game.state.party if actor.is_party
                          else self.game.state.enemies)
                for t in allies:
                    if t.name.lower() in lower:
                        self._flash(t, "flash-heal")

    def _set_prompt(self, text: str):
        self.query_one("#action-prompt", Static).update(f"  {text}")

    def _set_buttons(self, labels: list[str], prefix: str = "btn"):
        area = self.query_one("#btn-area")
        for old in list(area.query("Button")):
            old.remove()
        for i, label in enumerate(labels):
            area.mount(Button(label, name=f"{prefix}-{i}"))

    def _clear_buttons(self):
        area = self.query_one("#btn-area")
        for old in list(area.query("Button")):
            old.remove()

    # ---------- turn flow ----------

    def _advance_to_player(self):
        self._process_turns()

    @work(exclusive=True)
    async def _process_turns(self):
        import asyncio
        while not self.game.state.is_over:
            actor, is_player = self.game.advance()
            if actor is None:
                self._end_combat()
                return
            if is_player:
                self._show_action_menu(actor)
                return
            else:
                self._show_enemy_turn(actor)
                await asyncio.sleep(ENEMY_TURN_DELAY)
                if self.game.state.is_over:
                    self._end_combat()
                    return
        self._end_combat()

    def _show_enemy_turn(self, actor: Combatant):
        self._log_turn_header(actor)
        new_messages = self.game.state.log[self._log_cursor:]
        self._log_cursor = len(self.game.state.log)
        self._flash_from_messages(new_messages, actor)
        used_skill = None
        for skill in actor.skills:
            for msg in new_messages:
                if skill.name.lower() in msg.lower():
                    used_skill = skill
                    break
            if used_skill:
                break
        if not used_skill:
            used_skill = actor.idle_skill
        for msg in new_messages:
            self._log_message(msg, actor)
        self._log_delay_info(actor, used_skill)
        self._refresh_all()

    def _show_action_menu(self, actor: Combatant):
        self._actor = actor
        self._skills = self.game.get_available_actions(actor)
        self._mode = "action"

        self._log_turn_header(actor)
        self._log(
            f"  [dim]HP:{actor.stats.hp}/{actor.stats.max_hp}  "
            f"Mem:{actor.memoriam}/{actor.memoriam_max}[/dim]"
        )

        communable = self.game.engine.get_communable_archives(actor)
        if communable:
            self._log(f"  [bold magenta]Communion available![/bold magenta]")

        self._set_prompt(f"{actor.name} — choose action:")

        labels = []
        for i, skill in enumerate(self._skills):
            cost = f" [{skill.memoriam_cost}M]" if skill.memoriam_cost > 0 else ""
            archive_tag = " [R]" if skill.is_archive else ""
            labels.append(
                f"[{i+1}] {skill.name} x{skill.multiplier:.1f} "
                f"d:{skill.delay}{cost}{archive_tag}"
            )
        if communable:
            for ca in communable:
                idx = len(labels) + 1
                labels.append(f"[{idx}] COMMUNE: {ca.name} [5M]")
                self._skills.append(None)

        self._set_buttons(labels, "action")
        self._refresh_all()

    def _show_target_menu(self, skill: Skill):
        self._pending_skill = skill
        self._target_list = self.game.get_valid_targets(self._actor, skill)
        self._mode = "target"
        self._set_prompt(f"Target for {skill.name}:")
        labels = [
            f"[{i+1}] {t.name} (HP:{t.stats.hp}/{t.stats.max_hp})"
            for i, t in enumerate(self._target_list)
        ]
        labels.append("[Esc] Cancel")
        self._set_buttons(labels, "target")

    # ---------- input ----------

    @on(Button.Pressed)
    def on_button(self, event: Button.Pressed) -> None:
        bid = event.button.name or ""
        if bid == "back":
            self.app.pop_screen()
            return
        if bid == "next":
            self._next_fight()
            return
        if bid.startswith("action-"):
            idx = int(bid.split("-")[1])
            self._handle_action_pick(idx)
        elif bid.startswith("target-"):
            idx = int(bid.split("-")[1])
            if idx < len(self._target_list):
                self._handle_target_pick(idx)
            else:
                self._show_action_menu(self._actor)

    def action_pick(self, index: int) -> None:
        if self._mode == "action" and index < len(self._skills):
            self._handle_action_pick(index)
        elif self._mode == "target" and index < len(self._target_list):
            self._handle_target_pick(index)

    def action_cancel(self) -> None:
        if self._mode == "target" and self._actor:
            self._show_action_menu(self._actor)

    def _handle_action_pick(self, idx: int):
        if idx >= len(self._skills):
            return
        skill = self._skills[idx]

        if skill is None:
            communable = self.game.engine.get_communable_archives(self._actor)
            comm_idx = idx - (len(self._skills) - len([s for s in self._skills if s is None]))
            if comm_idx < len(communable):
                archive = communable[comm_idx]
                msgs = self.game.engine.start_communion(self._actor, archive)
                for msg in msgs:
                    self._log_message(msg, self._actor)
                self._actor = None
                self._mode = "waiting"
                self._clear_buttons()
                self._refresh_all()
                if self.game.state.is_over:
                    self._end_combat()
                else:
                    self._advance_to_player()
            return

        group_targets = {
            SkillTarget.SELF, SkillTarget.ALL_ENEMIES, SkillTarget.ALL_ALLIES,
            SkillTarget.ALL_ALLIES_OTHER, SkillTarget.EVERYONE,
            SkillTarget.EVERYONE_ELSE,
        }
        if skill.target in group_targets:
            targets = self.game.get_valid_targets(self._actor, skill)
            self._execute(skill, targets)
        else:
            targets = self.game.get_valid_targets(self._actor, skill)
            if len(targets) == 1:
                self._execute(skill, targets)
            else:
                self._show_target_menu(skill)

    def _handle_target_pick(self, idx: int):
        target = self._target_list[idx]
        self._execute(self._pending_skill, [target])

    def _execute(self, skill: Skill, targets: list[Combatant]):
        actor = self._actor
        messages = self.game.execute_player_action(actor, skill, targets)
        self._log_cursor = len(self.game.state.log)
        self._flash_from_messages(messages, actor)
        for msg in messages:
            self._log_message(msg, actor)
        self._log_delay_info(actor, skill)
        self._actor = None
        self._mode = "waiting"
        self._clear_buttons()
        self._set_prompt("Processing...")
        self._refresh_all()
        if self.game.state.is_over:
            self._end_combat()
        else:
            self._advance_to_player()

    def _end_combat(self):
        self._mode = "done"
        if self.game.state.party_won:
            self._log("\n  [bold green]VICTORY![/bold green]")
        else:
            self._log("\n  [bold red]DEFEAT...[/bold red]")
        log_path = self.game.finish()
        self._log(f"\n  [dim]Log saved: {log_path}[/dim]")
        self._set_prompt("Combat over.")
        self._clear_buttons()
        area = self.query_one("#btn-area")
        playlist = self.app.encounter_playlist
        current = self.app.current_fight_index
        if current is not None and current + 1 < len(playlist):
            area.mount(Button("Next Encounter", name="next"))
        area.mount(Button("Back to Menu", name="back"))
        self._refresh_all()

    def _next_fight(self):
        playlist = self.app.encounter_playlist
        current = self.app.current_fight_index
        if current is not None and current + 1 < len(playlist):
            next_idx = current + 1
            self.app.current_fight_index = next_idx
            enc_id = playlist[next_idx]
            party_ids = list_party_actors()
            self.app.pop_screen()
            self.app.push_screen(CombatScreen(party_ids, enc_id,
                                              self.app.actor_overrides,
                                              self.app.persistent_party))
