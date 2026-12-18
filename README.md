# lighthouse

lighthouse is a Claude Code plugin that proves a FEATURE branch of any kind of software works before it merges into its core branch: the project's own suite on the FEATURE branch, and on the core branch where that result is read, the running product used the way a person or calling program uses it, and the surfaces next to the change. It reports a verdict with evidence, never fixes anything, and opens the FEATURE pull request when the verdict is green or unproven, as a draft for unproven, or when the run is marked final; with `--no-pr` it opens none and its verdict line is its whole result.

## Install

```sh
claude plugin marketplace add SatanshuMishra/lighthouse
claude plugin install lighthouse@lighthouse
```

It needs Python 3.9 or later and git on macOS or Linux, and uses gh when present. It works on its own, with no other plugin.

## Skills

| Skill | Flags | What it does |
|---|---|---|
| `lighthouse:init` | `--repo <path>`, `--unattended` | Reads the codebase and writes `.lighthouse/profile.json`, marking every fact it cannot confirm unconfirmed and every outward-facing action not confirmed safe off-limits. |
| `lighthouse:doctor` | `--repo <path>`, `--unattended` | Runs the profile and credentials checks and repairs the profile, changing only `.lighthouse/profile.json`; runs init when the profile is missing. |
| `lighthouse:test` | `--repo <path>`, `--core <branch>`, `--feature <branch>`, `--results <dir>`, `--previous <dir>` when an earlier run's results folder exists, `--spec <path>` when a spec exists, `--record <path>` when an interphase record holds the acceptance lines, `--final`, `--no-pr` | Starts `lighthouse launch` in the background with run_in_background, waits for its completion notice, reads the verdict line the child session wrote, and ends with that line. The child session, started with `--child`, tests the FEATURE branch against the core branch in bypassPermissions mode. |

Only init and doctor, when a person invokes them directly, ask anything, and only questions about facts, never a credential value. lighthouse:test never asks and runs them with `--unattended`; when `lighthouse profile check` lists upgrades, it runs doctor once for them and carries on whatever doctor does.

lighthouse:test does its work in a child `claude -p` session, so the calling session's history is never re-read. The child never asks anything, never narrows scope to save time, holds for a condition only with `lighthouse wait`, never with a blind sleep, and records an environment problem it cannot fix, such as a throttled VM or a sleeping host, with its paths unproven and that reason.

## Agents

| Agent | What it does |
|---|---|
| `lighthouse:driver` | Drives one surface's product paths with the surface's recorded driver for the lighthouse:test child session, saves evidence where it is told, marks each path with `lighthouse mark`, holds only with `lighthouse wait`, measures contrast only with `lighthouse contrast`, and reports each path's outcome. It runs on Sonnet with a one-hour prompt cache (`experimental.cacheTtl: 1h`), so a long hold for a build or a VM does not rewrite its context. The child dispatches every driver through it and judges what it reports. |

## The profile

`.lighthouse/profile.json` in the repository under test describes how to build, start, reach, sign into and test the project. It is the only thing lighthouse writes into a project: lighthouse:test commits a new or changed profile to the FEATURE branch as its own commit, so it is reviewed in the FEATURE pull request.

| Field | Holds |
|---|---|
| `version` | 1 |
| `sources` | the repository-relative manifest, CI and test-configuration files it was built from |
| `suite` | `command`, run from the repository root; `junit`, a JUnit XML path, a list of paths when the suite runs several commands that each write one, or null; `rerun`, a command run instead of the whole suite to rerun only the failed tests, or null; `isolated`, true when core's and FEATURE's suites can run at the same time |
| `surfaces` | each way the product is used: `name`, `kind`, `paths`, `driver`, `available`, `sign_in` (`method` none, command, token or form, and `command`), `credentials` (names only), `trials` (1, or 3 when model-backed or random) and `reach`, a command that exits 0 when this machine can drive the surface with its driver |
| `credentials` | `file`, the project's own gitignored credentials file or null; `names`, each mapped to `{"production": true or false}` |
| `facts` | each name mapped to `value`, `confirmed` and `recheck` |
| `off_limits` | plain-language actions lighthouse must never take |
| `setup`, `build`, `start`, `test_data` | optional: install, build and start commands, `start.ready`, and how test data is made |
| `measured` | optional, written by `lighthouse profile measure`: the seconds setup, build, the start command and each surface's `reach` command took, the measured commit and `measured_at`; a profile an earlier lighthouse measured may also hold `suite_seconds` and `suite_exit`, which nothing reads |

`suite.rerun` takes the placeholders `{tests}` (the failing test ids as `classname.name`), `{names}` (their name attributes) and `{names_regex}` (`^(<names joined by |>)$`, each escaped), every substitution shell-quoted. It is used only when a JUnit report exists; the whole suite reruns when it is unset or null, no report exists, or the rerun cannot start, writes none of the named reports or lacks a test that failed the first time. When `junit` lists several reports, every one must be readable after the suite runs, and a test failing in any of them counts as failed. `suite.isolated` defaults to false; set it true only when the suite uses no fixed ports, shared databases or shared folders, and `lighthouse suite` then prepares and runs both builds' suites concurrently. `lighthouse profile check` lists a valid profile lacking either key, or lacking `measured`, under `upgrades`, with exit 0, and lists `suite.junit` there when `suite.rerun` is set but `junit` names no report, since that rerun can never run; lighthouse:doctor then adds the runner's built-in JUnit reporter, for Node's test runner, pytest or vitest, or clears `suite.rerun` when the runner has none. `lighthouse profile check` reports a problem of kind `pip` for a command that installs into a virtual environment with the pip its interpreter bundled before upgrading pip there, and treats the programs of a virtual environment the setup creates as present before the setup has run.

`lighthouse profile measure --repo <path>` runs setup and build, never the suite, whose duration no step reads and every run's record already holds, starts the start command and runs its readiness check until it passes, and runs each surface's `reach` command, each once and to its end, then stops the started process. It writes their durations into `measured` and sets each surface's `available` from its `reach` command's exit, and writes no file but `.lighthouse/profile.json`. lighthouse:init runs it once the profile check passes, and lighthouse:doctor runs it when the check lists the `measured` upgrade or after any repair, in the foreground as one Bash call inside a lighthouse:test child session, whose Bash tool `lighthouse launch` lets a call ask for a timeout of one week, and with run_in_background and its completion notice in any other session. No step of a run is cut short for time: a slow step runs to its end and is judged by its exit status alone.

## Credentials

Credential values live in `~/.lighthouse/<repository folder>/credentials.env`, mode 0600, readable by its owner alone, or in the project's own gitignored file when the profile names one. The repository folder is the name of the folder holding the repository's main working tree. Put test accounts only there, typed by you: a name the profile marks production is refused. The profile records names, never values. Only `lighthouse with-credentials` reads the values and puts them into a child process, redacting them from its output, so no value ever appears in the chat, a report or any lighthouse output.

The profile a `with-credentials` call reads decides which names are production and which file holds the values. Without `--profile` it reads `.lighthouse/profile.json` at the root of the repository `--repo` is in, which is what lighthouse:doctor uses. lighthouse:test passes `--profile <results>/profile.json`, its checked copy of the FEATURE profile, because the user's checkout may hold an older profile or none.

## Readiness and answers

`lighthouse readiness` lists the open items before an unattended run: a missing profile, each unconfirmed fact without a stored answer, and each credential name absent or empty in the credentials file. When no credential item is open, it also signs in with each available surface's recorded `sign_in` command against the product started from HEAD in a temporary worktree, after running setup and build there, and lists a `sign-in` item for each failure, for a surface whose sign-in method records no command, and for a ready check that answers before the product starts. Because readiness builds and starts the product, it can take as long as a build. It gives the product's ready check, and each sign-in command, at most ten minutes, and lists a `sign-in` item naming the one that ran out once it has stopped the product and removed the worktree; it first removes the temporary worktree and folder an earlier readiness left when it was killed. It also lists a `test-bound:<runner>` item for each test runner the suite command reaches that does not bound each test in the project's own configuration, naming the file to bound it in; bound each test there, or close the item with `lighthouse answer --set test-bound:<runner>=<where each test is bounded>`. `lighthouse answer` stores fact answers in `~/.lighthouse/<repository folder>/answers.json`, and `lighthouse profile publish` folds them into the profile on the FEATURE branch.

## Verdicts

`lighthouse verdict` computes the verdict from `findings.json`; the skill never writes one.

The child session never writes `findings.json` itself. It writes its findings as `<results>/findings.draft.json` and runs `lighthouse findings --results <results>`, which checks the draft against h14-lighthouse-findings and, only when it passes, writes it to `findings.json` atomically and prints `written`. A draft that breaks the format leaves `findings.json` unwritten: the command exits 2 and prints `error`, `schema` and `errors`, naming the file, the schema and every error with its place in the draft, and the child fixes the draft and runs it again.

| Verdict | When |
|---|---|
| `blocked` | the suite is blocked, or FEATURE would not build or start |
| `failures` | a suite failure, an acceptance line that failed, a new-behaviour path that failed with no passing retry, or a neighbour that failed again on retry while passing on core |
| `unproven` | an acceptance line, a new-behaviour path or a neighbour lighthouse computed was not proven, the suite failed on both builds with no JUnit report, so lighthouse cannot tell whether the change added a failure, the suite in `findings.json` disagrees with `suite.json`, or no check or new-behaviour path exists |
| `green` | otherwise |

The suite comes from `<results>/suite.json` alone; `findings.json` holds a copy of it, and a copy that disagrees leaves the run unproven. Acceptance lines are judged from `checks.jsonl` alone, by their check ids, never from a findings path. A passed or failed path, or a check result, counts only when each evidence file it names exists in the results folder and is not empty; otherwise it is unproven. A failed new-behaviour path with no retry recorded is a failure. A case that passes some but not every trial is flaky; a flaky acceptance line or path is listed under flaky and never changes the verdict. A path on a surface whose `reach` command failed this run, or with no such result one the run's profile marks `available` false, is unproven. Anything not reached is unproven, never passed. An unproven verdict opens the FEATURE pull request in the same run, as a draft, so no second run exists only to add `--final`.

A suite recorded as `skipped` means the caller ran the project's suite itself and passed `--no-suite`: it adds no failure and proves no suite check, so the verdict rests on the acceptance lines and product paths.

Every product path driven in a run records its `check` in `findings.json` as `{"kind": ..., "why": ..., "tests": [...]}`: the lightest kind that still observes the expected outcome on the surface the intent names.

| Kind | When |
|---|---|
| `suite` | named tests in the project's suite assert the outcome and passed on FEATURE, and on core too for a neighbour; `tests` names them, and it needs a JUnit report |
| `direct` | an HTTP or command-line call whose response holds the outcome |
| `drive` | the surface's recorded driver, when the outcome is what a person sees or which component a model chose; a new-behaviour path whose intent names something seen on screen uses it |

`why` names the assertion or observation that shows the outcome. `lighthouse verdict` refuses a driven path with no check, another kind, an empty `why` or a suite check naming no test, judges a suite check unproven unless every named test passed as `<results>/suite.json` records it, accepts a carried path without a check, and shows each path's check in `report.md`.

## The verdict line

The last line lighthouse:test prints is one JSON object on one line, the contract with any caller:

```json
{"verdict": "green", "failures": [], "unproven": [], "flaky": [], "tokens": 0, "minutes": 0, "dollars": 0.0, "pr": "https://github.com/owner/repo/pull/1"}
```

`pr` is the pull request's URL, or null when none was opened. `dollars` is the run's API-equivalent cost, or null when the findings carry none; a blocked line from `lighthouse verdict --blocked` has no `dollars`. `reason` is there only when there is something to say, on one line: why the suite or the FEATURE build is blocked, why the run stopped, why no pull request was opened when one was due, or why the profile was not published, joined by `; ` when several hold.

The child session hands its verdict line to `lighthouse launch` as structured output, never as text: launch runs it with `--output-format json` and `--json-schema` set to the reply schema, an object whose required `verdict_line` is h13-lighthouse-verdict-line's verdict or blocked form, and reads the line only from the reply's `structured_output`. It starts the child with `HARNESS_UNATTENDED` set to 1, the mark of a session no person attends, and with `BASH_MAX_TIMEOUT_MS` set to one week and without `BASH_DEFAULT_TIMEOUT_MS`, so the child holds each long step as one foreground Bash call that asks for that timeout, while any other command that hangs is still moved to the background after two minutes: a session with a reply schema is asked for its reply the moment a turn ends, so it cannot end a turn to wait for a background command, and under the Bash tool's own ceilings a foreground call is moved to the background after ten minutes and a call moved there is stopped ten minutes later. A process the child starts in the background asks for the same timeout, because a background command that asks for none is stopped ten minutes after its start (`docs/adr/0015`). The child sets `verdict_line` to the line from `verdict.json` with `pr` set to the pull request's URL or null and its own `reason` added, or to the blocked line `lighthouse verdict --blocked` printed; launch prints `verdict.json`'s line with that `pr` and with the child's `reason` after its own. When the structured output is missing or breaks the reply schema, or a verdict reply leaves `findings.json` breaking h14-lighthouse-findings or `verdict.json` breaking h13-lighthouse-verdict-line, launch asks the same session once more with `--resume` and every error. A second failure prints a blocked line naming the schema and the errors, and child output that is not JSON at all is saved to `<results>/child.out` and blocks with that file named. launch checks the line it prints against h13-lighthouse-verdict-line before writing `<results>/launch.json`.

## The pull request

With `--no-pr` the child opens no pull request and skips this step. Otherwise, on a green or unproven verdict, or with `--final`, the child writes the pull request's prose as a fields draft, `<results>/pr-draft.json`, holding `problem`, `change` and `impact` and optionally `approach` and `tradeoffs`, each a list of one-line sentences that start with a capital letter and end with a full stop, with no markup, links or @. The draft names as many of the verdict line's failures, unproven and flaky names in `tradeoffs` sentences as the pull request format's limits hold, and `lighthouse pr` adds one sentence that counts the names left out and points to `verdict.json`, which lists them all. `lighthouse pr --draft-fields <results>/pr-draft.json --summary '<lowercase summary>'` adds the title from `--type`, `--scope` and `--summary` and fixed testing rows from `verdict.json` and `findings.json`, checks the whole against h15-pr-fields and writes `<results>/pr-fields.json`; a draft that breaks it exits 2 with `error`, `schema` and `errors`, and the child fixes the draft and runs it again, opening nothing once the same refusal comes twice. With `pull-request` on PATH, `pull-request render --fields` turns the fields into the title and body, read through h16-pr-render; without it, lighthouse composes render's layout itself and checks it against h16-pr-render, so lighthouse works on its own. It prints `title`, `body`, `body_file`, the file `<results>/pr-body.md` holding the body, `base`, `head` and `draft`, true for every verdict but green, and exits 1 when the verdict is failures or blocked and `--final` is not given. The child opens the pull request with one plain `gh pr create` command that passes the printed title and the body file unchanged, with `--draft` when `draft` is true, and falls back to the GitHub MCP `create_pull_request` tool with the printed values unchanged; when neither opens it, or the remote is not on GitHub, it opens nothing and the verdict line's `reason` says why.
## The command

`bin/lighthouse <subcommand>` prints JSON on stdout and reasons on stderr, and exits 0 on success, 1 when the answer is no and 2 on a usage error or refusal.

| Subcommand | Flags |
|---|---|
| `version` | none |
| `change` | `--repo`, `--core`, `--feature` |
| `profile check` | `--repo`, `--profile` |
| `profile publish` | `--repo`, `--feature`, `--profile` |
| `readiness` | `--repo`, `--profile` |
| `answer` | `--repo`, `--set <fact>=<value>` (repeatable), `--profile` |
| `credentials init` | `--repo`, `--profile` |
| `credentials check` | `--repo`, `--profile` |
| `with-credentials` | `--repo`, `--profile`, `--cwd <dir>`, then `--sign-in <n>` to run the sign_in command of the surface at position n (from 0), with `--port <profile port>=<build port>` for each port the build runs on in its place, or `-- <command>` |
| `worktrees` | `--repo`, `--core`, `--feature`, `--results` |
| `suite` | `--repo`, `--core`, `--feature`, `--results`, `--profile`, `--no-suite` to check out both worktrees, run setup and build in the FEATURE worktree, and record the suite as skipped without running it |
| `retest` | `--previous <dir>`, `--results <dir>`, `--repo`, `--core`, `--feature`, `--profile` |
| `release` | `--repo`, `--results` |
| `execute` | `--results <dir>`, `--record <path>`, `--spec <path>`, `--profile <file>` |
| `contrast` | `--foreground <colour>`, `--background <colour>`, `--source declared`, `tree` or `pixels`, `--large` |
| `profile measure` | `--repo`, `--profile` |
| `findings` | `--results <dir>`: checks `<results>/findings.draft.json` against h14-lighthouse-findings and writes `<results>/findings.json` only when it passes |
| `verdict` | `--results`, or `--blocked <reason>` to print a blocked verdict line for a run that stopped early; with `--blocked`, nothing in the results folder is read or written |
| `pr` | `--repo`, `--core`, `--feature`, `--results`, `--summary <lowercase text>`, `--type <type>` (feat by default), `--scope <scope>` (the repository folder's name by default), `--draft-fields <file>` the fields draft, `--final` |
| `spend` | `--since <ISO time>`, `--from <dir>`, `--transcripts <dir>`, `--results <dir>`, `--repo` |
| `mark` | `--results <dir>`, `--step <name>`, `--build core` or `feature`, `--path <name>`, `--folder <dir>`, then `start` or `end` |
| `runs` | `--repo` |
| `wait` | `--until '<check>'`, or `--ready url`, `line` or `command` with `--profile <file>` (and `--log <file>` for `line`), and `--port <profile port>=<build port>` once per port the build runs on in place of the profile's; `--every <seconds>`; always `--pid-file <file>` and `--exit-file <file>` |
| `launch` | `--repo`, `--core`, `--feature`, `--results`, `--previous`, `--spec`, `--record <path>`, `--final`, or `--no-pr` to open no pull request, `--no-suite` when the caller runs the project's suite itself, `--parent <plugin>/<run>`; `--help` prints these flags on stdout, exits 0 and starts nothing |
| `metrics import` | none |

`lighthouse spend --results <dir>` counts every transcript, subagents included, whose working folder lies inside the results folder, and reports tokens by kind (`input`, `cache_write_5m`, `cache_write_1h`, `cache_read`, `output`) per model and in total, with `tokens` the sum of all kinds, dollars from the price table the command ships (null for a model it lacks, named under `unpriced`), expired cache rewrites, minutes waiting on a person, a tool and the model, and the minutes and tokens of each marked step and path, with what falls outside any mark reported as `shared`. With `--repo` it also writes `<results>/spend.json`. `lighthouse mark` appends a timed start or end line to `<results>/marks.jsonl`, and `lighthouse spend` gives each line to the session whose Bash call was running when the line was written, so a mark made through a shell variable, a loop or a script counts as it was written; a mark's `--folder` attributes to its path every transcript started inside that folder, such as a plugin path's `claude -p` trials.

`lighthouse launch` records each run in the shared metrics store (`~/.plugin-metrics`, or `PLUGIN_METRICS_DIR`) as `run.start`, `run.end` and one run summary per run, with the verdict, the suite on both builds, every product path, and lighthouse's own spend priced at write time from its price table with the table's date as `price_date`. `--parent <plugin>/<run>` (or `PLUGIN_METRICS_PARENT`) names the run that started it, and the child session gets its own store inside the results folder. `lighthouse runs --repo <path>` reads the summaries and prints one summary: the number of runs, total and median minutes and dollars, tokens by kind, minutes per step, waiting on a person and expired cache rewrites. `lighthouse_tool/catalogue.json` describes every field, and `skills/metrics` answers how lighthouse is performing with DuckDB. A launch stopped by SIGINT, SIGTERM, SIGHUP or SIGQUIT records its run as blocked with `interrupted` naming the signal, and the next launch in the repository closes a run whose launch process ended without a run end, with `interrupted` set to `gone`. Such an interrupted launch also releases its worktrees and moves its results folder to `<results>.<run>`, adding `-2`, `-3` when that name is taken, so the next launch may use the same path.

`lighthouse metrics import` moves the old `runs.jsonl` ledger from the state folder into the store once and moves the file to the Trash.

`lighthouse wait --until '<check>' --pid-file <file>.pid --exit-file <file>` reruns a shell check every `--every` seconds (default 5). `--pid-file` names the file holding the awaited process's id and `--exit-file` the file it writes its exit status to, as `rm -f <file>.pid <file>; (<command>) < /dev/null & echo $! > <file>.pid; wait $!; echo $? > <file>` writes them; a wait without either is refused, and so is one whose pid file does not exist, because a process that never recorded its id never started and nothing will write its exit file. A wait ends only when its check passes, the awaited process exits or that process is gone: it prints ready true as soon as the check passes, ready false with exited true and the file's `status` once that file exists, or ready false with exited true, `status` null and a `reason` when the process is gone and its exit file is still missing five seconds later, with `seconds`, how long it waited. An exit file older than the pid file, or a process that started outside the pid file's time window, belongs to an earlier process and does not count. It puts no time limit on a process that is still running. `lighthouse wait --ready url|line|command --profile <file>` waits for the profile's `start.ready` the same way, reading it from the profile itself: `url` requests an http or https URL without a shell and is ready on a status below 400, `line` is ready once `--log <file>` holds the line, and `command` runs the command as the profile writes it. Each `--port <profile port>=<build port>` puts the build's port in place of the profile's, as the URL's port or as each whole number equal to it in a line or command, so core and FEATURE each wait on their own server. `lighthouse launch` takes lighthouse:test's flags, refuses a results folder inside the checkout or one that is not empty, and starts `claude -p '/lighthouse:test --child <the same flags>'` on Opus with this plugin, in bypassPermissions mode, with AskUserQuestion disallowed and from `<results>/work`, keeping the machine from idle sleep while it runs. It copies the record from `--record`, or the one beside `--spec` named like the spec with `.record.json` in place of `.md`, to `<results>/record.json`, and lets the child run to its end. It writes `<results>/child.json` with the child's session id, cost per model, minutes, keep-awake method and priority, writes the line it prints to `<results>/launch.json`, and prints the child's verdict line, read from its structured output, or a blocked line naming why when the child gave none that meets its format after the one re-ask.

`lighthouse suite` takes the machine's one test-run turn, `~/.mitosis/test-run.lock`, for the whole comparison, setup, build, both suites and the rerun, the same turn the pipeline's test runs take, so it waits while another project test run holds it and never waits on an ancestor that already holds it. Only the `lighthouse suite` process holds the turn, and no process it starts inherits it: each setup, build, suite and rerun command runs under `lighthouse_tool/watcher.py`, which leads the command's session and kills that session when `lighthouse suite` ends, so a killed `lighthouse suite` frees the turn and ends its suite, and a daemon a step leaves running holds nothing. `lighthouse suite` reuses core's stored suite result from the state folder when core's commit, the setup and build commands and the suite object match an earlier run, marking core `reused`, so a retest on an unmoved core never runs core's suite again; FEATURE's suite always runs. When the profile's suite names no JUnit report and is not `isolated`, FEATURE's suite runs first and core is built and its suite run only when FEATURE's fails, since core's result is then read only to tell a failure that was already there from a new one; `core` is null in the result otherwise. With a JUnit report core's suite runs every time, because a neighbour path proven by the suite needs its tests to have passed on core too, and an `isolated` suite runs both builds together as before. It records each build's preparation, suite and rerun minutes, and each build's passing and failing test ids when a JUnit report exists, in `<results>/suite.json`.

After each setup, build and suite step, `lighthouse suite` kills the step's process group, so a server one build's step started cannot answer the other build's suite. A process that leaves that group, such as a daemon that calls `setsid`, is not stopped.

`lighthouse worktrees` and `lighthouse suite` write `commits.json` in the results folder, holding the full core and FEATURE commits they checked out. `lighthouse retest` reads an earlier results folder's `findings.json` and `commits.json` and the profile, and prints a plan: `full`, `changed` (the files changed since the previous FEATURE commit, and since the previous core commit when the core branch moved), `retest` (the paths that failed or were unproven, and the passed paths on a profile surface holding a changed file) and `carried` (every other passed path). It writes the same plan, with `carried_paths` holding each carried path's entry, to `<results>/retest.json`, and copies each carried path's evidence under `<results>/previous/`. `full` is true, every previous path retests and nothing carries, when the previous FEATURE commit is not an ancestor of the FEATURE tip, or the previous core commit is not an ancestor of the core tip, or the previous suite or build was blocked or it holds no paths. It refuses with exit 2, writing nothing, when `--previous` and `--results` name the same folder or the previous folder lacks a valid `findings.json` or `commits.json`, or a carried path's evidence is not a file inside the previous folder. When `<results>/retest.json` exists, `lighthouse verdict` lists as unproven every planned retest path the findings leave out, or whose evidence names no existing file in the results folder outside `previous/`.

`lighthouse trial --plugin-dir <build> --request <text> --evidence <dir> --name <stem>` with one `--folder <dir>` per trial starts a Claude Code plugin path's trial sessions, all at the same time, each as `claude -p` from its own prepared folder with closed input. A session started from inside another Claude Code session inherits a search path holding the command folder of every installed plugin, so a build's command would resolve to the installed copy; each trial therefore starts without the folders of the plugin cache on its search path, with every installed copy of the plugin under test switched off through `--settings`, with the settings and instructions of the person running it left out through `--setting-sources project,local`, so that what a session does rests on the build and its folder and not on whose machine it is, at the five-minute cache rate, with `--model` and `--effort` stated, opus and high unless given, and without `CLAUDE_CODE_EFFORT_LEVEL`. Flags for the session follow `--`, and one the command sets itself is refused. It saves each transcript as `<stem>-<n>.jsonl` with its standard error beside it, never over an existing file, prints each trial's folder, transcript, exit status and the copies of the plugin its session loaded, and exits 1 when a session failed or loaded any copy but the build's. It refuses a request that begins with a dash, which `claude` would read as a flag of its own, a flag whose value is `--`, and any word ahead of `--` that it does not know. Whatever a session leaves running is stopped as soon as that session ends, while the others carry on. A call that cannot start every session, or that an interrupt, terminate, hang-up or quit signal stops before its sessions end, stops the sessions it started, removes the files it made and leaves the name free. A kill signal gives the command no chance to do that, so its sessions run on and their files stay.

`lighthouse execute --results <dir>` runs every acceptance line of the interphase record, read from `--record`, from the record beside `--spec`, or from `<results>/record.json`, as that line's check. It refuses with exit 2 a line that fails the acceptance-line schema, runs each line's command from the FEATURE worktree's root to its end, and writes one check result per run to `<results>/checks.jsonl`: exit 0 is pass, exit 1 fail, and any other exit could-not-run, with the run's output as evidence. An exact line runs once more after a fail, and a judged line runs its trials. It writes `<results>/plan.json` with each check's id, kind and trials, the neighbours, which are the profile surfaces whose `paths` cover a file changed between core and FEATURE, and `reach`, each surface's `reach` command's result on this machine. It prints `checks` and `neighbours`. With no record it still computes the neighbours, and lighthouse:test plans its paths as before.

`lighthouse contrast --foreground <colour> --background <colour> --source declared|tree|pixels` prints the WCAG contrast `ratio` to two places, `threshold` 4.5, or 3.0 with `--large`, `status`, `source`, and `reason` when it could not decide. Declared and accessibility-tree colours decide pass or fail exactly; a pixel sample within 0.3 of the threshold, or a translucent colour, is could-not-run, never a failure. It reads `#RGB`, `#RRGGBB`, `#RRGGBBAA`, `0xRRGGBB`, `0xAARRGGBB` and `rgb(r, g, b)`, and refuses any other colour with exit 2.

## What lighthouse never does

- It never fixes code and never merges.
- It never touches your checkout: both builds run in throwaway worktrees inside the results folder, and the profile commit on the FEATURE branch is its only write to the project.
- It never takes an action the profile lists as off-limits, and never adds a tool or dependency to the project.
- It never puts a credential value into output, a report or git, and never uses a production entry.
- It does no load, performance or security testing, deploys nothing and never tests against production.

## Tests

```sh
python3 -m unittest discover tests
```

The end-to-end tests in `tests/test_e2e_*.py` run full `claude -p` sessions and run only when `LIGHTHOUSE_E2E=1` is set; CI never runs them.

Tests that start claude run the installed Claude Code CLI, signed in on this Mac. They skip when CI is set and fail when claude is missing. Run them before each release with python3 -m unittest discover tests.
