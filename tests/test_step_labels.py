"""
test_step_labels.py — the loading bar says what is happening, in words.

The bar used to print `transform_00_ae (cached)`, which is a file name and tells the person
watching it nothing at all. Each step now carries a `STEP` phrase of its own, because the
step is the only thing that knows what it is doing; a step that forgets one falls back to
the first line of its own docstring, which therefore has to read as a description and not
as a filename. Either way a raw module name must never reach the screen.
"""

from __future__ import annotations

import importlib
import pathlib

import pytest

FOLDERS = {"pipeline/loaders": "pipeline.loaders", "pipeline/transforms": "pipeline.transforms"}


def _steps():
    for folder, base in FOLDERS.items():
        for path in sorted(pathlib.Path(folder).glob("*.py")):
            if path.stem.startswith("_"):
                continue
            yield path.stem, importlib.import_module(f"{base}.{path.stem}")


STEPS = [(stem, mod) for stem, mod in _steps()]
NAMES = [stem for stem, _ in STEPS]


def test_every_pipeline_step_says_what_it_is_doing():
    missing = [stem for stem, mod in STEPS if not getattr(mod, "STEP", "")]
    assert not missing, f"no STEP phrase: {missing}"


@pytest.mark.parametrize("stem,mod", STEPS, ids=NAMES)
def test_the_label_reads_as_words_not_as_a_file(stem, mod):
    step = str(mod.STEP)
    assert ".py" not in step and "_" not in step, f"{stem} shows {step!r}"
    assert step[0].isupper() and len(step) <= 46, f"{stem} shows {step!r}"


@pytest.mark.parametrize("stem,mod", STEPS, ids=NAMES)
def test_the_fallback_is_a_description_if_a_step_ever_forgets_its_label(stem, mod):
    """The fallback is what a new module gets before anyone adds STEP to it."""
    doc = str(getattr(mod, "__doc__", "") or "").strip().splitlines()
    assert doc, f"{stem} has no docstring to fall back on"
    first = doc[0].split(" — ", 1)[-1].rstrip(".").strip()
    assert ".py" not in first, f"{stem}'s docstring leads with its file name"
