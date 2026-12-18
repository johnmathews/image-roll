# Face photos

Two photos of a face for the opt-in tests on the real models, marked `requires_models`: the face models in `tests/analysis/test_eyes.py`, U²-Net on `open.jpg` in `tests/analysis/test_subject.py`, CLIP on `open.jpg` in `tests/analysis/test_look_alikes.py`, D-FINE-S on `open.jpg` in `tests/analysis/test_detection.py`, and MiDaS on `open.jpg` in `tests/analysis/test_depth.py`. The tests run only when `IMAGE_ROLL_MODELS_DIR` holds every file the default model passes need (`tests/conftest.py`). Each is a crop of a photo dedicated to the public domain under CC0 1.0, from Unsplash before it changed its licence in June 2017, as Wikimedia Commons hosts it. Each is under 200 KB and carries no metadata.

| File | What it shows | Source | Licence | How it was made |
| --- | --- | --- | --- | --- |
| `open.jpg` | One face, eyes open, 640 by 480 | "Monochrome woman face glitter" by Matheus Ferrero, 2017-05-21: [Commons](https://commons.wikimedia.org/wiki/File:Monochrome_woman_face_glitter_(Unsplash).jpg), from [Unsplash](https://unsplash.com/photos/PHp3cTNd1C0) | CC0 1.0 | Commons' 1280 px rendition, cropped to the head and shrunk to 640 px, JPEG quality 85 |
| `shut.jpg` | One face, eyes shut, head level, 800 by 600 | "Finding A Quiet Moment" by Allef Vinicius, 2017-02-21: [Commons](https://commons.wikimedia.org/wiki/File:Finding_A_Quiet_Moment_(Unsplash).jpg), from [Unsplash](https://unsplash.com/photos/Be-x93rjMAk) | CC0 1.0 | Commons' 3840 px rendition, cropped to the head and shrunk to 800 px, JPEG quality 75 |

With the pinned face models, `open.jpg` reads a blink score of about 0.04 and `shut.jpg` about 0.63, against the threshold of 0.5 (`docs/analysis.md` §4.2).

With the pinned U²-Net, `open.jpg`'s subject covers about 31% of the frame with a Laplacian variance of about 417, and a copy blurred with a radius of 3 or 4 px about 3, under the blur floor (`docs/analysis.md` §4.3).

With the pinned CLIP, `open.jpg` and its mirror image have a cosine similarity of about 0.97, over the look-alike threshold of 0.951, though their difference hashes are 12 bits apart. Against a drawn scene of the tests it is about 0.59, and against `shut.jpg` about 0.63 (`docs/analysis.md` §3.1).

With the pinned MiDaS, `open.jpg` splits into bands of about a third each with a separation of about 0.88, and the face lies in the foreground band (`docs/analysis.md` §4.7).
