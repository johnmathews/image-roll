# Development

**Status:** active. **Last updated:** 2026-12-29. **Last verified:** 2026-12-18 ([CI workflow](../.github/workflows/ci.yml) runs the same commands; the settings table read against `src/`). **Supersedes:** none. **Covers:** `pyproject.toml`, `.github/`, `scripts/check_tool_versions.py`, `scripts/check_docs.py`, `scripts/measure_models.py`, `scripts/convert_candidates.py`.

> Purpose
>
> How to set up image-roll on a development machine, run its checks and add to it.

## 1. Set up

1. Install [uv](https://docs.astral.sh/uv/) and exiftool 12.88 or later (`brew install exiftool`, or `apt install libimage-exiftool-perl` where the package is new enough: Ubuntu 24.04 and Debian 12 ship older ones. exiftool is a Perl script, so a release unpacked from [exiftool.org](https://exiftool.org) and named in `IMAGE_ROLL_EXIFTOOL` works too).
2. Run `uv sync`. uv installs Python 3.13 if it is missing.
   - ONNX Runtime comes with `uv sync`: analysis runs its models on it ([ADR-0026](adr/0026-models-run-on-onnx-runtime-from-pinned-files.md)).
   - `uv sync --group measure` adds MediaPipe for `scripts/measure_models.py`, the harness that times candidate models and makes a report of what each flags on a closed roll. Run `python scripts/measure_models.py --help` for its commands. CI does not install the group.
   - `uv run scripts/convert_candidates.py` converts candidate models that have no ready ONNX file (the aesthetic models, YOLO11) and checks each against its PyTorch original. Its dependencies, PyTorch among them, are declared in the script's own header, so uv builds a throwaway environment and the project's lock never holds them. It writes the files and a `manifest.json` that `measure_models.py` reads.
3. Point image-roll at a scratch dataset. Never use the real one for development.
4. Fetch the model files once, into one folder outside the dataset, so every scratch and demo dataset shares them. They are about 860 MB, from GitHub and Hugging Face. Without them `GET /api/health` lists all eight in `models_not_ready`. The tests need none: they build their own small model and serve it on 127.0.0.1.

```bash
export IMAGE_ROLL_PHOTOS_ROOT="$PWD/.local/photos"
export IMAGE_ROLL_MODELS_DIR="$HOME/.cache/image-roll/models"
uv run image-roll paths
uv run image-roll models fetch       # one line per file: fetched, or present when already right
uv run image-roll models check       # present, missing or wrong for each; exits 1 unless all present
```

## 2. Checks

Run all of these before a commit.

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest -n auto --cov --cov-report= && uv run coverage report
python3 scripts/check_adr_digest.py .
python3 scripts/check_docs.py .
python3 scripts/check_design_system.py brand/design-system --complete
```

`pytest -n auto` runs the tests on one worker per core (pytest-xdist), and `--cov` combines the workers' coverage into one `.coverage` file (pytest-cov). `uv run coverage run -m pytest && uv run coverage report` gives the same report on one core, in about twice the time. `coverage run -m pytest -n auto` does not: it measures no worker.

Two things hold for every test:

1. **What nobody closed is a failure.** A `ResourceWarning` is an error (`filterwarnings` in `pyproject.toml`). Python finds a file or a connection that was left open some time later, so the test that fails can be another one than the test that left it.
2. **What is slow to make is made once for all workers** with `made_once` in `tests/shared.py`, as the finished preset check is. Its files are for reading only.

The front end has its own checks ([frontend.md](frontend.md) §2).

CI runs them in these jobs:

| Workflow | Job | Runs |
| --- | --- | --- |
| `ci.yml` | `static` | ruff, mypy, the design-system gate, the ADR digest check (each with its self-test first) and the docs gate ([§8](#8-keep-the-docs-true)) |
| `ci.yml` | `tests-shard` | a third of the Python tests on every core, three times over (`uv run pytest -n auto --shard 1/3`) |
| `ci.yml` | `checks` | passes only when `static` and every test shard passed, and the shards' coverage together reaches the floor |
| `ci.yml` | `frontend` | the tokens and raw-colour checks, ESLint, Prettier, `vue-tsc`, Vitest and the build |
| `ci.yml` | `e2e-shard` | a third of the Playwright suite against `image-roll serve` with a demo roll, three times over, in Playwright's container image ([frontend.md](frontend.md) §8) |
| `ci.yml` | `e2e` | passes only when every shard passed. It is the check named `End-to-end` |
| `image.yml` | `build` | on a pull request that changes what the image is built from: builds the container image and asks its health endpoint, then builds the install files and installs them |
| `image.yml` | `publish` | when every job of `ci.yml` has passed on `main`: does the same for that commit, and only then pushes both to `ghcr.io/johnmathews/image-roll`. The server installs what it finds there ([self-upgrade.md](self-upgrade.md)) |

1. Coverage must stay at or above the floor in `pyproject.toml` (`fail_under`). `pytest --cov` and `coverage report` both fail under it. One shard alone can be under it, so a shard runs with `--cov-fail-under=0` and hands its coverage to `checks`.
2. Tests marked `requires_exiftool` skip when exiftool is absent. Set `IMAGE_ROLL_REQUIRE_TOOLS=1` to make them fail instead, as CI does. The two tests marked `requires_darktable` skip when darktable is absent, whatever that variable says: CI does not install it. To run them, set `IMAGE_ROLL_DARKTABLE_CLI` to the `darktable-cli` of darktable 5.8.0 ([runbook.md](runbook.md) §3.2).
3. A merge to `main` needs the checks named `checks`, `Front end` and `End-to-end`. A check's name is its job's `name`, so those three names stay as they are. `ci.yml` takes no `paths` filter: a filtered workflow does not start on a pull request that misses the filter, its checks never report, and the merge waits for ever. `image.yml` has one because `Build` is not required.
4. `--shard 2/3` takes every third test in the order pytest collects them, from the second on (`tests/sharding.py`). To add a shard, extend `matrix.shard` of `tests-shard`: the total follows by itself.
5. Tests run in parallel, in any order. A test keeps its files under `tmp_path`, binds port 0 when it needs a port, and shares nothing with another test. pytest deletes the files of a test that passed at once, and keeps those of a failed one until the next run.
6. A test never sets a limit on the clock's time, which a busy machine stretches. It compares processor time, as `test_the_card_is_the_same_for_the_same_seed_and_small` does, or how the time grows with the input, as the markdown parser's test in `search.spec.ts` does.

## 3. Settings

| Variable | Meaning | Default |
| --- | --- | --- |
| `IMAGE_ROLL_PHOTOS_ROOT` | the dataset root | required |
| `IMAGE_ROLL_CATALOGUE_DB` | path of the catalogue database | `<root>/10_cull/catalogue.db` |
| `IMAGE_ROLL_MODELS_DIR` | the folder of the model files analysis runs, which `image-roll models fetch` fills ([analysis.md](analysis.md) §11) | `models/` beside the catalogue |
| `IMAGE_ROLL_ANALYSIS_THREADS` | the intra-op threads of each model session analysis opens, a whole number of 1 or more. Analysis runs one model at a time ([analysis.md](analysis.md) §4.1) | `2` |
| `IMAGE_ROLL_EXIFTOOL` | exiftool binary | `exiftool` |
| `IMAGE_ROLL_IMMICH_GO` | immich-go binary | `immich-go` |
| `IMAGE_ROLL_DARKTABLE_CLI` | the `darktable-cli` of darktable 5.8.0, for `image-roll render`. Any other version is refused ([render.md](render.md)) | `darktable-cli` |
| `IMAGE_ROLL_IMMICH_SERVER` | Immich server URL | none |
| `IMAGE_ROLL_IMMICH_API_KEY` | Immich API key | none |
| `IMAGE_ROLL_QUIET_HOURS` | when nothing is made or sent of the finished photos and no kept photo is prepared, so that the dataset's disks can sleep: `HH:MM-HH:MM`, the end not included, or `none`. The systemd timers have their own times | `00:00-09:00` |
| `IMAGE_ROLL_TIME_ZONE` | the zone of those hours, an IANA name. The clock changes twice a year are counted in | `Europe/Amsterdam` |
| `IMAGE_ROLL_PREPARE_AHEAD` | whether the server prepares the RAW files of edited and kept photos before anyone opens them in Edit ([render.md](render.md) §10.6). `0` turns it off | on |
| `IMAGE_ROLL_NTFY_URL` | ntfy topic URL. Ingest posts a summary there, and the daily sweep posts one when it deleted files or something failed | none |
| `IMAGE_ROLL_LOGIN_USER` | the login's user name ([api.md](api.md) §1.2) | none |
| `IMAGE_ROLL_LOGIN_PASSWORD_HASH` | the login's first password hash, from `image-roll hash-password`. Once the password is changed on Profile, the catalogue's hash replaces it ([ADR-0016](adr/0016-the-password-lives-in-the-catalogue-once-changed.md); `image-roll reset-password`) | none |
| `IMAGE_ROLL_SESSION_SECRET` | the secret that signs sessions, 32 characters or more | none |
| `IMAGE_ROLL_DOCS_SERVER` | the documentation server's address, for `/` search's passages and Ask ([api.md](api.md) §4.15, §4.16). All three docs settings or none | none |
| `IMAGE_ROLL_DOCS_TOKEN` | the token that documentation server takes for image-roll's passage search | none |
| `IMAGE_ROLL_DOCS_LINK_BASE` | where a passage's link opens, the documentation web app's public address | none |
| `IMAGE_ROLL_DEBUG` | `1` serves `/api/docs` and the schema on a server with a login | off |
| `IMAGE_ROLL_ALLOWED_HOSTS` | host names the review app answers to, comma-separated, without ports. `*` turns the check off ([api.md](api.md) §1.1) | `localhost,127.0.0.1,::1` |
| `IMAGE_ROLL_LOCAL_PORT_ONLY` | `1` says the server's port is published on this machine only, so `serve` with no login may listen on an address that is not loopback, such as a container's `0.0.0.0`. Any other value is refused ([api.md](api.md) §1.2 item 9) | unset |

## 4. Add a command

1. Write `register(subparsers)` in the package's own `cli.py`. Give the parser a handler with `parser.set_defaults(handler=run)`.
2. The handler takes `(args, settings)` and returns the exit code.
3. Raise `ImageRollError(message, hint=...)` for a failure a person can act on. The message says what failed and why, and the hint says what to do.
4. Add the module to `COMMAND_MODULES` in `src/image_roll/cli.py`.

## 5. Record a decision

1. Add `docs/adr/NNNN-short-title.md` with the next number. One decision per ADR, under 400 words.
2. Add the number to an accounting line in [adr/in-force.md](adr/in-force.md) and write or update the rule's bullet, in the same change.
3. Update the decision table in the [README](../README.md) when the decision changes one of its rows.

## 6. Run the app locally

The review app is a front end in `frontend/` served by `image-roll serve`. [frontend.md](frontend.md) has the whole account. The short form, on a demo roll of generated pictures:

```bash
cd frontend
npm ci
npm run demo
```

`npm run demo` builds the app, loads the demo roll into a temporary dataset, starts the API on a free port and prints the address. The front end's own checks are in [frontend.md](frontend.md) §2.

## 7. Keep versions current

The rule is [ADR-0012](adr/0012-follow-the-latest-stable.md)'s: image-roll runs the latest stable release of Immich, immich-go and every library, and moves up after a major release. A release candidate, beta or other pre-release never counts.

1. **Dependabot** ([dependabot.yml](../.github/dependabot.yml)) checks the `uv`, `npm` (`frontend/`), `github-actions` and `docker` ecosystems every week. It opens one grouped pull request per ecosystem, at most two open at a time per ecosystem.
2. **The weekly tool check** ([tool-versions.yml](../.github/workflows/tool-versions.yml)) covers what Dependabot cannot read: the immich-go version and its checksums, the exiftool tag and commit, and the Playwright image tag. It runs `python3 scripts/check_tool_versions.py`, which compares each pin with the latest stable release and prints one line per pin. When any pin is behind, the workflow opens one issue titled `Pinned tools are behind their latest stable release`, or rewrites that issue's body if it is still open. When every pin is current again, the workflow closes that issue with a comment that links the run. Run the script by hand for the same answer. `--selftest` proves the comparison offline.
3. **Where each pin lives.** immich-go, the uv image, the Node image and exiftool are in the `Dockerfile`. exiftool is also in `ci.yml` (`EXIFTOOL_TAG` and `EXIFTOOL_SHA`). Node is also in `frontend/.node-version`. A bump of exiftool changes the tag and the commit SHA together, in both files, and the build checks the SHA against the tag (`git ls-remote https://github.com/exiftool/exiftool refs/tags/<tag>`).
4. **darktable does not follow the latest.** Its version is in `src/image_roll/render/recipe.py` and moves only with a refit of every preset's LUT ([ADR-0032](adr/0032-darktable-renders-raw-files.md)), so the weekly check leaves it out.
5. **Playwright moves with its image.** The `e2e-shard` job runs in `mcr.microsoft.com/playwright:v<version>-noble@sha256:...`, and `<version>` must equal `@playwright/test` in `frontend/package-lock.json`. Dependabot bumps the package and not the image, so its pull request fails the job's first step until the image tag and digest change in the same commit. Take the digest from `docker buildx imagetools inspect mcr.microsoft.com/playwright:v<version>-noble`.

## 8. Keep the docs true

`python3 scripts/check_docs.py .` is the docs gate. CI runs it in the `static` job, and its tests are in `tests/scripts/test_check_docs.py`. It reads `README.md`, `CLAUDE.md`, every Markdown file under `docs/` and the journal, and fails when:

1. A relative link points to a file or directory that does not exist. A link to a file outside the repository, or to a file that is not Markdown, only has to exist. Links inside code (fenced blocks and inline `code`) are not read, and a link with a scheme (`https:`, `mailto:`) is not fetched.
2. A `#anchor` matches no heading in the Markdown file it points into. Anchors follow GitHub: the heading's text in lower case, punctuation dropped except `-` and `_`, each space a hyphen, and `-1`, `-2` on a repeated heading. `## 3. Where the facts live` is `#3-where-the-facts-live`.
3. A living doc has no status stamp. The living docs are the files directly in `docs/`. ADRs, `docs/archive/` and the journal record a point in time and carry none. `README.md` and `CLAUDE.md` carry none either: the README records the design and its decisions as of the build, and `CLAUDE.md` is the agents' instructions.
4. A stamp's `**Last updated:**` or `**Last verified:**` is not a date in the form `YYYY-MM-DD`, or is later than today. `not yet` is not accepted.
5. A stamp is longer than 700 characters. The stamp is the paragraph that starts at `**Status:**`, up to the first blank line, so wrapping it over lines does not help. The budget was the largest stamp when the gate landed, rounded up. It goes down, never up: a stamp over it moves its narrative into the doc's body or the journal and links it.

The stamp's form, on the first line under the title:

```markdown
**Status:** active. **Last updated:** YYYY-MM-DD. **Last verified:** YYYY-MM-DD ([evidence](link)). **Supersedes:** none. **Covers:** `src/image_roll/<package>/`.
```

Bump **Last updated** when the prose changes. Change **Last verified** only after checking the doc's claims against the code or a real run, and link that evidence. **Covers** names the paths the doc describes. The gate does not yet compare it with git history.
