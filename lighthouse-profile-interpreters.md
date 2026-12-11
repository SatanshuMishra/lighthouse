# lighthouse-profile-interpreters: Fix D17: a lighthouse profile's setup installs the project under every interpreter it declares
Status: active
Updated: 2026-12-11T19:32:56.682Z
Next ids: c5 D1 R1 S1

## Goal

A profile lighthouse:init writes or lighthouse:doctor repairs installs the project under every interpreter the project declares it supports, and lighthouse:doctor repairs an existing profile with this fault (D17 in /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md).

## Done when

- [ ] c1 A profile lighthouse:init writes for a pyproject-only Python project whose declared interpreters include 3.9 has a setup that installs the project under 3.9 and every other declared interpreter.
- [ ] c2 lighthouse profile check reports a profile whose setup cannot install the project under a declared interpreter, and lighthouse:doctor repairs it so the check passes.
- [ ] c3 The fix is proven by tests that run the real Claude Code CLI on Opus or Sonnet, never a scripted stand-in.
- [ ] c4 The change ships as a pull request reviewed by the pipeline and left for the owner to merge.

## Where things stand

Not started.

## Next step

Run the full lane's readiness gate (lighthouse readiness --repo /Users/satanshumishra/Documents/DevLabs/lighthouse), then invoke interphase:bug with the owner's intent and the interview waiver.

## Decisions in force

## Open risks

## Settled, do not reopen

## Where the details live

- Defect: /Users/Shared/pipeline-realclaude-2026-12/FINDINGS.md, sections 'D6 on 0.29.4 and the real trigger of D16 (p04 canary)' and 'D17'
- Failing setup log: /Users/satanshumishra/.mitosis/pipeline-proof-python/ledgerlite-budgets-month/integration.suite.3.9.head.setup.log
- Intent rules for real-Claude tests: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md
