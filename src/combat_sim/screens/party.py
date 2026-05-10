"""Party setup screen — equipment, archives, and leveling."""

from __future__ import annotations
import copy

from textual.app import ComposeResult
from textual.containers import Vertical, Horizontal
from textual.screen import Screen
from textual.widgets import Header, Footer, Static, Button
from textual import on

from combat_sim.config import (
    list_party_actors, load_party_actor, load_equipment,
    list_equipment, list_archives, load_archive, _find_equipment_file,
)
from combat_sim.scaling import compute_stats_from_ledger, calc_character_gain
from .shared import STAT_NAMES, STAT_LABELS, EQUIP_SLOTS, SLOT_LABELS


class PartySetupScreen(Screen):
    CSS = """
    PartySetupScreen {
        layout: grid;
        grid-size: 2 1;
        grid-columns: 1fr 3fr;
    }
    #roster-panel { border: solid cyan; padding: 1 2; }
    #detail-panel { border: solid green; padding: 1 2; overflow-y: auto; }
    .panel-title { text-style: bold; margin-bottom: 1; }
    .section-title { text-style: bold; margin-top: 1; }
    .stat-summary { margin: 0 0 0 1; }
    .roster-btn { width: 100%; height: 3; margin: 0 0; }
    .roster-btn:hover { background: transparent; }
    .roster-btn:focus { text-style: none; }
    .tab-btn { height: 3; margin: 0 1 0 0; min-width: 14; }
    .tab-active { background: $accent-darken-2; }
    .tab-btn:hover { background: transparent; }
    .tab-btn:focus { text-style: none; }
    .slot-row { height: 3; layout: horizontal; }
    .equip-btn { height: 3; margin: 0; }
    .equip-btn:hover { background: transparent; }
    .equip-btn:focus { text-style: none; }
    .clear-btn { height: 3; width: 5; margin: 0; }
    .clear-btn:hover { background: transparent; }
    .clear-btn:focus { text-style: none; }
    .grow-btn { height: 3; min-width: 10; margin: 0 1 0 0; }
    .grow-btn:hover { background: transparent; }
    .grow-btn:focus { text-style: none; }
    .active-char { background: $accent-darken-2; }
    """

    BINDINGS = [
        ("escape", "discard", "Discard & Back"),
        ("s", "save", "Save"),
        ("tab", "switch_tab", "Switch Tab"),
    ]

    def __init__(self):
        super().__init__()
        self._actors = list_party_actors()
        self._selected: str | None = self._actors[0] if self._actors else None
        self._active_tab: str = "equipment"
        self._working_data: dict[str, dict] = {}

    def on_mount(self) -> None:
        for aid in self._actors:
            self._working_data[aid] = copy.deepcopy(
                self.app.actor_overrides.get(aid, load_party_actor(aid))
            )
        if self._selected:
            self._refresh_detail()
            self._update_roster_highlight()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)

        with Vertical(id="roster-panel"):
            yield Static(" Roster", classes="panel-title")
            for actor_id in self._actors:
                data = self.app.actor_overrides.get(actor_id, {})
                name = data.get("name", actor_id)
                yield Button(name, name=f"roster:{actor_id}", classes="roster-btn")

        with Vertical(id="detail-panel"):
            pass

        yield Footer()

    # ---------- roster ----------

    def _update_roster_highlight(self):
        for btn in self.query(".roster-btn"):
            btn_id = (btn.name or "").replace("roster:", "")
            if btn_id == self._selected:
                btn.add_class("active-char")
            else:
                btn.remove_class("active-char")

    # ---------- detail panel rebuild ----------

    def _refresh_detail(self):
        panel = self.query_one("#detail-panel")
        for child in list(panel.children):
            child.remove()

        if not self._selected:
            panel.mount(Static("  Select a character"))
            return

        actor_id = self._selected
        data = self._working_data[actor_id]

        traits = ", ".join(data.get("traits", []))
        panel.mount(Static(f" {data['name']}  [traits: {traits}]", classes="panel-title"))

        # Tabs
        eq_cls = "tab-btn tab-active" if self._active_tab == "equipment" else "tab-btn"
        lv_cls = "tab-btn tab-active" if self._active_tab == "leveling" else "tab-btn"
        panel.mount(Button("Equipment", name="tab:equipment", classes=eq_cls))
        panel.mount(Button("Leveling", name="tab:leveling", classes=lv_cls))
        panel.mount(Static(""))

        if self._active_tab == "equipment":
            self._render_equipment_tab(panel, actor_id, data)
        else:
            self._render_leveling_tab(panel, actor_id, data)

    # ---------- equipment tab ----------

    def _render_equipment_tab(self, panel, actor_id: str, data: dict):
        stats = self._compute_current_stats(actor_id)
        panel.mount(Static(self._format_stats(data, stats), classes="stat-summary"))

        for slot in EQUIP_SLOTS:
            equip_id = (data.get("equipment") or {}).get(slot)
            label = self._equip_label(slot, equip_id)
            row = Horizontal(classes="slot-row")
            panel.mount(row)
            if equip_id:
                row.mount(Button("x", name=f"clear_equip:{actor_id}:{slot}", classes="clear-btn"))
            row.mount(Button(label, name=f"slot:{actor_id}:{slot}", classes="equip-btn"))

        panel.mount(Static(" Archives", classes="section-title"))
        archives = data.get("archives", {})

        primary = archives.get("primary")
        row = Horizontal(classes="slot-row")
        panel.mount(row)
        if primary:
            row.mount(Button("x", name=f"clear_arch:{actor_id}:primary", classes="clear-btn"))
        row.mount(Button(
            self._archive_label("Primary", primary),
            name=f"arch:{actor_id}:primary",
            classes="equip-btn",
        ))

        for i, sec_id in enumerate(archives.get("secondary", [])):
            row = Horizontal(classes="slot-row")
            panel.mount(row)
            if sec_id:
                row.mount(Button("x", name=f"clear_arch:{actor_id}:secondary:{i}", classes="clear-btn"))
            row.mount(Button(
                self._archive_label("Secondary", sec_id),
                name=f"arch:{actor_id}:secondary:{i}",
                classes="equip-btn",
            ))

        sec_list = archives.get("secondary", [])
        if len(sec_list) < 4:
            panel.mount(Button(
                " + Add Secondary",
                name=f"arch:{actor_id}:addsec",
                classes="equip-btn",
            ))

    # ---------- leveling tab ----------

    def _render_leveling_tab(self, panel, actor_id: str, data: dict):
        ledger = data.get("ledger", [])
        level = len(ledger) + 1

        panel.mount(Static(f"  Current Level: {level}", classes="section-title"))
        row = Horizontal(classes="slot-row")
        panel.mount(row)
        row.mount(Button("+1", name=f"grow:{actor_id}:1", classes="grow-btn"))
        row.mount(Button("+5", name=f"grow:{actor_id}:5", classes="grow-btn"))
        row.mount(Button("+10", name=f"grow:{actor_id}:10", classes="grow-btn"))
        row.mount(Button("Reset", name=f"grow:{actor_id}:reset", classes="grow-btn"))

        # Show what's currently equipped (what growth will use)
        panel.mount(Static(""))
        panel.mount(Static(" Equipped Archives (used for growth)", classes="section-title"))
        archives = data.get("archives", {})
        primary = archives.get("primary")
        if primary:
            try:
                arch = load_archive(primary)
                gains = arch.get("primary_growth", {})
                gains_str = ", ".join(f"{k}+{v}/lvl" for k, v in gains.items())
                panel.mount(Static(f"  Primary: {arch['name']}  ({gains_str})"))
            except FileNotFoundError:
                panel.mount(Static(f"  Primary: {primary} (not found)"))
        else:
            panel.mount(Static("  Primary: (none)"))

        for sec_id in archives.get("secondary", []):
            if sec_id:
                try:
                    arch = load_archive(sec_id)
                    gains = arch.get("secondary_growth", {})
                    gains_str = ", ".join(f"{k}+{v}/lvl" for k, v in gains.items())
                    panel.mount(Static(f"  Secondary: {arch['name']}  ({gains_str})"))
                except FileNotFoundError:
                    panel.mount(Static(f"  Secondary: {sec_id} (not found)"))

        # Ledger summary
        if ledger:
            panel.mount(Static(""))
            panel.mount(Static(" Growth Ledger", classes="section-title"))
            # Summarize: group consecutive levels with same archive config
            segments = self._summarize_ledger(ledger)
            for seg in segments:
                panel.mount(Static(f"  L{seg['from']}-L{seg['to']}: {seg['desc']}"))

        # Stats preview
        panel.mount(Static(""))
        panel.mount(Static(" Stats", classes="section-title"))
        stats = self._compute_current_stats(actor_id)
        panel.mount(Static(self._format_stats_detailed(data, stats), classes="stat-summary"))

    def _summarize_ledger(self, ledger: list[dict]) -> list[dict]:
        """Group consecutive levels with identical archive configs."""
        if not ledger:
            return []

        segments = []
        current_desc = self._ledger_entry_desc(ledger[0])
        current_from = ledger[0]["level"]

        for entry in ledger[1:]:
            desc = self._ledger_entry_desc(entry)
            if desc != current_desc:
                segments.append({"from": current_from, "to": entry["level"] - 1, "desc": current_desc})
                current_desc = desc
                current_from = entry["level"]

        segments.append({"from": current_from, "to": ledger[-1]["level"], "desc": current_desc})
        return segments

    def _ledger_entry_desc(self, entry: dict) -> str:
        parts = []
        for e in entry.get("entries", []):
            if e["source"] == "character":
                parts.append("character")
            elif e["source"] == "archive":
                parts.append(f"{e['id']} ({e['slot']})")
        return " + ".join(parts)

    # ---------- stat computation ----------

    def _compute_current_stats(self, actor_id: str) -> dict[str, int]:
        """Compute stats from base + ledger + equipment."""
        data = self._working_data[actor_id]
        base = data["stats"]
        growth = data.get("growth", {})
        ledger = data.get("ledger", [])
        equip_bonuses = self._get_equip_bonuses(data)

        if ledger:
            scaled = compute_stats_from_ledger(base, growth, ledger)
        else:
            scaled = dict(base)

        # Add equipment
        for stat, val in equip_bonuses.items():
            scaled[stat] = scaled.get(stat, 0) + val

        return scaled

    def _get_equip_bonuses(self, data: dict) -> dict[str, int]:
        bonuses: dict[str, int] = {}
        for slot, eid in (data.get("equipment") or {}).items():
            if eid and _find_equipment_file(eid):
                try:
                    item = load_equipment(eid)
                    for s, v in item.get("stat_bonuses", {}).items():
                        bonuses[s] = bonuses.get(s, 0) + v
                except FileNotFoundError:
                    pass
        return bonuses

    def _format_stats(self, data: dict, stats: dict[str, int]) -> str:
        base = data["stats"]
        parts = []
        for stat in STAT_NAMES:
            total = stats.get(stat, 0)
            b = base.get(stat, 0)
            diff = total - b
            if diff > 0:
                parts.append(f"{STAT_LABELS[stat]}:{total}({b}+{diff})")
            else:
                parts.append(f"{STAT_LABELS[stat]}:{total}")
        hp = stats.get("hp", 0)
        hp_base = base.get("hp", 0)
        hp_diff = hp - hp_base
        hp_str = f"HP:{hp}" + (f"({hp_base}+{hp_diff})" if hp_diff else "")
        return f"  {hp_str}  {' '.join(parts)}"

    def _format_stats_detailed(self, data: dict, stats: dict[str, int]) -> str:
        base = data["stats"]
        equip = self._get_equip_bonuses(data)
        lines = []

        hp = stats.get("hp", 0)
        hp_base = base.get("hp", 0)
        hp_equip = equip.get("hp", 0)
        hp_growth = hp - hp_base - hp_equip
        lines.append(f"  HP: {hp} (base:{hp_base} +growth:{hp_growth} +equip:{hp_equip})")

        for stat in STAT_NAMES:
            total = stats.get(stat, 0)
            b = base.get(stat, 0)
            e = equip.get(stat, 0)
            g = total - b - e
            lines.append(f"  {STAT_LABELS[stat]}:{total} (base:{b} +growth:{g} +equip:{e})")

        return "\n".join(lines)

    # ---------- labels ----------

    def _equip_label(self, slot: str, equip_id: str | None) -> str:
        slot_name = SLOT_LABELS.get(slot, slot)
        if equip_id:
            try:
                item = load_equipment(equip_id)
                bonuses = ", ".join(f"{k}+{v}" for k, v in item.get("stat_bonuses", {}).items())
                return f"{slot_name}: {item['name']}  ({bonuses})"
            except FileNotFoundError:
                return f"{slot_name}: {equip_id} (not found)"
        return f"{slot_name}: (empty)"

    def _archive_label(self, slot_type: str, archive_id: str | None) -> str:
        if not archive_id:
            return f"  {slot_type}: (empty)"
        try:
            arch = load_archive(archive_id)
            trait = arch.get("required_trait", "?")
            growth = arch.get("primary_growth" if slot_type == "Primary" else "secondary_growth", {})
            growth_str = ", ".join(f"{k}+{v}" for k, v in growth.items())
            return f"  {slot_type}: {arch['name']}  [trait:{trait}]  ({growth_str})"
        except FileNotFoundError:
            return f"  {slot_type}: {archive_id} (not found)"

    # ---------- input ----------

    @on(Button.Pressed)
    def on_button(self, event: Button.Pressed) -> None:
        name = event.button.name or ""

        if name.startswith("roster:"):
            self._selected = name[7:]
            self._update_roster_highlight()
            self._refresh_detail()

        elif name.startswith("tab:"):
            self._active_tab = name[4:]
            self._refresh_detail()

        # Equipment: clear slot
        elif name.startswith("clear_equip:"):
            parts = name.split(":")
            self._apply_equipment(parts[1], parts[2], None)

        # Equipment: open choices
        elif name.startswith("slot:"):
            parts = name.split(":")
            self._show_equipment_choices(parts[1], parts[2])

        # Equipment: pick item
        elif name.startswith("pick_equip:"):
            parts = name.split(":")
            self._apply_equipment(parts[1], parts[2], parts[3])

        # Archive: clear
        elif name.startswith("clear_arch:"):
            parts = name.split(":")
            actor_id = parts[1]
            slot_type = parts[2]
            sec_index = int(parts[3]) if len(parts) > 3 else None
            self._apply_archive(actor_id, slot_type, None, sec_index)

        # Archive: open choices
        elif name.startswith("arch:"):
            parts = name.split(":")
            actor_id = parts[1]
            arch_type = parts[2]
            if arch_type == "addsec":
                self._show_archive_choices(actor_id, "secondary")
            elif arch_type == "primary":
                self._show_archive_choices(actor_id, "primary")
            elif arch_type == "secondary" and len(parts) > 3:
                self._show_archive_choices(actor_id, "secondary", int(parts[3]))

        # Archive: pick
        elif name.startswith("pick_arch:"):
            parts = name.split(":")
            actor_id = parts[1]
            slot_type = parts[2]
            archive_id = parts[3]
            sec_index = int(parts[4]) if len(parts) > 4 else None
            self._apply_archive(actor_id, slot_type, archive_id, sec_index)

        # Leveling: grow or reset
        elif name.startswith("grow:"):
            parts = name.split(":")
            actor_id = parts[1]
            action = parts[2]
            self._handle_grow(actor_id, action)

    # ---------- equipment choices ----------

    def _show_equipment_choices(self, actor_id: str, slot: str):
        data = self._working_data[actor_id]
        allowed = (data.get("allowed_equipment") or {}).get(
            "accessory" if slot.startswith("acc") else slot, []
        )
        all_items = list_equipment("accessory" if slot.startswith("acc") else slot)
        valid = [item for item in all_items if item.get("type") in allowed]

        panel = self.query_one("#detail-panel")
        for old in list(panel.query(".choice-btn")):
            old.remove()

        # Find the Horizontal row containing the slot button
        trigger_row = None
        for btn in panel.query("Button"):
            if btn.name == f"slot:{actor_id}:{slot}":
                trigger_row = btn.parent
                break

        for item in valid:
            bonuses = ", ".join(f"{k}+{v}" for k, v in item.get("stat_bonuses", {}).items())
            label = f"  > {item['name']}  ({bonuses})"
            btn = Button(label, name=f"pick_equip:{actor_id}:{slot}:{item['id']}",
                         classes="choice-btn equip-btn")
            if trigger_row:
                panel.mount(btn, after=trigger_row)
                trigger_row = btn
            else:
                panel.mount(btn)

    def _apply_equipment(self, actor_id: str, slot: str, equip_id: str | None):
        data = self._working_data[actor_id]
        if "equipment" not in data:
            data["equipment"] = {}
        data["equipment"][slot] = equip_id
        self._refresh_detail()

    # ---------- archive choices ----------

    def _show_archive_choices(self, actor_id: str, slot_type: str, sec_index: int | None = None):
        data = self._working_data[actor_id]
        traits = data.get("traits", [])
        all_archives = list_archives()
        valid = [a for a in all_archives if a.get("required_trait") in traits]

        if slot_type == "primary":
            trigger_name = f"arch:{actor_id}:primary"
        elif sec_index is not None:
            trigger_name = f"arch:{actor_id}:secondary:{sec_index}"
        else:
            trigger_name = f"arch:{actor_id}:addsec"

        panel = self.query_one("#detail-panel")
        for old in list(panel.query(".choice-btn")):
            old.remove()

        # Find the row or button that triggered this
        trigger_row = None
        for btn in panel.query("Button"):
            if btn.name == trigger_name:
                trigger_row = btn.parent if isinstance(btn.parent, Horizontal) else btn
                break

        for arch in valid:
            growth_key = "primary_growth" if slot_type == "primary" else "secondary_growth"
            growth = arch.get(growth_key, {})
            growth_str = ", ".join(f"{k}+{v}" for k, v in growth.items())
            skills = [s["skill"] for s in arch.get("skills", [])]
            skill_str = ", ".join(skills)
            label = f"  > {arch['name']}  ({growth_str})  Skills: {skill_str}"
            sec_part = f":{sec_index}" if sec_index is not None else ""
            btn = Button(label, name=f"pick_arch:{actor_id}:{slot_type}:{arch['id']}{sec_part}",
                         classes="choice-btn equip-btn")
            if trigger_row:
                panel.mount(btn, after=trigger_row)
                trigger_row = btn
            else:
                panel.mount(btn)

    def _apply_archive(self, actor_id: str, slot_type: str,
                       archive_id: str | None, sec_index: int | None):
        data = self._working_data[actor_id]
        if "archives" not in data:
            data["archives"] = {"primary": None, "secondary": []}

        if slot_type == "primary":
            data["archives"]["primary"] = archive_id
        else:
            sec_list = data["archives"].get("secondary", [])
            if sec_index is not None:
                if archive_id is None:
                    if sec_index < len(sec_list):
                        sec_list.pop(sec_index)
                elif sec_index < len(sec_list):
                    sec_list[sec_index] = archive_id
            else:
                if archive_id:
                    sec_list.append(archive_id)
            data["archives"]["secondary"] = sec_list

        self._refresh_detail()

    # ---------- leveling ----------

    def _handle_grow(self, actor_id: str, action: str):
        data = self._working_data[actor_id]

        if action == "reset":
            data["ledger"] = []
            self._refresh_detail()
            return

        count = int(action)
        if "ledger" not in data:
            data["ledger"] = []

        ledger = data["ledger"]
        current_level = len(ledger) + 1
        archives = data.get("archives", {})

        for i in range(count):
            new_level = current_level + i + 1
            if new_level > 99:
                break

            entries = [{"source": "character"}]

            primary = archives.get("primary")
            if primary:
                entries.append({"source": "archive", "id": primary, "slot": "primary"})

            for sec_id in archives.get("secondary", []):
                if sec_id:
                    entries.append({"source": "archive", "id": sec_id, "slot": "secondary"})

            ledger.append({"level": new_level, "entries": entries})

        self._refresh_detail()

    # ---------- save / discard ----------

    def action_save(self) -> None:
        for aid in self._actors:
            self.app.actor_overrides[aid] = self._working_data[aid]
        self.app.persistent_party = None
        self.app.pop_screen()

    def action_discard(self) -> None:
        self.app.pop_screen()

    def action_switch_tab(self) -> None:
        self._active_tab = "leveling" if self._active_tab == "equipment" else "equipment"
        self._refresh_detail()
