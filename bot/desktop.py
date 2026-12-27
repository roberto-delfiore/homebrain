#!/usr/bin/python3 -I
"""Puts a copy of one file of a family profile on the computer's desktop.

    python3 bot/desktop.py /path/inside/your/folder/model.3mf

A family profile writes only inside its own folder. This helper is the one way out to the desktop, and it only adds:
the file must be a document, a picture or a 3D model (EXTENSIONS) inside AGENT_PROFILE_DIR, not in a hidden folder,
nothing already on the desktop is replaced (a second copy gets a number), and only a profile with PROFILE_DESKTOP=1
may call it (hooks/guard.py). Programs and scripts are never copied: a double click would run them.
Standard library only.
"""
import os
import shutil
import sys

# what opens by a double click without running anything
EXTENSIONS = (".pdf", ".txt", ".md", ".csv", ".docx", ".xlsx", ".pptx", ".odt", ".ods",
              ".png", ".jpg", ".jpeg", ".heic", ".gif", ".webp", ".tif", ".tiff", ".bmp",
              ".3mf", ".stl", ".obj", ".step", ".stp",
              ".mp3", ".m4a", ".wav", ".mp4", ".mov")


def allowed_file(path, home):
    """The real path when `path` is a file of an allowed kind under `home`, outside its hidden folders, else None."""
    real, root = os.path.realpath(os.path.expanduser(path)), os.path.realpath(home)
    if not (real.lower().endswith(EXTENSIONS) and os.path.isfile(real) and os.path.commonpath([real, root]) == root):
        return None
    return None if any(part.startswith(".") for part in os.path.relpath(real, root).split(os.sep)) else real


def copy(real, desktop):
    """Copies `real` into `desktop` under a name that is free, and returns the path of the copy."""
    stem, ext = os.path.splitext(os.path.basename(real))
    n = 1
    while True:
        target = os.path.join(desktop, f"{stem}{'' if n == 1 else f' {n}'}{ext}")
        with open(real, "rb") as source:
            try:
                out = open(target, "xb")  # fails on anything already there, a link included
            except FileExistsError:
                n += 1
                continue
            with out:
                shutil.copyfileobj(source, out)
        return target


def main(argv, env=os.environ):
    home = env.get("AGENT_PROFILE_DIR") or ""
    if not home:
        print("this is for a family profile: AGENT_PROFILE_DIR is not set")
        return 2
    if len(argv) != 2:
        print("usage: desktop.py <file of your folder>")
        return 2
    real = allowed_file(argv[1], home)
    if not real:
        print("refused: only a document, a picture, a video, a sound or a 3D model inside your own folder")
        return 2
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desktop):
        print("copy failed: this computer has no Desktop folder")
        return 1
    try:
        print("on the desktop:", copy(real, desktop))
    except OSError as e:
        print("copy failed:", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
