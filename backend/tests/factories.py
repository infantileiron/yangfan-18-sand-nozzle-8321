"""盲验测试用的合成试带数据。"""
from random import Random

CENTERS = [
    ((1.2, 1.4, 0.16, 1.8), (0.08, 0.22, 0.04, 0.14)),
    ((3.0, 3.3, 0.42, 5.6), (0.14, 0.32, 0.055, 0.25)),
    ((6.4, 5.8, 0.83, 11.1), (0.25, 0.38, 0.105, 0.36)),
]


def strip(sample_id, nozzle, values, speed=14, mesh=100):
    line, skip, offset, mass = values
    return {
        "sample_id": sample_id, "nozzle": nozzle,
        "table_speed": speed, "mesh": mesh,
        "line_mm": line, "skip_pct": skip, "offset_mm": offset, "mass_g": mass,
    }


def clean_conditions(nozzles_per_condition=3, trials=12, seed=7):
    """每个工况若干支干净喷嘴，留验后训练侧仍满足 12 条/簇。"""
    rng = Random(seed)
    rows = []
    number = 0
    for center, variation in CENTERS:
        for _ in range(nozzles_per_condition):
            number += 1
            nozzle = f"NZ-{number:02d}"
            for repeat in range(1, trials + 1):
                values = [round(c + rng.uniform(-d, d), 3) for c, d in zip(center, variation)]
                rows.append(strip(f"S{number:02d}-R{repeat:02d}", nozzle, values))
    return rows


def extra_short_nozzle(rows, nozzle="NZ-99", center=(1.2, 1.4, 0.16, 1.8), trials=2):
    for repeat in range(1, trials + 1):
        rows.append(strip(f"{nozzle}-R{repeat:02d}", nozzle, center))
    return rows


def two_conditions_with_clogging(seed=11):
    """工况 A 三支干净喷嘴；工况 B 四支喷嘴，末支堵塞（满足留验后 12 条/簇）。"""
    rng = Random(seed)
    rows = []
    number = 0
    for condition_index, nozzle_count in ((0, 3), (2, 4)):
        center, variation = CENTERS[condition_index]
        for _ in range(nozzle_count):
            number += 1
            nozzle = f"NZ-{number:02d}"
            clogged = condition_index == 2 and number == 7
            for repeat in range(1, 13):
                if clogged and repeat in (3, 7, 11):
                    values = (9.0, 33.0, 2.0, 14.0)
                else:
                    values = [round(c + rng.uniform(-d, d), 3) for c, d in zip(center, variation)]
                rows.append(strip(f"S{number:02d}-R{repeat:02d}", nozzle, values))
    return rows
