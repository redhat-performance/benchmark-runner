import os
import time
import datetime
import argparse
from uuid import uuid4
from ast import literal_eval

from benchmark_runner.main.environment_variables_exceptions import ParseFailed


class EnvironmentVariables:
    """
    This class manage environment variable parameters
    """

    def __init__(self):

        self._environment_variables_dict = {}

        # env files override true ENV. Not best order, but easier to write :/
        # .env.generated can be auto-generated (by an external tool) based on the local cluster's configuration.

        for env in ".env", ".env.generated":
            try:
                with open(env) as f:
                    for line in f.readlines():
                        key, found, value = line.strip().partition("=")
                        if not found:
                            print("ERROR: invalid line in {env}: {line.strip()}")
                            continue
                        if key in os.environ:
                            continue  # prefer env to env file
                        os.environ[key] = value

            except FileNotFoundError:
                pass  # ignore

        ##################################################################################################
        # dynamic parameters - configure for local run
        # parameters for running workload

        # This path is GitHub actions runner path
        self._environment_variables_dict['runner_path'] = EnvironmentVariables.get_env('RUNNER_PATH', '/tmp')
        # This path is for vm/pod/prometheus run artifacts
        self._environment_variables_dict['run_artifacts'] = EnvironmentVariables.get_env('RUN_ARTIFACTS', os.path.join(self._environment_variables_dict['runner_path'], 'benchmark-runner-run-artifacts'))
        # cluster: 'openshift'(Default)/ 'kubernetes'
        self._environment_variables_dict['cluster'] = EnvironmentVariables.get_env('CLUSTER', 'openshift')

        # dynamic parameters - configure for local run
        self._environment_variables_dict['workload'] = EnvironmentVariables.get_env('WORKLOAD', '')
        self._environment_variables_dict['kubeadmin_password'] = EnvironmentVariables.get_env('KUBEADMIN_PASSWORD', '')
        # PIN=node selector
        self._environment_variables_dict['pin_node0'] = EnvironmentVariables.get_env('PIN_NODE0', '')
        self._environment_variables_dict['pin_node1'] = EnvironmentVariables.get_env('PIN_NODE1', '')
        self._environment_variables_dict['pin_node2'] = EnvironmentVariables.get_env('PIN_NODE2', '')

        # ElasticSearch
        self._environment_variables_dict['elasticsearch'] = EnvironmentVariables.get_env('ELASTICSEARCH', '')
        self._environment_variables_dict['elasticsearch_port'] = EnvironmentVariables.get_env('ELASTICSEARCH_PORT', '')
        self._environment_variables_dict['elasticsearch_user'] = EnvironmentVariables.get_env('ELASTICSEARCH_USER', '')
        self._environment_variables_dict['elasticsearch_password'] = EnvironmentVariables.get_env('ELASTICSEARCH_PASSWORD', '')
        # 'http'(Default) / 'https' to use SSL to connect ElasticSearch
        self._environment_variables_dict['elasticsearch_url_protocol'] = EnvironmentVariables.get_env('ELASTICSEARCH_URL_PROTOCOL', 'http')

        # Workaround for Kata CPU offline problem in 4.9/4.10
        self._environment_variables_dict['kata_cpuoffline_workaround'] = EnvironmentVariables.get_boolean_from_environment('KATA_CPUOFFLINE_WORKAROUND', False)
        # Kata thread-pool-size, default 16
        self._environment_variables_dict['kata_thread_pool_size'] = EnvironmentVariables.get_boolean_from_environment('KATA_THREAD_POOL_SIZE', '16')

        # Scale Per Node
        self._environment_variables_dict['scale'] = EnvironmentVariables.get_env('SCALE', '')
        # list of nodes per pod/vm, scale number per node, e.g: [ 'master-1', 'master-2' ] - run 1 pod/vm in each node
        self._environment_variables_dict['scale_nodes'] = EnvironmentVariables.get_env('SCALE_NODES', '')
        self._environment_variables_dict['bulk_sleep_time'] = EnvironmentVariables.get_env('BULK_SLEEP_TIME', '30')
        # CPU processors = threads limit
        self._environment_variables_dict['threads_limit'] = EnvironmentVariables.get_env('THREADS_LIMIT', '')

        # prometheus snap interval
        self._environment_variables_dict['prometheus_snap_interval'] = EnvironmentVariables.get_env('PROMETHEUS_SNAP_INTERVAL', '30')

        # VM SSH user (configurable for different VM images)
        self._environment_variables_dict['vm_user'] = EnvironmentVariables.get_env('VM_USER', '')
        self._environment_variables_dict['vm_password'] = EnvironmentVariables.get_env('VM_PASSWORD', '')
        self._environment_variables_dict['fedora_container_disk'] = EnvironmentVariables.get_env(
            'FEDORA_CONTAINER_DISK', 'quay.io/benchmark-runner/fedora-container-disk:43')
        self._environment_variables_dict['fedora'] = EnvironmentVariables.get_env(
            'FEDORA', 'quay.io/benchmark-runner/fedora:43')
        # windows url
        self._environment_variables_dict['windows_url'] = EnvironmentVariables.get_env('WINDOWS_URL', '')
        # CDI DataVolume source type: http (default) or s3. URL must be path-style HTTPS for S3.
        self._environment_variables_dict['cdi_source_type'] = EnvironmentVariables.get_env('CDI_SOURCE_TYPE', 'http').lower()
        # K8s secret name with accessKeyId + secretKey for S3 auth (must exist in benchmark-runner namespace)
        self._environment_variables_dict['cdi_source_s3_cred'] = EnvironmentVariables.get_env('CDI_SOURCE_S3_CRED', '')
        # Storage class for all VM workloads PVCs (override for clusters with different ODF config)
        self._environment_variables_dict['storage_class'] = EnvironmentVariables.get_env('STORAGE_CLASS', 'ocs-storagecluster-ceph-rbd-virtualization')
        # LVMS: node that holds the golden DataVolume for a single-VM run.
        # Scale runs derive the node per VM from SCALE_NODES; single-VM runs fall back to
        # PIN_NODE1 and then to the first worker node (auto-selected), so this is optional.
        self._environment_variables_dict['lvms_node'] = EnvironmentVariables.get_env('LVMS_NODE', '')
        # Delete all resources before and after the run, default True
        self._environment_variables_dict['delete_all'] = EnvironmentVariables.get_boolean_from_environment('DELETE_ALL', True)
        # Clear nodes cache before running workload, default True
        self._environment_variables_dict['clear_cache'] = EnvironmentVariables.get_boolean_from_environment('CLEAR_CACHE', True)
        # RunStrategy: Always can be set to True or False (default: False). Set it to True for VMs that need to start in a running state
        self._environment_variables_dict['run_strategy'] = EnvironmentVariables.get_boolean_from_environment('RUN_STRATEGY', False)
        # Creating VMs only, default False (when True: configure RUN_STRATEGY: True/ DELETE_ALL: False)
        self._environment_variables_dict['create_vms_only'] = EnvironmentVariables.get_boolean_from_environment('CREATE_VMS_ONLY', False)
        # Verification only, without running or deleting any resources, default False
        self._environment_variables_dict['verification_only'] = EnvironmentVariables.get_boolean_from_environment('VERIFICATION_ONLY', False)
        # Collect CNV/ODF must-gather logs in case of VM verification failure (default: False).
        self._environment_variables_dict['must_gather_log'] = EnvironmentVariables.get_boolean_from_environment('MUST_GATHER_LOG', False)
        # test name
        self._environment_variables_dict['test_name'] = EnvironmentVariables.get_env('TEST_NAME', '')

        # default parameter - change only if needed
        # Parameters below related to 'run_workload()'
        self._environment_variables_dict['workloads'] = ['stressng_pod', 'stressng_vm',
                                                         'uperf_pod', 'uperf_vm',
                                                         'sysbench_pod', 'sysbench_vm',
                                                         'hammerdb_pod_mariadb', 'hammerdb_vm_mariadb',
                                                         'hammerdb_pod_mariadb_lso', 'hammerdb_vm_mariadb_lso',
                                                         'hammerdb_pod_mariadb_ephemeral', 'hammerdb_vm_mariadb_ephemeral',
                                                         'hammerdb_pod_mariadb_lvms', 'hammerdb_vm_mariadb_lvms',
                                                         'hammerdb_pod_mariadb_lvms_scale', 'hammerdb_vm_mariadb_lvms_scale',
                                                         'hammerdb_pod_postgres', 'hammerdb_vm_postgres',
                                                         'hammerdb_pod_postgres_lso', 'hammerdb_vm_postgres_lso',
                                                         'hammerdb_pod_postgres_ephemeral', 'hammerdb_vm_postgres_ephemeral',
                                                         'hammerdb_pod_postgres_lvms', 'hammerdb_vm_postgres_lvms',
                                                         'hammerdb_pod_postgres_lvms_scale', 'hammerdb_vm_postgres_lvms_scale',
                                                         'hammerdb_pod_mssql', 'hammerdb_vm_mssql',
                                                         'hammerdb_pod_mssql_lso', 'hammerdb_vm_mssql_lso',
                                                         'hammerdb_pod_mssql_ephemeral', 'hammerdb_vm_mssql_ephemeral',
                                                         'hammerdb_pod_mssql_lvms', 'hammerdb_vm_mssql_lvms',
                                                         'hammerdb_pod_mssql_lvms_scale', 'hammerdb_vm_mssql_lvms_scale',
                                                         'hammerdb_vm_mariadb_scale',
                                                         'hammerdb_vm_postgres_scale',
                                                         'hammerdb_vm_mssql_scale',
                                                         'winmssql_vm_scale',
                                                         'winmssql_vm_lvms',
                                                         'vdbench_pod', 'vdbench_vm',
                                                         'vdbench_pod_ephemeral', 'vdbench_vm_ephemeral',
                                                         'fio_pod', 'fio_vm',
                                                         'fio_pod_ephemeral', 'fio_vm_ephemeral',
                                                         'fio_vm_lvms', 'fio_vm_lvms_scale',
                                                         'fio_pod_lvms', 'fio_pod_lvms_scale',
                                                         'clusterbuster', 'bootstorm_vm', 'windows_vm', 'winmssql_vm', 'winfio_vm', 'winfio_vm_lvms', 'winfio_vm_lvms_scale', 'winstress_vm', 'linstress_vm',
                                                         'krknhub']
        # Workloads namespaces
        self._environment_variables_dict['workload_namespaces'] = {
            'stressng': 'benchmark-runner',
            'sysbench': 'benchmark-runner',
            'hammerdb': 'benchmark-runner',
            'uperf': 'benchmark-runner',
            'vdbench': 'benchmark-runner',
            'fio': 'benchmark-runner',
            'clusterbuster': 'clusterbuster',
            'bootstorm': 'benchmark-runner',
            'windows': 'benchmark-runner',
            'winmssql': 'benchmark-runner',
            'winfio': 'benchmark-runner',
            'winstress': 'benchmark-runner',
            'linstress': 'benchmark-runner',
            'krknhub': 'krknhub',
        }

        # Versions
        self._environment_variables_dict['product_versions'] = {
            'mssql': 2025,
            'postgres': 16,
            'mariadb': 10.11,
            'db_vm_os_version': 'centos-stream10',
            'vm_os_version': 'fedora43',
            'hammerdb': 4.12,
            'stressng': '0.20.01',
            'uperf': '1.0.8',
            'fio': '3.40',
            'vdbench': '5.04.07'
        }

        # HammerDB config override (optional), overrides template defaults.
        # test_ci defaults: HAMMERDB_CONFIG="{'db_min_workers': 1, 'db_num_workers': 2, 'db_warehouses': 2, 'runtime': 1, 'rampup': 1, 'iterations': 2, 'transactions': 100000, 'database_requests_cpu': '', 'sockets': '', 'database_requests_memory': '', 'data_storage': ''}"
        self._environment_variables_dict['hammerdb_config'] = literal_eval(EnvironmentVariables.get_env('HAMMERDB_CONFIG', '{}'))

        # Workload config override (optional), overrides template defaults for any workload.
        # e.g. WORKLOAD_CONFIG="{'requests_cpu': 8, 'requests_memory': '32G', 'sockets': 64, 'cores': 1, 'threads': 1}"
        # hammerdb: WORKLOAD_CONFIG="{'database_requests_cpu': 16, 'database_requests_memory': '16G', 'sockets': 16}"
        # winstress/linstress: WORKLOAD_CONFIG="{'stress_cpu': 100, 'stress_memory': 50, 'stress_duration': 800, 'requests_cpu': 8, 'requests_memory': '32G', 'guest_memory': '4Gi', 'sockets': 64, 'cores': 1, 'threads': 1}"
        # winstress/linstress: 'requests_memory' and 'guest_memory' are optional - omit or set to '' to leave them out of the rendered VM resources/domain memory sections
        self._environment_variables_dict['workload_config'] = literal_eval(EnvironmentVariables.get_env('WORKLOAD_CONFIG', '{}'))

        # LSO Disk id - auto-detect when located on worker-2, put only the id not full ( i.e. /dev/disk/by-id/{{ lso_disk_id }} )
        self._environment_variables_dict['lso_disk_id'] = EnvironmentVariables.get_env('LSO_DISK_ID', '')
        self._environment_variables_dict['lso_node'] = EnvironmentVariables.get_env('LSO_NODE', '')
        # Ceph version required for disk cleanup, using default 19
        self._environment_variables_dict['ceph_version'] = EnvironmentVariables.get_env('CEPH_VERSION', '19')
        # Workloads that required ODF
        self._environment_variables_dict['workloads_odf_pvc'] = ['vdbench', 'hammerdb', 'fio', 'winfio']
        # This parameter get from Test_CI.yml file
        self._environment_variables_dict['build_version'] = EnvironmentVariables.get_env('BUILD_VERSION', '1.0.0')
        # collect system metrics True/False
        self._environment_variables_dict['system_metrics'] = EnvironmentVariables.get_boolean_from_environment('SYSTEM_METRICS', False)
        # CI status update once at the end of CI pass/failed
        self._environment_variables_dict['ci_status'] = EnvironmentVariables.get_env('CI_STATUS', '')
        # Valid run types
        self._environment_variables_dict['run_types'] = ['test_ci', 'func_ci', 'perf_ci', 'release', 'chaos_ci']
        # Run type test_ci/ func_ci/ perf_ci/ chaos_ci, default test_ci same environment as func_ci
        self._environment_variables_dict['run_type'] = EnvironmentVariables.get_env('RUN_TYPE', 'test_ci')
        self._environment_variables_dict['runner_type'] = EnvironmentVariables.get_env('RUNNER_TYPE')
        self._environment_variables_dict['config_from_args'] = EnvironmentVariables.get_boolean_from_environment('CONFIG_FROM_ARGS', False)
        self._environment_variables_dict['template_in_workload_dir'] = EnvironmentVariables.get_env('TEMPLATE_IN_WORKLOAD_DIR')

        # Run uuid
        self._environment_variables_dict['uuid'] = EnvironmentVariables.get_env('UUID', str(uuid4()))
        self._environment_variables_dict['trunc_uuid'] = self._environment_variables_dict['uuid'].split('-')[0]
        # Benchmark runner IBM Cloud Object Storage run artifacts hierarchy, not part of a POSIX path ('/' a key seperator, '-' file name convenstion )
        self._environment_variables_dict['date_key'] = datetime.datetime.now().strftime("%Y/%m/%d")
        self._environment_variables_dict['time_stamp_format'] = os.path.join(datetime.datetime.fromtimestamp(time.time()).strftime('%Y-%m-%d-%H-%M-%S'))
        # Benchmark runner local run artifacts path with time stamp format

        # True/False: default False
        self._environment_variables_dict['save_artifacts_local'] = EnvironmentVariables.get_boolean_from_environment('SAVE_ARTIFACTS_LOCAL', False)
        # True/False: default False
        self._environment_variables_dict['enable_prometheus_snapshot'] = EnvironmentVariables.get_boolean_from_environment('ENABLE_PROMETHEUS_SNAPSHOT', False)
        # end dynamic parameters - configure for local run
        ##################################################################################################

        # ** DO NOT CHANGE THE PARAMETERS BELOW **
        # Constant parameters

        # Azure Parameters
        # Cluster Operations: START/ STOP
        self._environment_variables_dict['azure_cluster_operation'] = EnvironmentVariables.get_env('AZURE_CLUSTER_OPERATION', '')
        self._environment_variables_dict['azure_clientid'] = EnvironmentVariables.get_env('AZURE_CLIENTID', '')
        self._environment_variables_dict['azure_secret'] = EnvironmentVariables.get_env('AZURE_SECRET', '')
        self._environment_variables_dict['azure_tenantid'] = EnvironmentVariables.get_env('AZURE_TENANTID', '')
        self._environment_variables_dict['azure_subscriptionid'] = EnvironmentVariables.get_env('AZURE_SUBSCRIPTIONID', '')
        self._environment_variables_dict['azure_resource_group_name'] = EnvironmentVariables.get_env('AZURE_RESOURCE_GROUP_NAME', '')
        self._environment_variables_dict['azure_vm_name'] = EnvironmentVariables.get_env('AZURE_VM_NAME', '')

        # CLUSTRBUSTER data
        self._environment_variables_dict['clusterbuster_workload'] = EnvironmentVariables.get_env('CLUSTERBUSTER_WORKLOAD', '')
        self._environment_variables_dict['clusterbuster_uuid'] = EnvironmentVariables.get_env('CLUSTERBUSTER_UUID', '')

        # KRKN HUB data: Chaos testing
        # For more details, see the documentation: https://github.com/krkn-chaos/krkn-hub?tab=readme-ov-file#supported-chaos-scenarios.
        self._environment_variables_dict['krknhub_workload'] = EnvironmentVariables.get_env('KRKNHUB_WORKLOAD', '')
        # e.g. "export CLOUD_TYPE='test'; export BMC_USER='user'"
        self._environment_variables_dict['krknhub_environment_variables'] = EnvironmentVariables.get_env('KRKNHUB_ENVIRONMENT_VARIABLES', '')
        self._environment_variables_dict['krknhub_yaml_file_path'] = EnvironmentVariables.get_env('KRKNHUB_YAML_FILE_PATH', '')

        # IBM data
        self._environment_variables_dict['region_name'] = EnvironmentVariables.get_env('IBM_REGION_NAME', '')
        # None(default) - must for unittest
        self._environment_variables_dict['endpoint_url'] = EnvironmentVariables.get_env('IBM_ENDPOINT_URL', None)
        self._environment_variables_dict['access_key_id'] = EnvironmentVariables.get_env('IBM_ACCESS_KEY_ID', '')
        self._environment_variables_dict['secret_access_key'] = EnvironmentVariables.get_env('IBM_SECRET_ACCESS_KEY', '')
        self._environment_variables_dict['bucket'] = EnvironmentVariables.get_env('IBM_BUCKET', '')
        self._environment_variables_dict['key'] = EnvironmentVariables.get_env('IBM_KEY', '')

        # Google drive, use file for credentials (jenkins limitation)
        self._environment_variables_dict['google_drive_path'] = EnvironmentVariables.get_env('GOOGLE_DRIVE_PATH', '')
        self._environment_variables_dict['google_drive_credentials_file'] = EnvironmentVariables.get_env('GOOGLE_DRIVE_CREDENTIALS_FILE', '')
        self._environment_variables_dict['google_drive_token_file'] = EnvironmentVariables.get_env('GOOGLE_DRIVE_TOKEN_FILE', '')
        self._environment_variables_dict['google_drive_shared_drive_id'] = EnvironmentVariables.get_env('GOOGLE_DRIVE_SHARED_DRIVE_ID', '')

        # Grafana
        self._environment_variables_dict['grafana_url'] = EnvironmentVariables.get_env('GRAFANA_URL', '')
        self._environment_variables_dict['grafana_api_key'] = EnvironmentVariables.get_env('GRAFANA_API_KEY', '')
        self._environment_variables_dict['grafana_json_path'] = EnvironmentVariables.get_env('GRAFANA_JSON_PATH', '')
        self._environment_variables_dict['main_libsonnet_path'] = EnvironmentVariables.get_env('MAIN_LIBSONNET_PATH', '')
        self._environment_variables_dict['grafana_folder_name'] = EnvironmentVariables.get_env('GRAFANA_FOLDER_NAME', '')

        # Parameters below related to 'install_ocp()'
        # MANDATORY for OCP install: assisted installer version i.e. 'latest-4.16' or 'latest-4.16.0-rc' or '4.16.0'. Verify the version at https://openshift-release.apps.ci.l2s4.p1.openshiftapps.com/
        self._environment_variables_dict['install_ocp_version'] = EnvironmentVariables.get_env('INSTALL_OCP_VERSION', '')
        # There are 4 options: run_bare_metal_ocp_installer/ verify_bare_metal_install_complete/ run_ibm_ocp_installer/ verify_ibm_install_complete
        self._environment_variables_dict['install_step'] = EnvironmentVariables.get_env('INSTALL_STEP', '')
        # ga/dev/ci, default ga
        self._environment_variables_dict['ocp_build'] = EnvironmentVariables.get_env('OCP_BUILD', 'ga')

        # MANDATORY for OCP upgrade: Specify the version as '4.15.22'. Ensure that the upgrade version is stable by checking: https://github.com/openshift/cincinnati-graph-data/tree/master/channels )
        self._environment_variables_dict['upgrade_ocp_version'] = EnvironmentVariables.get_env('UPGRADE_OCP_VERSION', '')
        # There are 2 options: run_bare_metal_ocp_upgrade/ verify_bare_metal_upgrade_complete
        self._environment_variables_dict['upgrade_step'] = EnvironmentVariables.get_env('UPGRADE_STEP', '')
        self._environment_variables_dict['wait_for_upgrade_version'] = EnvironmentVariables.get_env('WAIT_FOR_UPGRADE_VERSION', '')
        # candidate/ stable (default)
        self._environment_variables_dict['upgrade_channel'] = EnvironmentVariables.get_env('UPGRADE_CHANNEL', '')
        # upgrade masters duration seconds
        self._environment_variables_dict['upgrade_masters_duration_seconds'] = EnvironmentVariables.get_env('UPGRADE_MASTERS_DURATION_SECONDS', '')
        # upgrade workers duration seconds
        self._environment_variables_dict['upgrade_workers_duration_seconds'] = EnvironmentVariables.get_env('UPGRADE_WORKERS_DURATION_SECONDS', '')
        # Skip the all namespaces operators list
        self._environment_variables_dict['skip_all_namespaces_operators_list'] = EnvironmentVariables.get_env('SKIP_ALL_NAMESPACES_OPERATORS_LIST', "[ 'node-healthcheck-operator', 'self-node-remediation', 'fence-agents-remediation' ]")

        # SNO or empty for regular
        self._environment_variables_dict['cluster_type'] = EnvironmentVariables.get_env('CLUSTER_TYPE', '')
        # For SNO: choose 1 master, dictionary: {'master': ['master-0', 'master-1', 'master-2'], 'worker': ['worker-0', 'worker-1', 'worker-2' ] }
        self._environment_variables_dict['expected_nodes'] = EnvironmentVariables.get_env('EXPECTED_NODES', "")
        # GitHub repository - for credentials updating
        self._environment_variables_dict['github_repository_short'] = EnvironmentVariables.get_env('GITHUB_REPOSITORY_SHORT', '')

        # Parameters below related to 'install_resource()'
        # MANDATORY for OCP resource install: True for install resources, default False
        self._environment_variables_dict['install_ocp_resources'] = EnvironmentVariables.get_boolean_from_environment('INSTALL_OCP_RESOURCES', False)
        # cnv version
        self._environment_variables_dict['cnv_version'] = EnvironmentVariables.get_env('CNV_VERSION', '')
        # cnv nightly channel, True: nightly / False: stable, default True
        self._environment_variables_dict['cnv_nightly_channel'] = EnvironmentVariables.get_boolean_from_environment('CNV_NIGHTLY_CHANNEL', True)
        # QUAY_USERNAME for nightly build
        self._environment_variables_dict['quay_username'] = EnvironmentVariables.get_env('QUAY_USERNAME', '')
        # QUAY_PASSWORD for nightly build
        self._environment_variables_dict['quay_password'] = EnvironmentVariables.get_env('QUAY_PASSWORD', '')
        # lso version
        self._environment_variables_dict['lso_version'] = EnvironmentVariables.get_env('LSO_VERSION', '')
        # lvms (LVM Storage) version - must be set to install/upgrade LVMS
        self._environment_variables_dict['lvms_version'] = EnvironmentVariables.get_env('LVMS_VERSION', '')
        # comma-separated NVMe devices used by the LVMS thin pool
        self._environment_variables_dict['lvms_device_paths'] = EnvironmentVariables.get_env('LVMS_DEVICE_PATHS', '')
        # name of the LVMCluster CR created by the installer
        self._environment_variables_dict['lvms_cluster_name'] = EnvironmentVariables.get_env('LVMS_CLUSTER_NAME', 'lvms-nvme')
        # odf version
        self._environment_variables_dict['odf_version'] = EnvironmentVariables.get_env('ODF_VERSION', '')
        self._environment_variables_dict['odf_catalog_image'] = EnvironmentVariables.get_env('ODF_CATALOG_IMAGE', '')
        # custom kata version, if empty fetch auto latest version
        self._environment_variables_dict['kata_csv'] = EnvironmentVariables.get_env('KATA_CSV', '')
        # number of odf disk for discovery
        self._environment_variables_dict['num_odf_disk'] = EnvironmentVariables.get_env('NUM_ODF_DISK', 4)
        self._environment_variables_dict['worker_disk_ids'] = EnvironmentVariables.get_env('WORKER_DISK_IDS', "")
        self._environment_variables_dict['worker_disk_prefix'] = EnvironmentVariables.get_env('WORKER_DISK_PREFIX', '')
        # install resources list "[ 'lso', 'odf', 'lvms', 'cnv', 'infra', 'custom', 'kata', 'nhc_far' ]"
        self._environment_variables_dict['install_resources_list'] = EnvironmentVariables.get_env('INSTALL_RESOURCES_LIST', "")
        # for 'nhc_far' operator
        self._environment_variables_dict['bmc_user'] = EnvironmentVariables.get_env('BMC_USER', '')
        self._environment_variables_dict['bmc_password'] = EnvironmentVariables.get_env('BMC_PASSWORD', '')
        self._environment_variables_dict['bmc_ips'] = literal_eval(EnvironmentVariables.get_env('BMC_IPS', "{}"))

        # Parameters below related to 'install_ocp()' and 'install_resource()'
        # Mandatory: OCP environment flavor PERF or FUNC for updating GitHub secrets
        self._environment_variables_dict['ocp_env_flavor'] = EnvironmentVariables.get_env('OCP_ENV_FLAVOR', 'PERF')
        # IBM data
        self._environment_variables_dict['ibm_api_key'] = EnvironmentVariables.get_env('IBM_API_KEY', '')
        # GitHub token
        self._environment_variables_dict['git_token'] = EnvironmentVariables.get_env('GIT_TOKEN', '')
        self._environment_variables_dict['worker_ids'] = EnvironmentVariables.get_env(f'WORKER_IDS', "")
        self._environment_variables_dict['provision_ip'] = EnvironmentVariables.get_env(f'PROVISION_IP', '')
        # Placed on secret only
        self._environment_variables_dict['provision_private_key'] = EnvironmentVariables.get_env(f'PROVISION_PRIVATE_KEY', '')
        # For internal private key path
        self._environment_variables_dict['provision_private_key_path'] = EnvironmentVariables.get_env(f'PROVISION_PRIVATE_KEY_PATH', '')
        self._environment_variables_dict['container_private_key_path'] = EnvironmentVariables.get_env('CONTAINER_PRIVATE_KEY_PATH', '')
        self._environment_variables_dict['provision_user'] = EnvironmentVariables.get_env(f'PROVISION_USER', '')
        self._environment_variables_dict['provision_port'] = EnvironmentVariables.get_env(f'PROVISION_PORT', '')
        self._environment_variables_dict['provision_kubeadmin_password_path'] = EnvironmentVariables.get_env(f'PROVISION_KUBEADMIN_PASSWORD_PATH', '')
        self._environment_variables_dict['provision_kubeconfig_path'] = EnvironmentVariables.get_env(f'PROVISION_KUBECONFIG_PATH', '')
        self._environment_variables_dict['container_kubeconfig_path'] = EnvironmentVariables.get_env('CONTAINER_KUBECONFIG_PATH', '')
        self._environment_variables_dict['provision_installer_path'] = EnvironmentVariables.get_env(f'PROVISION_INSTALLER_PATH', '')
        self._environment_variables_dict['provision_installer_cmd'] = EnvironmentVariables.get_env(f'PROVISION_INSTALLER_CMD', '')
        self._environment_variables_dict['provision_installer_log'] = EnvironmentVariables.get_env(f'PROVISION_INSTALLER_LOG', '')
        self._environment_variables_dict['installer_var_path'] = EnvironmentVariables.get_env(f'INSTALLER_VAR_PATH', '')

        # timeout 0<=: forever, >0: second (installer)
        self._environment_variables_dict['provision_timeout'] = EnvironmentVariables.get_env(f'PROVISION_TIMEOUT', '10800')
        # timeout 0<=: forever, >0: second
        self._environment_variables_dict['timeout'] = EnvironmentVariables.get_env(f'TIMEOUT', '3600')

        # Benchmark runner run artifacts url
        self._environment_variables_dict['run_artifacts_url'] = EnvironmentVariables.get_env(f'RUN_ARTIFACTS_URL', '')

        # Parameters below related to 'update_ci_status()' - No need to configure update auto by ci
        # CI run time
        self._environment_variables_dict['ci_minutes_time'] = EnvironmentVariables.get_env('CI_MINUTES_TIME', 0)
        # Get this parameter from install resource process
        self._environment_variables_dict['ocp_resource_install_minutes_time'] = EnvironmentVariables.get_env('OCP_RESOURCE_INSTALL_MINUTES_TIME', 0)
        # benchmark-runner last commit id
        self._environment_variables_dict['benchmark_runner_id'] = EnvironmentVariables.get_env('BENCHMARK_RUNNER_ID', '')

        # Node Selector functionality
        self._environment_variables_dict['pin'] = bool(self._environment_variables_dict['pin_node0'] or self._environment_variables_dict['pin_node1'])
        # if pin_node2 not exist, get pin_node1 value
        if self._environment_variables_dict['pin_node1'] and not self._environment_variables_dict['pin_node2']:
            self._environment_variables_dict['pin_node2'] = self._environment_variables_dict['pin_node1']

        # ElasticSearch url
        if self._environment_variables_dict.get('elasticsearch_password', ''):
            self._environment_variables_dict['elasticsearch_url'] = f"{self._environment_variables_dict['elasticsearch_url_protocol']}://{self._environment_variables_dict.get('elasticsearch_user', '')}:{self._environment_variables_dict.get('elasticsearch_password', '')}@{self._environment_variables_dict.get('elasticsearch', '')}:{self._environment_variables_dict.get('elasticsearch_port', '')}"
        else:
            if self._environment_variables_dict['elasticsearch'] and self._environment_variables_dict.get('elasticsearch_port', ''):
                self._environment_variables_dict['elasticsearch_url'] = f"{self._environment_variables_dict['elasticsearch_url_protocol']}://{self._environment_variables_dict.get('elasticsearch', '')}:{self._environment_variables_dict.get('elasticsearch_port', '')}"
            else:
                self._environment_variables_dict['elasticsearch_url'] = ''

        # OpenShift or kubernetes support, OpenShift: oc, kubectl || kubernetes: kubectl
        if self._environment_variables_dict['cluster'] == 'kubernetes':
            self._environment_variables_dict['cli'] = 'kubectl'
            self._environment_variables_dict['enable_prometheus_snapshot'] = None
        else:
            self._environment_variables_dict['cli'] = EnvironmentVariables.get_env('CLI', 'oc')

        # Derive namespace / storage / artifacts from workload after base fields exist
        self.refresh_workload_derived_fields()

    def refresh_workload_derived_fields(self):
        """
        Recompute fields derived from the current workload value.

        EnvironmentVariables.__init__ sets these once from the process WORKLOAD.
        Call again after TemporaryEnvironmentVariables (or other) updates workload
        so namespace, storage_type, odf_pvc, and run_artifacts_path stay consistent
        with the live workload. template_in_workload_dir is env-driven
        (TEMPLATE_IN_WORKLOAD_DIR), not recomputed from workload.
        """
        env = self._environment_variables_dict
        workload = env.get('workload', '')
        base_workload = workload.split('_')[0]

        # Explicit NAMESPACE (env/CLI) overrides the hard-coded workload mapping.
        # Otherwise use workload_namespaces; default to benchmark-runner.
        explicit_namespace = EnvironmentVariables.get_env('NAMESPACE')
        if explicit_namespace:
            env['namespace'] = explicit_namespace
        elif base_workload in env.get('workload_namespaces', {}):
            env['namespace'] = env['workload_namespaces'][base_workload]
        else:
            env['namespace'] = 'benchmark-runner'

        # run workload with odf pvc True/False. True=ODF, False=Ephemeral
        env['odf_pvc'] = EnvironmentVariables.get_boolean_from_environment('ODF_PVC', True)
        env.pop('storage_type', None)
        # Storage suffixes are matched by token rather than by position, so a
        # variant such as winmssql_vm_lvms is detected independently of SCALE.
        suffix_tokens = {part for part in workload.split('_')[2:] if part in ('ephemeral', 'lso', 'lvms', 'scale')}
        if 'ephemeral' in suffix_tokens:
            env['storage_type'] = 'ephemeral'
            env['odf_pvc'] = False
        elif 'lvms' in suffix_tokens:
            # LVMS is node-local block storage: no ODF snapshot, per-node golden DVs
            env['storage_type'] = 'lvms'
            env['odf_pvc'] = False
        elif 'lso' in suffix_tokens:
            env['storage_type'] = 'lso'
        elif base_workload in ('hammerdb', 'winmssql'):
            workload_parts = workload.split('_')
            # Backward compatibility: the old length-based rule made the
            # hammerdb_vm_<db>_scale names report storage_type='scale' (they use
            # the same ODF/ephemeral path as any other hammerdb name). Keep that
            # value so existing Elasticsearch/Grafana data stays consistent.
            if len(workload_parts) == 4 and workload_parts[3] == 'scale':
                env['storage_type'] = 'scale'
            elif env['odf_pvc']:
                env['storage_type'] = 'odf'
            else:
                env['storage_type'] = 'ephemeral'
                env['odf_pvc'] = False
        elif base_workload in env.get('workloads_odf_pvc', []):
            env['storage_type'] = 'odf' if env['odf_pvc'] else 'ephemeral'
            if not env['odf_pvc']:
                env['odf_pvc'] = False
        elif not env['odf_pvc']:
            env['storage_type'] = 'ephemeral'

        env['run_artifacts_path'] = EnvironmentVariables.get_env('RUN_ARTIFACTS_PATH')
        if not env['run_artifacts_path']:
            env['run_artifacts_path'] = os.path.join(
                env['run_artifacts'],
                f"{workload.replace('_', '-')}-{env['time_stamp_format']}")

        if env.get('cluster') == 'kubernetes':
            env['odf_pvc'] = False

    @property
    def workloads_list(self):
        """
        This method is getter
        """
        return self._environment_variables_dict['workloads']

    @property
    def environment_variables_dict(self):
        """
        This method is getter
        """
        return self._environment_variables_dict

    @property
    def run_types_list(self):
        """
        This method is getter
        """
        return self._environment_variables_dict['run_types']

    @environment_variables_dict.setter
    def environment_variables_dict(self, value: dict):
        """
        This method is setter
        """
        self._environment_variables_dict = value

    def get_workload_namespace(self, workload: str):
        """
        Return the workload namespace for a given workload
        """
        if workload in self._environment_variables_dict['workloads'] and workload.split('_')[0] in self._environment_variables_dict['workload_namespaces']:
            return self._environment_variables_dict['workload_namespaces'][workload.split('_')[0]]
        else:
            return None

    @staticmethod
    def to_bool(arg, def_val: bool = None):
        if isinstance(arg, bool):
            return arg
        if isinstance(arg, (int, float)):
            return arg != 0
        if isinstance(arg, str):
            arg = arg.lower()
            if arg == 'true' or arg == 'yes':
                return True
            elif arg == 'false' or arg == 'no':
                return False
            try:
                arg1 = int(arg)
                return arg1 != 0
            except Exception:
                pass
        if def_val is not None:
            return def_val
        raise ParseFailed(f'Cannot parse {arg} as a boolean value')

    @staticmethod
    def get_env(var: str, defval=''):
        lcvar = var.lower()
        dashvar = lcvar.replace('_', '-')
        parser = argparse.ArgumentParser(description='Run BenchmarkRunner', allow_abbrev=False)
        if lcvar == dashvar:
            parser.add_argument(f"--{lcvar}", default=os.environ.get(var, defval), type=str, metavar='String', help=var)
        else:
            parser.add_argument(f"--{lcvar}", f"--{dashvar}", default=os.environ.get(var, defval), type=str, metavar='String', help=var)
        args, ignore = parser.parse_known_args()
        if hasattr(args, lcvar):
            return getattr(args, lcvar)
        else:
            return os.environ.get(var, defval)

    @staticmethod
    def get_boolean_from_environment(var: str, defval: bool):
        return EnvironmentVariables.to_bool(EnvironmentVariables.get_env(var), defval)


environment_variables = EnvironmentVariables()
