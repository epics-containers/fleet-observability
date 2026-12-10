"""Check the dashboard JSON files that Grafana loads from chart/dashboards/.

Grafana skips a dashboard it cannot load without failing the deploy, so
catch the usual hand-editing mistakes here: invalid JSON, a duplicate
dashboard uid, duplicate panel ids, and a data source other than the
chart's one (uid "fleet").
"""

import json
import sys
from collections import Counter
from pathlib import Path

DATASOURCE_UID = "fleet"


def panels(panel_list):
    for panel in panel_list:
        yield panel
        yield from panels(panel.get("panels", []))


def datasource_uids(node):
    if isinstance(node, dict):
        ds = node.get("datasource")
        if isinstance(ds, dict):
            yield ds.get("uid")
        elif isinstance(ds, str):
            yield ds
        for value in node.values():
            yield from datasource_uids(value)
    elif isinstance(node, list):
        for value in node:
            yield from datasource_uids(value)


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
        uids[dashboard.get("uid")] += 1
        ids = Counter(p.get("id") for p in panels(dashboard.get("panels", [])))
        for panel_id, count in ids.items():
            if panel_id is None or count > 1:
                errors.append(f"{path}: panel id {panel_id} used {count} times")
        for uid in set(datasource_uids(dashboard)) - {DATASOURCE_UID}:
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
