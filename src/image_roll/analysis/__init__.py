"""Analysis: previews, grouping, signals and scoring for a roll.

Analysis looks at each shot through one image, groups the shots, scores them
and stores a suggested pick and suggested skips (stored as ``reject``). It never sets a decision and
never writes to the inbox. ``models`` pins the model files the model signals run and is the
one way to open them (ADR-0026), and ``model_passes`` runs the model signals one model at a
time. ``docs/analysis.md`` describes it all.
"""
