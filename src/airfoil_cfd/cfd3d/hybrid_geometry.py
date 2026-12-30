"""三维翼型截面和几何阵列。保留两套不同的历史 XZ 坐标算法。"""
from __future__ import annotations
import math

SCALE_FACTOR = 0.07
HOTSPOT_HALF_SIZE = 0.00125
HOTSPOT_BASE_THICKNESS = 0.0001
# 翼片底部与热点基底相接；由两级 Union 的拓扑合并处理热连接。
FIN_BASE_OVERLAP = 0.0

def _scale(params: dict) -> float:
    return float(params.get("_scale_factor", SCALE_FACTOR))


def _array_rows(params: dict) -> int:
    return int(params.get("_array_rows", 3))


def _array_columns(params: dict) -> int:
    return int(params.get("_array_columns", 8))


def _scaled_airfoil_points(params: dict, chord: float, x_shift: float, z_shift: float) -> tuple[list[str], list[str]]:
    """生成缩放迁移模型使用的翼型截面坐标，坐标位于 XZ 平面。"""
    import math

    ta = params["Ta"]
    twa = params["Twa"]
    tb = params["Tb"]
    angle = math.radians(params.get("theta", 0.0))
    upper: list[tuple[str, str]] = []
    lower: list[tuple[str, str]] = []
    # 适度减少 CAD 折线段，避免微小尖角成为网格退化边；不改变七参数。
    for index in range(16):
        s = index / 15
        # yt、yc 保持无量纲，最后只在截面坐标处乘一次弦长。
        # 之前在 yt/yc 和 xu/zu 两处重复乘弦长，导致基准翼型几乎退化为零厚度。
        yt = tb / 0.2 * (
            0.2969 * math.sqrt(max(s, 1e-12))
            - 0.1260 * s
            - 0.3516 * s**2
            + 0.2843 * s**3
            - 0.1036 * s**4
        )
        if abs(ta) < 1e-12:
            yc, dyc = 0.0, 0.0
        elif s < twa:
            yc = ta / twa**2 * (2 * twa * s - s**2)
            dyc = 2 * ta / twa**2 * (twa - s)
        else:
            yc = ta / (1 - twa)**2 * ((1 - 2 * twa) + 2 * twa * s - s**2)
            dyc = 2 * ta / (1 - twa)**2 * (twa - s)
        local_angle = math.atan(dyc)
        xu = (s - yt * math.sin(local_angle)) * chord
        zu = (yc + yt * math.cos(local_angle)) * chord
        xl = (s + yt * math.sin(local_angle)) * chord
        zl = (yc - yt * math.cos(local_angle)) * chord
        def rotated_point(x: float, z: float) -> tuple[str, str]:
            xr = 0.5 * chord + (x - 0.5 * chord) * math.cos(angle) - z * math.sin(angle)
            zr = (x - 0.5 * chord) * math.sin(angle) + z * math.cos(angle)
            return f"{xr + x_shift}[m]", f"{zr + z_shift}[m]"

        upper.append(rotated_point(xu, zu))
        lower.append(rotated_point(xl, zl))
    points = upper + list(reversed(lower[1:-1]))
    xs = [point[0] for point in points]
    zs = [point[1] for point in points]
    return xs, zs


def _add_scaled_airfoil_array(geometry, params: dict, jpype, prefix: str) -> list[str]:
    workplane = geometry.feature().create(f"{prefix}_wp", "WorkPlane")
    workplane.set("quickplane", "xz")
    # XZ 工作平面的正法向在当前 COMSOL 设置中指向负 y；从 0.66 mm
    # 挤出 0.56 mm，翼型底部正好落在 0.10 mm 中心底座上。
    workplane.set("quicky", "0.00066[m]")
    workplane_geom = workplane.geom()
    scale = _scale(params)
    rows = _array_rows(params)
    columns = _array_columns(params)
    chord = 0.0012 * scale
    row_pitch = params["Tt"] * 0.006 * scale
    array_len = ((columns - 1) * (1 + params["Ts"]) * 0.0012 + params["Tad"] * 0.0012 + 0.0012) * scale
    x_origin = -array_len / 2
    root_tags: list[str] = []
    z_origin = -(rows - 1) * row_pitch / 2
    for row in range(rows):
        z_shift = z_origin + row * row_pitch
        for col in range(columns):
            stagger = params["Tad"] * chord if row % 2 else 0.0
            x_shift = x_origin + col * (1 + params["Ts"]) * chord + stagger
            xs, zs = _scaled_airfoil_points(params, chord, x_shift, z_shift)
            polygon = workplane_geom.feature().create(f"{prefix}_foil_{row}_{col}", "Polygon")
            polygon.set("source", "vectors")
            polygon.set("type", "solid")
            polygon.set("x", jpype.JArray(jpype.JString)(xs))
            polygon.set("y", jpype.JArray(jpype.JString)(zs))
            # 根座约为弦长的 0.8 倍；此前的 0.0008 倍会产生亚微米退化实体。
            root_size = 0.8 * chord
            root = geometry.feature().create(f"{prefix}_root_{row}_{col}", "Block")
            root.set("size", jpype.JArray(jpype.JString)([
                f"{root_size}[m]", "0.00015[m]", f"{root_size}[m]"
            ]))
            root.set("pos", jpype.JArray(jpype.JString)([
                f"{x_shift + 0.5 * chord - 0.5 * root_size}[m]",
                "0[m]",
                f"{z_shift - 0.5 * root_size}[m]",
            ]))
            root_tags.append(f"{prefix}_root_{row}_{col}")
    extrusion = geometry.feature().create(f"{prefix}_extrude", "Extrude")
    extrusion.selection("input").set(jpype.JArray(jpype.JString)([f"{prefix}_wp"]))
    # 从基底下表面起拉伸，内部重叠完全位于基底内，外部翼片高度仍为 0.56 mm。
    extrusion.set("distance", f"{0.008 * _scale(params) + FIN_BASE_OVERLAP}[m]")
    return root_tags


def airfoil_points(params: dict[str, float], chord: float, x0: float, z0: float) -> list[tuple[float, float]]:
    """生成在 x-z 平面内的闭合翼型折线，长度单位为 mm。"""
    # 24 段足以保持翼型外形，同时显著减少 STEP 拓扑数量，便于 COMSOL 导入。
    n = 12
    camber = params["Twa"]
    thickness = params["Tb"]
    angle = math.radians(params["theta"])
    upper: list[tuple[float, float]] = []
    lower: list[tuple[float, float]] = []
    for i in range(n + 1):
        s = i / n
        yt = 5.0 * thickness * (0.2969 * math.sqrt(max(s, 1e-12)) - 0.1260 * s - 0.3516 * s**2 + 0.2843 * s**3 - 0.1015 * s**4)
        yc = camber * 0.02 * (2.0 * s - s * s)
        dy = camber * 0.02 * (2.0 - 2.0 * s)
        local = math.atan(dy)
        xu = s - yt * math.sin(local)
        zu = yc + yt * math.cos(local)
        xl = s + yt * math.sin(local)
        zl = yc - yt * math.cos(local)
        upper.append((xu, zu))
        lower.append((xl, zl))
    points = upper + list(reversed(lower[1:-1]))
    transformed: list[tuple[float, float]] = []
    for x, z in points:
        xr = 0.5 + (x - 0.5) * math.cos(angle) - z * math.sin(angle)
        zr = (x - 0.5) * math.sin(angle) + z * math.cos(angle)
        transformed.append((x0 + xr * chord, z0 + zr * chord))
    return transformed

