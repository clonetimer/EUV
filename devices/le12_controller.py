"""LE-12 时序、剂量与健康管理控制器 (control software, L1).

Runs the source operating state machine (manual 5.1), turns each droplet
measurement into prepulse / mainpulse trigger times, gates firing on the
safety permit, and closes the pulse-to-pulse dose loop on the measured IF
energy by adjusting the main-pulse energy setpoint (manual LE-12).
"""
from __future__ import annotations

from ..core.base import DeviceModel
from ..core.scheduler import EvKind
from ..core.units import Quality
from .common import SourceState
from .signals_catalog import IN, OUT


class Controller(DeviceModel):
    le_id = "LE-12"
    name = "时序剂量与健康管理控制器"

    def declare_ports(self):
        self._ports += [
            IN("VAC_READY"), IN("PERMIT_LASER"), IN("MEAS_E_INBAND"),
            IN("MEAS_DROP_QUALITY"), IN("SOURCE_READY"),
            OUT("SOURCE_STATE"), OUT("SOURCE_HEALTH"), OUT("E_IF_SETPOINT"),
            OUT("MP_ENERGY_SP"), OUT("PP_ENERGY_SP"), OUT("DG_CMD_ENABLE"),
            OUT("DG_P_FEED_SP"), OUT("DG_T_RES_SP"), OUT("DG_F_PZT_SP"),
        ]
        self._p = {p.name: p for p in self._ports}

    def initialize(self):
        p = self.ctx.params[self.le_id]
        self.state = SourceState.OFF
        self.t_enter = 0.0
        self.mp_sp = p["E_mp_sp0_J"]
        self.pp_sp = p["E_pp_sp_J"]
        self.e_if_sp = p["E_if_sp_J"]
        self.int_e = 0.0
        self.health = 1.0
        self.history = []            # (t, state) for scenario assertions
        self._sp_idx = 0             # pointer into the dose setpoint schedule
        self._sync_bad = 0           # CTL-F01 sustained-misalignment counter
        self._emit_state()

    # -- state machine ------------------------------------------------------
    def _goto(self, new_state):
        prev = self.state
        self.state = new_state
        self.t_enter = self.ctx.t
        self.history.append((self.ctx.t, new_state))
        self.alarm(0, "STATE", f"{SourceState.NAMES[prev]} -> {SourceState.NAMES[new_state]}")
        self._emit_state()

    def _emit_state(self):
        self.emit(self._p["SOURCE_STATE"], self.state)

    def _dwell(self):
        return self.ctx.t - self.t_enter

    def slow_step(self, t, dt):
        p = self.ctx.params[self.le_id]
        # scenario-provided dose setpoint schedule: apply due steps
        sched = self.ctx.state.get("dose_setpoints")
        if sched:
            while self._sp_idx < len(sched) and sched[self._sp_idx][0] <= t:
                self.e_if_sp = sched[self._sp_idx][1]
                self.alarm(1, "DOSE-SP", f"setpoint -> {self.e_if_sp:.3e} J")
                self._sp_idx += 1
        vac_ready = bool(self.read("VAC_READY", False))
        permit = bool(self.read("PERMIT_LASER", False))
        src_ready = bool(self.read("SOURCE_READY", False))
        s = self.state

        if s == SourceState.OFF and t >= p["t_power_on_s"]:
            self._goto(SourceState.SAFE)
        elif s == SourceState.SAFE and self._dwell() >= p["dwell_safe_s"]:
            self._goto(SourceState.PUMP)
        elif s == SourceState.PUMP and vac_ready and self._dwell() >= p["dwell_pump_min_s"]:
            self._goto(SourceState.READY)
        elif s == SourceState.READY and permit and src_ready and self._dwell() >= p["dwell_ready_s"]:
            self._goto(SourceState.RUN)
        elif s == SourceState.RUN and (not permit or not src_ready):
            self._goto(SourceState.FAULT)
            self.alarm(3, "CTL-TRIP", "permit/source_ready lost during RUN; tripped")
        elif s == SourceState.FAULT and self._dwell() >= p["dwell_fault_s"]:
            self._goto(SourceState.SAFE)

        # droplet supply enabled from READY onward, firing only in RUN
        self.emit(self._p["DG_CMD_ENABLE"], self.state >= SourceState.READY)
        self.emit(self._p["MP_ENERGY_SP"], self.mp_sp)
        self.emit(self._p["PP_ENERGY_SP"], self.pp_sp)
        self.emit(self._p["E_IF_SETPOINT"], self.e_if_sp)
        # droplet-generator slow setpoints (held commands)
        self.emit(self._p["DG_P_FEED_SP"], p["dg_p_feed_sp_Pa"])
        self.emit(self._p["DG_T_RES_SP"], p["dg_t_res_sp_K"])
        self.emit(self._p["DG_F_PZT_SP"], p["dg_f_pzt_sp_Hz"])

        # aggregate health from the device bus
        dg = self.read("DG_HEALTH", 1.0) or 1.0
        mp = self.read("MP_HEALTH", 1.0) or 1.0
        col = self.read("COLL_R_REL", 1.0) or 1.0
        self.health = max(min((dg + mp + col) / 3.0, 1.0), 0.0)
        self.emit(self._p["SOURCE_HEALTH"], self.health)

    # -- trigger planning (called on every droplet) -------------------------
    def plan_triggers(self, payload):
        p = self.ctx.params[self.le_id]
        meas = payload.get("meas", {})
        usable = meas.get("usable", False)
        allow = (self.state == SourceState.RUN
                 and bool(self.read("PERMIT_LASER", False))
                 and usable
                 and payload.get("droplet", {}).get("d", 0.0) > 0)
        if not allow:
            return {"allow_fire": False}
        t_ZE = meas["t_ZE"]
        d_pm = p["delta_t_PM_s"]
        # CTL-F01 timing-synchronisation fault: inject trigger misalignment
        # (main pulse arrives late -> target has moved out of focus).
        sync_lost = self.ctx.faults.is_active("LE-12", "CTL-F01", self.ctx.t)
        jitter = p["ctl_sync_jitter_s"] if sync_lost else 0.0
        t_main = t_ZE + jitter
        t_pre = t_ZE - d_pm
        if sync_lost:
            payload["ctl_sync_lost"] = True
            self._sync_bad += 1
        else:
            # CTL-F01 cleared: per "must TRIP", latch a trip once sustained
            # misalignment has been observed, then reset the counter.
            if self._sync_bad > 0 and self.state == SourceState.RUN:
                self._goto(SourceState.FAULT)
                self.alarm(3, "CTL-TRIP",
                           "CTL-F01 cleared; tripped after sustained misalignment")
            self._sync_bad = 0
        return {"allow_fire": True, "t_prepulse": t_pre, "t_mainpulse": t_main,
                "MP_DELAY": d_pm, "ctl_sync_lost": bool(sync_lost)}

    # -- dose loop (per fired droplet) --------------------------------------
    def on_event(self, kind, payload):
        if kind != EvKind.MAINPULSE:
            return
        p = self.ctx.params[self.le_id]
        meas = payload.get("meas_euv", {})
        if self.state != SourceState.RUN:
            return
        q = meas.get("quality", Quality.SENSOR_INVALID)
        E = meas.get("E", 0.0)
        if not (q.usable if isinstance(q, Quality) else True) or E <= 0:
            return
        e = (self.e_if_sp - E) / self.e_if_sp
        gain = 1.0 + p["Kp_dose"] * e + p["Ki_dose"] * self.int_e
        gain = max(min(gain, p["gain_max"]), p["gain_min"])
        new_sp = max(min(self.mp_sp * gain, p["E_mp_max_J"]), p["E_mp_min_J"])
        # anti-windup: only integrate while the setpoint is not saturated
        saturated = (new_sp == p["E_mp_max_J"] and e > 0) or \
                    (new_sp == p["E_mp_min_J"] and e < 0)
        if not saturated:
            self.int_e += e
            self.int_e = max(min(self.int_e, p["int_clamp"]), -p["int_clamp"])
        self.mp_sp = new_sp
        # record the per-pulse dose error for scenario statistics
        payload["dose"] = {"error": e, "E_IF": E, "mp_sp": self.mp_sp}
