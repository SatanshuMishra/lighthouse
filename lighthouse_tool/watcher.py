import contextlib
import os
import shutil
import signal
import subprocess
import sys
import threading
from typing import FrozenSet, List

UNSTARTED_EXIT = 127
LISTING = ("-A", "-o", "pid=,stat=")
ZOMBIE_STATE = "Z"


def listed_processes() -> List[List[str]]:
    lister = shutil.which("ps") or "/bin/ps"
    try:
        listed = subprocess.run([lister, *LISTING], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    except OSError:
        return []
    return [line.split() for line in listed.stdout.splitlines()]


def in_session(pid: int, session: int) -> bool:
    try:
        return os.getsid(pid) == session
    except OSError:
        return False


def other_members(session: int) -> FrozenSet[int]:
    return frozenset(
        int(row[0])
        for row in listed_processes()
        if len(row) == 2 and row[0].isdigit() and not row[1].startswith(ZOMBIE_STATE)
        and int(row[0]) != os.getpid() and in_session(int(row[0]), session)
    )


def killed(pid: int) -> int:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.kill(pid, signal.SIGKILL)
    return pid


def session_ended_with_holder(holder: int) -> None:
    while os.read(holder, 1):
        pass
    session = os.getsid(0)
    ended: FrozenSet[int] = frozenset()
    left = other_members(session)
    while left:
        ended = ended | frozenset(killed(pid) for pid in left)
        left = other_members(session) - ended
    os.killpg(os.getpgrp(), signal.SIGKILL)


def ended_like(returncode: int) -> int:
    if returncode >= 0:
        return returncode
    number = -returncode
    with contextlib.suppress(OSError, ValueError):
        signal.signal(number, signal.SIG_DFL)
    os.kill(os.getpid(), number)
    return 128 + number


def main(arguments: List[str]) -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    holder = int(arguments[0])
    threading.Thread(target=session_ended_with_holder, args=(holder,), daemon=True).start()
    try:
        step = subprocess.Popen(arguments[1:])
    except OSError as error:
        sys.stderr.write("lighthouse watcher: {} could not start: {}\n".format(arguments[1], error.strerror or error))
        return UNSTARTED_EXIT
    return ended_like(step.wait())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
