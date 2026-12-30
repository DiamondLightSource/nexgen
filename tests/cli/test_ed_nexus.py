"""Startup and input regression tests for the ED_nexus entry point."""

import json
import subprocess
import sys
from pathlib import Path

import h5py
import numpy as np
import pytest
import yaml


def run_cli(*args, cwd):
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "from nexgen.command_line.ED_nexus import main; main()",
            *map(str, args),
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize("args", [(), ("singla",), ("singla-phil",)])
def test_help(args, tmp_path):
    result = run_cli(*args, "--help", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout


@pytest.mark.parametrize(
    "args",
    [
        ("singla-phil", "--config", "missing.json"),
        ("singla-phil", "master.h5", "--config", "missing.json"),
    ],
)
def test_required_positionals(args, tmp_path):
    result = run_cli(*args, cwd=tmp_path)
    assert result.returncode == 2
    assert "required" in result.stderr


@pytest.fixture
def singla_inputs(tmp_path):
    master = tmp_path / "sample_master.h5"
    with h5py.File(master, "w") as f:
        detector = f.create_group("/entry/instrument/detector")
        detector["count_time"] = 0.1
        detector["detectorSpecific/data_collection_date"] = "2023-12-06T10:30:42"
        detector["description"] = b"Dectris Singla"
        detector["pixel_mask_applied"] = False
        detector["detectorSpecific/flatfield"] = np.ones((1062, 1028))
        detector["detectorSpecific/software_version"] = b"0.0.0"
        detector["nimages"] = 1001

    datafiles = [tmp_path / f"sample_data_{index:06}.h5" for index in (1, 2)]
    for i, path in enumerate(datafiles):
        with h5py.File(path, "w") as f:
            # Use the VDS writer's existing block-size convention without
            # allocating a multi-gigabyte array.
            frames = 1000 if i == 0 else 1
            f.create_dataset(
                "/entry/data/data",
                shape=(frames, 1062, 1028),
                dtype=np.uint16,
                fillvalue=i + 1,
            )

    # A valid configuration based on the existing template.
    template = (
        Path(__file__).resolve().parents[2]
        / "templates"
        / "example_ed_singla_config.yaml"
    )
    config = yaml.safe_load(template.read_text())
    config["instrument"]["attenuator"] = {"transmission": None}
    config["instrument"]["source"]["facility"]["id"] = "TEST MICROSCOPE"
    config["instrument"]["source"]["beamline"] = "test"
    config["det"]["axes"][0]["start_pos"] = 400
    config["gonio"]["axes"][0].update({"start_pos": 0, "increment": 0.1})
    config.pop("coord_system")
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config))
    config_path.with_suffix(".yaml").write_text(yaml.safe_dump(config))
    return master, datafiles, config_path


@pytest.mark.parametrize(
    "use_glob, n_flag, suffix",
    [(False, "-n", ".json"), (True, "-n-imgs", ".yaml"), (True, "--n-imgs", ".json")],
)
def test_singla_config_writes_data(singla_inputs, use_glob, n_flag, suffix, tmp_path):
    master, datafiles, config = singla_inputs
    sources = ["sample_data_*.h5"] if use_glob else datafiles
    result = run_cli(
        "singla-phil",
        master,
        *sources,
        "--config",
        config.with_suffix(suffix),
        n_flag,
        1001,
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    with h5py.File(tmp_path / "sample.nxs", "r") as f:
        assert f["/entry/instrument/name"].asstr()[()] == "TEST MICROSCOPE test"
        assert f["/entry/data/data"].shape == (1001, 1062, 1028)
        assert list(f["/entry/data/data"][[0, 999, 1000], 0, 0]) == [1, 1, 2]


def test_missing_pattern_does_not_fall_back_to_other_files(singla_inputs, tmp_path):
    master, datafiles, config = singla_inputs
    result = run_cli(
        "singla-phil",
        master,
        datafiles[0],
        "missing_*.h5",
        "--config",
        config,
        cwd=tmp_path,
    )
    assert result.returncode != 0
    assert "No data files match" in result.stderr
    assert not (tmp_path / "sample.nxs").exists()


def test_plain_singla_writes_data(singla_inputs, tmp_path):
    master, _, _ = singla_inputs
    result = run_cli(
        "singla",
        master,
        400,
        "-e",
        0.1,
        "-wl",
        0.02,
        "-bc",
        1,
        1,
        "--axis-inc",
        0.1,
        "-n",
        1001,
        "--start-time",
        "2023-12-06T10:30:42",
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    with h5py.File(tmp_path / "sample.nxs", "r") as f:
        assert f["/entry/data/data"].shape == (1001, 1062, 1028)
        assert list(f["/entry/data/data"][[0, 999, 1000], 0, 0]) == [1, 1, 2]
