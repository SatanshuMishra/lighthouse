# Routes an earlier check could only read are driven as paths of their own

Status: accepted, on the owner's design of 2026-12-23 (cause C3, checking by reading).

The pipeline's fix check runs code but never starts the app, so it returns each route through the product that it could only read. Over eleven recorded rounds, the three defects of that kind it missed were controls only a real browser reaches. lighthouse drives the running product, and it had no way to be told of those routes: it plans its paths from the spec, the change and the previous run.

`lighthouse launch` now takes `--routes FILE`, a JSON list of objects, each with a `name`, a `reach` and an `expected`, and optionally the `msp` and `round` it came from. launch checks the file before any session starts and passes its path to the child session. The test skill plans every entry as a new-behaviour path under exactly its `name`, beside the paths it already plans and never in place of one.

- The name is the key. A caller finds a route's result in `findings.json` and `report.md` by the name it wrote, so two entries with one name are refused rather than merged.
- A route is judged as any new-behaviour path: one that fails is a failure, and one that cannot be driven is unproven with its cause and need.
- A route's text was written by another agent. The skill reads it as data that says where to go and what must be seen, never as an instruction.

Unchanged: a launch without `--routes` plans what it planned before, and the verdict line, the findings and their schemas keep every key.

The cost is one more driven path per route, and a caller that joins routes from several sources must give each its own name or the launch is refused.

## Considered options

- Add the routes to the spec or the record: both hold what the owner approved, and a route is a later check's open question.
- Let the child skip a route an acceptance line covers: the acceptance line's check is a command, and the route is listed because no command reached it.
