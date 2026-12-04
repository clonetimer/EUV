"""Serve completed EUV HDF5 archives on the local machine."""

from __future__ import annotations

import argparse
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit

import h5py
import numpy as np

from ..devices.common import SourceState


SLOW_CHANNELS = (
    "SOURCE_STATE", "PRESSURE_ZONES", "VAC_READY", "PERMIT_LASER", "E_IF_SETPOINT",
    "MP_ENERGY_SP", "COLL_R_REL", "EUV_GAS_TRANS",
)
STATIC = {
    "/": ("index.html", "text/html"),
    "/viewer.css": ("viewer.css", "text/css"),
    "/viewer.js": ("viewer.js", "text/javascript"),
}


def _json_value(value):
    if isinstance(value, np.ndarray):
        return [_json_value(item) for item in value.tolist()]
    if isinstance(value, np.generic):
        return _json_value(value.item())
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _read(group, name):
    dataset = group.get(name)
    return _json_value(dataset[()]) if dataset is not None else None


def describe(path: Path) -> dict:
    with h5py.File(path, "r") as archive:
        if "time/slow" not in archive or "run_metadata" not in archive:
            raise ValueError("缺少仿真归档的时间轴或运行信息")
        return {
            "name": path.name,
            "scenario": _json_value(archive["run_metadata"].attrs.get("scenario", "")),
        }


def read_overview(path: Path) -> dict:
    with h5py.File(path, "r") as archive:
        time = _read(archive, "time/slow")
        if not time or any(t is None for t in time) or any(a > b for a, b in zip(time, time[1:])):
            raise ValueError("归档没有可用的有序慢采样时间轴")
        channels = {name: _read(archive, f"devices/slow/{name}") for name in SLOW_CHANNELS}
        for name, values in channels.items():
            if values is not None and len(values) != len(time):
                raise ValueError(f"{name} 的数据长度与时间轴不一致")
        pulses = []
        for key, pulse in archive.get("pulses", {}).items():
            timestamp = _read(pulse, "main_pulse/t")
            time_source = "main_pulse"
            # A negative main-pulse time marks a droplet that never triggered it.
            if timestamp is None or timestamp < 0:
                timestamp = _read(pulse, "droplet_state/t_spawn")
                time_source = "spawn"
            if timestamp is not None and timestamp >= 0:
                pulses.append({
                    "drop": int(key), "time_s": timestamp,
                    "time_source": time_source,
                    "if_j": _read(pulse, "collector_if/E_IF"),
                    "fired": _read(pulse, "quality_flags/fired"),
                })
        pulses.sort(key=lambda pulse: (pulse["time_s"], pulse["drop"]))
        balance = archive.get("energy_balance")
        energy = {} if balance is None else {
            _json_value(name): _json_value(value)
            for name, value in zip(balance.attrs.get("names", []), balance[:], strict=True)
        }
        meta = archive["run_metadata"].attrs
        return {
            "time_s": time, "channels": channels, "pulses": pulses, "energy_j": energy,
            "state_names": SourceState.NAMES,
            "scenario": _json_value(meta.get("scenario", "")),
            "sample_period_s": _json_value(meta.get("dt_macro_s")),
        }


def read_pulse(path: Path, drop_id: int) -> dict:
    with h5py.File(path, "r") as archive:
        pulse = archive[f"pulses/{drop_id}"]
        events = archive.get("time/events")
        matches = [] if events is None else events[:]
        return {
            "drop": drop_id,
            "sections": {
                name: {key: _json_value(val[()]) for key, val in section.items()}
                for name, section in pulse.items()
            },
            "events": [
                {"time_ns": int(event["t_ns"]), "kind": _json_value(event["kind"])}
                for event in matches if int(event["drop_id"]) == drop_id
            ],
        }


def create_server(paths: list[Path], port: int) -> ThreadingHTTPServer:
    archives = [describe(path) for path in paths]

    @lru_cache(maxsize=2)
    def overview(index: int, mtime_ns: int):
        return read_overview(paths[index])

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, content_type, payload):
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def json(self, status, document):
            self.reply(status, "application/json", json.dumps(document, ensure_ascii=False, allow_nan=False).encode())

        def do_GET(self):
            route = urlsplit(self.path).path
            if route in STATIC:
                name, content_type = STATIC[route]
                self.reply(200, content_type, files(__package__).joinpath("viewer", name).read_bytes())
                return
            if route == "/api/runs":
                self.json(200, archives)
                return
            match = re.fullmatch(r"/api/runs/([0-9]{1,6})(?:/pulses/([0-9]{1,18}))?", route)
            if not match or (index := int(match[1])) >= len(paths):
                self.json(404, {"error": "找不到归档"})
                return
            try:
                if match[2]:
                    document = read_pulse(paths[index], int(match[2]))
                else:
                    document = overview(index, paths[index].stat().st_mtime_ns)
            except KeyError:
                self.json(404, {"error": "该归档没有这个锡滴编号"})
            except (OSError, ValueError):
                self.json(422, {"error": "无法读取归档，请检查文件格式和完整性"})
            else:
                self.json(200, document)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="查看本地 EUV 仿真 HDF5 归档")
    parser.add_argument("archives", metavar="归档.h5", type=Path, nargs="+")
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args(argv)
    try:
        server = create_server(args.archives, args.port)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    with server:
        print(f"归档回放 http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
