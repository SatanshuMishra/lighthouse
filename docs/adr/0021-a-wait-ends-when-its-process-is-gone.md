# A wait ends when the process it waits on is gone, and a suite with no per-test results that fails on both builds is unproven

Status: accepted; amends ADR-0012's considered option on waiting on a process id

`lighthouse wait` takes `--pid-file` beside `--exit-file`, both always required. It refuses at once when the pid file is missing, because a process that never recorded its id never started and nothing will write its exit file. While it waits, it ends when the recorded process is gone and its exit file is still missing a short grace later, printing status null and a reason. It still puts no time limit on a process that runs. A wait now ends on its check, its exit file, or its process's end, so no run can sit on an exit file whose writer was refused or stopped. On the auth-renewal-clock-skew run a driver waited 305 minutes on such a file, because the command that was to write it was refused in the same message as the wait.

ADR-0012 rejected waiting on a process id because a command started with run_in_background does not tell the session its id. The hold pattern now writes the id itself, `rm -f <file>.pid <file>; (<command>) < /dev/null & echo $! > <file>.pid; wait $!; echo $? > <file>`, as every start command already did. An exit file older than the pid file, or a process that started outside the pid file's time window, does not count, so a stale exit file or a reused id cannot end or hold a wait. Removing both files before each start means a wait sent too early is refused rather than reading an earlier attempt's files.

`lighthouse suite` compares by exit status alone when the suite writes no JUnit report. When such a suite failed on both builds, it reported the whole suite as pre-existing and the suite as passed, which hid any failure the change added. That outcome is now `unproven`, a suite result that makes the verdict unproven and names the suite. `suite.junit` may list several reports, so a suite of several runners compares and reruns test by test.

## Considered options

- A time limit on each wait: ends healthy long holds, and the owner's rule bounds cost by structure, not by timers.
- Keep the pid optional: the failure it closes came from an agent that waited without starting its writer, so an optional guard would not have fired.
- Keep exit-only both-fail as passed with a note: a regression the change adds would still reach the merge as green.
- Skip core's rerun when the suite writes no report: saves one pass but loses the check that tells a flaky core failure from a real one.
