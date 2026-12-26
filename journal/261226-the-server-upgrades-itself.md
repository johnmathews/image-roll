# The server upgrades itself

A merge that passes every test now reaches the server without anyone's hands ([self-upgrade.md](../docs/self-upgrade.md), [ADR-0050](../docs/adr/0050-the-server-upgrades-itself.md), #122). It is built and rehearsed. It is not on the server yet.

1. **The owner asked for What's Up Docker,** which upgrades the other apps. It only sees containers, and image-roll runs on the host. A dummy container could have triggered a script, but only once for a version, so a card in the reader at that moment would have needed a second mechanism. The owner chose a timer.
2. **`latest` was published before the tests had ended.** `image.yml` ran beside `ci.yml` on a push. It now starts when CI has passed.
3. **The server never tested what it ran.** It resolved the libraries anew at each upgrade. It now installs the versions of `uv.lock`, with their checksums.
4. **Root's files are the line.** A version that changes `deploy/` waits for a person. That also gives every release with a hand step one way to say so.
5. **The rehearsal on real systemd found what the tests with a stand-in did not:** `systemctl reset-failed` is an error for a unit that systemd has not loaded, which stopped both the upgrade and the way back. And after a person had fetched missing model files, the script asked for the `deploy/` files again.
6. **Fifteen faults put into the script on purpose** were each caught by a test, after one of them had shown that the stand-in's registry was wrong.
7. **Not tried:** the guest, a real card during an upgrade, Pushover, and the publishing workflow, which can only run on `main`.
