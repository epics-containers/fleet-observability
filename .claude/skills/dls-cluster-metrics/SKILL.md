---
name: dls-cluster-metrics
description: Where DLS Kubernetes cluster metrics live and how to query them - DLS's Thanos, each cluster's own Prometheus, and this repo's federated store - plus which clusters host which beamline namespaces, the useful series and their labels, and how to test a dashboard query before shipping it. Use when writing or debugging a PromQL query or dashboard in this repo, when asked which metrics exist for a beamline, node, IOC or service, or when a beamline seems to be missing from the data.
---

# DLS cluster metrics

All endpoints below speak the Prometheus HTTP API (`/api/v1/query`,
`/api/v1/query_range`, `/api/v1/series`, `/api/v1/label/<name>/values`) and
need no auth from inside the DLS network. Query them with `curl
--data-urlencode 'query=...'`. Under zsh, quote any URL containing `?`.

## Where the data is

| Source | Address | Cluster label | Notes |
|---|---|---|---|
| DLS Thanos | `https://k8s-beamlines-thanos.diamond.ac.uk` | `prometheus_beamline` (e.g. `i22`) | Run by the DLS cloud team. Long-term history (store back to 2024). |
| One cluster's Prometheus | `https://k8s-<beamline>-prometheus.diamond.ac.uk`; `argus-prometheus`, `pollux-prometheus` | none | kube-prometheus-stack. Answers `/federate` without auth. |
| This repo's store | `https://fleet-grafana.diamond.ac.uk/api/datasources/proxy/uid/fleet/api/v1/query` | `cluster` | VictoriaMetrics behind Grafana; only the series in `federation.match`, plus the `blueapi` job's. |

Thanos:

- **Sources:** list them with `GET /api/v1/stores`. There is one sidecar
  per beamline cluster's Prometheus replica, and one for the `labs`
  cluster (`prometheus_instance="k8s-labs"`). Separately, there is a
  central Prometheus (`prometheus_instance="central-thanos"`, its own pods
  and node-exporter only) and a long-term store.
- **Duplicates:** clusters with two Prometheus replicas are merged by
  default (`dedup=true`). Pass `dedup=false` only to see the replicas.
- **Other labels:** `prometheus_instance` (`k8s-<beamline>`) and
  `prometheus_replica` are also on every series.
- **Not covered:** argus, pollux and acastus are not in Thanos (December
  2026). Query their Prometheus directly, or this repo's store.

## Which cluster hosts what

Most `<bl>-beamline` namespaces live on the cluster of the same name. The
exceptions found so far:

| Namespace | Cluster |
|---|---|
| `p46-beamline` to `p49-beamline` | pollux |
| `t11-beamline` | argus and pollux |
| `p51-beamline` | i20-1 |
| `p21-lab` | labs |
| `accelerator` | acastus (its ArgoCD runs on hylas); no Prometheus address known |

To find where a namespace runs, ask Thanos and this repo's store:
`group by (namespace, prometheus_beamline) (last_over_time(kube_pod_info{namespace=~"..."}[30d]))`
(`cluster` instead of `prometheus_beamline` on the store). Some networks
cannot reach pollux's Prometheus directly; argus can.

## Useful series

- **Pods and IOCs:** kube-state-metrics `kube_pod_*` and
  `kube_statefulset_*`. IOCs are StatefulSets named like
  `bl22i-mo-panda-01`, matched by the dashboards' `$ioc` constant. An IOC is
  down when `kube_statefulset_replicas > 0` and
  `kube_statefulset_status_replicas_ready` is 0.
- **Nodes:** the kube-prometheus-stack recording rules,
  `instance:node_cpu_utilisation:rate5m`,
  `instance:node_memory_utilisation:ratio`,
  `instance:node_load1_per_cpu:ratio`, and the network rules. Their
  `instance` label is the node's FQDN; `label_replace` it into `node` to
  join with `kube_pod_info` or `kube_node_*`.
- **Network:** use the `_physical` rules
  (`instance:node_network_{receive,transmit}_{bytes,drop}_physical:rate5m`).
  The `_excluding_lo` ones also count pod veths, so pod traffic is counted
  twice.
- **Volumes:** `kubelet_volume_stats_{used,capacity}_bytes`. `namespace` is
  the claim's namespace, so beamline namespace filters work.
- **blueapi scratch repos:** only in this repo's store, not Thanos or the
  clusters. The store's `blueapi` job reads every beamline in
  `blueapi.targets` (all known blueapi hosts) through an nginx cache and
  prometheus-json-exporter, not federation:
  `blueapi_scratch_repo_dirty{beamline, namespace, repo, remote, ref}` (0
  clean, 1 tracked files changed; `repo` is the distribution name, such as
  `dls-dodal`; `ref` is the branch, or the HEAD SHA when detached),
  `blueapi_scratch_enabled`, and `up{job="blueapi"}` (1: a 2xx reply; 0:
  none, e.g. a login required, no ingress, or down). Failures are cached for
  6 hours, so `up` 0 can lag a beamline opening, or outlast an outage, by up
  to that. Up with no repo series: check `blueapi_scratch_enabled` first (1:
  scratch is on with no repos, or 0: scratch is off; missing: the reply
  wasn't the expected JSON). Remotes have any `user:token@` stripped. No
  `cluster` label. Every 5 minutes, so use `last_over_time(...[10m])` if an
  instant query comes back empty.
- **blueapi's own metrics:** none yet. Its first metrics (blueapi#1768, open
  in December 2026) are pushed over OTLP, not scraped, so they will not
  appear under `prometheus_beamline` without collector work.

## Testing a dashboard query

1. Take the `expr` from the dashboard JSON. Substitute the template
   variables yourself: `${namespace:pipe}` with `.+-beamline`,
   `${group:pipe}` with `.+`, and `$ioc` with the `ioc` constant's `query`.
   Fleet workloads also uses `${workload:raw}` and `${container:raw}`
   (use their defaults, `.*-blueapi` and `blueapi`, or `.*` for All).
   Leave `$1` (label_replace captures) alone.
2. Run it against Thanos, renaming `cluster` to `prometheus_beamline`, to
   see real data for every beamline cluster, including series not federated
   yet. Not for `blueapi_scratch_*` or anything else from the `blueapi` job:
   those exist only in this repo's store.
3. Thanos (Prometheus engine) is stricter than VictoriaMetrics:
   many-to-one matches with duplicate series on the "one" side fail there
   but pass on the store. Aggregate with `max by (...)` before joining.
4. A `count by` that can be empty draws "No data". Where a zero baseline
   matters, add `or <same grouping> (0 * ...)`, as Beamline health does.
