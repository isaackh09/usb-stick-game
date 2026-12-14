# USB Arena (WIP)

An offline Python grid-arena game where players bring their own USB drives acting as game cartridges. Each cartridge stores a custom Python bot script and persistent match statistics (`player_data.json`) that update across bouts.

## How It Works

1. **Detect Cartridges (`poll_drives`)**: Scans connected USB drives for valid cartridge files, loads or initializes each player's `PlayerData`, and waits until at least 2 players are connected and `[Space]` is pressed.

2. **Load Bots & Fighters (`load_data` / `load_bot_decide`)**: Dynamically imports each player's bot script with a unique module name via `importlib.util`, extracts `decide(state)`, and wraps everything into a `Fighter` instance (`list[Fighter]`).

3. **Run Turn-Based Grid Combat**: Initializes `Fighter` positions, HP, and alive status per match, steps through turns calling `fighter.decide(state)`, and validates movement and combat actions.

4. **Save Career Stats & Eject**: Updates each `Fighter`'s `PlayerData` (`wins`, `losses`, `match_history`), writes `player_data.json` back to the USB drive, and safely ejects drives when finished.

## Project File Setup

Keep your game engine modular so persistent profile data, active match state, bot loading, and the turn loop stay separate:

```
usb_cartridge_arena/
├── main.py              # Entry point, drive polling loop, match orchestration
├── models.py            # PlayerData (persistent stats) and Fighter (active match state)
├── loader.py            # load_bot_decide() and load_data()
└── README.md            # This guide

```

### Core Responsibilities

* **`PlayerData`**: Tracks long-term stats (`name`, `wins`, `losses`, `match_history`) and handles loading/saving `player_data.json`.

* **`Fighter`**: Tracks active bout state (`drive`, `info`, `data`, `decide`, `x`, `y`, `hp`, `alive`) and provides match reset helpers.

* **`load_bot_decide` & `load_data`**: Safely imports external `.py` bot files without module name collisions and returns `list[Fighter]`.

## USB Cartridge Setup

Each USB drive represents one player's cartridge. Place the player's bot `.py` file (and `player_data.json`, if already created) on the USB drive:

```
E:\                     # Example USB drive root (or cartridge folder)
├── my_bot.py           # Player's bot script containing decide(state)
└── player_data.json    # Auto-created / updated after matches

```

### Minimal Bot Example (`my_bot.py`)

Every bot script must define a `decide(state)` function that returns an action string:

```
def decide(state: dict) -> str:
    # Example smoke-test bot: always tries to move up ("w")
    return "w"

```

### Supported Bot Actions

* `"w"` — Move up (`y - 1`)

* `"s"` — Move down (`y + 1`)

* `"a"` — Move left (`x - 1`)

* `"d"` — Move right (`x + 1`)

* `"attack"` — Attack target if within valid attack range

* `"wait"` — Hold position / do nothing this turn (also used as a safe fallback for invalid or erroring bot responses)

## Running & Testing a Session

1. Plug in **2 or more** USB drives containing valid bot `.py` scripts.

2. Run `main.py` to start drive polling and watch connected cartridges appear.

3. Press **`[Space]`** once at least 2 players are ready to run `load_data()` and build the `fighters` list.

4. Verify loaded fighters (name, drive, win/loss record, and callable `decide` function) before entering the turn-by-turn combat loop.