"""Tests for scripts/tripo_generate.py against a local mock server. No real network, no real key."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.dont_write_bytecode = True

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "tripo_generate.py")
FAKE_KEY = "tsk_FAKE_TEST_KEY_do_not_use_0123456789"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class MockState:
    def __init__(self):
        self.reset()

    def reset(self):
        self.requests = []  # (method, path, authorization)
        self.balance = 1000.0  # credits
        self.charge = 30.0  # credits deducted when the task succeeds
        self.statuses = ["queued", "running", "success"]
        self.poll_count = 0
        self.fail_message = "mock failure: content rejected"
        self.charged = False


STATE = MockState()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj=None, raw=None):
        body = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self):
        STATE.requests.append((self.command, self.path, self.headers.get("Authorization")))

    def do_GET(self):
        self._record()
        port = self.server.server_address[1]
        if self.path == "/v3/account/balance":
            return self._send(200, {"code": 0, "data": {
                "balance": STATE.balance, "frozen": 0.0, "currency": "USD",
                "balance_amount": "%.2f" % (STATE.balance / 100), "frozen_amount": "0.00"}})
        if self.path.startswith("/v3/tasks/"):
            status = STATE.statuses[min(STATE.poll_count, len(STATE.statuses) - 1)]
            STATE.poll_count += 1
            data = {"task_id": "task-1", "type": "image_to_model", "status": status, "progress": 50}
            if status == "success":
                if not STATE.charged:
                    STATE.balance -= STATE.charge
                    STATE.charged = True
                data.update(progress=100, credits_consumed=STATE.charge,
                            cost_amount="%.2f" % (STATE.charge / 100), currency="USD",
                            output={"model_url": "http://127.0.0.1:%d/dl/model.glb" % port,
                                    "rendered_image_url": "http://127.0.0.1:%d/dl/preview.png" % port})
            if status == "failed":
                data.update(error_code=3000, error_message=STATE.fail_message)
            return self._send(200, {"code": 0, "data": data})
        if self.path == "/dl/model.glb":
            return self._send(200, raw=b"glTF-fake-model-bytes")
        if self.path == "/dl/preview.png":
            return self._send(200, raw=PNG)
        self._send(404, {"code": 404, "message": "not found"})

    def do_POST(self):
        self._record()
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)
        if self.path == "/v3/files":
            assert b'name="file"' in body
            return self._send(200, {"code": 0, "data": {"file_token": "file_abc123"}})
        if self.path == "/v3/generation/image-to-model":
            req = json.loads(body)
            assert req["input"] == "file_abc123"
            assert req["texture"] is True and req["pbr"] is False
            return self._send(200, {"code": 0, "data": {"task_id": "task-1"}})
        self._send(404, {"code": 404, "message": "not found"})


class TripoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        STATE.reset()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.image = os.path.join(self.dir, "in.png")
        with open(self.image, "wb") as f:
            f.write(PNG)
        # A fake `security` on PATH records whether the keychain was consulted.
        self.fakebin = os.path.join(self.dir, "bin")
        os.makedirs(self.fakebin)
        self.marker = os.path.join(self.dir, "security_called")
        sec = os.path.join(self.fakebin, "security")
        with open(sec, "w") as f:
            f.write('#!/bin/sh\n/usr/bin/touch "%s"\nexit 44\n' % self.marker)
        os.chmod(sec, 0o755)
        self.out = os.path.join(self.dir, "out")

    def run_cli(self, *args, loopback=True, key=True):
        env = {"PATH": self.fakebin, "HOME": self.dir}
        if loopback:
            env["TRIPO_BASE_URL"] = "http://127.0.0.1:%d/v3" % self.port
            if key:
                env["TRIPO_TEST_KEY"] = FAKE_KEY
        return subprocess.run(
            [sys.executable, "-B", SCRIPT, *args], env=env, capture_output=True, text=True, timeout=60)

    def i2m(self, *extra, subject="object", max_usd="1.00", key=True):
        return self.run_cli(
            "image-to-model", "--image", self.image, "--out", self.out, "--name", "thing",
            "--subject", subject, "--max-usd", max_usd, "--poll-interval", "0.01", *extra, key=key)

    def test_face_without_consent_exits_3(self):
        r = self.i2m(subject="person-face")
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("explicit yes", r.stderr)
        self.assertEqual(STATE.requests, [])
        r = self.i2m("--face-consent", "   ", subject="person-face")
        self.assertEqual(r.returncode, 3)

    def test_face_with_consent_dry_run_ok_and_echoes_consent(self):
        r = self.i2m("--face-consent", "Yes, upload photo in.png to Tripo", "--dry-run", subject="person-face")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Yes, upload photo in.png to Tripo", r.stdout)

    def test_missing_subject_fails(self):
        r = self.run_cli("image-to-model", "--image", self.image, "--out", self.out,
                         "--name", "thing", "--max-usd", "1.00")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--subject", r.stderr)
        self.assertEqual(STATE.requests, [])

    def test_dry_run_makes_no_request_and_no_key_lookup(self):
        r = self.i2m("--dry-run", key=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(STATE.requests, [])
        self.assertFalse(os.path.exists(self.marker), "keychain was consulted in dry run")
        self.assertIn("/generation/image-to-model", r.stdout)
        self.assertIn("sha256", r.stdout)
        self.assertFalse(os.path.exists(self.out))

    def test_estimate_over_cap_refuses_before_any_request(self):
        r = self.i2m(max_usd="0.10")
        self.assertEqual(r.returncode, 5, r.stderr)
        self.assertIn("exceeds --max-usd", r.stderr)
        self.assertEqual(STATE.requests, [])
        self.assertFalse(os.path.exists(self.marker))

    def test_non_loopback_override_is_ignored(self):
        env = {"PATH": self.fakebin, "HOME": self.dir, "TRIPO_BASE_URL": "http://evil.example/v3",
               "TRIPO_TEST_KEY": FAKE_KEY}
        r = subprocess.run(
            [sys.executable, "-B", SCRIPT, "image-to-model", "--image", self.image, "--out", self.out,
             "--name", "thing", "--subject", "object", "--max-usd", "1", "--dry-run"],
            env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("openapi.tripo3d.ai", r.stdout)
        self.assertNotIn("evil.example", r.stdout)

    def test_missing_key_exits_2_with_instructions(self):
        r = self.run_cli("balance", loopback=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("security add-generic-password", r.stderr)
        self.assertTrue(os.path.exists(self.marker))

    def test_happy_path(self):
        r = self.i2m()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn(FAKE_KEY, r.stdout)
        self.assertNotIn(FAKE_KEY, r.stderr)
        with open(os.path.join(self.out, "thing.glb"), "rb") as f:
            self.assertEqual(f.read(), b"glTF-fake-model-bytes")
        self.assertTrue(os.path.exists(os.path.join(self.out, "thing.preview.png")))
        prov_path = os.path.join(self.out, "thing.provenance.json")
        with open(prov_path) as f:
            text = f.read()
        self.assertNotIn(FAKE_KEY, text)
        prov = json.loads(text)
        self.assertEqual(prov["service"], "Tripo")
        self.assertEqual(prov["task_id"], "task-1")
        self.assertEqual(prov["subject"], "object")
        self.assertEqual(prov["model_version"], "v3.1-20260211")
        self.assertEqual(prov["estimated_usd"], 0.30)
        self.assertAlmostEqual(prov["actual_usd"], 0.30)
        self.assertFalse(prov["cap_exceeded"])
        self.assertEqual(prov["balance_before"]["available_credits"], 1000.0)
        self.assertEqual(prov["balance_after"]["available_credits"], 970.0)
        self.assertEqual(len(prov["uploaded_file"]["sha256"]), 64)
        self.assertEqual({o["file"] for o in prov["outputs"]}, {"thing.glb", "thing.preview.png"})
        self.assertIn("5.2.2", prov["terms_note"])
        # Polled queued, running, success.
        self.assertEqual(STATE.poll_count, 3)
        # Key used only as Bearer auth on API calls; downloads carry no Authorization.
        for method, path, auth in STATE.requests:
            if path.startswith("/v3/"):
                self.assertEqual(auth, "Bearer " + FAKE_KEY)
            else:
                self.assertIsNone(auth)

    def test_task_failure_exits_nonzero_with_server_message(self):
        STATE.statuses = ["running", "failed"]
        r = self.i2m()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("mock failure: content rejected", r.stderr)
        self.assertNotIn(FAKE_KEY, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.out, "thing.glb")))

    def test_actual_spend_over_cap_exits_4(self):
        STATE.charge = 100.0  # USD 1.00 actual against a USD 0.50 cap (estimate 0.30 passes)
        r = self.i2m(max_usd="0.50")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("SPEND OVER CAP", r.stderr)
        with open(os.path.join(self.out, "thing.provenance.json")) as f:
            prov = json.load(f)
        self.assertTrue(prov["cap_exceeded"])
        self.assertAlmostEqual(prov["actual_usd"], 1.0)

    def test_poll_timeout_exits_6(self):
        STATE.statuses = ["running"]
        r = self.i2m("--timeout", "1")
        self.assertEqual(r.returncode, 6, r.stderr)
        self.assertIn("task-1", r.stderr)

    def test_balance_command(self):
        r = self.run_cli("balance")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1000.00 credits", r.stdout)
        self.assertNotIn(FAKE_KEY, r.stdout + r.stderr)

    def test_rejects_non_image(self):
        with open(self.image, "wb") as f:
            f.write(b"GIF89a" + b"\x00" * 20)
        r = self.i2m()
        self.assertEqual(r.returncode, 5)
        self.assertEqual(STATE.requests, [])


if __name__ == "__main__":
    unittest.main()
