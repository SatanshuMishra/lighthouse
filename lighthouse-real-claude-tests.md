# lighthouse-real-claude-tests: Replace every scripted claude in lighthouse's tests with the real Claude Code CLI
Status: active
Updated: 2026-12-10T14:14:53.991Z
Next ids: c5 D4 R1 S1

## Goal

No lighthouse test stands in a fake claude (intent J6): the CLAUDE_STUB in tests/test_launch.py, Stubs.claude in tests/accept_support.py and every test using them become real-Claude tests under rules R1 to R7 of /Users/Shared/pipeline-realclaude-2026-12/INTENT.md, with one real launch shared by every assertion that reads it, and a case real Claude never produces deleted with the code only it reached.

## Done when

- [ ] c1 No test in lighthouse puts a scripted claude on PATH; every test whose code under test starts claude runs the installed CLI pinned per R1.
- [ ] c2 Real-Claude tests fail on this Mac when claude is missing and skip when CI is set (R6), and the suite passes on this Mac with real Claude.
- [ ] c3 Each case real Claude never produces is deleted with the code only it reached (R5).
- [ ] c4 The change ships as a pull request reviewed by the pipeline and left for the owner to merge.

## Where things stand

interphase handed off docs/specs/real-claude-tests.md with its decisions, record and items: 7 Steps, 32 locked rows across tests/test_real_claude.py, tests/test_real_claude_gate.py, tests/test_launch_real.py and tests/test_trial_real.py. GLOSSARY.md gained Real-Claude test and Recording wrapper; docs/adr/0019 records the decision. Run home ~/.mitosis/lighthouse/real-claude-tests holds facts.json.

## Next step

The drive parked at lead for the owner: Every commit in this run must be signed with the passphrase-protected SSH key ~/.ssh/id_ed25519, and no SSH agent holding it is reachable from the unattended session, so Lane 0's commit failed and every later commit would fail the same way. Turning off signing would override the owner's global git policy and push unsigned commits, which is the owner's decision. Resume at the build state after loading the key into an agent the drive inherits (ssh-add) or after deciding on unsigned run commits; Lane 0's written tests remain untracked in the real-claude tree.; it resumes on pipeline drive event --name resume.

## Decisions in force

- D1 hand-off: build real-claude-tests as one MSP through the drive: Hand the spec to pipeline setup and the drive as one MSP, real-claude, with slug real-claude-tests and the FEATURE branch fix/real-claude-tests; the owner's waiver of the interview stands in for the read-back approval.
- D2 lead: spec-check refused: retry: Gave launch-cost-record the 0.10.1 version bump with plugin.json and CHANGELOG.md in its files; the release check and guarantees check now pass, so spec-check can be retried.
- D3 lead: build fail: park: Every commit in this run must be signed with the passphrase-protected SSH key ~/.ssh/id_ed25519, and no SSH agent holding it is reachable from the unattended session, so Lane 0's commit failed and every later commit would fail the same way. Turning off signing would override the owner's global git policy and push unsigned commits, which is the owner's decision. Resume at the build state after loading the key into an agent the drive inherits (ssh-add) or after deciding on unsigned run commits; Lane 0's written tests remain untracked in the real-claude tree.

## Open risks

## Settled, do not reopen

## Where the details live

- Intent: /Users/Shared/pipeline-realclaude-2026-12/INTENT.md (J6; R1 to R7 under 'How a test uses real Claude')
