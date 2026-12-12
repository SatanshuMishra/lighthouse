# A virtual-environment setup upgrades pip before it installs, and the check reads it without running it

Status: accepted

A new Python virtual environment holds the pip its interpreter bundled, and that pip depends on the interpreter's build, not its version: Xcode's Python 3.9.6 bundles pip 21.2.4, which refuses an editable install of a project with only pyproject.toml, while later 3.9 releases bundle newer ones. So lighthouse profile check reports a problem of kind pip for any recorded command that installs into an environment Python's venv module created before pip is upgraded there, whatever Python versions the project declares. It treats the setup command as run before every other command, and treats the programs of an environment the setup creates as present in a fresh checkout. lighthouse:init writes, and lighthouse:doctor repairs to, a setup that upgrades pip in the environment first.

## Considered options

- Run the setup under each declared Python inside profile measure or check: proves more, but makes lighthouse read CI matrices, resolve interpreters and run several installs, work the pipeline's integration suite already does per declared version.
- Flag only projects that declare a Python older than 3.11: rests on a version-to-pip table that does not hold for vendor builds such as Xcode's.
- Leave the setup to the project's CI wording: CI runners ship a fresh pip, so a setup copied from CI fails on a machine whose interpreter bundles an old one.
