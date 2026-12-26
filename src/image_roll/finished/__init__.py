"""The finished photos: a kept shot with an edit gets one more photo in Immich (ADR-0048).

:mod:`~image_roll.finished.freeze` writes down what each is made from when its roll is approved,
:mod:`~image_roll.finished.make` makes them on the server, and :mod:`~image_roll.finished.send`
sends them to Immich, on top of the stack with their originals. ``docs/promote-upload.md`` §17.
"""
