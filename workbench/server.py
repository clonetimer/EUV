"""Minimal standard-library HTTP server for the EUV workbench prototype.

Run with: python -m euv_sim.workbench.server
The API is intentionally small and local-first; it does not expose arbitrary
Python execution, filesystem paths, or free-form fault construction.
"""
from __future__ import annotations

import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote

from .catalog import (
    list_devices, list_parameters, list_scenarios, list_signals,
    validate_parameter_overrides,
)
from .worker import LocalRunManager
from .replay import list_history, read_replay, read_drop_chain, compare_drop_chain_archives, read_paired_signal_history, summarize_multiseed_recovery
from .fault_experiments import run_fault_comparison, run_fault_multiseed
from .topology import get_system_topology, summarize_device_signals
from ..scenarios import REGISTRY
from ..devices.signals_catalog import _SPEC as SIGNAL_SPEC
import uuid
import tempfile


class WorkbenchState:
    def __init__(self, output_root: str = "runs"):
        self.output_root = str(Path(output_root).resolve())
        self.manager = LocalRunManager(output_root=self.output_root, max_workers=1)
        self.runs: dict[str, dict] = {}
        self.experiments: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.experiment_root = Path(self.output_root) / "fault-experiments"
        self._restore_experiments()

    def start(self, request: dict) -> str:
        scenario = request.get("scenario_name")
        overrides = request.get("parameter_overrides", {})
        if not isinstance(scenario, str):
            raise ValueError("scenario_name 必须是字符串")
        if scenario not in {item["name"] for item in list_scenarios()}:
            raise ValueError(f"未知仿真场景: {scenario}")
        overrides = validate_parameter_overrides(overrides)
        execution_mode = request.get("execution_mode", "fast")
        if execution_mode not in ("fast", "realtime"):
            raise ValueError("execution_mode 必须为 fast 或 realtime")
        run_id = self.manager.start(scenario, overrides, execution_mode=execution_mode)
        with self.lock:
            self.runs[run_id] = {
                "run_id": run_id, "scenario": scenario, "status": "starting",
                "execution_mode": execution_mode,
                "progress": None, "signals": {}, "signal_history": {}, "alarms": [], "result": None,
                "error": None, "events": [],
            }
        return run_id

    def get(self, run_id: str) -> dict:
        with self.lock:
            if run_id not in self.runs:
                raise KeyError(run_id)
        messages = self.manager.poll(run_id)
        with self.lock:
            state = self.runs[run_id]
            for message in messages:
                kind = message.get("type")
                if kind == "progress":
                    data = message.get("data", {})
                    state["progress"] = data
                    state["signals"] = data.get("signals", state["signals"])
                    for name, sample in state["signals"].items():
                        value = sample.get("value")
                        if isinstance(value, (int, float)) and not isinstance(value, bool):
                            history = state["signal_history"].setdefault(name, [])
                            sample_time_s = sample.get("time_ns", 0) / 1e9
                            history_sample = {
                                "time_s": sample_time_s,
                                "value": value,
                                "unit": sample.get("unit"),
                                "quality": sample.get("quality", 0),
                                "usable": sample.get("usable", True),
                            }
                            # Progress snapshots may repeat the last event/periodic
                            # sample across many macro steps. Keep one point per
                            # native sample timestamp, updating it if a later
                            # snapshot at that same timestamp has fresher metadata.
                            if history and history[-1]["time_s"] == sample_time_s:
                                history[-1] = history_sample
                            else:
                                history.append(history_sample)
                            state["signal_history"][name] = history[-600:]
                    state["alarms"].extend(data.get("new_alarms", []))
                    state["events"].extend(data.get("events", []))
                    state["events"] = state["events"][-2000:]
                    state["status"] = data.get("phase", state["status"])
                elif kind == "result":
                    state["result"] = message.get("data")
                    state["status"] = message.get("data", {}).get(
                        "simulation_status", "completed"
                    )
                elif kind == "error":
                    state["error"] = message.get("error")
                    state["traceback"] = message.get("traceback")
                    state["status"] = "failed"
            state["process"] = self.manager.status(run_id)
            return json.loads(json.dumps(state, default=str))


    def _experiment_manifest(self, task_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", task_id):
            raise KeyError(task_id)
        return self.experiment_root / task_id / "task.json"

    def _persist_experiment(self, task: dict) -> None:
        manifest = self._experiment_manifest(task["task_id"])
        manifest.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(task, ensure_ascii=False, default=str, indent=2)
        fd, temporary = tempfile.mkstemp(prefix="task-", suffix=".tmp", dir=manifest.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, manifest)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _restore_experiments(self) -> None:
        if not self.experiment_root.exists():
            return
        for manifest in self.experiment_root.glob("*/task.json"):
            try:
                task = json.loads(manifest.read_text(encoding="utf-8"))
                task_id = task.get("task_id")
                if manifest != self._experiment_manifest(task_id):
                    continue
                if task.get("status") == "running":
                    task["status"] = "interrupted"
                    task["error"] = "服务在实验运行期间重启；HDF5 归档保留，需人工检查后重新运行"
                    self._persist_experiment(task)
                self.experiments[task_id] = task
            except (OSError, ValueError, TypeError, KeyError):
                continue

    def start_fault_experiment(self, request: dict) -> str:
        scenario = request.get('scenario_name')
        if scenario not in REGISTRY or not REGISTRY[scenario].faults:
            raise ValueError('必须选择已登记故障的场景 SCN-003～SCN-012')
        mode = request.get('mode', 'single')
        execution_mode = request.get('execution_mode', 'fast')
        if execution_mode not in ('fast', 'realtime'):
            raise ValueError('execution_mode 必须为 fast 或 realtime')
        if mode == 'single':
            seeds = [request.get('seed', REGISTRY[scenario].seed)]
        elif mode == 'multi_seed':
            seeds = request.get('seeds')
            if not isinstance(seeds, list) or not 1 <= len(seeds) <= 20:
                raise ValueError('seeds 必须为 1～20 个整数')
        else:
            raise ValueError('mode 必须为 single 或 multi_seed')
        if any(isinstance(x, bool) or not isinstance(x, int) for x in seeds):
            raise ValueError('seed 必须为整数')
        if len(set(seeds)) != len(seeds):
            raise ValueError('seeds 不得重复')
        task_id = uuid.uuid4().hex
        task = {'task_id': task_id, 'scenario': scenario, 'mode': mode, 'seeds': list(seeds), 'execution_mode': execution_mode, 'status': 'running', 'result': None, 'error': None}
        with self.lock:
            self.experiments[task_id] = task
            self._persist_experiment(task)
        def execute():
            try:
                root = Path(self.output_root) / 'fault-experiments' / task_id
                root.mkdir(parents=True, exist_ok=True)
                if mode == 'single':
                    seed = seeds[0]
                    result = run_fault_comparison(scenario, baseline_h5=str(root / ('baseline_seed_' + str(seed) + '.h5')), fault_h5=str(root / ('fault_seed_' + str(seed) + '.h5')), execution_mode=execution_mode, seed=seed)
                else:
                    result = run_fault_multiseed(scenario, seeds, execution_mode, output_root=str(root))
                with self.lock:
                    self.experiments[task_id]['result'] = result
                    self.experiments[task_id]['status'] = 'completed'
                    self._persist_experiment(self.experiments[task_id])
            except Exception as exc:
                with self.lock:
                    self.experiments[task_id]['error'] = str(exc)
                    self.experiments[task_id]['status'] = 'failed'
                    self._persist_experiment(self.experiments[task_id])
        threading.Thread(target=execute, name='fault-exp-' + task_id[:8], daemon=True).start()
        return task_id

    def get_fault_experiment(self, task_id: str) -> dict:
        with self.lock:
            if task_id not in self.experiments:
                raise KeyError(task_id)
            return json.loads(json.dumps(self.experiments[task_id], default=str))

    def stop(self, run_id: str) -> None:
        with self.lock:
            if run_id not in self.runs:
                raise KeyError(run_id)
        self.manager.request_stop(run_id)


class Handler(BaseHTTPRequestHandler):
    state: WorkbenchState

    def _send(self, status: int, payload, content_type="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(
            payload, ensure_ascii=False, default=str
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            index = Path(__file__).parent / "static" / "index.html"
            self._send(200, index.read_bytes(), "text/html; charset=utf-8")
            return
        if path == "/api/catalog":
            self._send(200, {
                "devices": list_devices(), "scenarios": list_scenarios(),
                "parameters": list_parameters(), "signals": list_signals(),
            })
            return
        if path == "/api/history":
            self._send(200, {"runs": list_history(self.state.output_root)})
            return
        if path == "/api/topology":
            topology = get_system_topology()
            query = parse_qs(urlparse(self.path).query)
            run_id = query.get("run_id", [None])[0]
            if run_id:
                try:
                    run_state = self.state.get(run_id)
                    progress = run_state.get("progress") or {}
                    sim_time = progress.get("sim_time_s")
                    scenario = REGISTRY.get(run_state.get("scenario"))
                    alarms = run_state.get("alarms") or []
                    alarm_devices = {item.get("le_id") for item in alarms}
                    active_faults = set()
                    if scenario is not None and sim_time is not None:
                        active_faults = {
                            fault.le_id for fault in scenario.faults
                            if fault.t_start <= float(sim_time) < fault.t_end
                        }
                    current_signals = progress.get("signals") or {}
                    for node in topology["nodes"]:
                        le_id = node["id"]
                        interface_signals = node["interface_signals"]
                        telemetry = summarize_device_signals(interface_signals, current_signals)
                        observed = telemetry["observed_signals"]
                        usable_count = telemetry["usable_signal_count"]
                        running = run_state.get("status") in ("running", "started", "starting")
                        state = (
                            "alarm" if le_id in alarm_devices else
                            "fault_injection" if le_id in active_faults else
                            "telemetry_observed" if usable_count > 0 else
                            "telemetry_degraded" if telemetry["degraded_signal_count"] > 0 else
                            "telemetry_quality_unknown" if telemetry["unknown_quality_signal_count"] > 0 else
                            "telemetry_missing" if running and interface_signals else
                            "running" if running else
                            "completed" if run_state.get("status") in ("completed", "stopped") else
                            "idle"
                        )
                        node["runtime"] = {
                            "run_id": run_id,
                            "simulation_status": run_state.get("status"),
                            "sim_time_s": sim_time,
                            "fault_injection_active": le_id in active_faults,
                            "alarm_active": le_id in alarm_devices,
                            "interface_signal_count": len(interface_signals),
                            "connected_input_signal_count": len(node["connected_input_signals"]),
                            "connected_output_signal_count": len(node["connected_output_signals"]),
                            "unconnected_input_signal_count": len(node["unconnected_input_signals"]),
                            "unconsumed_output_signal_count": len(node["unconsumed_output_signals"]),
                            "observed_signal_count": telemetry["observed_signal_count"],
                            "usable_signal_count": usable_count,
                            "degraded_signal_count": telemetry["degraded_signal_count"],
                            "unknown_quality_signal_count": telemetry["unknown_quality_signal_count"],
                            "observed_signals": observed,
                            "state": state,
                        }
                except KeyError:
                    self._send(404, {"error": "run_id 不存在"})
                    return
            self._send(200, topology)
            return
        if path.startswith("/api/history/") and "/drops/" in path:
            parts = path.strip("/").split("/")
            try:
                run_id, drop_id = parts[2], int(parts[4])
                self._send(200, read_drop_chain(self.state.output_root, run_id, drop_id))
            except FileNotFoundError:
                self._send(404, {"error": "仿真归档不存在"})
            except KeyError as exc:
                self._send(404, {"error": str(exc)})
            except (ValueError, OSError) as exc:
                self._send(400, {"error": str(exc)})
            return
        if path.startswith("/api/history/") and path.endswith("/replay"):
            run_id = path.split("/")[-2]
            query = parse_qs(urlparse(self.path).query)
            try:
                cursor = float(query["time_s"][0]) if query.get("time_s") else None
                self._send(200, read_replay(self.state.output_root, run_id, cursor))
            except FileNotFoundError:
                self._send(404, {"error": "仿真归档不存在"})
            except (ValueError, OSError) as exc:
                self._send(400, {"error": str(exc)})
            return
        if path.startswith("/api/experiments/") and "/recovery/" in path:
            parts = path.strip("/").split("/")
            try:
                task_id, signal_name = parts[2], unquote(parts[4])
                if not re.fullmatch(r"[0-9a-f]{32}", task_id):
                    raise ValueError("invalid task_id")
                root = (Path(self.state.output_root) / "fault-experiments" / task_id).resolve()
                if root.parent != (Path(self.state.output_root) / "fault-experiments").resolve():
                    raise ValueError("invalid task path")
                manifest = json.loads((root / "task.json").read_text(encoding="utf-8"))
                if manifest.get("status") != "completed":
                    raise ValueError("experiment task is not completed")
                scenario = REGISTRY.get(manifest.get("scenario"))
                if scenario is None:
                    raise ValueError("experiment scenario is not registered")
                result = manifest.get("result") or {}
                seeds = sorted(set(result.get("seeds") or ([result["seed"]] if result.get("seed") is not None else [])))
                if not seeds:
                    raise ValueError("experiment has no recorded seeds")
                topology = get_system_topology()
                signal_devices = {node["id"] for node in topology["nodes"] if signal_name in node["interface_signals"]}
                matching_faults = [fault for fault in scenario.faults if fault.le_id in signal_devices]
                if not matching_faults:
                    raise ValueError("signal is not associated with a device fault in this experiment")
                windows = [{"le_id": fault.le_id, "fault_code": fault.code, "start_s": fault.t_start, "end_s": fault.t_end} for fault in matching_faults]
                seed_results = []
                for seed in seeds:
                    if manifest.get("mode") == "single":
                        baseline_path = root / ("baseline_seed_" + str(seed) + ".h5")
                        fault_path = root / ("fault_seed_" + str(seed) + ".h5")
                    else:
                        baseline_path = root / ("seed_" + str(seed)) / "baseline.h5"
                        fault_path = root / ("seed_" + str(seed)) / "fault.h5"
                    if not baseline_path.is_file() or not fault_path.is_file():
                        seed_results.append({"seed": seed, "fault_windows": [], "status": "archive_missing"})
                        continue
                    paired = read_paired_signal_history(baseline_path, fault_path, signal_name, windows)
                    seed_results.append({"seed": seed, "fault_windows": paired["fault_windows"], "status": "available"})
                summary = summarize_multiseed_recovery(seed_results)
                summary["scenario"] = manifest.get("scenario")
                summary["signal"] = signal_name
                summary["unit"] = SIGNAL_SPEC[signal_name].get("unit", "-")
                self._send(200, summary)
            except FileNotFoundError:
                self._send(404, {"error": "experiment archive not found"})
            except KeyError as exc:
                self._send(404, {"error": str(exc)})
            except (ValueError, OSError, IndexError) as exc:
                self._send(400, {"error": str(exc)})
            return
        if path.startswith("/api/experiments/") and "/signals/" in path:
            parts = path.strip("/").split("/")
            try:
                task_id, seed, signal_name = parts[2], int(parts[4]), unquote(parts[5])
                if not re.fullmatch(r"[0-9a-f]{32}", task_id):
                    raise ValueError("invalid task_id")
                root = (Path(self.state.output_root) / "fault-experiments" / task_id).resolve()
                if root.parent != (Path(self.state.output_root) / "fault-experiments").resolve():
                    raise ValueError("invalid task path")
                manifest = json.loads((root / "task.json").read_text(encoding="utf-8"))
                if manifest.get("status") != "completed":
                    raise ValueError("experiment task is not completed")
                scenario = REGISTRY.get(manifest.get("scenario"))
                if scenario is None:
                    raise ValueError("experiment scenario is not registered")
                experiment_result = manifest.get("result") or {}
                allowed_seeds = set(experiment_result.get("seeds") or [])
                if experiment_result.get("seed") is not None:
                    allowed_seeds.add(experiment_result["seed"])
                if seed not in allowed_seeds:
                    raise ValueError("seed is not part of this experiment")
                topology = get_system_topology()
                signal_devices = {
                    node["id"] for node in topology["nodes"]
                    if signal_name in node["interface_signals"]
                }
                matching_faults = [
                    fault for fault in scenario.faults
                    if fault.le_id in signal_devices
                ]
                if not matching_faults:
                    raise ValueError("signal is not associated with a device fault in this experiment")
                fault_windows = [
                    {"le_id": fault.le_id, "fault_code": fault.code,
                     "start_s": fault.t_start, "end_s": fault.t_end}
                    for fault in matching_faults
                ]
                if manifest.get("mode") == "single":
                    baseline_path = root / ("baseline_seed_" + str(seed) + ".h5")
                    fault_path = root / ("fault_seed_" + str(seed) + ".h5")
                else:
                    baseline_path = root / ("seed_" + str(seed)) / "baseline.h5"
                    fault_path = root / ("seed_" + str(seed)) / "fault.h5"
                if not baseline_path.is_file() or not fault_path.is_file():
                    raise FileNotFoundError("paired HDF5 archive missing")
                self._send(200, read_paired_signal_history(baseline_path, fault_path, signal_name, fault_windows))
            except FileNotFoundError:
                self._send(404, {"error": "experiment archive not found"})
            except KeyError as exc:
                self._send(404, {"error": str(exc)})
            except (ValueError, OSError, IndexError) as exc:
                self._send(400, {"error": str(exc)})
            return
        if path.startswith("/api/experiments/") and "/drops/" in path and path.endswith("/compare"):
            parts = path.strip("/").split("/")
            try:
                task_id, seed, drop_id = parts[2], int(parts[4]), int(parts[5])
                if not re.fullmatch(r"[0-9a-f]{32}", task_id):
                    raise ValueError("invalid task_id")
                root = (Path(self.state.output_root) / "fault-experiments" / task_id).resolve()
                if root.parent != (Path(self.state.output_root) / "fault-experiments").resolve():
                    raise ValueError("invalid task path")
                manifest = json.loads((root / "task.json").read_text(encoding="utf-8"))
                if manifest.get("status") != "completed":
                    raise ValueError("experiment task is not completed")
                if manifest.get("mode") == "single":
                    baseline_path = root / ("baseline_seed_" + str(seed) + ".h5")
                    fault_path = root / ("fault_seed_" + str(seed) + ".h5")
                else:
                    baseline_path = root / ("seed_" + str(seed)) / "baseline.h5"
                    fault_path = root / ("seed_" + str(seed)) / "fault.h5"
                if not baseline_path.is_file() or not fault_path.is_file():
                    raise FileNotFoundError("paired HDF5 archive missing")
                result = compare_drop_chain_archives(baseline_path, fault_path, drop_id)
                self._send(200, result)
            except FileNotFoundError:
                self._send(404, {"error": "experiment archive or DROP_ID not found"})
            except KeyError as exc:
                self._send(404, {"error": str(exc)})
            except (ValueError, OSError, IndexError) as exc:
                self._send(400, {"error": str(exc)})
            return
        if path.startswith("/api/experiments/"):
            task_id = path.rsplit("/", 1)[-1]
            try:
                self._send(200, self.state.get_fault_experiment(task_id))
            except KeyError:
                self._send(404, {"error": "experiment task 不存在"})
            return
        if path.startswith("/api/runs/"):
            run_id = path.rsplit("/", 1)[-1]
            try:
                self._send(200, self.state.get(run_id))
            except KeyError:
                self._send(404, {"error": "run_id 不存在"})
            return
        self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 1_000_000:
                self._send(413, {"error": "request too large or invalid length"})
                return
            body = self.rfile.read(length) if length else b"{}"
            payload = json.loads(body.decode("utf-8"))
            if not isinstance(payload, dict):
                self._send(400, {"error": "request body must be a JSON object"})
                return
            if path == "/api/experiments":
                task_id = self.state.start_fault_experiment(payload)
                self._send(202, {"task_id": task_id, "status": "running"})
                return
            if path == "/api/runs":
                run_id = self.state.start(payload)
                self._send(202, {"run_id": run_id, "status": "starting"})
                return
            if path.startswith("/api/runs/") and path.endswith("/stop"):
                run_id = path.split("/")[-2]
                self.state.stop(run_id)
                self._send(202, {"run_id": run_id, "status": "stop_requested"})
                return
            self._send(404, {"error": "not found"})
        except (ValueError, json.JSONDecodeError) as exc:
            self._send(400, {"error": str(exc)})
        except RuntimeError as exc:
            self._send(409, {"error": str(exc)})
        except KeyError:
            self._send(404, {"error": "run_id 不存在"})

    def log_message(self, fmt, *args):
        # Keep the local workbench console readable; HTTP access logs omitted.
        return


def main():
    host = os.environ.get("EUV_WORKBENCH_HOST", "127.0.0.1")
    port = int(os.environ.get("EUV_WORKBENCH_PORT", "8765"))
    output_root = os.environ.get("EUV_WORKBENCH_RUNS", "runs")
    state = WorkbenchState(output_root=output_root)
    handler = type("EUVWorkbenchHandler", (Handler,), {"state": state})
    server = ThreadingHTTPServer((host, port), handler)
    print(f"EUV Workbench: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
