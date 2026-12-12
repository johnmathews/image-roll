# image-roll: the review app (API and front end) with the command line tools the pipeline needs.
#
#   docker build -t image-roll .
#   docker run --rm -p 127.0.0.1:8420:8420 -v /path/to/photos:/photos image-roll
#
# The API has no login. Publish the port on localhost or put a proxy with a login in front of it.
# docs/api.md §8 describes the image.

# Base images are pinned by digest. Each tag is kept beside it for the next update.
ARG PYTHON_IMAGE=python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.0@sha256:cdc6093146eb3ff6a40107b38f008b789e050e77ad87865e381d9917da55a168
# The front end is built with the Node version frontend/.node-version names.
ARG NODE_IMAGE=node:22.22.0-trixie-slim@sha256:465a8c8f0f4103861bcbcf3e512608394b7155eccb1955425f4ea3f672ddc53e

# immich-go v0.32.0 (ADR-0006), the release binary for the image's architecture. Each SHA-256 is
# the one in the release's own checksums.txt:
# https://github.com/simulot/immich-go/releases/download/v0.32.0/checksums.txt
# ADD refuses a download whose checksum differs, so a changed file fails the build.
ARG IMMICH_GO_VERSION=v0.32.0

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS immich-go-amd64
ARG IMMICH_GO_VERSION
ADD --checksum=sha256:6e2ad86bafdadb9466d6515de7cb882726c0aea1a21d51164dff361d7d480a97 \
    https://github.com/simulot/immich-go/releases/download/${IMMICH_GO_VERSION}/immich-go_Linux_x86_64.tar.gz \
    /tmp/immich-go.tar.gz

FROM ${PYTHON_IMAGE} AS immich-go-arm64
ARG IMMICH_GO_VERSION
ADD --checksum=sha256:2c35d9284baae407ef9540bdac5f488971b0bdc7be758a4d7c05ab270af09fdb \
    https://github.com/simulot/immich-go/releases/download/${IMMICH_GO_VERSION}/immich-go_Linux_arm64.tar.gz \
    /tmp/immich-go.tar.gz

# An architecture with no stage above stops the build here.
FROM immich-go-${TARGETARCH} AS immich-go
ARG IMMICH_GO_VERSION
RUN tar -xzf /tmp/immich-go.tar.gz -C /usr/local/bin immich-go \
    && chmod 0755 /usr/local/bin/immich-go \
    && immich-go version | tee /dev/stderr | grep -F "${IMMICH_GO_VERSION#v}"

# The review front end (ADR-0007, docs/frontend.md): a static build, no Node in the final image.
# It always runs on the build machine's own architecture, because its output is the same files
# for every target. Vite writes to ../src/image_roll/web/static, the folder create_app serves.
FROM --platform=${BUILDPLATFORM} ${NODE_IMAGE} AS web
WORKDIR /app/frontend
# Dependencies first, exactly as package-lock.json names them, so a change to the code reuses
# this layer.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# The type check, the linter and the tests run in CI. The image only needs the files.
RUN npm run build-only

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1
WORKDIR /app
# Dependencies first, exactly as uv.lock names them, so a change to the code reuses this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src/ ./src/
# The built front end goes into the package before it is installed, so the files land where
# create_app looks for them (pyproject.toml lists the folder as a build artifact).
COPY --from=web /app/src/image_roll/web/static/ ./src/image_roll/web/static/
RUN uv sync --locked --no-dev --no-editable \
    && test -f /opt/venv/lib/python3.13/site-packages/image_roll/web/static/index.html

FROM ${PYTHON_IMAGE} AS runtime
# exiftool reads file metadata at ingest. The code needs 12.88 or later (ADR-0005), and an
# older package fails the build here.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libimage-exiftool-perl \
    && rm -rf /var/lib/apt/lists/* \
    && echo "exiftool $(exiftool -ver)" \
    && dpkg --compare-versions "$(exiftool -ver)" ge 12.88
COPY --from=immich-go /usr/local/bin/immich-go /usr/local/bin/immich-go
COPY --from=build /opt/venv /opt/venv

RUN groupadd --gid 10001 image-roll \
    && useradd --uid 10001 --gid image-roll --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin image-roll \
    && install -d -o image-roll -g image-roll /photos

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    IMAGE_ROLL_PHOTOS_ROOT=/photos
USER image-roll
# The photos dataset. Mount the real one here. User 10001 must be able to write to it.
VOLUME ["/photos"]
EXPOSE 8420
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8420/api/health', timeout=4).status != 200)"]
# Inside a container the server listens on every address. The port published on the host is
# what limits who can reach it.
CMD ["image-roll", "serve", "--host", "0.0.0.0", "--port", "8420"]
