"""The progress of a running ingest, analysis or render, for the review app to show.

Each run writes one JSON file beside the catalogue (``Settings.progress_dir``):
:mod:`.writer` writes it, :mod:`.reader` reads it for ``GET /api/progress``,
and :mod:`.record` holds the record and the ETA. Progress is no stage change:
it has no catalogue table and is thrown away. ``docs/ingest.md`` §9.
"""
