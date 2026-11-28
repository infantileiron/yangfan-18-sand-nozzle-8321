"""输入校验和在 CSV/JSON 往返、整型与浮点表示之间保持稳定。"""
from src.utils.csv_data import digest, parse_csv, render_csv
from tests.factories import clean_conditions


def test_digest_stable_across_int_and_float_representation():
    rows = [
        {"sample_id": "A-01", "nozzle": "NZ-1", "table_speed": 14, "mesh": 100,
         "line_mm": 1.5, "skip_pct": 2.0, "offset_mm": 0.2, "mass_g": 3.0},
    ]
    as_float = [
        {"sample_id": "A-01", "nozzle": "NZ-1", "table_speed": 14.0, "mesh": 100.0,
         "line_mm": 1.5, "skip_pct": 2.0, "offset_mm": 0.2, "mass_g": 3.0},
    ]
    assert digest(rows) == digest(as_float)


def test_digest_stable_across_csv_round_trip():
    from src.business.profile import PROFILE
    columns = PROFILE["columns"]
    raw = clean_conditions()
    round_tripped = parse_csv(render_csv(raw, [c["key"] for c in columns]), columns)
    assert digest(raw) == digest(round_tripped)


def test_digest_changes_with_content():
    base = [{"sample_id": "A-01", "nozzle": "NZ-1", "line_mm": 1.5}]
    changed = [{"sample_id": "A-01", "nozzle": "NZ-1", "line_mm": 1.6}]
    assert digest(base) != digest(changed)
