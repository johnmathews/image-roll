# Phase 3's first decisions: what a render belongs to, and which engine makes it

> Purpose: the two decisions that open Phase 3 ([#94](https://github.com/johnmathews/image-roll/issues/94)), written down on 2026-12-23, and what was found to be out of date on the way.

## 1. Decisions

1. [ADR-0031](../docs/adr/0031-renders-and-edits-belong-to-the-original.md): an edit list belongs to its original's SHA-256, and a render to that checksum and its recipe. Retiring a roll deletes its shots and file rows, and the checksum is what stays.
2. [ADR-0032](../docs/adr/0032-darktable-renders-raw-files.md): darktable 5.8.0, pinned with one full recipe, renders RAW files. image-roll's own code applies the LUTs, and rawpy stays for previews. John approved this with the plan. It holds only if a test render fits on the guest.
3. Phase 3 stops at rendering and comparing. Presets on a photo and renders in Immich are Phase 4 ([#14](https://github.com/johnmathews/image-roll/issues/14)).

## 2. Left open on purpose

1. The table for edit lists, and what happens to one whose original is deleted (#14).
2. How darktable is installed on the guest.

## 3. What was out of date

`docs/architecture.md` §4 was checked against every import in `src/image_roll/`:

- `search` uses six modules of `analysis`, and the text named one.
- `demo` also uses `promote`, `upload` and `progress`.
- `web` uses `demo.login`, for the demo password. It does not use `ingest`, which the text allowed.
- The list of outside services left out two direct calls to Immich (the checksum check and the settings page's ping) and the model downloads from GitHub and Hugging Face.

The README's Phase 0 text still holds: #73 is closed and was not named there, and #2 is open for the same two checks.

## 4. Immich ([#65](https://github.com/johnmathews/image-roll/issues/65))

1. **v3.4.3** (2026-12-16) fixes a critical flaw: a file sent to the server could run code there through exiftool. Its API spec differs from v3.4.2's in the version number only.
2. **v4.0.1** (2026-12-21) is now the latest stable release. ADR-0012 asks for a test upload before a new major version, and none has run.
3. Compared with v3.4.3's spec, the v4.0.1 upload, stack, tag and checksum-check calls keep their methods and paths, and the checksum check's request and answer are unchanged. A spec does not show that immich-go works against it.
4. The homelab's Immich is upgraded in its own project: image-roll does not manage that server.

## 5. exiftool on Debian 13

The flaw matches one in exiftool itself, [CVE-2026-151084](https://security-tracker.debian.org/tracker/CVE-2026-151084): versions from 13.20 to before 13.68. On 2026-12-23 Debian lists 13.25, the version in Debian 13, as vulnerable, and [runbook](../docs/runbook.md) §3 installs that package.

The advisory says the code runs when tags are copied or read with the Struct option. `image_roll.catalogue.metadata` does neither, so image-roll's own reads do not look exposed. The container image pins 13.68.
