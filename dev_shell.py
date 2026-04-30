"""Small root-level TUI for common python-doom development commands.

Run interactively:

    uv run python dev_shell.py

Run one command directly:

    uv run python dev_shell.py test
    uv run python dev_shell.py build
    uv run python dev_shell.py pack-app
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PYINSTALLER_NAME = "python-doom"


@dataclass(frozen=True)
class Command:
    key: str
    title: str
    description: str
    runner: Callable[[], int]


def _run(args: list[str], *, title: str) -> int:
    print(f"\n== {title} ==")
    print("$ " + " ".join(args))
    try:
        completed = subprocess.run(args, cwd=ROOT, check=False)
    except FileNotFoundError as exc:
        print(f"Missing executable: {exc.filename}")
        return 127
    return completed.returncode


def _uv(*args: str, title: str) -> int:
    if shutil.which("uv") is None:
        print("Missing 'uv'. Install uv first: https://docs.astral.sh/uv/")
        return 127
    return _run(["uv", *args], title=title)


def run_game() -> int:
    return _uv("run", "python", "-m", "python_doom", title="Run game")


def run_tests() -> int:
    return _uv(
        "run",
        "python",
        "tests/test_ac8_game_over.py",
        title="Run headless tests",
    )


def compile_sources() -> int:
    return _uv(
        "run",
        "python",
        "-m",
        "compileall",
        "python_doom",
        "tests",
        "main.py",
        "dev_shell.py",
        title="Compile Python sources",
    )


def smoke_headless() -> int:
    script = (
        "import pyxel; "
        "from python_doom.app import Game; "
        "orig_init = pyxel.init; "
        "pyxel.init = lambda *a, **k: orig_init(*a, **{**k, 'headless': True}); "
        "pyxel.run = lambda update, draw: (update(), draw()); "
        "Game().run(); "
        "print('headless Game().run smoke passed')"
    )
    return _uv("run", "python", "-c", script, title="Headless game smoke")


def build_distributions() -> int:
    return _uv("build", title="Build wheel and sdist")


def pack_app() -> int:
    separator = ";" if sys.platform.startswith("win") else ":"
    add_data = f"data{separator}data"
    return _uv(
        "run",
        "--with",
        "pyinstaller",
        "pyinstaller",
        "--clean",
        "--noconfirm",
        "--name",
        PYINSTALLER_NAME,
        "--add-data",
        add_data,
        "main.py",
        title="Pack app with PyInstaller",
    )


def clean_artifacts() -> int:
    print("\n== Clean build artifacts ==")
    targets = [
        ROOT / "build",
        ROOT / "dist",
        ROOT / f"{PYINSTALLER_NAME}.spec",
        ROOT / ".pytest_cache",
    ]
    for target in targets:
        if target.is_dir():
            print(f"remove dir  {target.relative_to(ROOT)}")
            shutil.rmtree(target)
        elif target.exists():
            print(f"remove file {target.relative_to(ROOT)}")
            target.unlink()

    for cache in ROOT.rglob("__pycache__"):
        if ".venv" not in cache.parts:
            print(f"remove dir  {cache.relative_to(ROOT)}")
            shutil.rmtree(cache)
    for pyc in ROOT.rglob("*.pyc"):
        if ".venv" not in pyc.parts and pyc.exists():
            print(f"remove file {pyc.relative_to(ROOT)}")
            pyc.unlink()
    return 0


def verify_all() -> int:
    for runner in (run_tests, compile_sources, smoke_headless):
        code = runner()
        if code != 0:
            return code
    return 0


COMMANDS: tuple[Command, ...] = (
    Command("run", "Run game", "Open the Pyxel game window", run_game),
    Command("test", "Test", "Run headless gameplay tests", run_tests),
    Command("compile", "Compile", "Compile Python files with compileall", compile_sources),
    Command("smoke", "Headless smoke", "Boot Game().run once with Pyxel headless=True", smoke_headless),
    Command("verify", "Verify", "Run tests, compile, and headless smoke", verify_all),
    Command("build", "Build wheel/sdist", "Create Python package artifacts in dist/", build_distributions),
    Command("pack-app", "Pack app", "Create a PyInstaller app in dist/", pack_app),
    Command("clean", "Clean", "Remove build, dist, caches, and spec file", clean_artifacts),
)


def _command_map() -> dict[str, Command]:
    return {command.key: command for command in COMMANDS}


def _print_menu() -> None:
    print("\npython-doom dev shell")
    print("=" * 22)
    for index, command in enumerate(COMMANDS, start=1):
        print(f"{index}. {command.title:<16} {command.description}")
    print("q. Quit")


def interactive() -> int:
    while True:
        _print_menu()
        choice = input("\nSelect command: ").strip().lower()
        if choice in {"q", "quit", "exit"}:
            return 0

        command: Command | None = None
        if choice.isdigit():
            index = int(choice) - 1
            if 0 <= index < len(COMMANDS):
                command = COMMANDS[index]
        else:
            command = _command_map().get(choice)

        if command is None:
            print(f"Unknown selection: {choice!r}")
            continue

        code = command.runner()
        print(f"\nExit code: {code}")
        if code != 0:
            return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="python-doom developer TUI")
    parser.add_argument(
        "command",
        nargs="?",
        choices=sorted(_command_map()),
        help="Run one command directly instead of opening the interactive menu.",
    )
    args = parser.parse_args(argv)

    if args.command is None:
        return interactive()
    return _command_map()[args.command].runner()


if __name__ == "__main__":
    raise SystemExit(main())
