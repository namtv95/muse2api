"""A chat request whose picked account is busy runs on a free account at once; a free pick is kept."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

with tempfile.TemporaryDirectory() as home:
    os.environ.update(MUSE2API_HOME=home, MUSE2API_PROFILE_ROOT=home, MUSE2API_KEY="test-only")
    spec = importlib.util.spec_from_file_location("chat_free_account_candidate", ROOT / "app.py")
    app = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = app
    spec.loader.exec_module(app)

    accounts = [
        {"id": "acc-1", "label": "A1", "enabled": True, "ok": True, "cookies": {"c": "1"}},
        {"id": "acc-2", "label": "A2", "enabled": True, "ok": True, "cookies": {"c": "2"}},
    ]
    seen = []

    def fake_chat_stream(cookies, prompt, expires, timeout, account_id=None, stop_event=None):
        seen.append((account_id, dict(cookies)))
        yield "ok"

    noop = lambda *a, **k: None
    with patch("store._write", noop), \
            patch.object(app.store, "accounts", accounts), \
            patch.object(app.store, "mark", noop), \
            patch.object(app.engine, "start", noop), \
            patch.object(app.engine, "adopt_page", noop), \
            patch.object(app.engine, "park_page", noop), \
            patch.object(app.engine, "close_current_page", noop), \
            patch.object(app.engine, "chat_stream", side_effect=fake_chat_stream), \
            patch.object(app, "_renew_and_persist", return_value=None), \
            patch.object(app, "_sync_cookies", noop), \
            patch.object(app, "_bind_account_proxy", noop), \
            patch.object(app, "_clear_account_proxy", noop):
        pool = app.ACCOUNT_POOL
        held = pool.acquire(account_id="acc-1", timeout=1)   # another request is running on acc-1
        t0 = time.monotonic()
        out = "".join(app.safe_chat_stream({"c": "1"}, "hi", None, 5, account_id="acc-1"))
        waited = time.monotonic() - t0
        assert out == "ok", out
        assert seen[-1] == ("acc-2", {"c": "2"}), seen
        assert waited < 1.0, "queued behind the busy account for %.1fs while acc-2 was free" % waited
        assert pool.busy_accounts == {"acc-1"}, pool.busy_accounts
        print("PASS: a busy picked account hands the request to a free one")

        pool.release(held["id"])
        out = "".join(app.safe_chat_stream({"c": "1"}, "hi", None, 5, account_id="acc-1"))
        assert seen[-1] == ("acc-1", {"c": "1"}), seen
        assert pool.busy_accounts == set(), pool.busy_accounts
        print("PASS: a free picked account is kept (its warm page)")
