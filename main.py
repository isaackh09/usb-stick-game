from pathlib import Path
import os
import string
import ctypes
import time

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
    # else:
    #     for base in (Path("/Volumes")), Path("/media"), Path("/mnt"):
    #         if base.exists():
    #             for child in base.iterdir():
    #                 if child.is_dir():
    #                     roots.append(child)

    return roots

def poll_drives():
    print("Waiting for players...\n")
    players = {}
    start_time = time.time()
    while True:
        for drive in list_drives():
            if drive not in players:
                players[drive] = 1
                print(f"Player {drive[0]} has joined.")

        for player in list(players):
            if player not in list_drives():
                print(f"Player {player[0]} has left.")
                del players[player]

        if time.time() >= start_time + 99:
            break

        time.sleep(0.1)

        
if __name__ == "__main__":
    poll_drives()