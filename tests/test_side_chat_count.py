"""Offline regression: side chats are counted without the main chat's row, and a page that never loads is an error, not 0.

Run: python tests/test_side_chat_count.py [path/to/engine.py]; no account, network or Chromium.
"""
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
target = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "engine.py")
spec = importlib.util.spec_from_file_location("candidate_engine", target)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
E = m.MuseEngine
clock = [0.0]
m.time = SimpleNamespace(time=lambda: clock[0], monotonic=lambda: clock[0],
                         sleep=lambda s: clock.__setitem__(0, clock[0] + s))


def engine(rows, ready=True):
    e = object.__new__(E)
    e.page = SimpleNamespace(js=lambda x, *a, **k: rows if x == E._SIDE_COUNT_JS else rows > 0,
                             send=lambda *a, **k: {})
    e.ensure_page = lambda *a, **k: e.page
    e._close_page = lambda: None
    e._wait_ws_ready = lambda p, timeout=0: ready
    return e


def test_rows_to_side_chats():
    for rows, want in ((0, 0), (1, 0), (2, 1), (17, 16)):
        assert engine(rows).count_side_chats({}) == want, rows
        got = []
        e = engine(rows)
        e.side_chats_sink = lambda aid, n: got.append((aid, n))
        e._note_side_chats("acc")
        assert got == [("acc", want)], (rows, got)


def test_a_page_not_ready_raises():
    try:
        engine(0, ready=False).count_side_chats({})
    except m.MuseGenerationError:
        return
    raise AssertionError("a page that never loaded was counted as 0")


def test_a_failing_sink_never_fails_the_request():
    e = engine(3)

    def boom(aid, n):
        raise RuntimeError("disk")
    e.side_chats_sink = boom
    e._note_side_chats("acc")
    e.side_chats_sink = None
    e._note_side_chats("acc")


if __name__ == "__main__":
    for n, fn in sorted(globals().items()):
        if n.startswith("test_") and callable(fn):
            fn()
            print("ok", n)
