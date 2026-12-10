#########
Reference
#########

Commands
========

.. argparse::
    :module: ivpm.__main__
    :func: get_parser
    :prog: ivpm


Command Details
===============

Activating the environment (direnv)
-----------------------------------

IVPM no longer provides an ``ivpm activate`` command.  Environment
activation is delegated to `direnv <https://direnv.net>`_: ``ivpm update``
generates ``packages/packages.envrc`` (Python venv ``PATH``, Node paths,
FuseSoC config, per-package ``export.envrc`` fragments, and any ``with.env:``
directives), which ``direnv`` loads.

**Examples:**

.. code-block:: bash

    # Authorize the generated envrc once; the environment then loads
    # automatically whenever you cd into the project
    $ direnv allow

    # Run a single command in the project environment
    $ direnv exec . python script.py
    $ direnv exec . pytest

**Windows:** ``direnv`` evaluates ``packages.envrc`` with bash, so a bash is
required even under PowerShell.  Use ``direnv`` + git-bash (Git-for-Windows);
for native PowerShell add ``Invoke-Expression "$(direnv hook pwsh)"`` to your
``$PROFILE``.

See :doc:`environment_paths` for the ``with.env:`` clause (declarable at the
package and dep-set level) and the generated ``packages.envrc``.

build
-----

Build Python packages with native extensions.

**Synopsis:**

.. code-block:: text

    ivpm build [-g|--debug]

``build`` works on the dep-set(s) installed by the last ``ivpm update`` --
all of them, when several were selected -- and has no selection of its own.
Run ``ivpm update`` first; to build a different dep-set, change what is
installed with ``ivpm update -d <name> --force``.

**Options:**

``-d, --dep-set <name>``
    **Deprecated.** Accepted, with a warning, only when it names the installed
    dep-set(s); any other value is an error.

``-g, --debug``
    Enable debug symbols in native extensions

**Examples:**

.. code-block:: bash

    # Build all packages
    $ ivpm build
    
    # Debug build
    $ ivpm build --debug

**Behavior:**

- Finds all Python packages with native extensions
- Runs ``python setup.py build_ext``
- Installs built extensions
- Debug mode: sets ``DEBUG=1``, adds ``-g`` flag

cache
-----

Manage the IVPM package cache.

**Synopsis:**

.. code-block:: text

    ivpm cache <subcommand> [options]

**Subcommands:**

``init``
    Initialize a new cache directory

``info``
    Show cache statistics and contents

``clean``
    Remove old cache entries

``verify``
    Check cache integrity (and optionally repair it)

``repair``
    Check and repair cache integrity (alias for ``verify --repair``)

cache init
~~~~~~~~~~

Initialize a cache directory.

**Synopsis:**

.. code-block:: text

    ivpm cache init [-s|--shared] [-f|--force] <cache_dir>

**Options:**

``-s, --shared``
    Set group inheritance (``chmod g+s``) for shared access

``-f, --force``
    Reinitialize existing directory

**Examples:**

.. code-block:: bash

    # Personal cache
    $ ivpm cache init ~/.cache/ivpm
    
    # Shared team cache
    $ sudo ivpm cache init --shared /shared/ivpm-cache
    $ sudo chown :devteam /shared/ivpm-cache

cache info
~~~~~~~~~~

Display cache information.

**Synopsis:**

.. code-block:: text

    ivpm cache info [-c|--cache-dir <dir>] [-v|--verbose]

**Options:**

``-c, --cache-dir <dir>``
    Cache directory (default: ``$IVPM_CACHE``)

``-v, --verbose``
    Show detailed version information

**Examples:**

.. code-block:: bash

    $ ivpm cache info
    $ ivpm cache info --verbose
    $ ivpm cache info --cache-dir /path/to/cache

cache clean
~~~~~~~~~~~

Remove old cache entries.

**Synopsis:**

.. code-block:: text

    ivpm cache clean [-c|--cache-dir <dir>] [-d|--days <n>]

**Options:**

``-c, --cache-dir <dir>``
    Cache directory (default: ``$IVPM_CACHE``)

``-d, --days <n>``
    Remove entries older than N days (default: 7)

**Examples:**

.. code-block:: bash

    $ ivpm cache clean
    $ ivpm cache clean --days 30
    $ ivpm cache clean --cache-dir /shared/cache --days 14

cache verify
~~~~~~~~~~~~

Check that cache entries hold what their keys promise, and optionally repair
what does not. Without ``--repair`` the command **never mutates** the cache, so
it is safe against a cache you do not own. ``ivpm cache repair`` is an alias for
``ivpm cache verify --repair``.

**Synopsis:**

.. code-block:: text

    ivpm cache verify [-c|--cache-dir <dir>] [-p|--package <name>] [--content]
                      [--json] [-v|--verbose]
                      [--repair [--max-passes <n>] [-n|--dry-run] [--upgrade]]

**Options:**

``-c, --cache-dir <dir>``
    Cache directory (default: ``$IVPM_CACHE``)

``-p, --package <name>``
    Check only this package

``--content``
    Hash every byte instead of only checking shape (slow)

``--json``
    Emit the report as JSON under a frozen ``schema: 1`` structure

``-v, --verbose``
    List every finding, not just the summary

``--repair``
    Repair what can be repaired, then re-verify

``--max-passes <n>``
    Maximum verify/repair passes (default: 3)

``-n, --dry-run``
    Report what ``--repair`` would do, changing nothing

``--upgrade``
    Backfill seals onto pre-manifest (legacy) entries

**Exit codes:**

``0`` healthy · ``1`` degraded, run ``--repair`` · ``2`` operational error
(cache unreadable, bad arguments) · ``3`` broken, a human is needed.

**Examples:**

.. code-block:: bash

    $ ivpm cache verify
    $ ivpm cache verify --content -p libX
    $ ivpm cache verify --repair --upgrade
    $ ivpm cache verify --json | jq .status

See :doc:`caching` for the health report, the problem/repair model, and the
guarantees each mode makes.

.. _cmd-clone:

clone
-----

Create a new workspace from a Git repository.

**Synopsis:**

.. code-block:: text

    ivpm clone [options] <src> [workspace_dir]

**Arguments:**

``src``
    Source locator to clone.  A Git URL or local path by default; other
    locator kinds are handled by pluggable *clone providers* (see
    :doc:`clone_providers`).

``workspace_dir``
    Target directory (default: basename of src)

**Options:**

``--no-hooks``
    Do not run the cloned project's ``post-update`` hooks. See :doc:`hooks`.

``--provider <name>``
    Force a specific clone provider instead of inferring it from ``src``.
    See ``ivpm show clone-providers`` for the available providers.  Providers
    may accept their own options, given after ``src``
    (e.g. ``ivpm clone myvcs://repo -branch abc``); run
    ``ivpm clone <scheme> --help`` to list them.

``--here``
    Set up the workspace in the current directory instead of a new
    subdirectory. Cannot be combined with an explicit ``workspace_dir``.
    This option is idempotent: if the current directory already contains a
    clone of ``src`` it is reused in place; if it is non-empty but not yet a
    repository, ``src`` is cloned into it (via ``git init``/``fetch``/
    ``checkout``); if it is empty, a plain clone is performed. If the
    directory already holds a git repository for a *different* source, the
    command fails rather than overwriting it.

``clone`` always needs a *fresh workspace*: a target (with or without
``--here``) that already holds an IVPM install -- a deps-dir with
``package-lock.json`` or ``ivpm.json`` -- is refused before anything is
fetched.  Its recorded dep-set(s) would conflict with ``clone``'s ``-d``.  Run
``ivpm update`` in that workspace instead (``-d <name> --force`` changes its
dep-sets), or ``ivpm destroy`` it first.

If *clone preparers* are installed (``ivpm show clone-preparers``), they run
once the target directory is known and before anything is written.  Each can
refuse the clone -- an export-restricted source in the wrong area, say -- and
can create the workspace directory with a group, mode or default ACL that the
clone and the post-clone update inherit.  A refusal names the preparer and its
reason; a directory a preparer created is removed again, if still empty, when
the clone fails.  IVPM ships none.  See :ref:`clone-preparers`.

The following three flags belong to the **git** provider (see
:doc:`clone_providers`); they remain accepted here during the deprecation
window and are also listed by ``ivpm show clone-providers git``.

``--ssh``
    Force SSH: rewrite an ``https://`` URL to ``git@host:path`` form

``-a, --anonymous``
    Force HTTPS: clone the URL as written (do not rewrite to SSH)

``--git-auth-order <list>``
    Comma-separated git auth order to try (``gh,ssh,https``); overrides
    ``IVPM_GIT_AUTH_ORDER`` and the config files for this invocation.
    See :doc:`git_integration` for how the transport is selected.

The next three options select *what* to check out after the clone.  They are
mutually exclusive -- passing more than one is an error.

``-b, --branch <name>``
    Check out a branch.  ``origin/<name>`` is checked out (tracking the remote)
    when it exists; failing that, an existing local branch of that name is
    checked out; failing that, a **tag** named ``<name>`` is checked out with a
    detached HEAD; and if none of those exist, a new branch is created.

``-t, --tag <name>``
    Check out the named tag, leaving HEAD detached.  Unlike ``--branch``,
    nothing is created: it is an error if the repository has no such tag.

``-r, --revision <rev>``
    Check out ``<rev>`` -- a commit hash or any other commit-ish -- leaving HEAD
    detached.  A commit that is not reachable from the refs fetched by the clone
    is fetched explicitly by hash where the server permits it.

``-d, --dep-set <name>[,<name>...]``
    Dependency set(s) for the post-clone ``ivpm update``.  Repeatable, and each
    value may be a comma-separated list; the sets are merged exactly as for
    ``update -d`` (see :ref:`selecting-several-dep-sets`).

``--py-uv``
    Use 'uv' for Python package management

``--py-pip``
    Use 'pip' for Python package management

``--py-system-site-packages``
    Inherit the base Python's system site-packages inside the created virtual
    environment.  By default the environment is **isolated** (system packages
    are not visible).  Pass this flag only when you intentionally need access
    to system-installed packages (e.g. hardware-specific Python bindings that
    cannot be installed via pip).

**Examples:**

.. code-block:: bash

    # Basic clone
    $ ivpm clone https://github.com/org/project.git
    
    # Custom directory
    $ ivpm clone https://github.com/org/project.git my-workspace

    # Set up the workspace in the current directory (idempotent)
    $ ivpm clone --here https://github.com/org/project.git

    # Specific branch
    $ ivpm clone -b develop https://github.com/org/project.git

    # Specific tag (detached HEAD)
    $ ivpm clone -t v1.2.3 https://github.com/org/project.git

    # Specific commit (detached HEAD)
    $ ivpm clone -r 9f2c1ab https://github.com/org/project.git

    # Force HTTPS (as-written) clone with dep-set
    $ ivpm clone -a -d default https://github.com/org/project.git

    # Install two dep-sets at once (same as -d default -d gui-tools)
    $ ivpm clone -d default,gui-tools https://github.com/org/project.git
    
    # Use uv for package management
    $ ivpm clone --py-uv https://github.com/org/project.git

**Behavior:**

1. Clones Git repository (or, with ``--here``, populates the current
   directory in place, reusing an existing clone if present)
2. Enters directory
3. Automatically runs ``ivpm update`` with specified options

Note: Since ``clone`` automatically runs ``update``, you don't need to run
``ivpm update`` separately after ``ivpm clone``.

destroy
-------

Remove a root project and all its imports (the inverse of ``clone``), or just
the imports (the inverse of ``update``). Gated against losing local work. See
:doc:`destroy` for the full guide.

**Synopsis:**

.. code-block:: text

    ivpm destroy [options] [wsdir]

**Arguments:**

``wsdir``
    Workspace directory to remove (required for a full destroy; ignored with
    ``--deps-only``).

**Options:**

``--deps-only``
    Remove only the imports/venv; keep the root project and ``ivpm.yaml``. Runs
    in place; no ``wsdir`` required.

``-p, --project-dir <dir>``
    Workspace root for ``--deps-only`` mode (default: current directory).

``-n, --dry-run``
    Report what would be removed and the gate verdict; change nothing.

``-f, --force``
    Delete even when packages hold local modifications or unpushed commits.

``-y, --yes``
    Skip the interactive confirmation prompt (required in non-interactive/CI
    contexts).

``-j, --jobs <n>``
    Number of parallel gate/teardown operations (default: CPU count).

``--no-rich``
    Plain-text output without the Rich live display.

``-v, --verbose``
    List the blocking files/commits in the report.

**Examples:**

.. code-block:: bash

    # Reset the current workspace's dependencies (keep the root)
    $ ivpm destroy --deps-only

    # Preview a full teardown
    $ ivpm destroy -n ../scratch-workspace

    # Remove an entire cloned workspace, no prompt
    $ ivpm destroy -y ../scratch-workspace

**Behavior:**

1. Validates the target is an IVPM workspace (refuses otherwise)
2. Gates every import (and, in full mode, the root) — refuses if any holds
   unrecoverable local work, unless ``--force``
3. Removes each import via its source provider (unlinking cache/symlink deps),
   then the venv, lock/state, and — in full mode — the deps directory and root

diagnose
--------

Investigate how IVPM would fetch a package, and why it fails.  See
:doc:`git_integration` for what each reported field means.

**Synopsis:**

.. code-block:: text

    ivpm diagnose git [options] <url-or-package-name>

**Arguments:**

``target``
    A git URL, or the name of a git package declared in this project (resolved
    to its declared URL the way an update would).

**Options:**

``-p, --project-dir <dir>``
    Project directory to resolve a package name against (default: current
    directory).

``--ssh`` / ``-a, --anonymous``
    Diagnose as if that flag had been passed to ``update``/``clone``.

``--git-auth-order <order>``
    Comma-separated auth order to diagnose (``gh,ssh,https``).

``--ls-remote``
    Also attempt ``git ls-remote`` against each candidate transport and report
    the per-candidate result.

``--no-probe``
    Report the decision only; run no credential checks.

``--json``
    Emit JSON instead of text.

**Examples:**

.. code-block:: bash

    # Why is this dependency cloned over https, and can it authenticate?
    $ ivpm diagnose git https://github.com/org/project.git

    # A package from the current project, with a reachability test per transport
    $ ivpm diagnose git lib1 --ls-remote

**Behavior:**

1. Resolves the URL exactly as an update would (``git-url-map`` → auth order →
   effective URL) and prints the decision, including which config layer
   supplied the auth order
2. Runs read-only credential checks (``gh`` login/identity, the credential
   helper git resolves for the URL, ``~/.netrc`` host presence, and for GitHub
   a ``gh api repos/<owner>/<repo>`` access check), then prints a verdict and
   remedies
3. Reports presence and provenance only — never a credential value

init
----

Create a new project from a template. See :doc:`init_templates`.

**Synopsis:**

.. code-block:: text

    ivpm init [NAME] [-t|--template TEMPLATE] [-p|--project-dir DIR]
              [-D KEY=VALUE]... [-v|--version VER]
              [--defaults] [-f|--force] [--pretend]
              [--ref REF] [--trust] [--skip-tasks]
    ivpm init --list [--all]

**Arguments:**

``NAME``
    Project name: the template's ``project_name`` answer. Defaults to the
    project directory's name. It does **not** create a subdirectory.

**Options:**

``-t, --template TEMPLATE``
    Template name (see ``--list``), template directory (``./x``, ``/x``,
    ``~/x``, or an existing template directory), or git URL / copier
    shorthand (``gh:org/repo``, ``https://...``, ``git@host:x.git``).
    Default: ``IVPM_INIT_TEMPLATE``, else ``default-init-template:`` from a
    config file, else the site configuration's default, else ``default``.

``-p, --project-dir DIR``
    Directory to create the project in, created if missing. Default: the
    current directory.

``-D KEY=VALUE``
    Answer the template question ``KEY``. ``VALUE`` is read as YAML
    (``true``, ``3``, text). Repeatable.

``-v, --version VER``
    Short for ``-D project_version=VER``. The built-in ``default`` template
    accepts it for compatibility but does not write a version.

``--defaults``
    Accept defaults instead of prompting. Implied when standard input is not
    a terminal. An unanswered question with no default is then an error that
    names it.

``-f, --force``
    Overwrite an existing ``ivpm.yaml`` and any other existing file the
    template writes.

``--pretend``
    Show what would be written, and write nothing.

``--ref REF``
    Tag, branch or commit of a git-hosted template.

``--trust``
    Allow this template's ``_tasks`` and other copier *unsafe* features for
    this invocation (see :doc:`init_templates` for the trust rules).

``--skip-tasks``
    Do not run the template's tasks.

``--list [--all]``
    List the available templates, the same as ``ivpm show init-templates``.
    ``--all`` includes hidden templates.

Templates other than the built-in ``default`` need copier:
``pip install 'ivpm[init]'``.

**Examples:**

.. code-block:: bash

    $ ivpm init my-project                  # the default template, in the cwd
    $ ivpm init my-project -v 1.0.0
    $ ivpm init my-project -f               # overwrite an existing ivpm.yaml
    $ ivpm init --list
    $ ivpm init -t python-lib -p my-lib my-lib -D license=MIT
    $ ivpm init -t gh:org/template --ref v2.0 --defaults

**Output (default template):**

.. code-block:: yaml

    #*****************************************************************************
    #* ivpm.yaml
    #*****************************************************************************
    package:
       name: my-project

       dep-sets:

       - name: default
         deps: []

       - name: default-dev
         deps: []

**Compatibility:** ``ivpm init NAME [-v VER] [-f]`` behaves as it did before
templates were added. It writes the same ``ivpm.yaml``, never prompts, and
works without copier installed.

perf
----

Inspect persisted performance records written by ``ivpm update`` (under
``deps/.ivpm/perf-<runid>.json``).  See :doc:`performance`.

**Synopsis:**

.. code-block:: text

    ivpm perf list [-p <project-dir>]
    ivpm perf show [runid] [--compact] [-p <project-dir>]
    ivpm perf export [runid] --format chrome [-o <file>] [-p <project-dir>]
    ivpm perf diff <A> <B> [-p <project-dir>]

**Subcommands:**

``list``
    List available records, newest first (runid, wall-clock, package count).

``show [runid]``
    Print the four-panel breakdown (long pole, hot spots, packages, waterfall)
    for a record; defaults to the newest.  ``--compact`` omits the waterfall.

``export [runid] --format chrome [-o <file>]``
    Emit Chrome Trace Event JSON for the record; load it in
    https://ui.perfetto.dev or ``chrome://tracing``.  Writes to stdout unless
    ``-o`` is given.

``diff <A> <B>``
    Compare two records (runids or ``perf-*.json`` paths): per-category
    self-time deltas, new/vanished phases, and the total wall-clock change.

**Examples:**

.. code-block:: bash

    # Show the most recent update's breakdown
    $ ivpm perf show

    # Open the timeline in Perfetto
    $ ivpm perf export -o trace.json

    # Compare the two most recent runs
    $ ivpm perf diff $(ivpm perf list | awk 'NR==3{print $1}') \
                     $(ivpm perf list | awk 'NR==2{print $1}')

pkg-info
--------

Query package information (paths, libraries, flags).

**Synopsis:**

.. code-block:: text

    ivpm pkg-info <type> [-k <kind>] <packages...>

**Arguments:**

``type``
    Information type: ``incdirs``, ``paths``, ``libdirs``, ``libs``, ``flags``

``packages``
    Package names to query

**Options:**

``-k, --kind <kind>``
    Qualifier for query type

**Examples:**

.. code-block:: bash

    # Get include directories
    $ ivpm pkg-info incdirs my-package
    
    # Get paths by kind
    $ ivpm pkg-info paths -k rtl my-package
    
    # Get library directories
    $ ivpm pkg-info libdirs package1 package2

**Use case:** Integration with build systems (CMake, Make, etc.)

share
-----

Return the IVPM share directory path.

**Synopsis:**

.. code-block:: text

    ivpm share [path ...]

**Arguments:**

``path``
    Optional sub-path within share directory

**Examples:**

.. code-block:: bash

    # Get share directory
    $ ivpm share
    /path/to/ivpm/share
    
    # Get CMake scripts path
    $ ivpm share cmake
    /path/to/ivpm/share/cmake

**Use case:** Integration with build systems needing IVPM files.

show
----

Inspect registered package sources, content types, and handlers — and view
the current project's resolved dependency graph.

**Synopsis:**

.. code-block:: text

    ivpm show [--json] [--no-rich] [--schema]
    ivpm show source  [--json] [--no-rich] [<name>]
    ivpm show src     [--json] [--no-rich] [<name>]   # alias for source
    ivpm show type    [--json] [--no-rich] [<name>]
    ivpm show handler [--json] [--no-rich] [<name>]
    ivpm show clone-providers [--json] [--no-rich] [<name>]
    ivpm show preparers       [--json] [--no-rich] [<name>]
    ivpm show clone-preparers [--json] [--no-rich] [<name>]
    ivpm show init-templates  [--json] [--no-rich] [--all] [<name>]
    ivpm show site-config [--json] [--no-rich] [<name>]
    ivpm show config      [--json] [--no-rich] [<name>]   # alias for site-config
    ivpm show deps    [-p DIR] [-d DEP-SET] [--tree] [--json] [--no-rich] [<name>]
    ivpm show bom     [-p DIR] [-d DEP-SET] [--json] [--no-rich] [-o FILE]

**Sub-commands:**

``source`` / ``src`` *[name]*
    List all registered package source types, or show full details for a
    specific source (e.g. ``ivpm show source git``).

``type`` *[name]*
    List all registered content types (``python``, ``raw``), or show full
    details for a specific type.

``handler`` *[name]*
    List all registered package handlers, or show full details for a specific
    handler including activation conditions and CLI options.

``clone-providers`` *[name]*
    List all registered ``ivpm clone`` source providers (the default is
    flagged, and each provider's owned URL schemes are shown), or show the full
    option table for a specific provider (e.g. ``ivpm show clone-providers
    git``).  See :doc:`clone_providers`.

``preparers`` / ``preparer`` *[name]*
    List the installed package preparers -- hooks that configure, or refuse, a
    dependency's directory before ``ivpm update`` populates it -- in the order
    they run, or show the detail for one.  See :doc:`extending_ivpm`.

``clone-preparers`` / ``clone-preparer`` *[name]*
    List the installed clone preparers -- hooks that check, refuse or set up
    the workspace directory before ``ivpm clone`` writes anything -- with their
    order and the stages each implements (``check``, ``prepare``), or show the
    detail for one.  A preparer whose plugin fails to load is reported, and the
    command exits 1.  See :ref:`clone-preparers`.

``init-templates`` / ``init-template`` *[name]*
    List the templates ``ivpm init`` can use, grouped by category, with where
    each came from; ``(shadows N)`` marks a template that overrides others of
    the same name. ``--all`` includes hidden templates. With *name*, show the
    template's source, ref, trust, the copier questions it asks and what it
    shadows. Problems found while looking for templates (a missing
    ``IVPM_INIT_TEMPLATE_PATH`` entry, a template pack that fails to load)
    are listed under *Warnings*. Does not need copier. See
    :doc:`init_templates`.

``site-config`` / ``config`` *[name]*
    List all registered site configurations (the active one is flagged) and the
    effective settings the active config applies -- resolved cache directory,
    ``ivpm`` install arguments, git auth order, and the config files that were
    loaded. With *name*, show the detail for one config. See
    :doc:`extending_ivpm` for how to contribute a site config and how the active
    one is selected.

``deps`` *[name]*
    Show the resolved dependency graph for the current project (or the project
    at ``-p DIR``).  Without *name*, all packages are listed as a flat table
    (default) or tree (``--tree``). With *name*, shows full detail for a single
    package.  See :doc:`show_deps` for a detailed how-to guide.

``bom``
    Show the bill of materials: one row per package in the resolved closure,
    joining what the manifest declared (name, source, prose, pin) with what the
    lock resolved (version, commit, reproducibility, patch fingerprints) and
    what each package publishes (license, home page, documentation).  A pure
    projection over existing data -- no resolution, no fetching.  See
    :ref:`show-bom`.

**Options (show deps / show bom):**

``-p DIR`` / ``--project-dir DIR``
    Project root to inspect (default: current working directory).

``-d DEP-SET`` / ``--dep-set DEP-SET``
    Dep-set to load from the root ``ivpm.yaml`` (default: ``default-dev``).

``--tree`` / ``-t``
    Show the full dependency hierarchy instead of the flat table.
    (``show deps`` only.)

``--json``
    Emit machine-readable JSON.

``--no-rich``
    Plain text output without terminal colours or tables.

``-o FILE`` / ``--output FILE``
    Write the output to *FILE* instead of stdout.

**Options (show / show source / type / handler / site-config):**

``--json``
    Emit JSON output instead of Rich/plain text. Useful for scripting.

``--no-rich``
    Emit plain text without terminal colours or tables.

``--schema``
    Emit a JSON Schema describing the complete registry (sources, types,
    handlers). Does not require a sub-command.

**Examples:**

.. code-block:: bash

    # --- show deps ---

    # Flat table of all resolved dependencies (default)
    $ ivpm show deps --no-rich
    Name      Version  Specifier  Source  URL
    --------  -------  ---------  ------  ---
    pyyaml    6.0.1    root       pypi
    requests  2.31.0   root       pypi

    # Dependency tree
    $ ivpm show deps --tree --no-rich
    my-project
    ├── pyyaml       6.0.1   (pypi)
    └── requests     2.31.0  (pypi)

    # Detail for a single package
    $ ivpm show deps pyyaml --no-rich
    Name:          pyyaml
    Specifier:     root
    Source:        pypi
    Version:       6.0.1
    Also requested by: (none)

    # Machine-readable flat list
    $ ivpm show deps --json | jq '.[].name'

    # --- show (registry) ---

    # Overview — show all registries at once
    $ ivpm show --no-rich

    # List registered source types
    $ ivpm show source --no-rich

    # List content types as JSON
    $ ivpm show type --json

    # Full detail for the Python handler
    $ ivpm show handler python --no-rich

    # List registered site configs + the active effective settings
    $ ivpm show site-config --no-rich

    # Dump complete registry schema
    $ ivpm show --schema

**Use case:** ``ivpm show deps`` answers *"what is actually installed and who
asked for it?"* — handy for auditing transitive dependencies, understanding
ownership conflicts, and integrating with downstream tooling via JSON output.
The other ``show`` sub-commands discover what sources, types, and handlers are
active in the current environment, including any third-party extensions.

snapshot
--------

Create a self-contained snapshot of the project.

**Synopsis:**

.. code-block:: text

    ivpm snapshot [-p <project-dir>] [-r|--rls-deps] <snapshot_dir>

**Arguments:**

``snapshot_dir``
    Output directory for snapshot

**Options:**

``-p, -project-dir <dir>``
    Project directory (default: current)

``-r, --rls-deps``
    Use release deps (``default``) instead of dev deps

**Examples:**

.. code-block:: bash

    $ ivpm snapshot /tmp/my-snapshot
    $ ivpm snapshot --rls-deps /tmp/release-snapshot
    $ ivpm snapshot -p /path/to/project /tmp/snapshot

**Output:**

Creates directory with:

- Project source
- All dependency sources
- ``python_pkgs.txt`` (list of Python packages)
- Updated ``ivpm.yaml`` with exact versions

**Use case:** Archival, reproducible builds, offline distribution

status
------

Check the status of the root project and its Git dependencies.

**Synopsis:**

.. code-block:: text

    ivpm status

**Examples:**

.. code-block:: bash

    $ ivpm status

**Output:**

A **root-project** header (branch/tag, commit, clean/modified state, and
ahead/behind upstream) followed by a table with, for each Git package:

- Package name
- Current branch
- Modified files
- Untracked files
- Commits ahead/behind remote

**Root project.** The root header is described by the clone provider that
produced the workspace: the provider recorded in the lock file's ``root`` block
when the workspace was created by :ref:`ivpm clone <cmd-clone>`, otherwise the
provider discovered by probing the installed clone providers (see
:doc:`clone_providers`). The header is **omitted** — never an error — when the
root type cannot be determined (a workspace not created by ``ivpm clone`` and
unrecognized by any provider, or one that two providers recognize equally).

**Use case:** See whether the root project and any dependencies have
uncommitted changes.

sync
----

Synchronize Git dependencies with upstream.

**Synopsis:**

.. code-block:: text

    ivpm sync

**Examples:**

.. code-block:: bash

    $ ivpm sync

**Behavior:**

For each Git package on a branch:

1. ``git fetch origin``
2. ``git merge origin/<branch>``

Skips:

- Packages on tags (immutable)
- Packages on specific commits (immutable)
- Packages with uncommitted changes (safety)

After sync completes, ``packages/package-lock.json`` is updated to reflect
the new commit hashes of all synced packages.  See :doc:`package_lock`.

update
------

Fetch dependencies and initialize environment.

**Synopsis:**

.. code-block:: text

    ivpm update [options]

**Options:**

``-p, --project-dir <dir>``
    Project directory (default: current)

``-d, --dep-set <name>[,<name>...]``
    Use specified dependency set(s).  Repeatable, and each value may be a
    comma-separated list: ``-d a,b`` and ``-d a -d b`` are equivalent.  The
    sets' packages merge left-to-right (a later set wins a name collision; a
    package in several sets is installed once).  The selection is recorded, so
    a later bare ``ivpm update``, ``build``, ``status`` and ``sync`` use it; see
    :ref:`selecting-several-dep-sets`.

``-D VAR=VALUE``
    Set a variable declared in ``vars:``.  Repeatable.  The value is recorded
    in the workspace and reused by later updates; see :doc:`variables`.

``-U VAR``
    Drop the value recorded for ``VAR`` by an earlier update, so it follows
    ``IVPM_VAR_<VAR>`` or the ``ivpm.yaml`` default again.  Repeatable.

``-j, --jobs <n>``
    Parallel package fetches (default: CPU count)

``--ssh``
    Force SSH: rewrite ``https://`` git URLs to ``git@host:path`` form

``-a, --anonymous-git``
    Force HTTPS: clone git URLs as written (do not rewrite to SSH)

``--git-auth-order <list>``
    Comma-separated git auth order to try (``gh,ssh,https``); overrides
    ``IVPM_GIT_AUTH_ORDER`` and the config files for this invocation.

``--no-cache``
    Disable the cache for this run; every dependency is fetched fresh. Does not
    modify or remove any existing cache entry.

``--verify <level>``
    How thoroughly to check a cache hit before trusting it: ``off``, ``shape``
    (default), or ``content``. Overrides ``IVPM_CACHE_VERIFY`` and the
    ``cache-verify:`` config-file key for this invocation. See :doc:`caching`.

``--no-hooks``
    Do not run the ``post-update`` hooks declared in ``ivpm.yaml``. See
    :doc:`hooks`.

``--py-skip-install``
    Skip Python package installation

``--py-force-install``
    Force Python package reinstallation

``--py-prerls-packages``
    Allow pre-release Python packages

``--py-uv``
    Use 'uv' for package management

``--py-pip``
    Use 'pip' for package management

``--py-system-site-packages``
    Inherit the base Python's system site-packages inside the created virtual
    environment.  By default the environment is **isolated** (system packages
    are not visible).  Pass this flag only when you intentionally need access
    to system-installed packages.

``--lock-file <path>``
    Reproduce workspace from a ``package-lock.json`` file.  ``ivpm.yaml``
    is not read for packages; the lock file supplies the complete package
    list at pinned resolved versions.  See :doc:`package_lock`.

``--from <path-or-url>``
    Drive the update from an external manifest — a local path, a ``file://``
    URL, or an ``http(s)://`` URL — instead of the cwd ``ivpm.yaml``.  Resolved
    dependencies land in the current directory (under the deps directory).  The
    external manifest is **not** copied locally; instead the resolved
    ``package-lock.json`` records a ``source_manifest`` pointing back at it (see
    :doc:`package_lock`).  It is an error to use ``--from`` when the target
    directory already has its own ``ivpm.yaml`` (a workspace has exactly one
    driving manifest), or together with ``--lock-file``.  Remote (URL) manifests
    may not use ``include:``.  Combine with ``-d`` to pick a dependency set.

``--deps-dir <dir>``
    Directory to populate, overriding the manifest's ``deps-dir`` (default:
    ``packages``).  Useful with ``--from`` to place an external manifest's
    resolved workspace under a chosen name without editing the upstream
    manifest.  The choice is recorded: a later bare ``ivpm update`` (and
    ``status``, ``sync``, ``destroy``) finds the existing workspace even when
    ``ivpm.yaml`` names another deps-dir.

``--refresh-all``
    Re-fetch all packages regardless of the existing ``package-lock.json``
    state.  Use when you want to pull upstream changes without changing
    ``ivpm.yaml`` specs.

``--force``
    Suppress safety errors during refresh (e.g. uncommitted local changes)
    and implies ``--refresh-all``.

``--timing``, ``--profile``
    After the update, print a breakdown of where time was spent (parse, hash
    resolution, queue-wait, clone, cache store/materialize, venv/pip).  A
    machine-readable record is written to ``deps/.ivpm/perf-<runid>.json`` every
    run regardless of this flag; see :doc:`performance` and ``ivpm perf``.

.. code-block:: bash

    # Basic update
    $ ivpm update
    
    # Specific dependency set
    $ ivpm update -d default
    
    # Force HTTPS (as-written) git clones
    $ ivpm update -a
    
    # Parallel downloads
    $ ivpm update -j 8
    
    # Skip Python install
    $ ivpm update --py-skip-install
    
    # Force Python reinstall
    $ ivpm update --py-force-install
    
    # Reproduce exact workspace from a committed lock file
    $ ivpm update --lock-file ./ivpm.lock

    # Install a dependency set from a published catalog into the cwd
    $ ivpm update --from https://example.com/acme/ivpm.yaml -d gui-tools

    # Place the resolved workspace under a chosen directory
    $ ivpm update --from ./catalog.yaml --deps-dir vendor

    # Re-fetch all packages (pull upstream changes)
    $ ivpm update --refresh-all

    # Print a timing breakdown after the update
    $ ivpm update --timing

**Behavior:**

1. Read ``ivpm.yaml`` (or ``--lock-file`` if provided)
2. Select dependency set
3. Fetch missing dependencies (skip up-to-date packages per lock file)
4. Resolve sub-dependencies recursively
5. Create Python virtual environment (if needed)
6. Install Python packages
7. Write/update ``packages/package-lock.json``

Global Options
==============

These options apply to all commands:

``--version``, ``-V``
    Print the IVPM version and exit.

``--log-level <level>``
    Set logging level: ``INFO``, ``DEBUG``, ``WARN``, ``NONE`` (default)

**Examples:**

.. code-block:: bash

    $ ivpm --log-level DEBUG update
    $ ivpm --log-level INFO status

Environment Variables
=====================

IVPM_CACHE
----------

Path to the package cache directory.

.. code-block:: bash

    export IVPM_CACHE=~/.cache/ivpm

Used by caching system. See :doc:`caching`.

IVPM_CACHE_VERIFY
-----------------

How thoroughly a cache hit is checked before it is trusted: ``off``, ``shape``
(default), or ``content``.

.. code-block:: bash

    export IVPM_CACHE_VERIFY=content

Overridden by ``ivpm update --verify <level>``; overrides the ``cache-verify:``
key in the user and site config files. See :doc:`caching`.

IVPM_INIT_TEMPLATE
------------------

The template ``ivpm init`` uses when ``-t`` is not given. Overrides the
``default-init-template:`` config-file key. See :doc:`init_templates`.

.. code-block:: bash

    export IVPM_INIT_TEMPLATE=acme-ip

IVPM_INIT_TEMPLATE_PATH
-----------------------

Extra templates for ``ivpm init``, as an ``os.pathsep``-separated list
(``:`` on Linux and macOS). Each entry is a template directory, a collection
of templates, or a YAML template index file. These rank above every other
source, and are not trusted to run template tasks. See :doc:`init_templates`.

.. code-block:: bash

    export IVPM_INIT_TEMPLATE_PATH=/tools/acme/ivpm-templates:$HOME/templates/index.yaml

IVPM_PERF_KEEP
--------------

Number of performance records to retain under ``deps/.ivpm/`` (default: 20).
Older records are pruned after each update; set to ``0`` to disable pruning.
See :doc:`performance`.

.. code-block:: bash

    export IVPM_PERF_KEEP=50

IVPM_PROJECT
------------

Exported into ``packages/packages.envrc`` (loaded by direnv) as the project
root directory.

Available to ``env:`` directives as ``${IVPM_PROJECT}``.

IVPM_PACKAGES
-------------

Exported into ``packages/packages.envrc`` (loaded by direnv) as the packages
directory.

Available to ``env:`` directives as ``${IVPM_PACKAGES}``.

In a tool directory, ``ivpm install --root-var NAME`` exports the directory as
``NAME`` and ``IVPM_PACKAGES`` as an alias of it, so both names resolve to the
same path. See :doc:`tool_directories`.

GITHUB_TOKEN
------------

GitHub API token for higher rate limits.

.. code-block:: bash

    export GITHUB_TOKEN=ghp_your_token_here

Useful for GitHub Releases and API queries.


YAML File Format
================

JSON Schema
-----------

vars
~~~~

Optional mapping of variable names to default values.  Variables can
be referenced as ``${{name}}`` in any scalar value elsewhere in the
file.  Override from the command line with ``-Dname=value``.

.. code-block:: yaml

   package:
     name: my-project
     vars:
       branch:  main
       version: 1.4.0
     dep-sets:
       - name: default
         deps:
           - name: my_lib
             url: https://github.com/acme/my_lib.git
             branch: ${branch}

See :doc:`variables` for full details.


IVPM provides a JSON Schema for ``ivpm.yaml`` files that enables IDE autocompletion
and validation. To use it, add a ``$schema`` reference at the top of your file:

.. code-block:: yaml

    $schema: https://fvutils.github.io/ivpm/ivpm.schema.json
    
    package:
      name: my-project
      version: "0.1.0"

The schema is available at:

- **Primary:** https://fvutils.github.io/ivpm/ivpm.schema.json
- **Legacy (backwards compatibility):** https://fvutils.github.io/ivpm/ivpm.json

Most modern editors (VS Code, IntelliJ, Vim with LSP) will automatically provide
validation and autocompletion when the ``$schema`` field is present.

Package Definition
------------------

.. jsonschema:: ../../src/ivpm/share/ivpm.json#/defs/package-def

Dependency Set
--------------

.. jsonschema:: ../../src/ivpm/share/ivpm.json#/defs/dep-set

Package Dependency
------------------

.. jsonschema:: ../../src/ivpm/share/ivpm.json#/defs/package-dep

.. _#/defs/submodules:

Submodules (``submodules``)
---------------------------

Valid on a git dependency, in ``package: dep-defaults: git:``, and at the
package level (for the root repository).  See :doc:`git_integration`.

.. jsonschema:: ../../src/ivpm/share/ivpm.json#/defs/submodules

Hooks (``hooks``)
-----------------

Valid at the package level of the root project's ``ivpm.yaml``; ignored in a
dependency's. See :doc:`hooks`.

.. jsonschema:: ../../src/ivpm/share/ivpm.json#/defs/hook

Handler Configuration (``with``)
--------------------------------

Valid at the package level and on an individual dep-set; the selected
dep-set's block overlays the package-level one.  See
:doc:`dependency_sets` for the override rules (and the ``env`` exception,
which concatenates instead of replacing).

.. jsonschema:: ../../src/ivpm/share/ivpm.json#/defs/with-block

Environment Specification
--------------------------

A single ``with.env:`` directive (emitted into ``packages.envrc`` for direnv).

.. jsonschema:: ../../src/ivpm/share/ivpm.json#/defs/env-spec


Common Patterns
===============

Pattern 1: Multi-Environment Project
-------------------------------------

.. code-block:: yaml

    package:
      name: versatile-project
      default-dep-set: default-dev
      
      dep-sets:
        - name: default
          deps:
            - name: runtime-lib
              url: https://github.com/org/runtime.git
              tag: v1.0
              cache: true
        
        - name: default-dev
          deps:
            - name: runtime-lib
              url: https://github.com/org/runtime.git
            - name: pytest
              src: pypi
            - name: coverage
              src: pypi
        
        - name: ci
          deps:
            - name: runtime-lib
              url: https://github.com/org/runtime.git
              tag: v1.0
              cache: true
              anonymous: true
            - name: pytest
              src: pypi

Pattern 2: Monorepo Structure
------------------------------

.. code-block:: yaml

    package:
      name: monorepo
      
      dep-sets:
        - name: default-dev
          deps:
            # Shared libraries
            - name: common-lib
              url: file://${IVPM_PROJECT}/../common-lib
              src: dir
            
            # External deps
            - name: requests
              src: pypi

Pattern 3: Platform-Specific Dependencies
------------------------------------------

.. code-block:: yaml

    package:
      name: cross-platform
      
      dep-sets:
        - name: default-dev
          deps:
            - name: common-tool
              url: https://github.com/org/tool
              src: gh-rls
              cache: true
            
            - name: pytest
              src: pypi

**The gh-rls automatically selects platform-specific binaries.**

See Also
========

- :doc:`getting_started` - Basic command usage
- :doc:`workflows` - Common command workflows
- :doc:`git_integration` - Git command details
- :doc:`caching` - Cache command usage
