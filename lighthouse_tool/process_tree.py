import calendar
import os
import signal
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Sequence, Set

from lighthouse_tool import noninteractive

FORWARDED_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)
SIGNAL_EXIT_BASE = 128
LISTING = ["ps", "-A", "-o", "pid=,ppid="]
STATE_LISTING = ["ps", "-A", "-o", "pid=,stat="]
START_LISTING = ["ps", "-o", "lstart=", "-p"]
START_FORMAT = "%a %b %d %H:%M:%S %Y"
PROC_ROOT = "/proc"
PROC_PARENT_FIELD = 4
PROC_START_FIELD = 22
PROC_STATE_INDEX = 0
HALTED_STATES = ("T", "t", "Z", "X")
ENDED_STATES = ("Z", "X")
PROC_FIRST_FIELD_AFTER_NAME = 3
BOOT_LINE = "btime"
LISTING_SECONDS = 30.0
UNREAPED_POLL_SECONDS = 0.05

Handler = Any

owned_processes: Set["subprocess.Popen[bytes]"] = set()
owned_lock = threading.RLock()
stop_begun = threading.Event()
holding = threading.local()
held_signals: List[int] = []


class StopBegun(Exception):
    pass


def reads_proc(root: str = PROC_ROOT) -> bool:
    return os.path.isfile(os.path.join(root, "self", "stat")) and os.path.isfile(os.path.join(root, "stat"))


def proc_fields(root: str, pid: int) -> Optional[List[str]]:
    try:
        with open(os.path.join(root, str(pid), "stat"), encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return None
    name_end = text.rfind(")")
    return text[name_end + 1 :].split() if name_end >= 0 else None


def proc_field(fields: Optional[List[str]], number: int) -> Optional[int]:
    index = number - PROC_FIRST_FIELD_AFTER_NAME
    if fields is None or len(fields) <= index or not fields[index].isdigit():
        return None
    return int(fields[index])


def proc_parents(root: str) -> Dict[int, int]:
    try:
        listed = sorted(int(name) for name in os.listdir(root) if name.isdigit())
    except OSError:
        return {}
    found = {pid: proc_field(proc_fields(root, pid), PROC_PARENT_FIELD) for pid in listed}
    return {pid: parent for pid, parent in found.items() if parent is not None}


def ps_parents() -> Dict[int, int]:
    try:
        listed = subprocess.run(
            LISTING,
            env=noninteractive.environment(os.environ),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=LISTING_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if listed.returncode != 0:
        return {}
    rows = [line.split() for line in listed.stdout.decode("utf-8", errors="replace").splitlines()]
    return {int(row[0]): int(row[1]) for row in rows if len(row) == 2 and row[0].isdigit() and row[1].isdigit()}


def parents() -> Dict[int, int]:
    return proc_parents(PROC_ROOT) if reads_proc() else ps_parents()


def lineage() -> Optional[Set[int]]:
    links = parents()
    own = os.getpid()
    if own not in links:
        return None
    found = [own]
    while links.get(found[-1], 0) > 1 and links[found[-1]] not in found:
        found.append(links[found[-1]])
    return set(found)


def boot_seconds(root: str) -> Optional[int]:
    try:
        with open(os.path.join(root, "stat"), encoding="utf-8", errors="replace") as handle:
            rows = [line.split() for line in handle]
    except OSError:
        return None
    found = [row[1] for row in rows if len(row) == 2 and row[0] == BOOT_LINE and row[1].isdigit()]
    return int(found[0]) if found else None


def proc_started_at(root: str, pid: int, ticks_per_second: int) -> Optional[float]:
    ticks = proc_field(proc_fields(root, pid), PROC_START_FIELD)
    booted = boot_seconds(root)
    if ticks is None or booted is None or ticks_per_second <= 0:
        return None
    return booted + ticks / ticks_per_second


def ps_started_at(pid: int) -> Optional[float]:
    try:
        listed = subprocess.run(
            [*START_LISTING, str(pid)],
            env={**noninteractive.environment(os.environ), "LC_ALL": "C", "TZ": "UTC0"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=LISTING_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    text = " ".join(listed.stdout.decode("utf-8", errors="replace").split())
    if listed.returncode != 0 or not text:
        return None
    try:
        return float(calendar.timegm(time.strptime(text, START_FORMAT)))
    except (ValueError, OverflowError):
        return None


def started_at(pid: int) -> Optional[float]:
    if reads_proc():
        return proc_started_at(PROC_ROOT, pid, os.sysconf("SC_CLK_TCK"))
    return ps_started_at(pid)


def send(pid: int, number: int) -> None:
    try:
        os.kill(pid, number)
    except OSError:
        pass


def send_group(leader: int, number: int) -> None:
    try:
        os.killpg(leader, number)
    except OSError:
        pass


def frozen_tree(root: int) -> Set[int]:
    send(root, signal.SIGSTOP)
    collected = {root}
    own = os.getpid()
    while True:
        found = {pid for pid, parent in parents().items() if parent in collected and pid not in collected and pid != own}
        if not found:
            return collected
        for pid in found:
            send(pid, signal.SIGSTOP)
        collected = collected | found


def proc_states(root: str) -> Dict[int, str]:
    try:
        listed = sorted(int(name) for name in os.listdir(root) if name.isdigit())
    except OSError:
        return {}
    found = {pid: proc_fields(root, pid) for pid in listed}
    return {pid: fields[PROC_STATE_INDEX] for pid, fields in found.items() if fields}


def ps_states() -> Dict[int, str]:
    try:
        listed = subprocess.run(
            STATE_LISTING,
            env=noninteractive.environment(os.environ),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=LISTING_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if listed.returncode != 0:
        return {}
    rows = [line.split() for line in listed.stdout.decode("utf-8", errors="replace").splitlines()]
    return {int(row[0]): row[1] for row in rows if len(row) == 2 and row[0].isdigit()}


def states() -> Dict[int, str]:
    return proc_states(PROC_ROOT) if reads_proc() else ps_states()


def in_session(pid: int, session: int) -> bool:
    try:
        return os.getsid(pid) == session
    except OSError:
        return False


def session_states(session: int) -> Dict[int, str]:
    own = os.getpid()
    return {pid: state for pid, state in states().items() if pid != own and in_session(pid, session)}


def signalled(pid: int, number: int) -> bool:
    try:
        os.kill(pid, number)
    except OSError:
        return False
    return True


def frozen_session(session: int) -> None:
    tried: Set[int] = set()
    while True:
        running = {pid for pid, state in session_states(session).items() if not state.startswith(HALTED_STATES)} - tried
        if not running:
            return
        for pid in sorted(running):
            signalled(pid, signal.SIGSTOP)
        tried = tried | running


def kill_session(session: int) -> None:
    frozen_session(session)
    killed: Set[int] = set()
    while True:
        left = {pid for pid, state in session_states(session).items() if not state.startswith(ENDED_STATES)} - killed
        if not left:
            return
        for pid in sorted(left):
            send(pid, signal.SIGKILL)
        killed = killed | left


def has_exited(process: "subprocess.Popen[bytes]") -> bool:
    if process.returncode is not None:
        return True
    if not hasattr(os, "waitid"):
        return process.poll() is not None
    try:
        return os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    except ChildProcessError:
        return True


def exited_unreaped(process: "subprocess.Popen[bytes]", seconds: Optional[float]) -> None:
    if not hasattr(os, "waitid"):
        process.wait(timeout=seconds)
        return
    deadline = None if seconds is None else time.monotonic() + seconds
    while not has_exited(process):
        if deadline is not None and time.monotonic() > deadline:
            raise subprocess.TimeoutExpired(process.args, seconds or 0)
        time.sleep(UNREAPED_POLL_SECONDS)


def terminated_tree(process: "subprocess.Popen[bytes]", grace_seconds: float) -> Set[int]:
    listed = frozen_tree(process.pid)
    for pid in listed:
        send(pid, signal.SIGTERM)
    send_group(process.pid, signal.SIGTERM)
    for pid in listed:
        send(pid, signal.SIGCONT)
    try:
        exited_unreaped(process, grace_seconds)
    except subprocess.TimeoutExpired:
        pass
    remaining = parents()
    return {pid for pid in listed if pid in remaining and pid != process.pid}


def kill_tree(process: "subprocess.Popen[bytes]", grace_seconds: float = 0.0) -> None:
    if process.returncode is not None:
        send_group(process.pid, signal.SIGKILL)
        return
    stopped_while_running = not has_exited(process)
    lingering = terminated_tree(process, grace_seconds) if grace_seconds > 0 else set()
    for pid in lingering:
        send(pid, signal.SIGSTOP)
    for pid in frozen_tree(process.pid) | lingering:
        send(pid, signal.SIGKILL)
    send_group(process.pid, signal.SIGKILL)
    if stopped_while_running:
        kill_session(process.pid)


def stop(process: "subprocess.Popen[bytes]", grace_seconds: float = 0.0) -> None:
    kill_tree(process, grace_seconds)
    process.wait()


def runs_as_ours(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def is_group_leader(pid: int) -> bool:
    try:
        return os.getpgid(pid) == pid
    except OSError:
        return False


def gone_within(pid: int, grace_seconds: float) -> bool:
    deadline = time.monotonic() + grace_seconds
    while runs_as_ours(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(UNREAPED_POLL_SECONDS)
    return True


def stop_pid(pid: int, grace_seconds: float) -> bool:
    if not runs_as_ours(pid):
        return False
    leader = is_group_leader(pid)
    listed = frozen_tree(pid)
    for found in listed:
        send(found, signal.SIGTERM)
    if leader:
        send_group(pid, signal.SIGTERM)
    for found in listed:
        send(found, signal.SIGCONT)
    gone_within(pid, grace_seconds)
    remaining = parents()
    lingering = {found for found in listed if found in remaining}
    for found in lingering:
        send(found, signal.SIGSTOP)
    for found in (frozen_tree(pid) if runs_as_ours(pid) else set()) | lingering:
        send(found, signal.SIGKILL)
    if leader:
        send_group(pid, signal.SIGKILL)
    return True


def kill_owned() -> None:
    with owned_lock:
        stop_begun.set()
        listed = list(owned_processes)
    for process in listed:
        kill_tree(process)


class Forwarder(NamedTuple):
    previous: Handler

    def __call__(self, number: int, frame: Any) -> None:
        if getattr(holding, "depth", 0):
            held_signals.append(number)
            return
        if not callable(self.previous):
            kill_owned()
            raise SystemExit(SIGNAL_EXIT_BASE + number)
        try:
            self.previous(number, frame)
        except BaseException:
            kill_owned()
            raise


def forwarding() -> Dict[int, Handler]:
    if threading.current_thread() is not threading.main_thread():
        return {}
    previous = {number: signal.getsignal(number) for number in FORWARDED_SIGNALS}
    replaced = {
        number: handler
        for number, handler in previous.items()
        if handler not in (None, signal.SIG_IGN) and not isinstance(handler, Forwarder)
    }
    for number, handler in replaced.items():
        signal.signal(number, Forwarder(handler))
    return replaced


def restored(saved: Dict[int, Handler]) -> None:
    for number, handler in saved.items():
        signal.signal(number, handler)


@contextmanager
def held() -> Iterator[None]:
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    holding.depth = getattr(holding, "depth", 0) + 1
    try:
        yield
    finally:
        holding.depth -= 1
        if not holding.depth:
            arrived = list(held_signals)
            del held_signals[:]
            for number in arrived:
                signal.raise_signal(number)


@contextmanager
def guarded() -> Iterator[None]:
    saved = forwarding()
    try:
        yield
    finally:
        if saved:
            with held():
                restored(saved)
                stop_begun.clear()


def registered(process: "subprocess.Popen[bytes]") -> None:
    with owned_lock:
        owned_processes.add(process)
        refused = stop_begun.is_set()
    if refused:
        raise StopBegun("a stop began before {} could start".format(process.args))


def released(process: "subprocess.Popen[bytes]", grace_seconds: float) -> None:
    with owned_lock:
        owned_processes.discard(process)
    stop(process, grace_seconds)


def spawned(command: List[str], options: Dict[str, Any]) -> "subprocess.Popen[bytes]":
    process = subprocess.Popen(command, start_new_session=True, **options)
    try:
        registered(process)
    except BaseException:
        released(process, 0.0)
        raise
    return process


@contextmanager
def started(command: List[str], grace_seconds: float, **options: Any) -> Iterator["subprocess.Popen[bytes]"]:
    with guarded():
        with held():
            process = spawned(command, options)
        try:
            yield process
        finally:
            with held():
                released(process, grace_seconds)


def in_parallel(calls: Sequence[Callable[[], Any]]) -> List[Any]:
    with guarded(), ThreadPoolExecutor(max_workers=max(1, len(calls))) as pool:
        with held():
            futures = [pool.submit(call) for call in calls]
        return [future.result() for future in futures]
