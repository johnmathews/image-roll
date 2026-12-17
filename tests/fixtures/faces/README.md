# Face photos

Two photos of a face for the opt-in test on the real face models (`tests/analysis/test_eyes.py`, marked `requires_models`). Each is a crop of a photo dedicated to the public domain under CC0 1.0, from Unsplash before it changed its licence in June 2017, as Wikimedia Commons hosts it. Each is under 200 KB and carries no metadata.

| File | What it shows | Source | Licence | How it was made |
| --- | --- | --- | --- | --- |
| `open.jpg` | One face, eyes open, 640 by 480 | "Monochrome woman face glitter" by Matheus Ferrero, 2017-05-21: [Commons](https://commons.wikimedia.org/wiki/File:Monochrome_woman_face_glitter_(Unsplash).jpg), from [Unsplash](https://unsplash.com/photos/PHp3cTNd1C0) | CC0 1.0 | Commons' 1280 px rendition, cropped to the head and shrunk to 640 px, JPEG quality 85 |
| `shut.jpg` | One face, eyes shut, head level, 800 by 600 | "Finding A Quiet Moment" by Allef Vinicius, 2017-02-21: [Commons](https://commons.wikimedia.org/wiki/File:Finding_A_Quiet_Moment_(Unsplash).jpg), from [Unsplash](https://unsplash.com/photos/Be-x93rjMAk) | CC0 1.0 | Commons' 3840 px rendition, cropped to the head and shrunk to 800 px, JPEG quality 75 |

With the pinned face models, `open.jpg` reads a blink score of about 0.04 and `shut.jpg` about 0.63, against the threshold of 0.5 (`docs/analysis.md` §4.2).
