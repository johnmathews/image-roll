# Reviewer preferences live in the catalogue

**Status:** accepted (2026-12-19).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The depth overlay shades its bands in one of two colour sets, three hues or a ramp from pale to deep, picked in Settings (#81, D36). John decided on 2026-12-19 that the choice belongs to the reviewer's account and follows them to every browser (D38). The app has one user (ADR-0011).

## 2. Decision

1. Migration 0008 adds the table `preferences`: one row per preference set, with its name, its value, when it was set and by what. A preference with no row has its default.
2. Which preferences exist, the values each takes and its default are named in one place in Python, `image_roll.catalogue.preferences`. The schema checks neither, so a new preference or value needs no migration.
3. Only `Catalogue` reads and writes the rows. A change is all or none and logs a `preference_changed` event per changed value.
4. `GET /api/preferences` answers every preference with its default filled in. `PUT /api/preferences` takes one or more and answers the same. A name or value not taken is `422 preference_invalid`. Both sit behind the login.
5. The first preference is `depth_colours`: `hues` (the default) or `ramp`.

## 3. Alternatives

1. **The browser's `localStorage`, as the theme is.** No server work, but each browser and phone would need the choice made again. D38 rules it out.
2. **A column on `account`.** That table holds a row only once the password is changed, and its hash may not be null, so a reviewer who never changed the password would have nowhere to keep a choice. A column per preference would also need a migration for each new one.

## 4. Consequences

1. The migration is one-way: an earlier release refuses schema 8. Back up the catalogue before the first start, and run `image-roll init` as the service user after the install so it migrates at once (runbook §3.1, item 12). To back out, restore that backup and install the earlier release, losing any preference set since.
2. With no catalogue both routes answer `503 dataset_not_ready`.
3. A value a later release no longer takes reads as the default.
4. The theme stays per browser.
