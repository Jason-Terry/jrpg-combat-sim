# IMO JRPG Combat Sim

Terminal UI combat simulator for the *In Memory Of* JRPG project. Built with [Textual](https://textual.textualize.io/) and [Rich](https://rich.readthedocs.io/). Runs interactive turn-based battles, scripted encounters, and large batch AI vs AI simulations from the command line.

## Requirements

* Python 3.13 or newer
* [uv](https://docs.astral.sh/uv/) for dependency management

If you do not have uv installed:

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

## Install

```bash
git clone git@github.com:Jason-Terry/jrpg-combat-sim.git
cd jrpg-combat-sim
uv sync
```

`uv sync` reads `pyproject.toml` and `uv.lock`, creates a virtual environment under `.venv/`, and installs every dependency at the exact version pinned in the lock file.

## Run

Interactive Textual UI:

```bash
uv run combat-sim
```

Equivalent shortcut via [poethepoet](https://poethepoet.natn.io/):

```bash
uv run poe play
```

Batch simulation (run many encounters back to back, write per-batch logs to `logs/`):

```bash
uv run poe sim
```

Textual development mode (live reload and inspector window):

```bash
uv run poe dev
```

## Combat data

All combat content is JSON, edited in place. No rebuild required, just rerun.

```
configs/
  actors/             party and enemy stat blocks
  archives/           Archive ability sets
  equipment/          weapons and gear
  skills/             skill definitions
  encounters/         scripted encounter setups
  combat_config.json  global combat tuning
```

## Project layout

```
src/combat_sim/
  app.py              Textual app entry point
  batch.py            non-interactive batch runner
  engine.py           turn loop, action resolution
  formulas.py         damage and outcome math
  models.py           Actor, Skill, Encounter, etc.
  config.py           JSON loaders
  ai.py, ai_dsl.py    enemy AI engine and rule DSL
  ai_party.py         AI party controller for batch mode
  scaling.py          stat scaling by level
  status.py           buffs, debuffs, ongoing effects
  events.py           event bus for UI subscribers
  logger.py           batch logging
  game.py             session and run state
  screens/            Textual screens (combat, menu, party, encounters)
```

## License

Private. All rights reserved.
