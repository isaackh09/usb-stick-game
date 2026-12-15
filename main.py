# Make the main game loop
# Wrap up the game properly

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
import pygame
from enum import Enum

MOVE_DELTAS = {
    "w": (0, -1),
    "s": (0, 1),
    "a": (-1, 0),
    "d": (1, 0),
}

class GameState(Enum):
    LOBBY = "LOBBY"
    BATTLE = "BATTLE"
    GAME_OVER = "GAME_OVER"

class Arena:
    def __init__(self, width: int = 8, height: int = 8) -> None:
        self.width = width
        self.height = height

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def is_occupied(self, x: int, y: int, fighters: list[Fighter]) -> bool:
        return any(f.alive and f.x == x and f.y == y for f in fighters)

    def spawn_fighters(self, fighters: list[Fighter], starting_hp: int = 100) -> None:
        spawns = [
            (0, 0),
            (self.width - 1, self.height - 1),
            (self.width - 1, 0),
            (0, self.height - 1),
        ]
        for idx, fighter in enumerate(fighters):
            sx, sy = spawns[idx % len(spawns)]
            fighter.reset_match_state(x=sx, y=sy, hp=starting_hp)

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

def pg_poll_drives(players: dict[str, dict], rejected: set[str]) -> tuple[bool, list[Fighter], str]:
    current_drives = list_drives()

    for drive in current_drives:
        if drive in players or drive in rejected:
            continue

        ok, reason, info = validate_structure(drive)
        if not ok or info is None:
            rejected.add(drive)
            print(f"Drive {drive[0]} skipped: {reason}")
            continue

        player_data = PlayerData.load(
            info["player_data_path"],
            fallback_name=info["bot_path"].stem,
        )
        players[drive] = {"info": info, "data": player_data}
        print(f"Player {drive[0]} ({player_data.name}) has joined.")

    for drive in list(players):
        if drive not in current_drives:
            left_name = players[drive]["data"].name
            print(f"Player {drive[0]} ({left_name}) has left.")
            del players[drive]

    for drive in list(rejected):
        if drive not in current_drives:
            rejected.remove(drive)

    if len(players) < 2:
        return False, [], f"Waiting for players ({len(players)}/2 ready). Press [SPACE] when ready."

    return False, [], f"{len(players)} players ready. Press [SPACE] to start!"

def draw_arena(screen: pygame.Surface, arena, fighters:list, font:pygame.font.Font, origin:tuple[int, int] = (40, 90), tile_size: int = 56) -> None:
    ox, oy = origin
    colors = [
        (70, 170, 255),
        (255, 106, 95),
        (110, 220, 130),
        (250, 195, 70)
    ]

    for y in range(arena.height):
        for x in range(arena.width):
            rect = pygame.Rect(
                ox + x * tile_size,
                oy + y * tile_size,
                tile_size - 2,
                tile_size - 2
            )

            pygame.draw.rect(screen, (38, 42, 52), rect, border_radius=4)
            pygame.draw.rect(screen, (62, 68, 82), rect, width=1, border_radius=4)

    for idx, f in enumerate(fighters):
        if not getattr(f, "alive", True):
            continue

        if not arena.in_bounds(f.x, f.y):
            continue

        color = colors[idx % len(colors)]
        center = (
            ox + f.x * tile_size + (tile_size - 2) // 2,
            oy + f.y * tile_size + (tile_size - 2) // 2
        )

        radius = max(12, (tile_size - 14) // 2)
        pygame.draw.circle(screen, color, center, radius)
        label = font.render(str(idx + 1), True, (18, 20, 24))
        label_rect = label.get_rect(center=center)
        screen.blit(label, label_rect)

def draw_game(
    screen: pygame.Surface,
    state: GameState,
    arena,
    players: dict,
    fighters: list,
    status_msg: str,
    title_font: pygame.font.Font,
    body_font: pygame.font.Font,
    turn: int = 0,
    max_turns: int = 100,
    winner_text: str = "",
) -> None:
    screen.fill((22, 25, 32))
    width, height = screen.get_size()

    header = title_font.render(f"USB BOT ARENA  |  {state.value}", True, (240, 244, 248))
    screen.blit(header, (40, 26))

    if state == GameState.LOBBY:
        y = 95
        if not players:
            empty_msg = body_font.render("No cartridges detected yet.", True, (170, 178, 190))
            screen.blit(empty_msg, (40, y))
        else:
            for drive, entry in players.items():
                pdata = entry.get("data")
                name = getattr(pdata, "name", str(drive))
                wins = getattr(pdata, "wins", 0)
                losses = getattr(pdata, "losses", 0)
                line = body_font.render(
                    f"[{drive}] {name}   W:{wins} / L:{losses}",
                    True,
                    (125, 225, 145),
                )
                screen.blit(line, (40, y))
                y += 34

    elif state == GameState.BATTLE:
        draw_arena(screen, arena, fighters, body_font)

        hud_x = 40 + arena.width * 56 + 32
        hud_y = 90
        turn_label = body_font.render(f"Turn: {turn}/{max_turns}", True, (220, 225, 235))
        screen.blit(turn_label, (hud_x, hud_y))
        hud_y += 36

        for idx, f in enumerate(fighters):
            hp = max(0, getattr(f, "hp", 0))
            alive = getattr(f, "alive", False)
            tag = f"P{idx + 1} {f.name}" + (" (KO)" if not alive else "")
            info = body_font.render(f"{tag}: {hp} HP @ ({f.x}, {f.y})", True, (235, 238, 244))
            screen.blit(info, (hud_x, hud_y))

            # Simple HP bar
            bar_w = 180
            bar_h = 12
            pygame.draw.rect(screen, (55, 60, 72), (hud_x, hud_y + 24, bar_w, bar_h), border_radius=3)
            fill_w = int(bar_w * min(1.0, hp / 100.0))
            bar_color = (110, 220, 130) if alive else (130, 65, 65)
            pygame.draw.rect(screen, bar_color, (hud_x, hud_y + 24, fill_w, bar_h), border_radius=3)
            hud_y += 56

    elif state == GameState.GAME_OVER:
        summary = winner_text or "Match complete."
        win_surf = title_font.render(summary, True, (255, 215, 95))
        screen.blit(win_surf, (40, 100))

        controls = body_font.render("Press [R] to Rematch   |   Press [E] to Eject USBs", True, (215, 222, 232))
        screen.blit(controls, (40, 155))

    status = body_font.render(status_msg, True, (255, 210, 90))
    screen.blit(status, (40, height - 48))

def step_battle(arena: Arena, fighters: list[Fighter], turn: int, max_turns: int) -> tuple[bool, str]:
    alive = [f for f in fighters if f.alive]
    if len(alive) <= 1:
        winner = alive[0] if alive else None
        return True, f"{winner.name} wins!" if winner else "Draw!"

    if turn >= max_turns:
        best = max(alive, key=lambda f: f.hp)
        return True, f"Max turns reached! {best.name} leads with {best.hp} HP."

    for actor in fighters:
        if not actor.alive:
            continue

        enemies = [
            {"name": o.name, "x": o.x, "y": o.y, "hp": o.hp}
            for o in fighters
            if o is not actor and o.alive
        ]

        # Build the state dict passed into the cartridge's decide(state)
        state_for_bot = {
            "turn": turn,
            "max_turns": max_turns,
            "grid": {"width": arena.width, "height": arena.height},
            "self": {"name": actor.name, "x": actor.x, "y": actor.y, "hp": actor.hp},
            "enemies": enemies,
        }

        try:
            raw_action = actor.decide(state_for_bot) if callable(actor.decide) else "wait"
        except Exception:
            raw_action = "wait"

        action = raw_action.strip().lower() if isinstance(raw_action, str) else "wait"

        if action in MOVE_DELTAS:
            dx, dy = MOVE_DELTAS[action]
            nx, ny = actor.x + dx, actor.y + dy
            if arena.in_bounds(nx, ny) and not arena.is_occupied(nx, ny, fighters):
                actor.x, actor.y = nx, ny

        elif action == "attack":
            for target in fighters:
                if target is not actor and target.alive:
                    manhattan_dist = abs(target.x - actor.x) + abs(target.y - actor.y)
                    if manhattan_dist == 1:
                        target.hp = max(0, target.hp - 25)
                        if target.hp == 0:
                            target.alive = False
                        break

        # Stop immediately if only one fighter remains
        remaining = [f for f in fighters if f.alive]
        if len(remaining) <= 1:
            winner = remaining[0] if remaining else None
            return True, f"{winner.name} wins!" if winner else "Draw!"

    return False, ""

def finalize_match(fighters: list[Fighter], turns_played: int) -> str:
    alive = [f for f in fighters if f.alive]
    winner = alive[0] if len(alive) == 1 else None

    for f in fighters:
        opponents = ", ".join(o.name for o in fighters if o is not f) or "None"
        if winner is None:
            result = "draw"
        elif f is winner:
            result = "win"
        else:
            result = "loss"

        f.data.record_match(opponent=opponents, result=result, turns=turns_played)
        try:
            f.data.save(f.player_data_path)
        except OSError as exc:
            print(f"Warning: could not save stats for {f.name}: {exc}")

    return f"Winner: {winner.name}!" if winner else "Match ended in a draw!"

def main() -> None:
    pygame.init()
    screen = pygame.display.set_mode((920, 620))
    pygame.display.set_caption("USB Bot Arena")
    clock = pygame.time.Clock()
    title_font = pygame.font.SysFont("consolas", 26)
    body_font = pygame.font.SysFont("consolas", 18)

    state = GameState.LOBBY
    arena = Arena(width=8, height=8)
    players: dict[str, dict] = {}
    rejected: set[str] = set()
    fighters: list[Fighter] = []

    turn = 0
    max_turns = 100
    turn_delay = 0.3
    last_turn_time = time.time()
    last_poll_time = 0.0
    winner_text = ""
    status_msg = "Waiting for cartridges..."

    running = True
    while running:
        now = time.time()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if state == GameState.LOBBY and event.key == pygame.K_SPACE:
                    if len(players) < 2:
                        status_msg = f"Need at least 2 players ({len(players)} ready)."
                    else:
                        ok, msg, loaded = load_data(players)
                        if ok:
                            fighters = loaded
                            arena.spawn_fighters(fighters, starting_hp=100)
                            turn = 0
                            last_turn_time = now
                            winner_text = ""
                            status_msg = f"Battle started with {len(fighters)} fighters!"
                            state = GameState.BATTLE
                        else:
                            status_msg = msg

                elif state == GameState.GAME_OVER:
                    if event.key == pygame.K_r and fighters:
                        arena.spawn_fighters(fighters, starting_hp=100)
                        turn = 0
                        last_turn_time = now
                        winner_text = ""
                        status_msg = "Rematch started!"
                        state = GameState.BATTLE
                    elif event.key == pygame.K_e:
                        fighters.clear()
                        players.clear()
                        rejected.clear()
                        winner_text = ""
                        status_msg = "Plug in cartridges to play."
                        state = GameState.LOBBY

        if state == GameState.LOBBY:
            if now - last_poll_time >= 0.4:
                last_poll_time = now
                _, _, status_msg = pg_poll_drives(players, rejected)

        elif state == GameState.BATTLE:
            if now - last_turn_time >= turn_delay:
                turn += 1
                last_turn_time = now
                done, outcome = step_battle(arena, fighters, turn, max_turns)
                if done:
                    summary = finalize_match(fighters, turns_played=turn)
                    winner_text = f"{outcome}  {summary}"
                    status_msg = "Stats saved! [R] Rematch or [E] Reset."
                    state = GameState.GAME_OVER

        draw_game(
            screen=screen,
            state=state,
            arena=arena,
            players=players,
            fighters=fighters,
            status_msg=status_msg,
            title_font=title_font,
            body_font=body_font,
            turn=turn,
            max_turns=max_turns,
            winner_text=winner_text,
        )
        pygame.display.flip()
        clock.tick(60)

    pygame.quit()

if __name__ == "__main__":
    main()