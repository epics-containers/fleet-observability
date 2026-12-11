"""Check the dashboard JSON files that Grafana loads from chart/dashboards/.

Grafana skips a dashboard it cannot load without failing the deploy, so
catch the usual hand-editing mistakes here: invalid JSON, a duplicate
dashboard uid, duplicate panel ids, and a data source other than the
chart's one (uid "fleet"). A file is either a classic (v1) dashboard or a
v2 Dashboard resource ({"apiVersion": "dashboard.grafana.app/v2", ...});
in a v2 one every panel the layout places must exist and be placed once,
and the hidden `issues` variable must repeat the Issues table's query.
"""

import json
import sys
from collections import Counter
from pathlib import Path

DATASOURCE_UID = "fleet"
# Grafana's built-in annotations, which v2 dashboards list explicitly.
BUILTIN_DATASOURCES = {"-- Grafana --"}
V2_API_VERSION = "dashboard.grafana.app/v2"


def panels(panel_list):
    for panel in panel_list:
        yield panel
        yield from panels(panel.get("panels", []))


def datasource_uids(node):
    if isinstance(node, dict):
        ds = node.get("datasource")
        if isinstance(ds, dict):
            # v1 references a data source by uid, v2 by name (the uid too).
            yield ds.get("uid", ds.get("name"))
        elif isinstance(ds, str):
            yield ds
        for value in node.values():
            yield from datasource_uids(value)
    elif isinstance(node, list):
        for value in node:
            yield from datasource_uids(value)


def layout_refs(node):
    """Panel names placed by a v2 layout (ElementReference kinds)."""
    if isinstance(node, dict):
        if node.get("kind") == "ElementReference":
            yield node.get("name")
        for value in node.values():
            yield from layout_refs(value)
    elif isinstance(node, list):
        for value in node:
            yield from layout_refs(value)


def check_v2(path, dashboard, errors):
    """Check a v2 Dashboard resource; return its uid and panel ids."""
    if dashboard.get("apiVersion") != V2_API_VERSION or dashboard.get("kind") != "Dashboard":
        errors.append(f"{path}: expected apiVersion {V2_API_VERSION} and kind Dashboard")
    spec = dashboard.get("spec", {})
    elements = spec.get("elements", {})
    refs = Counter(layout_refs(spec.get("layout")))
    for name in set(elements) | set(refs):
        if name not in elements:
            errors.append(f"{path}: layout places {name!r}, which is not in elements")
        elif refs[name] != 1:
            errors.append(f"{path}: element {name!r} placed {refs[name]} times")
    # The hidden `issues` variable, which hides the Issues row, repeats the table's query.
    tables = [e["spec"] for e in elements.values() if e["spec"].get("title") == "Issues"]
    wanted = ["query_result(count(" + q["spec"]["query"]["spec"]["expr"].replace("\n", " ") + "))"
              for t in tables for q in t["data"]["spec"]["queries"]]
    for var in spec.get("variables", []):
        if var["spec"]["name"] == "issues" and [var["spec"]["query"]["spec"]["query"]] != wanted:
            errors.append(f"{path}: the issues variable's query differs from the Issues table's")
    ids = [e.get("spec", {}).get("id") for e in elements.values()]
    return dashboard.get("metadata", {}).get("name"), ids


def main() -> int:
    errors = []
    uids = Counter()
    files = sorted(Path("chart/dashboards").glob("*.json"))
    if not files:
        errors.append("no dashboards found in chart/dashboards")
    for path in files:
        try:
            dashboard = json.loads(path.read_text())
        except json.JSONDecodeError as e:
            errors.append(f"{path}: invalid JSON: {e}")
            continue
        if "apiVersion" in dashboard:
            uid, panel_ids = check_v2(path, dashboard, errors)
        else:
            uid = dashboard.get("uid")
            panel_ids = [p.get("id") for p in panels(dashboard.get("panels", []))]
        uids[uid] += 1
        ids = Counter(panel_ids)
        for panel_id, count in ids.items():
            if panel_id is None or count > 1:
                errors.append(f"{path}: panel id {panel_id} used {count} times")
        for uid in set(datasource_uids(dashboard)) - {DATASOURCE_UID} - BUILTIN_DATASOURCES:
            errors.append(f"{path}: data source {uid!r}, expected {DATASOURCE_UID!r}")
    for uid, count in uids.items():
        if uid is None or count > 1:
            errors.append(f"dashboard uid {uid!r} used by {count} files")
    for error in errors:
        print(error)
    print(f"checked {len(files)} dashboards: {len(errors)} problems")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
