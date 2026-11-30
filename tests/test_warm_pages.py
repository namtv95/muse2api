"""Offline regression: a chat page is parked per account and reused only while the store's cookies are the ones it
had (never the store's cookies over a live page), one page per account, closed after warm_idle or when off.

Run: python tests/test_warm_pages.py [path/to/engine.py]; no account, network or Chromium.
"""
import importlib.util
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
target = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "engine.py")
spec = importlib.util.spec_from_file_location("candidate_engine", target)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
E = m.MuseEngine
clock = [1000.0]
m.time = SimpleNamespace(time=lambda: clock[0], monotonic=lambda: clock[0], sleep=lambda s: None)


def engine(warm=True, idle=900):
    e = object.__new__(E)
    e.cfg = SimpleNamespace(warm_pages=warm, warm_idle=idle)
    e._local = threading.local()
    e.closed = []
    e._close_page = lambda: (e.closed.append(e.page.name) if e.page is not None else None,
                             e._put_fields({}))
    return e


def open_page(e, acc, name):
    e.page = SimpleNamespace(name=name)
    e.current_acc_id = acc
    e.current_context_id = "ctx-" + name


def in_thread(fn):
    out = []
    t = threading.Thread(target=lambda: out.append(fn()))
    t.start()
    t.join()
    return out[0]


C1 = {"session": "a"}


def test_reused_by_the_next_request_of_that_account():
    e = engine()
    open_page(e, "acc1", "p1")
    assert e.park_page("acc1", C1) and e.page is None and e.closed == []
    # another request thread of the same account takes it, with its context
    got = in_thread(lambda: (e.adopt_page("acc1", dict(C1)), e.page.name, e.current_context_id))
    assert got == (True, "p1", "ctx-p1"), got
    assert in_thread(lambda: e.adopt_page("acc1", C1)) is False      # taken once only


def test_other_account_never_gets_it():
    e = engine()
    open_page(e, "acc1", "p1")
    e.park_page("acc1", C1)
    assert in_thread(lambda: (e.adopt_page("acc2", C1), e.page)) == (False, None)
    assert e.closed == []


def test_changed_cookies_close_the_page():
    # a renewal / keepalive / import changed the store's cookies: the page's own may be the old ones
    e = engine()
    open_page(e, "acc1", "p1")
    e.park_page("acc1", C1)
    assert in_thread(lambda: (e.adopt_page("acc1", {"session": "b"}), e.page)) == (False, None)
    assert e.closed == ["p1"]


def test_idle_page_is_closed():
    e = engine(idle=900)
    open_page(e, "acc1", "p1")
    e.park_page("acc1", C1)
    clock[0] += 901
    assert in_thread(lambda: e.adopt_page("acc1", C1)) is False and e.closed == ["p1"]


def test_one_page_per_account_and_idle_ones_swept():
    e = engine(idle=900)
    open_page(e, "acc1", "p1")
    e.park_page("acc1", C1)
    open_page(e, "acc1", "p2")
    e.park_page("acc1", C1)
    assert e.closed == ["p1"]
    open_page(e, "acc2", "q1")
    e.park_page("acc2", C1)
    clock[0] += 901
    open_page(e, "acc3", "r1")
    e.park_page("acc3", C1)                   # the old ones of acc1 / acc2 are closed on this park
    assert sorted(e.closed) == ["p1", "p2", "q1"], e.closed
    assert e.drop_warm_pages() == 1 and sorted(e.closed) == ["p1", "p2", "q1", "r1"]


def test_off_or_wrong_account_closes_instead():
    e = engine(warm=False)
    open_page(e, "acc1", "p1")
    assert e.park_page("acc1", C1) is False and e.closed == ["p1"]
    e = engine()
    open_page(e, "acc2", "p2")                 # the page belongs to another account than the lease
    assert e.park_page("acc1", C1) is False and e.closed == ["p2"]


def test_dispose_keeps_the_threads_own_page():
    e = engine()
    open_page(e, "acc1", "p1")
    e.park_page("acc1", C1)
    open_page(e, "acc2", "mine")
    assert e.drop_warm_pages("acc1") == 1
    assert e.closed == ["p1"] and e.page.name == "mine" and e.current_acc_id == "acc2"


if __name__ == "__main__":
    for n, fn in sorted(globals().items()):
        if n.startswith("test_") and callable(fn):
            fn()
            print("ok", n)
