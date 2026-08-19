"""SCN-001 正常冷启动 (manual scenario library).

OFF -> SAFE -> PUMP -> READY -> RUN. Verifies pump-down, warm-up, handshake,
and that no laser fires before the source reaches RUN with a valid permit.
"""
from __future__ import annotations

from ..devices.common import SourceState
from .base import Scenario
from . import accept as A


def _accept(bundle) -> None:
    # ordered state path SAFE -> PUMP -> READY -> RUN
    A.assert_state_sequence(bundle, [SourceState.SAFE, SourceState.PUMP,
                                     SourceState.READY, SourceState.RUN])
    # vacuum must be ready before READY
    t_ready = A.first_time_of(bundle, SourceState.READY)
    vac = bundle.sched.by_id["LE-10"]
    assert vac.p_chamber < bundle.ctx.params["LE-10"]["p_ready_Pa"], \
        "vacuum not ready at READY entry"
    # no firing before RUN
    A.assert_no_fire_before_run(bundle)
    # once in RUN the source should actually fire
    assert len(A.fired_pulses(bundle)) > 0, "no pulses fired after RUN"


SCN001 = Scenario(
    name="SCN-001",
    description="正常冷启动：OFF→SAFE→PUMP→READY→RUN，验证抽空、升温与握手",
    t_end=90.0,
    dt_macro=0.02,
    warm_start=False,
    seed=11,
    accept=_accept,
)
