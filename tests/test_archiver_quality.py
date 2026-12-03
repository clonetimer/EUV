"""HDF5 archiver tests for native slow-signal quality metadata."""

from types import SimpleNamespace

import h5py

from euv_sim.core.archiver import Archiver
from euv_sim.core.signals import Bus, Direction, Port
from euv_sim.core.units import Quality, Sample


def test_archiver_persists_slow_signal_quality_and_usability(tmp_path):
    path = tmp_path / "quality.h5"
    bus = Bus()
    bus.register_producer("LE-10", Port("PRESSURE_ZONES", Direction.OUT, unit="Pa"))
    bus.write("PRESSURE_ZONES", Sample(9.5, unit="Pa", time_ns=1_000_000_000,
                                      quality=Quality.DEGRADED), le_id="LE-10")
    archiver = Archiver(str(path), run_metadata={"scenario": "SCN-002"})
    archiver.track_signal("PRESSURE_ZONES")
    archiver.record_slow(1.0, bus)
    archiver.finalize([], SimpleNamespace(log=[], state={}))

    with h5py.File(path, "r") as archive:
        assert archive["devices/slow/PRESSURE_ZONES"][0] == 9.5
        assert archive["devices/slow_quality/PRESSURE_ZONES"][0] == int(Quality.DEGRADED)
        assert bool(archive["devices/slow_usable/PRESSURE_ZONES"][0]) is True

def test_archiver_rejects_misaligned_slow_quality_arrays(tmp_path):
    archiver = Archiver(str(tmp_path / "misaligned.h5"))
    archiver.track_signal("PRESSURE_ZONES")
    archiver.slow_t.append(1.0)
    archiver.slow_series["PRESSURE_ZONES"].append(10.0)
    with __import__("pytest").raises(ValueError, match="length mismatch"):
        archiver.finalize([], SimpleNamespace(log=[], state={}))
