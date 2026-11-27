"""Hand-off with ShopFloor Planner: material status out, production schedule in, kits short and ERP items kept."""

from __future__ import annotations

import io
from dataclasses import replace

import pandas as pd

from flowline.engine import run
from flowline.exchange import material_status, material_status_csv
from flowline.io.importer import load_files, workbook_bytes
from flowline.models import normalize
from flowline.sample import build_sample


def _sched(rows):
    return normalize("production_schedule", pd.DataFrame(rows, columns=[
        "project_id", "scheduled_start", "scheduled_finish", "schedule_status", "bottleneck", "plan_version", "as_of_date"]))


def test_material_status_rows_and_kits():
    r = run(build_sample())
    ms = material_status(r)
    open_ = r.ctb.projects[r.ctb.projects["ctb_status"].isin(["Clear to build", "Clear by start", "At risk", "Late", "In build"])]
    assert set(ms["project_id"]) == set(open_["project_id"])
    assert ms["material_ready_date"].notna().all()
    # kit lines per project match the kits-short list
    kits = r.kits.groupby("project_id").size()
    for x in ms.itertuples():
        assert x.kit_lines_short == int(kits.get(x.project_id, 0))
    assert r.summary()["kits_short_lines"] == len(r.kits) > 0
    csv = pd.read_csv(io.BytesIO(material_status_csv(r)))
    assert list(csv.columns)[:3] == ["project_id", "customer", "product_family"]
    assert len(csv) == len(ms)


def test_production_schedule_sets_build_start_and_days():
    data = build_sample()
    base = run(data).ctb.projects.set_index("project_id")
    asof = data.settings.as_of_date
    ps = _sched([
        ("P-2606", "2027-01-25", "2027-02-18", "Late", "Transformer bay", "v7", asof),      # released: start + length move
        ("P-2602", "2026-11-23", "2026-12-10", "On time", "", "v7", asof),                # in build: keeps start, new finish
        ("P-2613", "2027-03-30", None, "Beyond horizon", "", "v7", asof),                  # no finish
        ("P-9999", "2026-12-01", "2026-12-05", "On time", "", "v7", asof),                 # not a FlowLine project
    ])
    r = run(replace(data, production_schedule=ps))
    p = r.ctb.projects.set_index("project_id")
    assert pd.Timestamp(p.loc["P-2606", "planned_build_start"]) == pd.Timestamp("2027-01-25")
    assert int(p.loc["P-2606", "build_days"]) == 24
    assert pd.Timestamp(p.loc["P-2602", "planned_build_start"]) == pd.Timestamp(base.loc["P-2602", "planned_build_start"])
    assert int(p.loc["P-2602", "build_days"]) == (pd.Timestamp("2026-12-10") - pd.Timestamp(base.loc["P-2602", "planned_build_start"])).days
    assert int(p.loc["P-2613", "build_days"]) == int(base.loc["P-2613", "build_days"])
    assert r.schedule["applied"] == 2 and r.schedule["beyond_horizon"] == 1 and r.schedule["unknown"] == ["P-9999"]
    a = r.alerts[r.alerts["area"] == "Production schedule"]
    assert ((a["severity"] == "Critical") & (a["ref"] == "P-2613")).any()
    assert a["message"].str.contains("P-9999").any()
    assert r.summary()["schedule_version"] == "v7"


def test_stale_schedule_warns():
    data = build_sample()
    old = data.settings.as_of_date - pd.Timedelta(days=12)
    r = run(replace(data, production_schedule=_sched([("P-2606", "2027-01-04", "2027-01-28", "On time", "", "v3", old)])))
    a = r.alerts[r.alerts["area"] == "Production schedule"]
    assert a["message"].str.contains("12 days before").any()


def test_no_schedule_means_no_change():
    data = build_sample()
    a = run(data).ctb.projects
    assert run(data).schedule["applied"] == 0
    assert a["planned_build_start"].equals(run(replace(data, production_schedule=_sched([]))).ctb.projects["planned_build_start"])


def test_production_erp_items_are_not_materials():
    data = build_sample()
    extra = pd.DataFrame([("CO-1", "Completion not posted", "TST", "P-2601", data.settings.as_of_date, 1000.0, "Production", "x")],
                         columns=["ref", "kind", "wc_id", "project_id", "created", "value", "owner", "note"])
    data = replace(data, erp_open_items=normalize("erp_open_items", pd.concat([data.erp_open_items, extra], ignore_index=True)))
    r = run(data)
    assert "CO-1" not in set(r.erp_items["ref"])
    assert "MI-26-0118" in set(r.erp_items["ref"])


def test_old_workbook_with_shop_floor_sheets_still_loads():
    data = build_sample()
    blob = workbook_bytes(data)
    book = pd.read_excel(io.BytesIO(blob), sheet_name=None)
    book["work_centers"] = pd.DataFrame([{"wc_id": "FAB", "name": "Fabrication"}])
    book["shop_schedule"] = pd.DataFrame([{"date": "2026-11-23", "wc_id": "FAB"}])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as xw:
        for k, v in book.items():
            v.to_excel(xw, sheet_name=k[:31], index=False)
    loaded, issues = load_files({"old.xlsx": buf.getvalue()})
    assert not [i for i in issues if i.severity == "error"]
    assert run(loaded).summary()["projects_open"] == run(data).summary()["projects_open"]
