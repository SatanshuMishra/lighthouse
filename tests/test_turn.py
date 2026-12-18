import fcntl
import os
import threading
import time
import unittest
from unittest import mock

from lighthouse_tool import turn
from tests import scratch

JOIN_SECONDS = 10
POLL_SECONDS = 0.02


def entered_turn(command, entered):
    with turn.held(command):
        entered.set()


def wait_for(condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(POLL_SECONDS)
    return condition()


class TurnTest(unittest.TestCase):
    def setUp(self):
        self.home = scratch.make_home(self)
        patcher = mock.patch.dict(os.environ, {"HOME": self.home})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.lock = os.path.join(self.home, ".mitosis", "test-run.lock")
        self.mark = os.path.join(self.home, ".mitosis", "test-run.waiting", str(os.getpid()))
        os.makedirs(os.path.dirname(self.lock))

    def held_lock(self, text):
        descriptor = os.open(self.lock, os.O_RDWR | os.O_CREAT, 0o644)
        self.addCleanup(os.close, descriptor)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        os.ftruncate(descriptor, 0)
        os.pwrite(descriptor, text.encode("utf-8"), 0)
        return descriptor

    def test_a_second_holder_waits_marked_until_the_first_releases(self):
        descriptor = self.held_lock("1\nthe pipeline's test run\n")
        entered = threading.Event()
        waiter = threading.Thread(target=entered_turn, args=("x", entered), daemon=True)
        with mock.patch("sys.stderr"):
            waiter.start()
            self.assertTrue(wait_for(lambda: os.path.exists(self.mark), JOIN_SECONDS))
            self.assertFalse(entered.is_set())
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            waiter.join(JOIN_SECONDS)
        self.assertFalse(waiter.is_alive())
        self.assertTrue(entered.is_set())
        with open(self.lock, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{}\nx\n".format(os.getpid()))
        self.assertFalse(os.path.exists(self.mark))

    def test_an_ancestor_holding_the_turn_is_not_waited_for(self):
        self.held_lock("{}\nthe pipeline's test run\n".format(os.getpid()))
        entered = threading.Event()
        inside = threading.Thread(target=entered_turn, args=("x", entered), daemon=True)
        inside.start()
        inside.join(JOIN_SECONDS)
        self.assertFalse(inside.is_alive())
        self.assertTrue(entered.is_set())
        self.assertFalse(os.path.exists(self.mark))


if __name__ == "__main__":
    unittest.main()
