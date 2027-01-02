"""
Written by Aqib-Al-Mohiuddin
Written as part of a Research Assistant project at Swinburne University of Technology, Sarawak.

Everything that talks to the outside world for the map updater: the list of Protomaps daily builds, the official
`pmtiles` command line tool (found, or downloaded once from GitHub), and the three things it is used for here:
size estimate (--dry-run), extract, and check. Only the Python standard library is used.
"""
import json
import os
import platform
import re
import shutil
import subprocess
import tarfile
import urllib.error
import urllib.request
import zipfile

BUILDS_INDEX = "https://build-metadata.protomaps.dev/builds.json"
BUILD_BASE = "https://build.protomaps.com/"
PMTILES_RELEASES = "https://github.com/protomaps/go-pmtiles/releases"
PMTILES_FALLBACK_VERSION = "1.31.0"        # tested version, used when GitHub's "latest" cannot be read
USER_AGENT = "riverguard-map-update/2.0"
UNITS = {"B": 1, "KB": 1e3, "MB": 1e6, "GB": 1e9, "TB": 1e12}


class Offline(Exception):
    """The internet could not be reached. Nothing was changed."""


def log(msg):
    print(f"[map] {msg}", flush=True)


def http_get(url, timeout=30, binary=False):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{url} answered {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Offline(f"cannot reach {url} ({e})") from e
    return data if binary else data.decode("utf-8")


def latest_build(pinned=None):
    """The newest daily build: {'key': '20261231.pmtiles', 'uploaded': ..., 'version': ...}."""
    builds = json.loads(http_get(BUILDS_INDEX))
    if pinned:
        key = pinned if pinned.endswith(".pmtiles") else pinned + ".pmtiles"
        for b in builds:
            if b["key"] == key:
                return b
        raise RuntimeError(f"build {key} is not in the list (only recent builds are kept)")
    return max(builds, key=lambda b: b["uploaded"])


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def find_cli(bin_dir):
    """pmtiles from PATH, else bin_dir, else downloaded into bin_dir (once)."""
    exe = "pmtiles.exe" if os.name == "nt" else "pmtiles"
    for candidate in (shutil.which("pmtiles"), os.path.join(bin_dir, exe)):
        if candidate and os.path.isfile(candidate):
            return candidate
    return download_cli(os.path.join(bin_dir, exe))


def _release_version():
    class NoFollow(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoFollow)
    try:
        opener.open(urllib.request.Request(PMTILES_RELEASES + "/latest", headers={"User-Agent": USER_AGENT}), timeout=20)
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location", "")
        if "/tag/v" in loc:
            return loc.rsplit("/tag/v", 1)[1].strip()
    except OSError:
        pass
    return PMTILES_FALLBACK_VERSION


def download_cli(target):
    system = {"Windows": "Windows", "Darwin": "Darwin", "Linux": "Linux"}.get(platform.system())
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x86_64"
    if not system:
        raise RuntimeError("unsupported system for the pmtiles tool; install it from " + PMTILES_RELEASES)
    version = _release_version()
    ext = "zip" if system == "Windows" else "tar.gz"
    url = f"{PMTILES_RELEASES}/download/v{version}/go-pmtiles_{version}_{system}_{arch}.{ext}"
    log(f"downloading the pmtiles tool {version} (one time) ...")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    archive = target + ".download"
    with open(archive, "wb") as f:
        f.write(http_get(url, timeout=120, binary=True))
    name = os.path.basename(target)
    if os.path.exists(target):
        os.remove(target)
    try:
        if ext == "zip":
            with zipfile.ZipFile(archive) as z, z.open(name) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
        else:
            with tarfile.open(archive) as t, t.extractfile(t.getmember(name)) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    finally:
        os.remove(archive)
    os.chmod(target, 0o755)
    return target


def _bbox_arg(box):
    return "--bbox=" + ",".join(str(v) for v in box)


def estimate(cli, build_key, box, minzoom, maxzoom):
    """Size in bytes the extract would have, from pmtiles' own --dry-run (reads only the directory, no tiles)."""
    cmd = [cli, "extract", BUILD_BASE + build_key, os.devnull, _bbox_arg(box),
           f"--minzoom={minzoom}", f"--maxzoom={maxzoom}", "--dry-run"]
    result = run(cmd)
    text = result.stdout + result.stderr
    m = re.search(r"archive size of ([\d.]+) ?([KMGT]?B)", text, re.I)
    if result.returncode != 0 or not m:
        if re.search(r"dial|lookup|timeout|connection|no such host", text, re.I):
            raise Offline("the estimate could not reach the map server")
        last = text.strip().splitlines()[-1][:200] if text.strip() else "no output"
        raise RuntimeError("pmtiles could not estimate this area: " + last)
    return int(float(m.group(1)) * UNITS[m.group(2).upper()])


def extract(cli, build_key, box, minzoom, maxzoom, dest):
    """Cut one rectangle and zoom range out of the planet build into `dest`."""
    cmd = [cli, "extract", BUILD_BASE + build_key, dest, _bbox_arg(box),
           f"--minzoom={minzoom}", f"--maxzoom={maxzoom}", "--quiet"]
    result = run(cmd)
    if result.returncode != 0:
        if os.path.exists(dest):
            os.remove(dest)
        raise Offline("the extraction did not finish (usually the connection dropped)")


def verify(cli, path):
    """The new file must be a readable PMTiles archive with tiles in it. Returns its metadata dict."""
    if not os.path.isfile(path) or os.path.getsize(path) < 512:
        raise RuntimeError("the extracted map is missing or empty")
    with open(path, "rb") as f:
        if f.read(7) != b"PMTiles":
            raise RuntimeError("the extracted file is not a PMTiles archive")
    shown = run([cli, "show", path])
    if shown.returncode != 0:
        raise RuntimeError("pmtiles could not read the extracted map: " + shown.stderr.strip())
    meta = run([cli, "show", path, "--metadata"])
    try:
        return json.loads(meta.stdout) if meta.returncode == 0 else {}
    except ValueError:
        return {}
