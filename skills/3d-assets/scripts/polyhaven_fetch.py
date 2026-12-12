#!/usr/bin/env python3
"""
POLYHAVEN FETCH
Download one Poly Haven asset (model, texture or HDRI) at one resolution into a new empty folder, verify
every file's size and MD5 against the API, and write SHA256SUMS.txt plus polyhaven.json (name, authors,
real dimensions, polycount, licence, URLs, hashes) for the provenance file.

python3 scripts/polyhaven_fetch.py --id wine_barrel_01 --res 2k --out downloads/ph_wine_barrel_01
python3 scripts/polyhaven_fetch.py --id cobblestone_floor_01 --res 2k --out downloads/ph_cobble
python3 scripts/polyhaven_fetch.py --id courtyard --res 2k --hdri-format hdr --out downloads/ph_courtyard

Models and textures come as the API's glTF set (a .gltf plus its .bin and JPEG maps). HDRIs come as one
.hdr or .exr. Never ask for 8k: the files are large and a game texture budget is 1K to 2K.
Only HTTPS GET requests to api.polyhaven.com and dl.polyhaven.org leave the machine, with a generic
User-Agent. Licence: every Poly Haven asset is CC0 (https://polyhaven.com/license).

Disk: the total size is known before any byte is fetched. Refuses when free disk after the download would
fall under --floor-gb (default 15), warns under 22. --skip GLOB drops include files whose path matches
(for variant textures the asset will not use; the .gltf may then reference missing files).
--out must not exist or be empty. Paths from the API are checked: no absolute paths, no "..".
Exit 0 on success, 1 on a failed check (size, MD5, disk), 2 on bad arguments or an API error.
"""
import sys
sys.dont_write_bytecode = True
import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import ssl
import time
import urllib.error
import urllib.request

API = "https://api.polyhaven.com"
UA = "3d-assets-fetch/1.0"
ALLOWED_HOSTS = ("https://dl.polyhaven.org/",)
REDIRECT_HOSTS = ("https://api.polyhaven.com/", "https://dl.polyhaven.org/")
MAX_JSON = 16 << 20            # API responses are a few KB, refuse anything absurd
MAX_FILE = 8 << 30             # a 16k EXR is about 1.5 GB
MIN_RATE = 100_000             # bytes per second before a download is abandoned as stalled
SAFE_NAME = re.compile(r"^[A-Za-z0-9._/-]+$")
RESERVED = {"sha256sums.txt", "polyhaven.json"}
TYPES = {0: "hdri", 1: "texture", 2: "model"}


def tls_context():
    # python.org builds ship without CA certificates until "Install Certificates.command" runs, and then
    # every request fails verification. Verification stays on: use certifi when installed, else the
    # macOS system bundle.
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    if os.path.exists("/etc/ssl/cert.pem"):
        return ssl.create_default_context(cafile="/etc/ssl/cert.pem")
    return ssl.create_default_context()


TLS = tls_context()


class _SameSiteRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to the two Poly Haven HTTPS hosts, so a 3xx cannot move a request to plain HTTP
    or another host after the first URL passed its check."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(REDIRECT_HOSTS):
            raise urllib.error.HTTPError(newurl, code, "polyhaven_fetch: refusing redirect to " + newurl, headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = urllib.request.build_opener(urllib.request.HTTPSHandler(context=TLS), _SameSiteRedirect())


def parse(argv):
    p = argparse.ArgumentParser(description="Download and verify one Poly Haven asset.")
    p.add_argument("--id", required=True)
    p.add_argument("--res", default="2k", help="1k, 2k, 4k")
    p.add_argument("--out", required=True)
    p.add_argument("--hdri-format", default="hdr", choices=["hdr", "exr"])
    p.add_argument("--skip", action="append", default=[], help="glob of include paths to leave out")
    p.add_argument("--floor-gb", type=float, default=15.0)
    p.add_argument("--dry-run", action="store_true", help="print the file list and sizes, download nothing")
    return p.parse_args(argv)


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with OPENER.open(req, timeout=60) as r:
        body = r.read(MAX_JSON + 1)
    if len(body) > MAX_JSON:
        raise ValueError("API response over %d bytes: %s" % (MAX_JSON, url))
    return json.loads(body.decode("utf-8"))


def safe_rel(path):
    if not isinstance(path, str) or not SAFE_NAME.match(path):
        raise SystemExit("polyhaven_fetch: unsafe path from the API: %r" % (path,))
    norm = os.path.normpath(path)
    if norm in (".", "") or os.path.isabs(norm) or norm.startswith("..") or "/../" in "/" + norm + "/":
        raise SystemExit("polyhaven_fetch: unsafe path from the API: %r" % (path,))
    if norm.lower() in RESERVED:
        raise SystemExit("polyhaven_fetch: API file name clashes with an output of this script: %r" % (path,))
    return norm


def check_items(items):
    """Validate every entry before anything is fetched: names, URLs, sizes and hashes from the API are untrusted."""
    seen, out = set(), []
    for rel, url, md5, size in items:
        rel = safe_rel(rel)
        if rel.lower() in seen:
            raise SystemExit("polyhaven_fetch: two API files map to one name on a case-insensitive disk: %r" % rel)
        seen.add(rel.lower())
        if not isinstance(url, str) or not url.startswith(ALLOWED_HOSTS):
            raise SystemExit("polyhaven_fetch: refusing a URL outside dl.polyhaven.org: %r" % (url,))
        if isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= MAX_FILE:
            raise SystemExit("polyhaven_fetch: bad size from the API for %s: %r" % (rel, size))
        if not isinstance(md5, str) or not re.fullmatch(r"[0-9a-f]{32}", md5):
            raise SystemExit("polyhaven_fetch: bad md5 from the API for %s: %r" % (rel, md5))
        out.append((rel, url, md5, size))
    return out


def file_list(files, kind, res, hdri_format, asset_id):
    """Return [(relpath, url, md5, size)] for the chosen variant."""
    if kind == "hdri":
        entry = files.get("hdri", {}).get(res, {}).get(hdri_format)
        if not entry:
            raise SystemExit("polyhaven_fetch: no %s HDRI at %s for %s" % (hdri_format, res, asset_id))
        return [(os.path.basename(str(entry.get("url"))), entry.get("url"), entry.get("md5"), entry.get("size"))]
    entry = files.get("gltf", {}).get(res, {}).get("gltf")
    if not entry:
        raise SystemExit("polyhaven_fetch: no glTF at %s for %s (have %s)" % (res, asset_id, sorted(files.get("gltf", {}))))
    out = [(os.path.basename(str(entry.get("url"))), entry.get("url"), entry.get("md5"), entry.get("size"))]
    for rel, inc in sorted(entry.get("include", {}).items()):
        out.append((rel, inc.get("url"), inc.get("md5"), inc.get("size")))
    return out


def download(url, dest, size_api):
    """Fetch to DEST.part, stop past the announced size or when stalled. The caller renames or deletes it."""
    if not url.startswith(ALLOWED_HOSTS):
        raise SystemExit("polyhaven_fetch: refusing a URL outside dl.polyhaven.org: " + url)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    md5, sha = hashlib.md5(), hashlib.sha256()
    n = 0
    deadline = time.monotonic() + max(600.0, size_api / MIN_RATE)
    with OPENER.open(req, timeout=120) as r, open(dest + ".part", "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            n += len(chunk)
            if n > size_api:
                print("  stopped: more bytes than the API announced (%d)" % size_api)
                break
            if time.monotonic() > deadline:
                print("  stopped: download stalled past its time limit")
                break
            f.write(chunk)
            md5.update(chunk)
            sha.update(chunk)
    return n, md5.hexdigest(), sha.hexdigest()


def main():
    a = parse(sys.argv[1:])
    if os.path.exists(a.out) and os.listdir(a.out):
        print("polyhaven_fetch: --out exists and is not empty: " + a.out)
        return 2
    try:
        info = get_json("%s/info/%s" % (API, a.id))
        files = get_json("%s/files/%s" % (API, a.id))
    except Exception as e:  # network or HTTP error
        print("polyhaven_fetch: API error for %s: %s" % (a.id, e))
        return 2
    kind = TYPES.get(info.get("type"), "unknown")
    items = check_items([it for it in file_list(files, kind, a.res, a.hdri_format, a.id)
                         if not any(fnmatch.fnmatch(it[0], g) for g in a.skip)])
    total = sum(it[3] for it in items)
    print("POLYHAVEN %s type=%s res=%s files=%d total_bytes=%d" % (a.id, kind, a.res, len(items), total))
    for rel, _url, _md5, size in items:
        print("  %s %d" % (rel, size))

    parent = os.path.dirname(os.path.abspath(a.out)) or "."
    os.makedirs(parent, exist_ok=True)
    free_after = shutil.disk_usage(parent).free - total
    print("DISK free_after_gb=%.1f floor_gb=%.1f" % (free_after / 1e9, a.floor_gb))
    if free_after < a.floor_gb * 1e9:
        print("polyhaven_fetch: refusing, free disk after download would be under the floor")
        return 1
    if free_after < 22e9:
        print("WARNING: free disk after download under 22 GB")
    if a.dry_run:
        return 0

    os.makedirs(a.out, exist_ok=True)
    records, failed = [], False
    for rel, url, md5_api, size_api in items:
        dest = os.path.join(a.out, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        n, md5, sha = download(url, dest, size_api)
        ok = n == size_api and md5 == md5_api
        failed = failed or not ok
        if ok:
            os.replace(dest + ".part", dest)
        else:
            os.remove(dest + ".part")  # a failed file never sits under its real name or in SHA256SUMS
        records.append({"file": rel, "url": url, "bytes": n, "md5": md5, "md5_matches_api": md5 == md5_api,
                        "size_matches_api": n == size_api, "sha256": sha if ok else None, "kept": ok})
        print("  %s %s bytes=%d md5_ok=%s size_ok=%s" % ("OK  " if ok else "FAIL", rel, n, md5 == md5_api, n == size_api))
    with open(os.path.join(a.out, "SHA256SUMS.txt"), "w") as f:
        for r in records:
            if r["kept"]:
                f.write("%s  %s\n" % (r["sha256"], r["file"]))
    meta = {
        "id": a.id, "type": kind, "name": info.get("name"), "authors": info.get("authors"),
        "dimensions_mm": info.get("dimensions"), "polycount": info.get("polycount"),
        "categories": info.get("categories"), "page": "https://polyhaven.com/a/" + a.id,
        "api_info": "%s/info/%s" % (API, a.id), "api_files": "%s/files/%s" % (API, a.id),
        "variant": "%s %s" % ("hdri " + a.hdri_format if kind == "hdri" else "gltf", a.res),
        "licence": "CC0 1.0", "licence_url": "https://polyhaven.com/license",
        "user_agent": UA, "skipped": a.skip, "files": records,
        "failed_files_deleted": [r["file"] for r in records if not r["kept"]],
    }
    with open(os.path.join(a.out, "polyhaven.json"), "w") as f:
        json.dump(meta, f, indent=2)
    print("FETCHED %s -> %s %s" % (a.id, a.out, "FAILED CHECKS" if failed else "all checks passed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
