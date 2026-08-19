"""Default parameter set for the L1 digital prototype.

All values are representative public-data anchors for a low-repetition-rate
2 um Sn-LPP research platform (whitepaper chapters 4 & 6). They are the
starting point for calibration, not claims about any proprietary system.
"""
from __future__ import annotations


def default_params() -> dict:
    return {
        "LE-01": {
            "T_res0_K": 505.0, "p_feed0_Pa": 1e5, "inventory_kg": 1.0,
            "T_res_sp_K": 573.0, "p_feed_sp_Pa": 5e6,
            "tau_heater_s": 20.0, "tau_pressure_s": 2.0,
            "T_ambient_K": 300.0, "tau_cool_s": 60.0,
            "wear_rate_per_s": 1e-7,
            "t_first_drop_s": 0.1, "f_drop_sp_Hz": 100.0,
            "d_droplet_nom_m": 30e-6, "v_droplet_nom_ms": 60.0,
            "k_diam_ripple": 1.0, "k_vel_ripple": 0.5,
            "diam_noise_rel": 0.005, "vel_noise_rel": 0.005,
            "T_min_extrude_K": 520.0,
        },
        "LE-02": {
            "frame_drop_prob": 0.3,
            "sigma_pos_m": 2e-6, "sigma_vel_rel": 0.005, "sigma_diam_rel": 0.02,
        },
        "LE-03": {
            "P_pump_W": 60.0, "tau_loss_s": 0.5, "eta_ext": 0.8,
            "E_store_max_J": 0.2, "E_pp_sp_J": 0.05,
            "energy_noise_rel": 0.01,
            "pointing_drift_m_per_K": 1e-7, "pointing_jitter_m": 0.5e-6,
        },
        "LE-04": {
            "P_pump_W": 600.0, "tau_loss_s": 0.5, "E_store_max_J": 2.0,
            "E_mp_sp_J": 0.5, "eta_chain": 0.9,
            "thermal_derate_K": 0.02, "derate_floor": 0.5,
            "energy_noise_rel": 0.01,
            "T_cool_K": 295.0, "R_th_KW": 0.5, "C_th_JK": 200.0,
            "backref_threshold_J": 0.05, "backref_lockout_s": 0.05,
        },
        "LE-05": {
            "T_nominal": 0.85, "contam_loss_per_unit": 1e5,
            "spot_radius_pp_m": 60e-6, "spot_radius_mp_m": 100e-6,
            "tau_pp_s": 10e-9, "tau_mp_s": 20e-9,
            "focus_drift_m_per_K": 1e-7, "wavefront_rms_nom_m": 5e-9,
            "mount_drift_m": 20e-6,
        },
        "LE-06": {
            "alpha_abs_pp": 0.6, "C_m_Ns_per_J": 5e-5, "k_exp": 7e-3,
            "miss_offset_m": 60e-6,
            "We_crit": 20.0, "We_scale": 60.0, "f_frag_max": 0.8,
        },
        "LE-07": {
            "I_lo": 1e14, "I_hi": 5e15, "sigma_lo": 1e-4, "sigma_hi": 5e-3,
            "I_opt": 5.9e14, "sigma_lnI": 0.5,
            "sigma_opt": 1.17e-3, "sigma_sigma": 7e-4,
            "sigma_hit_m": 50e-6, "ce_unformed_factor": 0.15,
            "eta_peak": 0.04,
            "alpha_abs_mp": 0.7, "f_ref_unabs": 0.3,
            "f_OOB_abs": 0.55, "f_KE_abs": 0.25,
            "src_size_factor": 0.8, "src_size_min_m": 60e-6,
            "f_ion_debris": 0.3,
            "spec_lo_nm": 8.0, "spec_hi_nm": 20.0, "spec_n": 121,
        },
        "LE-08": {
            "thick0_m": 0.0, "rul0_s": 1e7, "etendue_m2sr": 3.3e-6,
            "R_weighted_clean": 0.5, "mu_Sn_per_m": 2e7,
            "Omega_col_sr": 2.0, "T_geom": 0.8, "T_spectral": 0.7,
            "if_drift_m_per_K": 1e-7, "thick_max_m": 30e-9,
        },
        "LE-09": {
            "thick0_m": 0.0, "clean_eff_nom": 0.6, "etch_rate_ms": 1e-12,
            "eta_B_nom": 0.85, "geom_ion": 0.5,
            "eta_vane_nom": 0.8, "geom_neut": 0.5, "frac_to_if": 1e-4,
            "collector_area_m2": 0.2,
        },
        "LE-10": {
            "p_start_Pa": 1e5, "T_cool_K": 295.0,
            "S_eff_m3s": 0.5, "S_rough_m3s": 0.1, "rough_threshold_Pa": 10.0,
            "outgas_Pam3s": 1e-4, "h2_flow_Pam3s": 5e-3,
            "volume_m3": 0.5, "p_floor_Pa": 1e-4, "p_ready_Pa": 5e-2,
            "heat_load_run_W": 300.0, "heat_load_idle_W": 20.0,
            "R_th_KW": 0.3, "C_th_JK": 500.0,
            "sigma_EUV_m2": 5e-23, "path_len_m": 0.5,
            "drift_m_per_K": 1e-7,
        },
        "LE-11": {
            "K_cal0": 1.0, "bias_J": 0.0, "noise_rel": 0.01,
            "drift_per_J": 1e-5, "drift_per_K": 1e-4,
            "sat_J": 5e-3, "u_cal_rel": 0.02,
        },
        "LE-12": {
            "t_power_on_s": 0.5, "dwell_safe_s": 1.0, "dwell_pump_min_s": 1.0,
            "dwell_ready_s": 0.5, "dwell_fault_s": 2.0,
            "E_mp_sp0_J": 0.5, "E_pp_sp_J": 0.05, "E_if_sp_J": 6e-4,
            "delta_t_PM_s": 1.5e-6,
            "Kp_dose": 0.3, "Ki_dose": 0.03, "int_clamp": 5.0,
            "gain_max": 1.2, "gain_min": 0.8,
            "E_mp_max_J": 0.62, "E_mp_min_J": 0.2,
            "dg_p_feed_sp_Pa": 5e6, "dg_t_res_sp_K": 573.0, "dg_f_pzt_sp_Hz": 100.0,
            # CTL-F01 timing-synchronisation fault response
            "ctl_sync_jitter_s": 10.0e-6, "ctl_sync_trip_n": 1_000_000_000,
        },
        "LE-13": {
            "cool_max_K": 350.0,
        },
        "LE-14": {
            "load_ready_default": True, "contam_budget_kg": 1e-3,
        },
    }


def default_random_processes() -> list:
    """Correlated processes of manual 7.3 (name/type/sigma/affects)."""
    from ..core.random_env import ProcessSpec
    return [
        ProcessSpec("pressure_ripple", "AR2", sigma=1.0e4, tau_s=0.5,
                    affects=["DG_DROP_DIAM", "DG_DROP_VEL"]),
        ProcessSpec("coolant_drift", "random_walk", sigma=1e-3,
                    affects=["MP_ENERGY_ACT", "FOCUS_POS", "COLL_TEMP_BC"]),
        ProcessSpec("timing_jitter", "gaussian", sigma=30e-9,
                    affects=["PRED_T_ZE"]),
    ]
