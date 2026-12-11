# fleet-observability

A central Grafana, and a central metrics store behind it, covering every DLS
beamline cluster. Use it for dashboards that compare beamlines side by side,
such as which blueapi version each beamline runs, and how often it restarts.

## How it works

```
k8s-i22-prometheus ─┐
k8s-b01-1-prometheus├─ /federate (filtered) ──▶ VictoriaMetrics ──▶ Grafana
argus-prometheus ───┘   every 60 s, +cluster label   (90 days)       (anonymous Viewer)
```

- Each cluster already runs kube-prometheus-stack. Its Prometheus answers
  `/federate` without auth, so the central store copies a small, filtered
  set of series from each one. The cluster owners don't need to change
  anything.
- `chart/values.yaml` sets which clusters are federated and which series are
  copied (`federation.match`). Every series gets a `cluster` label.
- Dashboards are JSON files in `chart/dashboards/`. They go into one
  ConfigMap that Grafana mounts and loads as files, so a dashboard change is
  a PR. Fleet workloads is a classic dashboard. Beamline overview is a v2
  dashboard resource (`apiVersion: dashboard.grafana.app/v2`), because only
  v2 can hide a row. The Issues table's query is repeated in the hidden
  `issues` variable that decides whether the row shows: keep the two the
  same. The dashboard is `editable: false`, so click
  "Make editable" in Grafana first, edit it, then use
  Export > "V2 Resource" (or copy the JSON from the save dialog) and paste
  it into the file. Keep only `name` under `metadata`, and put back the
  `__FLEET_GROUPS__` and `__ARGOCD_URL__` placeholders.
- The chart is an umbrella over the upstream `grafana` (grafana-community),
  `victoria-metrics-single` and `prometheus-json-exporter` charts, plus a
  small nginx (`templates/blueapi-cache.yaml`), deployed by `argocd/application.yaml` to argus,
  into the `argocd-monitor` namespace and ArgoCD project.

## Dashboards

Every dashboard has a **Group** filter (one or more science groups, from
`groups` in `chart/values.yaml`, copied from argocd-monitor's group list).
The graphs follow the dashboard time picker (default: the last 24h). The
tables and tiles show the state at the end of the picker's range: now, by
default, or a past moment if you pick an absolute range. Restarts (24h)
is always the 24h before that point.

- **Beamline overview**: one at-a-glance page of problems for a team's
  beamlines. Health tiles show the number of open issues per beamline. The
  Issues table lists only what is wrong: IOCs down, pods
  Pending/Failed/Unknown or not ready, restarts in the last hour, worker
  nodes not ready, cordoned or over 90% CPU or memory or 85% disk, and
  clusters the store can't reach. When nothing is wrong the Issues row
  disappears, leaving no gap. Below that come collapsed rows for the
  full IOC list and the worker nodes, the Node CPU and memory graphs, the
  Beamline trends graphs (IOCs down, PersistentVolumeClaim usage), then
  collapsed rows for node disk and load and node network (in, out and
  dropped packets). IOCs are the StatefulSets whose names follow the DLS device naming
  pattern (`bl22i-mo-panda-01`).
- **Fleet workloads**: the pods part of argocd-monitor's /blueapi view.
  A Versions bar chart counts the pods on each image tag, so old or dev
  builds stand out. The Pods table has one row per pod, problems first:
  beamline, version, status (Running, Not ready, or the pod phase),
  restarts in 24h and in total, workload, pod and container. Click a pod
  to open it in ArgoCD. A row below graphs restarts per hour for each pod.
  argocd-monitor's scratch git columns are on the **blueapi** dashboard,
  linked at the top. The Workload and Container
  dropdowns default to blueapi (`.*-blueapi`, `blueapi`). All means no
  filter, and a regex can be typed, so it works for any team's services.
  Changing the Group or Beamline filter can reset a typed regex to the
  first option in the list.
- **blueapi**: the scratch repos part of argocd-monitor's /blueapi view.
  The Beamlines table has a row for every beamline running blueapi: its
  version, whether its scratch endpoint is Open (answers without a login;
  Open with Repos `-` means the reply wasn't the expected JSON), Not open
  (a login is required, no ingress, or blueapi down; re-checked every 6
  hours) or `-` (not probed), and, where open, the number of scratch repos
  and dirty ones. Click a beamline for its pods in Fleet workloads. The
  Scratch repos table has one row per repo on open beamlines: branch (or
  commit when detached), clean or dirty (tracked files only), and remote.
  A collapsed History row shows branch switches and dirty spells over
  time.

## Adding data

- **More Kubernetes series**: add them to `federation.match`.
- **A service's own metrics**: the service exposes `/metrics`, and its
  cluster's Prometheus scrapes it (a ServiceMonitor). Then add a match for
  its series. `blueapi_.+` is already matched, but blueapi has no metrics
  yet. Its first ones are pushed over OTLP, not scraped, so they will not
  arrive through federation without collector work.
- **A blueapi scratch area**: every known `<bl>-blueapi` host is already
  in `blueapi.targets`; add a new beamline there with its namespace. The
  `blueapi` scrape job reads each one's
  `/api/v1/python_environment?source=scratch` every 5 minutes through an
  nginx cache (`templates/blueapi-cache.yaml`) and prometheus-json-exporter
  (module `blueapi` in `chart/values.yaml`). The cache keeps failed probes
  for 6 hours, so closed hosts are asked about 4 times a day. A beamline
  turns Open by itself once its endpoint answers without a login: a
  blueapi release with blueapi#1829, and where oauth2-proxy is in front, a
  skip rule for that route. `user:token@` is stripped from remotes before
  storage, for beamlines on older blueapi.

## Local check

```
helm repo add grafana-community https://grafana-community.github.io/helm-charts
helm repo add victoriametrics https://victoriametrics.github.io/helm-charts
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm dependency build chart
helm template test chart
python3 .github/check_dashboards.py
```

CI runs the same on every PR. Dashboard queries can only be tested from
inside the DLS network; the `dls-cluster-metrics` skill in `.claude/skills/`
says how.

### Test copy

To try a branch on real data before merging, install a second release,
`fleet-test`, beside production in argocd-monitor on argus.
`chart/values-test.yaml` renames everything with a `fleet-test` prefix,
federates only argus and pollux, keeps 7 days, and has no ingress:

```
helm repo add grafana-community https://grafana-community.github.io/helm-charts
helm repo add victoriametrics https://victoriametrics.github.io/helm-charts
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm dependency build chart
helm upgrade --install fleet-test chart -f chart/values-test.yaml -n argocd-monitor
kubectl -n argocd-monitor port-forward svc/fleet-test-grafana 3000:80   # http://localhost:3000
helm uninstall fleet-test -n argocd-monitor
kubectl -n argocd-monitor delete pvc server-volume-fleet-test-vm-0
```
