
## Run workload using Podman or Docker

The following options may be passed via command line flags or set in the environment:

**mandatory:** KUBEADMIN_PASSWORD=$KUBEADMIN_PASSWORD

**mandatory:** $KUBECONFIG [ kubeconfig file path]

**mandatory:** WORKLOAD=$WORKLOAD

Choose one from the following list:

`['stressng_pod', 'stressng_vm', 'uperf_pod', 'uperf_vm', 'sysbench_pod', 'sysbench_vm', 'hammerdb_pod_mariadb', 'hammerdb_vm_mariadb', 'hammerdb_pod_mariadb_lso', 'hammerdb_vm_mariadb_lso', 'hammerdb_pod_mariadb_ephemeral', 'hammerdb_vm_mariadb_ephemeral', 'hammerdb_pod_mariadb_lvms', 'hammerdb_vm_mariadb_lvms', 'hammerdb_pod_mariadb_lvms_scale', 'hammerdb_vm_mariadb_lvms_scale', 'hammerdb_pod_postgres', 'hammerdb_vm_postgres', 'hammerdb_pod_postgres_lso', 'hammerdb_vm_postgres_lso', 'hammerdb_pod_postgres_ephemeral', 'hammerdb_vm_postgres_ephemeral', 'hammerdb_pod_postgres_lvms', 'hammerdb_vm_postgres_lvms', 'hammerdb_pod_postgres_lvms_scale', 'hammerdb_vm_postgres_lvms_scale', 'hammerdb_pod_mssql', 'hammerdb_vm_mssql', 'hammerdb_pod_mssql_lso', 'hammerdb_vm_mssql_lso', 'hammerdb_pod_mssql_ephemeral', 'hammerdb_vm_mssql_ephemeral', 'hammerdb_pod_mssql_lvms', 'hammerdb_vm_mssql_lvms', 'hammerdb_pod_mssql_lvms_scale', 'hammerdb_vm_mssql_lvms_scale', 'vdbench_pod', 'vdbench_vm', 'vdbench_pod_ephemeral', 'vdbench_vm_ephemeral', 'fio_pod', 'fio_vm', 'fio_pod_ephemeral', 'fio_vm_ephemeral', 'fio_pod_lvms', 'fio_pod_lvms_scale', 'fio_vm_lvms', 'fio_vm_lvms_scale', 'clusterbuster', 'krknhub', 'bootstorm_vm', 'windows_vm', 'winmssql_vm', 'winmssql_vm_lvms', 'winfio_vm', 'winfio_vm_lvms', 'winfio_vm_lvms_scale' ]`

** clusterbuster workloads: cpusoaker, files, fio, uperf. for more details [see](https://github.com/RobertKrawitz/OpenShift4-tools)
** For windows workloads: need to share windows qcow2 image by nginx
** For hammerdb mssql must run only once [permission](https://github.com/redhat-performance/benchmark-runner/blob/main/benchmark_runner/common/ocp_resources/custom/template/02_mssql_patch_template.sh)
** winmssql_vm: will run hammerdb inside windows server mssql 2022: for more details [see](benchmark_runner/common/template_operations/templates/winmssql/windows_benchmark_runner/readme)
** winmssql_vm_lvms: same workload on LVMS local storage. Requires the LVMS operator and `STORAGE_CLASS` set to the LVMS storage class (e.g. `lvms-nvme`). A single VM auto-selects a worker node, or uses `LVMS_NODE`/`PIN_NODE1` if set; for scale set `SCALE` and `SCALE_NODES` as usual — each VM imports the image directly on its own node (no shared golden DataVolume, `ReadWriteOnce`, no live migration)
** fio_vm_lvms / fio_pod_lvms / winfio_vm_lvms: same FIO workloads on LVMS (topolvm) node-local block — `ReadWriteOnce` `lvms-nvme` PVCs pinned via `nodeAffinity: metadata.name` to `LVMS_NODE`/`SCALE_NODES` nodes (single auto-selects first worker if unset, scale `fio_*_lvms_scale`/`winfio_vm_lvms_scale` one VM per `SCALE_NODES` entry), `STORAGE_CLASS=lvms-nvme` required, `raw_fio_results/` still collected per `bs_op`
** hammerdb_mariadb/postgres/mssql_lvms: same hammerdb workloads on LVMS — `ReadWriteOnce` `lvms-nvme` PVCs pinned to `LVMS_NODE`/`SCALE_NODES`, `STORAGE_CLASS=lvms-nvme` required

Not mandatory:

**auto:** NAMESPACE=benchmark-runner [ The default namespace is benchmark-runner ]

**auto:** ODF_PVC=True [ True=ODF PVC storage, False=Ephemeral storage, default True ]

**auto:** EXTRACT_PROMETHEUS_SNAPSHOT=True [ True=extract Prometheus snapshot into artifacts, false=don't, default True ]

**auto:** SYSTEM_METRICS=False [ True=collect metric, False=not collect metrics, default False ]

**auto:** RUNNER_PATH=/tmp [ The default work space is /tmp ]

**optional:** KUBEADMIN_PASSWORD=$KUBEADMIN_PASSWORD

**optional:** PIN_NODE1=$PIN_NODE1 [node1 selector for running the workload]

**optional:** PIN_NODE2=$PIN_NODE2 [node2 selector for running the workload, i.e. uperf server and client, hammerdb database and workload]

**optional:** ELASTICSEARCH=$ELASTICSEARCH [ elasticsearch service name]

**optional:** ELASTICSEARCH_PORT=$ELASTICSEARCH_PORT

**optional:** CLUSTER=$CLUSTER [ set CLUSTER='kubernetes' to run workload on a kubernetes cluster, default 'openshift' ]

**optional:scale** SCALE=$SCALE [For Vdbench/Bootstorm: Scale in each node]

**optional:scale** SCALE_NODES=$SCALE_NODES [For Vdbench/Bootstorm: Scale's node]

**optional:scale** REDIS=$REDIS [For Vdbench only: redis for scale synchronization]

**optional:** LSO_DISK_ID=$LSO_DISK_ID [LSO_DISK_ID='scsi-<replace_this_with_your_actual_disk_id>' For using LSO Operator in hammerdb]

**optional:** WORKER_DISK_IDS=$WORKER_DISK_IDS [WORKER_DISK_IDS For ODF/LSO workloads hammerdb/vdbench]

For example:

```sh
podman run --rm -e WORKLOAD="hammerdb_pod_mariadb" -e KUBEADMIN_PASSWORD="1234" -e PIN_NODE1="node_name-1" -e PIN_NODE2="node_name-2" -e log_level=INFO -v /root/.kube/config:/root/.kube/config --privileged quay.io/benchmark-runner/benchmark-runner:latest
```
or
```sh
docker run --rm -e WORKLOAD="hammerdb_vm_mariadb" -e KUBEADMIN_PASSWORD="1234" -e PIN_NODE1="node_name-1" -e PIN_NODE2="node_name-2" -e log_level=INFO -v /root/.kube/config:/root/.kube/config --privileged quay.io/benchmark-runner/benchmark-runner:latest
```
SAVE RUN ARTIFACTS LOCAL:
1. add `-e SAVE_ARTIFACTS_LOCAL='True'` or `--save-artifacts-local=true`
2. add `-v /tmp/benchmark-runner-run-artifacts:/tmp/benchmark-runner-run-artifacts`
