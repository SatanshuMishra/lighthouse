# A results folder belongs to one launch

Status: accepted

lighthouse launch refuses a results folder that holds anything, and claims an absent or empty one by creating claim.json in it exclusively, holding the run id, before it writes anything there. A launch refused before its claim writes nothing into the folder; the caller reads the reason from the refusal line launch printed. Before this, launch deleted a fixed list of an earlier run's files from the folder and ran again into it, so two runs in the metrics store named one folder, an interrupted launch's evidence was deleted by the relaunch, and a refused launch overwrote an earlier launch's launch.json with its own blocked line. The pipeline audit of 2026-12-07 found feat-release-driven-stacks relaunched into the folder its interrupted first launch used, leaving that first run with a start and no end.

A pipeline drive that relaunches lighthouse into the same folder now gets the refusal, exit 2, and must give each launch its own folder.

A launch interrupted by SIGINT, SIGTERM, SIGHUP or SIGQUIT sets its own folder aside on the way out: after it ends its run and writes its blocked launch.json, it stops its start commands, removes its worktrees and renames the folder to `<results>.<run>`, with the run read from claim.json and `-2`, `-3` added when that name exists, so the next launch may use the same path. Every other non-empty folder, a finished run's included, is still refused. A launch killed by SIGKILL runs no handler and leaves its folder in place.

## Considered options

- Moving an earlier launch's files aside before running: keeps the caller's contract, but still reuses the path, so two run records still name one folder.
- Choosing a fresh folder inside lighthouse: breaks callers that read and retest from the folder they passed.
- Keeping the clearing and recording the folder's earlier runs: keeps deleting evidence an interrupted run never reported.
