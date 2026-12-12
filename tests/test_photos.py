"""Tests for bot/photos.py with a fake Photos library (no real library). Standard library only."""
import importlib.util
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("agent_photos", os.path.join(ROOT, "bot", "photos.py"))
photos = importlib.util.module_from_spec(spec)
spec.loader.exec_module(photos)


def make_library(root, with_albums=True):
    lib = os.path.join(root, "Test.photoslibrary")
    os.makedirs(lib + "/database")
    os.makedirs(lib + "/originals/A")
    open(lib + "/originals/A/one.jpg", "w").close()
    db = sqlite3.connect(lib + "/database/Photos.sqlite")
    db.executescript("""
        CREATE TABLE ZASSET (Z_PK INTEGER PRIMARY KEY, ZDATECREATED REAL, ZDIRECTORY TEXT, ZFILENAME TEXT, ZKIND INT,
                             ZFAVORITE INT, ZMOMENT INT, ZTRASHEDSTATE INT, ZHIDDEN INT);
        CREATE TABLE ZMOMENT (Z_PK INTEGER PRIMARY KEY, ZTITLE TEXT);
        CREATE TABLE ZPERSON (Z_PK INTEGER PRIMARY KEY, ZFULLNAME TEXT, ZDISPLAYNAME TEXT);
        CREATE TABLE ZDETECTEDFACE (Z_PK INTEGER PRIMARY KEY, ZASSETFORFACE INT, ZPERSONFORFACE INT);
        CREATE TABLE ZGENERICALBUM (Z_PK INTEGER PRIMARY KEY, ZKIND INT, ZTRASHEDSTATE INT, ZTITLE TEXT);
        CREATE TABLE Z_27ASSETS (Z_27ALBUMS INT, Z_3ASSETS INT);
        INSERT INTO ZMOMENT VALUES (1, 'Rome');
        INSERT INTO ZPERSON VALUES (1, 'Ann Example', NULL);
        INSERT INTO ZASSET VALUES (1, 600000000, 'A', 'one.jpg', 0, 1, 1, 0, 0);
        INSERT INTO ZASSET VALUES (2, 600000100, 'A', 'two.mov', 1, 0, NULL, 0, 0);
        INSERT INTO ZASSET VALUES (3, 600000200, 'A', 'gone.jpg', 0, 0, NULL, 1, 0);
        INSERT INTO ZASSET VALUES (4, 600000300, 'A', 'hidden.jpg', 0, 0, NULL, 0, 1);
        INSERT INTO ZDETECTEDFACE VALUES (1, 1, 1);
        INSERT INTO ZGENERICALBUM VALUES (1, 2, 0, 'Trip');
        INSERT INTO Z_27ASSETS VALUES (1, 1);
    """)
    if not with_albums:
        db.execute("DROP TABLE Z_27ASSETS")
    db.commit()
    db.close()
    return lib


@unittest.skipUnless(sys.platform == "darwin", "the index is for macOS")
class PhotosTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.vault = os.path.join(self.dir, "vault")
        os.makedirs(self.vault)

    def test_index_lines(self):
        lib = make_library(self.dir)
        ok, msg = photos.refresh(self.vault, lib)
        self.assertTrue(ok, msg)
        lines = [l for l in open(self.vault + "/.agent/photos.txt").read().splitlines() if not l.startswith("#")]
        self.assertEqual(len(lines), 2)  # the deleted and the hidden one are left out
        self.assertEqual(lines[0], f"2020-01-06 | Rome | Ann Example | album: Trip | favorite | photo | {lib}/originals/A/one.jpg")
        self.assertTrue(lines[1].endswith("| video | " + photos.ICLOUD))

    def test_missing_album_table_still_indexes(self):
        ok, _ = photos.refresh(self.vault, make_library(self.dir, with_albums=False))
        self.assertTrue(ok)
        self.assertIn("| - | favorite |", open(self.vault + "/.agent/photos.txt").read())

    def test_missing_library_and_no_permission_do_not_crash(self):
        ok, msg = photos.refresh(self.vault, self.dir + "/nothing")
        self.assertFalse(ok)
        self.assertIn("no Photos library", msg)
        lib = make_library(self.dir)
        with mock.patch.object(photos, "build", side_effect=PermissionError):
            ok, msg = photos.refresh(self.vault, lib)
        self.assertFalse(ok)
        self.assertIn("Full Disk Access", msg)
        with mock.patch.object(photos, "build", side_effect=sqlite3.OperationalError("unable to open database file")):
            self.assertIn("Full Disk Access", photos.refresh(self.vault, lib)[1])

    def test_not_a_mac(self):
        with mock.patch.object(photos.sys, "platform", "linux"):
            self.assertFalse(photos.refresh(self.vault, self.dir)[0])

    def test_index_is_kept_out_of_git(self):
        chores_spec = importlib.util.spec_from_file_location("c", os.path.join(ROOT, "automations", "chores.py"))
        chores = importlib.util.module_from_spec(chores_spec)
        chores_spec.loader.exec_module(chores)
        self.assertIn(".agent/photos.txt", chores.LOCAL_ONLY)


if __name__ == "__main__":
    unittest.main()
