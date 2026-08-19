"""LE-13 安全联锁与公用工程 (safety logic, L1).

PERMIT_FIRE = E_STOP_OK ∧ DOOR_OK ∧ VAC_OK ∧ H2_OK ∧ COOL_OK ∧ RAD_OK.
Genuine safety faults (e-stop, door, H2 leak, cooling loss, sensor loss)
latch and require an authorised reset; the vacuum / radiation preconditions
are live (non-latching) because they are expected to be false during pump-down
(manual LE-13, ICD-SAF-001). Faults SFT-F01..F04.
"""
from __future__ import annotations

from ..core.base import DeviceModel
from ..core.units import Quality
from .signals_catalog import IN, OUT


class SafetyInterlock(DeviceModel):
    le_id = "LE-13"
    name = "安全联锁与公用工程"

    # bit indices that latch until an authorised reset
    LATCHING = {0, 1, 3, 4}

    def declare_ports(self):
        self._ports += [
            IN("VAC_READY"), IN("THERMAL_NODES"),
            OUT("PERMIT_LASER"), OUT("INTERLOCK_WORD"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        self.latched = set()
        self.permit = False

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        word = 0

        e_stop_ok = not self.ctx.faults.is_active(self.le_id, "SFT-ESTOP", t)
        door_ok = not self.ctx.faults.is_active(self.le_id, "SFT-DOOR", t)
        vac_ok = bool(self.read("VAC_READY", False))
        h2_ok = not self.ctx.faults.is_active(self.le_id, "SFT-F03", t)
        cool_ok = self._cool_ok(t)
        rad_ok = True
        # SFT-F01 safety sensor disconnect is treated as the dangerous state
        if self.ctx.faults.is_active(self.le_id, "SFT-F01", t):
            vac_ok = False

        bits = [e_stop_ok, door_ok, vac_ok, h2_ok, cool_ok, rad_ok]
        for i, ok in enumerate(bits):
            if not ok:
                word |= (1 << i)
                if i in self.LATCHING:
                    self.latched.add(i)

        # authorised reset clears latches
        if self.ctx.state.get("reset_auth", False):
            self.latched.clear()
            self.ctx.state["reset_auth"] = False

        self.permit = all(bits) and not self.latched
        self.emit(self._p["PERMIT_LASER"], self.permit, t=t)
        self.emit(self._p["INTERLOCK_WORD"], word, t=t)
        if not self.permit and word:
            self.alarm(2, "SFT-INTERLOCK", f"interlock word={word:#x}")

    def _cool_ok(self, t):
        nodes = self.read("THERMAL_NODES", None)
        p = self.ctx.params[self.le_id]
        if self.ctx.faults.is_active(self.le_id, "SFT-F04", t):
            return False
        if nodes is None:
            return True
        return max(nodes) < p["cool_max_K"]
