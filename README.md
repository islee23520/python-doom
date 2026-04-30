# python-doom

A Pyxel-powered top-down Doom-like MVP built from an Ouroboros/OpenCode specification-first workflow.

This project is part of the Indie School 2026 programming class held in Daejeon, South Korea.

The game is intentionally small: one room, keyboard 8-direction movement, arrow-key 8-direction shooting, three enemy archetypes, YAML-authored level data, switch/exit clear condition, placeholder Doom-like visuals, and a bottom status HUD inspired by classic Doom.

## Requirements

- Python 3.14+
- uv

## Run

```bash
uv run python -m python_doom
```

You can also use the convenience launcher:

```bash
uv run python main.py
```

## Controls

- Move: `W`, `A`, `S`, `D`
- Shoot: arrow keys
- Quit: `Esc`
- On game over: `R` to restart, `Q` to quit

## Development Shell

Use the root TUI for common tasks:

```bash
uv run python dev_shell.py
```

Direct commands are also available:

```bash
uv run python dev_shell.py verify
uv run python dev_shell.py test
uv run python dev_shell.py compile
uv run python dev_shell.py smoke
uv run python dev_shell.py build
uv run python dev_shell.py pack-app
uv run python dev_shell.py clean
```

## VS Code

This repository includes `.vscode` configuration:

- Launch `Run Python Doom` to debug the game.
- Launch `Run Dev TUI` to debug the helper shell.
- Run tasks such as `Run game`, `Test`, `Compile`, `Headless smoke`, `Build wheel and sdist`, and `Pack app with PyInstaller`.

## Test And Build

```bash
uv run python tests/test_ac8_game_over.py
uv run python -m compileall python_doom tests main.py dev_shell.py
uv build
```

Standalone app packaging uses PyInstaller through uv:

```bash
uv run python dev_shell.py pack-app
```

The packaged executable is written under `dist/python-doom/`.

## Level Data

The source level lives at `data/levels/sector_01.yaml`. A packaged copy is included at `python_doom/levels/sector_01.yaml` so wheels and PyInstaller builds can run without depending on the repository layout.

## Project Prompt

See `PROMPT.md` for the original user request, interview decisions, Seed-style acceptance criteria, and workflow constraints used to build this MVP.
