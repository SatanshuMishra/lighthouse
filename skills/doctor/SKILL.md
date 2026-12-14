---
name: doctor
description: Use when lighthouse profile check reports a problem with .lighthouse/profile.json, or when a person wants the lighthouse profile brought up to date with the codebase. Repairs the profile so the check passes and reports missing credentials as readiness items, changing only .lighthouse/profile.json. Takes --repo <path> and --unattended.
---

# lighthouse:doctor

Bring `.lighthouse/profile.json` in the repository `--repo` names back in line with the codebase.

## Inputs

- `--repo <path>`: the repository to repair. Default: the current working directory.
- `--unattended`: ask nothing. Treat a run that lighthouse:test invoked the same way.

`lighthouse` in this skill always means `${CLAUDE_PLUGIN_ROOT}/bin/lighthouse`, the installed copy: run it by that full path, written out in each command.

Everything a run needs from lighthouse is in this skill and in what its commands print, including their refusals: never read lighthouse's own code, profile schema or README, and never run its `--help`.

## Steps

1. Run `lighthouse profile check --repo <repo>` and read the problems and upgrades in its JSON.
2. When a problem has kind `missing`, invoke lighthouse:init with the same `--repo` and `--unattended` flags, and stop.
3. Fix every other problem in `.lighthouse/profile.json` alone, reading the codebase to find what is true now:
   - `command`: replace a command that no longer resolves with the command the project now uses, from its CI, README, manifests or scripts. The start command stays in the foreground until it is stopped, such as `docker compose up` and never `docker compose up -d`; rewrite a start command that returns at once so it stays in the foreground.
   - `pip`: insert `<folder>/bin/python -m pip install --upgrade pip &&` right after the segment that creates `<folder>` with `-m venv`, in the setup command when the setup creates `<folder>` and otherwise in the command the problem names, keeping every other part of the command as it is. A new virtual environment holds the pip its interpreter bundled, such as pip 21.2.4 in Python 3.9.6, which refuses an editable install of a project with only pyproject.toml, so the setup must upgrade pip before it installs the project under every Python version the project declares.
   - `suite`: keep copying the project's own test command, run through the environment's python when the setup installs into one, such as `.venv/bin/python -m unittest discover -s tests -v`, with the JUnit reporter options that write `suite.junit` when its runner has them. `suite.junit` is the repository-relative path of the JUnit XML report `suite.command` writes, or the list of paths when the suite runs several commands, each writing its own and joined so every one runs and a failing one still fails the suite, as `status=0; <first command> || status=$?; <second command> || status=$?; exit $status`, never with `&&`, which skips the commands after a failure and leaves their reports missing.
   - `retired`: remove `suite.timeout_minutes` from the profile, because lighthouse puts no time limit on any step.
   - `path`: replace a path that no longer exists with the code that now holds that surface; remove the surface when its behaviour is gone.
   - `unrecorded`: read the source file, add it to `sources`, and record whatever it changes, such as a new suite, setup, build or start command, or a new surface.
   - `malformed`, `version` or `schema`: rewrite the profile as version 1 with every required key, keeping every entry that is still true, in the shape of this complete profile for a small web app:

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
         "sign_in": {"method": "form", "command": "npx playwright test e2e/sign-in.spec.ts"},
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

   - upgrades: write each field it names. Always write `suite.junit`, `suite.rerun` and `suite.isolated`, reading the suite's runner and its test setup; the `suite.junit` upgrade means `suite.rerun` is set while `suite.junit` names no report:
     - `suite.junit`: when the project writes no JUnit report, make it write one by adding the runner's built-in JUnit reporter to `suite.command` and `suite.rerun`, never a new dependency, and name a report path such as `.lighthouse/junit.xml`; lighthouse creates each report's folder before the suite runs:
       - Node's test runner: `--test-reporter=spec --test-reporter-destination=stdout --test-reporter=junit --test-reporter-destination=.lighthouse/junit.xml`, which keeps the readable output on stdout.
       - pytest: `--junitxml=.lighthouse/junit.xml`.
       - vitest: `--reporter=default --reporter=junit --outputFile.junit=.lighthouse/junit.xml`.
       - jest: `--reporters=default --reporters=jest-junit` only when jest-junit is already a dependency, with junit naming the path jest-junit writes.
       - When a command runs a runner with no built-in JUnit reporter, such as plain `python3 -m unittest` or `go test`, or runs the tests through the project's own script that takes no reporter option, leave `junit` null and set `suite.rerun` to null, because lighthouse uses a rerun template only with a JUnit report.
     - `suite.rerun`: the command run instead of the whole suite to rerun only the failing tests, from the repository root, writing the same JUnit report as `suite.command`. lighthouse replaces `{tests}` with the failing test ids (classname.name) and `{names_regex}` with a regular expression matching their names, shell-quoting each value itself, so leave each placeholder unquoted. For unittest whose runner writes a JUnit report, `python3 -m unittest {tests}` through the same runner and report options as `suite.command`; for pytest, `suite.command` plus `--lf`; for Node's test runner, `suite.command` plus `--test-name-pattern {names_regex}`; for jest and vitest whose command writes a JUnit report, `suite.command` plus `-t {names_regex}`; for go test whose command writes a JUnit report, `suite.command` plus `-run {names_regex}`; null for any runner without a way to select failures.
     - `suite.isolated`: true only when the suite uses no fixed ports, shared databases or shared folders, so core's and FEATURE's suites may run at the same time; otherwise false.
     - `measured`: write nothing by hand; the `lighthouse profile measure` run in step 4 records the durations. Before it runs, give each surface that has no `reach` a command that exits 0 when this machine can drive the surface with its driver, such as `npx playwright --version` or `vmlab capabilities --json`.
4. Run `lighthouse profile check --repo <repo>` again. When it still fails, stop and report every remaining problem, so a caller treats the profile as blocked. When it passes and step 1 listed the `measured` upgrade, or after any repair in step 3, run `lighthouse profile measure --repo <repo>`, a long step. First make a folder outside the repository with `mktemp -d` and use the path it prints as `<folder>`, so the repository gains no file. In a lighthouse:test child session, run `lighthouse profile measure --repo <repo> > <folder>/measure.out 2>&1 < /dev/null` in the foreground, as one Bash call with its timeout argument set to 604800000 and never with run_in_background, as lighthouse:test says of every long step, and never end the turn while it runs. In any other session, start `lighthouse profile measure --repo <repo> > <folder>/measure.out 2>&1 < /dev/null` with run_in_background, then wait for that command's completion notice, running nothing else meanwhile, never polling it, never sleeping and never stopping it. Once it has ended, read `<folder>/measure.out` for what measure printed. It runs setup, build, the start command, the readiness check and each surface's `reach` command once, never the suite, records their durations in the profile's `measured` object and sets each surface's `available` from its `reach` command's exit, writing no file but `.lighthouse/profile.json`.
5. Run `lighthouse credentials check --repo <repo>`. Report each missing or empty name as a readiness item, naming the file it belongs in and never a value.
6. For each surface whose `sign_in` records a command, run it through `lighthouse with-credentials --repo <repo> --sign-in <the surface's position in the profile's surfaces, counted from 0>`, which runs the recorded command as the profile writes it, so no profile text is copied into a shell line. Pass no `--profile`: lighthouse then reads the profile at the root of the repository `--repo` is in, the one doctor just checked. Report a sign-in that fails as a readiness item for that surface. Never print, ask for or accept a credential value.

## Asking

- With `--unattended`, or when lighthouse:test invoked it, ask nothing.
- When a person invoked it directly, it may ask unconfirmed facts in one round and store each answer with `lighthouse answer --repo <repo> --set <fact>=<value>`, never a credential value.

## Never

- Change only `.lighthouse/profile.json`. Never change the project's code, tests, configuration or anything outside `.lighthouse/profile.json` and lighthouse's own state folder, `~/.lighthouse/<repository folder>/`.
- Never add a tool or dependency to the project.
- Never take an action the profile lists as off-limits.
