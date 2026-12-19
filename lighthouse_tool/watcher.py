import contextlib
import os
import select
import signal
import subprocess
import sys
import threading
from typing import List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lighthouse_tool import process_tree  # noqa: E402

UNSTARTED_EXIT = 127


def reported_end(step: "subprocess.Popen[bytes]", ended: int) -> None:
    os.write(ended, str(step.wait()).encode())
    os.close(ended)


def ended_like(returncode: int) -> int:
    if returncode >= 0:
        return returncode
    number = -returncode
    with contextlib.suppress(OSError, ValueError):
        signal.signal(number, signal.SIG_DFL)
    os.kill(os.getpid(), number)
    return 128 + number


def session_ended() -> int:
    process_tree.kill_session(os.getsid(0))
    os.killpg(os.getpgrp(), signal.SIGKILL)
    return -signal.SIGKILL


def main(arguments: List[str]) -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    holder = int(arguments[0])
    try:
        step = subprocess.Popen(arguments[1:])
    except OSError as error:
        sys.stderr.write("lighthouse watcher: {} could not start: {}\n".format(arguments[1], error.strerror or error))
        return UNSTARTED_EXIT
    ended_reader, ended_writer = os.pipe()
    threading.Thread(target=reported_end, args=(step, ended_writer), daemon=True).start()
    readable, _, _ = select.select([holder, ended_reader], [], [])
    if holder in readable:
        return session_ended()
    return ended_like(int(os.read(ended_reader, 32)))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
