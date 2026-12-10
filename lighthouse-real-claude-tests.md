# lighthouse-real-claude-tests: Replace every scripted claude in lighthouse's tests with the real Claude Code CLI
Status: active
Updated: 2026-12-10T13:11:40.838Z
Next ids: c5 D1 R1 S1

## Goal

No lighthouse test stands in a fake claude (intent J6): the CLAUDE_STUB in tests/test_launch.py, Stubs.claude in tests/accept_support.py and every test using them become real-Claude tests under rules R1 to R7 of /Users/Shared/pipeline-realclaude-2026-12/INTENT.md, with one real launch shared by every assertion that reads it, and a case real Claude never produces deleted with the code only it reached.

## Done when

- [ ] c1 No test in lighthouse puts a scripted claude on PATH; every test whose code under test starts claude runs the installed CLI pinned per R1.
- [ ] c2 Real-Claude tests fail on this Mac when claude is missing and skip when CI is set (R6), and the suite passes on this Mac with real Claude.
- [ ] c3 Each case real Claude never produces is deleted with the code only it reached (R5).
- [ ] c4 The change ships as a pull request reviewed by the pipeline and left for the owner to merge.

## Where things stand

Not started.

## Next step

Run the full-lane pipeline: lighthouse readiness, then interphase with the owner-waived interview citing J6 and R1 to R7, then pipeline setup and the drive.

## Decisions in force

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md (J6; R1 to R7 under 'How a test uses real Claude')
