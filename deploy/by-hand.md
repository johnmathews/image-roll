# Steps that a person does before a release

The server upgrades itself, except when anything in `deploy/` changed ([self-upgrade.md](../docs/self-upgrade.md) §4). A release that needs a person and changes no other file here adds a line to this list, so that the server stops and asks. Newest first.

A line is needed for a new package or tool on the server, a new setting without which something stops working, or a new RAW recipe (runbook §3.1 item 25). None is needed for a catalogue migration, a new Python package or a new model file: the server handles the first two, and stops by itself for the third.

- 2026-12-26: the first version that upgrades itself. Install all of `deploy/` as [self-upgrade.md](../docs/self-upgrade.md) §3 says.
