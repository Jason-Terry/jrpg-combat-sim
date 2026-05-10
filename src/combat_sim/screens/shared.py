"""Shared constants and helpers for TUI screens."""

STAT_NAMES = ["might", "vigor", "mind", "ward", "grace", "presence"]
STAT_LABELS = {"might": "MIG", "vigor": "VIG", "mind": "MND",
               "ward": "WRD", "grace": "GRC", "presence": "PRS"}
EQUIP_SLOTS = ["weapon", "armor", "helm", "acc1", "acc2", "acc3"]
SLOT_LABELS = {"weapon": "Weapon", "armor": "Armor", "helm": "Helm",
               "acc1": "Acc 1", "acc2": "Acc 2", "acc3": "Acc 3"}


def slug(name: str) -> str:
    """Turn a display name into a valid Textual CSS id."""
    return name.lower().replace(" ", "-").replace("'", "")
