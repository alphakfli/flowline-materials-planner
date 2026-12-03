"""Navigation by objective: six groups, each answering one question a materials manager asks, plus Settings & Data.

The sidebar reads like a materials manager's week: can every project build, will supply deliver, where will inventory
land, are the projects making their money, what are we improving, is the team acting on the right things. Every page
belongs to exactly one group. Pages are registered here (key, title, group, icon, URL) and the app binds each key to the
function that draws it; the sidebar, the page header and the "Related" line all come from this registry, so a page
added here shows up everywhere at once.

Same pattern, CSS hooks and palette as ShopFloor Planner's app/navigation.py (see its UI and UX design guide).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import streamlit as st


@dataclass(frozen=True)
class Group:
    key: str
    title: str
    question: str
    icon: str
    color: str = "#4A5568"   # the group's colour: sidebar heading, page buttons, Home card stripe


@dataclass(frozen=True)
class PageDef:
    key: str
    title: str
    group: str        # Group.key, or "" for Home
    icon: str
    url: str
    replaces: str = ""   # the tab (and section) it came from


GROUPS: tuple[Group, ...] = (
    Group("ctb", "1 · Clear to build", "Can every customer project build and ship on time?", ":material/fact_check:",
          "#1F4E79"),
    Group("supply", "2 · Suppliers & CMs", "Will suppliers and contract manufacturers deliver on time?",
          ":material/local_shipping:", "#3E5C7E"),
    Group("inventory", "3 · Inventory & cash", "Will inventory land on target at year end?", ":material/inventory_2:",
          "#2D6A73"),
    Group("money", "4 · Project money", "Are projects keeping their margin and turning it into cash?",
          ":material/payments:", "#7A6648"),
    Group("improve", "5 · Improve", "What are we making cheaper and faster, and by how much?", ":material/trending_up:",
          "#3B6B5C"),
    Group("team", "6 · Team & routines", "Is the team on target, and acting on the right things?", ":material/groups:",
          "#5E5A7A"),
    Group("settings", "Settings & Data", "Data source, data check, imports and exports.", ":material/settings:", "#4A5568"),
)
GROUP = {g.key: g for g in GROUPS}

PAGES: tuple[PageDef, ...] = (
    PageDef("home", "Home", "", ":material/home:", "home", "Overview"),
    # 1 Clear to build
    PageDef("ctb", "Check clear to build", "ctb", ":material/view_timeline:", "clear-to-build",
            "Clear to build › projects + ShopFloor Planner schedule"),
    PageDef("drill", "Drill into a project", "ctb", ":material/account_tree:", "project-bom", "Clear to build › drill-down"),
    PageDef("parts", "Chase late parts", "ctb", ":material/running_with_errors:", "late-parts",
            "Clear to build › late and missing, long-lead"),
    PageDef("kits", "Kit the next builds", "ctb", ":material/inventory:", "kits-and-erp",
            "Clear to build › kits short, materials ERP items"),
    # 2 Suppliers & CMs
    PageDef("suppliers", "Supplier scorecard", "supply", ":material/star_rate:", "suppliers", "Suppliers"),
    PageDef("cms", "Contract manufacturers", "supply", ":material/precision_manufacturing:", "contract-manufacturers",
            "Contract manufacturers"),
    PageDef("risk", "Manage supply risk", "supply", ":material/shield:", "supply-risk", "Supply risk"),
    # 3 Inventory & cash
    PageDef("inventory", "Project inventory", "inventory", ":material/stacked_bar_chart:", "inventory",
            "Inventory & working capital › projection and landing"),
    PageDef("levers", "Pull year-end levers", "inventory", ":material/tune:", "year-end-levers",
            "Inventory & working capital › bridge, levers, PO exceptions, excess"),
    # 4 Project money
    PageDef("fin", "Margin & cash", "money", ":material/account_balance:", "margin-and-cash",
            "Project financials › portfolio"),
    PageDef("fin_project", "Review a project", "money", ":material/request_quote:", "project-review",
            "Project financials › drill-down"),
    PageDef("fin_changes", "Change orders & submittals", "money", ":material/description:", "change-orders",
            "Project financials › change orders and submittals"),
    # 5 Improve
    PageDef("savings", "Track savings", "improve", ":material/savings:", "cost-reduction", "Cost reduction"),
    PageDef("vsm", "Map the value stream", "improve", ":material/route:", "value-stream", "Value stream"),
    # 6 Team & routines
    PageDef("kpis", "Team KPIs", "team", ":material/leaderboard:", "team-kpis", "Team & KPIs"),
    PageDef("meeting", "Run the weekly meeting", "team", ":material/event_note:", "weekly-meeting",
            "Meetings & actions › agenda"),
    PageDef("actions", "Action log", "team", ":material/checklist:", "action-log", "Meetings & actions › action log"),
    PageDef("alerts", "Review alerts", "team", ":material/notifications:", "alerts", "Alerts"),
    # Settings & Data
    PageDef("exports", "Import & export", "settings", ":material/download:", "import-export",
            "Data & exports › exports and hand-off"),
    PageDef("data", "Check the data", "settings", ":material/rule:", "check-data", "Data & exports › data check, tables"),
)
PAGE = {p.key: p for p in PAGES}

# The two or three pages a user usually opens next, so the groups read as one connected flow
RELATED: dict[str, tuple[str, ...]] = {
    "home": ("ctb", "levers", "alerts"),
    "ctb": ("drill", "parts", "kits"),
    "drill": ("parts", "suppliers", "fin_project"),
    "parts": ("suppliers", "kits", "meeting"),
    "kits": ("parts", "exports", "ctb"),
    "suppliers": ("risk", "parts", "savings"),
    "cms": ("risk", "ctb", "meeting"),
    "risk": ("suppliers", "cms", "actions"),
    "inventory": ("levers", "vsm", "kpis"),
    "levers": ("inventory", "suppliers", "actions"),
    "fin": ("fin_project", "fin_changes", "ctb"),
    "fin_project": ("fin", "drill", "fin_changes"),
    "fin_changes": ("fin_project", "risk", "actions"),
    "savings": ("suppliers", "levers", "kpis"),
    "vsm": ("inventory", "levers", "savings"),
    "kpis": ("meeting", "actions", "alerts"),
    "meeting": ("actions", "alerts", "exports"),
    "actions": ("meeting", "alerts", "kpis"),
    "alerts": ("actions", "ctb", "suppliers"),
    "exports": ("data", "kits", "meeting"),
    "data": ("exports", "home"),
}

GOTO = "_nav_goto"   # session key: a page key to open on the next run (Home links, tests)
PENDING = "_nav_state"   # session key: filters to set before any widget is drawn on the next run


def pages_in(group: str) -> list[PageDef]:
    return [p for p in PAGES if p.group == group]


def go(key: str, **state) -> None:
    """Open page ``key`` on the next run, with ``state`` set first (the filters the target page should start with).

    The state is applied at the top of the next run, before any widget exists, because a widget's value cannot be
    changed once the widget has been drawn in the current run.
    """
    st.session_state[PENDING] = state
    st.session_state[GOTO] = key
    st.rerun()


def apply_pending() -> None:
    st.session_state.update(st.session_state.pop(PENDING, {}))


def tint(color: str, alpha: float) -> str:
    """``color`` (#RRGGBB) mixed with white: a light background in the same hue."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#{:02X}{:02X}{:02X}".format(*(round(255 - (255 - c) * alpha) for c in (r, g, b)))


def sidebar_nav(pages: dict, current: str) -> None:
    """Home, then one coloured, collapsible heading per group; the current group is open and the current page marked."""
    cur_group = PAGE[current].group if current in PAGE else ""
    with st.container(key="sfnav_home" + ("_cur" if current == "home" else "")):
        st.page_link(pages["home"], label="Home", icon=PAGE["home"].icon)
    for g in GROUPS:
        with st.container(key=f"sfnav_{g.key}"), st.expander(g.title, expanded=g.key == cur_group, icon=g.icon):
            st.caption(g.question)
            for p in pages_in(g.key):
                with st.container(key=f"sfpg_{p.key}" + ("_cur" if p.key == current else "")):
                    st.page_link(pages[p.key], label=p.title, icon=p.icon)


def header(current: str, company: str, as_of, scenario: str, extras: list[str] | None = None, suite: str = "") -> None:
    """Breadcrumb (group), the page title, one context line and the suite line."""
    p = PAGE[current]
    if p.group:
        g = GROUP[p.group]
        st.markdown(f'<div class="sf-crumb"><span class="sf-chip" style="background:{g.color}">{g.title}</span>'
                    f'&nbsp; <i>{g.question}</i></div>', unsafe_allow_html=True)
    st.title(p.title if p.key != "home" else "FlowLine Materials Planner")
    parts = [f"**{company}**", f"as of {pd.Timestamp(as_of):%a %d %b %Y}", *[e for e in (extras or []) if e], f"**{scenario}**"]
    st.caption(" · ".join(parts))
    if suite:
        st.markdown(f'<div class="suite-bar"><b>Material planning</b> · Material: FlowLine Materials Planner · Capacity and '
                    f'floor: ShopFloor Planner · {suite}</div>', unsafe_allow_html=True)


def related(pages: dict, current: str) -> None:
    keys = RELATED.get(current, ())
    if not keys:
        return
    st.divider()
    cols = st.columns([0.6] + [1.0] * len(keys) + [max(0.1, 3.0 - len(keys))])
    cols[0].markdown('<div class="sf-related">Related</div>', unsafe_allow_html=True)
    for c, k in zip(cols[1:], keys, strict=False):
        c.page_link(pages[k], label=PAGE[k].title, icon=PAGE[k].icon)


def section(text: str) -> None:
    """A section heading inside a page (1.05 rem bold navy)."""
    st.markdown(f"<div class='sf-h'>{text}</div>", unsafe_allow_html=True)


_BASE_CSS = """
.stMainBlockContainer{padding-top:1.1rem}
.sf-crumb{font-size:.8rem;color:#5B6770;margin-bottom:-.4rem;padding-top:.5rem}
.sf-chip{display:inline-block;color:#FFFFFF;font-weight:700;border-radius:10px;padding:1px 10px;font-style:normal}
.sf-related{font-size:.85rem;color:#5B6770;padding-top:.45rem;font-weight:600}
.sf-card{border-top:5px solid #A0AEC0;border-radius:4px;padding:8px 2px 4px 2px;margin-top:-6px}
.sf-card .t{font-weight:700;font-size:.95rem}
.sf-card .q{font-size:.76rem;color:#5B6770;min-height:2.1em}
.sf-card .k{font-size:1.45rem;font-weight:700;margin:4px 0 0 0;color:#16212B}
.sf-card .kl{font-size:.78rem;color:#5B6770}
.sf-card .tr{font-size:.8rem;margin-top:4px}
.sf-badge{display:inline-block;font-size:.72rem;font-weight:700;border-radius:10px;padding:1px 8px;color:#FFFFFF;float:right}
.sf-h{font-size:1.05rem;font-weight:700;color:#1F3A5F;margin:.4rem 0 .2rem 0}
.stMainBlockContainer h3{color:#1F3A5F;font-size:1.15rem}

/* top bar: data source, company, what-if */
.st-key-sf_topbar{background:#1F3A5F;border-radius:8px;padding:12px 12px 8px 12px;gap:0}
.st-key-sf_topbar [data-testid="stHorizontalBlock"]{align-items:center;gap:.6rem}
.st-key-sf_topbar [data-testid="stElementContainer"]{margin-bottom:0}
.st-key-sf_topbar .sf-tb-label{color:#C9D6E5;font-size:.72rem;font-weight:700;text-transform:uppercase;letter-spacing:.04em;
  line-height:1;margin:0 0 2px 2px}
.st-key-sf_topbar .sf-tb-text{color:#FFFFFF;font-size:.9rem;font-weight:600;padding:6px 2px}
.st-key-sf_topbar [data-testid="stPageLink-NavLink"]{background:#FFFFFF22;border:1px solid #FFFFFF55}
.st-key-sf_topbar [data-testid="stPageLink-NavLink"] p,.st-key-sf_topbar [data-testid="stPageLink-NavLink"] span{color:#FFFFFF}
.st-key-sf_topbar [data-testid="stCaptionContainer"]{color:#E2E8F0}
.st-key-sf_topbar [data-testid="stPopover"] button{background:#FFFFFF;border:1px solid #FFFFFF;width:100%;justify-content:flex-start}

/* everything clickable in the page looks like a button */
.stMainBlockContainer [data-testid="stPageLink-NavLink"]{background:#F4F6F9;border:1px solid #AAB7C6;border-radius:6px;
  padding:4px 12px;margin:2px 0}
.stMainBlockContainer [data-testid="stPageLink-NavLink"]:hover{background:#E4E9F0;border-color:#1F3A5F}
.stMainBlockContainer [data-testid="stPageLink-NavLink"] p{font-weight:600;color:#1F3A5F}
.stMainBlockContainer button[data-testid="stBaseButton-secondary"],
.stMainBlockContainer [data-testid="stDownloadButton"] button{background:#EEF2F7;border:1px solid #9FB3CB;font-weight:600}
.stMainBlockContainer button[data-testid="stBaseButton-secondary"]:hover,
.stMainBlockContainer [data-testid="stDownloadButton"] button:hover{background:#DCE6F2;border-color:#1F3A5F}
.stMainBlockContainer button[data-testid="stBaseButton-tertiary"]{justify-content:flex-start;text-align:left;width:100%;
  background:#F1F4F8;border:1px solid #D5DDE6;border-left:4px solid #1F4E79;border-radius:4px;padding:3px 8px;min-height:1.8rem}
.stMainBlockContainer button[data-testid="stBaseButton-tertiary"]:hover{background:#E2E8F0}
.stMainBlockContainer button[data-testid="stBaseButton-tertiary"] div{justify-content:flex-start;text-align:left}
.stMainBlockContainer button[data-testid="stBaseButton-tertiary"] p{text-align:left;font-size:.84rem;color:#16212B}
[class*="st-key-sfalert_Critical"] button[data-testid="stBaseButton-tertiary"]{background:#FDECEC;border-color:#F3C1C1;
  border-left-color:#C53030}
[class*="st-key-sfalert_Warning"] button[data-testid="stBaseButton-tertiary"]{background:#FDF3E3;border-color:#F0D9B0;
  border-left-color:#C9861A}
[class*="st-key-sfalert_Info"] button[data-testid="stBaseButton-tertiary"]{background:#EEF2F6;border-color:#D3DEEA;
  border-left-color:#2B6CB0}
.stMainBlockContainer [data-testid="stExpander"] summary{background:#F1F4F8;border-radius:6px}
.stMainBlockContainer [data-testid="stExpander"] summary:hover{background:#E2E8F0}
.stMainBlockContainer button[data-baseweb="tab"]{background:#EEF2F7;border-radius:8px 8px 0 0;padding:4px 14px;margin-right:4px}
.stMainBlockContainer button[data-baseweb="tab"][aria-selected="true"]{background:#1F3A5F}
.stMainBlockContainer button[data-baseweb="tab"][aria-selected="true"] p{color:#FFFFFF;font-weight:700}

/* plan at a glance tiles */
[class*="st-key-glance_"]{border-radius:8px;padding:6px 10px 4px 10px;border-left:6px solid #A0AEC0;background:#F1F4F8}
[class*="st-key-glance_"] [data-testid="stMetric"]{background:transparent;border:none;box-shadow:none;padding:0}
[class*="st-key-glance_Green"]{background:#E6F4EA;border-left-color:#1E8449}
[class*="st-key-glance_Amber"]{background:#FDF3E3;border-left-color:#C9861A}
[class*="st-key-glance_Red"]{background:#FDECEC;border-left-color:#C53030}
[class*="st-key-glance_Info"]{background:#EEF2F6;border-left-color:#4F6475}

/* sidebar: one colour per group */
section[data-testid="stSidebar"] div[data-testid="stExpander"] details{border:none}
section[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"]{border-radius:6px;padding:2px 8px;margin:1px 0}
section[data-testid="stSidebar"] [class*="st-key-sfnav_home"] [data-testid="stPageLink-NavLink"]{background:#1F3A5F}
section[data-testid="stSidebar"] [class*="st-key-sfnav_home"] [data-testid="stPageLink-NavLink"] p,
section[data-testid="stSidebar"] [class*="st-key-sfnav_home"] [data-testid="stPageLink-NavLink"] span{color:#FFFFFF;font-weight:700}
"""


def _group_css() -> str:
    rows = []
    for g in GROUPS:
        k, c = g.key, g.color
        rows.append(
            f".st-key-sfnav_{k} summary{{background:{tint(c, .09)};border-left:4px solid {c};border-radius:4px}}"
            f".st-key-sfnav_{k} summary:hover{{background:{tint(c, .18)}}}"
            f".st-key-sfnav_{k} summary p{{font-weight:700;color:{c}}}"
            f".st-key-sfnav_{k} summary [data-testid='stIconMaterial']{{color:{c}}}"
            f".st-key-sfnav_{k} [data-testid='stPageLink-NavLink']{{background:#FFFFFF;border:1px solid {tint(c, .2)}}}"
            f".st-key-sfnav_{k} [data-testid='stPageLink-NavLink']:hover{{background:{tint(c, .12)};border-color:{c}}}"
        )
        for p in pages_in(k):
            rows.append(f".st-key-sfpg_{p.key}_cur [data-testid='stPageLink-NavLink']{{background:{c};border-color:{c}}}"
                        f".st-key-sfpg_{p.key}_cur [data-testid='stPageLink-NavLink'] p,"
                        f".st-key-sfpg_{p.key}_cur [data-testid='stPageLink-NavLink'] span{{color:#FFFFFF;font-weight:700}}")
    return "\n".join(rows)


CSS = "<style>" + _BASE_CSS + _group_css() + "</style>"


def apply_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
