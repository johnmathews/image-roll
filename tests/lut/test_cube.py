"""Reading and writing ``.cube`` files."""

from __future__ import annotations

import tracemalloc
from pathlib import Path

import numpy as np
import pytest

from image_roll.lut.cube import Lut, read_cube, write_cube
from image_roll.lut.errors import CubeError
from tests.lut.colours import lut_of, reference

#: A 2-step table whose lines show the order: red moves fastest, then green, then blue.
LINES = [
    "0 0 0", "1 0 0", "0 1 0", "1 1 0", "0 0 1", "1 0 1", "0 1 1", "1 1 1",
]  # fmt: skip


def cube(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "some.cube"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_the_identity_holds_each_nodes_own_colour() -> None:
    table = Lut.identity(3).table

    assert table[0, 0, 2].tolist() == [1.0, 0.0, 0.0]
    assert table[0, 1, 0].tolist() == [0.0, 0.5, 0.0]
    assert table[2, 0, 0].tolist() == [0.0, 0.0, 1.0]


def test_a_cube_file_is_read_with_red_moving_fastest(tmp_path: Path) -> None:
    path = cube(tmp_path, "# made by hand", 'TITLE "Warm evening"', "", "LUT_3D_SIZE 2", *LINES)

    lut = read_cube(path)

    assert lut.title == "Warm evening"
    np.testing.assert_array_equal(lut.table, Lut.identity(2).table)


def test_the_optional_header_lines_and_windows_line_ends_are_read(tmp_path: Path) -> None:
    path = tmp_path / "windows.cube"
    header = ["LUT_3D_SIZE 2", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    path.write_bytes(b"\xef\xbb\xbf" + "\r\n".join([*header, *LINES, ""]).encode())

    np.testing.assert_array_equal(read_cube(path).table, Lut.identity(2).table)


def test_a_written_lut_reads_back_the_same(tmp_path: Path) -> None:
    lut = Lut(lut_of(9).table, title='A "quoted"\nname')

    write_cube(tmp_path / "look.cube", lut)
    again = read_cube(tmp_path / "look.cube")

    np.testing.assert_allclose(again.table, lut.table, atol=1e-7)
    assert again.title == "A 'quoted' name"


def test_another_program_reads_the_written_file_alike(tmp_path: Path) -> None:
    lut = lut_of(9)
    write_cube(tmp_path / "look.cube", lut)

    theirs = reference.io.read_LUT_IridasCube(str(tmp_path / "look.cube"))

    np.testing.assert_allclose(np.transpose(theirs.table, (2, 1, 0, 3)), lut.table, atol=1e-7)


def test_output_values_outside_0_to_1_are_kept_in_the_table(tmp_path: Path) -> None:
    path = cube(tmp_path, "LUT_3D_SIZE 2", "-0.25 0 1.5", *LINES[1:])

    assert read_cube(path).table[0, 0, 0].tolist() == [-0.25, 0.0, 1.5]


@pytest.mark.parametrize(
    ("lines", "problem"),
    [
        ([], "names no size"),
        (LINES, "before its size"),
        (["LUT_3D_SIZE two", *LINES], "size is 'two'"),
        (["LUT_3D_SIZE 1", "0 0 0"], "size is '1'"),
        (["LUT_3D_SIZE 100000", *LINES], "size is '100000'"),
        (["LUT_3D_SIZE 2", "LUT_3D_SIZE 2", *LINES], "gives its size twice"),
        (["LUT_1D_SIZE 2", "0 0 0", "1 1 1"], "one-dimensional"),
        (["LUT_3D_SIZE 2", *LINES[:-1]], "holds 7 colours, and a size of 2 needs 8"),
        (["LUT_3D_SIZE 2", *LINES, "0 0 0"], "more than the 8 colours"),
        (["LUT_3D_SIZE 2", "0 0", *LINES[1:]], "line 2"),
        (["LUT_3D_SIZE 2", "0 zero 0", *LINES[1:]], "line 2"),
        (["LUT_3D_SIZE 2", "0 nan 0", *LINES[1:]], "line 2"),
        (["LUT_3D_SIZE 2", "0 1e99 0", *LINES[1:]], "line 2"),
        (["LUT_3D_SIZE 2", "DOMAIN_MAX 4 4 4", *LINES], "range other than 0 to 1"),
        (["LUT_3D_SIZE 2", "LUT_3D_INPUT_RANGE 0 2", *LINES], "range other than 0 to 1"),
        (["LUT_3D_SIZE 2", "SOMETHING_ELSE 3", *LINES], "SOMETHING_ELSE"),
    ],
)
def test_a_malformed_file_is_refused_with_what_is_wrong(
    tmp_path: Path, lines: list[str], problem: str
) -> None:
    path = cube(tmp_path, *lines)

    with pytest.raises(CubeError) as refusal:
        read_cube(path)

    assert problem in refusal.value.message
    assert "some.cube" in refusal.value.message
    assert refusal.value.hint


def test_a_file_that_is_no_text_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "picture.cube"
    path.write_bytes(bytes(range(256)) * 40)

    with pytest.raises(CubeError, match=r"picture\.cube is not a \.cube file"):
        read_cube(path)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(CubeError, match="cannot be read"):
        read_cube(tmp_path / "none.cube")


@pytest.mark.parametrize("missing", [1, 9, 10, 12])
def test_a_file_cut_short_is_refused(tmp_path: Path, missing: int) -> None:
    path = tmp_path / "look.cube"
    write_cube(path, lut_of(9))
    path.write_bytes(path.read_bytes()[:-missing])

    with pytest.raises(CubeError, match="cut short"):
        read_cube(path)


def test_a_write_that_fails_leaves_the_old_file_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "look.cube"
    write_cube(path, lut_of(4))
    before = path.read_bytes()

    def disk_full(descriptor: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("os.fsync", disk_full)
    with pytest.raises(CubeError, match="No space left"):
        write_cube(path, lut_of(9))

    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_reading_takes_little_more_memory_than_the_table(tmp_path: Path) -> None:
    path = tmp_path / "big.cube"
    write_cube(path, Lut.identity(64))

    tracemalloc.start()
    try:
        table = read_cube(path).table
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert peak < 3 * table.nbytes


def test_a_line_without_an_end_is_not_read_whole(tmp_path: Path) -> None:
    path = tmp_path / "big.cube"
    path.write_bytes(b"0" * 50_000_000)

    tracemalloc.start()
    try:
        with pytest.raises(CubeError, match="line 1 is too long"):
            read_cube(path)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert peak < 1_000_000


def test_a_table_of_the_wrong_shape_is_no_lut() -> None:
    with pytest.raises(ValueError, match="shape"):
        Lut(np.zeros((4, 4, 3, 3), dtype=np.float32))
