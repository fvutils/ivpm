# 2.45.0
- **Fixed: variables set with `-D` were lost in a workspace with a custom
  deps-dir.** When `ivpm.yaml` set `deps-dir:` to something other than
  `packages`, saved variables were looked up in `packages/ivpm.json` before
  the manifest was read, so they were never found. A bare `ivpm update`
  (including the one the githooks workspace-sync builtin runs) reset every
  `-D` variable to its default and then saved the default. `ivpm build`
  built against the defaults, and `--from` replays lost their `-D` values.
  IVPM now finds the existing workspace (by its ivpm `package-lock.json`)
  before reading the manifest, so a `deps-dir:` or `--deps-dir` workspace
  reads its own saved settings.
- **New: `ivpm update -U NAME`** drops a saved variable value, so the
  variable follows `IVPM_VAR_<NAME>` or the `ivpm.yaml` default again.
  Repeatable. Using `-D` and `-U` on the same name is an error.
- **Changed: a saved value that came only from a `vars:` default follows the
  default.** When `ivpm.yaml` changes a default, the next update uses the new
  one and prints a note. A value set with `-D` or `IVPM_VAR_*` stays until
  it is changed or dropped with `-U`. A workspace last updated by an older
  IVPM keeps its saved values until its next update records their defaults.
- Changing a variable never needs `--force`. The new value is applied like
  an edit to `ivpm.yaml`, and the usual refresh check protects packages
  with local work. Switching the dep-set still needs `--force`. If
  `default-dep-set` changes in `ivpm.yaml`, the workspace keeps its saved
  dep-set and warns, giving the command that switches.
- `ivpm update` prints a note when it reuses saved settings, listing the
  dep-set and the variables that differ from their defaults.
- A `--deps-dir` choice is saved. A later bare `ivpm update`, `status`,
  `sync` or `destroy` finds that workspace even when `ivpm.yaml` names
  another deps-dir.
- Saved settings are also copied under `settings` in `package-lock.json`,
  which is used when `ivpm.json` is missing or unreadable. `ivpm.json`
  gains `var-defaults`, `default-dep-set` and `deps-dir-origin`.

# 2.43.0
- **New: project hooks (`hooks:`).** A project's `ivpm.yaml` can now run
  Python code once `ivpm update` finishes, for example to generate the root
  project's `.egg-info`:
  ```yaml
  hooks:
    - name: egg-info
      event: post-update
      python: |
        from setuptools import setup
        setup(script_args=["egg_info", "-e", "src"])
  ```
  - A `python:` hook is Python source. It runs with the project venv's
    interpreter (`packages/python/bin/python -c <source>`), with no shell,
    from the project root, with the venv active in its environment. Common
    indentation is removed first.
  - `post-update` is the only event. It runs after `update` and `clone`, not
    after `sync`.
  - Only the root project's hooks run. Hooks in a dependency's `ivpm.yaml`
    are ignored, as are hooks in a manifest fetched with `--from`, and
    `ivpm install` runs none.
  - Hooks run in the order written; `include:`d files' hooks come after the
    including file's. The first failure fails the update, naming the hook
    and quoting its output. `name:` is optional and must be unique.
  - A project with a `python:` hook gets a venv even when it has no Python
    dependencies. With Python installation turned off and no venv left
    from an earlier run, the update fails instead of using the system
    Python.
  - `--no-hooks` on `update` and `clone` skips them.
  - New built-in handler `hooks`, in the `FINALIZE` phase.
  - Older ivpm releases reject `hooks:` as an unknown key, including in a
    dependency's `ivpm.yaml`.
- **Changed: IVPM now requires Python 3.10 or later** (`requires-python =
  ">=3.10"`). Python 3.9 reached end-of-life in October 2025, and GitHub's
  `ubuntu-latest` runner (Ubuntu 26.04) no longer provides it, so the 3.9 CI
  row could not run. pip on a 3.9 interpreter keeps installing 2.42.0, the last
  release that supports it. CI now tests 3.10 through 3.14.

# 2.42.0
- **Changed: a git dependency's submodules are initialized only when asked
  for (`submodules:`), and their failures are no longer silent.** Before this release, every git dependency
  with a `.gitmodules` had `git submodule update --init --recursive` run
  after its clone, at full depth. The result was ignored, so a failed
  submodule left a partial tree that loaded as if complete. On a cache miss
  that tree was also sealed into the shared cache and served to every later
  workspace.
  - `submodules: true` initializes all submodules recursively, and
    `submodules: false` initializes none. The long form takes:
    - `recursive`
    - `paths`: a list of top-level submodule paths
    - `depth`: an integer, or `"recommended"` to honor `shallow` in
      `.gitmodules`
    - `jobs`
    - `required`: `false` turns a failure into a warning

    A `paths` entry that isn't a submodule is an error, and so is an unknown
    key.
  - **Depth.** `cache: true` dependencies fetch submodules at depth 1 by
    default, like the superproject; editable clones fetch full history. If a
    server won't serve a pinned commit shallowly, that submodule alone is
    fetched again with full history.
  - **Failures.** A failure is an error that names the submodule, its URL and
    git's output, with a hint when the submodule's host differs from the
    superproject's. Every requested submodule is checked against its pinned
    commit afterwards, so a partial failure that git reports as success is
    caught too. A tree whose submodules failed is never stored in the cache.
  - **Breaking: no key means no submodules**, as with `git clone`. A
    dependency that relied on implicit initialization needs
    `submodules: true`; IVPM prints a note naming each package whose
    submodules it skipped. For all of a manifest's own git dependencies, use
    `package: dep-defaults: git: submodules: true`. A v1/v2 lock is still
    reproduced with every submodule (see below).
  - **Cache key.** The submodule selection is part of the cache key
    (`<sha>_sm_<id>`), so trees with different submodule content never share
    an entry. A dependency that requests none keeps the bare commit key, and
    also accepts an entry an earlier release stored there.
  - **Lock file version 3.** Git entries record `depth` and `submodules`:
    the spec, plus every submodule's path, URL, pinned commit and state.
    `ivpm update --lock-file` reproduces and verifies them. A v1/v2 lock is
    reproduced the way the release that wrote it behaved. Older releases
    reject a v3 lock, so everyone sharing a workspace's lock needs this
    release before it is rewritten.
  - **Editable packages that are already loaded.** `ivpm update` initializes
    any requested submodules that are missing, without re-cloning. A
    submodule you've checked out elsewhere is never moved, and one that is no
    longer requested is never deinitialized.
  - **`ivpm sync`.** Sync fetches with ivpm's credentials. It updates a
    submodule whose pinned commit the merge changed, but only if that
    submodule was clean at its old commit. One holding local work is left in
    place and reported as `submodule-conflict`. Missing submodules are
    initialized, and `--dry-run` reports `dry:submodules`.
  - **`ivpm status`** shows a per-package submodule summary; `-v` lists each
    submodule.
  - **Removing a package** is refused when its submodules hold uncommitted
    changes, commits no remote has, or stashes.
  - **Patches** that modify files inside a submodule are rejected.
  - **The root project.** `package: submodules:` says what the root
    repository needs; `ivpm update` initializes the missing ones before
    resolving dependencies. `ivpm clone` takes `--recurse-submodules`,
    `--submodule-depth N` and `--no-recurse-submodules`.
  - **Credentials and URLs.**
    - The injected `gh` credential helper is now scoped to the URL's host
      (`credential.https://<host>[:<port>].helper`). Before, it reset your own
      credential helpers for every host, including other hosts a submodule
      lives on. A submodule on another `gh`-authenticated host gets its own
      scoped helper.
    - `git-url-map` rules apply to absolute submodule URLs.
    - When the superproject is fetched over SSH, https submodule URLs on the
      same host follow it.

- **New: template-driven `ivpm init`.** `ivpm init -t <template>` creates a
  project from a [copier](https://copier.readthedocs.io) template, chosen by
  name, local path or git URL. `ivpm init --list` lists the available
  templates. Questions are answered interactively, with `-D KEY=VALUE`, or by
  `--defaults`, which is implied without a terminal. A question with no
  default and no answer is an error that names it, so the command never
  hangs. `--pretend`, `--ref`, `--trust`, `--skip-tasks` and `-p DIR` are also
  new.
  - copier is the optional extra `ivpm[init]`. A bare install keeps working
    for the built-in `default` template, and other templates report how to
    install copier.
  - Template packs register through the new `ivpm.init_templates` entry-point
    group. The target returns template directories, collections, or
    `ivpm.init_template.InitTemplate` descriptors.
  - Without Python: `IVPM_INIT_TEMPLATE_PATH` (template dirs, collections,
    and YAML index files for git-hosted templates), and the config-file keys
    `init-templates:`, `default-init-template:` and `init-defaults:`.
    `IVPM_INIT_TEMPLATE` picks the template used when `-t` is not given.
  - `SiteConfig` gains `get_init_templates()`, `get_init_defaults()` and
    `get_default_init_template()`.
  - The first template found with a name wins: the env var, then the user
    config, the site config, the `SiteConfig`, entry points, and the
    built-in templates. Templates hidden by a winner are listed rather than
    lost.
  - Tasks and other copier "unsafe" features run only for built-in,
    entry-point and `SiteConfig` templates, and for config entries marked
    `trust: true`. `--trust` allows them for one run.
  - `ivpm show init-templates [name]` lists templates by category, with
    origin, what each shadows, questions, and discovery warnings. Bare
    `ivpm show` gains an "Init Templates" section.
  - Unchanged: `ivpm init NAME [-v VER] [-f]` writes the same `ivpm.yaml`
    into the current directory, with or without copier, and never prompts.
    `NAME` is now optional and defaults to the directory's name.

- **Fix: npm scoped names (`@scope/name`) are accepted as dependency names.**
  Since 2.33.0, every dependency name had to match `[A-Za-z0-9._+-]+`, so
  `- name: "@marp-team/marp-cli"` with `src: npm` failed with "Invalid package
  name". Names are no longer limited to a character set. Only names that
  would escape the package's own directory (absolute paths, and empty, `.` or
  `..` components) and names IVPM reserves for its cache bookkeeping
  (`protect_p…`, `@protect.…`, `.staging.`, `.gc.`, `_alt_…`, `.meta.json`,
  `policy.json`) are rejected.
  - A non-npm dependency with a `/` in its name lands in a nested directory,
    `packages/@scope/name`. In the shared cache it is stored under an escaped
    `<stem>_k<hex>` key, so it still owns one directory. Names older releases
    accepted keep their existing cache directories.
  - Failed npm installs now name the scoped dependency that npm reported,
    where before the leading `@` stopped the name from being matched.

# 2.41.0
- **New: clone preparers, a pre-clone hook for `ivpm clone`.** Extensions
  register through the new `ivpm.clone_preparers` entry-point group. Once the
  target directory is known, and before the clone writes anything, every
  installed preparer runs `check()`, which may refuse the clone or warn. If none
  refuses, each runs `prepare()`, which may create the workspace directory and
  set its group, mode or default ACL, so the clone and the post-clone update
  inherit them. IVPM ships none, so a stock install behaves as before.
  - IVPM enforces the generic rules: no prepare runs if any check refused; a
    prepared directory must reach the provider empty; and directories a
    preparer created are removed again, if still empty, when the clone fails.
  - Preparers fail closed. One that raises refuses the clone, and one that is
    installed but fails to import stops `ivpm clone`.
  - A preparer can read the source's `ivpm.yaml` at the requested
    branch, tag or revision before cloning: `req.load_root_package()`,
    `req.selected_dep_sets()`, and `req.config()` for its own `with:` block as
    the post-clone update will see it. `include:` files are followed.
  - `ivpm show clone-preparers` lists what is installed, its order and its
    stages, and `ivpm clone --help` names them. Bare `ivpm show` gains "Package
    Preparers" and "Clone Preparers" sections.
  - See "Contributing a Clone Preparer" in the extending-IVPM docs.
- **New: clone providers can serve single files before cloning.**
  `CloneProvider.read_source_file()` and `end_source_reads()` are optional. The
  git provider implements them with a shallow, blob-less fetch into a scratch
  repository, so only the files read are downloaded. Each git command has a
  timeout, set by `IVPM_CLONE_READ_TIMEOUT` (seconds, default 120).
- **Change: clone-preparer names are valid `with:` keys** in `ivpm.yaml`,
  alongside handler and package-preparer names.
- **Change: cache names contain only `[A-Za-z0-9._-]`.** `@`, `%`, `+` and
  `~` broke tools that handle cached paths: Perl interpolates `@`, Perforce
  rejects `@` and `%`, make treats `%` as a pattern, and Verilog `+incdir+`
  splits paths on `+`.
  - Protection partitions are `protect_p<digest>` (was `@protect.<digest>`).
  - A version key that is not already safe is stored as
    `<stem>_k<digest>` (was `%`-escaped). Commit hashes and the
    `<tag>_<digest>` / `<etag>_<digest>` keys of release and HTTP dependencies
    are unchanged, so those entries stay shared with older releases.
  - Patched variants are `<base>_patch_<id>` (was `<base>+patch.<id>`), and
    divergent copies `<version>_alt_<id>` (was `<version>~alt~<id>`).
  - Older releases sharing the cache cannot compute any of the new names, so
    neither side is ever served the other's entry; protected, escaped and
    patched entries are fetched once more and kept separately until every
    client upgrades. The old names are still recognised when listing,
    verifying or cleaning a cache, never created, and age out through
    `ivpm cache clean`.
  - Fetches are built in a private directory beside the partition rather than
    inside it, and still carry the policy's group as they are written.
  - `test/stress/cache_interop.py <tags>` runs older releases' cache code
    against a cache shared with this one and checks no wrong entry is served.
- **Fix: a version key that spelled a cache-internal name was deleted.** A tag
  containing `.staging.` or `.gc.` was removed by the stale-staging sweep a
  day after it was cached, even while workspaces used it, and one ending in
  `.meta.json` was removed by `ivpm cache verify --repair`. Such keys are now
  stored under an escaped name.
- **Fix: lookup verification and repair now find protected entries.** Both
  rebuilt the entry path without the protection partition: lookup skipped its
  identity check for a protected entry (or blamed an unprotected copy's faults
  on it), and `--repair` evicted nothing, or the unprotected entry of the same
  version. Repair now evicts by path.
- **Change: the entry manifest records the raw version** (`raw_version`), and
  lookup compares it, so two versions sharing an escaped name can never be
  served for each other. A manifest-less directory under a name only 2.41+
  creates is rejected.

# 2.40.2
- **Fix: Python 3.9 development bootstrap.** ivpm's own `ivpm.yaml` took
  fusesoc from upstream git, whose 2.4.7 requires Python >= 3.10. It now comes
  from PyPI, so pip installs the newest fusesoc for each interpreter.
- **Fix: a unit test that could not run on Python 3.9.** It created an
  `asyncio.Semaphore` outside a running event loop.
- 2.40.0 and 2.40.1 were tagged but never published to PyPI, because these
  Python 3.9 failures blocked the release. 2.40.2 is the first release that
  includes the 2.40.0 changes below.

# 2.40.0
- **Fix: a protection policy removed execute permission from every cached
  file.** Under a preparer's `ProtectionPolicy`, every file got exactly
  `file_mode`, so tool wrappers, hooks and `bin/` scripts in a cached package
  stopped working. `file_mode` is now the mode for non-executable files.
  Execute carries over `chmod X`-style: if the source file has any execute bit,
  execute is added for each class `file_mode` grants read to. With
  `file_mode=0o660`, a script is published `0o550` and a data file `0o440`.
  setuid, setgid and sticky are never carried over, and a `file_mode` that
  contains them is rejected. The same rule applies when a nested-scope package
  is copied out of the cache into a writable tree.
- **Change: an unusable cache now fails the update instead of falling back.**
  When the cache side couldn't be written (read-only mount, a package
  directory owned by someone else, a full disk), IVPM used to fetch into the
  deps-dir and copy the whole tree into the cache. Now it fails with
  `cannot fetch <pkg> into the cache at <dir>`. Fix the cache, or turn caching
  off for the dependency (`cache: false`) or the run (`IVPM_CACHE=`). A
  publish whose source is not on the cache filesystem is also refused rather
  than copied.
- **Change: cached patched packages are patched in the cache.** On a miss,
  the pristine source is fetched straight into cache-side staging, patched
  there, and published as the `<base>+patch.<id>` entry. IVPM no longer keeps
  a separate pristine base entry and copies it for each patch set. Two
  different patch sets of the same base now each fetch the source once.
- **Fix: a reused cache link kept its old protection partition.** If the policy
  a package resolves to changes (the user's group, the project's group list, or
  unprotected to protected), `ivpm update` used to keep linking the workspace to
  the old partition. Now, when the package's policy has changed, the link is
  refreshed into the matching partition ("refreshing <pkg>: protection policy
  changed (...)"). The old partition's entry is left alone. This runs only
  when every installed preparer was consulted for the reused package, so the
  preparer that sets the policy needs `always = True`. Only symlinks made by
  the cache are moved; real trees in the deps-dir are never touched.
- **Fix: losing a cache publish race on NFS failed the whole update.** When two
  runs fetched the same missing version at once, the loser's publish was
  refused. It then checked for the winner's entry, but its host could still
  have "doesn't exist" cached from the lookup moments earlier (for up to the
  mount's `acdirmax`, 60 s by default), and the run failed with
  `CacheStoreError: ... Directory not empty`.
  - The loser now keeps its own copy and waits for the winner's entry to become
    visible. The package's progress line shows the wait, and plain logs get a
    note every 10 s.
  - The wait is `acdirmax` (or `actimeo`) plus 10 s for the cache's NFS
    mount. It is 5 s for `lookupcache=positive|none`, `noac` or local
    filesystems, and 60 s when the mount is unknown. Override it with
    `IVPM_CACHE_ADOPT_WAIT` or `cache-adopt-wait:` in the config file.
  - If the entry still isn't visible, or this user can't read it, the run
    publishes its own copy as `<version>~alt~<id>` and links to it, with a
    warning. Inside the copy, `.ivpm-cache-divergence.json` records the host,
    the budget and every check made. Later runs use the shared entry.
  - `ivpm cache verify` lists these copies (`divergent-copy`, informational),
    and `ivpm cache info -v` shows them. `ivpm cache clean` ages them out like
    other entries; `--divergent` removes all of them.
- **New: a multi-host stress test for the shared cache.**
  `test/stress/cache_stress.py` runs IVPM's cache code on 2 to N hosts at once
  and checks nine invariants. It covers publish races, NFS time-to-visible for
  each refresh method, end-to-end updates, eviction churn and hit-path load.
  See `docs/cache-stress-test.md`.
- **Fix: `--py-pip` left PyPI packages out of the venv when IVPM's own
  interpreter already had them.** pip ran with IVPM's `sys.path` (and the
  launcher's `PYTHONPATH=<ivpm>/lib`) in its environment. It reported
  anything installed in the host Python, in `~/.local` or in IVPM's bundled
  `lib/` as "Requirement already satisfied" and skipped it. The update then
  succeeded, but the venv's Python couldn't import those packages. Every
  pip/uv install into the venv, including the initial venv setup, now runs
  without `PYTHONPATH`/`PYTHONHOME`, with `PYTHONNOUSERSITE=1` and with the
  venv's `bin/` first on `PATH`. pip is run directly instead of through
  `ivpm.pywrap`.
- **After installing, the venv is checked for every package the generated
  `python_pkgs_*.txt` files name.** A missing package is now a fatal error that
  names the package, where before the update succeeded silently.
  Requirements with environment markers aren't checked.
- **Fix: a failed Python install made the next `ivpm update` skip installing.**
  IVPM decided packages were installed because `python_pkgs_1.txt` existed,
  but that file is written before the installer runs. A completion marker is
  now written into the venv only after every install phase succeeds and is
  verified. It records a digest of the requirements, so the install is skipped
  only when they are unchanged; changed requirements are installed without
  needing `--py-force-install`. The marker is removed before installing, so a
  failed or interrupted install is retried on the next run. The first update
  after upgrading reinstalls once, because no marker exists yet.
- **Unexpected exceptions are reported as internal errors, not tracebacks.**
  An exception other than IVPM's own error types, from a handler callback or
  anywhere else, now prints one line: the handler, what it was doing (and the
  package, for a leaf callback), the exception, and the file the stack trace
  was written to. `ivpm` exits with status 70, not 1, so scripts can tell an
  internal error from a user error. An unexpected exception in a *leaf*
  callback now ends the run. Before, it was logged on the debug channel only
  and the run continued.
- **`url: null` (or `path: null`) on a `pyproject.toml` or `package.json`
  entry is now a located error.** It used to become the string `"None"` and
  fail later as "file not found".

# 2.39.0
- **Claude Code plugins are discovered.** A dependency (or the project) with
  `.claude-plugin/plugin.json` -- at its root or under `plugins/*/` -- is now a
  plugin, where before it was silently skipped. Its skills are unbundled into
  `.agents/skills/` and `.cursor/skills/`, including extra skill paths named in
  the manifest, and Claude Code receives the whole plugin in
  `.claude/skills/<name>/`. Commands, subagents and other Claude-only parts go
  to Claude Code only and are listed by `ivpm show plugins`.
- **New `with.agents.executables`.** Hooks, LSP servers, monitors and `bin/`
  run code, so a dependency's are now left out of the plugin installed for
  Claude Code unless `executables: true`. The project's own plugins keep
  them by default. `bin/` is also linked when `mcp: true`. **Behavior change:**
  a dependency plugin's `bin/` is no longer linked into `.claude/skills/<name>/`
  by default.
- **Fix: a plugin's own `.mcp.json` reached Claude Code even with `mcp: false`.**
  Only `mcp.json` was held back; `.mcp.json` was linked through with every
  other file. Both are now gated by `mcp`, and MCP declared inline in the
  manifest is removed from the installed copy.
- **New `src: marketplace`: install plugins by name from a plugin
  marketplace.** `url` names the marketplace (GitHub `owner/repo`, git URL,
  local directory or `marketplace.json`, or an https catalog URL) and
  `plugins:` the plugins to take (names or globs). Plugins stored in the
  marketplace are used from it; plugins with `github`, `url`, `git-subdir` or
  `archive` sources become dependencies of their own, fetched through the cache
  and pinned in the lock. `npm` sources are not supported yet; `command`
  sources are refused.
- **`ivpm show plugins --from <marketplace>`** lists what a marketplace offers,
  fetching only its catalog.
- **Lock entries record each dependency's `agents:` config**, so
  `ivpm update --lock-file` reproduces which skills and plugins a dependency
  supplies instead of falling back to auto-discovery.
- `ivpm show plugins` reports each plugin's format, its Claude-only components,
  and what installation left out and why (`--json`: `format`, `components`,
  `omitted`). `--check` accepts a Claude Code plugin, and `--mcp` lists servers
  declared in `.mcp.json` or the Claude manifest.
- Correct isseus with build dependencies in editable Python installations


# 2.37.0
- **New `ivpm skills` command: install agent skills from Python packages, a la
  carte, in any directory.** No `ivpm.yaml` needed. `uvx ivpm skills install
  --with pssparser --all` has uv build a throwaway environment and copies its
  skills into `.agents/skills/`, `.claude/skills/` and `.cursor/skills/`;
  `list`, `status`, `uninstall` and `sync` complete the set. Selections are
  recorded without paths in `.agents/ivpm-skills.json`, so committing that file
  lets a teammate re-create the install with `ivpm skills sync`. Skills are
  linked from an existing environment (`--python`, the IVPM project venv,
  `$VIRTUAL_ENV`, `./.venv`) and copied when they live in uv's cache, where a
  link would dangle after `uv cache prune`. `ivpm update` and `ivpm skills`
  never remove or replace each other's entries.
- **Skills are named after their SKILL.md frontmatter `name`, by every
  route.** The Agent Skills specification requires a skill's directory to match
  its name. Dependency-tree skills used to be linked as `<package>-<dir>` and
  entry-point skills as the entry-point name, so the same skill had different
  names depending on whether its package came from git or PyPI, and a single
  entry point returning several skills produced `name`, `name-2`, `name-3`.
  **This renames installed skills** on the next `ivpm update`; the old links
  are removed automatically. Only two different skills with the same name fall
  back to `<owner>-<name>`, with a warning.
- **Skill names and descriptions are checked against the specification**
  (lowercase `a-z`, `0-9`, single inner hyphens, 1-64 characters; description
  at most 1024 characters). Violations warn; the skill is still linked.
- **`with.agents.export`**: a package lists the skills it offers the projects
  that depend on it, separately from the `with.agents.skills` it uses as a
  project, so a contributors-only skill stays in its repository.
- **`with.agents.entrypoints`**: `true` (default), `false`, or a list of
  selectors choosing which venv skills `ivpm update` links.
- **`<venv>/share/agent-skills/<name>/` is discovered** alongside
  `agent.skills` entry points -- the layout pixi-skills and conda skill
  packages use.
- **Copy mode copies the whole skill directory** (minus `__pycache__/`,
  `*.pyc`, `.git`), not just `SKILL.md`, `scripts/`, `references/` and
  `assets/`.
- **Entry-point discovery is more robust**: each entry point is loaded with its
  output captured, and a bad return value, an exception or a `sys.exit()`
  affects only that entry point, reported with its distribution.
- **`import ivpm` is now import-light.** Its public names (`PkgInfoRgy`,
  `Package`, `ProjectUpdateInfo`, ...) are loaded on first use (PEP 562), so
  IVPM's own `agent.skills` entry point no longer pulls in PyYAML and the
  package model, and IVPM's skill is found even in an environment without its
  dependencies. `from ivpm import X` works as before.
- New docs pages: *Installing Skills: `ivpm skills`* and *Shipping Agent
  Skills in Python Packages* (the `agent.skills` contract).
- **`ivpm clone -d` selects several dep-sets**, repeated or comma-separated
  (`-d default,gui-tools`), exactly like `update -d` and `install -d`. It used
  to keep only the last `-d`, and `-d a,b` failed as an unknown dep-set.
- **`ivpm clone` refuses a directory that already holds an IVPM install** (a
  deps-dir with `package-lock.json` or `ivpm.json`), including with `--here`.
  The recorded dep-sets would conflict with clone's `-d`, and clone has no
  `--force`. Reusing a plain git checkout, or cloning into a non-empty
  directory in place, still works. Use `ivpm update` in an existing workspace.
- **`ivpm build` builds every installed dep-set.** After `update -d a -d b` it
  used to build only `a`. It now works only from the dep-set(s) recorded by
  `ivpm update`, and fails if none are recorded instead of falling back to
  the manifest default. **`build -d` is deprecated**: accepted with a warning
  when it names the installed dep-sets, an error otherwise.

# 2.34.0
- **The `gh` auth method now actually authenticates.** `gh` used to mean only
  "clone the https URL as-is and hope a credential helper is configured", and
  IVPM never checked that one was. `gh`'s token store and git's credential
  store share nothing, so `gh auth status` succeeding says nothing about
  whether `git clone` can authenticate -- on a host with no helper wired up,
  the `gh` vote won and the clone then failed with a bare 403. When the `gh`
  method wins, IVPM now passes git `-c credential.helper= -c
  'credential.helper=!<gh> auth git-credential'`, on **every** network
  operation for that URL: `clone`, `ls-remote`, `fetch`, and `submodule
  update` (`-c` propagates into the submodule operations git spawns). `gh` is
  named by absolute path because the helper runs via `/bin/sh`. Nothing is
  injected when `gh` is absent or not authenticated for the host, for
  non-http(s) URLs, or when the `https`/`anonymous` method was chosen -- that
  method means "exactly as my git config would do it". An already-working
  helper is replaced by an equivalent one, so a working setup keeps working.
- **The auth order is now a retry chain, not just a selection.** `ssh` sitting
  second in the default `gh, ssh` looked like a fallback and never behaved as
  one: the first applicable method won and a failure was fatal. An
  **auth-shaped** failure now removes the partial checkout and retries over the
  next method (an SSH key may be authorized where a token is not). Every
  attempt is named in the final error, so a fallback never hides the first
  failure. Everything else -- repository not found, unknown ref, DNS -- still
  fails immediately, because retrying another transport would only bury the
  real error.
- **SAML SSO, "invalid username or token", and under-scoped tokens are now
  classified.** GitHub's SSO 403 matched none of the old needles, so the user
  got *no* hint at all for the one failure whose remedy is a single URL. The
  SSO hint now extracts and echoes the organization's `authorization_request`
  URL from the remote's own message. `Invalid username or token` is classified
  separately from SSO: the two look nearly identical and have opposite fixes
  (one means "your credential is fine, authorize it", the other "no credential
  ever reached git"). `classify_git_failure()` and
  `should_retry_other_transport()` are the new shared classifiers.
- **A failed git fetch now says *why*, having actually checked.** A new probe
  layer (`ivpm.git_probe`) runs read-only checks on an auth failure and appends
  a one-line verdict plus concrete remedies: is `gh` installed and
  authenticated, which identity is active, which credential helper git
  *actually* resolves for this URL, whether `~/.netrc` shadows it, which
  `GH_TOKEN`-family variables are set, and -- for GitHub -- whether `gh api
  repos/<owner>/<repo>` has access. That last check is decisive: it separates
  "not authorized for the organization" from "the token is fine but git was
  never given a way to present it". The probe reports presence and provenance
  only: it never reads `gh`'s config store, `~/.netrc` contents, or
  `~/.git-credentials`, never passes `--show-token`, and never emits a
  credential value. Disable it with `--no-probe` or `IVPM_GIT_NO_PROBE=1`.
  `ivpm.git_diagnose` remains strictly offline.
- **New command: `ivpm diagnose git <url-or-package-name>`.** Answers "how
  would IVPM fetch this, and why does it fail?" without having to trigger a
  failing update, and gives support one command's output to ask for. Prints the
  transport/credential decision -- including the auth order *and which config
  layer supplied it* -- then the probe's checks, verdict, and remedies.
  `--ls-remote` tests each candidate transport for reachability; `--json`
  emits it all for machine consumption; `--no-probe` prints the decision only.
- **`--log-level DEBUG` now explains every transport choice.** The selection
  inputs used to discard their provenance, so "why https?" could not be
  answered from any log. A per-package decision trace now reports the declared
  URL, the matched `git-url-map` rule, the ssh override and where it came from,
  the auth order with its exact source (`env:IVPM_GIT_AUTH_ORDER`,
  `host-rule:<glob> (user-config:<path>)`, `site-config-default:<ClassName>`,
  …), each method with why it was accepted or rejected, whether `gh` was
  actually probed or served from the per-host cache, the effective URL, and the
  credential source. An unrecognized method (a typo'd `gh, shh`) is now
  reported rather than silently ignored. The overlapping credential checks in
  `GitCloneProvider._log_auth_debug` were retired in favor of the shared probe,
  which also fixes a diagnostic that queried `git config --get-all
  credential.helper` -- blind to the host-scoped key `gh auth setup-git`
  writes, so it told a correctly-configured user to re-run a command they had
  already run.
- **`_ls_remote` no longer swallows its errors.** It kept only the *first*
  attempt's stderr (describing a ref spelling the caller never asked for) and
  discarded exceptions entirely, so an auth failure during commit resolution
  surfaced as a bare "Failed to resolve commit". The last failing attempt's
  stderr is retained, exceptions are recorded, and the failure is diagnosed and
  probed through the same path as a failed clone. This matters most for
  cache-enabled packages, which resolve their commit via `ls-remote` *before*
  any clone.
- **A manifest that declares no dep-sets is a valid, empty manifest.** An
  `ivpm.yaml` that exists only to carry `with:` clauses declares no dep-sets,
  so every dep-set name is absent from it -- and all three places that select
  one reported the requested name as "not present": the `src: ivpm.yaml`
  importer, the dependency-recursion step that folds a resolved package's own
  deps, and the top-level selection. That diagnostic is only actionable when
  the manifest offers *some other* name; against an empty manifest it named a
  problem the user could not fix, for a manifest whose contribution is simply
  nothing -- and the name is often inherited rather than typed. All three now
  resolve to an empty dep-set: importing such a manifest is a null import,
  depending on such a package contributes no further deps, and running against
  one installs nothing. A name missing from a manifest that *does* declare
  dep-sets is still an error, with the same "available dep-set(s)" /
  "did you mean" diagnostics as before.
- **A `HandlerFatalError` from a root callback no longer surfaces as a
  traceback.** `HandlerFatalError` is how a handler reports an *expected*
  failure, and the leaf path has always converted it into a proper diagnostic.
  The root path (`on_root_pre_load`, `on_root_post_load`, `build`) did not, so
  a handler that rendered a clean, actionable message got a Python traceback
  dumped on top of it -- reading as an ivpm crash and burying the diagnostic.
  Root dispatch now routes it through the reporter the way the leaf path does,
  and `main()` backstops any path that misses. The message is printed exactly
  once: an error raised inside a `task_context()` has already been rendered, so
  it is marked `reported` and not echoed; one raised outside a task (a
  pre-flight tool check, say) is printed, since nothing else would have said
  anything. Exit status is 1 either way, and `--log-level DEBUG` still shows
  the originating stack. No in-tree handler raises from a root callback today,
  so this closes a hole in the public handler API for out-of-tree handlers
  rather than changing existing behaviour.
- **Restore Python 3.9 compatibility, and declare the supported range.**
  2.33.0 used two 3.10-only stdlib APIs -- `glob.glob(..., root_dir=)` and
  `importlib.metadata.entry_points(group=)` -- with no `requires-python`, so pip
  installed it happily under 3.9 and it then failed at runtime, inside the
  consuming build. Both now go through `ivpm._compat`, `requires-python =
  ">=3.9"` is declared, and CI runs the test suite on 3.9 through 3.14 so the
  floor is tested rather than asserted. **A release is now gated on every
  supported version passing** -- `publish-pypi` waits on the matrix on both
  forges. GitHub tag builds also stop stamping a `.<run-id>` dev suffix onto
  the release version, matching the Forgejo pipeline.

# 2.31.0
- Update 'modules' source to support full-path specification (modulefile)

# 2.30.0
- Correct an issue with cached git repos pinned to a specific commit

# 2.29.0
- Add support for platform matrix variables

# 2.28.0
- **`type: node` gains `subdir`, and a source dependency now rebuilds itself.**
  Two changes that together make a repository whose npm package sits in a
  subdirectory usable as a source dependency:
  ```yaml
  - name: pssparser
    url: https://github.com/psstools/pssparser.git
    type: { node: { subdir: ts } }
  ```
  - `subdir` names the directory *within* the fetched package holding the
    `package.json` npm should install; it defaults to the package root, which
    is the previous behaviour. Both the generated `file:` spec and the
    dependency *key* (read from that manifest) come from it, so they cannot
    disagree. Relative paths only — `..` and absolute paths are rejected when
    the manifest is read, since either resolves somewhere the manifest never
    named.
  - A `type: node` declaration naming a directory with no installable
    `package.json` is now a **fatal error at the dependency entry**, not a
    warning. npm installs a `file:` dependency pointing at a manifest-less
    directory without complaint — it reports `added 1 package` — so the update
    used to exit 0 having left a symlink that resolves to nothing.
  - The hash-based `npm install` skip is suspended when any linked source
    package is present. npm re-runs a `file:` dependency's `prepare` script on
    every install, which is how a source dependency's build output stays
    current with its sources; the hash covers only the generated manifest,
    which does not change when a linked package's *sources* do. Registry-only
    environments — the case the skip exists for — still skip. See
    `docs/source/node_packages.rst`.
  - The node handler now declares `run_after: ["python"]`. Both handlers sit in
    the `install` phase, where ties break alphabetically, so `node` ran first
    and a `prepare` script that uses a tool from the venv failed against an
    environment that did not exist yet. A TypeScript package generated by a
    Python tool is an ordinary shape; the converse dependency is not supported,
    so the constraint runs one way.
- **`deps-mode: nested` + Python source packages.** The requirement line for a
  local source package was built as `<root deps-dir>/<name>`, which assumes
  every package sits directly in the root deps-dir. Nesting makes that false —
  the package lives in its parent's deps-dir — while the venv stays root-scoped,
  so the two genuinely differ. The installer was handed a path that does not
  exist and reported `Distribution not found`, which reads as a missing package
  rather than a mislocated one. It now uses the location the source provider
  actually fetched into.
- **`InstallerResult.spawn_failed`.** An installer that could not be *started*
  is now distinguished from one that ran and exited 127. npm exits 127 when a
  lifecycle script hits a missing command, so `npm install` failing on
  `tsc: not found` was reported as "'npm' not found — please install Node.js
  and npm", sending the user to fix a tool that had just run their build, and
  discarding npm's output naming the real problem.
- **Platform variables and `match`.** IVPM now pre-declares nine `ivpm_*`
  variables describing the running system (`ivpm_os`, `ivpm_arch`,
  `ivpm_platform`, `ivpm_libc`, `ivpm_libc_version`/`_major`/`_minor`,
  `ivpm_distro`, `ivpm_distro_version`), and `vars:` entries can select a value
  from them with `match`:
  ```yaml
  vars:
    p:   { match: { on: "${{ivpm_os}}",   cases: { linux: linux, macos: mac, windows: win } } }
    ext: { match: { on: "${{ivpm_os}}",   cases: { windows: zip }, default: tar.xz } }
  ```
  A platform-dependent `url:` is now one dependency entry rather than a dep-set
  per platform. Builtins are ordinary variables, so `-D ivpm_os=linux` and
  `IVPM_VAR_IVPM_OS` override the probe and let you resolve another platform's
  artifact. The `ivpm_` prefix is reserved; declaring one in `vars:` is an
  error. Matching is exact string equality only — there are no comparison
  operators, deliberately. See `docs/source/variables.rst`.
  - Platform builtins and `match` results are **derived** and are never written
    to `<deps-dir>/ivpm.json`. Persisted values outrank defaults, so a stored
    derived value would beat the `match` on a different machine — resolve on
    Linux, open the tree on a Mac, and you would silently get the Linux
    artifact.
  - `${{ivpm_platform}}` is derived from the *resolved* `ivpm_os`/`ivpm_arch`,
    so `-D ivpm_os=macos` updates it too. It was previously a snapshot of the
    probe, which made it disagree with the very variables it is a spelling of.
  - An `http`-family lock entry whose URL used a platform variable now records
    `resolved_on: "<os>-<arch>"` — the platform it resolved *for*, so a
    cross-resolved (`-D ivpm_os=macos`) entry is tagged `macos-arm64` and not
    with the machine that produced it. On a different platform the entry is
    re-resolved from the manifest instead of handing you another platform's
    tarball with a valid ETag. Entries without the field are honoured
    unchanged.
  - The cache key for such a dependency includes a digest of the resolved URL.
    Dependencies that use no platform variable key exactly as before, so
    existing cache entries stay valid.
- **Fixed: the `gh-rls` cache key omitted the asset-selection inputs.** It was
  `<release-tag>_<platform>_<arch>`, but asset selection also uses glibc (for
  `manylinux` assets) and the distro and version (for distro-tagged ones). Two
  Linux x86_64 machines with different glibc selected *different* assets and
  stored them under the identical key; with a shared cache (NFS, a CI cache
  volume) the first writer won and the second machine silently received a
  binary built against the wrong floor. `ubuntu-22.04` and `ubuntu-24.04`
  assets collided the same way. The key is now
  `<release-tag>_<digest-of-selected-asset-url>`. **Existing `gh-rls` cache
  entries miss once and are refetched** — some of them were the wrong bytes.
- **Fixed: an `http`-family lock entry recorded the archive extension as its
  source type**, so `src` came out as `".tar.gz"` rather than `tgz`. That value
  matched none of the typed branches, so the entry silently kept no `url`,
  `etag`, `last_modified` or `cache` at all — a downloaded archive could not be
  reproduced from a lock file, and drift in its URL was never detected. The
  extension is now mapped back to its source-type spec on write, and old locks
  carrying an extension are mapped the same way on read.
- **Fixed: `src: url` fetched nothing.** ``PackageURL`` is the abstract base of
  the dir/file/http types and inherits a no-op `update()`, so a `src: url`
  dependency reported success and created no package directory. It now
  resolves to the type that would have been auto-detected from the URL
  (`http`, `file`, or `dir`); a `.git` URL or an unknown scheme is an error
  naming the `src:` to use instead.
- **Fixed: `src: http` and `src: file` could not unpack.** Both stored the
  source-type spec where the unpacker expected an archive extension, so any
  such dependency died with `unsupported archive type 'http'`. Only the
  auto-detected spelling (omitting `src:`) ever worked. The extension now
  lives in its own field. An extension-valued `src:` (`src: .tar.gz`) still
  forces the archive type for a URL that carries no usable extension, and
  `src: http` on a `.jar` again defaults to `unpack: false`.
- **Fixed: a `file://` archive was passed to the extractor verbatim**, so
  unpacking a local archive failed with `No such file or directory:
  'file:///...'`.
- **Fixed: `gh-rls` overwrote its own source type mid-update**, replacing
  `gh-rls` with the selected asset's extension. The lock file's gh-rls branch
  keys on that value, so the repository URL, requested version and resolved
  version were dropped from the entry.
- musl is now detected as musl. The `ldd --version` fallback used to pull
  `(\d+)\.(\d+)` out of whatever `ldd` printed without establishing the libc
  family first, so musl 1.2 was reported as glibc 1.2 — which satisfies every
  `manylinux` floor check. The probe now establishes the family before
  trusting a version.
- Enhancements to Python/Node package-installation error reporting

# 2.26.0
- **The selected dep-set now survives a bare `ivpm update`, and is reported.**
  The dep-set was recovered only from `<deps-dir>/ivpm.json` — regenerated
  state that is not written when an update fails partway — so a workspace that
  lost it silently reverted to the manifest's default dep-set on the next bare
  `ivpm update`, rewriting the lock with whatever that default names. The
  resolved dep-set(s) are now also recorded in `package-lock.json` and
  recovered from there, and a run that adopts the recorded selection says so:
  `note: Using dep-set dev, recorded in .../package-lock.json`. Changing the
  selection still requires `-d <name>` *and* `--force`, as before.
- **`ivpm update` now applies a changed dependency spec.** Bumping `commit:`,
  `tag:`, `branch:` or `url:` in `ivpm.yaml` and re-running `ivpm update` used
  to leave the existing clone untouched: the change was reported as advisory
  drift and skipped. It is now re-materialized to match the manifest.
  - A dependency holding local work is never silently discarded. Uncommitted
    edits, unpushed commits, a local-only branch, a stash or patched-tree drift
    stop the update with the tree untouched, naming what is in the way; pass
    `--force` to discard it. This is the same safety gate `ivpm destroy` uses.
  - Previously the lock was also rewritten with the *new* requested commit
    beside the *old* resolved one — recording a checkout that never happened,
    which silenced the drift warning on every subsequent run.
  - Applies to cached and deps-source dependencies too. Those materialize as a
    symlink, and a symlinked package was previously not spec-checked at all, so
    a `cache: true` dependency stayed on whatever it first resolved to.
- `--refresh-all` and `--force` now work on `ivpm update`. Both were accepted by
  the CLI, forwarded through `ProjectOps.update`, and then never read, so
  neither re-fetched anything despite their help text. `ivpm install
  --refresh-all` was inert for the same reason and is also fixed.
- **A `commit:` pin now produces a detached HEAD, and `ivpm status` shows it.**
  Pinning was applied with `git reset --hard`, which moves the *branch* pointer
  and left the clone on an ordinary branch sitting behind its upstream —
  indistinguishable from a dependency that tracks that branch. `ivpm status`
  displayed the branch name; sync fast-forwarded off the pin. A pinned package
  now reports `pinned:<sha>` (which outranks a tag that happens to point at the
  same commit) and `upstream:—`, since a pin has no upstream to be ahead of.
  The destroy gate was already written for this — its comment reads *"a pinned
  commit/tag leaves a detached HEAD"* — so the clone step was the outlier.
  - The destroy/refresh gate now also catches commits made *while* detached.
    Those are reachable from nothing but HEAD and are destroyed by a re-clone,
    but `@{u}` does not resolve on a detached HEAD, so the ahead/behind check
    could not see them. Asked of the commit graph directly instead
    (`rev-list HEAD --not --remotes`).
- **`ivpm sync` no longer moves a commit-pinned dependency.** A `commit:` pin
  states which commit the dependency must be at; sync was fast-forwarding it to
  the branch tip anyway, silently contradicting the manifest. Such packages are
  now `SKIPPED` with reason `pinned to commit <sha>`, matching how tag pins are
  already handled. (The detached-HEAD guard did not cover this: `ivpm update`
  applies a commit pin with `git reset --hard`, which moves the branch pointer
  rather than detaching, so a pinned clone sits on an ordinary branch behind its
  upstream.) Sync also could not previously *see* the pin — it builds packages
  from lock entries, which spell it `commit_requested`, while only the manifest
  spelling `commit` was read.
- A `tag:` pin is now honored when cloning. `_clone_to_dir` passed `-b` for
  `branch:` and reset to `commit:`, but ignored `tag:` entirely, silently
  leaving the clone on the remote's default branch.
- **Errors now render once, at the bottom of the output.** While a live progress
  display owns the screen, error and fatal diagnostics are held back and
  rendered after it tears down, so the reason a command failed is the last
  thing on screen rather than the first thing that scrolled away.
  - A fetch failure was being reported twice in full — once by the code that
    hit it and again by the batch driver re-quoting it — so a single bad URL
    printed git's output and the auth hint two times over. The driver now adds
    only what the first report lacks (which dependency entry failed, and its
    `file:line`) and re-raises the original exception, so the reason is still
    carried in the exception text callers read.
  - `ivpm destroy` now defers errors like `update` and `sync` do; its live gate
    and teardown tables previously pushed any diagnostic off the top.
  - `ivpm sync` and `ivpm destroy` flush deferred errors themselves once their
    results table is on screen, instead of relying solely on the top-level
    handler — so a caller driving those commands directly can no longer lose
    the diagnostics.
- **Switching dep-sets is possible again.** A workspace records the dep-set it
  was installed with in `<deps-dir>/ivpm.json`, and asking for a different one
  failed with `Attempting to update with a different dep-set than previously
  used` — with no way past it, since `--force` was not consulted. `--force` now
  performs the switch (the same escape-hatch role it plays for the refresh
  safety errors), and the refusal names the requested set, the installed set,
  the deps-dir, and both ways forward.
- **A shrinking lock no longer orphans packages silently.** `package-lock.json`
  is what `ivpm status` reports from, so a package the lock stops naming
  becomes invisible even though its directory is still on disk. That happened
  with no diagnostic whenever the resolved dep-set shrank — most starkly when
  it resolved to *no* packages, which rewrote the lock to `packages: {}` and
  left a fully-populated deps-dir behind reporting `0 package(s)`. `ivpm
  update` now lists the packages it dropped from the lock but left on disk.
- Correct an editable-install ordering bug

# 2.25.0
- Add support for 'install' command that creates a standalone deps-dir
- `ivpm install --root-var NAME` names the variable `packages.envrc` exports for
  the tool directory (e.g. `TOOLS_ROOT`). `IVPM_PACKAGES` is still exported, as
  an alias of that name, so manifests referencing it keep resolving. The name is
  recorded in the lock and survives replay; `--root-var IVPM_PACKAGES` restores
  the bare default.
- Bug fixes in Python venv setup
- Update support for Node environments to support both build and tool installs

# 2.23.0
- Add support for keeping sub-dependencies nested

# 2.22.0
- Environment variables are now declared as a standard `with:` clause, available
  at both the package and dep-set level:
  `with: { env: [{name: FOO, value: bar}] }`. A dep-set's `env` directives are
  appended to (never replace) the package-level ones and are emitted last into
  `packages.envrc`, so they win for `value:`/`path:` while `path-prepend`/
  `path-append` accumulate. To vary the environment across dep-sets, factor the
  shared directives into a base dep-set and `uses:` it -- there is deliberately
  no way for a dep-set to clear or replace what it inherits.
  - `with.env` also list-appends across `include:`, matching the top-level
    `env:` rule. Previously a `with:` block's lists were local-wins, which would
    have silently discarded an include's environment directives.
  - Not to be confused with `with.node.env`, a boolean controlling whether the
    Node handler patches `packages.envrc`.
- The top-level `package: env:` key is **deprecated**. It still works -- it is
  folded into `with.env` -- but `ivpm update` now warns when the root manifest
  uses it; it will be removed in a future release. Dependency manifests do not
  warn, since their `env:` is not the user's to fix.

# 2.21.0
- IVPM now consumes [Agent Plugins 1.0](https://agent-plugins.org/specification),
  the vendor-neutral standard for packaging Agent Skills and MCP server
  configuration. Plugins shipped by a dependency are discovered (`plugin.json`
  at a package root, under `plugins/*/`, via `with.agents.plugins`, a dep
  entry, or the `agent.plugins` Python entry-point group), validated against
  the specification, and projected into the workspace.
  - A new `.agents/plugins/<name>` directory links each plugin whole.
  - Each tool receives a plugin in the form it can consume. Claude Code has a
    plugin mechanism, so it gets the plugin *installed* at
    `.claude/skills/<name>/` with a generated `.claude-plugin/plugin.json`;
    tools that understand only skills get each skill linked individually as
    `<plugin>-<skill>`. Codex needs no mirror at all -- it already scans
    `.agents/skills` up to the repository root.
  - No per-tool *plugin* directories are created: no client reads a
    project-local plugin-root directory.
  - MCP servers declared by a plugin are **opt-in** (`mcp: true` under
    `package.with.agents`, default false). Review what a dependency would wire
    up first with `ivpm show plugins --mcp`, which prints environment-variable
    names but never their values.
  - New `ivpm show plugins` command: list, detail, `--check` (a conformance
    gate that exits non-zero, usable in CI), and `--mcp`.
  - The existing loose-`SKILL.md` mechanism and the `agent.skills` entry-point
    group are unchanged and not deprecated.
  - See the new *Agent Plugins* documentation page.

# 2.20.0
- `ivpm clone` now explains a failed clone instead of just reporting a git
  exit code: the source and effective clone URL (including any `git-url-map`
  rewrite and where the rule came from), how the locator was interpreted
  (e.g. `abc:def` is scp-style SSH, not a path), the transport and why it was
  chosen, the exact git command, how the failure was detected, git's own
  output, and targeted hints.
- Updated how remapped URLs are displayed during update
- Ensure build dependencies for Python projects are installed prior to 
  package installation

# 2.19.0
- Dep-sets may now declare their own `with:` block to override package-level
  handler configuration (Python venv mode, Node manager, plugin-handler
  settings) for that set. When a dep-set is the selected install target, its
  `with:` refines the package-level one (dep-set wins per key; unset keys fall
  back). It inherits through `uses:` and merges left-to-right across a
  multi-dep-set selection. See the *Dependency Sets* docs.
- Git URL remapping via the config files. A new `git-url-map` key (in the user
  and site `config.yaml`, or the `IVPM_GIT_URL_MAP` env var) rewrites git URLs
  on the fly before auth/ssh resolution — e.g. redirect `https://github.com/ORG`
  to a `file:///repos/ORG` mirror. Patterns match by path element, support `*`
  (within a segment) and `**` (across segments) wildcards with `\1..\n` captures,
  and resolve most-specific-wins (by path depth). See the *Git Integration* docs.

# 2.18.0
- `ivpm clone` now supports **pluggable clone providers**. The source of the
  root workspace is extensible: a provider claims a URL by dedicated scheme
  (`myvcs://…`) or by pattern (`https://myserver/…`), with a dedicated scheme
  taking precedence and an ambiguous match reported as an error. Providers can
  declare their own command-line options (e.g.
  `ivpm clone myvcs://repo -branch abc -node xyz`). Register a provider via
  the `ivpm.clone_providers` entry-point group; see the *Clone Providers* docs.
  The existing git behavior is unchanged: git is the default provider and the
  fallback for generic URLs. The git-specific flags (`--ssh`, `--anonymous`,
  `--git-auth-order`) now belong to the git provider and are listed by
  `ivpm show clone-providers git`; they remain accepted on `ivpm clone` during a
  deprecation window. New: `ivpm clone --provider NAME` and
  `ivpm show clone-providers`.
- `ivpm status` now reports the **root project** in addition to its Git
  dependencies, described by the clone provider that produced the workspace.
  `ivpm clone` records the root's clone-provider type in the lock file (a new
  additive top-level `root` block, preserved across `ivpm update`); when the
  workspace was not created by `ivpm clone`, IVPM probes the installed providers
  to recognize the root on disk. The root line is omitted (never an error) when
  the type cannot be determined. Clone providers gain two optional hooks —
  `probe()` and `root_status()` — to participate; see the *Clone Providers* docs.

# 2.17.0
- Enhance performance-monitoring features. Runs now record stats to a file for later review
- Environment management is now fully delegated to `direnv`. The `ivpm activate`
  command has been removed: `ivpm update` generates `packages/packages.envrc`
  (now including `IVPM_PROJECT` alongside `IVPM_PACKAGES`), which `direnv` loads.
  The `env:` directive is retained but re-sinked — its `value`/`path`/
  `path-append`/`path-prepend` actions are emitted as `direnv` directives into
  `packages.envrc` (project directives last, so they win over packages) rather
  than applied by `ivpm activate`. The never-implemented `env-sets` key is
  removed. The Windows `.bat`/`.ps1` activation scripts are removed; the
  supported Windows setup is `direnv` + git-bash (`direnv hook pwsh` for native
  PowerShell).

# 2.16.0
- New `ivpm destroy` command: tears down a workspace (root + imports) or, with
  `--deps-only`, just the imports — the inverse of `clone`/`update`. A delegated
  safety gate refuses to remove imports holding unrecoverable local work
  (modified/untracked/unpushed/stash/local-only branch/patched-tree drift) and
  reports every blocker; `--force` overrides, `--dry-run` previews, `-v` lists
  the evidence. Teardown is source-specific: cache-backed and deps-source
  symlinks are unlinked (never recursed into), and handlers remove their derived
  artifacts (venv, `node_modules`) via a new `on_destroy()` hook. Refuses to
  destroy a non-workspace or the current directory/an ancestor. Both the gate and
  the teardown run in parallel (`-j/--jobs`, default CPU count) with a live Rich
  progress display (or `--no-rich` plain-text fallback).
- Support for patching imported packaged
- Support recursive ivpm.yaml processing in .tar and gh-rls packages
- `ivpm cache clean` now prunes by *last use* instead of *first cached*. Each
  cache entry gets a sidecar (`<version>.meta.json`) recording `stored` and
  `last_linked`; `last_linked` is refreshed whenever a version is symlinked
  into a workspace (including re-runs of `ivpm update` on an already-linked
  dep), so a version shared by live workspaces is no longer evicted by age
  alone. Pre-existing (sidecar-less) entries fall back to directory mtime.
  Adds `ivpm cache clean --dry-run`; `ivpm cache info --verbose` now shows
  `stored`/`last linked`.

# 2.14.0
- Extended support for remote manifest support
- A `src: ivpm.yaml` dep-set factory's `dep-set:` may now name a list of
  dep-sets to merge (e.g. `dep-set: [core, extras, dev]`). Later-listed
  dep-sets override earlier ones on package-name collision, and each leaf
  records the specific dep-set it came from.

# 2.13.1
- Added a new extension point for applying site configs

# 2.13.0
- Internal: the site configuration now returns a *cache provider* for the
  session (`SiteConfig.get_cache_provider`) instead of a bare cache location.
  A disabled cache is a real null provider, and one provider serves every
  dependency. The `Cache` class is renamed to `DirectoryCacheStore`, with a
  deprecated `Cache` alias kept for one release. No change to user-facing cache
  modes (`cache: true/false`/unspecified), the on-disk cache layout, or
  `IVPM_CACHE` semantics. Site configs may override `get_cache_provider` for
  per-dependency routing; overriding only `get_default_cache_dir()` keeps
  working unchanged.
- Added support for a remote ivpm.yaml file
- Updated the extension mechanism to allow providers to report version/provenance


# 2.11.0
- Correct error-handling issue leading to silent exit of '1'

# 2.10.0
- Add support for multi-file ivpm.yaml descriptions
- Add support for git worktrees

# 2.9.0
- Add 'show deps' sub-command

# Unreleased
- Rename: IVPM now stands for "Integrated View Package Manager"
  (previously "IP and Verification Package Manager"). The `ivpm`
  command, package name, config filenames, and all import paths are
  unchanged.

# 2.8.0
- Add FuseSoc integration

# 2.7.0
- Change cache to default to 'on'
- Only create Python venv if Python packages are present
- Provide a hook to control site-specific ivpm install and cachec location

# 2.6.0
- Add direnv support: IVPM now generates a `packages.envrc` file at the
  project root after `update`. It contains `source_env` entries for every
  sub-package that provides an `export.envrc` or `.envrc` file, ordered by
  dependency (leaves first). `export.envrc` is preferred over `.envrc` when
  both exist.

# 2.5.0
- Change `update` behavior to use the first dep-set by default
  instead of searching for 'default-dev'.

# 2.4.0
- Add parallel fetch for packages

# 2.3.0
- Add support for package cache

# 2.2.0
- Add 'clone' command that automates setting up a workspace

# 2.1.0
- Have `uv` use non-isolated builds for Python packages. This enables source 
  binary package builds to find headers in other editable packages.

- Pull-through dep-set of super, vs defaulting to 'default' for sub-deps
- Store meta-data about packages in the packages directory (check/default dep-set)
  - Should have a 'default dep-set' setting
- Each package should be able to report out its full configuration post-update / post-sync
- Each package should be called on a 'snapshot' operation to clean up irrelevant data (eg .git)
- Should be able to specify manifest file via -f (-f last_tapeout.ivpm.yaml)
- Only reinstall Python packages if a change is detected (?)
- Replace git-update with sync
- Replace git-status with status
