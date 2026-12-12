#!/usr/bin/env python3
# Search for the Photos library of a Mac (optional, macOS only, turned on with PHOTOS=1 in .env).
# The files in the library have random names, so this writes a text index: one line per photo or video with its date,
# place, the people Photos recognised, the albums and the path. The agent finds photos with grep ("the passport",
# "Rome 2019") and sends one with a PHOTO: line. The index is .agent/photos.txt in the vault, private like the rest
# of .agent. The library is opened read only, hidden and deleted photos are left out. Nothing leaves the computer.
#   python3 bot/photos.py index [library]   build the index now (the night tidy-up does it every night)
# Standard library only. Reading the library may need Full Disk Access for the program that runs this (see docs/photos.md).
import os, re, sqlite3, sys
from datetime import datetime, timedelta

DEFAULT_LIB = "~/Pictures/Photos Library.photoslibrary"
EPOCH = datetime(2001, 1, 1)  # Photos counts seconds from 2001
ICLOUD = "(only in iCloud)"


def clean(text):
    return re.sub(r"\s*[|\n\r]+\s*", " ", str(text)).strip()


def album_links(db):
    # The table joining albums and photos is named after internal numbers that change between macOS versions
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name GLOB 'Z_[0-9]*ASSETS'"):
        cols = [c[1] for c in db.execute(f'PRAGMA table_info("{table}")')]
        albums = [c for c in cols if re.fullmatch(r"Z_\d+ALBUMS", c)]
        assets = [c for c in cols if re.fullmatch(r"Z_\d+ASSETS", c)]
        if albums and assets:
            return table, albums[0], assets[0]
    return None


def lookups(db):
    people, albums = {}, {}
    for asset, name in db.execute("SELECT f.ZASSETFORFACE, COALESCE(NULLIF(p.ZFULLNAME, ''), p.ZDISPLAYNAME) FROM ZDETECTEDFACE f "
                                  "JOIN ZPERSON p ON p.Z_PK = f.ZPERSONFORFACE WHERE f.ZASSETFORFACE IS NOT NULL"):
        if name:
            people.setdefault(asset, set()).add(clean(name))
    link = album_links(db)
    if link:
        table, a_col, p_col = link
        for asset, title in db.execute(f'SELECT j."{p_col}", a.ZTITLE FROM "{table}" j JOIN ZGENERICALBUM a ON a.Z_PK = j."{a_col}" '
                                       "WHERE a.ZKIND = 2 AND a.ZTRASHEDSTATE = 0 AND a.ZTITLE IS NOT NULL"):
            albums.setdefault(asset, set()).add(clean(title))
    return people, albums


def build(lib):
    """The index lines of a library, oldest first."""
    db = sqlite3.connect(f"file:{lib}/database/Photos.sqlite?mode=ro", uri=True)
    try:
        try:
            people, albums = lookups(db)  # a database of another layout still gives dates and places
        except sqlite3.Error:
            people, albums = {}, {}
        try:
            places = dict(db.execute("SELECT Z_PK, ZTITLE FROM ZMOMENT WHERE ZTITLE IS NOT NULL"))
        except sqlite3.Error:
            places = {}
        derivs = {}  # photos that live only in iCloud: use the large preview when there is one

        def path_of(directory, filename):
            orig = f"{lib}/originals/{directory}/{filename}"
            if os.path.exists(orig):
                return orig
            folder = f"{lib}/resources/derivatives/{directory}"
            if folder not in derivs:
                derivs[folder] = os.listdir(folder) if os.path.isdir(folder) else []
            uuid = filename.split(".")[0]
            found = sorted((f for f in derivs[folder] if f.startswith(uuid)), key=lambda f: os.path.getsize(f"{folder}/{f}"))
            return f"{folder}/{found[-1]}" if found else ICLOUD

        rows = []
        for pk, created, directory, filename, kind, fav, moment in db.execute(
                "SELECT Z_PK, ZDATECREATED, ZDIRECTORY, ZFILENAME, ZKIND, ZFAVORITE, ZMOMENT FROM ZASSET "
                "WHERE ZTRASHEDSTATE = 0 AND ZHIDDEN = 0 AND ZFILENAME IS NOT NULL ORDER BY ZDATECREATED"):
            try:
                day = (EPOCH + timedelta(seconds=created)).strftime("%Y-%m-%d")
            except (TypeError, OverflowError):  # missing or absurd dates in some imported photos
                day = "date ?"
            rows.append(" | ".join([day, clean(places.get(moment) or "-"), ", ".join(sorted(people.get(pk, ()))) or "-",
                                    "album: " + ", ".join(sorted(albums.get(pk, ()))) if pk in albums else "-",
                                    "favorite" if fav else "-", "video" if kind == 1 else "photo",
                                    path_of(directory, filename)]))
        return rows
    finally:
        db.close()


def refresh(vault, lib=None, now=None):
    """Write .agent/photos.txt. Returns (ok, one plain line about what happened); never raises."""
    if sys.platform != "darwin":
        return False, "Photos search works only on a Mac"
    lib = os.path.expanduser(lib or DEFAULT_LIB)
    if not os.path.isdir(lib):
        return False, f"no Photos library at {lib}"
    try:
        rows = build(lib)
    except PermissionError:
        return False, denied()
    except sqlite3.Error as e:
        if "unable to open" in str(e) or "authorization" in str(e):
            return False, denied()
        return False, f"the Photos database could not be read ({e})"
    except OSError as e:
        return False, denied() if e.errno in (1, 13) else f"the Photos library could not be read ({e})"
    out = os.path.join(vault, ".agent", "photos.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
    with open(out + ".tmp", "w") as f:
        f.write(f"# Index of the Photos library, updated {stamp}: {len(rows)} items.\n"
                "# One line per item: date | place | people | album | favorite | photo or video | path.\n"
                "# Search it with grep (a person, place, year, album), then send the file with a PHOTO: <path> line.\n")
        f.write("\n".join(rows) + ("\n" if rows else ""))
    os.replace(out + ".tmp", out)
    return True, f"photos indexed: {len(rows)} items"


def denied():
    return ("macOS does not let this program read the Photos library. Open System Settings, Privacy and Security, "
            "Full Disk Access, and switch on the Terminal or the Python that runs the assistant. Then run it again.")


def main(argv):
    if not argv or argv[0] != "index" or len(argv) > 2:
        print(__doc__, file=sys.stderr)
        return 2
    vault = os.path.expanduser(os.environ.get("VAULT_DIR") or os.getcwd())
    ok, msg = refresh(vault, argv[1] if len(argv) > 1 else None)
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
