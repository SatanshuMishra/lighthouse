import contextlib
import os
import signal
import subprocess
import sys
import threading
from typing import List

UNSTARTED_EXIT = 127


def session_ended_with_holder(holder: int) -> None:
    while os.read(holder, 1):
        pass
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
