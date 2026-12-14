from pathlib import Path
import os
import string
import ctypes
import time
import json
import keyboard
from dataclasses import dataclass, field
from typing import Callable
from types import ModuleType
import importlib.util

@dataclass
class PlayerData:
    name: str = "Bot"
    wins: int = 0
    losses: int = 0
    match_history: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            self.name = "Bot"

        else:
            self.name = self.name.strip()[:32]

        if isinstance(self.wins, bool) or not isinstance(self.wins, int):
            self.wins = 0

        else:
            self.wins = max(self.wins, 0)

        if isinstance(self.losses, bool) or not isinstance(self.losses, int):
            self.losses = 0

        else:
            self.losses = max(self.losses, 0)

        if not isinstance(self.match_history, list):
            self.match_history = []
        else:
            self.match_history = [
                entry for entry in self.match_history if isinstance(entry, dict)
            ][-50:]

    @classmethod
    def from_dict(cls, raw: object, fallback_name: str = "Bot") -> "PlayerData":
        clean_fallback = (
            fallback_name.strip()[:32]
            if isinstance(fallback_name, str) and fallback_name.strip()
            else "Bot"
        )
        if not isinstance(raw, dict):
            return cls(name=clean_fallback)

        return cls(
            name=raw.get("name", clean_fallback),
            wins=raw.get("wins", 0),
            losses=raw.get("losses", 0),
            match_history=raw.get("match_history", []),
        )

    @classmethod
    def load(cls, path: str | Path, fallback_name: str = "Bot") -> "PlayerData":
        player_path = Path(path)
        clean_fallback = (
            fallback_name.strip()[:32]
            if isinstance(fallback_name, str) and fallback_name.strip()
            else "Bot"
        )
        if not player_path.is_file():
            return cls(name=clean_fallback)

        try:
            raw = json.loads(player_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls(name=clean_fallback)

        return cls.from_dict(raw, fallback_name=clean_fallback)

    def record_match(self, opponent: str, result: str, turns: int) -> None:
        normalized_result = result.strip().lower() if isinstance(result, str) else ""
        if normalized_result not in {"win", "loss", "draw"}:
            return

        if normalized_result == "win":
            self.wins += 1
        elif normalized_result == "loss":
            self.losses += 1

        clean_opponent = (
            opponent.strip()[:32]
            if isinstance(opponent, str) and opponent.strip()
            else "UnknownBot"
        )
        clean_turns = turns if isinstance(turns, int) and not isinstance(turns, bool) else 0

        self.match_history.append({
            "opponent": clean_opponent,
            "result": normalized_result,
            "turns": max(0, clean_turns),
        })
        self.match_history = self.match_history[-50:]

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "wins": self.wins,
            "losses": self.losses,
            "match_history": [dict(entry) for entry in self.match_history],
        }
    def save(self, path: str | Path) -> None:
        player_path = Path(path)
        player_path.write_text(
            json.dumps(self.to_dict(), indent=2),
            encoding="utf-8",
        )

@dataclass
class Fighter:
    drive: str
    info: str
    data: PlayerData
    decide: Callable[[dict], str] | None = None
    x: int = 0
    y: int = 0
    hp: int = 100
    alive: bool = True

    @property
    def name(self) -> str:
        return self.data.name

    @property
    def player_data_path(self) -> Path:
        return self.info["player_data_path"]

    def reset_match_state(self, x:int, y:int, hp:int = 100) -> None:
        self.x = x
        self.y = y
        self.hp = hp
        self.alive = True

def load_bot_decide(bot_path: str | Path, module_name: str) -> tuple[bool, str, Callable | None]:
    path = Path(bot_path)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        return False, f"Could not create module spec for {path.name}", None

    module: ModuleType = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        return False, f"Error importing {path.name}: {exc}", None

    decide_fn = getattr(module, "decide", None)
    if not callable(decide_fn):
        return False, f"{path.name} must define a callable decide(state) function", None

    return True, "Bot loaded", decide_fn

def load_data(players: dict[str, dict]) -> tuple[bool, str, list[Fighter]]: # now we're in business
    fighters = []

    for idx, (drive, entry) in enumerate(players.items()):
        info = entry.get("info")
        data = entry.get("data")

        if not isinstance(info, dict) or "bot_path" not in info or not isinstance(data, PlayerData):
            return False, f"Invalid player entry on {drive}", []

        ok, reason, decide_fn = load_bot_decide(info["bot_path"], module_name = f"bot_{idx}_drive_{drive[0].lower()}")
        
        if not ok or decide_fn is None:
            return False, f"Drive {drive[0]}: {reason}", []

        fighters.append(
            Fighter(
                drive=drive,
                info=info,
                data=data,
                decide=decide_fn
            )
        )

    return True, "All fighters loaded", fighters

def check_removable(drive: Path):
    DRIVE_REMOVABLE = 2
    drive_type = ctypes.windll.kernel32.GetDriveTypeW(str(drive))
    return drive_type == DRIVE_REMOVABLE

def list_drives():
    roots = {}

    if os.name == "nt":
        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:/")
            if drive.exists() and check_removable(drive):
                roots[str(drive)] = 1

    return roots

def validate_structure(drive:str | Path):
    root = Path(drive).resolve()
    manifest_path = root / "manifest.json"

    if not root.exists() or not root.is_dir():
        return False, "Driver root does not exist", None

    if not manifest_path.is_file():
        return False, "Missing manifest.json file", None

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    except (OSError, json.JSONDecodeError) as exc:
        return False, f"Invalid manifest.json: {exc}", None

    if not isinstance(manifest, dict):
        return False, "manifest.json must contain a JSON object", None

    entry = manifest.get("entry")

    if not isinstance(entry, str) or not entry.endswith(".py"):
        return False, "manifest 'entry' must be a .py filename", None

    if Path(entry).name != entry:
        return False, "Bot entry file must sit directly at the drive root", None

    bot_path = (root / entry).resolve()
    if bot_path.parent != root or not bot_path.is_file():
        return False, f"Bot file '{entry}' not found at drive root", None

    return True, "Valid cartridge structure", {
        "root": root,
        "manifest":manifest, 
        "bot_path":bot_path,
        "player_data_path":root / "player_data.json"
    }

def poll_drives():
    print("Waiting for players... (Press [Space] to start)\n")
    players = {}
    start_time = time.time()
    rejected = set()

    while True:
        current_drives = list_drives()
        for drive in current_drives:
            if drive not in players:
                if drive in players or drive in rejected:
                    continue

                ok, reason, info = validate_structure(drive)
                if not ok or info is None:
                    print(f"Drive {drive[0]} skipped: {reason}")
                    rejected.add(drive)
                    continue

                player_data = PlayerData.load(
                    info["player_data_path"],
                    fallback_name=info["bot_path"].stem,
                )
                players[drive] = {"info":info, "data":player_data}
                print(f"Player {drive[0]} ({player_data.name}) has joined.")

        for player in list(players):
            if player not in current_drives:
                print(f"Player {player[0]} ({players[player]["data"].name}) has left.")
                del players[player]

        for drive in list(rejected):
            if drive not in current_drives:
                rejected.remove(drive)

        if keyboard.is_pressed("space"):
            if len(current_drives) < 2:
                print("Not enough players (at least 2 players needed)")
                time.sleep(0.25)
                continue

            ok, message, fighters = load_data(players)
            if not ok:
                print(f"Cannot start match: {message}")
                time.sleep(0.25)
                continue

            else:
                return ok, fighters

        if time.time() >= start_time + 99:
            break

        time.sleep(0.1)

        
if __name__ == "__main__":
    ok, fighters = poll_drives()

    if ok:
        print(f"Loaded {len(fighters)} fighters:")
        for f in fighters:
            print(
                f"  - {f.name} on {f.drive} | "
                f"W:{f.data.wins} L:{f.data.losses} | "
                f"hp={f.hp} alive={f.alive} | "
                f"decide={callable(f.decide)} ({getattr(f.decide, '__name__', 'unknown')})"
            )