# Video frames come from PyAV

**Status:** accepted (2026-12-16).

This is a point-in-time decision record. It is not kept in step with the code.

## 1. Context

The contact sheet showed every video as "No preview": nothing on the server could read a frame from a video, and neither the guest nor the container image has FFmpeg (#8). The design system's VideoTile draws a poster with a play disc and a "MOV 4K" tag. README decision 12 still holds: a video is never scored, ranked or suggested.

The options were the `ffmpeg` binary from the system's packages, or PyAV, the Python binding whose wheels bundle their own FFmpeg libraries. John chose the PyAV wheel (2026-12-16).

## 2. Decision

1. Analysis reads one frame of each video shot through PyAV (`av` on PyPI): the first frame at or after 1 second, or the first frame of a shorter clip. The stream's display rotation is applied, so a phone's portrait clip stands upright.
2. The frame is cached as the shot's two proxies, keyed by the video file's checksum, exactly like a photo's.
3. The video's analysis row holds the poster's source file, or the reason no frame could be read. It has no readings, no score, no rank and no suggestion.
4. A video PyAV cannot read keeps "No preview". The reason is stored and logged, and the rest of the roll is analysed.
5. A video's resolution comes from exiftool at ingest, as every other dimension does (ADR-0005).

## 3. Consequences

1. One more wheel, no new system package. PyAV 19.1 ships abi3 wheels for Linux x86_64 and arm64 (manylinux 2.28) and macOS arm64, so the Dockerfile and the guest need no change.
2. The bundled FFmpeg moves with PyAV's releases, under ADR-0012.
3. An HDR clip's poster is not tone-mapped and can look flat.
4. Removing PyAV brings back "No preview" for videos. Cached posters are ignored files under the preview cache.
