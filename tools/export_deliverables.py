"""Export manual chapter-11 deliverables: interface dictionary + manifest."""
from __future__ import annotations

import os

import yaml

from .. import __version__


def export_deliverables(bundle, dirpath: str) -> None:
    os.makedirs(dirpath, exist_ok=True)

    # interface dictionary (CSV)
    csv_path = os.path.join(dirpath, "interface_dictionary.csv")
    bundle.icd.write_csv(csv_path, bundle.links)

    # manifest.yaml (minimal, manual 11)
    manifest = {
        "model_id": "EUV-SRC-L1-SYS",
        "version": __version__,
        "fmi_version": "3.0.2 (semantic target; native execution)",
        "icd_doc": "EUV-SRC-SIM-ICD-001",
        "devices": [d.le_id for d in bundle.devices],
        "coordinate_frames": ["SRC", "ZE", "LAS-PP", "LAS-MP", "COL", "IF"],
        "extrapolation_policy": "flag_and_clamp",
        "recipe_hash": bundle.archiver.run_metadata.get("recipe_hash", ""),
    }
    with open(os.path.join(dirpath, "manifest.yaml"), "w", encoding="utf-8") as f:
        yaml.safe_dump(manifest, f, sort_keys=False, allow_unicode=True)
