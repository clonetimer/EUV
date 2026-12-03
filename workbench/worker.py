"""Local multiprocessing worker for isolated EUV simulation runs.

Uses the spawn start method for Windows/Linux portability. The parent process
owns orchestration; the child owns the simulation bundle and HDF5 writer.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import queue
import re
import traceback
import uuid
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from .service import execute_run, prepare_run


def _worker_entry(
    run_id: str,
    scenario_name: str,
    overrides: dict,
    output_path: str,
    messages: Any,
    stop_event: Any,
    execution_mode: str,
) -> None:
    """Spawn-safe process entry point; all simulation objects stay in child."""
    try:
        last_emit = [0.0]
        pending_alarms: list[dict] = []
        pending_events: list[dict] = []

        def observe(update: dict) -> None:
            if stop_event.is_set():
                # Scheduler checks this request at the next macro-step boundary.
                scheduler = holder.get("scheduler")
                if scheduler is not None:
                    scheduler.request_stop()
            # Coalesce fast simulations to a maximum of ~10 telemetry updates/s.
            # Accumulate alarms across suppressed samples so none are lost.
            pending_alarms.extend(update.get("new_alarms", []))
            pending_events.extend(update.get("events", []))
            now = time.monotonic()
            phase = update.get("phase")
            if phase in ("started", "completed", "stopped") or now - last_emit[0] >= 0.1:
                payload = dict(update)
                payload["new_alarms"] = list(pending_alarms)
                payload["events"] = list(pending_events)
                pending_alarms.clear()
                pending_events.clear()
                messages.put({"type": "progress", "run_id": run_id, "data": payload})
                last_emit[0] = now

        holder: dict = {}
        bundle, scenario = prepare_run(
            scenario_name=scenario_name,
            parameter_overrides=overrides,
            out_h5=output_path,
            progress_callback=observe,
            execution_mode=execution_mode,
        )
        holder["scheduler"] = bundle.sched
        bundle.sched.set_stop_check(stop_event.is_set)
        result = execute_run(bundle, scenario)
        messages.put({"type": "result", "run_id": run_id, "data": result})
    except BaseException as exc:
        messages.put({
            "type": "error",
            "run_id": run_id,
            "error": str(exc),
            "traceback": traceback.format_exc(),
        })


@dataclass
class RunHandle:
    run_id: str
    scenario_name: str
    output_dir: str
    process: Any
    messages: Any
    stop_event: Any


class LocalRunManager:
    """Manage independent run processes and their run-scoped output folders."""

    def __init__(self, output_root: str = "runs", max_workers: int = 1):
        if max_workers < 1:
            raise ValueError("max_workers must be >= 1")
        self.output_root = str(Path(output_root).resolve())
        self.max_workers = max_workers
        self._ctx = mp.get_context("spawn")
        self._runs: Dict[str, RunHandle] = {}

    def start(self, scenario_name: str, parameter_overrides: Optional[dict] = None,
              execution_mode: str = "fast") -> str:
        active = sum(1 for handle in self._runs.values() if handle.process.is_alive())
        if active >= self.max_workers:
            raise RuntimeError("仿真工作进程已达到并发上限")
        if not re.fullmatch(r"SCN-\d{3}", scenario_name):
            raise ValueError("无效场景标识")
        if execution_mode not in ("fast", "realtime"):
            raise ValueError("execution_mode 必须为 fast 或 realtime")
        run_id = uuid.uuid4().hex
        output_dir = os.path.join(self.output_root, run_id)
        os.makedirs(output_dir, exist_ok=False)
        output_path = os.path.join(output_dir, "result.h5")
        messages = self._ctx.Queue()
        stop_event = self._ctx.Event()
        process = self._ctx.Process(
            target=_worker_entry,
            args=(run_id, scenario_name, parameter_overrides or {},
                  output_path, messages, stop_event, execution_mode),
            name=f"euv-run-{run_id[:8]}",
        )
        process.start()
        self._runs[run_id] = RunHandle(
            run_id, scenario_name, output_dir, process, messages, stop_event
        )
        return run_id

    def poll(self, run_id: str, limit: int = 100) -> list[dict]:
        handle = self._get(run_id)
        items = []
        for _ in range(max(1, limit)):
            try:
                items.append(handle.messages.get_nowait())
            except queue.Empty:
                break
        if not handle.process.is_alive() and handle.process.exitcode not in (None, 0):
            if not any(item.get("type") == "error" for item in items):
                items.append({
                    "type": "error", "run_id": run_id,
                    "error": f"worker exited with code {handle.process.exitcode}",
                })
        return items

    def request_stop(self, run_id: str) -> None:
        self._get(run_id).stop_event.set()

    def status(self, run_id: str) -> dict:
        handle = self._get(run_id)
        return {
            "run_id": run_id,
            "scenario": handle.scenario_name,
            "process_alive": handle.process.is_alive(),
            "exit_code": handle.process.exitcode,
            "output_dir": handle.output_dir,
        }

    def join(self, run_id: str, timeout: Optional[float] = None) -> None:
        self._get(run_id).process.join(timeout)

    def _get(self, run_id: str) -> RunHandle:
        try:
            return self._runs[run_id]
        except KeyError as exc:
            raise KeyError(f"unknown run_id: {run_id}") from exc
