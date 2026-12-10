"""Recorded workspace settings: the dep-set(s), variable values and deps-dir a
workspace was last updated with.

The record lives in the workspace's own deps-dir (``ivpm.json``, mirrored in
``package-lock.json``), found by scanning for the existing workspace before
the manifest is parsed. A bare ``ivpm update`` reuses it. Variables keep the
documented precedence (CLI > ``IVPM_VAR_*`` > recorded > default) and change
freely; a recorded value that only came from the manifest default follows a
changed default. Switching the dep-set needs ``--force``.

See ``rec-defines-design.md`` for the full model.
"""
import dataclasses as dc
import json
import logging
import os
from typing import Callable, Dict, List, Optional

from .msg import fatal, note, warning
from .variables import _ENV_PREFIX

_logger = logging.getLogger("ivpm.workspace_settings")

IVPM_JSON = "ivpm.json"
LOCK_FILE = "package-lock.json"

# deps-dir-origin values
ORIGIN_CLI = "cli"
ORIGIN_MANIFEST = "manifest"


@dc.dataclass
class WorkspaceRecord(object):
    """What a previous update recorded in its deps-dir."""
    path : str = None                       # file it came from, for messages
    dep_sets : Optional[List[str]] = None
    vars : Dict[str, str] = dc.field(default_factory=dict)
    # None: written by an older ivpm that did not record defaults, so a
    # default change cannot be detected for this record.
    var_defaults : Optional[Dict[str, str]] = None
    default_dep_set : Optional[str] = None
    deps_dir_origin : Optional[str] = None


def read_record(deps_dir: str) -> Optional[WorkspaceRecord]:
    """Read the settings recorded in *deps_dir*, or None when there are none.

    ``ivpm.json`` is regenerated state (it is not written when an update fails
    partway, and can be deleted by hand), so each setting it lacks falls back
    to the copy in ``package-lock.json``.
    """
    ivpm_json = {}
    json_path = os.path.join(deps_dir, IVPM_JSON)
    if os.path.isfile(json_path):
        try:
            with open(json_path) as fp:
                ivpm_json = json.load(fp)
        except Exception as e:
            warning("failed to read ivpm.json: %s" % str(e))
            ivpm_json = {}

    lock = {}
    lock_path = os.path.join(deps_dir, LOCK_FILE)
    if os.path.isfile(lock_path):
        from .package_lock import read_lock
        try:
            lock = read_lock(lock_path)
        except Exception as e:
            _logger.debug("could not read lock for recorded settings: %s", e)
            lock = {}

    if not ivpm_json and not lock:
        return None

    rec = WorkspaceRecord()
    lock_settings = lock.get("settings") or {}

    # dep-set(s): "dep-sets" (list) takes precedence over the legacy single
    # "dep-set" key; the lock is the fallback.
    if "dep-sets" in ivpm_json:
        rec.dep_sets = list(ivpm_json["dep-sets"])
        rec.path = json_path
    elif ivpm_json.get("dep-set") is not None:
        rec.dep_sets = [ivpm_json["dep-set"]]
        rec.path = json_path
    else:
        for src in (lock, lock.get("source_manifest") or {}):
            if src.get("dep_sets"):
                rec.dep_sets = list(src["dep_sets"])
                break
            if src.get("dep_set") is not None:
                rec.dep_sets = [src["dep_set"]]
                break
        if rec.dep_sets is not None:
            rec.path = lock_path

    def _get(key):
        if key in ivpm_json:
            return ivpm_json[key]
        return lock_settings.get(key)

    rec.vars = dict(_get("vars") or {})
    var_defaults = _get("var-defaults")
    rec.var_defaults = dict(var_defaults) if var_defaults is not None else None
    rec.default_dep_set = _get("default-dep-set")
    rec.deps_dir_origin = _get("deps-dir-origin")

    if rec.path is None:
        rec.path = json_path if ivpm_json else lock_path
    return rec


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------

def default_dep_set_name(proj_info) -> str:
    """The dep-set a manifest selects when none is requested."""
    if proj_info.default_dep_set is not None:
        return proj_info.default_dep_set
    if proj_info.dep_set_m:
        return list(proj_info.dep_set_m.keys())[0]
    return "default"


def recordable_vars(proj_info) -> List[str]:
    """Declared variables that are recorded. Derived ones never are: they are
    a function of the environment, and a recorded value outranks the default
    (see ``docs/source/variables.rst``, "Derived Variables Are Not
    Persisted")."""
    derived = getattr(proj_info, "derived_vars", set()) or set()
    return [n for n in (getattr(proj_info, "var_defaults", {}) or {})
            if n not in derived]


@dc.dataclass
class Resolution(object):
    proj_info : object
    dep_sets : Optional[List[str]]
    # ivpm.json / lock 'settings' content to write after a successful update
    # (dep-sets are written by the caller from the names actually installed).
    settings : dict
    # Where the dep-set selection came from, for select_dep_set diagnostics
    dep_sets_origin : Optional[str] = None


ParseFn = Callable[..., object]


def resolve(parse: ParseFn,
            record: Optional[WorkspaceRecord],
            cli_vars: Optional[Dict[str, str]],
            cli_unset: Optional[List[str]],
            req_dep_sets: Optional[List[str]],
            force: bool) -> Resolution:
    """Resolve the variables and dep-set(s) for this run.

    *parse(cli, persisted, quiet)* parses the root manifest and returns its
    ProjInfo.

    Variables keep the documented precedence, CLI > ``IVPM_VAR_*`` > recorded
    > default, and a change never needs ``--force``: like an edit to
    ``ivpm.yaml`` it reaches the packages as a spec change, and the refresh
    safety check guards any local work. Two refinements: a recorded value
    that only came from the manifest default follows a changed default, and
    ``-U NAME`` drops a recorded value. Switching the dep-set needs
    ``--force``, as before.
    """
    cli = dict(cli_vars or {})
    unset = list(cli_unset or [])
    for n in unset:
        if n in cli:
            fatal("Variable '%s' is given both -D and -U" % n)

    persisted = dict(record.vars) if record is not None else {}

    # -U: forget the recorded value, so the env / default applies again.
    unset_known = [n for n in unset if n in persisted]
    for n in unset:
        if n not in persisted:
            note("-U %s: no value recorded for it; nothing to unset" % n)
        persisted.pop(n, None)

    proj_info = parse(cli, persisted, False)
    declared = recordable_vars(proj_info)

    if record is not None:
        dropped = sorted(n for n in record.vars
                         if n not in declared
                         and n not in proj_info.resolved_vars)
        if dropped:
            note("Recorded variable(s) %s no longer declared in ivpm.yaml; "
                 "dropped" % ", ".join(dropped))

    # A recorded value equal to the default it was recorded against came from
    # the manifest, not from the user: when the manifest default changes, it
    # follows. A value set with -D or IVPM_VAR_* stays.
    follow = []
    if record is not None and record.var_defaults is not None:
        for n in declared:
            if n in cli or (_ENV_PREFIX + n.upper()) in os.environ:
                continue
            if n not in persisted or n not in record.var_defaults:
                continue
            old_def = record.var_defaults[n]
            new_def = proj_info.var_defaults.get(n)
            if persisted[n] == old_def and new_def != old_def:
                follow.append((n, old_def, new_def))
    if follow:
        for n, _, _ in follow:
            persisted.pop(n)
        proj_info = parse(cli, persisted, True)
        for n, old_def, new_def in follow:
            note("%s: ivpm.yaml changed its default from '%s' to '%s'; "
                 "using '%s'" % (n, old_def, new_def, new_def))

    for n in unset_known:
        note("%s: recorded value '%s' dropped (-U); now '%s'" % (
            n, record.vars[n], proj_info.resolved_vars.get(n)))

    # -- dep-set(s) ---------------------------------------------------------
    rec_ds = record.dep_sets if record is not None else None
    dep_sets = req_dep_sets
    origin = None
    keep_dds = None
    if rec_ds is not None:
        if req_dep_sets is None:
            dep_sets = list(rec_ds)
            origin = ("the dep-set recorded by a previous update in %s "
                      "(pass '-d <name> --force' to select a different one, "
                      "or run 'ivpm destroy' to start from a clean "
                      "workspace)" % record.path)
            old_dds = record.default_dep_set
            new_dds = default_dep_set_name(proj_info)
            if old_dds is not None and rec_ds == [old_dds] \
                    and new_dds != old_dds:
                warning("ivpm.yaml now selects dep-set '%s' by default "
                        "(was '%s'); this workspace keeps '%s'. Switch with "
                        "'ivpm update -d %s --force'." % (
                            new_dds, old_dds, old_dds, new_dds))
                # Keep the old default on record so this repeats until the
                # switch is made.
                keep_dds = old_dds
        elif set(req_dep_sets) != set(rec_ds):
            # Switching dep-sets re-shapes the workspace, so it is refused by
            # default. --force is the escape hatch (same role it plays for the
            # refresh safety errors): the requested set wins and is recorded,
            # and packages the previous set installed that the new one does
            # not name are reported as orphans after the lock is rewritten.
            if not force:
                fatal("Attempting to update with a different dep-set than "
                      "previously used: requested %s, but %s was installed "
                      "in %s. Re-run with --force to switch dep-sets, or "
                      "'ivpm destroy' to start from a clean workspace." % (
                          ",".join(req_dep_sets), ",".join(rec_ds),
                          os.path.dirname(record.path)))
            note("Switching dep-set %s -> %s (--force)" % (
                ",".join(rec_ds), ",".join(req_dep_sets)))

    names = declared
    settings = {
        "vars": {n: proj_info.resolved_vars[n] for n in names
                 if n in proj_info.resolved_vars},
        "var-defaults": {n: proj_info.var_defaults[n] for n in names},
        "default-dep-set": keep_dds or default_dep_set_name(proj_info),
    }
    return Resolution(proj_info, dep_sets, settings, dep_sets_origin=origin)


def summary_note(record: WorkspaceRecord, res: Resolution):
    """One line on an update that reused a record, naming what it reused."""
    if record is None:
        return
    pi = res.proj_info
    parts = []
    if record.dep_sets is not None and res.dep_sets == list(record.dep_sets):
        parts.append("dep-set %s" % ",".join(res.dep_sets))
    defaults = pi.var_defaults or {}
    for n in recordable_vars(pi):
        v = pi.resolved_vars.get(n)
        if n in record.vars and v == record.vars[n] and v != defaults.get(n):
            parts.append("%s=%s" % (n, v))
    if not parts:
        return
    note("Using settings recorded in %s: %s. Change a variable with "
         "-D NAME=VALUE (-U NAME to follow ivpm.yaml again); selecting a "
         "different dep-set requires -d <name> together with --force." % (
             record.path, "; ".join(parts)))

# ---------------------------------------------------------------------------
# deps-dir
# ---------------------------------------------------------------------------

def pre_scan(root_dir: str, deps_dir_override: Optional[str]):
    """Choose where to read recorded settings from before the manifest is
    parsed.  Returns ``(settings_dir or None, candidates)``."""
    from .package_lock import list_ivpm_deps_dirs
    if deps_dir_override is not None:
        return os.path.join(root_dir, deps_dir_override), None
    cands = list_ivpm_deps_dirs(root_dir)
    if len(cands) == 1:
        return cands[0], cands
    return None, cands


def choose_deps_dir(root_dir: str, deps_dir_override: Optional[str],
                    manifest_deps_dir: str, candidates,
                    quiet: bool = False):
    """Pick the deps-dir after the manifest is parsed.

    Returns ``(deps_dir_name, origin)``.  An explicit ``--deps-dir`` always
    wins; otherwise an existing workspace is preferred over starting a new one
    in the manifest's deps-dir (see design 3.4).
    """
    if deps_dir_override is not None:
        origin = (ORIGIN_MANIFEST if os.path.normpath(deps_dir_override)
                  == os.path.normpath(manifest_deps_dir) else ORIGIN_CLI)
        return deps_dir_override, origin

    names = [os.path.basename(c) for c in (candidates or [])]
    m = os.path.normpath(manifest_deps_dir)
    if not names or m in names:
        return manifest_deps_dir, ORIGIN_MANIFEST

    if len(names) == 1:
        d = names[0]
        rec = read_record(os.path.join(root_dir, d))
        origin = (rec.deps_dir_origin if rec is not None else None)
        if not quiet:
            if origin == ORIGIN_CLI:
                note("Using deps-dir %s recorded in %s (from --deps-dir; "
                     "ivpm.yaml declares %s)" % (
                         d, os.path.join(d, IVPM_JSON), manifest_deps_dir))
            else:
                warning("ivpm.yaml declares deps-dir %s, but this workspace "
                        "is in %s; using %s. To move it: "
                        "'ivpm update --deps-dir %s', then remove %s." % (
                            manifest_deps_dir, d, d, manifest_deps_dir, d))
        return d, (origin or ORIGIN_MANIFEST)

    if quiet:
        # Read-only callers (status, sync, destroy): no basis to choose, so
        # fall back to the manifest's deps-dir as before.
        return manifest_deps_dir, ORIGIN_MANIFEST
    fatal("Several IVPM workspaces found in %s (%s) and none is the deps-dir "
          "ivpm.yaml declares (%s). Pass --deps-dir to choose one." % (
              root_dir, ", ".join(sorted(names)), manifest_deps_dir))
