# A closed roll comes back as a new roll

**Status:** accepted (2026-12-27). Amends section 2.7 of [ADR-0010](0010-keep-only-the-keepers.md) ("the app has no Restore"); the rest of ADR-0010 stands.

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

A real roll was approved to try out the app: 16 shots kept, 920 not. The decisions were no judgement of the photos, and the sweep was due to delete the 920. The only way back was by hand and file by file, and a rescued file could not be reviewed: ingest knows its content as not kept and skips it.

## 2. Decision

1. `image-roll bring-back <roll>` puts the shots that a closed roll did not keep under review again, until the sweep has deleted one of them.
2. They become a **new roll** with nothing decided. The kept shots stay in `library/` and Immich, and the old roll retires with them.
3. One transaction makes the new roll, moves the shots and files to it and retires the old roll. The files leave `set_aside` there, so no later sweep can select them.
4. The folder is then renamed from `_rejected/<old>/` to `00_inbox/<new>/`. No file is copied or deleted.
5. The catalogue goes first. A run that stops before the rename leaves a folder that nothing deletes, and the same command finishes it.
6. The folder has to hold exactly the catalogued files, by name and size. Promote still checks every checksum before an upload.
7. It is a command on the server. The review app gets no button.

## 3. Alternatives

| Alternative | Against it |
| --- | --- |
| open the same roll again | it would hold archived and undecided shots together, and promote, upload and close each expect one or the other |
| forget the files' checksums and ingest the folder | copies every byte, and needs a schema change for a roll that is half finished, half removed |
| rename first, then the catalogue | after a crash the catalogue still says `set_aside`, with the files in the inbox under a name it does not know |
| start with an empty catalogue | loses the open rolls, the presets' settings and the preferences |

## 4. Consequences

1. The old roll's decisions, history and analysis are lost, as at every retirement. The new roll needs an analysis.
2. No migration: the version before this one reads the result.
3. The 14 days start again when the new roll is closed.
4. An edit belongs to the photo's checksum, so it is there again.
