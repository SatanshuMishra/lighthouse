---
name: init
description: Use when a repository has no lighthouse profile, or when lighthouse:test or lighthouse:doctor finds it missing. Reads the codebase and writes .lighthouse/profile.json, describing how to set up, build, start, reach, sign into and test the project, so lighthouse can test any kind of software without a ruleset. Takes --repo <path> and --unattended.
---

# lighthouse:init

Write `.lighthouse/profile.json` in the repository `--repo` names, from what the codebase itself says.

## Inputs

- `--repo <path>`: the repository to profile. Default: the current working directory.
- `--unattended`: ask nothing. Treat a run that lighthouse:test invoked the same way.

`lighthouse` in this skill always means `${CLAUDE_PLUGIN_ROOT}/bin/lighthouse`, the installed copy: run it by that full path, written out in each command.

Everything a run needs from lighthouse is in this skill and in what its commands print, including their refusals: never read lighthouse's own code, profile schema or README, and never run its `--help`.

## Steps

1. Run `lighthouse profile check --repo <repo>`. When it exits 0, the profile already exists and passes: change nothing and report that it is healthy.
2. Read the codebase: its manifests, CI workflows, test configuration, README, scripts, entry points and its own end-to-end tests or drive scripts. Record every manifest, CI and test-configuration file you read in `sources`, as repository-relative paths.
3. Write the profile as version 1 JSON with an indent of 2, holding:
   - `version`: 1.
   - `sources`: every file read in step 2.
   - `suite`: `command`, the command the project's CI or README uses to run its tests, run from the repository root; `junit`, the repository-relative path of the JUnit XML report `suite.command` writes, or the list of paths when the suite runs several commands, each writing its own and joined so every one runs and a failing one still fails the suite, as `status=0; <first command> || status=$?; <second command> || status=$?; exit $status`, never with `&&`, which skips the commands after a failure and leaves their reports missing; and always both `rerun` and `isolated`:
     - `suite.junit`: when the project writes no JUnit report, make it write one by adding the runner's built-in JUnit reporter to `suite.command` and `suite.rerun`, never a new dependency, and name a report path such as `.lighthouse/junit.xml`; lighthouse creates each report's folder before the suite runs:
       - Node's test runner: `--test-reporter=spec --test-reporter-destination=stdout --test-reporter=junit --test-reporter-destination=.lighthouse/junit.xml`, which keeps the readable output on stdout.
       - pytest: `--junitxml=.lighthouse/junit.xml`.
       - vitest: `--reporter=default --reporter=junit --outputFile.junit=.lighthouse/junit.xml`.
       - jest: `--reporters=default --reporters=jest-junit` only when jest-junit is already a dependency, with junit naming the path jest-junit writes.
       - When a command runs a runner with no built-in JUnit reporter, such as plain `python3 -m unittest` or `go test`, or runs the tests through the project's own script that takes no reporter option, leave `junit` null and set `suite.rerun` to null, because lighthouse uses a rerun template only with a JUnit report.
     - `suite.rerun`: the command run instead of the whole suite to rerun only the failing tests, from the repository root, writing the same JUnit report as `suite.command`. lighthouse replaces `{tests}` with the failing test ids (classname.name) and `{names_regex}` with a regular expression matching their names, shell-quoting each value itself, so leave each placeholder unquoted. For unittest whose runner writes a JUnit report, `python3 -m unittest {tests}` through the same runner and report options as `suite.command`; for pytest, `suite.command` plus `--lf`; for Node's test runner, `suite.command` plus `--test-name-pattern {names_regex}`; for jest and vitest whose command writes a JUnit report, `suite.command` plus `-t {names_regex}`; for go test whose command writes a JUnit report, `suite.command` plus `-run {names_regex}`; null for any runner without a way to select failures.
     - `suite.isolated`: true only when the suite uses no fixed ports, shared databases or shared folders, so core's and FEATURE's suites may run at the same time; otherwise false.
     - When the setup installs the project into a virtual environment, keep the project's own test command and run it through the environment's python, such as `.venv/bin/python -m unittest discover -s tests -v`.
   - `setup`: `command` that installs dependencies in a fresh checkout, when the project needs one. A Python project installed with pip gets a setup that creates a virtual environment, upgrades pip inside it and installs the project into it, such as `python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip && .venv/bin/python -m pip install -e .`, even when the project's CI or README installs with `python -m pip` straight into its interpreter; the suite, build, start, reach and sign-in commands then run through the environment, such as `.venv/bin/python -m unittest discover -s tests -v`. The setup must install the project under every Python version the project declares it supports, in its CI matrix and `requires-python`, and a new virtual environment holds the pip its interpreter bundled, such as pip 21.2.4 in Python 3.9.6, which refuses an editable install of a project with only pyproject.toml.
   - `build`: `command`, when the product builds.
   - `start`: `command` and `ready`, a URL, log line or command that shows the product is up, when the product runs. The start command stays in the foreground until it is stopped, such as `docker compose up` and never `docker compose up -d`, so lighthouse can stop it and knows when it exits.
   - Leave `setup`, `build` or `start` out of the profile entirely when the project has no such step. Never write one with a null, empty or placeholder field: each field it holds is a string.
   - `surfaces`: one entry for every way a person or calling program uses the product, such as each command, page or flow, endpoint group, public module, skill or device feature. Give each:
     - `name` and `kind`, in plain words.
     - `paths`: the repository-relative code paths behind it.
     - `driver`: the tool and how it drives this surface. Choose the project's own end-to-end tests, drive scripts or runner first; otherwise an industry-standard tool used without adding anything to the project.
     - `available`: false when this machine cannot reach it, such as hardware, a platform or a service this machine lacks; otherwise true. `lighthouse profile measure` later sets it from `reach`.
     - `reach`: a command that exits 0 when this machine can drive the surface with its driver, such as `npx playwright --version` or `vmlab capabilities --json`, run from the repository root.
     - `sign_in`: `method` none when no sign-in is needed; otherwise prefer the project's own sign-in command or fixture (`command`), then a token request to the project's own API (`token`), then a web form filled by a Playwright script run under `lighthouse with-credentials` (`form`). Put the shell command in `command`, or null for none. The command signs in, saving the signed-in state where the project's tests read it, and exits 0 only once signed in; a test of the sign-in page is not a sign-in. `lighthouse readiness` runs it against the product started from HEAD and lists a sign-in item when it fails.
     - `credentials`: the credential names it needs, never their values.
     - `trials`: 3 when the surface's output comes from a model or from randomness, otherwise 1.
   - `credentials`: `file`, the repository-relative path of the project's own gitignored test-credentials file when one exists, otherwise null; `names`, every credential name a surface needs, each mapped to `{"production": true}` when the entry is a production or live account and `{"production": false}` otherwise.
   - `facts`: everything not certain from the code, such as ports, URLs, accounts, services and environment, each with `value`, `confirmed` and `recheck` (how to re-check it). Mark every fact you cannot confirm from the codebase `confirmed: false`.
   - `off_limits`: every outward-facing action not confirmed safe, in plain language, such as sending email or messages, taking payments, and writing to shared or production services.
   - `test_data`, when the project documents how test data is made.

   A complete profile for a small web app, holding every field above:

   ```json
   {
     "version": 1,
     "sources": ["package.json", ".github/workflows/ci.yml", "jest.config.js"],
     "setup": {"command": "npm ci"},
     "build": {"command": "npm run build"},
     "start": {"command": "PORT=4100 npm start", "ready": "http://localhost:4100/health"},
     "suite": {
       "command": "npx jest --ci --reporters=default --reporters=jest-junit",
       "junit": "junit.xml",
       "rerun": "npx jest --ci --reporters=default --reporters=jest-junit -t {names_regex}",
       "isolated": true
     },
     "test_data": "npm run seed loads three sample users and their notes into a local SQLite file",
     "surfaces": [
       {
         "name": "notes page",
         "kind": "web page",
         "paths": ["src/pages/notes.tsx", "src/api/notes.ts"],
         "driver": "Playwright, run with npx playwright test against http://localhost:4100/notes",
         "available": true,
         "reach": "npx playwright --version",
         "sign_in": {"method": "form", "command": "npx playwright test e2e/auth.setup.ts"},
         "credentials": ["NOTES_TEST_EMAIL", "NOTES_TEST_PASSWORD"],
         "trials": 1
       }
     ],
     "credentials": {
       "file": null,
       "names": {
         "NOTES_TEST_EMAIL": {"production": false},
         "NOTES_TEST_PASSWORD": {"production": false}
       }
     },
     "facts": {
       "port": {"value": 4100, "confirmed": true, "recheck": "read PORT in the start script of package.json"},
       "mail service": {"value": "a local mail catcher on port 1025", "confirmed": false, "recheck": "read the SMTP settings in src/config.ts"}
     },
     "off_limits": ["sending email to real addresses", "writing to the shared staging database"]
   }
   ```
4. When any surface needs signing in, run `lighthouse credentials init --repo <repo>`. It creates the credentials file with empty values, or uses the project's own file.
5. Run `lighthouse profile check --repo <repo>`. When it reports problems, fix each once in the profile and run the check once more. When it still fails, stop and report every remaining problem, so a caller treats the profile as blocked.
6. When the check passes, run `lighthouse profile measure --repo <repo>`, a long step. First make a folder outside the repository with `mktemp -d` and use the path it prints as `<folder>`, so the repository gains no file. In a lighthouse:test child session, run `lighthouse profile measure --repo <repo> > <folder>/measure.out 2>&1 < /dev/null` in the foreground, as one Bash call with its timeout argument set to 604800000 and never with run_in_background, as lighthouse:test says of every long step, and never end the turn while it runs. In any other session, start `lighthouse profile measure --repo <repo> > <folder>/measure.out 2>&1 < /dev/null` with run_in_background, then wait for that command's completion notice, running nothing else meanwhile, never polling it, never sleeping and never stopping it. Once it has ended, read `<folder>/measure.out` for what measure printed. It runs setup, build, the start command, the readiness check and each surface's `reach` command once, never the suite, records their durations in the profile's `measured` object, sets each surface's `available` from its `reach` command's exit, stops the started process and writes no file but `.lighthouse/profile.json`.

## Asking

- With `--unattended`, or when lighthouse:test invoked it, ask nothing. Unconfirmed facts stay `confirmed: false`.
- When a person invoked it directly, ask the unconfirmed facts in one round, and store each answer with `lighthouse answer --repo <repo> --set <fact>=<value>`.
- Never ask for, accept or write a credential value. Values go only into the file `lighthouse credentials init` names, typed by the person themselves.
- When a person invoked it directly, tell them `.lighthouse/profile.json` is written for them to review and commit.

## Never

- Never change the project's code, tests or configuration; write only `.lighthouse/profile.json`.
- Never add a tool or dependency to the project.
- Never take an action the profile lists as off-limits.
