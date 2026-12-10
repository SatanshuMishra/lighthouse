# Tests start the real Claude Code CLI

Status: accepted

Every lighthouse test whose code under test starts claude runs the installed Claude Code CLI, found on PATH with the configuration folder's plugin cache left out and pinned to claude-sonnet-5-5 through the CLI's model alias variables, at the lowest effort the behaviour allows. A test may put a recording wrapper named claude first on PATH, which records what it was given and then replaces itself with the real CLI unchanged; no test writes a program that answers in claude's place. One support module in the tests folder owns the lookup, the wrapper, the signed-in and signed-out environments and a process-wide memo, so each real launch is made once per test process and read by every assertion about it. Real-Claude tests skip when CI is set and fail when CI is unset and claude is missing, because the owner runs them on this Mac before each release. A test of a reply real Claude never sends is deleted with the code only it reached, which removed launch's list of unpriced models. A gate test reads every test module and fails when one passes the literal claude to a call or holds a claude script, so the suite cannot drift back.

A suite run on this Mac spends real money, about a dollar for the signed-in launches, and signed-in launches run under the owner's real HOME, because the CLI is not signed in under any other.

## Considered options

- Scripted replies played back by a program named claude: they pass whatever the installed CLI really does and keep alive code only a typed reply reaches, the defect this decision removes.
- Real-Claude tests in GitHub CI: CI holds no signed-in account, and the owner bounds the cost by running them before each release instead.
- A temporary HOME for signed-in launches: the CLI answers that it is not logged in under any HOME or configuration folder other than the owner's.
