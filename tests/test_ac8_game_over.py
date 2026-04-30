"""AC 8 verification: health reaching zero triggers game over.

This is the executable artifact that pins the **AC 8 contract**: when
the player's HP reaches zero (from *any* damage source), the game
must enter a stable game-over state — input is ignored except for
restart/quit, all gameplay simulation freezes, and the ``YOU DIED``
overlay renders on top of the playfield + HUD until the player
restarts (R) or quits (Q).

The infrastructure for this lose-loop was originally introduced
opportunistically while AC 6 ("Enemies can damage the player") was
landing — see ``app.py``'s ``_handle_game_over_input``,
``_reset_level``, and ``_draw_game_over_overlay`` (and the matching
``Player.alive`` property in ``player.py``). AC 8 is the contract
those pieces serve; this script is the canonical proof that the
contract holds.

Why a hand-rolled script instead of pytest
------------------------------------------

The project does not (yet) ship pytest as a dependency — earlier ACs
verified themselves with ``uv run`` smoke tests, and that pattern
continues here. The script is invocable via::

    uv run python tests/test_ac8_game_over.py

It exits non-zero on any contract violation (via ``assert``), so a
future CI step can wire it in directly without pulling in a test
framework. If/when pytest lands as a dev-dep, the existing
``test_*`` function names below are already shaped for collection.

Pyxel headless harness
----------------------

The ``Game`` constructor calls ``pyxel.init`` (which would open a
window) and the draw callback issues real ``pyxel.rect`` /
``pyxel.text`` calls. To run headlessly we patch only the **I/O
surface** of the pyxel module — ``init``, ``run``, ``cls``, the
shape primitives, ``text``, ``quit``, and the input pollers ``btn``
/ ``btnp`` — leaving the key-code constants intact so the rest of
the codebase (e.g. ``controls.py``'s ``MOVE_UP_KEYS = (pyxel.KEY_W,)``
module-level binding) keeps importing cleanly. The patches are
installed via ``unittest.mock.patch.object`` inside a context-managed
``ExitStack`` so a script-level ``finally`` always tears them down,
matching how a future pytest fixture would.
"""

from __future__ import annotations

import contextlib
import sys
import unittest.mock as mock
from pathlib import Path

# Make the project root importable when running this script directly
# (``uv run python tests/test_ac8_game_over.py``). pytest collection
# would handle this for us, but we don't depend on pytest.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


def _install_pyxel_io_stubs(stack: contextlib.ExitStack) -> tuple[set[int], set[int], list[int], list[tuple[int, int, str, int]]]:
    """Patch pyxel's I/O surface so ``Game()`` can run without a window.

    Returns ``(held_keys, pressed_keys, quit_calls, text_calls)``:

    * ``held_keys`` — mutate to control ``pyxel.btn`` returns.
    * ``pressed_keys`` — mutate to control ``pyxel.btnp`` returns.
    * ``quit_calls`` — counter incremented each time game code calls
      ``pyxel.quit`` (used by the Q-key test to verify wiring).
    * ``text_calls`` — list of text rendering calls.

    The pyxel ``KEY_*`` constants are intentionally **not** patched —
    they're consumed at import time by ``python_doom.controls`` and
    must remain real ints.
    """
    import pyxel  # type: ignore[import-not-found]  # imported lazily so the patch happens before Game

    held_keys: set[int] = set()
    pressed_keys: set[int] = set()
    quit_calls: list[int] = []
    text_calls: list[tuple[int, int, str, int]] = []

    def _btn(key: int) -> bool:
        return key in held_keys

    def _btnp(key: int, *_: object, **__: object) -> bool:
        return key in pressed_keys

    def _quit() -> None:
        quit_calls.append(1)

    def _text(x: int, y: int, s: str, col: int) -> None:
        text_calls.append((x, y, s, col))

    no_op = lambda *a, **k: None  # noqa: E731 — terse stub is fine here

    stack.enter_context(mock.patch.object(pyxel, "init", no_op))
    stack.enter_context(mock.patch.object(pyxel, "run", no_op))
    stack.enter_context(mock.patch.object(pyxel, "cls", no_op))
    stack.enter_context(mock.patch.object(pyxel, "rect", no_op))
    stack.enter_context(mock.patch.object(pyxel, "rectb", no_op))
    stack.enter_context(mock.patch.object(pyxel, "circ", no_op))
    stack.enter_context(mock.patch.object(pyxel, "circb", no_op))
    stack.enter_context(mock.patch.object(pyxel, "line", no_op))
    stack.enter_context(mock.patch.object(pyxel, "text", _text))
    stack.enter_context(mock.patch.object(pyxel, "quit", _quit))
    stack.enter_context(mock.patch.object(pyxel, "btn", _btn))
    stack.enter_context(mock.patch.object(pyxel, "btnp", _btnp))

    return held_keys, pressed_keys, quit_calls, text_calls


# ---------------------------------------------------------------------------
# Player-level contract
# ---------------------------------------------------------------------------
# These tests don't need pyxel at all — they exercise the pure
# ``Player`` HP / alive contract that the game-over branch keys off.


def test_fresh_player_is_alive_at_full_hp() -> None:
    from python_doom.level import PlayerSpawn
    from python_doom.player import Player

    p = Player.from_spawn(PlayerSpawn(col=1, row=1), tile_size=20)
    assert p.hp == p.max_hp, f"fresh player should be at max HP, got {p.hp}/{p.max_hp}"
    assert p.alive is True, "fresh player must be alive"


def test_lethal_damage_clamps_hp_to_zero_and_trips_alive() -> None:
    """The AC 8 trigger: damage exceeding remaining HP -> alive == False."""
    from python_doom.level import PlayerSpawn
    from python_doom.player import Player

    p = Player.from_spawn(PlayerSpawn(col=1, row=1), tile_size=20)
    inflicted = p.take_damage(p.max_hp + 50)  # overkill
    assert inflicted is True, "overkill damage must register as inflicted"
    assert p.hp == 0, f"HP must clamp to 0 (no negative HP), got {p.hp}"
    assert p.alive is False, "AC 8: HP=0 must flip alive to False"


def test_dead_player_cannot_fire() -> None:
    """A dead player's auto-fire stream must stop immediately."""
    from python_doom.level import PlayerSpawn
    from python_doom.player import Player

    p = Player.from_spawn(PlayerSpawn(col=1, row=1), tile_size=20)
    p.take_damage(p.max_hp)
    assert not p.alive
    assert p.can_fire is False, "AC 8: dead player must not fire"


def test_non_lethal_damage_keeps_player_alive() -> None:
    """Sanity guard: only HP=0 trips the game-over state."""
    from python_doom.level import PlayerSpawn
    from python_doom.player import Player

    p = Player.from_spawn(PlayerSpawn(col=1, row=1), tile_size=20)
    p.take_damage(1)
    assert p.hp == p.max_hp - 1
    assert p.alive is True, "1 HP of damage must NOT trigger game over"


# ---------------------------------------------------------------------------
# Game-level contract
# ---------------------------------------------------------------------------
# These tests boot a real ``Game`` (with pyxel I/O stubbed) so they
# exercise the actual update / draw branches that fire on game-over.


def test_game_over_freezes_simulation() -> None:
    """When the player dies, enemies/projectiles/objectives must all freeze."""
    with contextlib.ExitStack() as stack:
        _install_pyxel_io_stubs(stack)
        from python_doom.app import Game

        g = Game()
        # Drain HP directly — AC 6 covers the enemy-AI -> damage path,
        # but AC 8 only commits to "HP=0 triggers game over", regardless
        # of the source. Setting hp = 0 exercises the trigger in
        # isolation.
        g.player.hp = 0
        assert not g.player.alive

        enemy_pos_before = [(e.x, e.y) for e in g.enemies]
        proj_count_before = len(g.projectiles)
        eproj_count_before = len(g.enemy_projectiles)
        switch_before = g.objectives.switch_activated
        cleared_before = g.objectives.level_cleared

        # Run several update ticks. The game-over short-circuit at the
        # top of Game.update should bail before any AI / projectile /
        # objective work runs.
        for _ in range(10):
            g.update()

        enemy_pos_after = [(e.x, e.y) for e in g.enemies]
        assert enemy_pos_before == enemy_pos_after, (
            "AC 8: enemy AI must not advance while the player is dead"
        )
        assert len(g.projectiles) == proj_count_before, (
            "AC 8: player projectile list must not change on game over"
        )
        assert len(g.enemy_projectiles) == eproj_count_before, (
            "AC 8: enemy projectile list must not change on game over"
        )
        assert g.objectives.switch_activated == switch_before
        assert g.objectives.level_cleared == cleared_before, (
            "AC 8: a dead player must NOT be able to clear the level"
        )


def test_game_over_draw_is_safe() -> None:
    """``Game.draw`` must paint the lose overlay without crashing."""
    with contextlib.ExitStack() as stack:
        _install_pyxel_io_stubs(stack)
        from python_doom.app import Game

        g = Game()
        g.player.hp = 0
        # If the overlay path threw (e.g. None deref, missing color),
        # this would surface immediately. The pyxel draw primitives are
        # stubbed to no-op, so a clean return == the layer composes.
        g.draw()


def test_r_key_resets_level_after_death() -> None:
    """Pressing R on the game-over screen restores the run."""
    with contextlib.ExitStack() as stack:
        held, pressed, _quit_calls, _text_calls = _install_pyxel_io_stubs(stack)
        import pyxel  # type: ignore[import-not-found]

        from python_doom.app import Game

        g = Game()
        enemies_originally_alive = sum(1 for e in g.enemies if e.alive)

        # Kill the player, then mid-life some game state so we can
        # verify reset truly rebuilds (rather than just reviving HP).
        g.player.hp = 0
        for e in g.enemies:
            e.hp = 0  # kill every enemy
        assert sum(1 for e in g.enemies if e.alive) == 0

        pressed.add(pyxel.KEY_R)
        g.update()
        pressed.discard(pyxel.KEY_R)

        assert g.player.alive, "AC 8: R must revive the player"
        assert g.player.hp == g.player.max_hp, "AC 8: R must heal to max HP"
        revived = sum(1 for e in g.enemies if e.alive)
        assert revived == enemies_originally_alive, (
            f"AC 8: R must restore the enemy roster ({revived}/{enemies_originally_alive})"
        )
        assert g.objectives.level_cleared is False
        assert g.objectives.switch_activated is False


def test_q_key_calls_pyxel_quit() -> None:
    """Q on the game-over screen wires through to ``pyxel.quit``."""
    with contextlib.ExitStack() as stack:
        held, pressed, quit_calls, _text_calls = _install_pyxel_io_stubs(stack)
        import pyxel  # type: ignore[import-not-found]

        from python_doom.app import Game

        g = Game()
        g.player.hp = 0
        pressed.add(pyxel.KEY_Q)
        g.update()
        pressed.discard(pyxel.KEY_Q)
        assert len(quit_calls) == 1, (
            f"AC 8: Q must invoke pyxel.quit exactly once, got {len(quit_calls)}"
        )


def test_lethal_damage_via_take_damage_triggers_game_over_branch() -> None:
    """End-to-end: ``Player.take_damage`` -> Game.update freezes simulation.

    Confirms the full chain: the canonical damage funnel
    (``Player.take_damage``) reduces HP to zero, which flips
    ``Player.alive`` to False, which causes ``Game.update`` to take
    the game-over short-circuit on the very next tick.
    """
    with contextlib.ExitStack() as stack:
        _install_pyxel_io_stubs(stack)
        from python_doom.app import Game

        g = Game()
        # Burn through any active i-frames so the lethal hit isn't
        # absorbed (a freshly-spawned player has no i-frames, but
        # ticking is harmless and documents the intent).
        for _ in range(40):
            g.player.tick()

        assert g.player.take_damage(g.player.max_hp + 1) is True
        assert g.player.hp == 0
        assert not g.player.alive

        enemy_snapshot = [(e.x, e.y) for e in g.enemies]
        for _ in range(3):
            g.update()
        assert enemy_snapshot == [(e.x, e.y) for e in g.enemies], (
            "AC 8: lethal take_damage -> game-over freeze must hold"
        )


def test_hud_draws_face_ammo_arms() -> None:
    """The HUD must draw the face, ammo, and arms sections."""
    with contextlib.ExitStack() as stack:
        held, pressed, quit_calls, text_calls = _install_pyxel_io_stubs(stack)
        from python_doom.app import Game

        g = Game()
        g.draw()

        texts = [t[2] for t in text_calls]
        assert "AMMO" in texts, "HUD must draw AMMO text"
        assert "ARMS" in texts, "HUD must draw ARMS text"
        assert "HEALTH" in texts, "HUD must draw HEALTH text"
        assert "050" in texts, "HUD must draw ammo value"


def test_player_projectile_damages_enemy_and_is_spent() -> None:
    """A player bullet must damage a live enemy and disappear on contact."""
    with contextlib.ExitStack() as stack:
        _install_pyxel_io_stubs(stack)
        from python_doom.app import Game
        from python_doom.projectiles import Projectile

        g = Game()
        target = next(enemy for enemy in g.enemies if enemy.alive)
        starting_hp = target.hp
        bullet = Projectile(
            x=target.x,
            y=target.y,
            vx=0.0,
            vy=0.0,
            damage=7,
        )

        bullet.update(g.enemies, g.level)

        assert target.hp == starting_hp - 7, (
            "AC 5: player projectiles must reduce enemy HP on overlap"
        )
        assert bullet.alive is False, (
            "AC 5: a projectile must be spent after hitting an enemy"
        )


def test_killing_projectile_marks_enemy_dead() -> None:
    """A lethal player bullet must make the target stop counting as alive."""
    with contextlib.ExitStack() as stack:
        _install_pyxel_io_stubs(stack)
        from python_doom.app import Game
        from python_doom.projectiles import Projectile

        g = Game()
        target = next(enemy for enemy in g.enemies if enemy.alive)
        bullet = Projectile(
            x=target.x,
            y=target.y,
            vx=0.0,
            vy=0.0,
            damage=target.hp,
        )

        bullet.update(g.enemies, g.level)

        assert target.hp == 0
        assert target.alive is False, (
            "AC 5: a lethal projectile must defeat the enemy"
        )


def test_shoot_input_spawns_projectile_and_consumes_ammo() -> None:
    """Holding a shoot key should create one bullet and decrement ammo."""
    with contextlib.ExitStack() as stack:
        held, _pressed, _quit_calls, _text_calls = _install_pyxel_io_stubs(stack)
        import pyxel  # type: ignore[import-not-found]

        from python_doom.app import Game

        g = Game()
        starting_ammo = g.player.ammo
        held.add(pyxel.KEY_RIGHT)

        g.update()

        assert len(g.projectiles) == 1, (
            "AC 3: holding a shoot arrow must spawn a player projectile"
        )
        assert g.player.ammo == starting_ammo - 1, (
            "AC 10: firing must consume ammo reflected by the HUD"
        )


# ---------------------------------------------------------------------------
# Script entry point
# ---------------------------------------------------------------------------


def _all_tests() -> list:
    return [
        test_fresh_player_is_alive_at_full_hp,
        test_lethal_damage_clamps_hp_to_zero_and_trips_alive,
        test_dead_player_cannot_fire,
        test_non_lethal_damage_keeps_player_alive,
        test_game_over_freezes_simulation,
        test_game_over_draw_is_safe,
        test_r_key_resets_level_after_death,
        test_q_key_calls_pyxel_quit,
        test_lethal_damage_via_take_damage_triggers_game_over_branch,
        test_hud_draws_face_ammo_arms,
        test_player_projectile_damages_enemy_and_is_spent,
        test_killing_projectile_marks_enemy_dead,
        test_shoot_input_spawns_projectile_and_consumes_ammo,
    ]


def main() -> int:
    failures = 0
    tests = _all_tests()
    for fn in tests:
        try:
            fn()
        except AssertionError as exc:
            failures += 1
            print(f"FAIL {fn.__name__}: {exc}")
        except Exception as exc:  # pragma: no cover — surface env errors
            failures += 1
            print(f"ERROR {fn.__name__}: {type(exc).__name__}: {exc}")
        else:
            print(f"PASS {fn.__name__}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
