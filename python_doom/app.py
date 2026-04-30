"""Pyxel application bootstrap for python-doom.

This module wires up the Pyxel runtime with a 320x240 window, a fixed
60 FPS update loop, and the main update/draw callbacks.

Sub-AC 4 of AC 4 plugs the YAML level loader into the bootstrap: at
startup the game reads ``data/levels/sector_01.yaml`` (overridable via
the :class:`Game` constructor) and uses the parsed :class:`Level` to
seed the room. Walls, obstacles, the switch, the exit, and a
placeholder player marker are drawn from level data rather than being
hardcoded — so future levels are a drop-in YAML edit, no code change.

Sub-AC 1 of AC 7 lifts enemies out of the static level data into
runtime entities: each YAML enemy spawn is instantiated via
:func:`~python_doom.enemies.make_enemy` so the demon-archetype
:class:`~python_doom.enemies.MeleeChaser` can pursue the player and
deal contact damage every frame. Other archetypes still spawn (as
stationary placeholders) until their own sub-ACs land. Walls,
obstacles, switch, and exit are still drawn straight from level data.

Sub-AC 2 of AC 7 adds the imp-archetype
:class:`~python_doom.enemies.RangedAttacker`: imps maintain a
preferred standoff range and lob :class:`~python_doom.enemies.EnemyProjectile`
fireballs at the player on a fixed cooldown. The game loop drains
each enemy's pending projectiles after its update tick, advances all
in-flight projectiles, and culls the spent ones. Projectiles draw on
top of enemies but below the player so the marine sprite stays the
most prominent thing on screen.

The same per-frame projectile pipeline carries **Sub-AC 2 of AC 6**
(enemy ranged/projectile attacks that damage the player on
collision). The damage event itself lives inside
:meth:`~python_doom.enemies.EnemyProjectile.update` — on a player
overlap the projectile calls
:meth:`~python_doom.player.Player.take_contact_damage` and
despawns. That player method is the *same* funnel used by melee
contact (Sub-AC 1 of AC 6), so fireball damage shares the player's
i-frame window with every other contact source: the HUD's HP
readout drops, the hit-flash plays, and a second simultaneous
projectile is correctly absorbed by i-frames rather than stacking
two damage events in one frame. The game loop's only obligation
for AC 6.2 is therefore to keep ticking projectiles every frame
(which it already does for AC 7.2's flight motion) — there is no
separate ranged-damage handler in this module.

Sub-AC 3 of AC 7 wires the third archetype slot (grunt) to the
:class:`~python_doom.enemies.TankBrute`: a slow, heavily-armored
melee bruiser with a huge HP pool and high contact damage. No
new game-loop integration is required — the factory
:func:`~python_doom.enemies.make_enemy` returns the tank for every
``GRUNT`` spawn and the existing enemy update / draw loops handle
it uniformly with the demon and imp. The tank's ``radius`` is
larger than the other archetypes so it visibly fails to fit through
one-tile gaps; this falls out of the shared circle-vs-tile
collision primitive without any tank-specific rendering or
movement code.

Sub-AC 3 of AC 2 replaces the placeholder rectangle clamp with proper
room-boundary collision: the player now goes through
:meth:`Player.step_with_collision`, which integrates velocity per-axis
against :meth:`Level.circle_hits_solid` so the YAML-authored outer
wall ring (and any interior walls/obstacles) blocks movement. The
shared collision primitive is the same one the melee chaser already
uses, so player and enemies respect the same geometry.

Sub-AC 4 of AC 2 (this revision) factors the player render out of the
inline draw block and into its own :meth:`Game._draw_player` method,
called every frame from the Pyxel draw callback after the room
geometry, enemies, and enemy projectiles are painted. The placeholder
visual is a chunky body circle plus a darker outline ring — readable
as a Doom-marine silhouette at 320x240, but kept small and
self-contained so swapping in a generate2dsprite sheet (later AC) is
a single-method edit. The i-frame flash from Sub-AC 1 of AC 7 still
rides on top of the same draw call so contact-damage feedback stays
in one place.

AC 9 (this revision) wires the win loop: a new
:class:`~python_doom.objectives.Objectives` instance is created per
level and ticked from the update callback after the player's
post-collision position has been resolved. The objective state machine
is intentionally tiny — switch armed → switch activated (player walks
onto the lever) → level cleared (player walks onto the now-unlocked
exit). When the level is cleared the gameplay loop is *frozen*: the
player input pipeline, the enemy AI ticks, and the projectile
integrator are all skipped so the win banner renders against a stable
scene rather than a swarm that's still chewing the player's HP. The
HUD's switch / exit lines and a centered ``LEVEL CLEAR`` banner are
the visible signal the player needs to confirm the run ended in a
win; the banner is drawn over the playfield (above the HUD strip)
from :meth:`Objectives.draw_overlay` so the win-loop renderer stays
contained in the objectives module.

Sub-AC 3 of AC 3 (this revision) wires the player's bullets into the
game loop. Each frame, the update callback reads
:func:`~python_doom.controls.shoot_vector` for an 8-direction aim, and
— if the player's per-shot fire cooldown has elapsed — spawns a
:class:`~python_doom.projectiles.Projectile` from the player's center
along that direction via :meth:`Projectile.fired`, then calls
:meth:`Player.register_fire` to start the next cooldown. Spawned
bullets land in a game-owned ``self.projectiles`` list (mirroring the
``self.enemy_projectiles`` pattern from sub-AC 7.2): the update tick
advances each projectile via :meth:`Projectile.update` against the
live enemy roster and the level geometry, and the cull pass drops
spent bullets afterwards. The draw callback delegates to each live
projectile's own :meth:`Projectile.draw`, painted between the room
geometry / enemy projectiles and the player so a fresh tracer reads
clearly without hiding the marine. As with every other gameplay
system, the whole pipeline is gated by ``objectives.level_cleared``
so a victorious player's projectiles freeze with the rest of the
scene under the win banner.

Sub-AC 2 of AC 50202 (this revision) formalises the on-screen
damage-feedback contract that earlier ACs introduced opportunistically.
Two visible signals must fire whenever the player is hit:

1. **Sprite hit-flash / blink.** :meth:`Game._draw_player` now drives a
   three-phase flicker pattern off ``Player.invulnerable``: the marine
   alternates between a hot red (``COLOR_PLAYER_FLASH``) wash and the
   normal green body, and skips the outline on flash frames so the
   pulse reads as a solid alarm blob rather than a tinted ring. The
   pattern repeats every 4 frames (~15 Hz at 60 FPS) so the flash
   reads at a glance without becoming seizure-grade strobe. Hit-flash
   keys off the same :attr:`Player.invulnerable` window the damage
   funnel reloads in :meth:`Player.take_damage`, so any future damage
   source (hitscan, explosions, hazards) gets the same on-screen
   feedback for free.
2. **HUD HP indicator.** The bottom HUD strip now shows a classic
   Doom-style ``HEALTH NNN%`` readout plus a horizontal HP bar in
   :meth:`Game._draw_hp_indicator`. The numeric value and bar fill
   are both color-coded green / yellow / red against the player's
   current HP fraction (see :meth:`Game._hp_color`), so the player
   reads "I'm at risk" from the HUD without having to count pixels in
   the bar. While i-frames are active the readout pulses a small
   ``HIT!`` tag next to the bar — a redundant cue that confirms a
   damage event landed even if the player wasn't watching the marine
   sprite at the moment of contact.

The HP readout reads ``player.hp`` / ``player.max_hp`` directly and
is gated by no other state — it stays accurate whether the player is
moving, being hit, dead, or standing inside the level-clear banner.

Sub-AC 3 of AC 50203 (this revision) closes the lose-loop. When the
player's HP reaches zero (``not self.player.alive``) the game enters
a **game-over state** that mirrors AC 9's win-state freeze: input is
ignored except for two restart/quit keys, enemy AI / projectile
integration / objective ticking are all skipped, and a centered
``YOU DIED`` banner is painted on top of the playfield + HUD so the
player has an unmissable confirmation that the run ended in a loss.

Two keys are accepted while game-over is active (everything else is
swallowed):

* **R** — :meth:`Game._reset_level` rebuilds the player, the enemy
  roster, the in-flight projectile lists, and the objectives state
  machine from the cached level data, putting the player back at the
  YAML-defined spawn with full HP. The level itself is *not*
  re-parsed from disk — a designer who wants to try a new YAML
  layout still has to relaunch the process — but the runtime entities
  are all freshly constructed so any mid-run state (dead enemies,
  flipped switch, mid-air bullets) is wiped.
* **Q** — :func:`pyxel.quit` exits the game cleanly. Esc is already
  wired to the same exit via the ``quit_key`` argument to
  :func:`pyxel.init`, so Q is the secondary "from the keyboard" cue
  that sits next to R on the on-screen prompt; players who instinct-
  ively reach for Esc on a fail screen still get the same outcome.

The game-over check runs *before* the level-clear check in
:meth:`Game.update` so a player who dies on the same frame they
touch the exit gets the lose state (not a contested win — a dead
player did not, in any meaningful sense, clear the level). The
overlay is drawn last in :meth:`Game.draw` so it sits on top of the
HUD, the win banner (if it somehow rendered first), and every other
playfield layer — the fail state should never be partially obscured
by anything else on screen.
"""

from __future__ import annotations

from pathlib import Path

import pyxel  # type: ignore[import-not-found]

from python_doom import hud
from python_doom.controls import movement_vector, shoot_vector
from python_doom.enemies import Enemy, EnemyProjectile, RangedAttacker, make_enemy
from python_doom.level import (
    EnemyArchetype,
    Level,
    LevelLoadError,
    load_level,
)
from python_doom.objectives import Objectives
from python_doom.player import Player
from python_doom.projectiles import Projectile

# Doom-inspired palette references (final visuals come later).
SCREEN_WIDTH = 320
SCREEN_HEIGHT = 240
TARGET_FPS = 60
WINDOW_TITLE = "python-doom MVP"

# HUD layout constants (used by later ACs but defined here so the
# bootstrap matches the final screen layout).
HUD_HEIGHT = 40
PLAYFIELD_HEIGHT = SCREEN_HEIGHT - HUD_HEIGHT

# Default level shipped with the MVP. Prefer package data so wheel and
# PyInstaller builds work from any cwd; fall back to the editable-source
# root path for older checkouts that still keep levels outside the package.
DEFAULT_LEVEL_RESOURCE = "levels/sector_01.yaml"
DEFAULT_LEVEL_PATH = Path(__file__).resolve().parent / DEFAULT_LEVEL_RESOURCE
LEGACY_DEFAULT_LEVEL_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "levels" / "sector_01.yaml"
)


def _default_level_path() -> Path:
    if DEFAULT_LEVEL_PATH.exists():
        return DEFAULT_LEVEL_PATH
    return LEGACY_DEFAULT_LEVEL_PATH

# --- Pyxel default-palette colors used by the placeholder renderer -----------
# Pyxel ships a 16-color palette; the indices below are picked to read
# as Doom-ish without us having to swap palettes yet.
COLOR_BG = 0          # black
COLOR_FLOOR = 1       # navy — slightly lighter than bg so the room reads
COLOR_WALL = 4        # brown
COLOR_OBSTACLE = 13   # grey
COLOR_PLAYER = 11     # bright green (placeholder marine body)
COLOR_PLAYER_OUTLINE = 3  # dark green — outline ring around the body
# Sub-AC 2 of AC 50202: hit-flash wash applied to the player body while
# i-frames are active. Red rather than the older white "bright pulse"
# because red reads as damage at a glance and matches Doom's classic
# berserk/hit feedback. The flash blink pattern alternates between this
# color and :data:`COLOR_PLAYER` so the marine isn't ever fully
# invisible during i-frames (a true on/off blink masks player position
# and makes dodging worse, not better).
COLOR_PLAYER_FLASH = 8  # red flash on hit
COLOR_SWITCH = 10     # yellow (lever)
COLOR_EXIT = 12       # blue (door)
COLOR_HUD_BG = 1      # navy
COLOR_HUD_TEXT = 7    # white
# Sub-AC 2 of AC 50202: HP-bar fill colors, color-coded by remaining HP
# fraction so the player reads their risk state from the bar color
# rather than having to count pixels of fill width. Thresholds tuned in
# :meth:`Game._hp_color`.
COLOR_HP_HEALTHY = 11  # bright green   (>60% HP)
COLOR_HP_WARNING = 10  # yellow         (>30% HP)
COLOR_HP_DANGER = 8    # red            (<=30% HP, or dead)

# Sub-AC 3 of AC 50203: game-over banner palette. Black fill + red border
# so the lose state reads with the same urgency cue as the player HP-bar
# danger color, but visually distinct from the (yellow-bordered) win
# banner. White text for the title, a softer grey for the hint line so
# the eye lands on YOU DIED first and the input prompt second.
COLOR_GAMEOVER_BG = 0       # black
COLOR_GAMEOVER_BORDER = 8   # red — matches HP-bar danger
COLOR_GAMEOVER_TITLE = 8    # red — matches the border for a unified alarm cue
COLOR_GAMEOVER_HINT = 7     # white

# Per-archetype placeholder colors so all three enemy roles read distinctly
# at a glance. Final sprites replace these in a later AC.
ENEMY_COLORS: dict[EnemyArchetype, int] = {
    EnemyArchetype.GRUNT: 8,   # red
    EnemyArchetype.IMP: 9,     # orange
    EnemyArchetype.DEMON: 14,  # pink
}

# Imp fireball uses a hot two-tone disc so the projectile reads as a
# discrete moving threat against the navy floor — distinct from the
# orange imp body that fires it. Final sprites replace these later.
COLOR_ENEMY_PROJECTILE = 8        # red ring
COLOR_ENEMY_PROJECTILE_CORE = 10  # yellow core


class Game:
    """Top-level Pyxel application object.

    Pyxel is callback-driven: ``pyxel.run`` repeatedly invokes the
    update and draw callbacks we hand it. We keep this class small and
    explicit so that future ACs can plug in player, enemy, and level
    systems without restructuring the entry point.
    """

    def __init__(self, level_path: str | Path | None = None) -> None:
        # Load the level *before* pyxel.init so a malformed YAML fails
        # fast with a clear error instead of after a window has opened.
        path = Path(level_path) if level_path is not None else _default_level_path()
        self.level: Level = load_level(path)
        self._level_path: Path = path

        # Sub-AC 1 of AC 2: hydrate the Player entity from the YAML
        # player_spawn marker. The loader guarantees player_spawn is
        # non-None, so no defensive check is needed here. Movement
        # input + collision land in subsequent sub-ACs; for now the
        # player simply exists at its spawn coordinate.
        assert self.level.player_spawn is not None  # loader-enforced
        self.player: Player = Player.from_spawn(
            self.level.player_spawn,
            tile_size=self.level.tile_size,
        )

        # Sub-AC 1/2 of AC 7: instantiate runtime enemy entities from
        # the YAML spawn records. The factory routes each archetype to
        # its AI class — demon → MeleeChaser (sub-AC 7.1), imp →
        # RangedAttacker (sub-AC 7.2). The grunt resolves to a
        # stationary placeholder until its sub-AC lands. Spawn order
        # is preserved so update / draw iteration is deterministic.
        self.enemies: list[Enemy] = [
            make_enemy(spawn, tile_size=self.level.tile_size)
            for spawn in self.level.enemies
        ]

        # In-flight enemy projectiles (sub-AC 7.2). The list is owned
        # by the game loop, not by the imps that spawn the projectiles:
        # an imp can be despawned mid-volley without orphaning its
        # outstanding fireballs, and the renderer iterates a single
        # flat list rather than walking every enemy each frame.
        self.enemy_projectiles: list[EnemyProjectile] = []

        # In-flight player projectiles (sub-AC 3 of AC 3). Same
        # ownership pattern as ``enemy_projectiles`` above: the game
        # loop owns the list so a player whose stream of bullets is
        # mid-flight when they walk onto the exit doesn't leak the
        # outstanding shots, and the renderer iterates one flat
        # sequence. The spawn site below appends to this list; the
        # update tick advances each projectile against the live enemy
        # roster and culls spent ones.
        self.projectiles: list[Projectile] = []

        # AC 9 win-loop state. Owned by the game so the update / draw
        # callbacks share the same instance — flipping the switch in
        # ``update`` immediately surfaces in the next ``draw``'s HUD
        # readout, with no extra wiring needed.
        self.objectives: Objectives = Objectives()

        pyxel.init(
            SCREEN_WIDTH,
            SCREEN_HEIGHT,
            title=WINDOW_TITLE,
            fps=TARGET_FPS,
            quit_key=pyxel.KEY_ESCAPE,
        )
        # Frame counter is handy for placeholder visuals/animations.
        self._frame = 0

    def run(self) -> None:
        """Hand control over to the Pyxel main loop."""
        pyxel.run(self.update, self.draw)

    # ------------------------------------------------------------------
    # Pyxel callbacks
    # ------------------------------------------------------------------
    def update(self) -> None:
        self._frame += 1

        # Sub-AC 3 of AC 50203: game-over short-circuit. Checked
        # *before* the level-clear short-circuit so a player who dies
        # on the same frame they touch the exit gets the lose state
        # rather than a contested win. Only the restart / quit keys
        # are sampled while game-over is active — every other input is
        # swallowed (the player can't move, fire, or otherwise
        # influence the dead scene), and enemy AI / projectile
        # integration / objective ticking are all skipped so the
        # ``YOU DIED`` banner renders against a stable frozen scene.
        if not self.player.alive:
            self._handle_game_over_input()
            return

        # AC 9: once the level is cleared, freeze gameplay. Player
        # input is ignored, enemies stop chasing, projectiles stop
        # advancing — the win banner needs a stable scene to render
        # against, and continuing to drain the (now-victorious)
        # player's HP after they touched the exit would be a hostile
        # interaction. We still bump ``_frame`` above so any
        # animation that keys off it (e.g. a future banner pulse)
        # keeps ticking.
        if self.objectives.level_cleared:
            return

        # Sub-AC 2 of AC 2: 8-direction keyboard input (WASD + arrows)
        # with diagonal normalization. ``movement_vector`` returns
        # (0, 0) when no keys are held, so an idle frame zeros the
        # velocity and the player sits still.
        #
        # Sub-AC 3 of AC 2: room boundary collision. The placeholder
        # rectangle clamp is gone; ``Player.step_with_collision`` runs
        # a per-axis circle-vs-solid-tile check so the player cannot
        # leave the room through its outer wall ring (and slides along
        # walls on diagonal input instead of jamming on corners). The
        # same :meth:`Level.circle_hits_solid` primitive that backs the
        # melee chaser is reused here so player and enemies respect
        # the exact same wall geometry.
        vx, vy = movement_vector(pyxel.btn, self.player.speed)
        self.player.set_velocity(vx, vy)
        self.player.step_with_collision(self.level)
        # Sub-AC 1 of AC 7: tick the player's i-frame timer and let each
        # enemy advance one frame of AI. The chaser reads the player's
        # post-collision position so its pursuit tracks the *resolved*
        # location for the frame, not a one-frame-stale ghost.
        #
        # Sub-AC 3 of AC 3: ``Player.tick`` also advances the per-shot
        # fire cooldown alongside the i-frame timer, so the shoot
        # block below only spawns a bullet when ``can_fire`` is true.
        self.player.tick()

        # Sub-AC 3 of AC 3: spawn a player projectile if the player is
        # holding a fire arrow this frame and their per-shot cooldown
        # has elapsed. ``shoot_vector`` already returns (0, 0) when no
        # arrow is held and a unit-length 8-direction vector
        # otherwise — it does not need to be re-normalized here.
        # Spawning before the enemy update tick (so a fresh bullet
        # gets at least one collision query against the moved enemies
        # below) was considered, but the order chosen here mirrors the
        # imp's "enemy fires, then projectile advances" cadence: the
        # bullet leaves the muzzle this frame, then enemies move,
        # then everyone's projectiles advance one step in lockstep.
        if self.player.can_fire:
            dir_x, dir_y = shoot_vector(pyxel.btn)
            if dir_x != 0.0 or dir_y != 0.0:
                self.projectiles.append(
                    Projectile.fired(
                        self.player.x,
                        self.player.y,
                        dir_x,
                        dir_y,
                    )
                )
                self.player.register_fire()

        for enemy in self.enemies:
            enemy.update(self.player, self.level)
            # Sub-AC 2 of AC 7: imps queue freshly-fired fireballs in
            # a private buffer; drain into the game-owned list so the
            # update / draw loops below see a flat sequence regardless
            # of which enemy fired what.
            if isinstance(enemy, RangedAttacker):
                self.enemy_projectiles.extend(enemy.drain_projectiles())

        # Advance every enemy projectile one frame, then cull the spent
        # ones. Iterating over a snapshot ensures we don't mutate the
        # list mid-iteration if a projectile spawns another (it
        # currently can't, but this keeps the loop robust to future
        # AI sub-ACs that might).
        for projectile in self.enemy_projectiles:
            projectile.update(self.player, self.level)
        self.enemy_projectiles = [
            p for p in self.enemy_projectiles if p.alive
        ]

        # Sub-AC 3 of AC 3: advance every player projectile one frame
        # and cull spent ones, mirroring the enemy-projectile pass
        # above. Each projectile's :meth:`Projectile.update` consults
        # the live enemy roster (so dead enemies don't soak up bullets)
        # and the level geometry (via the shared
        # :meth:`Level.circle_hits_solid` primitive), then sets
        # ``alive = False`` on wall hit / enemy hit / TTL / OOB. Done
        # *after* the enemy update tick so a bullet fired this frame
        # collides with enemies at their post-update positions, which
        # matches what the player sees on screen.
        for projectile in self.projectiles:
            projectile.update(self.enemies, self.level)
        self.projectiles = [p for p in self.projectiles if p.alive]

        # AC 9: tick the win loop *after* the player's post-collision
        # position has been resolved for this frame, so the proximity
        # check against the switch / exit tile rects sees the final
        # player position rather than a one-frame-stale ghost.
        self.objectives.update(self.player, self.level)

    def draw(self) -> None:
        pyxel.cls(COLOR_BG)
        self._draw_room()
        # Sub-AC 3 of AC 3: in-flight player projectiles draw between
        # the room (which already includes enemies + enemy projectiles)
        # and the player marine. Painting *under* the player keeps the
        # marine the most prominent thing on screen even when a bullet
        # is leaving the muzzle, but *over* enemies / fireballs so a
        # tracer crossing a swarm reads as a discrete moving threat.
        # Each :class:`Projectile` owns its own draw call, so the swap
        # for generate2dsprite tracer art later is a single edit
        # inside :meth:`Projectile.draw`.
        for projectile in self.projectiles:
            projectile.draw()
        # Sub-AC 4 of AC 2: the player render is its own method so
        # ``draw`` reads as the layer order (room geometry → projectiles
        # → player → HUD) at a glance, and so the future
        # generate2dsprite swap is a single, focused edit.
        self._draw_player()
        self._draw_hud()
        # AC 9: the win banner sits *between* the playfield and the
        # HUD strip in z-order — over the player and any in-flight
        # projectiles, but the HUD strip below it is still readable
        # so the player can confirm their final HP / objective state.
        # The overlay no-ops when the level isn't yet cleared, so
        # this call is safe to make every frame.
        self.objectives.draw_overlay(SCREEN_WIDTH, PLAYFIELD_HEIGHT)
        # Sub-AC 3 of AC 50203: the game-over banner sits on top of
        # *everything* — playfield, HUD, and (in the unlikely case
        # both fired) the win banner. The lose state should never be
        # partially obscured by another UI element. The overlay
        # no-ops while the player is alive, so this call is safe to
        # make every frame.
        self._draw_game_over_overlay()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _draw_room(self) -> None:
        """Render the loaded level's playfield with placeholder shapes.

        Order matters: we paint floor → solids → markers → enemies →
        enemy projectiles. The player is drawn by :meth:`_draw_player`
        after this method (see :meth:`draw`) so it sits on top of every
        room-level layer, matching the marine-on-screen feel of Doom.
        """
        level = self.level
        ts = level.tile_size

        # Floor fill so the room reads even before sprites land.
        pyxel.rect(
            0,
            0,
            level.room.width_px(ts),
            level.room.height_px(ts),
            COLOR_FLOOR,
        )

        for tile in level.walls:
            x, y, w, h = tile.pixel_rect(ts)
            pyxel.rect(x, y, w, h, COLOR_WALL)
        for tile in level.obstacles:
            x, y, w, h = tile.pixel_rect(ts)
            pyxel.rect(x, y, w, h, COLOR_OBSTACLE)

        # Switch and exit are point markers — draw them as filled tiles
        # so the level layout is legible without proper sprites.
        if level.switch is not None:
            x, y, w, h = level.switch.pixel_rect(ts)
            pyxel.rect(x, y, w, h, COLOR_SWITCH)
        if level.exit is not None:
            x, y, w, h = level.exit.pixel_rect(ts)
            pyxel.rect(x, y, w, h, COLOR_EXIT)

        # Sub-AC 1/2 of AC 7: draw enemies at their *runtime* positions
        # rather than from the static YAML spawn coords. The demon /
        # melee chaser closes on the player; the imp / ranged
        # attacker holds at preferred range and lobs fireballs. The
        # grunt placeholder still sits on its spawn until its AI
        # sub-AC lands.
        for enemy in self.enemies:
            if not enemy.alive:
                continue
            pyxel.circ(
                int(enemy.x),
                int(enemy.y),
                enemy.radius,
                ENEMY_COLORS[enemy.archetype],
            )

        # Sub-AC 2 of AC 7: in-flight enemy projectiles. Drawn after
        # enemies (so a fireball leaving the imp's body is on top of
        # the imp circle) but before the player (so the player sprite
        # remains the most prominent thing on screen, even when a
        # projectile is closing on it). Two-tone disc reads as a hot
        # bullet against the navy floor.
        for projectile in self.enemy_projectiles:
            if not projectile.alive:
                continue
            px = int(projectile.x)
            py = int(projectile.y)
            pyxel.circ(px, py, projectile.radius, COLOR_ENEMY_PROJECTILE)
            # Inner core: 1 px disc at the center for the hot-spot
            # look. Skip if the projectile radius is too small for the
            # core to be distinguishable (defensive against future
            # tuning that shrinks the projectile below 2 px).
            if projectile.radius >= 2:
                pyxel.circ(px, py, 1, COLOR_ENEMY_PROJECTILE_CORE)

    def _draw_player(self) -> None:
        """Render the player avatar at its live position (Sub-AC 4 of AC 2).

        Called once per frame from the Pyxel draw callback. Reads the
        post-collision ``(player.x, player.y)`` directly so the sprite
        always lands on the same coordinate the gameplay layer uses for
        physics — there is no separate "render position" to keep in
        sync with the entity.

        Visual is a placeholder Doom-marine silhouette:

        * a filled body circle in :data:`COLOR_PLAYER` (bright green),
          rounded to int pixel space at draw time so the chunky 320x240
          look stays crisp,
        * a 1 px-thick darker outline ring in
          :data:`COLOR_PLAYER_OUTLINE`, drawn with :func:`pyxel.circb`
          on top of the body so the marine reads against the navy floor
          and any orange / pink enemy directly behind them.

        While the player has post-hit invulnerability frames active
        (Sub-AC 1 of AC 7, formalised by Sub-AC 2 of AC 50202), the body
        color alternates between the normal green marine and a hot red
        wash (:data:`COLOR_PLAYER_FLASH`) every two frames — a ~15 Hz
        blink that reads as "I just got hit" at a glance without ever
        rendering the marine fully invisible (a true on/off blink would
        make dodging during i-frames *harder*, not easier). The outline
        ring is suppressed during the red phase so the flash reads as a
        single solid alarm blob rather than a tinted ring around the
        body. The flicker keys off :attr:`Player.invulnerable`, so it
        stays in lockstep with the i-frame window the damage funnel
        reloads in :meth:`Player.take_damage` — every damage source
        (melee contact, fireballs, future hazards) gets the same visual
        feedback for free.

        This whole method is intentionally one focused block: when the
        generate2dsprite marine sheet is ready, a later AC swaps the
        two ``pyxel`` draw calls below for a ``pyxel.blt`` against the
        sprite atlas without touching the rest of the draw pipeline.
        """
        # Round to int pixel coordinates at draw time only — gameplay
        # math stays in float space (see Player docstring for why).
        cx = int(self.player.x)
        cy = int(self.player.y)
        radius = self.player.radius

        # Sub-AC 2 of AC 50202: red i-frame blink. ``// 2`` rather than
        # ``// 3`` (the older tuning) gives a slightly faster pulse so
        # the alarm cue is unmistakable even on a glancing hit whose
        # i-frame window is the minimum 30 frames; the pattern still
        # completes ~7 full blinks across that window.
        flashing = (
            self.player.invulnerable and (self._frame // 2) % 2 == 0
        )
        body_color = COLOR_PLAYER_FLASH if flashing else COLOR_PLAYER
        pyxel.circ(cx, cy, radius, body_color)
        # Darker outline ring sells "sprite, not flat dot" without
        # actually needing a sprite yet. Skipped during the i-frame
        # flash so the red pulse reads as a single solid alarm blob
        # rather than a ring around it.
        if not flashing:
            pyxel.circb(cx, cy, radius, COLOR_PLAYER_OUTLINE)

    def _draw_hud(self) -> None:
        """Bottom HUD strip — kept minimal; AC 5 fills it in fully.

        AC 9 makes the third line *live*: the switch / exit text now
        reflects :class:`Objectives` state so the player sees
        ``SWITCH ARMED   EXIT LOCKED`` at level start, transitions to
        ``SWITCH ACTIVE  EXIT UNLOCKED`` the moment they touch the
        lever, and lands on ``LEVEL CLEAR`` once they reach the
        unlocked exit. The static AC-1 placeholder is gone — without
        this readout the player has no in-game confirmation that
        flipping the switch did anything before they reach the door.

        Sub-AC 2 of AC 50202 (this revision) adds the right-aligned
        HEALTH readout via :meth:`_draw_hp_indicator`. Layout-wise the
        left column keeps the level / enemies / objective text it
        already had so the HUD doesn't reflow under the player's HP;
        the HP block lives on the right half of the strip where AC 5
        will eventually anchor the canonical Doom-style HEALTH /
        ARMOR / AMMO triple.

        Sub-AC 1 of AC 10 (this revision) replaces the old flat-color
        ``pyxel.rect`` background with a Doom-styled panel rendered by
        :func:`python_doom.hud.draw_panel_background` — dark border,
        top/bottom bevel, and segment dividers between the LEFT /
        CENTER / RIGHT regions. The text readouts are still painted
        on top here (subsequent sub-ACs of AC 10 will migrate them
        into the HUD module proper); the only contract change for
        this sub-AC is that the panel chrome now comes from the HUD
        module, so the inline ``pyxel.rect`` fill is gone.
        """
        hud.draw_panel_background(
            0, PLAYFIELD_HEIGHT, SCREEN_WIDTH, HUD_HEIGHT
        )
        pyxel.text(4, PLAYFIELD_HEIGHT + 4, self.level.name, COLOR_HUD_TEXT)
        pyxel.text(
            4,
            PLAYFIELD_HEIGHT + 14,
            f"ENEMIES: {len(self.level.enemies)}",
            COLOR_HUD_TEXT,
        )
        pyxel.text(
            4,
            PLAYFIELD_HEIGHT + 24,
            self._objective_status_text(),
            COLOR_HUD_TEXT,
        )
        self._draw_face()
        self._draw_weapon_slots()
        self._draw_ammo()
        # Sub-AC 2 of AC 50202: live HP readout + bar on the right
        # side of the HUD. Gated by no other state so the indicator
        # stays correct whether the player is moving, mid-hit, dead, or
        # standing inside the level-clear banner.
        self._draw_hp_indicator()

    def _draw_face(self) -> None:
        cx, cy, cw, ch = hud.section_bounds(0, PLAYFIELD_HEIGHT, SCREEN_WIDTH, HUD_HEIGHT, "center")
        face_w = 24
        face_h = 32
        face_x = cx + (cw - face_w) // 2
        face_y = cy + (ch - face_h) // 2
        
        pyxel.rect(face_x, face_y, face_w, face_h, 13)
        
        face_color = 11
        if self.player.hp <= 0:
            face_color = 8
        elif self.player.hp < self.player.max_hp * 0.3:
            face_color = 10
            
        pyxel.circ(face_x + face_w // 2, face_y + face_h // 2 - 2, 8, face_color)
        if self.player.hp > 0:
            pyxel.rect(face_x + face_w // 2 - 3, face_y + face_h // 2 - 4, 2, 2, 0)
            pyxel.rect(face_x + face_w // 2 + 1, face_y + face_h // 2 - 4, 2, 2, 0)
            pyxel.line(face_x + face_w // 2 - 2, face_y + face_h // 2 + 2, face_x + face_w // 2 + 2, face_y + face_h // 2 + 2, 0)
        else:
            pyxel.line(face_x + face_w // 2 - 4, face_y + face_h // 2 - 5, face_x + face_w // 2 - 2, face_y + face_h // 2 - 3, 0)
            pyxel.line(face_x + face_w // 2 - 4, face_y + face_h // 2 - 3, face_x + face_w // 2 - 2, face_y + face_h // 2 - 5, 0)
            pyxel.line(face_x + face_w // 2 + 1, face_y + face_h // 2 - 5, face_x + face_w // 2 + 3, face_y + face_h // 2 - 3, 0)
            pyxel.line(face_x + face_w // 2 + 1, face_y + face_h // 2 - 3, face_x + face_w // 2 + 3, face_y + face_h // 2 - 5, 0)
            pyxel.rect(face_x + face_w // 2 - 2, face_y + face_h // 2 + 2, 4, 2, 0)

    def _draw_weapon_slots(self) -> None:
        cx, cy, cw, ch = hud.section_bounds(0, PLAYFIELD_HEIGHT, SCREEN_WIDTH, HUD_HEIGHT, "center")
        pyxel.text(cx + 4, cy + 4, "ARMS", COLOR_HUD_TEXT)
        for i in range(1, 5):
            color = COLOR_HUD_TEXT if i == 2 else 13
            pyxel.text(cx + 4 + ((i-1)%2)*16, cy + 14 + ((i-1)//2)*10, str(i), color)

    def _draw_ammo(self) -> None:
        rx, ry, rw, rh = hud.section_bounds(0, PLAYFIELD_HEIGHT, SCREEN_WIDTH, HUD_HEIGHT, "right")
        pyxel.text(rx + 4, ry + 4, "AMMO", COLOR_HUD_TEXT)
        pyxel.text(rx + 4, ry + 14, f"{self.player.ammo:03d}", COLOR_HUD_TEXT)

    def _draw_hp_indicator(self) -> None:
        """Render a Doom-style HEALTH readout + bar on the HUD strip.

        Sub-AC 2 of AC 50202. Two redundant cues so the player reads
        their HP from any glance:

        * a numeric ``HEALTH NNN%`` line in the HP-fraction color, and
        * a horizontal bar whose fill width is proportional to
          :attr:`Player.hp` / :attr:`Player.max_hp` and whose fill
          color matches the numeric cue.

        While :attr:`Player.invulnerable` is true (i.e. the player just
        took damage and is mid-i-frame-window), a small ``HIT!`` tag
        pulses next to the bar so the player gets a HUD-side
        confirmation that the damage event landed even if they weren't
        watching the marine sprite at the moment of contact. This is
        the same i-frame window the sprite hit-flash keys off, so the
        two cues are perfectly synchronized.

        Layout is anchored to the right edge of the screen — when AC 5
        rebuilds the full Doom HUD it will reflow this block into the
        canonical center panel, but the readout itself (numeric +
        color-coded bar + i-frame tag) is the contract this AC
        commits to.
        """
        # Right-side anchor. ``hp_x`` is the left edge of the readout
        # column; ``hp_y`` is the top of the column inside the HUD
        # strip. Hand-tuned for Pyxel's 4 px-wide default font and the
        # 320 px screen so the longest text line ("HEALTH 100%") fits
        # comfortably without overlapping the left-column text.
        hp_x = SCREEN_WIDTH - 84
        hp_y = PLAYFIELD_HEIGHT + 4

        max_hp = max(1, self.player.max_hp)
        hp = max(0, self.player.hp)
        # Percentage display rounded toward zero so a player with 1 HP
        # reads "1%" rather than rounding to 0 and looking already
        # dead. ``max_hp`` clamp above guarantees no zero-div even on a
        # mis-tuned player.
        pct = (hp * 100) // max_hp
        hp_color = self._hp_color()

        pyxel.text(hp_x, hp_y, "HEALTH", COLOR_HUD_TEXT)
        pyxel.text(hp_x + 32, hp_y, f"{pct:>3d}%", hp_color)

        # Bar geometry. 76 px wide × 6 px tall fits under the numeric
        # line with a 2 px gutter; the inner fill leaves 1 px of frame
        # on every side so the bar reads as a bordered gauge rather
        # than a flat rectangle.
        bar_x = hp_x
        bar_y = hp_y + 10
        bar_w = 76
        bar_h = 6
        pyxel.rectb(bar_x, bar_y, bar_w, bar_h, COLOR_HUD_TEXT)
        inner_w = bar_w - 2
        fill_w = (hp * inner_w) // max_hp
        if fill_w > 0:
            pyxel.rect(bar_x + 1, bar_y + 1, fill_w, bar_h - 2, hp_color)

        # i-frame "HIT!" pulse. Drawn under the bar so it doesn't
        # overlap the percentage value on the line above. Keys off
        # ``self._frame`` so the pulse cadence matches the sprite
        # hit-flash; both signals are visible together when a damage
        # event lands.
        if self.player.invulnerable and (self._frame // 4) % 2 == 0:
            pyxel.text(
                bar_x,
                bar_y + bar_h + 4,
                "HIT!",
                COLOR_HP_DANGER,
            )

    def _hp_color(self) -> int:
        """Pick the HP-bar / HEALTH-readout fill color for current HP.

        Sub-AC 2 of AC 50202. Three color tiers, matching Doom's
        classic green→yellow→red status visualisation:

        * **>60% HP** → :data:`COLOR_HP_HEALTHY` (bright green). The
          player is in the comfortable zone; the HUD reads as calm.
        * **30%–60% HP** → :data:`COLOR_HP_WARNING` (yellow). One more
          hit could be a problem; the HUD reads as cautionary.
        * **<=30% HP (or dead)** → :data:`COLOR_HP_DANGER` (red). The
          player is at risk; the HUD reads as alarm. A dead player
          (hp == 0) also lands here so the readout shows the failure
          state without a separate code path.

        Thresholds are inclusive at the upper bound so a freshly-hit
        player rolling from 61% to 60% snaps to yellow on the same
        frame as the hit-flash starts.
        """
        max_hp = max(1, self.player.max_hp)
        fraction = self.player.hp / max_hp
        if fraction > 0.6:
            return COLOR_HP_HEALTHY
        if fraction > 0.3:
            return COLOR_HP_WARNING
        return COLOR_HP_DANGER

    def _objective_status_text(self) -> str:
        """Single-line summary of the win-loop state, for the HUD.

        Three states map to three strings (kept short so the HUD
        doesn't overflow at 320 px even before AC 5 reflows it):

        * level cleared       → ``"LEVEL CLEAR"``
        * switch activated    → ``"SWITCH ACTIVE  EXIT UNLOCKED"``
        * fresh level         → ``"SWITCH ARMED   EXIT LOCKED"``

        Centralising the formatter here (rather than inlining the
        ternary in :meth:`_draw_hud`) keeps the future AC-5 HUD
        rebuild a focused edit: it can call this method from a new
        layout without re-deriving the state machine readout.
        """
        if self.objectives.level_cleared:
            return "LEVEL CLEAR"
        if self.objectives.switch_activated:
            return "SWITCH ACTIVE  EXIT UNLOCKED"
        return "SWITCH ARMED   EXIT LOCKED"

    # ------------------------------------------------------------------
    # Game-over state (Sub-AC 3 of AC 50203)
    # ------------------------------------------------------------------

    def _handle_game_over_input(self) -> None:
        """Sample restart / quit input while the player is dead.

        Sub-AC 3 of AC 50203. Called once per frame from
        :meth:`update` when ``not self.player.alive``. Two keys are
        accepted; everything else is intentionally swallowed so the
        dead scene stays frozen:

        * **R** — reset the level via :meth:`_reset_level` and resume
          gameplay. Uses :func:`pyxel.btnp` (one-shot edge trigger)
          so a player who holds R doesn't immediately re-reset on the
          next frame after the reset lands; they have to press it
          again deliberately.
        * **Q** — exit the game cleanly via :func:`pyxel.quit`. Pyxel
          already routes Esc to the same exit (via the ``quit_key``
          argument to :func:`pyxel.init` in this class's constructor),
          so Q is the secondary on-the-keyboard cue that sits next
          to R on the on-screen prompt — players who instinctively
          reach for Esc on a fail screen still get the same outcome.

        Order matters in a corner case: if the player somehow holds
        both keys on the same frame, the quit wins (returning
        immediately stops the reset from running on a process that's
        about to exit).
        """
        if pyxel.btnp(pyxel.KEY_Q):
            pyxel.quit()
            return
        if pyxel.btnp(pyxel.KEY_R):
            self._reset_level()

    def _reset_level(self) -> None:
        """Rebuild the runtime entities for the current level.

        Sub-AC 3 of AC 50203. Called from
        :meth:`_handle_game_over_input` when the player presses R on
        the game-over screen. Re-creates everything that the
        :meth:`__init__` constructor builds *after* :func:`pyxel.init`
        — the player (back at the YAML-defined spawn with full HP),
        the enemy roster (every enemy alive again), the in-flight
        projectile lists (drained), and the objectives state machine
        (switch armed, exit locked) — but does *not* re-parse the
        level YAML or call :func:`pyxel.init` a second time. The
        Pyxel window stays open across resets; only the gameplay
        state is wiped.

        The level data itself is held immutable on
        ``self.level``, so the spawn coordinates and enemy archetype
        list are still authoritative. A designer who wants to test a
        new YAML layout has to relaunch the process — runtime
        hot-reload of the YAML is a deliberate non-goal for the MVP.
        """
        assert self.level.player_spawn is not None  # loader-enforced
        self.player = Player.from_spawn(
            self.level.player_spawn,
            tile_size=self.level.tile_size,
        )
        self.enemies = [
            make_enemy(spawn, tile_size=self.level.tile_size)
            for spawn in self.level.enemies
        ]
        self.enemy_projectiles = []
        self.projectiles = []
        self.objectives = Objectives()

    def _draw_game_over_overlay(self) -> None:
        """Render the centered ``YOU DIED`` banner over a dim playfield.

        Sub-AC 3 of AC 50203. Drawn last in :meth:`draw` so it sits
        on top of every other layer (room, projectiles, player, HUD,
        and even the win banner if both states somehow fired). No-op
        while the player is alive, so the caller can blindly invoke
        this every frame.

        Visual layout (matches AC 9's win banner shape so the win /
        lose UI feels related, but with a red border and red title to
        signal alarm rather than success):

        * a black-filled rectangle with a red border, sized to fit
          the longest input-prompt line ("PRESS R TO RESTART  Q TO
          QUIT") with a small gutter on each side,
        * a ``YOU DIED`` title in red, centered on the upper third of
          the banner,
        * a ``GAME OVER`` subtitle in white, centered below the title
          (a redundant cue: "YOU DIED" is the in-fiction line, "GAME
          OVER" is the system-state line for players scanning for the
          mechanical state),
        * the input-prompt line in white at the bottom of the banner
          so the player's eye lands on the title first and the input
          options second.

        Pyxel's default font is 4 px wide / 6 px tall per glyph; each
        line is centered by hand against ``len(text) * 4`` rather
        than pulling in a font-metrics helper for three strings.
        """
        if self.player.alive:
            return

        banner_w = 200
        banner_h = 64
        bx = (SCREEN_WIDTH - banner_w) // 2
        by = (PLAYFIELD_HEIGHT - banner_h) // 2

        pyxel.rect(bx, by, banner_w, banner_h, COLOR_GAMEOVER_BG)
        pyxel.rectb(bx, by, banner_w, banner_h, COLOR_GAMEOVER_BORDER)

        title = "YOU DIED"
        subtitle = "GAME OVER"
        prompt = "PRESS R TO RESTART  Q TO QUIT"

        title_x = bx + (banner_w - len(title) * 4) // 2
        subtitle_x = bx + (banner_w - len(subtitle) * 4) // 2
        prompt_x = bx + (banner_w - len(prompt) * 4) // 2

        pyxel.text(title_x, by + 12, title, COLOR_GAMEOVER_TITLE)
        pyxel.text(subtitle_x, by + 24, subtitle, COLOR_GAMEOVER_HINT)
        pyxel.text(prompt_x, by + 46, prompt, COLOR_GAMEOVER_HINT)


def main() -> None:
    """Entry point used by ``python -m python_doom`` and ``main.py``."""
    try:
        Game().run()
    except LevelLoadError as exc:
        # Surface level-data errors at the CLI without a full traceback —
        # designers editing YAML are the most likely audience.
        raise SystemExit(f"level load failed: {exc}") from exc


if __name__ == "__main__":
    main()
