"""Pure configuration helpers for the historical hybrid-hotspot runner.

The formulas and defaults reproduce the legacy runner verbatim. The check
covers only array fit, not validity of CAD, physical BCs or solver convergence.
No model, external executable, or filesystem is opened here.
"""
from __future__ import annotations

DEFAULT_PARAMS = {
    "Ta": 0.0, "Twa": 0.6, "Tb": 0.15, "Ts": 1.5,
    "Tt": 0.960919, "Tad": 1.0, "theta": -2.224429,
}


def validate(params: dict, rows: int, columns: int, scale: float) -> None:
    required = set(DEFAULT_PARAMS)
    missing = required - set(params)
    if missing:
        raise ValueError(f"缺少翼型参数: {sorted(missing)}")
    if rows < 1 or columns < 1:
        raise ValueError("阵列行列数必须为正整数")
    if scale <= 0:
        raise ValueError("缩放因子必须大于 0")
    array_length = ((columns - 1) * (1 + params["Ts"]) * 0.0012 + params["Tad"] * 0.0012 + 0.0012) * scale
    fin_height = 0.008 * scale
    if array_length > 0.0025:
        raise ValueError(f"翼型阵列长度 {array_length:.6g} m 超出中心热点区 0.0025 m")
    if fin_height > 0.0007:
        raise ValueError(f"翼型高度 {fin_height:.6g} m 超出中心区域可用高度 0.0007 m")



def custom_config(base: dict, params: dict, rows: int, columns: int, scale: float,
                  inlet_temperature: float, inlet_velocity: float, power: float) -> dict:
    """Return the same custom-request sections as the historical runner.

    Call `validate` before reading a base config or producing any output.
    This helper intentionally does not alter other fields or validate physics.
    """
    return {
        **base,
        "custom_params": {
            **params,
            "_array_rows": rows,
            "_array_columns": columns,
            "_scale_factor": scale,
        },
        "physics": {
            "inlet_temperature_K": inlet_temperature,
            "inlet_velocity_m_per_s": inlet_velocity,
            "chip_power_W": power,
        },
        "custom_request": {
            "params": params,
            "rows": rows,
            "columns": columns,
            "scale_factor": scale,
        },
    }
