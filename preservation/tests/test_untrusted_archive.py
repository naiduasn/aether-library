"""Hostile archives and preset bundles must be refused without writing anything. Offline, synthetic fixtures."""
import hashlib
import json
import shutil
import stat
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aether_preservation as ap  # noqa: E402
from test_preservation import RAIN_CONTROLS, make_component  # noqa: E402

RAIN_SOURCE = "deps/fixture.rain/1.0.0/source.txt"


def snapshot(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.cache = self.tmp / "cache"
        make_component(self.cache, "fixture.rain", "1.0.0", "rain v1", RAIN_CONTROLS)
        self.project = self.tmp / "proj"
        (self.project / "presets").mkdir(parents=True)
        ap.pin(self.project, self.cache, [("fixture.rain", "1.0.0")])


class Archive(Base):
    def setUp(self):
        super().setUp()
        self.good, self.bad = self.tmp / "good.zip", self.tmp / "bad.zip"
        ap.pack(self.project, self.cache, self.good)
        self.dest, self.fresh = self.tmp / "dest", self.tmp / "fresh-cache"
        # Keep restore's staging area inside self.tmp so escapes and leftovers show up in snapshot().
        (self.tmp / "staging").mkdir()
        p = patch.object(tempfile, "tempdir", str(self.tmp / "staging"))
        p.start()
        self.addCleanup(p.stop)

    def rewrite(self, add=(), drop=(), replace=None, relist=()):
        """good.zip -> bad.zip. `relist` names get their archive.json hash updated (or removed if dropped)."""
        with zipfile.ZipFile(self.good) as z:
            entries = {i.filename: z.read(i) for i in z.infolist()}
        entries.update(replace or {})
        for name in drop:
            del entries[name]
        if relist:
            manifest = json.loads(entries["archive.json"])
            for name in relist:
                if name in entries:
                    manifest["files"][name] = hashlib.sha256(entries[name]).hexdigest()
                else:
                    del manifest["files"][name]
            entries["archive.json"] = json.dumps(manifest).encode()
        with warnings.catch_warnings(), zipfile.ZipFile(self.bad, "w") as z:
            warnings.simplefilter("ignore")  # deliberate duplicate names
            for name, data in [*entries.items(), *add]:
                if isinstance(name, str):  # a bare-str writestr omits S_IFREG, which restore rejects
                    name = zipfile.ZipInfo(name)
                    name.external_attr = (stat.S_IFREG | 0o644) << 16
                z.writestr(name, data)

    def assert_refused(self, message="", **restore_kw):
        before = snapshot(self.tmp)
        with self.assertRaisesRegex(ap.PreservationError, message):
            ap.restore(self.bad, self.dest, self.fresh, **restore_kw)
        self.assertEqual(snapshot(self.tmp), before)
        self.assertFalse(Path("/etc/x").exists())

    def restore_tampered(self):
        before = snapshot(self.tmp)
        r = ap.restore(self.bad, self.dest, self.fresh)
        self.assertFalse(r["ok"], r)
        self.assertTrue(r["tampered"], r)
        self.assertEqual(snapshot(self.tmp), before)
        return r

    def test_control_unmodified_archive_restores(self):
        self.rewrite()
        self.assertTrue(ap.restore(self.bad, self.dest, self.fresh)["ok"])

    def test_unsafe_member_names(self):
        for name in ("/etc/x", "../escape", "../../escape", "a/../../b", "a\\b", "C:/x", "../dir/"):
            with self.subTest(name=name):
                self.rewrite(add=[(name, b"evil")])
                self.assert_refused("unsafe path")

    def test_nul_byte_in_name(self):
        with self.assertRaises(ap.PreservationError):
            ap.safe_member_path("a\0b")
        manifest = json.dumps({"schema": 1, "files": {"a\0b": "0" * 64}}).encode()
        self.rewrite(replace={"archive.json": manifest})
        self.assert_refused("unsafe path")
        # zipfile truncates member names at NUL, so a raw NUL in the zip surfaces as an unlisted "project/a".
        self.rewrite(add=[("project/aQb", b"evil")])
        self.bad.write_bytes(self.bad.read_bytes().replace(b"project/aQb", b"project/a\0b"))
        r = ap.restore(self.bad, self.dest, self.fresh)
        self.assertFalse(r["ok"])
        self.assertEqual(r["unlisted"], ["project/a"])

    # Regression: PurePosixPath drops "" segments before safe_member_path checks for them.
    def test_empty_segment(self):
        self.rewrite(add=[("a//b", b"evil")])
        self.assert_refused("unsafe path")

    # Regression: PurePosixPath drops "." segments before safe_member_path checks for them.
    def test_dot_segment(self):
        self.rewrite(add=[("a/./b", b"evil")])
        self.assert_refused("unsafe path")

    # Regression: the name "." has no parts, passes validation, and restore leaks a raw OSError.
    def test_bare_dot_name(self):
        self.rewrite(add=[(".", b"evil")])
        self.assert_refused("unsafe path")

    def test_symlink_entry(self):
        link = zipfile.ZipInfo("project/link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.rewrite(add=[(link, b"/etc/passwd")])
        self.assert_refused("not a regular file")

    def test_duplicate_names(self):
        for names in (("project/A.txt", "project/A.txt"), ("project/A.txt", "project/a.txt")):
            with self.subTest(names=names):
                self.rewrite(add=[(n, b"x") for n in names])
                self.assert_refused("duplicate entry")

    def test_missing_manifest(self):
        self.rewrite(drop=["archive.json"])
        self.assert_refused("archive.json missing")

    def test_wrong_manifest_schema(self):
        for manifest in ({"schema": 999, "files": {}}, {"schema": 1, "files": []}, {}):
            with self.subTest(manifest=manifest):
                self.rewrite(replace={"archive.json": json.dumps(manifest).encode()})
                self.assert_refused("unsupported archive.json")

    def test_expected_sha_mismatch(self):
        self.rewrite()
        self.assert_refused("expected", expected_sha256="0" * 64)

    def test_unlisted_entry_is_reported(self):
        self.rewrite(add=[("project/extra.txt", b"evil")])
        r = ap.restore(self.bad, self.dest, self.fresh)
        self.assertFalse(r["ok"])
        self.assertEqual(r["unlisted"], ["project/extra.txt"])

    # Regression: restore returns ok=False for unlisted entries but still writes them into the project.
    def test_unlisted_entry_is_not_written(self):
        self.rewrite(add=[("project/presets/injected.json", b"{}")])
        ap.restore(self.bad, self.dest, self.fresh)
        self.assertFalse((self.dest / "presets" / "injected.json").exists())

    def test_listed_but_absent(self):
        self.rewrite(drop=[RAIN_SOURCE])
        self.assertIn(f"{RAIN_SOURCE}: listed but absent", self.restore_tampered()["tampered"])

    def test_modified_content(self):
        self.rewrite(replace={RAIN_SOURCE: b"evil"})
        self.restore_tampered()

    def test_hostile_lock_refs(self):
        for key, value in (("id", "../x"), ("id", "/etc/x"), ("version", ".."), ("version", "../x")):
            with self.subTest(**{key: value}):
                lock = json.loads((self.project / "lock.json").read_text())
                lock["dependencies"][0][key] = value
                self.rewrite(replace={"project/lock.json": json.dumps(lock).encode()}, relist=["project/lock.json"])
                self.assert_refused("invalid")

    def test_dependency_missing_from_deps(self):
        names = [RAIN_SOURCE, "deps/fixture.rain/1.0.0/component.json"]
        self.rewrite(drop=names, relist=names)
        r = ap.restore(self.bad, self.dest, self.fresh)
        self.assertFalse(r["ok"])
        self.assertEqual(r["missing"], ["fixture.rain@1.0.0"])
        self.assertEqual((r["tampered"], r["installed"]), ([], []))
        self.assertFalse(self.fresh.exists())

    def test_non_empty_destination(self):
        self.rewrite()
        self.dest.mkdir()
        (self.dest / "mine.txt").write_text("keep")
        self.assert_refused("destination not empty")

    def test_size_caps(self):
        self.rewrite()
        for cap, value in (("MAX_ENTRIES", 1), ("MAX_FILE_BYTES", 4), ("MAX_TOTAL_BYTES", 16)):
            with self.subTest(cap), patch.object(ap, cap, value):
                self.assert_refused("too (many|large)")

    # Regression: a corrupt zip or non-JSON archive.json leaks BadZipFile / JSONDecodeError instead of PreservationError.
    def test_malformed_archive(self):
        self.rewrite(replace={"archive.json": b"not json"})
        self.assert_refused()

    # Regression: a member that is both a file and a parent directory leaks FileExistsError.
    def test_file_directory_collision(self):
        self.rewrite(add=[("project/a", b"x"), ("project/a/b", b"x")])
        self.assert_refused()


class Bundle(Base):
    def setUp(self):
        super().setUp()
        (self.project / "presets" / "soft.json").write_text(json.dumps(
            {"name": "soft", "component": "fixture.rain", "component_version": "1.0.0", "values": {"density": 0.3}}))
        self.path = self.tmp / "bundle.json"
        self.bundle = ap.export_preset(self.project, "soft", "a", {"reuse": True}, [], self.path)
        self.target = self.tmp / "target"
        (self.target / "presets").mkdir(parents=True)
        ap.pin(self.target, self.cache, [("fixture.rain", "1.0.0")])

    def write(self, mutate=lambda bundle: None):
        bundle = json.loads(json.dumps(self.bundle))
        mutate(bundle["payload"])
        bundle["payload_sha256"] = hashlib.sha256(ap._canonical(bundle["payload"])).hexdigest()
        self.path.write_text(json.dumps(bundle))

    def assert_import_refused(self, message=""):
        before = snapshot(self.tmp)
        with self.assertRaisesRegex(ap.PreservationError, message):
            ap.import_preset(self.path, self.target, self.cache, set(), accept=True)
        self.assertEqual(snapshot(self.tmp), before)

    def assert_blocked(self, message):
        before = snapshot(self.tmp)
        blocking = ap.preview_import(self.path, self.cache, set())["blocking"]
        self.assertIn(message, " ".join(blocking))
        self.assertEqual(snapshot(self.tmp), before)
        self.assert_import_refused("import blocked")

    def test_control_unmodified_bundle_imports(self):
        self.write()
        ap.import_preset(self.path, self.target, self.cache, set(), accept=True)
        self.assertTrue((self.target / "presets" / "soft.json").is_file())

    def test_not_json(self):
        for raw in (b"not json", b"\xff\xfe\x00"):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.assert_import_refused("not JSON")

    def test_wrong_format_and_extra_keys(self):
        for change, message in (({"format": "other"}, "not a supported"), ({"schema": 2}, "not a supported"),
                                ({"hook": "x"}, "unexpected top-level")):
            with self.subTest(change=change):
                self.path.write_text(json.dumps({**self.bundle, **change}))
                self.assert_import_refused(message)

    def test_extra_payload_key(self):
        self.write(lambda p: p.update(hook="x"))
        self.assert_import_refused("payload must have exactly")

    def test_oversize(self):
        self.write()
        with patch.object(ap, "MAX_BUNDLE_BYTES", 10):
            self.assert_import_refused("too large")

    def test_traversal_preset_name(self):
        for name in ("../x", "/etc/x", "a/b", ".."):
            with self.subTest(name=name):
                self.write(lambda p: p["preset"].update(name=name))
                self.assert_import_refused("invalid component id")

    def test_non_data_field(self):
        self.write(lambda p: p["preset"].update(script="import os"))
        self.assert_blocked("non-data fields")

    def test_non_scalar_values(self):
        for value in (True, [1], {"code": "x"}, None):
            with self.subTest(value=value):
                self.write(lambda p: p["preset"]["values"].update(density=value))
                self.assert_blocked("must be a number or string")

    # NaN/Infinity compare False against both bounds, so they are rejected while parsing.
    def test_nan_value(self):
        self.write(lambda p: p["preset"]["values"].update(density=float("nan")))
        with self.assertRaisesRegex(ap.PreservationError, "non-finite"):
            ap.preview_import(self.path, self.cache, set())

    # Regression: _ID_RE uses `$` with match(), so a trailing newline is accepted and written into a filename.
    def test_preset_name_trailing_newline(self):
        self.write(lambda p: p["preset"].update(name="x\n"))
        self.assert_import_refused("invalid component id")


if __name__ == "__main__":
    unittest.main()
