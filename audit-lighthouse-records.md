# audit-lighthouse-records: Lighthouse's share of the 2026-12-07 pipeline audit: a verdict that agrees with its counts, and launch records that survive interruption
Status: active
Updated: 2026-12-08T06:27:32.090Z
Next ids: c5 D1 R1 S1

## Goal

Implement M7 and M1 (as it bears on lighthouse's own records) from /Users/Shared/pipeline-audit-2026-12/INTENT.md in lighthouse through the full lane of the request pipeline, unattended: flaky paths are named in a new field so the verdict and its counts agree, an interrupted launch writes its run end, and a relaunch never reuses a results folder.

## Done when

- [ ] c1 The final JSON verdict line and findings.json keep every existing field and meaning, and a new separate field names flaky paths, so a verdict of failures always has failures or flaky paths behind it (M7, N12).
- [ ] c2 A lighthouse launch that is interrupted writes a run end for its run (M1, D12).
- [ ] c3 A relaunch of the same run writes to a new results folder and never reuses one an earlier launch used (M1, D12).
- [ ] c4 pipeline drive wait returns for this run, and its next sentence, state and pull request links are reported.

## Where things stand

Not started.

## Next step

Run lighthouse readiness on the checkout, then invoke interphase:feature with the request naming INTENT.md's lighthouse row, I1 to I11 as owner-stated, and Work autonomously.

## Decisions in force

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-audit-2026-12/INTENT.md (I1 to I11, directives M1 and M7 for lighthouse)
- Defects: /Users/Shared/pipeline-audit-2026-12/METRICS-DEFECTS.md (N12, D12) and evidence/ beside it
