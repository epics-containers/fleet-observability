# fleet-observability

A central Grafana covering every DLS beamline cluster. Use it for dashboards
that compare beamlines side by side, such as which blueapi version each
beamline runs, and how often it restarts.

## How it works

```
k8s-i22-prometheus ─┐
k8s-b01-1-prometheus├─ Thanos sidecars ──▶ DLS Thanos query ──▶ Grafana
...                 ┘                      k8s-beamlines-thanos  (anonymous Viewer)
```

- The data comes from DLS's existing Thanos,
  https://k8s-beamlines-thanos.diamond.ac.uk, which already queries every
  beamline cluster's Prometheus and keeps long-term history. Every series
  carries a `prometheus_beamline` label naming its cluster. This chart runs
  no metrics store of its own. pollux and argus are not in that Thanos, so
  p46-p49 and t11 (hosted there) do not appear, and nor does the accelerator
  (acastus).
- Dashboards are JSON files in `chart/dashboards/`. They go into one
  ConfigMap that Grafana mounts and loads as files, so a dashboard change is
  a PR.
- The chart is an umbrella over the upstream `grafana` (grafana-community)
  chart, deployed by `argocd/application.yaml` to argus, into the
  `argocd-monitor` namespace and ArgoCD project.

## Dashboards

Both dashboards have a **Group** filter (one or more science groups, from
`groups` in `chart/values.yaml`, copied from argocd-monitor's group list).

- **Beamline overview**: one at-a-glance page of problems for a team's
  beamlines. Health tiles show the number of open issues per beamline. The
  Issues table lists only what is wrong: IOCs down, pods
  Pending/Failed/Unknown or not ready, restarts in the last hour, worker
  nodes not ready, cordoned or over 90% CPU or memory or 85% disk, and
  clusters Thanos can't reach. Collapsed rows hold the full IOC list,
  the worker nodes and the CPU/memory trends. The **Trend range** dropdown
  (1h to 30d, default 24h) sets the time span of the Node trends graphs
  only. IOCs are the StatefulSets whose names follow the DLS device naming
  pattern (`bl22i-mo-panda-01`).
- **Fleet workloads**: one row per pod for workloads matching a regex
  (default `.*-blueapi`), with cluster, namespace, version (image tag),
  status and restarts, plus restart history and a table of which clusters
  Thanos can reach.
  Change the Workload and Container boxes to use it for any team's services.

## Adding data

Anything a beamline cluster's Prometheus scrapes is already in Thanos, so a
dashboard can use it straight away. For a service's own metrics, the service
exposes `/metrics` and its cluster's Prometheus scrapes it (a
ServiceMonitor).

## Local check

```
helm dependency build chart
helm template test chart
```
