#****************************************************************************
#* package_gh_rls.py
#*
#* Copyright 2023 Matthew Ballance and Contributors
#*
#* Licensed under the Apache License, Version 2.0 (the "License"); you may 
#* not use this file except in compliance with the License.  
#* You may obtain a copy of the License at:
#*
#*   http://www.apache.org/licenses/LICENSE-2.0
#*
#* Unless required by applicable law or agreed to in writing, software 
#* distributed under the License is distributed on an "AS IS" BASIS, 
#* WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.  
#* See the License for the specific language governing permissions and 
#* limitations under the License.
#*
#* Created on:
#*     Author: 
#*
#****************************************************************************
import os
import fnmatch
import httpx
import json
import logging
import re
import platform
import subprocess
import shutil
import hashlib
import xml.etree.ElementTree as ET
import dataclasses as dc
from typing import Optional
from .. import platform_info
from ..proj_info import ProjInfo
from ..utils import note
from .package_http import PackageHttp

_logger = logging.getLogger("ivpm.pkg_types.package_gh_rls")

# Numeric component for the range-spec regex.  Leading zeros are intentionally
# allowed so specs like '>=5.049' work against upstream tags that zero-pad their
# minor (see _parse_version_tuple).  Strict SemVer would reject a leading zero,
# but real-world schemes such as Verilator's '5.049' cannot be changed.
_VERSION_COMP = r'\d+'

@dc.dataclass
class PackageGhRls(PackageHttp):
    version : str = "latest"
    file : Optional[str] = None
    prerelease : bool = False  # Whether to include prerelease releases when selecting
    source : bool = False  # Whether to force fetching source archive instead of binary
    resolved_version : str = None  # actual release tag after fetch

    @classmethod
    def dep_keys(cls):
        return super().dep_keys() | {"version", "file", "prerelease", "source"}

    def patch_capability(self):
        # Tier 0 (NONE) for now: gh-rls inherits PackageHttp's patch hooks, but
        # its base identity is platform-aware ({tag}_{sys}_{arch}) and its
        # pristine bytes come from a resolved release-asset URL -- not self.url --
        # so the inherited fetch_pristine would fetch the wrong artifact. Until a
        # gh-rls-specific fetch_pristine/_update_with_patches exists, decline
        # patching so the reader rejects `patches:` with a clear error rather than
        # silently ignoring it. (Override, don't inherit EDITABLE from PackageHttp.)
        from ..patch import PatchCapability
        return PatchCapability.NONE

    def process_options(self, opts, si):
        super().process_options(opts, si)

        # Strip trailing slashes to avoid API URL formatting issues
        self.url = self.url.rstrip('/')

        if self.url.find("github.com") == -1:
            raise Exception("GitHub release URL must be specified. URL %s doesn't contain github.com" % self.url)
        
        if "version" in opts.keys():
            self.version = opts["version"]

        if "file" in opts.keys():
            self.file = opts["file"]

        if "prerelease" in opts.keys():
            self.prerelease = bool(opts["prerelease"])

        if "source" in opts.keys():
            self.source = bool(opts["source"])


    def update(self, update_info):
        # Report this package for cache statistics
        # GitHub release packages are cacheable if cache=True, editable if cache is not True
        is_cacheable = self.cache is True
        is_editable = self.cache is not True  # Could be cached but isn't
        update_info.report_package(cacheable=is_cacheable, editable=is_editable)

        pkg_dir = os.path.join(update_info.deps_dir, self.name)
        # Set here rather than relying on the caller: the resolver assigns the
        # same value before calling update(), but the planner below reads
        # pkg.path, and a provider should not depend on its caller for a path it
        # computes itself (mirrors package_git / package_http).
        self.path = pkg_dir.replace("\\", "/")

        # The planner owns the "does this need loading?" decision -- an empty
        # directory is not a loaded package (see load_plan.py).
        if update_info.get_load_planner().decide(self).is_resident:
            note("Skipping %s, since it is already loaded" % self.name)
            # Refresh the cache entry's last-referenced timestamp when this dep
            # is a cache symlink (no-op otherwise), so stale-GC sees it as used.
            update_info.get_cache_provider().note_reference(self)
            # Scan the already-unpacked tree for a nested ivpm.yaml so transitive
            # deps are processed (mirrors package_git.py).
            return ProjInfo.mkFromProj(pkg_dir)

        # Query release metadata
        rls_info, rls, file_url, forced_ext = self._resolve_release()
        # Get version from release tag for caching
        release_tag = rls.get("tag_name", "")
        self.resolved_version = release_tag

        # Try deps-source — resolved_version is set, so identity matching works
        if update_info.deps_source is not None:
            if update_info.try_deps_source(self):
                note("deps-source hit for %s" % self.name)
                return ProjInfo.mkFromProj(pkg_dir)

        # Check if caching is enabled. The helpers fetch/unpack into pkg_dir for
        # their side effects; we then scan the unpacked tree for a nested
        # ivpm.yaml below so the bundle's transitive deps are processed.
        if self.cache is True:
            self._update_with_cache(update_info, pkg_dir, file_url, forced_ext, release_tag)
        elif self.cache is False:
            self._update_no_cache_readonly(update_info, pkg_dir, file_url, forced_ext)
        else:
            self._update_normal(update_info, pkg_dir, file_url, forced_ext)

        return ProjInfo.mkFromProj(pkg_dir)

    def _repo_base_url(self):
        """Return the base GitHub API URL for this package's repo."""
        github_com_idx = self.url.find("github.com")
        return "https://api.github.com/repos/" + self.url[github_com_idx + len("github.com") + 1:]

    def _repo_web_url(self):
        """Return the base github.com *web* URL for this repo (no trailing slash).

        Used for the non-REST endpoints (releases.atom, the releases page,
        expanded_assets, and archive/refs/tags), none of which are subject to
        the api.github.com rate limit or require a token.
        """
        github_com_idx = self.url.find("github.com")
        return "https://github.com/" + self.url[github_com_idx + len("github.com") + 1:]

    def _github_headers(self):
        """Return headers for GitHub API requests, including auth token if available."""
        headers = {"Accept": "application/vnd.github+json"}
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        return headers

    def _fetch_tags(self):
        """Fetch tags from GitHub API and normalize them to release-like dicts."""
        tags_url = self._repo_base_url() + "/tags"
        resp = httpx.get(tags_url, headers=self._github_headers(), follow_redirects=True)
        if resp.status_code != 200:
            return []
        tags = json.loads(resp.content)
        # Normalize tags to look like release dicts so existing version-selection
        # logic can be reused.  Tags only provide source archives, no binary assets.
        normalized = []
        for t in tags:
            normalized.append({
                "tag_name": t["name"],
                "prerelease": False,
                "assets": [],
                "tarball_url": t.get("tarball_url"),
                "zipball_url": t.get("zipball_url"),
                "_is_tag": True,
            })
        return normalized

    def _resolve_release(self):
        """Resolve the release and asset to download.

        Prefers non-REST github.com endpoints (the releases.atom feed plus the
        release pages) so resolving a version neither consumes the
        api.github.com 60-requests/hour quota nor depends on a valid
        GITHUB_TOKEN.  Falls back to the REST API when the web path cannot
        resolve the request: an empty atom feed (tag-only repos), a version
        older than the ~10-entry atom window, a private repo, an undeterminable
        prerelease status, or any transport/parse failure.

        Returns:
            Tuple of (rls_info, rls, file_url, forced_ext)
        """
        try:
            result = self._resolve_release_web()
            if result is not None:
                return result
            _logger.debug("%s: web endpoints could not resolve '%s'; falling back to REST",
                          self.name, self.version)
        except Exception as e:
            _logger.debug("%s: web release resolution failed (%s); falling back to REST",
                          self.name, e)
        return self._resolve_release_rest()

    # --- Non-REST (github.com web) resolution --------------------------------

    def _resolve_release_web(self):
        """Resolve the release using non-REST github.com endpoints.

        Returns the same (rls_info, rls, file_url, forced_ext) tuple as the REST
        path, or None to signal the caller to fall back to REST (empty atom
        feed, no matching version within the atom window, or a prerelease status
        that could not be determined -- filtering on it would be unsafe).
        """
        index = self._fetch_release_index_web()
        if not index:
            return None

        if self.version == "latest":
            rls = None
            for r in index:
                if r["prerelease"] and not self.prerelease:
                    continue
                rls = r
                break
            if rls is None:
                return None
        else:
            rls = self._select_release_by_version(index)
            if rls is None:
                return None

        # Populate the chosen release with assets + source URLs, then reuse the
        # shared platform-aware asset selection.
        self._populate_assets_web(rls)
        _logger.debug("%s: resolved '%s' -> tag=%s via web endpoints (prerelease=%s, assets=%d)",
                      self.name, self.version, rls["tag_name"], rls["prerelease"], len(rls["assets"]))
        file_url, forced_ext = self._select_asset_from_release(rls)
        return [rls], rls, file_url, forced_ext

    def _fetch_release_index_web(self):
        """Build a newest-first list of {tag_name, prerelease} from the atom feed.

        The atom feed carries the ordered tag list but not the prerelease flag,
        so when prerelease filtering is in effect the flags are read from the
        releases HTML page.  Returns None if the feed is empty or the prerelease
        status can't be determined (caller should fall back to REST).
        """
        tags = self._fetch_tags_atom()
        if not tags:
            return None
        if self.prerelease:
            return [{"tag_name": t, "prerelease": False} for t in tags]

        flags = self._fetch_prerelease_flags_web()
        if flags is None:
            # Prerelease status undeterminable -> filtering would be unsafe.
            return None

        # releases.atom carries *tags*, not releases: protobuf's feed lists
        # 'v36-dev' and '<ver>-objectivec' tags that have no release behind them.
        # Defaulting an unknown tag to prerelease=False made the newest such tag
        # win 'latest', which has no assets -- so asset selection silently
        # degraded to the source archive. A tag the releases page does not know
        # about is not a release; drop it. Dropping every candidate leaves the
        # caller to fall back to REST, which is authoritative.
        return [{"tag_name": t, "prerelease": flags[t]} for t in tags if t in flags]

    def _fetch_tags_atom(self):
        """Return release tags newest-first from releases.atom, or [] if empty.

        Not subject to the api.github.com rate limit and needs no token.
        """
        url = self._repo_web_url() + "/releases.atom"
        resp = httpx.get(url, follow_redirects=True)
        if resp.status_code != 200:
            return []
        try:
            root = ET.fromstring(resp.content)
        except ET.ParseError:
            return []
        ns = {"a": "http://www.w3.org/2005/Atom"}
        tags = []
        for e in root.findall("a:entry", ns):
            idel = e.find("a:id", ns)
            if idel is None or not idel.text:
                continue
            # <id> looks like 'tag:github.com,2008:Repository/<repo-id>/<tag>'
            tag = idel.text.rsplit("/", 1)[-1]
            if tag:
                tags.append(tag)
        return tags

    def _fetch_prerelease_flags_web(self):
        """Parse the releases HTML page into a {tag: is_prerelease} map.

        The atom feed omits the prerelease flag; the releases page labels each
        release card 'Pre-release' or 'Latest'.  Returns the map, or None if the
        page is unavailable or no release cards were found (a parse failure, in
        which case the caller falls back to REST rather than risk mis-filtering).
        """
        url = self._repo_web_url() + "/releases"
        resp = httpx.get(url, follow_redirects=True)
        if resp.status_code != 200:
            return None
        html = resp.text
        # Each release card links to /releases/tag/<tag>; the 'Pre-release'
        # label (when present) sits within that card, before the next release's
        # tag link.  A card may repeat its own tag link, so extend each card to
        # the next occurrence of a *different* tag.
        matches = list(re.finditer(r'/releases/tag/([^"\s?]+)', html))
        if not matches:
            return None
        flags = {}
        n = len(matches)
        for i, m in enumerate(matches):
            tag = m.group(1)
            if tag in flags:
                continue
            seg_end = len(html)
            for j in range(i + 1, n):
                if matches[j].group(1) != tag:
                    seg_end = matches[j].start()
                    break
            flags[tag] = "Pre-release" in html[m.end():seg_end]
        return flags

    def _populate_assets_web(self, rls):
        """Fill a resolved release dict with binary assets and source URLs.

        Assets come from the release's expanded_assets HTML fragment; the source
        archive URLs are constructed directly (no API call needed).
        """
        tag = rls["tag_name"]
        rls["assets"] = self._fetch_assets_web(tag)
        rls["tarball_url"] = self._repo_web_url() + "/archive/refs/tags/" + tag + ".tar.gz"
        rls["zipball_url"] = self._repo_web_url() + "/archive/refs/tags/" + tag + ".zip"

    def _fetch_assets_web(self, tag):
        """Return [{name, browser_download_url}] for a tag via expanded_assets.

        This is the non-REST equivalent of the API's release 'assets' array.
        Returns [] when the release has no attached assets (source-only).
        """
        url = self._repo_web_url() + "/releases/expanded_assets/" + tag
        resp = httpx.get(url, follow_redirects=True)
        if resp.status_code != 200:
            return []
        assets = []
        seen = set()
        for m in re.finditer(r'href="([^"]*?/releases/download/[^"]+)"', resp.text):
            path = m.group(1)
            name = path.rsplit("/", 1)[-1]
            if name in seen:
                continue
            seen.add(name)
            assets.append({
                "name": name,
                "browser_download_url": "https://github.com" + path,
            })
        return assets

    # --- REST resolution (fallback) ------------------------------------------

    def _resolve_release_rest(self):
        """Resolve the release via the GitHub REST API (fallback path)."""
        releases_url = self._repo_base_url() + "/releases"
        rls_info_resp = httpx.get(releases_url, headers=self._github_headers(), follow_redirects=True)

        if rls_info_resp.status_code != 200:
            raise Exception("Failed to fetch release info: %d" % rls_info_resp.status_code)

        rls_info = json.loads(rls_info_resp.content)

        # Select release per version specification
        rls = None
        if self.version == "latest":
            for r in rls_info:
                if r["prerelease"] and not self.prerelease:
                    continue
                # Skip releases with no usable assets (no assets, or all with broken untagged URLs)
                if not self.source and not self._filter_valid_assets(r.get("assets", [])):
                    continue
                rls = r
                break
            if rls is None:
                # No formal releases — fall back to most recent tag
                tags = self._fetch_tags()
                if tags:
                    rls = tags[0]
                    rls_info = tags
                else:
                    raise Exception("Failed to find latest release (prerelease=%s)" % self.prerelease)
        else:
            _logger.debug("%s: searching %d releases for version '%s'",
                          self.name, len(rls_info), self.version)
            rls = self._select_release_by_version(rls_info)
            if rls is None:
                _logger.debug("%s: version '%s' not found in releases, falling back to tags",
                              self.name, self.version)
                # Not found in releases — try tags
                tags = self._fetch_tags()
                rls = self._select_release_by_version(tags)
                if rls is None:
                    raise Exception(f"No release or tag matches version spec '{self.version}'")
                _logger.debug("%s: matched version '%s' via tag (no binary assets available)",
                              self.name, self.version)
                rls_info = tags
            else:
                _logger.debug("%s: matched version '%s' as release tag=%s prerelease=%s assets=%d",
                              self.name, self.version, rls.get("tag_name",""),
                              rls.get("prerelease"), len(rls.get("assets", [])))

        file_url, forced_ext = self._select_asset_from_release(rls)
        return rls_info, rls, file_url, forced_ext

    # --- Shared asset selection ----------------------------------------------

    def _select_asset_from_release(self, rls):
        """Pick the file to download from a resolved release dict.

        Operates purely on the release's 'assets' list and source URLs, so it is
        shared by both the web and REST resolution paths.  Returns
        (file_url, forced_ext).
        """
        # Determine file to download
        file_url = None
        forced_ext = None

        assets = rls.get("assets", [])
        # Drop checksum/signature companion files (e.g. foo.tar.gz.sha256, foo.tar.gz.asc).
        # Their names embed the archive's platform tags, so the asset-selection heuristics
        # would otherwise treat them as downloadable binaries.
        assets = [a for a in assets if not self._is_checksum_or_sig(
            a.get("name") or os.path.basename(a.get("browser_download_url", "")))]
        if self.file is not None:
            # Filter assets to those whose name starts with the basename or matches it as a pattern
            filtered = [
                a for a in assets
                if (lambda nm: nm.startswith(self.file) or fnmatch.fnmatch(nm, self.file))(
                    a.get("name") or os.path.basename(a.get("browser_download_url", ""))
                )
            ]
            if not filtered:
                names = [a.get("name") or os.path.basename(a.get("browser_download_url", "")) for a in assets]
                raise Exception(f"No assets matching basename '{self.file}' found in release. Available assets: {', '.join(names)}")
            assets = filtered
            # An explicit `file:` that names exactly one asset is the answer,
            # whatever the name looks like. Platform-neutral data assets
            # (openroad-bin's openroad-pdk-sky130.tar.gz) carry no OS/arch
            # tag, so the binary heuristics below would otherwise fall back
            # to the release's *source* archive and silently install the
            # recipe repository instead of the asset.
            if len(assets) == 1 and not self.source and "browser_download_url" in assets[0]:
                return assets[0]["browser_download_url"], None

        # If source=true, skip binary detection and go straight to source
        has_binaries = self._has_binary_assets(assets) if not self.source else False
        if not has_binaries:
            file_url, forced_ext = self._choose_source_url(rls)
            if file_url is None:
                if len(assets) == 1 and "browser_download_url" in assets[0]:
                    file_url = assets[0]["browser_download_url"]
                else:
                    raise Exception("No suitable source artifact found")
        else:
            sysname, machine, glibc = self._get_system_info()
            norm_arch = self._normalize_arch(sysname, machine)

            selected = None
            if sysname == "linux":
                if glibc is None:
                    raise Exception("Cannot determine glibc version on Linux.")
                selected = self._select_linux_asset(assets, norm_arch, glibc)
                if selected is None:
                    found = []
                    for a in assets:
                        nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
                        tag = self._parse_manylinux(nm)
                        if tag is not None:
                            found.append(f"manylinux_{tag[0]}_{tag[1]}_{tag[2]}")
                    if not found:
                        names = [a.get("name") or os.path.basename(a.get("browser_download_url", "")) for a in assets]
                        raise Exception(f"No suitable Linux binary found for arch={norm_arch} glibc={glibc[0]}.{glibc[1]}. Available assets: {', '.join(names)}")
                    else:
                        raise Exception(f"No suitable Linux manylinux binary found for arch={norm_arch} glibc={glibc[0]}.{glibc[1]}. Available manylinux tags: {', '.join(sorted(set(found)))}")
            elif sysname == "darwin":
                selected = self._select_macos_asset(assets, norm_arch)
                if selected is None:
                    names = [a.get("name") or os.path.basename(a.get("browser_download_url", "")) for a in assets]
                    raise Exception(f"No suitable macOS binary found for arch={norm_arch}. Available assets: {', '.join(names)}")
            elif sysname == "windows":
                selected = self._select_windows_asset(assets, norm_arch)
                if selected is None:
                    names = [a.get("name") or os.path.basename(a.get("browser_download_url", "")) for a in assets]
                    raise Exception(f"No suitable Windows binary found for arch={norm_arch}. Available assets: {', '.join(names)}")
            else:
                raise Exception(f"Unsupported platform: {sysname}")

            file_url = selected["browser_download_url"]

        return file_url, forced_ext

    def _determine_src_type(self, file_url, forced_ext):
        """Record the archive extension of the selected asset, for unpacking.

        Writes ``archive_ext``, NOT ``src_type``: this package's source type is
        "gh-rls" and must stay that way. Overwriting it with ".tar.gz" dropped
        the entry out of the lock file's gh-rls branch, so the release tag and
        resolved version were never recorded.
        """
        if forced_ext is not None:
            ext = forced_ext
        else:
            ext = os.path.splitext(file_url)[1]
            if ext == "":
                ext = ".tar.gz"

        if ext == ".tgz":
            self.archive_ext = ".tar.gz"
        else:
            self.archive_ext = ext
            if self.archive_ext in [".gz", ".xz", ".bz2"]:
                pdot = file_url.rfind('.')
                pdot = file_url.rfind('.', 0, pdot - 1)
                self.archive_ext = file_url[pdot:]

    def _cache_version(self, release_tag, file_url):
        """Cache version identifying the asset that was selected.

        Keying on (tag, sysname, arch) was wrong: _select_linux_asset also
        chooses on glibc, and the distro-tagged path chooses on distro and
        version. So two Linux x86_64 machines -- one glibc 2.17, one 2.34 --
        select *different* assets and stored them under one key; with a shared
        cache (NFS, a CI cache volume) the first writer won and everyone else
        silently got a binary built against the wrong floor.

        Enumerating the inputs does not scale -- the key would need extending
        every time a selector consults something new. Digesting the selected
        asset URL identifies the output instead, and is stable under all of it.
        """
        return "%s_%s" % (
            release_tag,
            hashlib.sha256(file_url.encode()).hexdigest()[:12])

    def _update_with_cache(self, update_info, pkg_dir, file_url, forced_ext, release_tag):
        """Update using the cache."""
        note("loading package %s with cache" % self.name)

        version = self._cache_version(release_tag, file_url)

        provider = update_info.get_cache_provider()
        result = provider.lookup(self, version)

        if result.is_disabled:
            update_info.report_cache_unconfigured()
            return self._update_no_cache_readonly(update_info, pkg_dir, file_url, forced_ext)

        if result.is_hit:
            note("Cache hit for %s at version %s" % (self.name, version))
            provider.materialize(self, version)
            update_info.report_cache_hit()
            return

        note("Cache miss for %s - downloading" % self.name)
        update_info.report_cache_miss()

        # Unique staging on the cache filesystem, plus a unique scratch dir for
        # the asset itself: the download used to land at deps_dir/<asset name>,
        # which two packages releasing an identically-named asset shared, in
        # parallel, from one deps-dir.
        from ..cache_provider import (acquire_staging, discard_staging,
                                      staging_scratch)
        temp_dir = acquire_staging(provider, self, update_info.deps_dir)
        dl_dir = staging_scratch(temp_dir)

        self._determine_src_type(file_url, forced_ext)
        filename = os.path.basename(file_url)
        if forced_ext is not None and not filename.endswith(forced_ext):
            filename = filename + forced_ext
        try:
            os.makedirs(dl_dir)
            download_dst = os.path.join(dl_dir, filename)
            self._download_file(file_url, download_dst)
            self._install(download_dst, temp_dir)
        except BaseException:
            shutil.rmtree(dl_dir, ignore_errors=True)
            discard_staging(temp_dir)
            raise
        finally:
            shutil.rmtree(dl_dir, ignore_errors=True)

        provider.store(self, version, temp_dir)
        provider.materialize(self, version)

    def _update_no_cache_readonly(self, update_info, pkg_dir, file_url, forced_ext):
        """Download and make read-only (cache=False)."""
        note("loading package %s (no cache, read-only)" % self.name)

        self._update_normal(update_info, pkg_dir, file_url, forced_ext)
        self._make_readonly(pkg_dir)

    def _update_normal(self, update_info, pkg_dir, file_url, forced_ext):
        """Normal download without caching."""
        self._determine_src_type(file_url, forced_ext)

        filename = os.path.basename(file_url)
        if forced_ext is not None and not filename.endswith(forced_ext):
            filename = filename + forced_ext
        download_dst = os.path.join(update_info.deps_dir, filename)
        self._download_file(file_url, download_dst)

        self._install(download_dst, pkg_dir)
        os.unlink(download_dst)

    def _parse_version_tuple(self, v):
        """Parse a version string into a tuple of integer components for comparison.

        Deliberately *looser* than strict SemVer so real-world tag schemes work:

          * an optional leading 'v'/'V' is stripped;
          * leading zeros in numeric components are tolerated and parsed
            numerically (e.g. Verilator's '5.049' -> (5, 49)).  Strict SemVer
            forbids these, but they are an upstream convention we cannot change;
          * an arbitrary number of dot-separated components is accepted, so a
            trailing build/sequence stamp is kept and compared numerically
            (e.g. '5.049.27094495137' -> (5, 49, 27094495137)).  SemVer has no
            sortable field for such a stamp -- build metadata is ignored in
            precedence and a pre-release tail sorts *below* the release -- so we
            treat it as an ordinary trailing component instead;
          * a pre-release / build-metadata suffix ('-...' or '+...') is dropped
            before parsing, matching the prior release-core-only behavior.

        Parsing stops at the first non-numeric component.  Returns a tuple of
        ints, or None if there is no leading numeric component at all.  Partial
        specs (major-only or major.minor) are accepted so they can be used as
        prefix specifiers in version matching.

        Caveat of tolerating leading zeros: '5.049' and '5.49' parse equal -- the
        very ambiguity SemVer bans -- but it is harmless here (no repo publishes
        both) and lets a user pin either spelling.
        """
        s = (v or "").strip()
        if s[:1] in ("v", "V"):
            s = s[1:]
        # Keep only the numeric release core; drop any pre-release/build suffix.
        for sep in ("-", "+"):
            idx = s.find(sep)
            if idx != -1:
                s = s[:idx]
        parts = []
        for comp in s.split("."):
            try:
                parts.append(int(comp))
            except ValueError:
                # Stop at the first non-numeric component (e.g. a date-word or
                # a stray suffix); what precedes it is still a usable version.
                break
        return tuple(parts) if parts else None

    def _cmp_versions(self, a, b):
        la = len(a); lb = len(b)
        for i in range(max(la, lb)):
            ai = a[i] if i < la else 0
            bi = b[i] if i < lb else 0
            if ai != bi:
                return 1 if ai > bi else -1
        return 0

    def _select_release_by_version(self, releases):
        # When the user specifies an explicit version, prerelease status is irrelevant:
        # there can only be one release with a given tag, whether it is marked prerelease
        # or not.  Filtering it out would cause a silent fall-through to the tag list
        # which has no binary assets, resulting in an unintended source download.
        spec = self.version.strip()
        m = re.match(
            r'(>=|<=|>|<)\s*v?(' + _VERSION_COMP + r'(?:\.' + _VERSION_COMP + r'(?:\.' + _VERSION_COMP + r')?)?)$',
            spec
        )
        if m:
            op = m.group(1)
            tgt = self._parse_version_tuple(m.group(2))
            best = None
            for r in releases:
                rv = self._parse_version_tuple(r.get("tag_name",""))
                if rv is None:
                    continue
                if r.get("prerelease") and not self.prerelease:
                    continue
                c = self._cmp_versions(rv, tgt)
                ok = False
                if op == ">": ok = c > 0
                elif op == ">=": ok = c >= 0
                elif op == "<": ok = c < 0
                elif op == "<=": ok = c <= 0
                if not ok:
                    continue
                _logger.debug("Version range %s: candidate release %s (prerelease=%s)",
                              spec, r.get("tag_name",""), r.get("prerelease"))
                if op in (">", ">="):
                    best = r
                    break
                else: # < or <= : keep highest satisfying
                    if best is None:
                        best = r
                    else:
                        b_v = self._parse_version_tuple(best.get("tag_name",""))
                        if self._cmp_versions(rv, b_v) > 0:
                            best = r
            return best
        # Exact match (allow optional leading v)
        for r in releases:
            tag = r.get("tag_name","")
            if tag == spec or tag == f"v{spec}" or spec == tag.lstrip('v'):
                _logger.debug("Exact version match: found release %s (prerelease=%s)",
                              tag, r.get("prerelease"))
                return r
        tgt = self._parse_version_tuple(spec)
        if tgt:
            tgt_len = len(tgt)
            # GitHub releases are returned newest-first; take the first that matches
            # the spec as a semver prefix (e.g. "5.3" matches "5.3.4", "5.3.3", …
            # and returns the newest one).
            for r in releases:
                if r.get("prerelease") and not self.prerelease:
                    continue
                rv = self._parse_version_tuple(r.get("tag_name", ""))
                if rv is not None and len(rv) >= tgt_len and rv[:tgt_len] == tgt:
                    _logger.debug("Semver prefix match: spec=%s matched release %s (prerelease=%s)",
                                  spec, r.get("tag_name", ""), r.get("prerelease"))
                    return r
        return None

    # Helper methods for asset selection and platform detection

    def _normalize_arch(self, system, machine):
        # Deliberately OS-dependent, and deliberately NOT the same as
        # platform_info._normalize_arch (which answers 'arm64' everywhere).
        # This one feeds matching against release *filenames*, and those really
        # do say 'aarch64' on Linux and 'arm64' on macOS. ${{ivpm_arch}} is a
        # published fact about the machine; this is a spelling convention of
        # the assets being matched. Do not unify them.
        system = (system or "").lower()
        m = (machine or "").lower()
        if system == "linux":
            if m in ("x86_64", "amd64"):
                return "x86_64"
            if m in ("aarch64", "arm64"):
                return "aarch64"
            if m.startswith("armv7"):
                return "armv7l"
            return m
        elif system == "darwin":
            if m in ("arm64", "aarch64"):
                return "arm64"
            return "x86_64" if m in ("x86_64", "amd64") else m
        elif system == "windows":
            return "x86_64" if m in ("x86_64", "amd64") else m
        else:
            return m

    def _get_linux_distro_info(self):
        """
        Get Linux distribution information.
        Returns (distro_name, version_str) or (None, None) if unable to determine.

        Thin wrapper over the shared probe; the (None, None) unknown spelling
        is preserved because the asset selectors test for it.
        """
        pi = platform_info.probe()
        if pi.distro and pi.distro_version:
            return (pi.distro, pi.distro_version)
        return (None, None)

    def _get_system_info(self):
        """Return ``(sysname, machine, glibc_tuple)`` for asset selection.

        Thin wrapper over the shared probe, preserving this method's original
        return shape: ``sysname``/``machine`` are the *raw* platform strings
        (the selectors normalize them themselves via _normalize_arch), and
        ``glibc`` is a ``(major, minor)`` tuple or None.

        The probe establishes the libc *family* before trusting a version, so
        musl no longer masquerades as a very old glibc here: on musl this
        returns None, which is the honest answer for a glibc-floor comparison.
        """
        sysname = platform.system().lower()
        machine = platform.machine()
        glibc = None
        if sysname == "linux":
            pi = platform_info.probe()
            if pi.libc == "glibc" and pi.libc_version:
                parts = pi.libc_version.split(".")
                try:
                    major = int(parts[0]) if len(parts) > 0 else 0
                    minor = int(parts[1]) if len(parts) > 1 else 0
                    glibc = (major, minor)
                except ValueError:
                    glibc = None
        return sysname, machine, glibc

    def _parse_manylinux(self, name):
        """
        Parse manylinux tag from a filename.
        Returns (glibc_major, glibc_minor, arch) or None
        """
        n = (name or "").lower()
        m = re.search(r"manylinux_(\d+)_(\d+)[_-]([a-z0-9_]+)", n)
        if m:
            arch = m.group(3)
            if arch in ("x64", "amd64"):
                arch = "x86_64"
            elif arch in ("aarch_64", "arm64"):
                arch = "aarch64"
            return (int(m.group(1)), int(m.group(2)), arch)
        m = re.search(r"manylinux(1|2010|2014)_([a-z0-9_]+)", n)
        if m:
            legacy = m.group(1)
            arch = m.group(2)
            if legacy == "1":
                return (2, 5, arch)       # manylinux1 -> glibc 2.5
            elif legacy == "2010":
                return (2, 12, arch)      # manylinux2010 -> glibc 2.12
            elif legacy == "2014":
                return (2, 17, arch)      # manylinux2014 -> glibc 2.17
        return None

    def _parse_linux_os_specific(self, name):
        """
        Parse OS-specific Linux naming pattern (e.g., ubuntu-22.04-x86_64, ubuntu-24.04-aarch64).
        Returns (distro, version, arch) or None if not an OS-specific binary.
        """
        n = (name or "").lower()
        # Match patterns like: ubuntu-22.04-x86_64, ubuntu-24.04-aarch64, debian-11-x86_64
        m = re.search(r"(ubuntu|debian|fedora|centos|rhel|alpine)[_-](\d+(?:\.\d+)?)[_-]([a-z0-9_]+)", n)
        if m:
            distro = m.group(1)
            version = m.group(2)
            arch = m.group(3)
            # Normalize arch names
            if arch in ("x86_64", "amd64"):
                arch = "x86_64"
            elif arch in ("aarch_64", "aarch64", "arm64"):
                arch = "aarch64"
            elif arch.startswith("armv7"):
                arch = "armv7l"
            return (distro, version, arch)
        return None

    # Arch tokens recognized anywhere in the part of an asset name that follows
    # `linux`. Longest-first within each family so `aarch_64` wins over a
    # prefix match, and bounded by non-alphanumerics so `x64` does not match
    # inside a longer word.
    _LINUX_ARCH_TOKEN_RE = re.compile(
        r"(?<![a-z0-9])"
        r"(x86_64|amd64|x64|aarch_64|aarch64|arm64|armv7l|armv7)"
        r"(?![a-z0-9])"
    )

    def _parse_linux_generic(self, name):
        """
        Parse generic Linux naming pattern (e.g., protobuf style: protoc-33.2-linux-x86_64.zip).
        Returns arch or None if not a Linux binary.

        The arch is not necessarily the token immediately after `linux`: a
        `linux-<flavor>-<arch>` name such as Verible's
        `verible-v0.0-4294-gc1d8f5e8-linux-static-x86_64.tar.gz` puts a build
        flavor in between. Scan the whole tail for a known arch token and only
        fall back to "first token wins" for an arch we have no alias for
        (ppc64le, riscv64, ...), which is the historical behavior.
        """
        n = (name or "").lower()
        # Match patterns like: linux-x86_64, linux-aarch64, linux_x86_64,
        # linux-static-x86_64, linux-musl-arm64, etc.
        m = re.search(r"linux[_-]([a-z0-9_.-]+)", n)
        if m is None:
            return None
        tail = m.group(1)
        am = self._LINUX_ARCH_TOKEN_RE.search(tail)
        if am is not None:
            arch = am.group(1)
            if arch in ("x86_64", "amd64", "x64"):
                return "x86_64"
            elif arch in ("aarch_64", "aarch64", "arm64"):
                return "aarch64"
            elif arch.startswith("armv7"):
                return "armv7l"
            return arch
        first = re.match(r"[a-z0-9_]+", tail)
        return first.group(0) if first else None

    def _select_linux_asset(self, assets, arch, glibc):
        # First, check if there are OS-specific assets
        os_specific_assets = []
        for a in assets:
            nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
            parsed = self._parse_linux_os_specific(nm)
            if parsed is not None:
                os_specific_assets.append((parsed, a))
        
        # If OS-specific packages exist, we must find a matching one (when source=false)
        if os_specific_assets:
            distro, distro_ver = self._get_linux_distro_info()
            if distro is None or distro_ver is None:
                # Can't determine distro, list available OS-specific packages
                available = []
                for (d, v, a), _ in os_specific_assets:
                    available.append(f"{d}-{v}-{a}")
                raise Exception(
                    f"OS-specific packages found but unable to determine Linux distribution. "
                    f"Available: {', '.join(sorted(set(available)))}. "
                    f"Consider setting source=true to download source instead."
                )
            
            # Try to find exact match
            for (pkg_distro, pkg_ver, pkg_arch), asset in os_specific_assets:
                if pkg_distro == distro and pkg_ver == distro_ver and pkg_arch == arch:
                    return asset
            
            # No exact match found - report available options
            available = []
            for (d, v, a), _ in os_specific_assets:
                available.append(f"{d}-{v}-{a}")
            raise Exception(
                f"No OS-specific package found for {distro}-{distro_ver}-{arch}. "
                f"Available: {', '.join(sorted(set(available)))}. "
                f"Consider setting source=true to download source instead."
            )
        
        # No OS-specific assets, try manylinux-tagged assets (preferred for glibc compatibility)
        candidates = []
        for a in assets:
            nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
            tag = self._parse_manylinux(nm)
            if tag is None:
                continue
            if tag[2] != arch:
                continue
            ver = (tag[0], tag[1])
            candidates.append((ver, a))
        if candidates:
            eligible = [(ver, a) for (ver, a) in candidates if ver <= glibc]
            if eligible:
                eligible.sort(key=lambda x: x[0])
                return eligible[-1][1]
        
        # Fallback: try generic Linux naming pattern (e.g., protobuf style)
        for a in assets:
            nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
            parsed_arch = self._parse_linux_generic(nm)
            if parsed_arch == arch:
                return a
        
        return None

    def _select_macos_asset(self, assets, arch):
        # Minimal heuristic: look for mac-related tags and arch token
        keys = ("macos", "darwin", "osx")
        for a in assets:
            nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
            if any(k in nm for k in keys):
                if arch in nm or (arch == "arm64" and "aarch64" in nm) or (arch == "x86_64" and "amd64" in nm):
                    return a
        # Fallback: any mac-related asset
        for a in assets:
            nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
            if any(k in nm for k in keys):
                return a
        return None

    def _select_windows_asset(self, assets, arch):
        keys = ("windows", "win64", "win32", "win")
        arch_aliases = [arch]
        if arch == "x86_64":
            arch_aliases += ["amd64"]
        for a in assets:
            nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
            if any(k in nm for k in keys) and any(alias in nm for alias in arch_aliases):
                return a
        # Fallback to any windows asset
        for a in assets:
            nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
            if any(k in nm for k in keys):
                return a
        return None

    def _has_binary_assets(self, assets):
        for a in assets:
            nm = (a.get("name") or os.path.basename(a.get("browser_download_url", ""))).lower()
            if self._parse_linux_os_specific(nm) is not None:
                return True
            if self._parse_manylinux(nm) is not None:
                return True
            if self._parse_linux_generic(nm) is not None:
                return True
            if any(k in nm for k in ("macos", "darwin", "osx", "windows", "win64", "win32", "win")):
                return True
        return False

    # Extensions used for checksum/signature companion files that sit alongside
    # the real release archives and must never be selected for download/unpack.
    _CHECKSUM_SIG_EXTS = (
        ".sha256", ".sha512", ".sha1", ".sha", ".md5",
        ".asc", ".sig", ".sign", ".pem", ".minisig", ".cert",
    )

    def _is_checksum_or_sig(self, name):
        """Return True if the asset name is a checksum or signature companion file."""
        n = (name or "").lower()
        return n.endswith(self._CHECKSUM_SIG_EXTS)

    def _filter_valid_assets(self, assets):
        """Filter out assets with broken untagged URLs (draft artifacts that weren't re-published)."""
        return [a for a in assets if "untagged-" not in a.get("browser_download_url", "")]

    def _choose_source_url(self, rls):
        """Return (url, forced_ext) for the source archive of a release, or (None, None)."""
        # Prefer tarball over zipball
        tarball = rls.get("tarball_url")
        if tarball:
            return tarball, ".tar.gz"
        zipball = rls.get("zipball_url")
        if zipball:
            return zipball, ".zip"
        return None, None

    @staticmethod
    def create(name, opts, si) -> 'PackageGhRls':
        pkg = PackageGhRls(name)
        pkg.process_options(opts, si)
        return pkg

    @classmethod
    def source_info(cls):
        from ..show.info_types import PkgSourceInfo, ParamInfo
        return PkgSourceInfo(
            name="gh-rls",
            description="GitHub Release — downloads a release asset (binary or source archive)",
            params=[
                ParamInfo("url", "GitHub repository URL (must contain github.com)", required=True, type_hint="url"),
                ParamInfo("version", "Release version specifier, e.g. '>=1.0' or 'latest' (default: 'latest')"),
                ParamInfo("file", "Glob pattern to select a specific release asset; defaults to platform-appropriate archive"),
                ParamInfo("prerelease", "Include pre-release releases when resolving 'latest' (default: false)", type_hint="bool"),
                ParamInfo("source", "Force download of source archive instead of binary asset (default: false)", type_hint="bool"),
                ParamInfo("cache", "Cache this release (true=shared cache+symlink, false=no cache)", type_hint="bool"),
            ],
            notes=(
                "IVPM resolves the matching release from GitHub's public web endpoints "
                "(the releases.atom feed and release pages), then selects a "
                "platform-appropriate asset automatically if 'file:' is not set.  These "
                "endpoints need no account and are not subject to the REST API rate limit.  "
                "IVPM falls back to the REST API (github.com/repos/.../releases) only when "
                "the web path can't resolve the request -- e.g. a private repo or a version "
                "older than the recent-releases window; set GITHUB_TOKEN to raise the rate "
                "limit or reach private repos on that fallback path."
            ),
        )
