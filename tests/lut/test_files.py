"""Writing the tools' own text files."""

from __future__ import annotations

import json
from pathlib import Path

from image_roll.lut.files import write_whole


def test_a_name_that_is_no_text_is_written_and_read_back(tmp_path: Path) -> None:
    """Linux allows such a name for a folder, and a preset is named after its folder."""
    name = "Zo\u00eb \udcff"
    path = tmp_path / "record.json"

    write_whole(path, [json.dumps({"preset": name}, ensure_ascii=False)])

    assert json.loads(path.read_text(encoding="utf-8")) == {"preset": name}
    assert "Zo\u00eb" in path.read_text(encoding="utf-8")
