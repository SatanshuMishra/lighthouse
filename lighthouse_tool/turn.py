import contextlib
import fcntl
import os
import stat
import sys
from typing import Iterator, List, Optional, Tuple

from lighthouse_tool import process_tree

LOCK_FOLDER = ".mitosis"
LOCK_NAME = "test-run.lock"
WAITING_NAME = "test-run.waiting"
WATCHER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "watcher.py")
LOCK_MODE = stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH


def lock_path() -> str:
    return os.path.join(os.path.expanduser("~"), LOCK_FOLDER, LOCK_NAME)


def waiting_folder() -> str:
    return os.path.join(os.path.expanduser("~"), LOCK_FOLDER, WAITING_NAME)


def waiting_mark(pid: int) -> str:
    return os.path.join(waiting_folder(), str(pid))


def holder_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def turn_holder(path: str) -> Optional[int]:
    first = holder_text(path).partition("\n")[0].strip()
    return int(first) if first.isdigit() else None


def held_by_an_ancestor(path: str) -> bool:
    holder = turn_holder(path)
    return holder is not None and holder in (process_tree.lineage() or {os.getpid()})


def running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OverflowError):
        return True
    return True


def dead_marks_removed(folder: str) -> None:
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        if name.isdigit() and not running(int(name)):
            with contextlib.suppress(OSError):
                os.remove(os.path.join(folder, name))


@contextlib.contextmanager
def marked_waiting() -> Iterator[None]:
    folder = waiting_folder()
    mark = waiting_mark(os.getpid())
    try:
        os.makedirs(folder, exist_ok=True)
        dead_marks_removed(folder)
        with open(mark, "w", encoding="utf-8"):
            pass
    except OSError:
        pass
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.remove(mark)


def one_line(text: str) -> str:
    return " ".join(text.split())


def waiting_line(record: str) -> str:
    pid, _, command = record.partition("\n")
    if pid.strip() == "":
        return "waiting for another process to finish its project test run\n"
    return "waiting for process " + pid.strip() + " to finish its project test run: " + one_line(command) + "\n"


def taken_turn(descriptor: int, path: str) -> None:
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    except BlockingIOError:
        pass
    sys.stderr.write(waiting_line(holder_text(path)))
    sys.stderr.flush()
    with marked_waiting():
        fcntl.flock(descriptor, fcntl.LOCK_EX)


def recorded_holder(descriptor: int, command: str) -> None:
    os.ftruncate(descriptor, 0)
    os.pwrite(descriptor, (str(os.getpid()) + "\n" + command + "\n").encode("utf-8"), 0)


@contextlib.contextmanager
def held(command: str) -> Iterator[int]:
    path = lock_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, LOCK_MODE)
    watched, holding = os.pipe()
    try:
        if not held_by_an_ancestor(path):
            taken_turn(descriptor, path)
            recorded_holder(descriptor, command)
        yield watched
    finally:
        os.close(holding)
        os.close(watched)
        os.close(descriptor)


def watched_command(command: List[str], turn_pipe: Optional[int]) -> List[str]:
    return command if turn_pipe is None else [sys.executable, "-I", WATCHER, str(turn_pipe), *command]


def passed_pipe(turn_pipe: Optional[int]) -> Tuple[int, ...]:
    return () if turn_pipe is None else (turn_pipe,)
