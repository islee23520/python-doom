"""Player entity for python-doom.

This module covers **Sub-AC 1 of AC 2**: defining the ``Player`` entity
with position, velocity, and movement speed attributes. Subsequent
sub-ACs (input, collision, shooting, health) extend this same class.
**Sub-AC 3 of AC 2** layers room boundary collision on top of the
entity by adding :meth:`Player.step_with_collision`, which integrates
velocity per-axis against the level's solid tiles via
:meth:`Level.circle_hits_solid`. The placeholder rectangle clamp in
``app.py`` is replaced by this method so the player respects the
YAML-authored outer wall ring (and any interior walls/obstacles) and
slides along walls on diagonal motion instead of jamming on corners.

**Sub-AC 3 of AC 3** adds a per-shot fire cooldown to the player so
the spawn site in ``app.py`` can rate-limit the auto-fire stream that
comes from holding a shoot arrow. The cooldown is intentionally a
property of the *player* (not of the projectile, not of the input
layer): a future power-up that boosts fire rate mutates
:attr:`Player.fire_cooldown_frames`, and the spawn site stays a
focused ``Projectile.fired(...)`` call gated by
:attr:`Player.can_fire` / :meth:`Player.register_fire`. The
countdown ticks alongside the i-frame countdown in :meth:`Player.tick`
so the player has one consolidated per-frame bookkeeping hook.

**Sub-AC 1 of AC 50201 (this revision)** formalises the player-side
HP / i-frame system as a stand-alone, source-agnostic feature. The
underlying pieces were originally introduced opportunistically by
Sub-AC 1 of AC 7 (the melee chaser needed *something* to deal damage
to), but the public method was named ``take_contact_damage`` because
its only caller was a contact swing. With imp fireballs (Sub-AC 2 of
AC 6) routing through the same method, and player-bullet / hazard /
explosion damage paths likely to follow, this revision promotes the
canonical entry point to a generic :meth:`Player.take_damage` and
keeps :meth:`Player.take_contact_damage` as a thin alias so every
existing call site (demon swing, tank swing, fireball overlap) keeps
working unchanged. The field shape (``hp``, ``max_hp``,
``contact_invuln_frames``, the private ``_invuln_remaining`` counter,
the per-frame cooldown decrement in :meth:`tick`, and the derived
:attr:`alive` / :attr:`invulnerable` properties) is unchanged — this
revision is a renaming + docstring formalisation, not a behavioural
change. The behaviour contract that AC 50201 commits to is:

* HP is monotonically non-increasing via this method (damage clamps
  to ``[0, max_hp]``; HP never goes negative).
* A successful hit reloads the i-frame counter to
  ``contact_invuln_frames``; further damage is rejected until the
  counter ticks back down to zero.
* Zero or negative damage is silently rejected (no i-frame reload, no
  HP change), so a misconfigured caller cannot accidentally heal the
  player or burn through their i-frames with a no-op hit.
* The method's return value is ``True`` iff damage was actually
  inflicted, so per-source cooldowns (e.g. each enemy's attack
  cooldown) can decide whether to consume themselves on absorbed
  hits.

Design notes
------------

* The player lives in **pixel space** (not tile space) so movement can
  be smooth at sub-tile resolution. Position is stored as floats and
  the renderer rounds to ints at draw time. Tile-space queries (used
  by :class:`python_doom.level.Level` for collisions) remain available
  via :meth:`tile_position`.

* Velocity is a 2D float vector in **pixels per frame** at the game's
  fixed 60 FPS update tick. Storing velocity (rather than recomputing
  it from input every frame) keeps the door open for inertia,
  knockback, and any other forces a later sub-AC may add — current
  movement is direct, but the field is the right shape for that.

* ``speed`` is the player's base scalar speed (pixels per frame) used
  by the input layer to derive a velocity from the 8-direction input
  vector. It is an instance attribute (not a class constant) so
  power-ups, slow effects, or per-level tuning can mutate it without
  touching the input code.

* The class is a plain mutable dataclass — *not* frozen, unlike the
  level records — because the player's state changes every frame.

The class intentionally exposes only the AC-2.1 surface (position,
velocity, speed, plus a ``radius`` for later collision use and a
``from_spawn`` constructor that bridges YAML-defined player spawns to
runtime state). Movement integration, input handling, collision,
shooting, and health belong to later sub-ACs and will be added in
place rather than via subclassing.
"""

from __future__ import annotations

from dataclasses import dataclass

from python_doom.level import Level, PlayerSpawn


# Default base movement speed in pixels per frame at 60 FPS.
# 1.5 px/frame = 90 px/s, which crosses the 320 px room in ~3.5 s —
# brisk but readable, in line with classic Doom's tempo. Tuned in a
# later sub-AC once full input + collision is in.
DEFAULT_PLAYER_SPEED: float = 1.5

# Default collision/draw radius. Sized to fit comfortably inside a
# tile at the MVP's 20 px tile_size while still feeling chunky on the
# 320x240 screen. Used by the placeholder renderer and by future
# collision code.
DEFAULT_PLAYER_RADIUS: int = 6

# Default starting (and maximum) hit points. 100 lines up with classic
# Doom's marine and gives the HUD obvious round-number readouts. Added
# alongside Sub-AC 1 of AC 7 (the melee chaser) so contact damage has
# somewhere to land.
DEFAULT_PLAYER_MAX_HP: int = 100

# Frames of post-hit invulnerability the player gets after any contact
# damage. 30 frames @ 60 FPS = 0.5 s. Long enough that a single demon
# can't drain HP every tick, short enough that lingering in a swarm is
# still punishing.
DEFAULT_CONTACT_INVULN_FRAMES: int = 30

# Frames the player must wait between consecutive shots. 10 frames @
# 60 FPS = 6 shots/second — snappy enough that holding a fire arrow
# feels responsive (the input layer reads ``pyxel.btn``, so
# auto-fire-on-hold is the natural behaviour) without letting the
# player erase a tank in a single sustained burst. The Sub-AC 3 of
# AC 3 spawn site reads :attr:`Player.can_fire` to gate spawns and
# calls :meth:`Player.register_fire` to start the next cooldown
# window.
DEFAULT_FIRE_COOLDOWN_FRAMES: int = 10

# Default starting (and maximum) ammo.
DEFAULT_PLAYER_MAX_AMMO: int = 50


@dataclass
class Player:
    """The player avatar's runtime state.

    Attributes
    ----------
    x, y:
        Position of the player's *center* in pixel-space floats. Floats
        (rather than ints) let movement accumulate at sub-pixel
        resolution so diagonal motion at the MVP's modest speed still
        looks smooth.
    vx, vy:
        Velocity vector in pixels per frame. Updated by the input /
        physics layer each tick; integrated into ``(x, y)`` by
        :meth:`integrate`. Starts at zero — the player only moves in
        response to input.
    speed:
        Base scalar speed in pixels per frame. The input layer scales
        the unit direction vector by this to produce ``(vx, vy)``.
    radius:
        Half-extent used for both rendering (placeholder circle) and
        future tile/enemy/bullet collision. In pixels.
    """

    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    speed: float = DEFAULT_PLAYER_SPEED
    radius: int = DEFAULT_PLAYER_RADIUS
    # Health and post-hit invulnerability (Sub-AC 1 of AC 50201). Public
    # so the HUD and any future damage source can read them without
    # going through a getter, but mutated through :meth:`take_damage`
    # (or its legacy :meth:`take_contact_damage` alias) and :meth:`tick`
    # rather than directly so the i-frame bookkeeping stays consistent.
    max_hp: int = DEFAULT_PLAYER_MAX_HP
    hp: int = DEFAULT_PLAYER_MAX_HP
    contact_invuln_frames: int = DEFAULT_CONTACT_INVULN_FRAMES
    # Remaining frames of post-hit invulnerability. Counts down each
    # frame via :meth:`tick`. Underscore-prefixed because callers should
    # query :attr:`invulnerable` instead of poking the counter.
    _invuln_remaining: int = 0
    # Ammo (Sub-AC 1 of AC 10).
    max_ammo: int = DEFAULT_PLAYER_MAX_AMMO
    ammo: int = DEFAULT_PLAYER_MAX_AMMO
    # Sub-AC 3 of AC 3: per-shot fire cooldown. ``fire_cooldown_frames``
    # is the *period* between shots; ``_fire_cooldown_remaining`` is the
    # countdown until the next shot is allowed. Both are frames at the
    # game's fixed 60 FPS tick. Public period (so future power-ups can
    # mutate it like ``speed``) but private countdown (callers go
    # through :attr:`can_fire` and :meth:`register_fire` so we don't
    # leak the bookkeeping).
    fire_cooldown_frames: int = DEFAULT_FIRE_COOLDOWN_FRAMES
    _fire_cooldown_remaining: int = 0

    # ------------------------------------------------------------------
    # Constructors
    # ------------------------------------------------------------------

    @classmethod
    def from_spawn(
        cls,
        spawn: PlayerSpawn,
        tile_size: int,
        *,
        speed: float = DEFAULT_PLAYER_SPEED,
        radius: int = DEFAULT_PLAYER_RADIUS,
    ) -> "Player":
        """Build a :class:`Player` positioned at a YAML-defined spawn tile.

        The spawn record holds a ``(col, row)`` in tile-space; this
        projects to the *center* of that tile in pixel-space so the
        player visually sits on its spawn glyph rather than on its
        top-left corner.
        """
        cx, cy = spawn.pixel_center(tile_size)
        return cls(x=float(cx), y=float(cy), speed=speed, radius=radius)

    # ------------------------------------------------------------------
    # Frame-by-frame state
    # ------------------------------------------------------------------

    def integrate(self) -> None:
        """Advance position by the current velocity for one frame.

        The unconstrained version of the per-frame step: ``position +=
        velocity``, no collision. Kept around because tests and any
        future free-flight modes (death cam, debug fly) want the raw
        integrator without a level dependency. Gameplay code should
        call :meth:`step_with_collision` instead so the player respects
        the room's walls.
        """
        self.x += self.vx
        self.y += self.vy

    def step_with_collision(self, level: Level) -> None:
        """Advance one frame, sliding the player against solid tiles.

        Sub-AC 3 of AC 2 — room boundary collision. Drives the player
        forward by the current velocity but rejects axis components
        that would push the body's circle into a solid tile, so the
        player cannot escape the room through its outer wall ring (and
        also cannot phase through interior walls or obstacle pillars).

        The X and Y components are tested *independently*, in order:

        1. Try the X step from the current ``(x, y)``. If the
           projected circle doesn't overlap a solid tile, commit it.
        2. Try the Y step from the post-X position. Commit if free.

        Per-axis (rather than all-or-nothing) resolution is what gives
        the classic "slides along walls" feel — a diagonal input that
        is blocked on one axis still moves on the other, so the player
        glides along a wall instead of stopping dead. The same
        primitive (:meth:`Level.circle_hits_solid`) backs the
        :class:`MeleeChaser`'s pursuit, so player and enemies respect
        the same geometry.

        Velocity itself is left untouched — only position is updated.
        That keeps the field semantically "what input wanted us to do"
        rather than "what we ended up doing," which matters once
        future sub-ACs add knockback, shooting recoil, or bullet
        spawn-velocity inheritance.
        """
        # Skip the collision query entirely on idle frames. The vast
        # majority of frames have non-zero velocity once input is held,
        # but on a pause / menu / no-input frame this avoids two
        # tile-grid scans for no movement.
        if self.vx == 0.0 and self.vy == 0.0:
            return

        if self.vx != 0.0:
            new_x = self.x + self.vx
            if not level.circle_hits_solid(new_x, self.y, self.radius):
                self.x = new_x
        if self.vy != 0.0:
            new_y = self.y + self.vy
            if not level.circle_hits_solid(self.x, new_y, self.radius):
                self.y = new_y

    def set_velocity(self, vx: float, vy: float) -> None:
        """Replace the velocity vector outright.

        Provided so the input layer doesn't have to touch private
        state. (``vx`` / ``vy`` are public, but going through this
        method documents intent and gives us a hook to clamp / scale
        later if needed.)
        """
        self.vx = vx
        self.vy = vy

    def stop(self) -> None:
        """Zero the velocity vector — no input this frame."""
        self.vx = 0.0
        self.vy = 0.0

    # ------------------------------------------------------------------
    # Health / damage (Sub-AC 1 of AC 7, formalised by Sub-AC 1 of AC 50201)
    # ------------------------------------------------------------------

    @property
    def alive(self) -> bool:
        """True while the player still has hit points."""
        return self.hp > 0

    @property
    def invulnerable(self) -> bool:
        """True while post-hit i-frames are still ticking down."""
        return self._invuln_remaining > 0

    def tick(self) -> None:
        """Per-frame timer bookkeeping for the player.

        The game loop calls this once per frame. Currently advances:

        * the post-hit i-frame countdown (Sub-AC 1 of AC 7, formalised
          by Sub-AC 1 of AC 50201 — see :meth:`take_damage`), and
        * the per-shot fire cooldown (Sub-AC 3 of AC 3).

        Both timers count down by exactly one each tick, never going
        below zero. Sub-AC 1 of AC 50201 commits to this behaviour as
        part of its public contract so callers can treat
        :attr:`invulnerable` as a clean boolean state rather than
        having to reason about the underlying counter — once
        ``contact_invuln_frames`` calls to :meth:`tick` have elapsed
        after a successful damage event, :attr:`invulnerable` is
        guaranteed to be ``False`` and the next damage call will land.

        Kept generic so future sub-ACs (status effects, alt-fire
        cooldowns) can hang their own timers off the same hook.
        """
        if self._invuln_remaining > 0:
            self._invuln_remaining -= 1
        if self._fire_cooldown_remaining > 0:
            self._fire_cooldown_remaining -= 1

    # ------------------------------------------------------------------
    # Weapon cooldown (Sub-AC 3 of AC 3)
    # ------------------------------------------------------------------

    @property
    def can_fire(self) -> bool:
        """True when the per-shot cooldown has elapsed, the player
        is alive, and has ammo.

        The Sub-AC 3 of AC 3 spawn site checks this *before* committing
        a projectile to the game-loop list, so a player holding a fire
        arrow gets one shot per ``fire_cooldown_frames`` rather than
        sixty per second. A dead player can never fire (so a lethal
        hit cleanly stops the auto-fire stream).
        """
        return self.alive and self._fire_cooldown_remaining <= 0 and self.ammo > 0

    def register_fire(self) -> None:
        """Start the post-shot cooldown window and decrement ammo.

        Called by the spawn site immediately after a projectile is
        added to the game loop, so the next call to :attr:`can_fire`
        returns ``False`` until ``fire_cooldown_frames`` ticks have
        elapsed via :meth:`tick`. Separate from the actual projectile
        construction so the cooldown bookkeeping stays here on the
        player and the spawn site stays a focused
        ``Projectile.fired(...)`` call.
        """
        self._fire_cooldown_remaining = self.fire_cooldown_frames
        if self.ammo > 0:
            self.ammo -= 1

    def take_damage(self, amount: int) -> bool:
        """Apply ``amount`` damage from any source, respecting i-frames.

        Sub-AC 1 of AC 50201 — the canonical, source-agnostic damage
        intake method for the player. All HP-decrement / i-frame logic
        lives here:

        1. Reject ``amount <= 0`` outright. A zero-damage hit must not
           reload i-frames (otherwise a misconfigured caller could
           burn the player's i-frame window without dealing damage)
           and a negative-damage hit must not heal the player (this
           method's contract is monotonic: HP only decreases).
        2. If post-hit invulnerability frames are still ticking,
           absorb the hit and return ``False``. The i-frame timer is
           a property of the *target*, not of any one attacker, so a
           second hit landing during the first hit's window is
           rate-limited regardless of source.
        3. Otherwise, decrement HP (clamped to zero — the player is
           never "more dead than dead") and reload the i-frame timer
           to :attr:`contact_invuln_frames`.

        Returns ``True`` iff damage was actually inflicted, ``False``
        if the hit was absorbed by i-frames. Enemy AI uses the return
        value to decide whether to start its own per-attacker cooldown
        — a swing that bounces off i-frames shouldn't lock the enemy
        out of attacking again for the full cooldown duration.

        This single method serves every damage source the MVP needs:

        * **Sub-AC 1 of AC 6** (enemy melee contact damage with hit
          cooldown): :class:`~python_doom.enemies.MeleeChaser` and
          :class:`~python_doom.enemies.TankBrute` call this on a
          touching contact.
        * **Sub-AC 2 of AC 6** (enemy ranged/projectile attacks):
          :class:`~python_doom.enemies.EnemyProjectile` calls this on
          a fireball overlap.

        Both call sites currently use the legacy alias
        :meth:`take_contact_damage` (see below) so existing wiring is
        unchanged. New damage sources (environmental hazards,
        explosions, hitscan weapons, etc.) should call this method
        directly so the API doesn't grow a thicket of source-specific
        damage entry points — the i-frame gate, HP clamp, and timer
        reload all live in exactly one place.
        """
        if amount <= 0:
            return False
        if self._invuln_remaining > 0:
            return False
        self.hp = max(0, self.hp - amount)
        self._invuln_remaining = self.contact_invuln_frames
        return True

    def take_contact_damage(self, amount: int) -> bool:
        """Legacy alias for :meth:`take_damage` (Sub-AC 1 of AC 50201).

        Originally introduced by Sub-AC 1 of AC 7 (the melee chaser)
        when contact damage was the only damage source. Sub-AC 2 of
        AC 6 added imp fireball damage through the same method, and
        Sub-AC 1 of AC 50201 promoted it to the generic
        :meth:`take_damage` entry point. This wrapper keeps every
        existing call site (demon swing, tank swing, fireball overlap)
        working with zero churn so the AC 50201 refactor is purely
        additive — the behaviour contract is identical.
        """
        return self.take_damage(amount)

    # ------------------------------------------------------------------
    # Coordinate helpers
    # ------------------------------------------------------------------

    @property
    def position(self) -> tuple[float, float]:
        """Center position in pixel-space, as a tuple."""
        return (self.x, self.y)

    @property
    def velocity(self) -> tuple[float, float]:
        """Velocity vector in pixels per frame, as a tuple."""
        return (self.vx, self.vy)

    def tile_position(self, tile_size: int) -> tuple[int, int]:
        """Return the ``(col, row)`` tile the player's center is over.

        Used by collision code (later sub-AC) to consult
        :meth:`python_doom.level.Level.is_solid_at`. Floor-divides on
        the float position rather than rounding so the player only
        registers as being in a new tile once its center actually
        crosses that tile's boundary.
        """
        return (int(self.x) // tile_size, int(self.y) // tile_size)
