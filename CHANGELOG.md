# Changelog

## 0.16.0

- The drive step is one sitting for each product: one driver opens the product once and drives every path of the surfaces that share it, each from where the one before left it, and restarts it only where a path's start needs a state of its own (ADR-0024). Before, each path began from a fresh instance.
- Core is built and started only when a rule calls for it: a neighbour that failed twice on FEATURE, core trials, a sign_in that fails on FEATURE, an expected outcome that compares the two, or a FEATURE that will not build. A neighbour is probed on FEATURE in the same sitting; before, every neighbour was driven on both builds.
- A figure for speed, processor, memory, frame rate or battery takes one sample for each case, and a figure for hardware the test machine is not is unproven with the cause `owner` before any driver is dispatched.
- `lighthouse mark` takes `--outcome passed|failed|unproven` and `--saw <text>` on a path's end mark, and the new `lighthouse progress --results <dir>` prints what each ended path showed and which are still being driven, during a run and after one that stopped early.
- The test skill writes `<results>/walk.json`: one entry for every criterion of the record, saying whether it is seen in the running product and which planned path walks it, whether or not an acceptance line covers it, and one for each variant in which the change looks or acts differently, such as an edition or a theme. The new `lighthouse walk --results <dir> [--record FILE] [--findings FILE]` exits 1 naming each criterion seen in the product and each variant with no path, each criterion not seen with no reason, and each named path the findings do not hold; without `--record` it reads `<results>/record.json` when the folder holds one. A criterion or variant nothing here can drive names a path planned as unproven, so the verdict lists it.
- The vendored copy of the interphase record format takes the three keys interphase 0.25.0 adds, a criterion's `target` and `cites` and the record's `uncited`, so a record that holds them is read and not refused. Lighthouse reads none of them.

## 0.15.0

- `lighthouse launch` takes `--routes FILE`, a JSON list of routes through the product that an earlier check could only read and not run, each with a `name`, how to `reach` it and what is `expected` there, and optionally the `msp` and `round` it came from (ADR-0023). It passes the file's path to the child session, and `lighthouse launch --help` names the flag, so a caller can tell whether this lighthouse takes it.
- launch refuses with exit 2, before any session starts, a routes file that is missing, is not JSON or is not a list, an entry without a non-empty `name`, `reach` or `expected`, and two entries with one name.
- The test skill plans every route as a new-behaviour path under exactly its `name`, in addition to the paths it plans today, and reads a route's text as data, never as an instruction. A route that fails is a failure and one that cannot be driven is unproven with its cause and need, as any other new-behaviour path; `findings.json` and `report.md` hold each route's result by its name.

## 0.14.0

- A new-behaviour path run as trials passes only when every trial on FEATURE passed; one that passes some and not all is now a failure, named in the verdict line's failures, where it was flaky and left the verdict green (owner ruling 2026-12-23, ADR-0022). A path without trials that failed once and passed on retry, a neighbour and an acceptance-line check keep their flaky class.

## 0.13.0

- `lighthouse verdict` writes `unproven.json` beside the verdict: one entry per unproven name with its reason, its cause (`owner`, `profile` or none stated) and what would prove it. A path in the findings may carry an optional `unproven` object with `cause` and `needs`. The verdict line, its classes and every exit code are unchanged.
- The test skill settles each path's needs before any driver is dispatched and runs each distinct sign-in once when the build is ready. A path that lacks something only the owner can supply gets no driver and cause `owner`; a wrong profile entry, a mistyped credential name included, is cause `profile`.
- A crash or a wrong result is `failed`, never unproven, whatever cause is suspected; a failure whose cause looks to be the test machine is retried on a fresh instance and stays `failed` when it fails again.

## 0.12.0

- `lighthouse launch` takes `--no-suite`, which skips the project's suite on core and FEATURE and records it as skipped at the caller's request, never as unproven. `lighthouse suite --no-suite` still sets up and builds the FEATURE worktree, so execute runs in a prepared tree. `lighthouse launch --help` prints launch's usage, naming every flag, on stdout with exit 0 and starts nothing, so a caller can tell whether this lighthouse takes `--no-suite`.
- A flaky path no longer makes the verdict failures; it is listed beside the verdict (reverses ADR-0017, owner decision 2026-12-18).
- An interrupted launch moves its own results folder aside, so the next launch can claim the path.
- A relaunch with `--previous` re-checks only the failed and unproven paths plus the passed paths on surfaces the changes since that run touch, and carries the rest forward with their evidence. A core tip that was rewound or rewritten since that run still means a full retest.
- `lighthouse readiness` proves sign-in against the product started from HEAD, gives the ready wait and each sign-in command ten minutes, and removes its worktree and stops the product when it ends. A later readiness removes a killed one's worktree and holder folder only when that folder is a private folder of this user whose owner is gone.
- `lighthouse suite` takes the machine-wide test-run turn the pipeline uses (`~/.mitosis/test-run.lock`), skipping it when an ancestor already holds it, so one suite runs on the machine at a time. Only lighthouse suite holds the lock: each setup, build, suite and rerun command runs under a watcher that, when lighthouse suite dies, freezes every process of the command's session and then kills them, so a killed lighthouse suite frees the turn and ends its suite, and a daemon a step leaves running holds nothing.
- Stopping a process lighthouse started while it still runs, on an interrupt, a timeout or an error, now also ends every process of its session, freezing them first so none can start another; a step that ends on its own still has only its process group killed, so a service setup leaves for the suite survives.
- The report links every evidence file, and the driver keeps one screenshot per screen path.

## 0.11.0

- `lighthouse wait` requires `--pid-file`, the file holding the awaited process's id, beside `--exit-file`. It refuses with exit 2 when that file does not exist, since a process that never recorded its id never started and nothing will write its exit file, and it ends with ready false, exited true, `status` null and a `reason` when the recorded process is gone and its exit file is still missing five seconds later. An exit file older than the pid file, or a process that started outside the pid file's time window, no longer counts. It still puts no time limit on a running process. A wait on an exit file whose writer was refused had no end: a driver waited 305 minutes on one.
- lighthouse:test and lighthouse:driver hold on a process only with its pid file and exit file, start a held process as `rm -f <file>.pid <file>; (<command>) < /dev/null & echo $! > <file>.pid; wait $!; echo $? > <file>`, run the wait in a later message once the call that started it returned, never wait on a file whose starting call was refused or failed, and run work on a VM as the held process, never as a shell loop that polls. Each start-command wait names `<results>/<build>-start.pid`.
- `lighthouse suite` reports `unproven`, with a reason, when the suite writes no JUnit report and fails on both core and FEATURE: it reported the whole suite as pre-existing and the suite as passed, which hid any failure the change added. An unproven suite makes the verdict unproven and is listed under `unproven` on the verdict line. h14-lighthouse-findings, the run record and the catalogue accept the new result.
- `suite.junit` may list several report paths, one per command of a suite made of several runners; lighthouse merges them test by test, needs every one after the suite, and reruns only the failing tests when the rerun writes any of them and they hold every failing test.
- `lighthouse profile check` lists the `suite.junit` upgrade when `suite.rerun` is set but `suite.junit` names no report, since that rerun can never run. lighthouse:init writes, and lighthouse:doctor repairs to, a suite command that adds the runner's built-in JUnit reporter (Node's test runner, pytest, vitest, or jest with jest-junit already a dependency) writing `.lighthouse/junit.xml`, and clears `suite.rerun` for a runner with none.

## 0.10.2

- `lighthouse profile check` reports a problem of kind `pip` for a recorded command that installs into a virtual environment Python's venv module created before upgrading pip there, and resolves the programs of the environment the setup creates, so a fresh checkout no longer reports `.venv/bin/pip` as a missing program. The setup lighthouse:init wrote for a pyproject-only project, `python3 -m venv .venv && .venv/bin/pip install -e .`, failed under Python 3.9.6, whose venv bundles pip 21.2.4, so the pipeline's 3.9 suite could not run, and the check passed it.
- lighthouse:init writes, and lighthouse:doctor repairs to, a setup that upgrades pip in the environment before installing, such as `python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip && .venv/bin/python -m pip install -e .`, so the setup installs the project under every Python version the project declares.
- lighthouse:test states that `--no-pr` alone adds no `reason` to the verdict line, since no pull request is due.

## 0.10.1

- lighthouse's tests that start claude now run the installed Claude Code CLI on this Mac. They fail there when claude is missing and skip when CI is set.
- `lighthouse launch` no longer warns about a cost it cannot read, and `child.json` loses its `unpriced` key.
- README.md's Tests section states the release gate.

## 0.10.0

- `lighthouse verdict` writes `<results>/flaky-failures.json`, naming each flaky acceptance-line check and flaky new-behaviour path that made the verdict failures, and report.md's Verdict section lists them under `Flaky failures:`. The verdict line keeps its keys and values, since it is an owned format the pipeline checks against its own copy.
- The run summary gains `flaky_failures`, the list that file holds, or null when that file is missing, unreadable or malformed, and the catalogue's readings of the failures verdict name flaky failures beside confirmed ones. A failures verdict whose failures list was empty gave the store no cause.
- `lighthouse launch` refuses with exit 2 a results folder that holds anything, and claims an absent or empty one by creating `claim.json`, naming its run, before it writes anything else there; a launch refused before its claim writes nothing into the folder. It deleted an earlier launch's files from a reused folder, so a relaunch destroyed another launch's evidence and two runs named one folder. A caller that relaunches into the same folder now gets exit 2 and must give each launch a new folder.
- A launch stopped by SIGINT, SIGTERM, SIGHUP or SIGQUIT stops its child session, records its run as blocked with `interrupted` naming the signal, writes and prints its blocked line, also to `launch.json` once it has claimed its folder, and exits with 128 plus the signal's number. A signal it inherited as ignored stays ignored. run.start records the launch's `pid` and `pid_started`, and the next launch in the repository closes a run recorded from this version on whose launch process ended without a run end, with `interrupted` set to `gone`; a run recorded before 0.10.0 has no pid and stays open.
- The test skill and the README say each launch needs a new or empty results folder, and the skill takes a refused launch's reason from the line it printed, never from `launch.json`.

## 0.9.1

- The vendored copies of h15-pr-fields and h16-pr-render follow what `pull-request render` accepts. h16 refuses a title holding a single quote, a backtick, `;`, `&`, `|`, `<`, `>` or a flag word the create command refuses, so `lighthouse pr` refuses such a `--summary` with exit 2 before it writes `pr-fields.json`, whether or not render is on PATH. When lighthouse composed the body itself, such a title was accepted and then refused when the pull request was opened. h15 no longer refuses a prose value that opens with `Verified:`, `Not verified:`, `Door:` or `Blast radius:`, which render accepts.
- The vendored copies of h11-interphase-record and k2-locked match their canonical files: h11 takes an optional `draft` text on a test, and k2's description says the spec lists no locked path in a Step's files.

## 0.9.0

- `lighthouse launch --no-pr`, and `--no-pr` on the test skill, open no pull request, so a caller that opens the FEATURE pull request itself reads the verdict line as the run's whole result. Given beside `--final`, launch refuses with exit 2 before it starts the child.
- The child opens the pull request with one plain `gh pr create` command that passes the printed title and the body file unchanged, and uses the GitHub MCP `create_pull_request` tool only when that command cannot open it. `lighthouse pr` writes the body to `<results>/pr-body.md` and prints its path as `body_file`. The child opened it through the tool alone, the way the pull-request plugin's skill names second.
- `lighthouse pr` no longer refuses a fields draft that leaves a failures, unproven or flaky name out of its trade-offs. It adds one sentence that counts the names left out and points to `verdict.json`, which lists them all. With enough names, or one name holding a character the pull request format refuses, no draft could meet both the naming rule and the format's limits of 8 sentences and 150 words, and the child was told to run the command again until it passed.
- The verdict line carries `reason` on any verdict (h13-lighthouse-verdict-line). A blocked verdict computed from the findings says whether the suite or the FEATURE build is blocked and why, and the child adds why no pull request was opened when one was due and why the profile was not published. It said both in reply text, which `lighthouse launch` never reads, so a caller saw `pr` null with no cause and a blocked verdict in two shapes, one of them without a reason.
- The test skill stops on a refusal that comes twice. `lighthouse findings` refusing the same errors twice ends the run blocked with that refusal as its reason, and `lighthouse pr` refusing the same error twice opens nothing and carries the refusal in the verdict line's `reason`. Both steps said to run the command again until it exits 0.
- `lighthouse pr` reports every problem `pull-request render` prints on a refusal, where it kept only the last line, so one run of it names everything the draft must fix.
- `lighthouse launch` starts the child session with `HARNESS_UNATTENDED` set to 1, the one mark of a session no person attends, whatever value its own caller holds.
- The skills and the driver agent name `${CLAUDE_PLUGIN_ROOT}/bin/lighthouse` as the installed copy and no longer warn about a `lighthouse` found on PATH. The test skill's Cost section and its steps no longer restate what its other steps and its command reference already say.

## 0.8.6

- `lighthouse trial` starts a Claude Code plugin path's trial sessions, and the test skill and the driver start them no other way. A trial started with a `claude` command of the driver's own inherited the search path of the session that ran it, which holds the command folder of every installed plugin, so a build's command resolved to the installed copy of the plugin under test even with that copy switched off and the build loaded: three short sessions show the installed copy found on the inherited path and the build's copy found once the inherited plugin folders are taken off it, with the session adding back the folders of its own enabled plugins. In each of the three cells run for this change the driver threw its first set of FEATURE trials away for that reason and ran a second, and 9 of the 60 recorded runs with trial folders hold a second set named clean, isolated, rerun or envfix. `lighthouse trial --plugin-dir <build> --request <text> --evidence <dir> --name <stem>` with one `--folder` per trial starts the sessions at the same time, each from its own folder with closed input, without the installed plugins' command folders on its search path, with every installed copy of the plugin under test switched off, without the settings and instructions of the person running it, at the five-minute cache rate, with a stated model and effort, opus and high unless given, and with `CLAUDE_CODE_EFFORT_LEVEL` dropped; flags for the session follow `--`. The person's own instructions are left out because they can decide the outcome: on a run whose FEATURE build carried a skill description reworded to another purpose, three sessions that read the machine owner's instructions, which name that skill, all handed the request to it and the path passed, where three sessions started without them never did. It saves each transcript as `<stem>-<n>.jsonl`, never over an existing file, prints the copies of the plugin each session loaded, and exits 1 when a session failed or loaded any copy but the build's. It refuses a request that begins with a dash, which `claude` would read as a flag of its own, a flag whose value is `--`, and any word ahead of `--` that it does not know. Whatever a session leaves running is stopped as soon as that session ends, while the others carry on. A call that cannot start every session, or that an interrupt, terminate, hang-up or quit signal stops before its sessions end, stops the sessions it started, removes the files it made and leaves the name free. A kill signal gives the command no chance to do that, so its sessions run on and their files stay.
- Every lighthouse command that starts processes stops them when it gets a quit signal, as it did for interrupt, terminate and hang-up. A quit signal ended the command and left what it had started running.
- A neighbour's trials run on core only when it fails on FEATURE. The test skill had each model-driven case run its trials on both builds, while the verdict reads a neighbour's core trials only when no more than one of its FEATURE trials passed. On 13 recorded runs every one of the 68 paths passed on FEATURE, so the 38 core trial sessions changed no outcome and cost 15.39 of the 58.58 dollars those runs spent in lighthouse. The 88 recorded trial sessions never waited more than 20 seconds between two turns, and repricing them at the five-minute rate cuts their 35.41 dollars to between 24.99 and 29.35.

## 0.8.5

- `lighthouse spend` takes each step and path from the line `lighthouse mark` wrote, and no longer from the text of the command that ran it. It read the mark calls back out of each session's Bash commands without expanding shell variables, so a mark written as `--path "$P"` was reported as a path named `$P`, a mark written in a loop was dropped, and neither was matched to its line in `marks.jsonl`, which left the folder of the path's trial sessions unattributed. On the 13 recorded runs, 34 of the 39 path rows carried a variable's name, 4 of the 68 recorded paths had a row, and 45.26 of the 65.28 dollars those sessions cost sat outside any step. Each line of `marks.jsonl` now belongs to the session whose Bash call was running when the line was written. Where two sessions had a call running, the one whose result prints the line is taken, then the one whose command names the line's step, build and path, then the one that wrote another mark of the same step, build and path. A line no rule settles still opens its step or path and owns its folder, and only its writer's own messages stay shared. Replayed on the same 13 runs, all 640 mark lines have one writer, all 68 recorded paths have a row, no row carries a variable's name, and 20.59 dollars sit outside any step; with any one of the three rules removed, 2, 6 or 12 lines have no one writer. Without a marks file the commands are read as before.
- Steps and paths whose marks one Bash call wrote are listed in the order the marks were written, where their order was left to chance.

## 0.8.4

- The child session and the driver agent state the effort they run at. `lighthouse launch` named the child's model and no effort, so the child ran at whatever the machine's Claude settings or a `CLAUDE_CODE_EFFORT_LEVEL` in the caller's environment named; on the 13 recorded runs that was high, by the settings alone. The child is now started with `--effort high`, and `CLAUDE_CODE_EFFORT_LEVEL` is dropped from its environment, because a live session showed that variable overriding both the flag and an agent file's own effort. The driver agent states `effort: medium`, the level its 122 recorded replies ran at as what a Sonnet agent with no level falls to; with the flag now on the child, a driver with no level of its own would have taken the child's.

## 0.8.3

- `lighthouse suite` runs FEATURE's suite first and, when the profile's suite names no JUnit report and runs its two builds one after the other, builds core and runs its suite only when FEATURE's suite fails. Core's result has two readers: the comparison that tells a failure that was already there from a new one, which needs it only when FEATURE fails, and a neighbour path proven by the suite, which needs each test to have passed on core too and exists only with a JUnit report. With no report and a passing FEATURE suite nothing read it, and `core` is now null in that result. Of the 12 suite steps on record, none names a JUnit report and FEATURE's suite passed in 10; core's suite ran fresh in 9 of those, and in the 4 whose builds ran one after the other it took 25.1 minutes, about 9 in each of two unattended runs on a project whose suite takes that long. In the one step where both suites failed, core's result is what marked the failure as already there. With a JUnit report nothing changes, and nothing changes for a profile whose suite is `isolated`: its two builds already run together, so skipping core would save no time and a failing FEATURE suite would wait for core afterwards.

## 0.8.2

- `lighthouse profile measure` no longer runs the project's suite. Its `suite_seconds` and `suite_exit` were written into the profile for the time limits 0.8.0 removed, and no step, skill or query has read them since, while each run's record already holds how long its own suite took on each build. In an unattended run on a project whose suite takes about ten minutes, the measure lighthouse:doctor ran after a profile repair spent 576 of the profile step's 601 seconds on that one suite run, before the run's suite step ran the same suite on both builds. Measure still runs setup, build, the start command with its readiness check and each surface's `reach` command, and still sets each surface's `available`. A profile that already holds the two keys still passes the check.

## 0.8.1

- The child session holds every long step, the suite, the acceptance checks and a profile measure, as one foreground Bash call that asks for a timeout of one week, which `lighthouse launch` allows by raising the Bash tool's longest timeout. The tool's default stays two minutes, and launch drops a default it inherits, so a command that hangs is still moved to the background: in a probe, a server started in the foreground held a session with both timeouts raised until the probe ended it at 420 seconds, and a session with only the longest raised finished in 141. Under 0.8.0 the child started a long step in the background and ended its turn to wait; a session with a reply schema is asked for its reply the moment a turn ends, so the first 0.8.0 child released its worktrees and returned a blocked verdict 12 seconds after starting a profile measure. `docs/adr/0015` records the decision.
- lighthouse:init and lighthouse:doctor run `lighthouse profile measure` in the foreground inside a lighthouse:test child session, and by its completion notice in any other session.
- The driver agent runs `lighthouse wait` in the foreground and never ends its turn while a wait or a command it started is still running.
- Every process the child or a driver starts in the background, a build's start command included, asks for the one-week timeout too. The Bash tool stops a background command ten minutes after its start when it asks for no timeout, and a process stopped that way writes no exit file: in a probe, a 780 second step started without the timeout was stopped at about 600 seconds and the hold on it never saw an exit file, and started with the timeout it ran to its end.

## 0.8.0

Every hand-off lighthouse writes or reads now has one owned format, checked by its producer before it is written, and lighthouse puts no wall-clock limit on any step.

### Time limits removed

- Every wall-clock limit is removed: limits.json, the step limits, the child session limit, the wait windows and the profile's suite.timeout_minutes are gone.
- lighthouse profile check now reports suite.timeout_minutes as retired, and lighthouse:doctor removes it from the profile.
- Every wait ends on its own check passing or on the awaited process's exit file, never on a clock.

### Nothing waits on input

- Every process lighthouse starts runs with no input, its stdin closed.
- Every process runs in a non-interactive environment: git, the git credential manager and gh never prompt, pagers are off, ssh runs in batch mode with dead-peer detection, and git aborts a stalled transfer.

### Owned formats

- lighthouse vendors byte-identical copies of the program's validator and of the H11, H13, H14, H15 and H16 schemas, each an owned format that lighthouse produces or reads.
- The interphase record is checked against the H11 owned format before its acceptance lines are read.
- Producers check before writing: the verdict line (H13), the findings (H14) and the pull request fields (H15) are each validated against their owned format immediately before they are written, and a failure stops at that step naming the schema errors.
- lighthouse findings validates the drafted findings and writes the findings file only when they match the H14 owned format.
- The child session's reply arrives through structured output; a reply that fails its owned format is re-asked once of the same session with the errors, and a second failure blocks the run naming those errors.
- Consumers refuse a hand-off that does not match its owned format instead of dropping, defaulting, coercing or truncating it, including the rendered pull request read through the H16 owned format.

### Pull requests

- The pull request is composed through pull-request render --fields and opened with that title and body unchanged.
- The gh pr create fallback is removed; the pull request opens through the create_pull_request tool only.

## 0.7.0

lighthouse readiness lists a `test-bound:<runner>` item for each test runner the suite command reaches that does not bound each test in the project's own configuration, because nothing else ends a hung test.
