"""Two probes sampled at three consecutive minutes."""

from dataclasses import dataclass

import numpy as np
from hug_numpy import install

import hug


@dataclass(frozen=True)
class Readings:
    station: np.str_
    celsius: np.ndarray
    mean: np.float64
    calibrated: np.bool_
    _serial: str


def measurements() -> Readings:
    """Read temperatures from the greenhouse."""
    samples = np.array([[19.5, 20, 20.5], [21, 21.5, 22]])
    return Readings(np.str_("north"), samples, samples.mean(), np.bool_(True), "GH-17")


if __name__ == "__main__":
    app = hug.Group()
    install(app)
    app.cli("show", result="print")(measurements)
    app.cli("export", output="json")(measurements)
    app.main()
