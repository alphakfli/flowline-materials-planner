"""Exchange with ShopFloor Planner.

FlowLine owns material: it exports one row per open project with the date material is ready, the clear-to-build
status, the gating part and the kit lines still short (``material_status``). ShopFloor Planner uses that file as its
release gate, schedules the floor under finite capacity and returns one row per project with the scheduled start and
finish (``production_schedule``). FlowLine then uses the scheduled start as the build start, so need dates, PO
messages and the inventory landing follow the real capacity plan.

The key in both files is ``project_id`` (FlowLine) = ``order_id`` (ShopFloor Planner): use one job number in both.
"""

from __future__ import annotations

from dataclasses import replace

import pandas as pd

from flowline.models import ACTIVE_STATUSES, BUILT, IN_BUILD, Dataset, Settings

# ERP items these kinds belong to production (posted and cleared in ShopFloor Planner), not to materials
PRODUCTION_ERP_KINDS = ("completion", "backflush", "scrap", "order past finish", "teco")

MATERIAL_STATUS_COLUMNS = ["project_id", "customer", "product_family", "qty", "priority", "status", "ctb_status",
                           "material_ready_date", "gating_part", "late_lines", "short_lines", "kit_lines_short",
                           "planned_build_start", "required_ship_date", "as_of_date"]


def apply_production_schedule(data: Dataset) -> tuple[Dataset, dict]:
    """Use ShopFloor Planner's scheduled start and finish as each project's build start and build days.

    Projects not yet started take the scheduled start and the scheduled length. Projects in build keep their actual
    start and take the scheduled finish. Built and shipped projects are left alone. A project with no finish (beyond
    ShopFloor Planner's horizon) takes the scheduled start only and is counted in ``beyond_horizon``. A project whose
    material arrives after that horizon (``After horizon``) keeps FlowLine's own dates.
    """
    ps = data.production_schedule
    info: dict = dict(applied=0, beyond_horizon=0, after_horizon=0, unknown=[], plan_version="", schedule_as_of=None)
    if ps is None or ps.empty:
        return data, info
    pj = data.projects.copy()
    pos = {str(pid): i for i, pid in zip(pj.index, pj["project_id"], strict=False)}
    ver = ps["plan_version"].astype(str).str.strip()
    ver = ver[(ver != "") & (ver.str.lower() != "nan")]
    info["plan_version"] = ver.iloc[0] if len(ver) else ""
    asof = pd.to_datetime(ps["as_of_date"], errors="coerce").dropna()
    info["schedule_as_of"] = asof.max().date() if len(asof) else None
    for row in ps.itertuples():
        pid = str(row.project_id).strip()
        if pid not in pos:
            info["unknown"].append(pid)
            continue
        i = pos[pid]
        key = str(pj.at[i, "status"]).strip().lower()
        start, finish = row.scheduled_start, row.scheduled_finish
        if str(row.schedule_status).strip().lower() == "after horizon":
            info["after_horizon"] += 1      # material arrives after ShopFloor Planner's horizon: keep FlowLine's own dates
            continue
        if key == BUILT or key not in ACTIVE_STATUSES + (IN_BUILD,) or pd.isna(start):
            continue
        if key == IN_BUILD:
            if pd.notna(finish) and pd.notna(pj.at[i, "planned_build_start"]):
                pj.at[i, "build_days"] = max(1, (pd.Timestamp(finish) - pd.Timestamp(pj.at[i, "planned_build_start"])).days)
                info["applied"] += 1
            continue
        pj.at[i, "planned_build_start"] = pd.Timestamp(start)
        if pd.isna(finish):
            info["beyond_horizon"] += 1
            continue
        pj.at[i, "build_days"] = max(1, (pd.Timestamp(finish) - pd.Timestamp(start)).days)
        info["applied"] += 1
    return replace(data, projects=pj), info


def material_status(r) -> pd.DataFrame:
    """One row per project still to build or in build: what ShopFloor Planner needs to gate its release."""
    p = r.ctb.projects
    keep = p[p["ctb_status"].isin(["Clear to build", "Clear by start", "At risk", "Late", "In build"])].copy()
    kits = r.kits.groupby("project_id").size() if len(r.kits) else pd.Series(dtype=int)
    src = r.data.projects.set_index("project_id")
    out = pd.DataFrame({
        "project_id": keep["project_id"],
        "customer": keep["customer"],
        "product_family": keep["product_family"],
        "qty": keep["qty"],
        "priority": keep["project_id"].map(src["priority"]),
        "status": keep["status"],
        "ctb_status": keep["ctb_status"],
        "material_ready_date": pd.to_datetime(keep["material_ready"]),
        "gating_part": keep["gating_item"].fillna(""),
        "late_lines": keep["late_lines"],
        "short_lines": keep["short_lines"],
        "kit_lines_short": keep["project_id"].map(kits).fillna(0).astype(int),
        "planned_build_start": pd.to_datetime(keep["planned_build_start"]),
        "required_ship_date": pd.to_datetime(keep["required_ship_date"]),
        "as_of_date": pd.Timestamp(r.settings.as_of_date),
    })
    # in-build projects have their material: ready = the as-of date
    out.loc[out["ctb_status"] == "In build", "material_ready_date"] = pd.Timestamp(r.settings.as_of_date)
    return out[MATERIAL_STATUS_COLUMNS].reset_index(drop=True)


def material_status_csv(r) -> bytes:
    df = material_status(r).copy()
    for c in ("material_ready_date", "planned_build_start", "required_ship_date", "as_of_date"):
        df[c] = pd.to_datetime(df[c]).dt.strftime("%Y-%m-%d")
    return df.to_csv(index=False).encode("utf-8")


def materials_erp_items(data: Dataset, s: Settings) -> pd.DataFrame:
    """ERP items to clear that belong to materials (count variances, shipping); production items go to ShopFloor."""
    erp = data.erp_open_items.copy()
    if erp.empty:
        return erp.assign(age_days=pd.Series(dtype=int), overdue=pd.Series(dtype=bool))
    kind = erp["kind"].astype(str).str.lower()
    erp = erp[~kind.apply(lambda k: any(p in k for p in PRODUCTION_ERP_KINDS))].copy()
    today = pd.Timestamp(s.as_of_date)
    erp["age_days"] = (today - pd.to_datetime(erp["created"])).dt.days.fillna(0).astype(int)
    erp["overdue"] = erp["age_days"] > s.erp_max_age_days
    return erp.sort_values(["overdue", "value", "age_days"], ascending=False).reset_index(drop=True)
