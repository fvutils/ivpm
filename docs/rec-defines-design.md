# Recorded workspace settings (dep-set, vars, deps-dir): design

Status: **rev 4, implemented (uncommitted), 2026-12-09.** Source: `issue.md`.
Section 6 has the step status; section 7 records how the design got here.

## 1. Problem (confirmed)

Reproduced on this branch (2.43.0) with the manifest from `issue.md`, calling
`ProjectOps.update(cli_overrides={"flavor": "all"})` and then a bare `update()`:

```
packages {'flavor': 'all'} -> {'flavor': 'all'}
import   {'flavor': 'all'} -> {'flavor': 'none'}    <- bug
```

### Root cause

`ProjectOps._init` (`src/ivpm/project_ops.py:1457-1530`) loads the persisted
vars before the manifest is parsed, so it doesn't yet know the manifest's
`deps-dir`. It reads `<deps_dir_override or "packages">/ivpm.json`. Everything
else in `ivpm.json` (dep-sets, handler state) is read from the real dir after
parsing. `update()` writes `vars` back to the real dir (line ~465), so a bare
update writes the defaults over what was saved.

### Blast radius

| Path | Effect with a custom deps-dir |
|---|---|
| bare `ivpm update` (and the githooks workspace-sync builtin) | vars reset to defaults, then those defaults are saved |
| `ivpm build` (`_init(announce_recorded=False)`) | builds against the defaults: wrong dep-set contents or `with:` |
| clone-provided config (`default_config` branch) | same |
| `--from` replay (`persisted_vars={}`, line 1507) | same: `-D` values are written and never read back |
| stale `packages/ivpm.json` after the manifest moved to another deps-dir | its vars leak into the new workspace |


## 2. Model

The workspace records its settings (dep-set(s), variable values, deps-dir)
in its own deps-dir, and a bare `ivpm update` reuses them. What needs
`--force` stays exactly what needs it today (section 8.1): **switching the
dep-set**, and **discarding local work** in a package being refreshed.

- **Variables are like edits to `ivpm.yaml`.** A different value reaches the
  packages as a spec change, which is re-materialized quietly, with the
  refresh safety check guarding local work. So `-D` and `IVPM_VAR_*` never
  need `--force`, and the documented precedence is kept:
  **CLI > `IVPM_VAR_*` > recorded > default**.
- **A recorded value that came only from the manifest default follows the
  default.** When `ivpm.yaml` changes a default, the next update uses the new
  one and prints a note. A value set with `-D` or env stays.
- **`-U NAME`** drops a recorded value, so the variable follows env/default
  again. It is the one thing `-D` can't express.
- **Dep-set:** unchanged. A different `-d` needs `--force`. A changed
  `default-dep-set` keeps the recorded dep-set (as today) and now warns, with
  the command that switches.
- **`--force`:** unchanged (dep-set switch, discard local work, implies
  `--refresh-all`). It does not reset variables.
- **Deps-dir:** the existing workspace is found before the manifest is
  parsed, so a custom `deps-dir:` or a `--deps-dir` workspace reads its own
  record. This is the fix for the reported bug.

"Impact" therefore means only a change of dep-set *selection*. A variable
that changes what a dep-set contains (e.g. `uses: ${{flavor}}`, the issue's
case) is a spec change like any other: applied quietly, and packages that drop
out are listed by the existing orphan report.

## 3. Behavior

### 3.1 What is recorded

In `<deps-dir>/ivpm.json`, mirrored under `settings` in `package-lock.json`
(read back when `ivpm.json` is missing or unreadable):

- `dep-set` / `dep-sets`: as today.
- `vars`: every declared, non-derived variable's resolved value. Derived
  (environment-dependent) vars are still never recorded.
- `var-defaults` (new): each recorded variable's manifest default at the time
  of recording.
- `default-dep-set` (new): the manifest's default dep-set at the time of
  recording.
- `deps-dir-origin` (new): `cli` | `manifest`.

A file written by an older version has no `var-defaults`: its recorded values
keep beating the defaults (today's behavior) until the next update records
them.

### 3.2 Resolution (`workspace_settings.resolve`)

1. Start from the record. `-U NAME` removes `NAME` from it (a note if nothing
   was recorded; `-D` and `-U` on the same name is an error).
2. Parse with CLI > env > recorded > default.
3. Recorded variables no longer declared are dropped, with a note.
4. For each recorded variable not given by `-D` or `IVPM_VAR_*`: if its value
   equals its recorded default and the manifest default has changed since,
   drop it from the record and parse again. Note:
   `flavor: ivpm.yaml changed its default from 'none' to 'all'; using 'all'`.
   Known limit: `-D NAME=<default>` is indistinguishable from the default and
   follows it too.
5. Dep-set: `-d` differing from the record needs `--force` (unchanged). With
   no `-d`, the recorded set is used; if it was the recorded
   `default-dep-set` and the manifest's default changed, warn and keep the old
   default on record so the warning repeats until `ivpm update -d <new>
   --force`.
6. Summary note when a record was reused, listing the reused dep-set and the
   variables whose value differs from the default:

```
note: Using settings recorded in import/ivpm.json: dep-set default; flavor=all.
      Change a variable with -D NAME=VALUE (-U NAME to follow ivpm.yaml again);
      selecting a different dep-set requires -d <name> together with --force.
```

Cost: one extra parse of the root manifest (2.5-5 ms measured), only when a
default changed. Extra parses don't repeat the `Reading ivpm.yaml` note.

### 3.3 Deps-dir: pre-scan for the existing workspace

`find_ivpm_deps_dir` (`package_lock.py`) already finds the child dir that
holds a valid ivpm `package-lock.json`. It checks `ivpm_lock_version`, so a
Node project's own `package-lock.json` doesn't match. Today only bare
(no-`ivpm.yaml`) workspaces and status/sync use it. Factor out a non-fatal
`list_ivpm_deps_dirs(root) -> [path]` (children only, no self-match) and use
it in `_init`.

**Before parsing**, choose the dir to read settings from:

| Inputs | Read settings from |
|---|---|
| `--deps-dir X` | `X` |
| exactly one workspace found | that one |
| none found | nothing (fresh workspace) |
| several found | defer until after parsing |

**After parsing** (manifest says `M`, no `--deps-dir`):

| Workspaces found | Use | Message |
|---|---|---|
| none | `M` | none (fresh) |
| `M` among them | `M` | none. If the settings came from elsewhere, re-parse with `M`'s |
| one, `D` ≠ `M`, origin `cli` | `D` | note `Using deps-dir D recorded in D/ivpm.json (from --deps-dir; ivpm.yaml declares M)` |
| one, `D` ≠ `M`, origin `manifest` (ivpm.yaml moved it) | `D` | **warning** `ivpm.yaml now declares deps-dir M, but this workspace is in D; using D. To move: ivpm update --deps-dir M, then remove D` |
| several, none is `M` | — | **fatal**: list them, ask for `--deps-dir`. Can't happen in a hook-maintained single workspace |

An explicit `--deps-dir` always wins and needs no `--force`: it starts or
reuses a dir and destroys nothing. `--force` does not move a workspace.
After a move, both `D` and `M` exist, `M` matches the manifest, so bare
updates use `M` from then on.

This fixes the issue's bug at the source. In the usual one-workspace case the
settings are read from the right dir **before** the first parse, so no second
parse is needed. The re-parse is only a fallback for the several-workspaces
case.

Guard: if a re-parse moves the deps-dir again (`deps-dir: ${{flavor}}-deps`
where a recorded var changes it), stop with a fatal error asking for
`--deps-dir`. Don't loop.

Implemented as `workspace_settings.pre_scan` / `choose_deps_dir`, used by
`_init` and by `_resolve_deps_dir` (status, sync, destroy; there the
ambiguous case falls back to `M` instead of failing). The root-level readers
that ignore recorded vars (`show_plugins.py:90`, `show_bom._root_metadata`,
`cmd_snapshot.py:34`, `project_sync.py:41`) can move to the same helper
later.
### 3.4 `--from` replay

The replay is the same workspace, so recorded settings apply: a `-D` given to
the first `update --from` is kept by later bare updates. A first `--from` with
no workspace starts clean; `ivpm install` and clone preparers read manifests
directly and are unaffected.

### 3.5 `ivpm show workspace` (not started)

`ivpm show deps` (`show/dep_loader.py:250`) and `show bom` parse `ivpm.yaml`
with no recorded vars and pick the dep-set as `-d` > manifest default > first;
they never read `ivpm.json`, so in a workspace updated with `-d other` or
`-D` they show the wrong dep-set and default-valued vars (also true with the
default `packages` dir). Proposal: add `ivpm show workspace` (alias `ws`,
`-p`, `--json`) showing the deps-dir and its origin, the manifest, the
dep-set, each variable with its recorded value and manifest default, and a
"pending" list (defaults that changed, a changed `default-dep-set`); and make
`show deps`/`bom` default to the recorded dep-set and vars.

### 3.6 Not recorded (unchanged)

Git auth options, `--deps-source*`, `--no-cache`, `--verify`,
`--refresh-all`, `-j`, `--timing`, venv-creation options. Follow-up: check
whether `--py-prerls-packages` should be recorded in python handler state.

## 4. Tests

`test/unit/test_workspace_settings.py` (30 tests, all pass):
- **Issue regression:** `-D` survives a bare update with deps-dir `packages`,
  `import`, and `import` from an `include:`d file; `_init` (what `build`
  uses) sees it; lock mirror and fallback; `--from` replay keeps `-D`.
- **Variables:** `-D` change needs no `--force`; env beats recorded; a changed
  default is followed with a note; a `-D` value survives a default change; an
  unchanged default is silent; `-U` (and then following later defaults);
  `-U` of an unrecorded var; `-D`+`-U` same name; legacy record; undeclared
  recorded var; derived vars not recorded; summary note.
- **Dep-set:** changed `default-dep-set` warns (repeatedly) and keeps;
  explicit `-d` choice unaffected by default change; switch needs `--force`;
  `--force` keeps recorded vars.
- **Deps-dir:** `--deps-dir foo` reused by bare update (no `packages/`
  created); manifest moved deps-dir warns and keeps; explicit move; several
  workspaces fatal; stale `packages/` record doesn't leak; npm lock ignored;
  `status` resolution finds `foo`; deps-dir moved by a recorded var is fatal.

## 5. Docs

Done: `docs/source/variables.rst` (Persistence, precedence, `-U`),
`docs/source/reference.rst` (`update -D`, `-U`, `--deps-dir` recorded).
Release notes: `-U`; defaults followed when the value came from the default;
`default-dep-set` change warning; the deps-dir fix.

## 6. Plan / status

1. [x] Deps-dir pre-scan and record location (3.3): the bug fix
2. [x] Recorded defaults, follow-the-default, `-U` (3.1, 3.2)
3. [x] Lock mirror and fallback (3.1)
4. [x] `--from` replay (3.4)
5. [x] Tests, docs
6. [ ] `ivpm show workspace`, recorded settings in `show deps`/`bom` (3.5)
7. [ ] Follow-ups: other root readers (3.3), `--py-prerls-packages` (3.6),
       duplicate deprecation warnings when a default change causes a second
       parse (minor)

## 7. History

- Rev 2: origin-tagged vars, env below a recorded pin, `-U`.
- Rev 3: "bare update reuses, `--force` resets", with conflicts judged by
  impact on the workspace shape. Implemented, then dropped: it broke the
  documented `-Dbranch=main` switch and the `IVPM_VAR_*` CI pattern, and the
  survey below showed today's `--force` only guards dep-set switches and local
  work, never spec changes.
- Rev 4 (this): impact = dep-set selection only; variables adapt like
  manifest edits.

## 8. Reference

### 8.1 Where `update` requires `--force` today (survey, 2026-12-09)

1. **Dep-set switch**: `-d X` differing from the recorded dep-set(s)
   (`ProjectOps._init`, now `workspace_settings.resolve`). Pointed to by
   `ivpm build -d` (`project_ops.py:572`) and by `ivpm clone` into an
   existing workspace (`cmd_clone.py:182`), which has no `--force` itself.
2. **Refresh of a package holding local work** (`package_updater._refresh_pkg`,
   `RefreshDenied`): a package whose spec drifted (or every package under
   `--refresh-all`) is re-materialized; if its `removal_safety()` is BLOCKED
   (git: uncommitted edits, unpushed commits, local-only branch, stash; dir:
   modified) the update stops. `--force` discards the work.
3. `--force` also **implies `--refresh-all`** (`project_ops.py:299-302`), so
   every resident package is re-materialized.

Spec drift itself never needs `--force`: a branch/tag/url change in
`ivpm.yaml` is re-materialized quietly, guarded only by (2). Today `-D` and
`IVPM_VAR_*` behave the same way, since they act through the same specs.
