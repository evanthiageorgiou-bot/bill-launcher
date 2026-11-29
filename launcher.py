#!/usr/bin/env python3
"""
Bill Launcher — a modern offline (cracked) Minecraft launcher for Linux.

Features
  * Modern dark UI (Play / Installations / Settings)
  * Offline accounts (cracked mode), no Microsoft login required
  * Auto-downloads client, libraries, natives, assets and Mojang Java runtimes
  * Supports modern (arguments) and legacy (minecraftArguments) version JSON,
    releases 1.0 ... 26.x, snapshots, old alpha/beta
  * SHA1-verified, resumable, concurrent downloads with cancel support
  * Custom JVM args, memory, resolution, game directory

Run:  python3 launcher.py
Self-test (no UI):  python3 launcher.py --selftest [--version 1.8.9] [--launch] [--dry]
"""

import hashlib
import json
import lzma
import os
import platform
import queue
import shutil
import struct
import subprocess
import sys
import threading
import time
import traceback
import uuid
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib import error as urlerr
from urllib import request as urlreq

APP_NAME = "Bill Launcher"
APP_VERSION = "1.0.0"
if getattr(sys, "frozen", False):
    APP_DIR = os.path.join(os.path.expanduser("~"), "MinecraftLauncher")   # writable data
    RES_DIR = sys._MEIPASS                                                  # bundled files
else:
    APP_DIR = RES_DIR = os.path.dirname(os.path.abspath(__file__))
os.makedirs(APP_DIR, exist_ok=True)
USER_AGENT = f"BillLauncher/{APP_VERSION} (Linux)"

MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
JAVA_RUNTIMES_URL = "https://launchermeta.mojang.com/v1/products/java-runtime/2ec0cc96c44e5a76b9c8b7c39df7210883d12871/all.json"
ASSET_BASE = "https://resources.download.minecraft.net"

# ---------------------------------------------------------------- utilities


class Cancelled(Exception):
    pass


def log_error(msg, exc=None):
    try:
        os.makedirs(os.path.join(APP_DIR, "logs"), exist_ok=True)
        with open(os.path.join(APP_DIR, "logs", "launcher-error.log"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
            if exc is not None:
                f.write("".join(traceback.format_exception(exc)) + "\n")
    except Exception:
        pass


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def file_sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_file(path, sha1, size=None):
    if not path or not os.path.isfile(path):
        return False
    if size is not None:
        try:
            if os.path.getsize(path) != size:
                return False
        except OSError:
            return False
    if sha1:
        try:
            return file_sha1(path) == sha1
        except OSError:
            return False
    return True


def human_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0
    return "%d B" % n


# ---------------------------------------------------------------- networking


def http_get(url, timeout=30, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urlreq.Request(url, headers={"User-Agent": USER_AGENT})
            with urlreq.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.0 + attempt * 1.5)
    raise RuntimeError("GET %s failed: %s" % (url, last))


def download_file(url, dest, expected_sha=None, cancel=None, progress=None, timeout=60):
    """Download url to dest with sha1 verification. progress(delta_bytes)."""
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    tmp = dest + ".part"
    last = None
    for attempt in range(4):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        try:
            req = urlreq.Request(url, headers={"User-Agent": USER_AGENT})
            h = hashlib.sha1()
            with urlreq.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as f:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise Cancelled()
                    chunk = resp.read(1 << 18)
                    if not chunk:
                        break
                    f.write(chunk)
                    h.update(chunk)
                    if progress:
                        progress(len(chunk))
            sha = h.hexdigest()
            if expected_sha and sha != expected_sha:
                raise IOError("sha1 mismatch for %s (%s != %s)" % (url, sha, expected_sha))
            os.replace(tmp, dest)
            return True
        except Cancelled:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.0 + attempt * 2.0)
    raise RuntimeError("download %s failed: %s" % (url, last))


class ProgressTracker:
    """Aggregates byte/file progress across worker threads."""

    def __init__(self, total_files, total_bytes, report, cancel, min_interval=0.12):
        self.lock = threading.Lock()
        self.total_files = total_files
        self.total_bytes = total_bytes
        self.done_files = 0
        self.done_bytes = 0
        self.report = report
        self.cancel = cancel
        self.min_interval = min_interval
        self.last_report = 0.0

    def on_bytes(self, delta):
        with self.lock:
            self.done_bytes += delta
            self._maybe(True)

    def on_file_done(self):
        with self.lock:
            self.done_files += 1
            self._maybe(True)

    def flush(self):
        self._maybe(True)

    def _maybe(self, force=False):
        now = time.time()
        if force or (now - self.last_report) >= self.min_interval:
            self.last_report = now
            try:
                self.report(self.done_bytes, self.total_bytes, self.done_files, self.total_files)
            except Exception:  # noqa: BLE001
                pass

    def snapshot(self):
        with self.lock:
            return self.done_bytes, self.total_bytes, self.done_files, self.total_files


def run_jobs(jobs, tracker, cancel, workers=8, desc="Downloading"):
    """jobs: list of dicts {url, dest, sha1, size, lzma_raw(optional)}.
    Skips already-verified files. Raises on failure/cancel."""
    todo = []
    for job in jobs:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if verify_file(job["dest"], job.get("sha1"), job.get("size")):
            tracker.done_bytes += job.get("size", 0)
            tracker.done_files += 1
        else:
            todo.append(job)
    tracker.flush()
    if not todo:
        return
    errors = []

    def work(job):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        if job.get("lzma_raw"):
            blob = http_get(job["url"], timeout=60, retries=3)
            data = lzma.decompress(blob)
            if hashlib.sha1(data).hexdigest() != job["lzma_raw"]:
                raise IOError("lzma sha mismatch: %s" % job["url"])
            os.makedirs(os.path.dirname(job["dest"]) or ".", exist_ok=True)
            with open(job["dest"], "wb") as f:
                f.write(data)
            tracker.on_bytes(len(data))
            tracker.on_file_done()
            return
        download_file(
            job["url"], job["dest"], job.get("sha1"),
            cancel=cancel, progress=tracker.on_bytes,
        )
        if job.get("sha1") and not verify_file(job["dest"], job["sha1"]):
            raise IOError("post-download sha mismatch: %s" % job["dest"])
        tracker.on_file_done()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(work, j): j for j in todo}
        try:
            for fut in as_completed(futures):
                job = futures[fut]
                try:
                    fut.result()
                except Cancelled:
                    raise
                except Exception as e:  # noqa: BLE001
                    errors.append("%s: %s" % (job["url"], e))
        except Cancelled:
            for f in futures:
                f.cancel()
            raise
    if errors:
        raise RuntimeError("%s failed for %d file(s). First: %s" % (desc, len(errors), errors[0]))


# ---------------------------------------------------------------- version data


def os_name():
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "darwin":
        return "osx"
    if os.name == "nt":
        return "windows"
    return "linux"


def arch_name():
    m = platform.machine().lower()
    if m in ("amd64", "x86_64", "x64"):
        return "x86_64"
    if m in ("i386", "i486", "i586", "i686", "x86"):
        return "x86"
    if m in ("aarch64", "arm64"):
        return "arm64"
    return m


def eval_rules(rules, features=None):
    """Mojang rule evaluation: last matching rule wins; default disallowed."""
    if not rules:
        return True
    allowed = False
    for rule in rules:
        ok = True
        os_spec = rule.get("os")
        if os_spec:
            if "name" in os_spec and os_spec["name"] != os_name():
                ok = False
            if "arch" in os_spec and os_spec["arch"] != arch_name():
                ok = False
        feats = rule.get("features")
        if feats:
            for k, v in feats.items():
                if not features or features.get(k) != v:
                    ok = False
        if ok:
            allowed = rule.get("action") == "allow"
    return allowed


def maven_path(name, ext="jar"):
    parts = name.split(":")
    group, artifact, version = parts[0], parts[1], parts[2]
    classifier = parts[3] if len(parts) > 3 else None
    tail = artifact + "-" + version + (("-%s" % classifier) if classifier else "") + "." + ext
    return "%s/%s/%s/%s" % (group.replace(".", "/"), artifact, version, tail)


class VersionInfo:
    """Parsed version JSON with prepared download jobs."""

    def __init__(self, version_id, data, root):
        self.id = version_id
        self.data = data
        self.root = root
        self.versions_dir = os.path.join(root, "versions", version_id)
        self.jar_path = os.path.join(self.versions_dir, "%s.jar" % version_id)
        self.json_path = os.path.join(self.versions_dir, "%s.json" % version_id)
        self.natives_dir = os.path.join(self.versions_dir, "natives")
        self.libraries_dir = os.path.join(root, "libraries")
        self.assets_dir = os.path.join(root, "assets")
        self.main_class = data.get("mainClass", "net.minecraft.client.main.Main")
        self.java_version = data.get("javaVersion", {}) or {}

    def asset_index_id(self):
        ai = self.data.get("assetIndex") or {}
        return ai.get("id", "legacy")

    def prepare_jobs(self, features=None):
        """Returns (jobs, asset_meta, natives_jars) prepared from version JSON."""
        jobs = []
        data = self.data
        features = features or {}

        # client jar
        client = (data.get("downloads") or {}).get("client")
        if client:
            jobs.append({
                "url": client["url"], "dest": self.jar_path,
                "sha1": client.get("sha1"), "size": client.get("size"),
                "label": "client",
            })
        else:
            jobs.append({
                "url": "https://s3.amazonaws.com/Minecraft.Download/versions/%s/%s.jar" % (self.id, self.id),
                "dest": self.jar_path, "sha1": None, "size": None, "label": "client",
            })

        # logging config
        logging_cfg = (data.get("logging") or {}).get("client")
        if logging_cfg:
            f = logging_cfg.get("file") or {}
            if f.get("url"):
                jobs.append({
                    "url": f["url"],
                    "dest": os.path.join(self.assets_dir, "log_configs", f.get("id", "client.xml")),
                    "sha1": f.get("sha1"), "size": f.get("size"), "label": "log4j",
                })

        # libraries
        lib_jobs = []
        native_jobs = []
        for lib in data.get("libraries", []):
            if not eval_rules(lib.get("rules"), features):
                continue
            dl = lib.get("downloads") or {}
            art = dl.get("artifact")
            if art and art.get("url"):
                dest = os.path.join(self.libraries_dir, art.get("path") or maven_path(lib.get("name", "x:y:z")))
                lib_jobs.append({"url": art["url"], "dest": dest, "sha1": art.get("sha1"),
                                 "size": art.get("size"), "label": "lib"})
            classifiers = dl.get("classifiers") or {}
            native_key = ((lib.get("natives") or {}).get(os_name()))
            if native_key and native_key in classifiers:
                c = classifiers[native_key]
                dest = os.path.join(self.libraries_dir, c.get("path") or "")
                native_jobs.append({"url": c["url"], "dest": dest, "sha1": c.get("sha1"),
                                    "size": c.get("size"), "label": "natives"})
            elif not art and lib.get("name"):
                base = (lib.get("url") or "https://libraries.minecraft.net/").rstrip("/") + "/"
                if not base.endswith(".jar"):
                    dest = os.path.join(self.libraries_dir, maven_path(lib["name"]))
                    lib_jobs.append({"url": base + maven_path(lib["name"]), "dest": dest,
                                     "sha1": None, "size": None, "label": "lib"})
        jobs.extend(lib_jobs)
        jobs.extend(native_jobs)

        # assets
        asset_meta = {"virtual": False, "map_to_resources": False, "id": self.asset_index_id()}
        ai = data.get("assetIndex")
        if ai and ai.get("url"):
            idx_bytes = http_get(ai["url"], timeout=60)
            idx_path = os.path.join(self.assets_dir, "indexes", "%s.json" % asset_meta["id"])
            os.makedirs(os.path.dirname(idx_path), exist_ok=True)
            with open(idx_path, "wb") as f:
                f.write(idx_bytes)
            idx = json.loads(idx_bytes.decode("utf-8", "replace"))
            asset_meta["virtual"] = bool(idx.get("virtual"))
            asset_meta["map_to_resources"] = bool(idx.get("map_to_resources"))
            objects = idx.get("objects") or {}
            seen = set()
            for name, obj in objects.items():
                h = obj.get("hash")
                if not h or h in seen:
                    continue
                seen.add(h)
                jobs.append({
                    "url": "%s/%s/%s" % (ASSET_BASE, h[:2], h),
                    "dest": os.path.join(self.assets_dir, "objects", h[:2], h),
                    "sha1": h, "size": obj.get("size"), "label": "asset",
                })
        return jobs, asset_meta, native_jobs


class VersionManager:
    def __init__(self):
        self._manifest = None
        self._manifest_time = 0
        self._cache = {}

    def manifest(self, max_age=300):
        now = time.time()
        if self._manifest is None or now - self._manifest_time > max_age:
            raw = http_get(MANIFEST_URL, timeout=30)
            self._manifest = json.loads(raw.decode("utf-8", "replace"))
            self._manifest_time = now
        return self._manifest

    def versions(self):
        return self.manifest().get("versions", [])

    def find(self, version_id):
        for v in self.versions():
            if v["id"] == version_id:
                return v
        return None

    def version_data(self, version_id, root):
        """Fetch (or load cached) version JSON; also persists it under root."""
        if version_id in self._cache:
            return self._cache[version_id]
        meta = self.find(version_id)
        if not meta:
            raise RuntimeError("Unknown version: %s" % version_id)
        data = json.loads(http_get(meta["url"], timeout=30).decode("utf-8", "replace"))
        vdir = os.path.join(root, "versions", version_id)
        os.makedirs(vdir, exist_ok=True)
        write_json(os.path.join(vdir, "%s.json" % version_id), data)
        self._cache[version_id] = data
        return data

    def get(self, version_id, root):
        data = self.version_data(version_id, root)
        return VersionInfo(version_id, data, root)


# ---------------------------------------------------------------- java runtime


class JavaRuntime:
    """Downloads Mojang's official Java runtimes (jre-legacy 8, gamma 17, delta 21, epsilon 25)."""

    def __init__(self, root):
        self.root = root
        self.runtimes_dir = os.path.join(root, "runtimes")

    def _manifest_list(self):
        raw = http_get(JAVA_RUNTIMES_URL, timeout=30)
        data = json.loads(raw.decode("utf-8", "replace"))
        key = os_name()
        if key == "windows":
            key = {"x86_64": "windows-x64", "x86": "windows-x86",
                   "arm64": "windows-arm64"}.get(arch_name(), "windows-x64")
        elif key == "osx":
            key = "mac-os-arm64" if arch_name() == "arm64" else "mac-os"
        if key not in data:
            raise RuntimeError("No Java runtime list for %s" % key)
        return data[key]

    def component_entry(self, component):
        entries = self._manifest_list().get(component) or []
        if not entries:
            raise RuntimeError("No runtime available for component %s" % component)
        return entries[0]

    def ensure(self, component, report=None, cancel=None):
        """Downloads the component if missing. Returns path to bin/java."""
        if not component:
            return None
        base = os.path.join(self.runtimes_dir, component)
        os.makedirs(base, exist_ok=True)
        marker_path = os.path.join(base, ".installed")

        entry = self.component_entry(component)
        version_name = (entry.get("version") or {}).get("name", "unknown")

        marker = read_json(marker_path)
        if marker and marker.get("version") == version_name:
            java = self.find_java(base)
            if java:
                return java

        report and report("Downloading Java runtime %s (%s)..." % (component, version_name))
        m = entry["manifest"]
        mdata = json.loads(http_get(m["url"], timeout=30).decode("utf-8", "replace"))
        files = mdata.get("files") or {}
        jobs = []
        exec_files = []
        dirs = []
        links = []
        total_bytes = 0
        for rel, fentry in files.items():
            ftype = fentry.get("type")
            if ftype == "file":
                dls = fentry.get("downloads") or {}
                lz = dls.get("lzma")
                raw = dls.get("raw")
                dest = os.path.join(base, rel)
                if lz and lz.get("url"):
                    jobs.append({"url": lz["url"], "dest": dest, "sha1": None, "size": lz.get("size"),
                                 "lzma_raw": raw.get("sha1") if raw else None, "label": "java"})
                    total_bytes += lz.get("size") or 0
                elif raw and raw.get("url"):
                    jobs.append({"url": raw["url"], "dest": dest, "sha1": raw.get("sha1"),
                                 "size": raw.get("size"), "label": "java"})
                    total_bytes += raw.get("size") or 0
                if fentry.get("executable"):
                    exec_files.append(dest)
            elif ftype == "directory":
                dirs.append(os.path.join(base, rel))
            elif ftype == "link":
                target = fentry.get("target")
                if target:
                    links.append((os.path.join(base, rel), target))
        for d in dirs:
            os.makedirs(d, exist_ok=True)

        tracker = ProgressTracker(len(jobs), total_bytes,
                                  lambda db, tb, df, tf: report and report(
                                      "Java runtime: %s / %s" % (human_size(db), human_size(tb or 1)),
                                      db, tb, df, tf),
                                  cancel)
        run_jobs(jobs, tracker, cancel, workers=10, desc="Java runtime download")

        for dest in exec_files:
            try:
                os.chmod(dest, 0o755)
            except OSError:
                pass
        for link, target in links:
            try:
                if not os.path.lexists(link):
                    os.symlink(target, link)
            except OSError:
                pass

        write_json(marker_path, {"version": version_name, "component": component,
                                 "installed": time.time()})
        java = self.find_java(base)
        if not java:
            raise RuntimeError("Java binary not found after runtime install (%s)" % component)
        return java

    @staticmethod
    def find_java(base):
        candidates = [
            os.path.join(base, "bin", "java"),
            os.path.join(base, "bin", "java.exe"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                try:
                    os.chmod(c, 0o755)
                except OSError:
                    pass
                return c
        # some packages nest the jre one level deep
        for dirpath, dirnames, filenames in os.walk(base):
            if os.path.basename(dirpath) == "bin":
                for exe in ("java", "java.exe"):
                    if exe in filenames:
                        return os.path.join(dirpath, exe)
        return None

    def java_version_string(self, java_bin):
        try:
            out = subprocess.run([java_bin, "-version"], capture_output=True, timeout=30, text=True)
            line = (out.stderr or out.stdout or "").splitlines()
            return line[0].strip() if line else "unknown"
        except Exception:  # noqa: BLE001
            return "unknown"


# ---------------------------------------------------------------- accounts


def offline_uuid(name):
    """Minecraft offline-mode UUID: UUID v3 of 'OfflinePlayer:<name>' (MD5)."""
    digest = bytearray(hashlib.md5(("OfflinePlayer:" + name).encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))


def new_account(name):
    return {"name": name, "uuid": offline_uuid(name), "created": time.time(), "type": "offline"}


# ---------------------------------------------------------------- settings


DEFAULT_SETTINGS = {
    "accounts": [],
    "active_account": 0,
    "memory_gb": 4,
    "resolution_enabled": False,
    "resolution_width": 1280,
    "resolution_height": 720,
    "fullscreen": False,
    "java_mode": "auto",        # auto | custom
    "java_path": "",
    "jvm_args": "",
    "game_dir": "",             # empty -> APP_DIR/minecraft
    "keep_open": True,
    "installations": [],
    "last_selected": "",
    "show_advanced": False,
}


class Settings:
    def __init__(self):
        self.path = os.path.join(APP_DIR, "config.json")
        data = read_json(self.path, {}) or {}
        self.data = dict(DEFAULT_SETTINGS)
        self.data.update({k: v for k, v in data.items() if k in DEFAULT_SETTINGS})

    def save(self):
        write_json(self.path, self.data)

    def __getitem__(self, k):
        return self.data.get(k, DEFAULT_SETTINGS.get(k))

    def __setitem__(self, k, v):
        self.data[k] = v

    def active_account(self):
        accs = self.data.get("accounts") or []
        i = self.data.get("active_account", 0)
        if not accs:
            return None
        i = max(0, min(i, len(accs) - 1))
        return accs[i]

    def game_root(self):
        gd = (self.data.get("game_dir") or "").strip()
        return os.path.abspath(os.path.expanduser(gd)) if gd else os.path.join(APP_DIR, "minecraft")


# ---------------------------------------------------------------- command builder


def substitute(arg, tokens):
    if isinstance(arg, str):
        for k, v in tokens.items():
            if k in arg:
                arg = arg.replace(k, v)
        return arg
    return arg


class CommandBuilder:
    def __init__(self, version: VersionInfo, settings: Settings, root: str):
        self.v = version
        self.s = settings
        self.root = root

    def account(self):
        acc = self.s.active_account() or new_account("Player")
        return acc

    def build(self, java_bin, strict=True):
        v = self.v
        acc = self.account()
        game_dir = self.root
        assets_dir = v.assets_dir
        libs_dir = v.libraries_dir
        sep = os.pathsep
        features = {}
        res_enabled = bool(self.s["resolution_enabled"])
        if res_enabled:
            features["has_custom_resolution"] = True

        # ---- classpath: libraries + client jar
        classpath_entries = []
        features_for_rules = features
        for lib in v.data.get("libraries", []):
            if not eval_rules(lib.get("rules"), features_for_rules):
                continue
            dl = lib.get("downloads") or {}
            art = dl.get("artifact")
            if art and art.get("url"):
                p = os.path.join(libs_dir, art.get("path") or maven_path(lib.get("name", "x:y:z")))
                if os.path.isfile(p):
                    classpath_entries.append(p)
                elif strict:
                    raise RuntimeError("Missing library: %s" % os.path.basename(p))
            elif lib.get("name"):
                p = os.path.join(libs_dir, maven_path(lib["name"]))
                if os.path.isfile(p):
                    classpath_entries.append(p)
        classpath_entries.append(v.jar_path)
        classpath = sep.join(classpath_entries)

        # ---- natives: extract when native classifier jars exist
        native_jar_paths = []
        for lib in v.data.get("libraries", []):
            if not eval_rules(lib.get("rules"), features_for_rules):
                continue
            native_key = ((lib.get("natives") or {}).get(os_name()))
            if native_key:
                dl = lib.get("downloads") or {}
                c = (dl.get("classifiers") or {}).get(native_key)
                if c:
                    p = os.path.join(libs_dir, c.get("path") or
                                     maven_path(lib.get("name", "x:y:z")).replace(".jar", "-%s.jar" % native_key))
                    if os.path.isfile(p):
                        native_jar_paths.append(p)
        need_natives = bool(native_jar_paths)
        natives_dir = v.natives_dir
        if need_natives:
            os.makedirs(natives_dir, exist_ok=True)
            for jar in native_jar_paths:
                try:
                    with zipfile.ZipFile(jar) as z:
                        for name in z.namelist():
                            if name.startswith("META-INF") or name.endswith("/") or name.endswith(".sha1") \
                               or name.endswith(".git") or "git" in name.lower().split("/"):
                                continue
                            target = os.path.join(natives_dir, name)
                            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
                            with z.open(name) as src, open(target, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                except zipfile.BadZipFile:
                    pass

        tokens = {
            "${auth_player_name}": acc["name"],
            "${auth_uuid}": acc["uuid"],
            "${auth_access_token}": "0",
            "${auth_session}": "-",
            "${auth_xuid}": "0",
            "${clientid}": "offline",
            "${user_type}": "legacy",
            "${user_properties}": "{}",
            "${version_name}": v.id,
            "${version_type}": v.data.get("type", "release"),
            "${game_directory}": game_dir,
            "${assets_root}": assets_dir,
            "${assets_index_name}": v.asset_index_id(),
            "${game_assets}": os.path.join(assets_dir, "virtual", v.asset_index_id()),
            "${launcher_name}": APP_NAME,
            "${launcher_version}": APP_VERSION,
            "${resolution_width}": str(self.s["resolution_width"]),
            "${resolution_height}": str(self.s["resolution_height"]),
            "${natives_directory}": natives_dir,
            "${classpath}": classpath,
            "${classpath_separator}": sep,
            "${library_directory}": libs_dir,
            "${primary_jar}": v.jar_path,
            "${primary_jar_name}": os.path.basename(v.jar_path),
            "${profile_name}": "Bill",
            "${quickPlayPath}": "",
            "${quickPlaySingleplayer}": "",
            "${quickPlayMultiplayer}": "",
            "${quickPlayRealms}": "",
            "${auth_db_path}": os.path.join(game_dir, "usercache.json"),
            "${download_output}": "",
            "${user_language}": "en",
        }

        memory_gb = int(self.s["memory_gb"] or 4)
        user_jvm = ["-Xms%dM" % max(512, memory_gb * 1024 // 2), "-Xmx%dM" % (memory_gb * 1024)]
        extra = (self.s["jvm_args"] or "").strip()
        if extra:
            user_jvm += [a for a in extra.split(" ") if a.strip()]

        jvm = list(user_jvm)
        jvm += ["-Djava.library.path=%s" % natives_dir]

        # log4j config must be a JVM property, i.e. before the main class
        log4j_args = []
        logging_cfg = (v.data.get("logging") or {}).get("client")
        if logging_cfg:
            f = logging_cfg.get("file") or {}
            if f.get("id"):
                log_xml = os.path.join(assets_dir, "log_configs", f["id"])
                if os.path.isfile(log_xml):
                    log4j_args.append(substitute(logging_cfg.get("argument",
                                        "-Dlog4j.configurationFile=${path}"), {"${path}": log_xml}))

        game = []
        args = v.data.get("arguments")
        if args and ("jvm" in args or "game" in args):
            # modern format
            for entry in args.get("jvm", []):
                if isinstance(entry, str):
                    val = substitute(entry, tokens)
                    if val in ("-Xms2G", "-Xmx4G") or val.startswith(("-Xms", "-Xmx")):
                        continue  # replaced by user memory settings
                    jvm.append(val)
                elif isinstance(entry, dict) and eval_rules(entry.get("rules"), features):
                    value = entry.get("value")
                    if isinstance(value, str):
                        jvm.append(substitute(value, tokens))
                    else:
                        for item in value:
                            s = substitute(item, tokens)
                            if s.startswith(("-Xms", "-Xmx")):
                                continue
                            jvm.append(s)
            for entry in args.get("game", []):
                if isinstance(entry, str):
                    game.append(substitute(entry, tokens))
                elif isinstance(entry, dict) and eval_rules(entry.get("rules"), features):
                    value = entry.get("value")
                    if isinstance(value, str):
                        game.append(substitute(value, tokens))
                    else:
                        game.extend(substitute(item, tokens) for item in value)
            jvm += log4j_args
            jvm.append(v.main_class)
        else:
            # legacy format (minecraftArguments string)
            jvm += log4j_args
            jvm.append("-cp")
            jvm.append(classpath)
            jvm.append(v.main_class)
            raw = v.data.get("minecraftArguments", "")
            game = [substitute(part, tokens) for part in raw.split(" ") if part]

        if res_enabled:
            game += ["--width", str(self.s["resolution_width"]), "--height", str(self.s["resolution_height"])]
        if self.s["fullscreen"]:
            game.append("--fullscreen")

        cmd = [java_bin] + jvm + game
        return cmd


# ---------------------------------------------------------------- launcher core


class LauncherCore:
    """Orchestrates download + launch in background threads; emits events to the UI."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.vm = VersionManager()
        self.cancel = threading.Event()
        self.proc = None
        self.state = "idle"
        self.events = queue.Queue()

    # ---- events
    def emit(self, **kw):
        kw.setdefault("ts", time.time())
        self.events.put(kw)

    def poll(self):
        out = []
        try:
            while True:
                out.append(self.events.get_nowait())
        except queue.Empty:
            pass
        return out

    # ---- helpers
    def latest_release(self):
        try:
            return self.vm.manifest().get("latest", {}).get("release") or "1.21.8"
        except Exception:  # noqa: BLE001
            return "1.21.8"

    def report_fn(self):
        def report(message, *rest):
            ev = dict(kind="progress", message=message)
            if rest and len(rest) >= 2 and isinstance(rest[0], (int, float)):
                ev["done"], ev["total"] = rest[0], rest[1] or 0
                if len(rest) >= 4 and isinstance(rest[2], (int, float)):
                    ev["files"], ev["files_total"] = rest[2], rest[3]
            self.emit(**ev)
        return report

    # ---- pipeline
    def install_version(self, version_id, report=None, cancel=None):
        root = self.s.game_root()
        os.makedirs(root, exist_ok=True)
        v = self.vm.get(version_id, root)
        report and report("Preparing version %s..." % version_id)
        features = {}
        if self.s["resolution_enabled"]:
            features["has_custom_resolution"] = True
        jobs, asset_meta, _natives = v.prepare_jobs(features)
        total = sum(j.get("size") or 0 for j in jobs)

        def progress(db, tb, df, tf):
            pct = (db / total * 100) if total else 100
            report and report("Downloading %s / %s  (%d/%d files, %.0f%%)"
                              % (human_size(db), human_size(tb or 1), df, tf, pct))

        tracker = ProgressTracker(len(jobs), total, progress, cancel)
        run_jobs(jobs, tracker, cancel, workers=8, desc="Download")

        if asset_meta["virtual"] or asset_meta["map_to_resources"]:
            self._asset_copy_pass(v, asset_meta, report, cancel)
        return v

    def _asset_copy_pass(self, v, asset_meta, report, cancel):
        idx_path = os.path.join(v.assets_dir, "indexes", "%s.json" % asset_meta["id"])
        idx = read_json(idx_path, {}) or {}
        objects = idx.get("objects") or {}
        if asset_meta["map_to_resources"]:
            dest_base = os.path.join(self.s.game_root(), "resources")
        else:
            dest_base = os.path.join(v.assets_dir, "virtual", asset_meta["id"])
        report and report("Placing %d legacy asset files..." % len(objects))
        n = 0
        for name, obj in objects.items():
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            h = obj.get("hash")
            src = os.path.join(v.assets_dir, "objects", h[:2], h)
            dst = os.path.join(dest_base, name)
            n += 1
            if os.path.isfile(src) and not os.path.isfile(dst):
                os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
                try:
                    os.link(src, dst)
                except OSError:
                    try:
                        shutil.copyfile(src, dst)
                    except OSError:
                        pass
            if n % 200 == 0:
                report and report("Placing legacy assets... %d/%d" % (n, len(objects)))

    def ensure_java(self, v, report=None):
        component = (v.java_version or {}).get("component")
        major = (v.java_version or {}).get("majorVersion")
        if self.s["java_mode"] == "custom":
            p = os.path.expanduser(self.s["java_path"] or "")
            if not p or not os.path.isfile(p):
                raise RuntimeError("Custom Java path is not a file: %s" % (p or "(empty)"))
            return p
        if component:
            try:
                return JavaRuntime(self.s.game_root()).ensure(component, report=report, cancel=self.cancel)
            except Cancelled:
                raise
            except Exception as e:  # noqa: BLE001
                sysj = shutil.which("java")
                if sysj:
                    report and report("Runtime download failed (%s); falling back to system Java" % e)
                    return sysj
                raise
        sysj = shutil.which("java")
        return sysj or "java"

    def launch(self, install):
        if self.state != "idle":
            raise RuntimeError("A task is already running.")
        self.cancel.clear()
        t = threading.Thread(target=self._worker, args=(dict(install),), daemon=True)
        t.start()
        return t

    def cancel_work(self):
        self.cancel.set()

    def _worker(self, install):
        report = self.report_fn()
        started = time.time()
        try:
            self.state = "working"
            v = self.install_version(install["version"], report, self.cancel)
            report("Preparing Java runtime...")
            java_bin = self.ensure_java(v, report)
            cmd = CommandBuilder(v, self.s, self.s.game_root()).build(java_bin)
            report("Starting Minecraft %s..." % v.id)
            game_dir = self.s.game_root()
            os.makedirs(os.path.join(game_dir, "logs"), exist_ok=True)
            log_path = os.path.join(game_dir, "logs", "launcher-%s.log" % time.strftime("%Y%m%d-%H%M%S"))
            logf = open(log_path, "w", encoding="utf-8")
            self.proc = subprocess.Popen(cmd, cwd=game_dir, stdout=logf, stderr=subprocess.STDOUT,
                                         env=dict(os.environ))
            install["last_played"] = time.time()
            try:
                self.s.save()
            except Exception:  # noqa: BLE001
                pass
            self.state = "running"
            self.emit(kind="game_started", pid=self.proc.pid, version=v.id, log=log_path)
            while self.proc.poll() is None:
                time.sleep(2.0)
            code = self.proc.returncode
            logf.close()
            self.state = "idle"
            self.emit(kind="game_exit", code=code, seconds=int(time.time() - started))
        except Cancelled:
            self.state = "idle"
            self.emit(kind="cancelled")
        except Exception as e:  # noqa: BLE001
            self.state = "idle"
            log_error("launch of %s failed" % (install.get("version"),), e)
            self.emit(kind="error", message=str(e))


# ---------------------------------------------------------------- first-run default install


def ensure_default_install(settings: Settings):
    if settings["installations"]:
        return
    core = LauncherCore(settings)
    rel = core.latest_release()
    settings["installations"] = [{
        "name": "Latest Release", "version": rel, "created": time.time(), "last_played": 0,
    }]
    settings["last_selected"] = "Latest Release"
    settings.save()


# ---------------------------------------------------------------- selftest


def _selftest(argv):
    version = "1.8.9"
    do_launch = "--launch" in argv
    dry = "--dry" in argv
    for i, a in enumerate(argv):
        if a == "--version" and i + 1 < len(argv):
            version = argv[i + 1]

    s = Settings()
    if not s.active_account():
        s["accounts"] = [new_account("Tester")]
        s["active_account"] = 0
        s.save()
    print("account:", s.active_account()["name"], s.active_account()["uuid"])

    core = LauncherCore(s)
    t0 = time.time()

    def report(msg, *rest):
        if rest and len(rest) >= 2 and isinstance(rest[0], (int, float)):
            db, tb = rest[0], rest[1] or 1
            print("  [%5.1f%%] %s" % (db / tb * 100, msg), flush=True)
        else:
            print("  " + str(msg), flush=True)

    if dry:
        root = s.game_root()
        v = core.vm.get(version, root)
        java_bin = shutil.which("java") or "java"
        cmd = CommandBuilder(v, s, root).build(java_bin, strict=False)
        print("command (%d args, dry-run, missing libs skipped):" % len(cmd))
        for c in cmd:
            print("   ", c)
        return 0

    print("== installing", version, flush=True)
    v = core.install_version(version, report, core.cancel)
    print("install done in %.1fs" % (time.time() - t0), flush=True)

    java_bin = core.ensure_java(v, report)
    print("java:", java_bin, "->", JavaRuntime(s.game_root()).java_version_string(java_bin))
    cmd = CommandBuilder(v, s, s.game_root()).build(java_bin)
    print("command (%d args):" % len(cmd))
    for c in cmd:
        print("   ", c)
    if not do_launch:
        return 0

    print("== launching (auto-stops after boot detected)...", flush=True)
    game_dir = s.game_root()
    os.makedirs(os.path.join(game_dir, "logs"), exist_ok=True)
    log_path = os.path.join(game_dir, "logs", "selftest.log")
    logf = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(cmd, cwd=game_dir, stdout=logf, stderr=subprocess.STDOUT)
    markers = ("Setting user:", "Backend library:", "LWJGL Version", "Creating window",
               "Render thread", "OpenAL initialized", "Sound engine started", "Realms")
    boot_ok = False
    deadline = time.time() + 150
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        time.sleep(2)
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except OSError:
            continue
        if any(m in content for m in markers):
            boot_ok = True
            break
    time.sleep(4)
    alive = proc.poll() is None
    print("boot_detected:", boot_ok, "process_alive:", alive,
          "exit_code:", None if alive else proc.returncode)
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        tail = f.read()[-3000:]
    print("---- log tail ----")
    print(tail)
    if alive:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except Exception:  # noqa: BLE001
            proc.kill()
    return 0 if boot_ok else 1


def main(argv):
    if "--selftest" in argv:
        return _selftest(argv)
    from ui_app import run_ui  # noqa: PLC0415 — UI imported lazily
    return run_ui()


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]) or 0)
    except KeyboardInterrupt:
        sys.exit(130)
