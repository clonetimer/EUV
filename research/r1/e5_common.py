"""Frozen E5 shared roster; no result-dependent choices."""
ROLES=("train","cal","train","val","train","train","val","cal","train","val","train","cal","train","val","train","val")
ROOTS=("PP","VT","MET","CO")
FAULTS={"PP":("LE-03","PP-F02"),"VT":("LE-10","VT-F01"),"MET":("LE-11","MET-F02"),"CO":("LE-08","CO-F02")}
SOURCE=((),("PP",),("VT",),("MET",),("PP","VT"),("VT","MET"))
VAL=SOURCE+(("PP","MET"),("CO",),("VT","CO"))
CHANNELS=("PP_ENERGY_ACT","PP_ENERGY_SP","MP_ENERGY_ACT","MP_ENERGY_SP","MEAS_E_INBAND","E_IF_SETPOINT","PRESSURE_ZONES","MEAS_DROP_DIAM")
# An observable, coarse graph, not internal truth or a complete directed causal network.
# Vertices: prepulse monitor, pressure, dose detector, main pulse command.
NODES=("pp","pressure","dose","command")
EDGES=(("pp","dose"),("pressure","dose"),("dose","command"))
TEMPLATES={"PP":(0,2),"VT":(1,2),"MET":(2,),"CO":(2,)}
SCALE=(.05,.05,.5,.5,.0006,.0006,.01,30e-6)
DT=.02
