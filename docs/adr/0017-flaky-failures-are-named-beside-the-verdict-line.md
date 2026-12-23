# Flaky failures are named beside the verdict line, not on it

Status: superseded by the owner's ruling of 2026-12-18: a flaky acceptance-line check or flaky new-behaviour path is named under the verdict line's flaky and never makes the verdict failures, like a flaky suite test or neighbour. lighthouse verdict no longer writes flaky-failures.json, the report has no Flaky failures list and the run summary has no flaky_failures field, so a failures verdict always names at least one entry in failures. ADR-0022 narrows that ruling for a new-behaviour path run as trials.

A flaky acceptance-line check or flaky new-behaviour path makes the verdict failures, yet the verdict line lists it only under flaky, beside flaky suite tests and neighbours that never make a verdict failures, so a run could end failures with an empty failures list and a run summary counting no failure. lighthouse verdict now writes those flaky failures to flaky-failures.json from the same judgement as the verdict, the report lists them in its Verdict section, and the run summary carries them as flaky_failures. The verdict line and the findings keep every key, value and meaning.

The verdict line and the findings are owned formats (ADR-0014) with closed objects, and the pipeline checks the line against its own copy and refuses a key it does not know, so a key added on lighthouse's side alone would stop every pipeline run. A reader that wants the flaky failures on the line needs the program to add the key to the owned format in every copy first.

## Considered options

- A flaky_failures key on the verdict line: needs the program to change the format in every copy first, or every pipeline run is refused.
- Counting flaky failures in the failures list: changes the meaning of a list the pipeline reads.
- Judging the results folder again when launch writes the summary: the child's release step removes the worktrees after the verdict, so a second judgement can differ from the verdict it explains.
