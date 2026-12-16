# Ask follow-ups and the sweep on a stale mount

> Purpose: record the four follow-ups of the Ask work (#54) and the sweep's fix for an unreadable folder (#62), with what was measured and why each call was made.

## 1. The sweep on a stale NFS handle (#62)

The photos dataset came back unmounted after a file-server reboot on 2026-12-15. At 04:30 the next morning the sweep ended in a raw traceback: `_tidy` read a closed roll's set-aside folder with `os.lstat` and caught only `FileNotFoundError`, so `ESTALE` escaped. Nothing was deleted or recorded wrongly, because the crash came after the deletions.

1. A due roll's folder, or `_rejected/` itself, that cannot be read now stops the sweep with a `SweepError` and a hint to check the mount, before any file is touched. Only "not found" means absent. An unreadable folder must never count as missing, because a missing folder is how a person confirms the files are gone.
2. A closed roll's folder that cannot be read while it is tidied, and a `_rejected/` that cannot be read while strays are listed, are listed problems. The run goes on and exits 1.
3. Python 3.13's `Path.is_dir()` raises on `ESTALE` rather than answering `False`, so the root check needed the same handling as the roll folders.

The tests make `os.lstat` or `os.stat` raise `ESTALE` for one path. All five fail on the old code.

## 2. C1: a cap on the docs search queue

`DocsSearches` kept a waiter per tab id, so one client sending many ids could queue many searches, each holding a place for up to 5 s. At most 8 now wait. One more, from a panel with none waiting, answers `no_answer` at once and logs a line. A search from a panel already waiting still replaces its own and is never refused.

It answers `no_answer` rather than `superseded` because the panel asks again for the words on screen when it gets `superseded`, which would turn a full queue into a retry loop.

## 3. C2: the ↗ glyph in the design system

`out.svg` was in the repository from #52 but not in the artifact. It is now uploaded, recorded in the Icons group of `design-system.json`, and the artifact's Icons README is the repository's. The artifact's README was the pre-#52 text with no hand edits, so nothing on the page was overwritten.

## 4. C3: the Dependabot alerts

The four medium alerts on `glob` and `minimatch` came through `@vue/test-utils` → `js-beautify` → `glob` 13 and `editorconfig` 3. `npm audit fix --force` would have downgraded `@vue/test-utils`. Overrides pin `glob` ^14.0.6 and `editorconfig` ^4.0.3 under `js-beautify` instead. `npm audit` reports none, and the unit tests pass. Both are build- and test-time only.

## 5. C4: escaped Ask events, closed with no cap

The worry was that `frame()` writes ASCII-only JSON, about 2x the bytes for CJK and 3x for emoji, so a reply near the 256 KiB event cap could pass the browser's 512 KiB stream limit.

Measured: the documentation server encodes its `reply` event with `json.dumps` and its default `ensure_ascii=True`, so it arrives already escaped. The `answer` frame is the same size as the reply event: 256.0 KiB in and 256.0 KiB out for ASCII, CJK and emoji replies at the cap. Its chat writes at most 2048 tokens, a few tens of KiB. No cap is needed, and `docs/api.md` §4.16 item 7 says why.
