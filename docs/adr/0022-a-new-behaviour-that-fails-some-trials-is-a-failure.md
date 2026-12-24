# A new behaviour that fails some of its trials is a failure

Status: accepted, on the owner's ruling of 2026-12-23. Narrows the ruling of 2026-12-18 recorded on ADR-0017.

A new-behaviour path run as trials was flaky when it passed some trials and not all, and a flaky path never makes the verdict failures. In one recorded run two real defects each passed two of three trials, were listed as flaky, and reached a green verdict. A new behaviour has no earlier version to compare with: nothing shows that its failing trial is noise, and the change under test is the only thing that could have caused it.

`lighthouse verdict` now classes a new-behaviour path with trials as passed only when every trial on FEATURE passed, and as a failure otherwise. It is named in the verdict line's failures.

Unchanged:

- A new-behaviour path without trials that failed once and passed on its retry stays flaky.
- A neighbour run as trials keeps its comparison with core, and an acceptance-line check run several times keeps its flaky class: both have something to compare with or a second look at the same build.
- The verdict line, the findings and their schemas keep every key.

The cost is a run held for a trial that fails for a reason outside the product, such as a model that words one reply differently. The answer to that is a path whose expected outcome is graded on what happened and not on wording, which the test skill already asks for.
