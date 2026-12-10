"""
Tests for the recorded workspace settings (rec-defines-design.md, rev 4).

A workspace records its variable values and dep-set(s) in its own deps-dir.
A bare ``ivpm update`` reuses them -- including when the manifest declares a
deps-dir other than ``packages``, which used to lose every ``-D`` value (the
reported bug). Variables keep the documented precedence (CLI > IVPM_VAR_* >
recorded > default) and change without ``--force``; a recorded value that only
came from the manifest default follows a changed default; ``-U`` drops a
recorded value. Switching the dep-set still needs ``--force``.
"""
import json
import os

from .test_base import TestBase
from ivpm.project_ops import ProjectOps
from ivpm.package_lock import LOCK_VERSION
from ivpm.yamlsrc import SrcLoaderError


class _Args(object):
    anonymous_git = None


class _Capture(object):
    """Collect the notes and warnings the settings resolver emits."""

    def __enter__(self):
        import ivpm.workspace_settings as ws
        import ivpm.project_ops as po
        self._ws, self._po = ws, po
        self._orig = (ws.note, ws.warning, po.note, po.warning)
        self.notes, self.warnings = [], []
        ws.note = po.note = lambda m, loc=None: self.notes.append(m)
        ws.warning = po.warning = lambda m, loc=None: self.warnings.append(m)
        return self

    def __exit__(self, *exc):
        ws, po = self._ws, self._po
        ws.note, ws.warning, po.note, po.warning = self._orig
        return False

    @property
    def note_text(self):
        return "\n".join(self.notes)

    @property
    def warning_text(self):
        return "\n".join(self.warnings)


class _WsTestBase(TestBase):

    def setUp(self):
        super().setUp()
        self._saved_env = {k: v for k, v in os.environ.items()
                           if k.startswith("IVPM_VAR_")}
        for k in self._saved_env:
            del os.environ[k]
        self.leaf = os.path.join(self.testdir, "src", "leaf")
        os.makedirs(self.leaf)
        with open(os.path.join(self.leaf, "README"), "w") as fp:
            fp.write("leaf\n")

    def tearDown(self):
        for k in [k for k in os.environ if k.startswith("IVPM_VAR_")]:
            del os.environ[k]
        os.environ.update(self._saved_env)
        super().tearDown()

    def manifest(self, deps_dir="import", flavor="none", other="a",
                 default_dep_set="default", extra_vars="", include=None):
        """``flavor`` picks the base dep-set of 'default' (none: empty, all:
        one local 'dir' package). ``other`` is referenced nowhere."""
        dd = "  deps-dir: %s\n" % deps_dir if deps_dir and not include else ""
        inc = "  include: [%s]\n" % include if include else ""
        text = (
            "package:\n"
            "  name: demo\n"
            + inc + dd +
            "  default-dep-set: %s\n"
            "  vars:\n"
            "    flavor: %s\n"
            "    other: %s\n"
            "%s"
            "  dep-sets:\n"
            "    - name: none\n"
            "      deps: []\n"
            "    - name: all\n"
            "      deps:\n"
            "        - name: leaf\n"
            "          url: file://%s\n"
            "          src: dir\n"
            "    - name: default\n"
            "      uses: ${{flavor}}\n"
            "    - name: alt\n"
            "      deps: []\n"
        ) % (default_dep_set, flavor, other, extra_vars, self.leaf)
        with open(os.path.join(self.testdir, "ivpm.yaml"), "w") as fp:
            fp.write(text)

    def update(self, D=None, U=None, d=None, force=False, deps_dir=None,
               from_manifest=None, root=None):
        ProjectOps(root or self.testdir).update(
            dep_set=d, skip_venv=True, args=_Args(), force=force,
            cli_overrides=D or {}, cli_unset=U or [],
            deps_dir_override=deps_dir, from_manifest=from_manifest)

    def ivpm_json(self, deps_dir="import", root=None):
        with open(os.path.join(root or self.testdir, deps_dir, "ivpm.json")) as fp:
            return json.load(fp)

    def lock(self, deps_dir="import", root=None):
        with open(os.path.join(root or self.testdir, deps_dir,
                               "package-lock.json")) as fp:
            return json.load(fp)

    def mk_lock_only_ws(self, name, ivpm_json=None):
        """A minimal workspace dir: a valid (empty) lock, optional ivpm.json."""
        d = os.path.join(self.testdir, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "package-lock.json"), "w") as fp:
            json.dump({"ivpm_lock_version": LOCK_VERSION, "packages": {}}, fp)
        if ivpm_json is not None:
            with open(os.path.join(d, "ivpm.json"), "w") as fp:
                json.dump(ivpm_json, fp)
        return d


class TestIssueRegression(_WsTestBase):
    """The reported bug: -D is lost by a bare update with a custom deps-dir."""

    def _check_sticky(self, deps_dir):
        self.manifest(deps_dir=deps_dir)
        self.update(D={"flavor": "all"})
        self.assertEqual("all", self.ivpm_json(deps_dir)["vars"]["flavor"])
        self.update()
        self.assertEqual("all", self.ivpm_json(deps_dir)["vars"]["flavor"])
        self.assertIn("leaf", self.lock(deps_dir)["packages"])
        pi, dd, _, _ = ProjectOps(self.testdir)._init(announce_recorded=False)
        self.assertEqual("all", pi.resolved_vars["flavor"])
        self.assertEqual(os.path.join(self.testdir, deps_dir), dd)

    def test_sticky_default_deps_dir(self):
        self._check_sticky("packages")

    def test_sticky_custom_deps_dir(self):
        self._check_sticky("import")

    def test_sticky_deps_dir_from_include(self):
        with open(os.path.join(self.testdir, "base.yaml"), "w") as fp:
            fp.write("package:\n  deps-dir: import\n")
        self.manifest(include="base.yaml")
        self.update(D={"flavor": "all"})
        self.update()
        self.assertEqual("all", self.ivpm_json("import")["vars"]["flavor"])
        self.assertFalse(os.path.exists(os.path.join(self.testdir, "packages")))

    def test_lock_mirrors_settings(self):
        self.manifest()
        self.update(D={"flavor": "all"})
        settings = self.lock()["settings"]
        self.assertEqual("all", settings["vars"]["flavor"])
        self.assertEqual("none", settings["var-defaults"]["flavor"])
        self.assertEqual("default", settings["default-dep-set"])

    def test_lock_fallback_when_ivpm_json_missing(self):
        self.manifest()
        self.update(D={"flavor": "all"})
        os.remove(os.path.join(self.testdir, "import", "ivpm.json"))
        self.update()
        self.assertEqual("all", self.ivpm_json()["vars"]["flavor"])

    def test_from_replay_keeps_D(self):
        src = os.path.join(self.testdir, "catalog")
        os.makedirs(src)
        self.manifest()
        os.rename(os.path.join(self.testdir, "ivpm.yaml"),
                  os.path.join(src, "ivpm.yaml"))
        work = os.path.join(self.testdir, "work")
        os.makedirs(work)
        self.update(D={"flavor": "all"}, root=work,
                    from_manifest=os.path.join(src, "ivpm.yaml"))
        self.update(root=work)      # replay from the lock
        self.assertEqual("all", self.ivpm_json(root=work)["vars"]["flavor"])
        self.assertIn("leaf", self.lock(root=work)["packages"])


class TestVariables(_WsTestBase):

    def test_D_change_needs_no_force(self):
        self.manifest()
        self.update(D={"flavor": "all"})
        self.update(D={"flavor": "none"})
        self.assertEqual("none", self.ivpm_json()["vars"]["flavor"])
        self.assertNotIn("leaf", self.lock()["packages"])

    def test_env_beats_recorded(self):
        self.manifest()
        self.update(D={"flavor": "all"})
        os.environ["IVPM_VAR_FLAVOR"] = "none"
        self.update()
        self.assertEqual("none", self.ivpm_json()["vars"]["flavor"])

    def test_default_change_followed(self):
        self.manifest(flavor="none")
        self.update()
        self.manifest(flavor="all")
        with _Capture() as cap:
            self.update()
        self.assertEqual("all", self.ivpm_json()["vars"]["flavor"])
        self.assertIn("leaf", self.lock()["packages"])
        self.assertIn("changed its default from 'none' to 'all'", cap.note_text)
        self.assertEqual([], cap.warnings)

    def test_default_change_keeps_D_value(self):
        self.manifest(other="a")
        self.update(D={"other": "b"})
        self.manifest(other="c")
        with _Capture() as cap:
            self.update()
        self.assertEqual("b", self.ivpm_json()["vars"]["other"])
        self.assertNotIn("changed its default", cap.note_text)

    def test_unchanged_default_is_quiet(self):
        self.manifest()
        self.update(D={"other": "b"})
        with _Capture() as cap:
            self.update()
        self.assertNotIn("changed its default", cap.note_text)
        self.assertEqual([], cap.warnings)

    def test_U_returns_to_default_then_follows(self):
        self.manifest(flavor="none")
        self.update(D={"flavor": "all"})
        with _Capture() as cap:
            self.update(U=["flavor"])
        self.assertEqual("none", self.ivpm_json()["vars"]["flavor"])
        self.assertIn("dropped (-U)", cap.note_text)
        self.manifest(flavor="all")
        self.update()
        self.assertEqual("all", self.ivpm_json()["vars"]["flavor"])

    def test_U_of_unrecorded_is_a_note(self):
        self.manifest()
        with _Capture() as cap:
            self.update(U=["flavor"])
        self.assertIn("nothing to unset", cap.note_text)

    def test_D_and_U_same_name_is_fatal(self):
        self.manifest()
        with self.assertRaises(SrcLoaderError):
            self.update(D={"flavor": "all"}, U=["flavor"])

    def test_legacy_record_keeps_value_and_gains_defaults(self):
        # Written by an older ivpm: no var-defaults, so a default change can't
        # be told from a choice. The recorded value stays, as it always did.
        self.manifest(flavor="all")
        self.mk_lock_only_ws("import", {"dep-set": "default",
                                        "vars": {"flavor": "none",
                                                 "other": "a"}})
        self.update()
        j = self.ivpm_json()
        self.assertEqual("none", j["vars"]["flavor"])
        self.assertEqual({"flavor": "all", "other": "a"}, j["var-defaults"])

    def test_undeclared_recorded_var_dropped(self):
        self.manifest()
        self.mk_lock_only_ws("import", {"dep-set": "default",
                                        "vars": {"gone": "x"}})
        with _Capture() as cap:
            self.update()
        self.assertIn("gone", cap.note_text)
        self.assertNotIn("gone", self.ivpm_json()["vars"])

    def test_derived_vars_not_recorded(self):
        self.manifest()
        self.update()
        j = self.ivpm_json()
        for name in list(j["vars"]) + list(j["var-defaults"]):
            self.assertFalse(name.startswith("ivpm_"), name)

    def test_summary_note_names_reused_settings(self):
        self.manifest()
        self.update(D={"flavor": "all"})
        with _Capture() as cap:
            self.update()
        self.assertIn("flavor=all", cap.note_text)
        self.assertNotIn("other=", cap.note_text)
        self.assertIn("-U NAME", cap.note_text)


class TestDepSet(_WsTestBase):

    def test_default_dep_set_change_warns_and_keeps(self):
        self.manifest(default_dep_set="default")
        self.update()
        self.manifest(default_dep_set="alt")
        for _ in range(2):          # repeats until the switch is made
            with _Capture() as cap:
                self.update()
            self.assertIn("now selects dep-set 'alt'", cap.warning_text)
            self.assertEqual("default", self.ivpm_json()["dep-set"])
        self.update(d=["alt"], force=True)
        with _Capture() as cap:
            self.update()
        self.assertEqual([], cap.warnings)
        self.assertEqual("alt", self.ivpm_json()["dep-set"])

    def test_explicit_dep_set_not_affected_by_default_change(self):
        self.manifest(default_dep_set="default")
        self.update(d=["alt"])
        self.manifest(default_dep_set="none")
        with _Capture() as cap:
            self.update()
        self.assertEqual([], cap.warnings)
        self.assertEqual("alt", self.ivpm_json()["dep-set"])

    def test_switch_still_needs_force(self):
        self.manifest()
        self.update()
        with self.assertRaises(SrcLoaderError):
            self.update(d=["alt"])
        self.update(d=["alt"], force=True)
        self.assertEqual("alt", self.ivpm_json()["dep-set"])

    def test_force_keeps_recorded_vars(self):
        self.manifest()
        self.update(D={"flavor": "all"})
        self.update(force=True)
        self.assertEqual("all", self.ivpm_json()["vars"]["flavor"])


class TestDepsDir(_WsTestBase):

    def test_cli_deps_dir_reused_by_bare_update(self):
        self.manifest(deps_dir="packages")
        self.update(D={"flavor": "all"}, deps_dir="foo")
        self.assertEqual("cli", self.ivpm_json("foo")["deps-dir-origin"])
        with _Capture() as cap:
            self.update()
        self.assertIn("Using deps-dir foo", cap.note_text)
        self.assertFalse(os.path.exists(os.path.join(self.testdir, "packages")))
        self.assertEqual("all", self.ivpm_json("foo")["vars"]["flavor"])

    def test_manifest_moved_deps_dir_warns_and_keeps(self):
        self.manifest(deps_dir="import")
        self.update(D={"flavor": "all"})
        self.manifest(deps_dir="deps")
        with _Capture() as cap:
            self.update()
        self.assertIn("declares deps-dir deps", cap.warning_text)
        self.assertFalse(os.path.exists(os.path.join(self.testdir, "deps")))
        self.assertEqual("all", self.ivpm_json("import")["vars"]["flavor"])

    def test_explicit_move_then_bare_uses_new(self):
        self.manifest(deps_dir="import")
        self.update()
        self.manifest(deps_dir="deps")
        self.update(deps_dir="deps")
        self.assertTrue(os.path.isdir(os.path.join(self.testdir, "import")))
        with _Capture() as cap:
            self.update()
        self.assertEqual([], cap.warnings)
        self.assertEqual("manifest", self.ivpm_json("deps")["deps-dir-origin"])

    def test_several_workspaces_none_declared_is_fatal(self):
        self.manifest(deps_dir="packages")
        self.mk_lock_only_ws("a")
        self.mk_lock_only_ws("b")
        with self.assertRaises(SrcLoaderError) as ctx:
            self.update()
        self.assertIn("--deps-dir", str(ctx.exception))
        self.update(deps_dir="b")

    def test_stale_packages_record_does_not_leak(self):
        self.manifest(deps_dir="import")
        self.mk_lock_only_ws("packages", {"dep-set": "default",
                                          "vars": {"flavor": "all"}})
        self.mk_lock_only_ws("import", {"dep-set": "default",
                                        "vars": {"flavor": "none"}})
        self.update()
        self.assertEqual("none", self.ivpm_json("import")["vars"]["flavor"])
        self.assertNotIn("leaf", self.lock("import")["packages"])

    def test_non_ivpm_lock_is_not_a_workspace(self):
        self.manifest(deps_dir="import")
        os.makedirs(os.path.join(self.testdir, "web"))
        with open(os.path.join(self.testdir, "web", "package-lock.json"), "w") as fp:
            json.dump({"name": "web", "lockfileVersion": 3}, fp)
        self.update()
        self.assertTrue(os.path.isfile(
            os.path.join(self.testdir, "import", "ivpm.json")))

    def test_status_finds_cli_deps_dir_workspace(self):
        self.manifest(deps_dir="packages")
        self.update(deps_dir="foo")
        _, dd = ProjectOps(self.testdir)._resolve_deps_dir()
        self.assertEqual(os.path.join(self.testdir, "foo"), dd)

    def test_deps_dir_moved_by_recorded_var_is_fatal(self):
        self.manifest(deps_dir="${{flavor}}-deps")
        self.mk_lock_only_ws("none-deps", {"dep-set": "default",
                                           "vars": {"flavor": "all"}})
        self.mk_lock_only_ws("x-deps")
        with self.assertRaises(SrcLoaderError) as ctx:
            self.update()
        self.assertIn("--deps-dir", str(ctx.exception))
