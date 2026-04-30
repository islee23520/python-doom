# Project Prompt And Interview Record

This file preserves the original request and the choices made during the Ouroboros interview so the project can be continued without losing intent.

## Original User Request

```text
pyxel 이용해서 https://github.com/islee23520/osgameclones/blob/master/games/i.yaml 둠 같은 게임을 만들거야 둠은 둠인데 탑다운 형태의 둠을 만들거야 어셋은 둠처럼 보여야 하는데 agentsprite2d 스킬을 써서 어셋을 만들거야 기본 게임플레인 총쏘기 에너미 에이 구현 클래식 둠같은 ui 만들어야해
```

## Interview Decisions

- MVP scope: single-room combat.
- Controls: keyboard 8-direction movement.
- Shooting: keyboard 8-direction shooting.
- Screen size: `320x240`.
- UI priority: Doom-inspired bottom HUD first.
- Clear condition: switch/exit.
- Enemy count: three types.
- Enemy AI: melee, ranged, and tank.
- Asset plan: placeholder primitives first, Doom-like sprites later.
- Sprite workflow: use `generate2dsprite` later for Doom-like assets.
- Map format: YAML data.
- Weapon model: Doom-style slots.
- Completion target: playable MVP.
- Output preference: Seed/spec first.
- Runtime preference: use `AGENTS.md` and OpenCode backend.

## Workflow Constraints

- Use OpenCode as the Ouroboros runtime backend.
- Keep project guidance in `AGENTS.md`, not `CLAUDE.md`.
- Prefer Seed/specification-first workflow for non-trivial features.
- Keep command routing through the installed Ouroboros/OpenCode bridge rather than adding project-local command shims.

## Seed-Style Acceptance Criteria

1. The game launches as a Pyxel application.
2. Player can move in 8 directions inside a single room.
3. Player can shoot in 8 directions using keyboard controls.
4. YAML level data defines room size, walls/obstacles, enemy placement, and exit/switch placement.
5. Player projectiles can damage and defeat enemies.
6. Enemies can damage the player.
7. Three enemy archetypes exist: melee chaser, ranged attacker, and tank enemy.
8. Health reaching zero triggers game over.
9. Reaching or activating the exit/switch triggers level clear.
10. Bottom HUD shows Doom-inspired status information including health, ammo, weapon slots, and a face/status panel area.
11. MVP is playable end-to-end with placeholder visuals.

## Current Implementation Summary

- Runtime package: `python_doom`.
- Main entry points: `python -m python_doom`, `python main.py`, and script entry `python-doom`.
- Level files: `data/levels/sector_01.yaml` and packaged copy `python_doom/levels/sector_01.yaml`.
- Core systems:
  - `python_doom/app.py`: Pyxel app, game loop, drawing, HUD integration, game-over and level-clear flow.
  - `python_doom/controls.py`: movement and shooting vectors.
  - `python_doom/player.py`: player movement, HP, ammo, i-frames, firing cooldown.
  - `python_doom/enemies.py`: melee chaser, ranged attacker, tank brute, enemy projectiles.
  - `python_doom/projectiles.py`: player projectile movement, collision, damage, despawn.
  - `python_doom/level.py`: YAML level loading and collision helpers.
  - `python_doom/objectives.py`: switch/exit state machine.
  - `python_doom/hud.py`: Doom-like bottom panel helpers.
- Validation:
  - `uv run python tests/test_ac8_game_over.py` passes `13/13`.
  - `uv run python dev_shell.py verify` runs tests, compileall, and a Pyxel `headless=True` smoke check.
  - `uv build` creates wheel and sdist.
  - `uv run python dev_shell.py pack-app` creates a PyInstaller bundle under `dist/python-doom/`.

## Follow-Up Ideas

- Replace placeholder primitives with generated Doom-like sprites via `generate2dsprite`.
- Add dedicated tests for movement/collision, YAML loader validation, enemy AI, and switch/exit objectives.
- Add sound effects for shooting, enemy death, level clear, and game over.
- Add multiple rooms or levels after the MVP is stable.
