# Model signals deployed, and analysis cut off from the network

> Purpose: the first deploy of the model signals (#76, PR #79) to the homelab guest, and how ADR-0026's second telemetry layer was built and tested there.

## 1. The first deploy, 22:14 CET

1. Catalogue backed up first, by runbook §2 item 6. The front end was built before the services stopped, so the app was down for about 2 s.
2. `image-roll models fetch` and `models check` passed as the service user. `GET /api/health` answered `ok` with `models_not_ready: []`, and both timers were listed.
3. No roll was in review on the guest: its one roll is closed, so the first real analysis ran on a copy (§2).

## 2. Analysis with no network

ADR-0026 switches ONNX Runtime's telemetry off in code and asks the deploy for a second layer. Analysis runs only from the card script's `analyse --pending` or by hand; the web app's re-rank opens no model.

1. **What was tried on the guest**, each as the service user in a transient systemd unit, under `tcpdump`:
   1. `IPAddressDeny=any` with `IPAddressAllow=localhost`: the dataset read (a file hashed the same as root read it), connections out timed out, the test Immich on localhost answered.
   2. `IPAddressDeny=any` alone: localhost timed out too, but a name lookup still left the guest. systemd-resolved makes it on the process's behalf, over a Unix socket the IP filter does not see.
   3. Adding `InaccessiblePaths=-/run/systemd/resolve`: the lookup failed and the capture saw no DNS query. The dataset still read: the kernel's NFS client is outside the unit's filter.
   4. The review of batch 3 pointed out that systemd-resolved also answers lookups over D-Bus. On the guest, `busctl call org.freedesktop.resolve1 … ResolveHostname` still resolved a name under option 3. Hiding `/run/dbus/system_bus_socket` as well stopped it; analysis uses no D-Bus.
2. **Why a separate unit, not lines in the card's unit.** `InaccessiblePaths=` gives the unit its own mount namespace, which would hide the card's mount from the host. So the card script runs the analysis through a new root-owned helper, `deploy/bin/image-roll-analyse`, which starts it with `systemd-run` and options 3 and 4. Its output still goes to the card's journal. By-hand analyses use the same helper.
3. **A stop has to reach the analysis.** A transient unit outlives a stopped `systemd-run` (seen on the guest), so the helper traps TERM and INT and stops the unit it started. On the guest a TERM ended the analysis's unit at once.
4. **A real run.** 150 JPGs of the closed roll (16 kept, 134 set aside, 3.9 GB) were copied, ingested and analysed into a scratch root under the block: copy 40 s, ingest 29 s, analysis 258 s (1.7 s a shot with previews made, 1.1 s with them reused). A roll of 900 takes about 26 minutes, not the 15 estimated from the model timings alone.
5. The stub harness for the card script now runs the real helper too, with stubs for `systemd-run` and `systemctl` that start the analysis in its own process group and stop it the way systemd does.

## 3. The second deploy, 2026-12-18 09:01 CET

1. Batch 3 (#80) went on the guest by runbook §3.1 and item 10: the catalogue was backed up first, then the release was installed and `deploy/bin/image-roll-analyse` with the card script.
2. `sudo image-roll-analyse --pending` exited 0 with no roll waiting.
3. `GET /api/health` answered `ok` with the new version, and `systemctl list-timers 'image-roll-*'` listed both timers.
