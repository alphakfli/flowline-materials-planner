"""Home: the materials manager's one-minute view.

The headline numbers first, coloured by status. Then one card per objective group, in sidebar order: the headline KPI,
a small chart of its trend, a green / amber / red status and up to three open alerts, each linking to the page that
fixes it with the right project or contract manufacturer already picked; the last slot lists the worst alert of every
group. A dismissible panel explains how the app is organized. Same pattern as ShopFloor Planner's Home.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import navigation as nav
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import ui_common as ui

from flowline.engine import fmt_money

STATUS_COLOR = {"Green": ui.GREEN, "Amber": ui.AMBER, "Red": ui.RED, "Not set up": ui.NEUTRAL}
CTB_ORDER = ["Late", "At risk", "Clear by start", "Clear to build", "In build", "Built"]

# Which group and page fixes an engine alert, by its area
AREA_GROUP = {"Clear to build": "ctb", "Suppliers": "supply", "Contract manufacturers": "supply", "Supply risk": "supply",
              "Inventory": "inventory", "Project financials": "money", "Cost": "improve", "Value stream": "improve",
              "Actions": "team"}
AREA_PAGE = {"Clear to build": "parts", "Suppliers": "suppliers", "Contract manufacturers": "cms", "Supply risk": "risk",
             "Inventory": "levers", "Project financials": "fin_project", "Cost": "savings", "Value stream": "vsm",
             "Actions": "actions"}


@dataclass
class Alert:
    text: str
    page: str
    state: dict = field(default_factory=dict)
    severity: str = "Warning"   # Critical / Warning / Info


@dataclass
class Card:
    group: str
    kpi: str
    kpi_label: str
    trend: str
    status: str
    alerts: list[Alert]
    chart: go.Figure | None = None
    chart_title: str = ""


_CHART_KW = {"config": {"displayModeBar": False, "staticPlot": True}, "width": "stretch"}


def _spark(fig: go.Figure, height: int = 118, **kw) -> go.Figure:
    """A small chart for a card: no legend, little margin, light axes."""
    ui.style_fig(fig, height, showlegend=False, **kw)
    fig.update_layout(margin=dict(l=4, r=6, t=6, b=4), font=dict(size=10), bargap=0.25)
    fig.update_xaxes(showgrid=False, tickfont=dict(size=9))
    fig.update_yaxes(tickfont=dict(size=9), nticks=4)
    return fig


def _line_chart(x, y, color: str, target: float | None = None, y2=None) -> go.Figure:
    fig = go.Figure(go.Scatter(x=x, y=y, mode="lines+markers", line=dict(color=color, width=2.2), marker=dict(size=4)))
    if y2 is not None:
        fig.add_scatter(x=x, y=y2, mode="lines", line=dict(color=ui.INK2, width=1.4, dash="dot"))
    if target is not None:
        fig.add_hline(y=target, line=dict(color=ui.INK2, width=1, dash="dot"))
    return _spark(fig)


def _hbar_chart(labels, values, colors) -> go.Figure:
    fig = _spark(go.Figure(go.Bar(y=labels, x=values, orientation="h", marker_color=colors, text=values,
                                  textposition="auto")))
    fig.update_layout(height=34 + 22 * len(labels))
    fig.update_yaxes(autorange="reversed", tickmode="array", tickvals=list(labels), tickfont=dict(size=10))
    fig.update_xaxes(visible=False)
    return fig


def _nan(v) -> bool:
    return v is None or (isinstance(v, float) and np.isnan(v))


def _target(alert, r) -> Alert:
    """The page (and the pick on it) that fixes an engine alert."""
    area, ref = alert.area, str(alert.ref or "")
    page, state = AREA_PAGE.get(area, "alerts"), {}
    pid = ref.split(" ")[0]
    if area == "Clear to build":
        active = set(r.ctb.projects.loc[~r.ctb.projects["ctb_status"].isin(["In build", "Built"]), "project_id"])
        if pid in active:
            page, state = "drill", {"drill_pick": pid}
    elif area == "Project financials" and r.financials is not None and pid in set(r.financials.projects["project_id"]):
        state = {"fin_project": pid}
    elif area == "Contract manufacturers" and ref in set(r.cm.performance["cm_id"]):
        state = {"cm_pick": ref}
    elif area == "Inventory" and ref == "ERP":
        page = "kits"
    return Alert(alert.message, page, state, alert.severity)


def _alerts(r, group: str, n: int = 3) -> list[Alert]:
    """Critical and warning alerts of the group, worst first."""
    al = r.alerts
    if al is None or al.empty:
        return []
    areas = [a for a, g in AREA_GROUP.items() if g == group]
    a = al[al["area"].isin(areas) & al["severity"].isin(["Critical", "Warning"])].copy()
    a["rank"] = a["severity"].map({"Critical": 0, "Warning": 1})
    a["v"] = pd.to_numeric(a["value"], errors="coerce").fillna(0)
    a = a.sort_values(["rank", "v"], ascending=[True, False]).head(n)
    return [_target(x, r) for x in a.itertuples()]


# --------------------------------------------------------------------------- one builder per group
def _ctb(r, S) -> Card:
    pj = r.ctb.projects
    n_open, clear, late, risk = S["projects_open"], S["projects_clear"], S["projects_late"], S["projects_at_risk"]
    status = "Red" if late else ("Amber" if risk else "Green")
    cnt = pj["ctb_status"].value_counts()
    order = [k for k in CTB_ORDER if cnt.get(k, 0)]
    chart = _hbar_chart(order, [int(cnt[k]) for k in order], [ui.STATUS_COLOR.get(k, ui.NEUTRAL) for k in order]) if order else None
    trend = f"{S['shortage_lines']} late or missing part lines ({fmt_money(S['short_value'], r.settings.currency)})"
    return Card("ctb", f"{clear} of {n_open} clear", f"projects clear to build · {late} late · {risk} at risk", trend, status,
                _alerts(r, "ctb"), chart, "Customer projects by material status")


def _supply(r, S) -> Card:
    s = r.settings
    otd, tgt = S["supplier_otd_pct"], s.otd_target_pct
    if _nan(otd):
        return Card("supply", "–", "supplier on-time delivery", "no receipts in this data", "Not set up", _alerts(r, "supply"))
    status = "Green" if otd >= tgt else ("Amber" if otd >= tgt - 10 else "Red")
    if status == "Green" and not _nan(S["cm_otd_pct"]) and S["cm_otd_pct"] < tgt:
        status = "Amber"
    cm = "–" if _nan(S["cm_otd_pct"]) else f"{S['cm_otd_pct']:.0f}%"
    commit = "–" if _nan(S["cm_commit_pct"]) else f"{S['cm_commit_pct']:.0f}%"
    chart = None
    rec = r.suppliers.receipts
    if len(rec):
        m = rec.groupby("month")["on_time"].mean().sort_index().tail(12) * 100
        if len(m) > 1:
            chart = _line_chart(pd.to_datetime(m.index).strftime("%b"), m.values.round(1), nav.GROUP["supply"].color, target=tgt)
    return Card("supply", f"{otd:.0f}%", f"supplier on-time delivery, 12 months (target {tgt:.0f}%)",
                f"CMs on time {cm} · CM commitment {commit}", status, _alerts(r, "supply"), chart,
                f"Supplier on-time delivery by month (%, dotted = {tgt:.0f}% target)")


def _inventory(r, S) -> Card:
    cur = r.settings.currency
    k = r.inventory.kpis
    gap, tgt = k["year_end_gap"], k["year_end_target"]
    levers = k["push_out_value"] + k["excess_value"]
    status = "Green" if gap <= 0 else ("Amber" if levers >= gap else "Red")
    chart = None
    pr = r.inventory.projection
    if len(pr):
        tot = pr.groupby("month")["value"].sum().sort_index().tail(14)
        chart = _line_chart(pd.to_datetime(tot.index).strftime("%b"), (tot.values / 1e6).round(2), nav.GROUP["inventory"].color,
                            target=None if _nan(tgt) else tgt / 1e6)
    cover = f"levers found cover {min(levers / gap, 9.99):.0%} of the gap" if gap > 0 else "on target"
    return Card("inventory", fmt_money(k["year_end"], cur),
                f"year-end landing · {fmt_money(gap, cur)} {'over' if gap > 0 else 'under'} target",
                f"turns {k['turns_year_end']:.1f} vs {k['turns_target']:.1f} target · {cover}", status,
                _alerts(r, "inventory"), chart, "Inventory by month, millions (dotted = year-end target)")


def _money(r, S) -> Card:
    fi = r.financials
    if fi is None:
        return Card("money", "–", "project margin forecast", "add wbs_budget, cost_actuals and billing_milestones",
                    "Not set up", [])
    cur = r.settings.currency
    fade = S["fin_margin_sold_pct"] - S["fin_margin_forecast_pct"]
    status = "Green" if fade <= 0.25 and not S["fin_due_not_invoiced_count"] else (
        "Amber" if fade < r.settings.margin_fade_alert_pts else "Red")
    if S["fin_due_not_invoiced_count"] and status == "Green":
        status = "Amber"
    bm = fi.billing_by_month
    chart = None
    if len(bm) > 1:
        bm = bm.sort_values("month").head(8)
        chart = go.Figure(go.Bar(x=pd.to_datetime(bm["month"]).dt.strftime("%b"), y=(bm["billing_forecast"] / 1e3).round(0),
                                 marker_color=nav.GROUP["money"].color))
        chart.add_scatter(x=pd.to_datetime(bm["month"]).dt.strftime("%b"), y=(bm["billing_planned"] / 1e3).round(0), mode="markers",
                          marker=dict(symbol="line-ew", size=18, line=dict(width=2, color=ui.INK)))
        chart = _spark(chart)
    return Card("money", f"{S['fin_margin_forecast_pct']:.1f}%",
                f"margin forecast · {-fade:+.1f} pts vs {S['fin_margin_sold_pct']:.1f}% sold",
                f"receivables overdue {fmt_money(S['fin_ar_overdue'], cur)} · DSO {S['fin_dso']:.0f} days", status,
                _alerts(r, "money"), chart, "Billing forecast by month, thousands (line = plan)")


def _improve(r, S) -> Card:
    cur = r.settings.currency
    k = r.cost.kpis
    if not k["target"] and not k["projects"]:
        return Card("improve", "–", "savings realized", "add savings_projects and a savings_target", "Not set up",
                    _alerts(r, "improve"))
    realized, due = k["realized"], k["target_to_date"]
    status = "Green" if not k["target"] or realized >= due else ("Amber" if realized >= 0.8 * due else "Red")
    vsm = (f"value stream lead time {S['vsm_lead_time_days']:.0f} days, {S['vsm_va_pct']:.0f}% value-added"
           if not _nan(S.get("vsm_lead_time_days")) and S.get("vsm_lead_time_days") else
           f"weighted pipeline {fmt_money(k['weighted_pipeline'], cur)}")
    bs = r.cost.by_stage
    chart = None
    if len(bs):
        g = nav.GROUP["improve"].color
        chart = go.Figure(go.Bar(x=bs["stage"].str.replace("In implementation", "Implementing"),
                                 y=(bs["annual_savings"] / 1e3).round(0),
                                 marker_color=[g if x == "Realized" else nav.tint(g, .45) for x in bs["stage"]],
                                 text=(bs["annual_savings"] / 1e3).round(0), textposition="auto"))
        chart = _spark(chart)
    label = (f"savings realized · {k['realized_pct_target']:.0f}% of {fmt_money(k['target'], cur)} target"
             if k["target"] else "savings realized")
    return Card("improve", fmt_money(realized, cur), label, vsm, status, _alerts(r, "improve"), chart,
                "Savings pipeline by stage, thousands a year (dark = realized)")


def _team(r, S) -> Card:
    met, n = S["dept_kpis_met"], S["dept_kpis"]
    overdue = S["actions_overdue"]
    share = met / n if n else 1.0
    status = "Green" if share >= 0.8 and not overdue else ("Amber" if share >= 0.5 else "Red")
    mk = r.meetings.kpis
    order = [("Overdue", mk["overdue"], ui.RED), ("Open", mk["open"] - mk["overdue"], nav.GROUP["team"].color),
             ("Done", mk["done"], ui.NEUTRAL)]
    chart = _hbar_chart([o[0] for o in order], [int(o[1]) for o in order], [o[2] for o in order])
    alerts = _alerts(r, "team")
    if not alerts and overdue:
        alerts = [Alert(f"{overdue} action(s) overdue", "actions")]
    return Card("team", f"{met} of {n}", "department KPIs on target", f"{mk['open']} open actions, {overdue} overdue", status,
                alerts, chart, "Action log by status")


# --------------------------------------------------------------------------- drawing
def _alert_button(a: Alert, key: str) -> None:
    icon = ui.SEVERITY_ICON.get(a.severity, "🔵")
    with st.container(key=f"sfalert_{a.severity}_{key}"):
        if st.button(f"{icon} {a.text}", key=key, help=f"Open {nav.PAGE[a.page].title}", type="tertiary"):
            nav.go(a.page, **a.state)


def _draw(card: Card, pages: dict) -> None:
    g = nav.GROUP[card.group]
    color = STATUS_COLOR[card.status]
    with st.container(border=True):
        st.markdown(
            f"<div class='sf-card' style='border-top-color:{g.color}'>"
            f"<span class='sf-badge' style='background:{color}'>{card.status}</span>"
            f"<div class='t' style='color:{g.color}'>{g.title}</div><div class='q'>{g.question}</div>"
            f"<div class='k' style='color:{color if card.status in ('Red', 'Amber') else ui.INK}'>{card.kpi}</div>"
            f"<div class='kl'>{card.kpi_label}</div>"
            f"<div class='tr'>{card.trend or '&nbsp;'}</div></div>",
            unsafe_allow_html=True,
        )
        if card.chart is not None:
            st.caption(card.chart_title)
            st.plotly_chart(card.chart, key=f"home_chart_{card.group}", **_CHART_KW)
        for i, a in enumerate(card.alerts):
            _alert_button(a, f"home_{card.group}_{i}")
        if not card.alerts and card.status != "Not set up":
            st.caption("✓ Nothing open")
        first = nav.pages_in(card.group)[0]
        st.page_link(pages[first.key], label=f"Open {g.title.split('· ')[-1]}", icon=":material/arrow_forward:")


def _top_alerts(cards: list[Card]) -> None:
    """The last slot: the worst open item of each group, worst first."""
    with st.container(border=True):
        st.markdown(f"<div class='sf-card' style='border-top-color:{ui.RED}'><div class='t' style='color:{ui.RED}'>"
                    "Top alerts today</div><div class='q'>The most urgent item of each group, worst first.</div></div>",
                    unsafe_allow_html=True)
        rank = {"Critical": 0, "Warning": 1, "Info": 2}
        top = sorted(((rank.get(c.alerts[0].severity, 2), i, c) for i, c in enumerate(cards) if c.alerts),
                     key=lambda t: (t[0], t[1]))
        if not top:
            st.caption("✓ Nothing open in any group")
        for _, _, c in top:
            st.markdown(f"<span class='sf-chip' style='background:{nav.GROUP[c.group].color};font-size:.68rem'>"
                        f"{nav.GROUP[c.group].title}</span>", unsafe_allow_html=True)
            _alert_button(c.alerts[0], f"home_top_{c.group}")


def render(*, r, S: dict, pages: dict, glance=None, more=None) -> None:
    ss = st.session_state
    if not ss.get("home_guide_hidden"):
        with st.container(border=True):
            c1, c2 = st.columns([12, 1.4])
            c1.markdown("**How this app is organized.** The sidebar follows a materials manager's week: get every project "
                        "clear to build, keep suppliers delivering, land inventory on target, protect project margin and "
                        "cash, improve, and run the team routines. Each group answers one question:")
            if c2.button("Got it", key="home_guide_hide"):
                ss["home_guide_hidden"] = True
                st.rerun()
            cols = st.columns(3)
            for i, g in enumerate(nav.GROUPS):
                cols[i % 3].markdown(f"**{g.title}**  \n<span style='font-size:.85rem;color:{ui.INK2}'>{g.question}</span>",
                                     unsafe_allow_html=True)
            st.caption("The data source and the what-if sit in the bar at the top and apply to every page. "
                       "Every alert opens the page that fixes it, and every page ends with links to the pages you usually "
                       "open next.")

    if glance is not None:
        nav.section("Plan at a glance")
        glance()
    nav.section("The six areas")
    cards = [_ctb(r, S), _supply(r, S), _inventory(r, S), _money(r, S), _improve(r, S), _team(r, S)]
    for row in (cards[:4], cards[4:]):
        cols = st.columns(4 if len(row) == 4 else [1, 1, 2])   # second row: two cards, then Top alerts across two slots
        for col, card in zip(cols, row, strict=False):
            with col:
                _draw(card, pages)
        if len(row) == 2:
            with cols[2]:
                _top_alerts(cards)
    if more is not None:
        with st.expander("More headline numbers"):
            more()
    if ss.get("home_guide_hidden"):
        with st.expander("Show the guide again"):
            if st.button("Show the guide", key="home_guide_show"):
                ss["home_guide_hidden"] = False
                st.rerun()
