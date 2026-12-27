# image-roll: instructions for agents

image-roll moves photos and video from a camera card into Immich: ingest to a read-only roll, cull in a browser, promote, upload. The design and its decision table are in [README.md](README.md). Read it before changing anything.

## 1. Rules for every agent

These are the README's rules. Each one has a check behind it or is on the way to one ([docs/architecture.md](docs/architecture.md) §5).

1. **Originals are sacred.** Nothing writes to, moves or deletes a file on a card. A roll in `00_inbox/<roll>/` is read-only until its roll is closed, and tests compare the inbox before and after every operation that is not a close. A file is deleted only under [ADR-0010](docs/adr/0010-keep-only-the-keepers.md)'s conditions: it is a verified duplicate of a `library/` copy, or its shot is not kept, its roll's upload is recorded and 14 days have passed. Two modules act on those conditions and no other code changes or removes a file of a roll: the close (`image_roll.upload.close`), which removes a keeper's inbox copy once its `library/` copy has read back, and the sweep (`image_roll.retention.sweep`), which deletes a set-aside file of a shot that was not kept. One more moves a closed roll's folder back into the inbox and changes no file: `image_roll.retention.bring_back` ([ADR-0051](docs/adr/0051-a-closed-roll-comes-back-as-a-new-roll.md)). A shot is kept only when it is marked keep ([ADR-0013](docs/adr/0013-keep-or-nothing.md)): the app has no reject.
2. **No silent loss.** A file changes stage only through `Catalogue`, which logs the change. That covers setting a shot that was not kept aside and deleting it: no file leaves the disk without a logged change, and no code deletes a file outside rule 1's conditions.
3. **Camera-agnostic.** No camera model, make or format assumption in pipeline code. Camera-specific behaviour is keyed by EXIF make and model.
4. **Shots, not files.** Every feature works on shots of every shape, including single-file shots, Live Photos and videos.
5. **Small, reviewed changes.** Tests included, independently reviewed before merge.
6. **Decisions are written down.** A hard-to-reverse choice gets an ADR and a line in [docs/adr/in-force.md](docs/adr/in-force.md), in the same change.
7. **Ask, don't guess, on open questions.** Anything the README marks *Open* goes to John.

## 2. Commands

```bash
uv sync                          # install
uv run pytest                    # tests
uv run pytest -n auto --cov --cov-report= && uv run coverage report   # tests with the coverage floor, one worker per core
uv run ruff check . && uv run ruff format --check .       # lint and format
uv run mypy                      # types (strict)
python3 scripts/check_adr_digest.py .                     # every ADR is in the digest
python3 scripts/check_docs.py .                           # every docs link, anchor and stamp holds
python3 scripts/check_design_system.py brand/design-system --complete   # the design-system gate
uv run image-roll --help         # the CLI
```

The front end, from `frontend/` ([docs/frontend.md](docs/frontend.md)):

```bash
npm ci                           # install
npm run lint && npm run format:check && npm run type-check   # lint, format and types
npm test                         # unit tests
npm run tokens:check && npm run colours:check                # tokens.css is fresh, no raw colour in src
npm run build                    # type check, then build into src/image_roll/web/static/
npm run test:e2e                 # build, then end-to-end tests against a real demo roll
npm run demo                     # the built app on a fresh demo roll
```

CI runs the checks among these on every push and pull request (`.github/workflows/ci.yml`).

## 3. Where the facts live

| Question | Read |
| --- | --- |
| What the product is and what was decided before the build | [README.md](README.md) |
| What is decided now, by topic | [docs/adr/in-force.md](docs/adr/in-force.md), then the ADRs it names |
| How the modules fit together | [docs/architecture.md](docs/architecture.md) |
| What the catalogue holds and how to read and change it | [docs/catalogue.md](docs/catalogue.md) |
| How files are classified, read and grouped into shots | [docs/shots.md](docs/shots.md) |
| The review API's endpoints, the demo roll and the container image | [docs/api.md](docs/api.md) |
| The brand, its rules and the calls behind them | [docs/brand.md](docs/brand.md), [docs/brand-design.md](docs/brand-design.md) |
| How the review app is built, run and tested, its keyboard map and how to add a component | [docs/frontend.md](docs/frontend.md) |
| How a card becomes a roll, and what a rerun does after a crash | [docs/ingest.md](docs/ingest.md) |
| How analysis previews, groups, scores and ranks a roll | [docs/analysis.md](docs/analysis.md) |
| How a Lightroom preset becomes a LUT, what to export from Lightroom for it, and how the server checks the presets for the app's Presets page | [docs/presets.md](docs/presets.md) |
| How a preset's LUT is fitted to photos, how the other photos judge it and what a pass can miss | [docs/matching.md](docs/matching.md) |
| How a photo is cropped, straightened and corrected for perspective, the same in the browser and on the server, and how a RAW lies beside its JPG | [docs/edit.md](docs/edit.md) |
| How a RAW file becomes a 16-bit TIFF, the recipe, and why a render never runs beside an analysis | [docs/render.md](docs/render.md) |
| How a roll is promoted, uploaded, archived and closed, and the markers in the outbox | [docs/promote-upload.md](docs/promote-upload.md) |
| How an edited keeper gets its finished photo in Immich: frozen at approval, made by the render queue, sent by the upload | [docs/promote-upload.md](docs/promote-upload.md) §17 |
| How the daily sweep deletes the files not kept after 14 days, how a roll is removed before approval, and how a closed roll's photos come back under review | [docs/promote-upload.md](docs/promote-upload.md) §15, §16 and §18 |
| How to install, upgrade, configure and recover on the homelab, and how to rescue a shot that was not kept | [docs/runbook.md](docs/runbook.md) |
| How a merge reaches the server by itself, when it waits, and how to pause it | [docs/self-upgrade.md](docs/self-upgrade.md) |
| How to set up, test and add a command | [docs/development.md](docs/development.md) |
| What happened and why | `journal/` |

## 4. Conventions

1. Python 3.13, type annotations everywhere, `uv` for everything, `pytest` and `coverage`.
2. One package, `image_roll`, under `src/`. Tests mirror it under `tests/`.
3. Every pipeline path comes from `image_roll.config.Settings`. No module builds one by hand.
4. Only `image_roll.catalogue.store.Catalogue` runs SQL. `catalogue/db.py` opens and migrates the database for it.
5. Expected failures raise `ImageRollError` with a message (what failed and why) and a hint (what to do). The CLI prints both.
6. A command lives in its package's `cli.py` as `register(subparsers)` and is listed in `COMMAND_MODULES` in `src/image_roll/cli.py`.
7. A test that needs exiftool carries `@pytest.mark.requires_exiftool`. CI sets `IMAGE_ROLL_REQUIRE_TOOLS=1` so it cannot skip.
8. Docs: no first person, active voice, numbered H2 headings, a status stamp on living docs. ADRs stay under 400 words.

## 5. UI work

1. UI work follows the design system in `brand/design-system/`. [docs/brand.md](docs/brand.md) says where things are and how to run the gate and the preview. Build only from its tokens, components and voice. A missing piece is added to the system first.
2. A visual change starts as a mockup in `brand/design-system/mockups/` and waits for John's pick before any code. Use the `design-system` skill.

## Shipping

- **Lands by:** pull request
- **Batches:** units are built and reviewed on local branches, merged locally into one branch per batch, and each batch is one pull request. This keeps the CI queue short.
- **Who merges:** the lead agent, with a squash merge (`gh pr merge --squash`), once the required checks (`checks`, `Front end`, `End-to-end`) pass. No human review is required.
- **Environments:**
  - homelab guest: a Proxmox VM that upgrades itself within about 15 minutes of a green CI run on `main`, from 09:07 to 22:52 ([docs/self-upgrade.md](docs/self-upgrade.md)). It makes the catalogue's backup and runs the migration. The NAS disks under the dataset sleep from midnight to 09:00: test outside those hours.
    **A merge that changes anything in `deploy/` waits for a person** (§4 there). One that needs a new package, a new setting or a new RAW recipe and changes no file there adds a line to `deploy/by-hand.md`, so that the server stops and asks.
    Check: `readlink /opt/image-roll` on the guest names the commit, `GET /api/health` answers `"status": "ok"`, and `systemctl list-timers 'image-roll-*'` lists three timers.
