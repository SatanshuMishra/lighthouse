# audit-lighthouse-records: Lighthouse's share of the 2026-12-07 pipeline audit: a verdict that agrees with its counts, and launch records that survive interruption
Status: parked
Updated: 2026-12-08T17:11:02.991Z
Next ids: c5 D5 R2 S1

## Goal

Implement M7 and M1 (as it bears on lighthouse's own records) from /Users/Shared/pipeline-audit-2026-12/INTENT.md in lighthouse through the full lane of the request pipeline, unattended: flaky paths are named in a new field so the verdict and its counts agree, an interrupted launch writes its run end, and a relaunch never reuses a results folder.

## Done when

- [ ] c1 The final JSON verdict line and findings.json keep every existing field and meaning, and a new separate field names flaky paths, so a verdict of failures always has failures or flaky paths behind it (M7, N12).
- [ ] c2 A lighthouse launch that is interrupted writes a run end for its run (M1, D12).
- [ ] c3 A relaunch of the same run writes to a new results folder and never reuses one an earlier launch used (M1, D12).
- [x] c4 pipeline drive wait returns for this run, and its next sentence, state and pull request links are reported. evidence: the second drive wait returned awaiting-feature-merge with next sentence and FEATURE pull request https://github.com/SatanshuMishra/lighthouse/pull/38 reported to the parent session

## Where things stand

Interphase handed off slug verdict-counts-and-launch-records (MSP records, six Steps, 0 unproven criteria, 15 assumptions); its one spec review's ten issues are fixed. pipeline setup pushed FEATURE branch fix/verdict-counts-and-launch-records; the drive built, reviewed and shipped MSP records as https://github.com/SatanshuMishra/lighthouse/pull/37 (mitosis/records into the FEATURE branch, lighthouse 0.10.0, 23 files) which the owner merged at cb9e447; lighthouse run 1 proved the FEATURE branch green (28 of 28 acceptance checks, no failures, unproven or flaky), integration committed a refreshed .lighthouse/profile.json (3fc6192), and the drive opened FEATURE pull request https://github.com/SatanshuMishra/lighthouse/pull/38 into main and rests in awaiting-feature-merge; on 38, validate and trial-on-macos passed and test (3.9) and test (3.14) were pending when the wait returned.

## Next step

The owner merges FEATURE pull request https://github.com/SatanshuMishra/lighthouse/pull/38 (fix/verdict-counts-and-launch-records into main); then a session resumes this thread, syncs, and runs pipeline drive event --repo /Users/satanshumishra/Documents/DevLabs/lighthouse --slug verdict-counts-and-launch-records --name feature-merged, which carries clean-up and the release tag.

Needs: D4, R1.

## Decisions in force

- D1 The verdict line and findings.json keep every key and meaning; flaky failures go to a new flaky-failures.json written by lighthouse verdict, the report's Verdict section and the run summary's new flaky_failures field, because h13 and h14 are closed owned formats the pipeline validates against its own copy.
- D2 A results folder belongs to one launch: launch refuses a folder that holds anything and claims an absent or empty one with an exclusive claim.json; a refused launch writes nothing there.
- D3 A launch stopped by SIGINT, SIGTERM, SIGHUP or SIGQUIT writes run.end and its summary as blocked with interrupted naming the signal; the next launch in the repository closes a run whose launch process is gone, with interrupted gone.
- D4 hand-off: build verdict-counts-and-launch-records through the pipeline drive as one MSP: Hand off as written: pipeline setup cuts fix/verdict-counts-and-launch-records and the drive builds the one MSP records, reviews it, ships and integrates it unattended; the run asks the owner nothing and never merges.

## Open risks

- R1 A pipeline drive that relaunches lighthouse into the same results folder now gets a refusal (exit 2); the pipeline must give each launch its own folder.

## Settled, do not reopen

## Where the details live

- Spec, record, items and decisions: docs/specs/verdict-counts-and-launch-records.* (gitignored)
- Run home: ~/.mitosis/lighthouse/verdict-counts-and-launch-records/ (facts.json, CHARTER.md, run.zsh, records/)
- Pipeline-side hand-over note: lighthouse-records-handover.md in the parent session's shared notes folder

- Intent: /Users/Shared/pipeline-audit-2026-12/INTENT.md (I1 to I11, directives M1 and M7 for lighthouse)
- Defects: /Users/Shared/pipeline-audit-2026-12/METRICS-DEFECTS.md (N12, D12) and evidence/ beside it
