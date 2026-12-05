#!/usr/bin/env python3
"""Tripo image-to-3D client with consent-rule guards (Python 3 standard library only).

Commands:
  balance          print the account balance
  image-to-model   upload one image, create a task, poll, download, write provenance

Rules enforced in code:
  - The API key comes only from the macOS keychain (service tripo-api-key, overridable with
    TRIPO_KEYCHAIN_SERVICE) and is used only in the Authorization header.
  - A person-face subject needs an explicit consent string.
  - Every paid run needs --max-usd; the estimate is checked before any request and the actual
    spend is checked after the task.
  - HTTPS only to the documented base URL.

Exit codes: 0 ok, 1 API or task error, 2 key missing, 3 face consent missing, 4 actual spend
over cap, 5 refused before any request (estimate over cap, bad image, unpriced model, low
balance), 6 poll timeout, 64 usage error.

Doc facts (read 2026-12-03):
  base URL              https://openapi.tripo3d.ai/v3        (docs/introduction)
  auth                  Authorization: Bearer <key>          (docs/authentication)
  balance               GET  /account/balance                (docs/account)
  upload                POST /files, multipart field "file"  (docs/files)
  create task           POST /generation/image-to-model      (docs/generation-image-to-model/standard)
  task status           GET  /tasks/{task_id}                (docs/task-query)
  output                data.output.model_url, data.output.rendered_image_url
  statuses              queued, running, success, failed, cancelled (legacy: banned, expired)
  1 credit = 0.01 USD   (docs/billing, docs/account)
"""

import sys

sys.dont_write_bytecode = True

import argparse
import datetime
import hashlib
import json
import os
import re
import secrets
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal

DEFAULT_BASE_URL = "https://openapi.tripo3d.ai/v3"
LOOPBACK_PREFIX = "http://127.0.0.1"
USER_AGENT = "3d-assets-skill/1.0"
DOCS_URL = "https://developers.tripo3d.ai/en/docs/introduction"
TERMS_URL = "https://developers.tripo3d.ai/en/terms"
TERMS_NOTE = (
    "Per Tripo terms section 5.2.2 (last updated July 11, 2025, as read on 2026-12-03), "
    "outputs of paid users are owned by the user and are not used for training."
)

REQUEST_TIMEOUT = 30
UPLOAD_TIMEOUT = 120
MAX_IMAGE_BYTES = 20 * 1024 * 1024  # docs/files: images max 20 MB
USD_PER_CREDIT = Decimal("0.01")  # docs/billing and docs/account: 1 credit = $0.01

# Price table, USD. Source: https://developers.tripo3d.ai/en/pricing, read 2026-12-03
# ("Image to 3D": No Texture $0.20, Standard Texture $0.30; add-ons stack on the base price).
# The page does not name model versions, does not price PBR, and gives no P-series row, so:
#   - only the H-series model ids below are priced, other model ids are refused
#   - PBR_ALLOWANCE_USD is an ASSUMPTION (not a documented price) used to keep the estimate
#     conservative; the after-the-fact balance check is the real cap.
PRICE_READ_DATE = "2026-12-03"
PRICE_SOURCE = "https://developers.tripo3d.ai/en/pricing"
PRICE = {
    "no_texture": Decimal("0.20"),
    "standard_texture": Decimal("0.30"),
    "texture_quality_detailed": Decimal("0.10"),  # "HD Texture"
    "texture_quality_extreme": Decimal("0.20"),  # "8K Ultra Texture"
    "quad": Decimal("0.05"),
    "pbr_allowance": Decimal("0.10"),  # ASSUMPTION, see above
}
PRICED_MODELS = ("v3.1-20260211", "v3.0-20250812")  # docs/models-and-versions
DEFAULT_MODEL = "v3.1-20260211"

TERMINAL_FAIL = ("failed", "cancelled", "banned", "expired")

# Secrets that must never reach stdout, stderr, exceptions or files.
_SECRETS = []


class Exit(Exception):
    def __init__(self, code, message=None):
        super().__init__(message or "")
        self.code = code
        self.message = message


def redact(text):
    text = str(text)
    for s in _SECRETS:
        if s:
            text = text.replace(s, "***")
    return text


def say(msg=""):
    print(redact(msg), flush=True)


def warn(msg):
    print(redact(msg), file=sys.stderr, flush=True)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def base_url():
    override = os.environ.get("TRIPO_BASE_URL", "")
    if override.startswith(LOOPBACK_PREFIX):
        return override.rstrip("/")
    return DEFAULT_BASE_URL


def is_loopback_mode():
    return base_url().startswith(LOOPBACK_PREFIX)


def check_url_allowed(url):
    if url.startswith("https://"):
        return
    if is_loopback_mode() and url.startswith(LOOPBACK_PREFIX):
        return
    raise Exit(1, "Refusing non-HTTPS URL: %s" % urllib.parse.urlsplit(url).netloc)


# ---------------------------------------------------------------- key handling


def get_key():
    """Return the API key held only in memory. Never print or log it."""
    if is_loopback_mode():
        test_key = os.environ.get("TRIPO_TEST_KEY")
        if test_key:
            _SECRETS.append(test_key)
            return test_key
    service = os.environ.get("TRIPO_KEYCHAIN_SERVICE", "tripo-api-key")
    try:
        proc = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-w"],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        proc = None
    key = proc.stdout.strip() if proc is not None and proc.returncode == 0 else ""
    if not key:
        raise Exit(
            2,
            "No Tripo API key in the macOS keychain (service %s). The user stores it with\n"
            '  security add-generic-password -a "$USER" -s tripo-api-key -w\n'
            "and enter the key at the hidden prompt. It is never passed on a command line "
            "or printed by this tool." % service,
        )
    _SECRETS.append(key)
    return key


# ---------------------------------------------------------------- HTTP


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url_allowed(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _api_open(req, timeout):
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(req, timeout=timeout)


def api_request(key, method, path, body=None, content_type=None, timeout=REQUEST_TIMEOUT):
    """Call the Tripo API, return the parsed `data` object. Raises Exit on any error."""
    url = base_url() + path
    check_url_allowed(url)
    headers = {
        "Authorization": "Bearer " + key,
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    data = None
    if body is not None:
        if content_type is None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        else:
            data = body
            headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _api_open(req, timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raw = e.read(65536)
        raise Exit(1, "HTTP %d from %s %s: %s" % (e.code, method, path, _describe_error(raw)))
    except (urllib.error.URLError, OSError) as e:
        raise Exit(1, "Network error on %s %s: %s" % (method, path, type(e).__name__))
    try:
        payload = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise Exit(1, "Non-JSON response from %s %s" % (method, path))
    if not isinstance(payload, dict) or payload.get("code") != 0:
        raise Exit(1, "API error on %s %s: %s" % (method, path, _describe_error(raw)))
    data_obj = payload.get("data")
    if not isinstance(data_obj, dict):
        raise Exit(1, "Response from %s %s has no data object" % (method, path))
    return data_obj


def _describe_error(raw):
    try:
        obj = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return "(unparseable body)"
    if not isinstance(obj, dict):
        return "(unexpected body)"
    parts = []
    for field in ("code", "message", "suggestion", "request_id"):
        if obj.get(field) not in (None, ""):
            parts.append("%s=%s" % (field, obj[field]))
    return ", ".join(parts) or "(no error fields)"


def download(url, dest):
    """Download a signed output URL to dest without sending the API key."""
    check_url_allowed(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    opener = urllib.request.build_opener(_SafeRedirect)
    tmp = dest + ".part"
    try:
        with opener.open(req, timeout=REQUEST_TIMEOUT) as resp, open(tmp, "wb") as out:
            while True:
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
        os.replace(tmp, dest)
    except urllib.error.HTTPError as e:
        _cleanup(tmp)
        raise Exit(1, "Download failed with HTTP %d for %s" % (e.code, os.path.basename(dest)))
    except (urllib.error.URLError, OSError) as e:
        _cleanup(tmp)
        raise Exit(1, "Download failed for %s: %s" % (os.path.basename(dest), type(e).__name__))


def _cleanup(path):
    try:
        os.remove(path)
    except OSError:
        pass


def url_ext(url, default):
    ext = os.path.splitext(urllib.parse.urlsplit(url).path)[1].lower()
    if re.fullmatch(r"\.[a-z0-9]{2,5}", ext or ""):
        return ext
    return default


# ---------------------------------------------------------------- balance


def read_balance(key):
    data = api_request(key, "GET", "/account/balance")
    try:
        available = Decimal(str(data["balance"]))
        frozen = Decimal(str(data.get("frozen", 0)))
    except (KeyError, ArithmeticError, ValueError):
        raise Exit(1, "Balance response is missing numeric fields")
    return {
        "available_credits": float(available),
        "frozen_credits": float(frozen),
        "available_usd": float(available * USD_PER_CREDIT),
        "frozen_usd": float(frozen * USD_PER_CREDIT),
        "_total": available + frozen,
    }


def public_balance(b):
    return {k: v for k, v in b.items() if not k.startswith("_")}


def cmd_balance(args):
    key = get_key()
    b = read_balance(key)
    say("Available: %.2f credits (USD %.2f)" % (b["available_credits"], b["available_usd"]))
    say("Frozen:    %.2f credits (USD %.2f)" % (b["frozen_credits"], b["frozen_usd"]))
    return 0


# ---------------------------------------------------------------- image-to-model


def validate_image(path):
    if not os.path.isfile(path):
        raise Exit(5, "Image not found: %s" % path)
    size = os.path.getsize(path)
    if size == 0:
        raise Exit(5, "Image is empty: %s" % path)
    if size >= MAX_IMAGE_BYTES:
        raise Exit(5, "Image is %d bytes; Tripo accepts images under 20 MB" % size)
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return size, "image/png", "png"
    if head.startswith(b"\xff\xd8\xff"):
        return size, "image/jpeg", "jpg"
    raise Exit(5, "Image must be a PNG or JPEG (checked by file header): %s" % path)


def estimate_cost(model, texture, pbr, texture_quality, quad):
    if model not in PRICED_MODELS:
        raise Exit(
            5,
            "Model %s has no price in this script (priced: %s). The pricing page does not "
            "list it; add a verified price before using it." % (model, ", ".join(PRICED_MODELS)),
        )
    breakdown = {}
    if texture:
        breakdown["standard_texture"] = PRICE["standard_texture"]
        if texture_quality == "detailed":
            breakdown["texture_quality_detailed"] = PRICE["texture_quality_detailed"]
        elif texture_quality == "extreme":
            breakdown["texture_quality_extreme"] = PRICE["texture_quality_extreme"]
        if pbr:
            breakdown["pbr_allowance_assumed"] = PRICE["pbr_allowance"]
    else:
        breakdown["no_texture"] = PRICE["no_texture"]
    if quad:
        breakdown["quad"] = PRICE["quad"]
    return sum(breakdown.values(), Decimal("0")), breakdown


def build_task_body(args, file_token):
    body = {
        "input": file_token,
        "model": args.model_version,
        # The API defaults texture and pbr to true, so always send both explicitly.
        "texture": bool(args.texture),
        "pbr": bool(args.pbr),
    }
    if args.texture and args.texture_quality != "standard":
        body["texture_quality"] = args.texture_quality
    if args.face_limit is not None:
        body["face_limit"] = args.face_limit
    if args.quad:
        body["quad"] = True
    return body


def poll_task(key, task_id, timeout, interval):
    deadline = time.monotonic() + timeout
    delay = interval
    cap = max(interval, 15.0)
    while True:
        data = api_request(key, "GET", "/tasks/" + urllib.parse.quote(task_id, safe=""))
        status = data.get("status")
        if status == "success":
            return data
        if status in TERMINAL_FAIL:
            msg = data.get("error_message") or "(no error_message)"
            code = data.get("error_code")
            raise Exit(
                1,
                "Task %s ended with status %s: %s%s"
                % (task_id, status, msg, " (error_code %s)" % code if code is not None else ""),
            )
        # queued, running, or an unknown value: keep waiting, bounded by the deadline.
        if time.monotonic() + delay > deadline:
            raise Exit(
                6,
                "Timed out after %ds waiting for task %s (last status: %s). Credits may "
                "still be charged; re-check the task with the id." % (timeout, task_id, status),
            )
        time.sleep(delay)
        delay = min(delay * 1.3, cap)


def multipart_body(file_path, mime, ext):
    boundary = "----3dassets" + secrets.token_hex(12)
    with open(file_path, "rb") as f:
        content = f.read()
    head = (
        "--%s\r\n"
        'Content-Disposition: form-data; name="file"; filename="upload.%s"\r\n'
        "Content-Type: %s\r\n\r\n" % (boundary, ext, mime)
    ).encode("ascii")
    tail = ("\r\n--%s--\r\n" % boundary).encode("ascii")
    return head + content + tail, "multipart/form-data; boundary=" + boundary


def safe_name(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", name or ""):
        raise Exit(64, "--name must be 1-100 chars of letters, digits, dot, underscore, hyphen")
    return name


def cmd_image_to_model(args):
    name = safe_name(args.name)

    # Face rule first, before anything else happens.
    consent = (args.face_consent or "").strip()
    if args.subject == "person-face" and not consent:
        raise Exit(
            3,
            "Refused: subject is person-face but --face-consent is empty. A face image needs "
            "the user's explicit yes naming this photo and Tripo before it leaves the machine. "
            'Pass the user\'s exact words with --face-consent "...".',
        )
    if args.pbr and not args.texture:
        raise Exit(64, "--pbr needs texture (the API forces texture on with pbr); drop --no-texture")
    if args.max_usd is None or args.max_usd <= 0:
        raise Exit(64, "--max-usd must be greater than 0")

    size, mime, ext = validate_image(args.image)
    image_sha = sha256_file(args.image)

    estimate, breakdown = estimate_cost(
        args.model_version, args.texture, args.pbr, args.texture_quality, args.quad
    )
    cap = Decimal(str(args.max_usd))
    base = base_url()
    host = urllib.parse.urlsplit(base).netloc

    say("Upload plan")
    say("  file:   %s" % os.path.abspath(args.image))
    say("  bytes:  %d (%.2f MB, limit 20 MB)" % (size, size / 1048576.0))
    say("  sha256: %s" % image_sha)
    say("  type:   %s" % mime)
    say("  host:   %s (%s)" % (host, base))
    say("  note:   file contents are sent as-is; metadata is not stripped by this tool")
    say("  subject: %s" % args.subject)
    if consent:
        say("  face consent: %s" % consent)
    say(
        "Estimate: USD %s (cap USD %s); price table read %s from %s"
        % (estimate, cap, PRICE_READ_DATE, PRICE_SOURCE)
    )
    for k, v in breakdown.items():
        say("  %s: %s" % (k, v))
    if "pbr_allowance_assumed" in breakdown:
        say("  warning: PBR is not priced on the pricing page; the allowance is an assumption")

    if estimate > cap:
        raise Exit(5, "Refused: estimate USD %s exceeds --max-usd %s. No request was sent." % (estimate, cap))

    preview_body = build_task_body(args, "<file_token from upload>")
    say("Request that will be sent (after upload):")
    say("  POST %s/generation/image-to-model" % base)
    say("  %s" % json.dumps(preview_body, sort_keys=True))

    if args.dry_run:
        say("Dry run: no key lookup and no network calls were made.")
        return 0

    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)

    key = get_key()
    started = utc_now()
    before = read_balance(key)
    say("Balance before: %.2f credits (USD %.2f)" % (before["available_credits"], before["available_usd"]))
    if Decimal(str(before["available_usd"])) < estimate:
        raise Exit(
            5,
            "Refused: available balance USD %.2f is below the estimate USD %s."
            % (before["available_usd"], estimate),
        )

    body, ctype = multipart_body(args.image, mime, ext)
    upload = api_request(key, "POST", "/files", body=body, content_type=ctype, timeout=UPLOAD_TIMEOUT)
    file_token = upload.get("file_token")
    if not file_token:
        raise Exit(1, "Upload response has no file_token")
    say("Uploaded, file_token received.")

    task_body = build_task_body(args, file_token)
    created = api_request(key, "POST", "/generation/image-to-model", body=task_body)
    task_id = created.get("task_id")
    if not task_id:
        raise Exit(1, "Create-task response has no task_id")
    say("Task created: %s" % task_id)

    task = poll_task(key, task_id, args.timeout, args.poll_interval)
    output = task.get("output") or {}
    model_url = output.get("model_url")
    if not model_url:
        raise Exit(1, "Task %s succeeded but has no output.model_url" % task_id)

    outputs = []
    model_file = "%s%s" % (name, url_ext(model_url, ".glb"))
    download(model_url, os.path.join(out_dir, model_file))
    outputs.append(model_file)
    preview_url = output.get("rendered_image_url")
    if preview_url:
        preview_file = "%s.preview%s" % (name, url_ext(preview_url, ".png"))
        download(preview_url, os.path.join(out_dir, preview_file))
        outputs.append(preview_file)

    after = read_balance(key)
    spent_balance = (before["_total"] - after["_total"]) * USD_PER_CREDIT
    task_cost = None
    if task.get("cost_amount") is not None:
        try:
            task_cost = Decimal(str(task["cost_amount"]))
        except ArithmeticError:
            task_cost = None
    actual = max(spent_balance, task_cost) if task_cost is not None else spent_balance
    over_cap = actual > cap

    say("Balance after: %.2f credits (USD %.2f)" % (after["available_credits"], after["available_usd"]))
    say("Actual spend: USD %s by balance change, task-reported cost %s" % (spent_balance, task_cost))

    prov = {
        "service": "Tripo",
        "endpoint_host": host,
        "base_url": base,
        "docs_url": DOCS_URL,
        "endpoint": "/generation/image-to-model",
        "model_version": args.model_version,
        "task_id": task_id,
        "task_type": task.get("type"),
        "request_parameters": task_body,
        "uploaded_file": {"sha256": image_sha, "bytes": size, "mime": mime},
        "subject": args.subject,
        "face_consent": consent or None,
        "estimated_usd": float(estimate),
        "estimate_breakdown_usd": {k: float(v) for k, v in breakdown.items()},
        "price_table": {"source": PRICE_SOURCE, "read": PRICE_READ_DATE},
        "max_usd": float(cap),
        "actual_usd": float(actual),
        "actual_usd_by_balance_change": float(spent_balance),
        "actual_usd_task_reported": float(task_cost) if task_cost is not None else None,
        "task_credits_consumed": task.get("credits_consumed"),
        "cap_exceeded": over_cap,
        "balance_before": public_balance(before),
        "balance_after": public_balance(after),
        "outputs": [
            {"file": f, "sha256": sha256_file(os.path.join(out_dir, f))} for f in outputs
        ],
        "started_utc": started,
        "finished_utc": utc_now(),
        "terms_url": TERMS_URL,
        "terms_note": TERMS_NOTE,
    }
    prov_path = os.path.join(out_dir, name + ".provenance.json")
    text = redact(json.dumps(prov, indent=2, sort_keys=True)) + "\n"
    with open(prov_path, "w", encoding="utf-8") as f:
        f.write(text)
    say("Wrote %s" % prov_path)
    for f in outputs:
        say("Wrote %s" % os.path.join(out_dir, f))

    if over_cap:
        raise Exit(
            4,
            "SPEND OVER CAP: actual USD %s exceeds --max-usd %s. Outputs were kept; "
            "stop and review the account before running anything else." % (actual, cap),
        )
    return 0


# ---------------------------------------------------------------- CLI


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        sys.exit(64)


def build_parser():
    p = _Parser(prog="tripo_generate.py", description="Tripo image-to-3D client with spend and face guards")
    sub = p.add_subparsers(dest="command", required=True, parser_class=_Parser)

    sub.add_parser("balance", help="print the account balance")

    m = sub.add_parser("image-to-model", help="generate a 3D model from one image")
    m.add_argument("--image", required=True, help="PNG or JPEG under 20 MB")
    m.add_argument("--out", required=True, help="output directory")
    m.add_argument("--name", required=True, help="output base name")
    m.add_argument("--subject", required=True, choices=["object", "person-face"])
    m.add_argument("--face-consent", default=None, help="user's exact words naming this photo and Tripo")
    m.add_argument("--max-usd", required=True, type=float, help="spend cap in USD")
    m.add_argument("--texture", action=argparse.BooleanOptionalAction, default=True)
    m.add_argument("--pbr", action="store_true")
    m.add_argument("--texture-quality", choices=["fast", "standard", "detailed", "extreme"], default="standard")
    m.add_argument("--face-limit", type=int, default=None)
    m.add_argument("--model-version", default=DEFAULT_MODEL)
    m.add_argument("--quad", action="store_true")
    m.add_argument("--timeout", type=int, default=600, help="poll timeout in seconds")
    m.add_argument("--poll-interval", type=float, default=5.0, help="first poll delay in seconds (backs off to 15)")
    m.add_argument("--dry-run", action="store_true")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "balance":
            return cmd_balance(args)
        return cmd_image_to_model(args)
    except Exit as e:
        if e.message:
            warn(e.message)
        return e.code
    except KeyboardInterrupt:
        warn("Interrupted. A task may already be running and charged; check the account.")
        return 1
    except Exception as e:  # never let a traceback carry request details
        warn("Unexpected error: %s" % type(e).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
