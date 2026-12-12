"""Analysis: previews, grouping, signals and scoring for a roll.

Analysis looks at each shot through one image, groups the shots, scores them
and stores a suggested pick and suggested skips (stored as ``reject``). It never sets a decision and
never writes to the inbox. ``docs/analysis.md`` describes it.
"""
