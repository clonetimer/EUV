"""euv_sim — EUV LPP source system-level co-simulation (L1 digital prototype).

Contract-first implementation following EUV-SRC-SIM-ICD-001 (V1.0):
14 logical devices (LE-01..LE-14), unified SI units / coordinate frames /
time & data rules, event-driven droplet chain, HDF5 archiving, scenario &
fault-injection support.

Fidelity policy (manual section 1.2 & baseline conclusion): all devices are
implemented at L1 (system level: ODE / response surfaces / stochastic
processes / state machines). L2/L3 replacement points keep identical port
contracts.
"""

__version__ = "0.1.0"

ICD_DOC_ID = "EUV-SRC-SIM-ICD-001"
FMI_VERSION = "3.0.2"  # semantic target; this build executes natively (Route A)
