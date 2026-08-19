"""Interface Control Document (ICD) construction and validation.

Collects every port declared by every device, wires producers to consumers,
checks unit / frame / validity consistency, and can export the interface
dictionary (manual chapter 11 deliverable) as CSV.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from .signals import Bus, Direction, Port
from .units import Frame


@dataclass
class Link:
    signal: str
    producer: str
    consumers: List[str]
    unit: str
    frame: Optional[str]
    update: str
    rate_hz: Optional[float]


class ContractError(Exception):
    pass


class ICD:
    def __init__(self, bus: Optional[Bus] = None) -> None:
        self.ports: Dict[str, Dict[str, Port]] = {}  # le_id -> {name: Port}
        self.bus = bus if bus is not None else Bus()

    # -- declaration --------------------------------------------------------
    def add_device(self, le_id: str, ports: Sequence[Port]) -> None:
        self.ports.setdefault(le_id, {})
        for p in ports:
            if p.name in self.ports[le_id]:
                raise ContractError(f"{le_id}: duplicate port '{p.name}'")
            self.ports[le_id][p.name] = p
            if p.direction is Direction.OUT:
                self.bus.register_producer(le_id, p)
            else:
                self.bus.register_consumer(le_id, p)

    # -- validation ---------------------------------------------------------
    def validate(self) -> List[Link]:
        """Return resolved links; raise on contract violations."""
        errors: List[str] = []

        # 1) every consumed signal must have exactly one producer
        for sig, consumers in self.bus._consumers.items():
            if sig not in self.bus._producers:
                errors.append(f"signal '{sig}' consumed by {consumers} but never produced")

        # 2) frame ids must be known
        for le_id, ports in self.ports.items():
            for p in ports.values():
                if p.frame is not None:
                    Frame(p.frame)  # raises if unknown

        # 3) unit agreement between producer and each consumer
        prod_port: Dict[str, Port] = {}
        prod_owner: Dict[str, str] = {}
        for le_id, ports in self.ports.items():
            for p in ports.values():
                if p.direction is Direction.OUT:
                    prod_port[p.name] = p
                    prod_owner[p.name] = le_id

        links: List[Link] = []
        for sig, consumers in sorted(self.bus._consumers.items()):
            if sig not in prod_port:
                continue
            pp = prod_port[sig]
            for cle in consumers:
                cport = self.ports.get(cle, {}).get(sig)
                if cport is None:
                    continue
                if cport.unit != pp.unit:
                    errors.append(
                        f"unit mismatch on '{sig}': producer '{prod_owner[sig]}' "
                        f"uses '{pp.unit}', consumer '{cle}' expects '{cport.unit}'"
                    )
                if cport.frame != pp.frame:
                    errors.append(
                        f"frame mismatch on '{sig}': producer '{prod_owner[sig]}' "
                        f"uses '{pp.frame}', consumer '{cle}' expects '{cport.frame}'"
                    )
            links.append(Link(sig, prod_owner[sig], list(consumers),
                              pp.unit, pp.frame, pp.update.value, pp.rate_hz))

        # 4) orphan producers are allowed (diagnostics) but we note them
        if errors:
            raise ContractError("\n".join(errors))
        return links

    # -- export -------------------------------------------------------------
    def to_csv_rows(self, links: Sequence[Link]) -> List[List[str]]:
        header = ["signal", "producer", "consumers", "unit", "frame",
                  "update", "rate_hz"]
        rows = [header]
        for l in links:
            rows.append([
                l.signal, l.producer, ";".join(l.consumers), l.unit,
                l.frame or "", l.update,
                "" if l.rate_hz is None else f"{l.rate_hz:g}",
            ])
        return rows

    def write_csv(self, path: str, links: Sequence[Link]) -> None:
        import csv
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(self.to_csv_rows(links))
