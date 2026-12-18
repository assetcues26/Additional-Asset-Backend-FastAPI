"""Step 2: wall-clock impact of separate field extraction vs bundled Phase 1.

Uses synthetic stage durations (no Gemini). Models the same join rule as the pipeline:
wait = max(0, field_extraction_ms - parallel_main_ms).
"""

from __future__ import annotations

import json

import pytest

from gateway.services import SERVICES
from tests.test_service_fixes import run_in


SCENARIOS = [
    # (label, phase1_path_ms, field_extraction_ms)
    ("typical_fe_faster", 4500, 1800),
    ("fe_slightly_slower", 4500, 5200),
    ("fe_much_slower", 4500, 8000),
]


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_separate_extraction_default_on_and_overlap_math(key):
    res = run_in(
        key,
        f"""
    import json, os
    os.environ.pop("SEPARATE_FIELD_EXTRACTION_ENABLED", None)
    from additional_asset.core import config as aa_config
    # VCR reads its own wrapper; AA uses shared config.
    try:
        from validation_catalogue.core import config as vcr_config
        separate = vcr_config.separate_field_extraction_enabled()
        source = "vcr_config"
    except Exception:
        separate = aa_config.separate_field_extraction_enabled()
        source = "aa_config"

    def wait_ms(main_ms, fe_ms):
        return max(0.0, fe_ms - main_ms)

    scenarios = {{}}
    for label, main_ms, fe_ms in {SCENARIOS!r}:
        bundled_total = main_ms  # extraction inside phase1; no extra call
        # Bundled may add a little phase1 time; model +200ms for appended section.
        bundled_total_with_section = main_ms + 200
        separate_wall = main_ms + wait_ms(main_ms, fe_ms)
        scenarios[label] = {{
            "main_ms": main_ms,
            "field_extraction_ms": fe_ms,
            "bundled_wall_ms": bundled_total_with_section,
            "separate_wall_ms": separate_wall,
            "separate_added_ms": wait_ms(main_ms, fe_ms),
            "separate_vs_bundled_ms": round(separate_wall - bundled_total_with_section, 1),
        }}
    print(json.dumps({{
        "step": 2,
        "separate_default": separate,
        "source": source,
        "scenarios": scenarios,
    }}))
    """,
    )
    # Defaults differ by route since the latency decision pinned in test_qa_defect_fixes
    # (test_latency_defaults_favor_critical_path): additional-asset makes the separate call; validation keeps the
    # extraction inside Phase 1 (one fewer call on its 3.5-4.5 s critical path).
    assert res["separate_default"] is (key == "aa")
    # Typical: FE finishes first → no added wall time vs main path; often faster than
    # bundled (+200ms section) because wait is 0.
    assert res["scenarios"]["typical_fe_faster"]["separate_added_ms"] == 0
    assert res["scenarios"]["typical_fe_faster"]["separate_vs_bundled_ms"] < 0
    assert res["scenarios"]["fe_slightly_slower"]["separate_added_ms"] == 700
    assert res["scenarios"]["fe_much_slower"]["separate_added_ms"] == 3500
    print(f"[{key}] step2 separate default={res['separate_default']} scenarios={json.dumps(res['scenarios'], indent=2)}")
