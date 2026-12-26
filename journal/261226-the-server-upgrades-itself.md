# The server upgrades itself

A merge that passes every test now reaches the server without anyone's hands ([self-upgrade.md](../docs/self-upgrade.md), [ADR-0050](../docs/adr/0050-the-server-upgrades-itself.md), #122). It is built and rehearsed. It is not on the server yet.

1. **The owner asked for What's Up Docker,** which upgrades the other apps. It only sees containers, and image-roll runs on the host. A dummy container could have triggered a script, but only once for a version, so a card in the reader at that moment would have needed a second mechanism. The owner chose a timer.
2. **`latest` was published before the tests had ended.** `image.yml` ran beside `ci.yml` on a push. It now starts when CI has passed.
3. **The server never tested what it ran.** It resolved the libraries anew at each upgrade. It now installs the versions of `uv.lock`, with their checksums.
4. **Root's files are the line.** A version that changes `deploy/` waits for a person. That also gives every release with a hand step one way to say so.
5. **The rehearsal on real systemd found what the tests with a stand-in did not:** `systemctl reset-failed` is an error for a unit that systemd has not loaded, which stopped both the upgrade and the way back. And after a person had fetched missing model files, the script asked for the `deploy/` files again.
6. **An independent review found what both had missed.** A run that finished an upgrade after a power cut could put the backup back over a night's decisions. A migration went on after its run was stopped, because systemd owns it and not the script. The packages' start-up files ran as root during the install. A full disk made the script crash without a message. All are fixed, and each has a test. A second look found six more, three of them made by the fixes: a list of packages could still make root build one from its source, and an upgrade that could not end kept out the version that would have repaired it. A third look found that a second attempt after a failed way back replaced the only backup that the old version could open, and that closing the terminal of a run by hand left the app down.
7. **The rule that came out of it:** only the run that made a backup may put it back. A later run goes forward or asks for a person.
8. **`/api/health` never opens the catalogue,** so it says `ok` for a version that cannot read it. On the way back the script now makes the old version open it.
9. **The app now says when a change is still being made** (`writes_in_progress` in its health answer), because it logs a request only when it has answered.
10. **Fifty-five faults put into the script on purpose** were each caught by a test. One was not at first: the test looked at the exit code, which is the same for "not now".
11. **The package on ghcr.io is private,** so the server cannot fetch it yet. The owner has to make it public.
12. **Not tried:** the guest, a real card during an upgrade, Pushover, and the publishing workflow, which can only run on `main`.
