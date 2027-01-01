#!/usr/bin/python3 -I
"""Optional per-user installer. Does not run the app or change power settings."""
# SPDX-License-Identifier: MIT
import argparse
import os
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parent
FILES = ("uncappop", "desktop.py", "assets/uncappop.svg", "LICENSE")


def plan(home):
    local = home / ".local"
    dest = local / "share/uncappop"
    command = local / "bin/uncappop"
    launcher = local / "share/applications/uncappop.desktop"
    if any(c in str(home) for c in '\n\r\t`"$\\%'):
        raise ValueError("Unsupported characters in home path. Run the portable version.")
    desktop = f"""[Desktop Entry]
Type=Application
Name=UncapPOP!
Comment=Check for a leftover CPU frequency limit on Pop!_OS
Exec="{command}" gui
Icon={dest}/assets/uncappop.svg
Categories=System;Monitor;
Keywords=CPU;Power;Frequency;Performance;
Terminal=false
StartupNotify=false
""".encode()
    items = {dest / f: (SOURCE / f).read_bytes() for f in FILES}
    items[launcher] = desktop
    return dest, command, items


def change(home, remove):
    dest, command, items = plan(home)
    target = dest / "uncappop"
    if dest.is_symlink() or (dest / "assets").is_symlink() or dest.resolve() == SOURCE:
        raise ValueError("Choose a separate source directory and a regular installation path.")
    if os.path.lexists(command) and (not command.is_symlink() or command.readlink() != target):
        raise ValueError(f"Another command exists at {command}. Nothing changed.")
    for path, data in items.items():
        if path.is_symlink() or (path.exists() and
                (not path.is_file() or path.read_bytes() != data)):
            raise ValueError(f"Different file at {path}. Remove the earlier version first.")
    if remove:
        command.unlink(missing_ok=True)
        for path in reversed(items):
            path.unlink(missing_ok=True)
        for folder in (dest / "assets", dest):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        return
    created = []
    try:
        for path, data in items.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                with path.open("xb") as f:
                    created.append(path)
                    f.write(data)
            if path == target:
                path.chmod(0o755)
        if not command.is_symlink():
            command.parent.mkdir(parents=True, exist_ok=True)
            command.symlink_to(target)
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uninstall", action="store_true", help="remove this version's files")
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Run as your normal user without sudo.")
    try:
        change(Path.home(), args.uninstall)
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
    print("UncapPOP! removed." if args.uninstall else
          "UncapPOP! installed. Open it from Applications or run ~/.local/bin/uncappop check.")


if __name__ == "__main__":
    main()
