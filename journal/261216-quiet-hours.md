# Quiet hours for the timers

> Purpose: record why no scheduled image-roll run starts from midnight to 09:00, and how the change is checked.

## 1. Why

The disks under the photo dataset never spun down: over 48 hours they changed power state zero times. `image-roll-upload.timer` started an upload run 15 minutes after each run ended, day and night, 55 runs in 14 hours. A run reads the outbox and the archive folders on the dataset, more often than a disk's spin-down timeout. The sweep ran at 04:30, inside the night as well.

John asked for no look for new rolls from midnight to 09:00.

## 2. What changed

1. `image-roll-upload.timer` runs on a calendar: `*-*-* 09..23:00/15:00`, every 15 minutes from 09:00 to 23:45, host time. `systemd-analyze calendar` on the guest gives 09:00 the next day as the next run after 23:50.
2. It has no `OnBootSec` and no `Persistent=`, so a boot in the quiet hours starts no run.
3. `image-roll-sweep.timer` moves from 04:30 to 09:30. `Persistent=true` stays, so a sweep missed while the host was off still runs after the next boot, at any hour. That is the one scheduled run that can fall in the quiet hours, and only after a boot, which is rare. Dropping `Persistent=` would make the window strict at the cost of a day's delay to a missed sweep; it was kept because a boot reads the dataset anyway.
4. The path unit is unchanged. It waits on inotify and reads nothing while it waits, so approving a roll at night still uploads at once.

## 3. Trade-off

A `READY` the path unit misses at night waits until 09:00 rather than at most 15 minutes. The timer only catches misses (issue #43), so the wait is rare and nothing is lost.

## 4. Check

The units' tests pin the calendar and refuse any boot or interval trigger on the upload timer. The live check is the disks' power history the morning after the deploy: if they still never spin down, something other than image-roll holds them.
