# An interrupted or gone launch ends its run

Status: accepted; extends ADR-0009, under which only lighthouse launch writes lighthouse's runs to the metrics store

A launch stopped by SIGINT, SIGTERM, SIGHUP or SIGQUIT after its run.start stops the child session's process tree and writes its run.end and run summary as blocked, with interrupted naming the signal and the reason naming it, then exits 128 plus the signal's number. A launch that dies without catching a signal cannot write its own end, so run.start records the launch process's pid and the start time process_tree reads for it, and the next launch in the same repository closes each run whose launch process is gone: a run.end and summary with verdict blocked, interrupted gone, and a null ended and run_seconds, because no source holds when that process ended. A run whose process lives, whose run.start has no pid, that has a run.end, or that belongs to another repository is left as it is, so runs recorded before this change stay open.

Two launches starting at once in one repository may both close the same gone run, and a gone launch's pid reused by a process started in the same second makes the gone run look alive.

## Considered options

- A lock held in the results folder: depends on the folder surviving and on every launch holding a lock file.
- Leaving a run without an end for the pipeline or the store's reader to flag: the store would keep runs that appear to run forever, the defect the pipeline audit of 2026-12-07 recorded.
- Closing a run with no recorded pid by age alone: cannot tell a long run from a dead one, so it could cut a live run's record short.
