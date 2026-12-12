# lighthouse-profile-interpreters: Fix D17: a lighthouse profile's setup installs the project under every interpreter it declares
Status: parked
Updated: 2026-12-12T20:40:59.561Z
Next ids: c5 D7 R1 S1

## Goal

A profile lighthouse:init writes or lighthouse:doctor repairs installs the project under every interpreter the project declares it supports, and lighthouse:doctor repairs an existing profile with this fault (D17 in /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md).

## Done when

- [ ] c1 A profile lighthouse:init writes for a pyproject-only Python project whose declared interpreters include 3.9 has a setup that installs the project under 3.9 and every other declared interpreter.
- [ ] c2 lighthouse profile check reports a profile whose setup cannot install the project under a declared interpreter, and lighthouse:doctor repairs it so the check passes.
- [ ] c3 The fix is proven by tests that run the real Claude Code CLI on Opus or Sonnet, never a scripted stand-in.
- [ ] c4 The change ships as a pull request reviewed by the pipeline and left for the owner to merge.

## Where things stand

interphase handed off slug profile-setup-interpreters (2 build Steps in MSP profile-interpreters, 6 criteria, none unproven); pipeline setup cut and pushed FEATURE branch fix/profile-setup-interpreters. The drive is in review round 4 of MSP profile-interpreters, after three run-lead fix rounds on mitosis/profile-interpreters; no pull request is open yet.

## Next step

The drive entered awaiting-feature-merge: the feature pull request is ready to merge; it resumes on pipeline drive event --name feature-merged.

## Decisions in force

- D1 hand-off: build profile-setup-interpreters as one MSP through the drive: Hand the spec to pipeline setup and the drive as one MSP, profile-interpreters, with slug profile-setup-interpreters and FEATURE branch fix/profile-setup-interpreters; the owner's instruction to work autonomously stands in for the read-back approval.
- D2 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D3 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D4 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D5 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure
- D6 lead: validate lead: review: the lead reason stays in the run home for a review-loop failure

## Open risks

## Settled, do not reopen

## Where the details live

- Run home: /Users/satanshumishra/.mitosis/lighthouse/profile-setup-interpreters (facts.json, CHARTER.md, run.zsh); spec, decisions, record and items: docs/specs/profile-setup-interpreters.*; ADR docs/adr/0020-a-venv-setup-upgrades-pip-before-it-installs.md
- Defect: /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md, sections 'D6 on 0.29.4 and the real trigger of D16 (p04 canary)' and 'D17'
- Failing setup log: /Users/satanshumishra/.mitosis/pipeline-proof-python/ledgerlite-budgets-month/integration.suite.3.9.head.setup.log
- Intent rules for real-Claude tests: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md
