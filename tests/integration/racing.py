"""Requests at the same moment, for the tests of check-then-write races."""
import threading
from concurrent.futures import ThreadPoolExecutor


def at_once(*calls):
    """Run the calls at the same moment, each in its own thread; their results in order."""
    gate = threading.Barrier(len(calls))

    def go(f):
        gate.wait()
        return f()
    with ThreadPoolExecutor(len(calls)) as pool:
        return [x.result() for x in [pool.submit(go, f) for f in calls]]
