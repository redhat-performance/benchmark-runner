
import glob
import json
import math
import os
import re
import shutil
import tarfile
import time
from multiprocessing import Process

from benchmark_runner.common.logger.logger_time_stamp import logger_time_stamp, logger
from benchmark_runner.common.elasticsearch.elasticsearch_exceptions import ElasticSearchDataNotUploaded
from benchmark_runner.workloads.workloads_exceptions import MissingIOOperation
from benchmark_runner.workloads.workloads_operations import WorkloadsOperations


class FioVM(WorkloadsOperations):
    """
    This class runs fio vm
    """
    START_STAMP = '@@~@@START-WORKLOAD@@~@@'
    END_STAMP = '@@~@@END-WORKLOAD@@~@@'

    def __init__(self):
        super().__init__()
        self.__name = ''
        self.__workload_name = ''
        self.__es_index = ''
        self.__kind = ''
        self.__status = ''
        self.__pod_name = ''
        self.__vm_name = ''
        self.__scale = ''
        self.__data_dict = {}
        self.__namespace = self._environment_variables_dict.get('namespace', 'benchmark-runner')
        self.__username = self._environment_variables_dict.get('vm_user', '') or 'fedora'

    def _get_vm_yaml(self, vm_num: str = '') -> str:
        """Return yaml path handling _scale/_lvms suffixes."""
        base_name = self.__name
        while base_name.endswith(('_scale', '_lvms')):
            base_name = base_name.rsplit('_', 1)[0]
        if vm_num:
            return os.path.join(self._run_artifacts_path, f'{base_name}_{vm_num}.yaml')
        if self._scale:
            # fallback for scale caller without vm_num
            return os.path.join(self._run_artifacts_path, f'{base_name}_0.yaml')
        return os.path.join(self._run_artifacts_path, f'{base_name}.yaml')

    def _get_expected_file_count(self) -> int:
        """Wait for fio_summary.json — the last file created by the runner script"""
        return 1

    def _upload_fio_result(self, result: dict):
        if self._enable_prometheus_snapshot:
            result.update(self._prometheus_result)
        self._upload_to_elasticsearch(index=self.__es_index, kind=self.__kind, status=self.__status, result=result)
        self._verify_elasticsearch_data_uploaded(index=self.__es_index, uuid=self._uuid)

    def _scp_and_parse_json_results(self, vm_name: str = '') -> list:
        vm_name = vm_name or self.__vm_name
        local_json_files = self._virtctl.scp_vm_files(
            vm_name=vm_name, remote_dir='/workload/', local_dir=self._run_artifacts_path,
            file_type='fio_summary.json', namespace=self.__namespace, key_path=self._ssh_key_path, username=self.__username)
        result_list = []
        workload_name = self._environment_variables_dict.get('workload', '').replace('_', '-')
        if not local_json_files:
            logger.warning(f'fio_summary.json not found on {vm_name}')
            return result_list
        summary_file = local_json_files[0]
        try:
            with open(summary_file, 'r') as f:
                summary = json.load(f)
        except (json.JSONDecodeError, FileNotFoundError) as e:
            logger.warning(f'Failed to parse FIO summary from {summary_file}: {e}')
            return result_list
        workload = self._get_workload_file_name(workload=self._get_run_artifacts_hierarchy(workload_name=workload_name, is_file=True))
        run_artifacts_url = os.path.join(self._run_artifacts_url, f'{workload}.tar.gz')
        for block_size, ops in summary.items():
            for io_operation, metrics in ops.items():
                result = {
                    'block_size': block_size,
                    'io_operation': io_operation,
                    'total_iops': metrics.get('TotalIOPS', 0),
                    'total_bw_kbs': metrics.get('TotalBW_KBs', 0),
                    'lat_avg_usec': metrics.get('LatAvg_usec', 0),
                    'lat_p99_usec': metrics.get('LatP99_usec', 0),
                    'vm_name': vm_name,
                    'run_artifacts_url': run_artifacts_url,
                }
                result_list.append(result)
        result_json_path = os.path.join(self._run_artifacts_path, f'{vm_name}.json')
        with open(result_json_path, 'w') as f:
            json.dump(result_list, f, indent=2)
        logger.info(f'FIO results saved to {result_json_path}')
        os.remove(summary_file)
        return result_list

    @logger_time_stamp
    def _collect_raw_fio_results(self, vm_name: str = ''):
        """
        Package the raw per-job FIO JSON files (results/<bs>_<op>.json) on the VM and copy them
        into the run artifacts, so they are included in the uploaded tar.gz.
        Mirrors winfio_vm._collect_raw_fio_results for Linux path /workload/.
        """
        vm_name = vm_name or self.__vm_name
        remote_tar = '/tmp/raw_fio_results.tar.gz'
        local_tar = os.path.join(self._run_artifacts_path, f'{vm_name}-raw_fio_results.tar.gz')
        # Create tar on VM excluding fio_summary.json; succeeds only if raw files exist
        tar_cmd = (
            f"bash -c 'ls /workload/*.json 2>/dev/null | grep -v fio_summary.json > /tmp/raw_list.txt; "
            f"if [ ! -s /tmp/raw_list.txt ]; then echo no-raw-files: $(ls -lh /workload/*.json 2>&1 | head -5); "
            f"else tar -czf {remote_tar} -C /workload $(cat /tmp/raw_list.txt | xargs -n1 basename | tr \"\\n\" \" \") 2>&1 && echo zipped: $(wc -l < /tmp/raw_list.txt) files || echo tar-failed; fi'"
        )
        try:
            output = self._virtctl.virtctl_ssh(vm_name=vm_name, command=tar_cmd,
                                               namespace=self.__namespace, key_path=self._ssh_key_path,
                                               username=self.__username, timeout=60)
            if not output or 'zipped' not in output:
                logger.warning(f'No raw FIO JSON files to collect on VM {vm_name}: {output}')
                return
            logger.info(f'Raw tar output on VM {vm_name}: {output.strip()}')
            if not self._virtctl._scp_file(vm_name=vm_name, remote_path=remote_tar, local_path=local_tar,
                                           namespace=self.__namespace, key_path=self._ssh_key_path,
                                           username=self.__username):
                logger.warning(f'Failed to SCP raw FIO results from VM {vm_name}')
                return
            raw_dir = os.path.join(self._run_artifacts_path, 'raw_fio_results', vm_name)
            os.makedirs(raw_dir, exist_ok=True)
            with tarfile.open(local_tar, 'r:gz') as archive:
                members = archive.getmembers()
                logger.info(f'Tar members on VM {vm_name}: {[m.name for m in members]}')
                for member in members:
                    if member.name.endswith('.json') and 'fio_summary.json' not in member.name:
                        filename = os.path.basename(member.name)
                        if filename.startswith('._'):
                            continue
                        try:
                            src = archive.extractfile(member)
                            if src is None:
                                continue
                            with src, open(os.path.join(raw_dir, filename), 'wb') as dst:
                                shutil.copyfileobj(src, dst)
                        except Exception as e:
                            logger.warning(f'Failed to extract {member.name} from {vm_name}: {e}')
                            continue
            os.remove(local_tar)
            logger.info(f'Raw FIO results saved to {raw_dir} ({len(os.listdir(raw_dir))} files)')
        except Exception as err:
            logger.warning(f'Failed to collect raw FIO results from VM {vm_name}: {err}')

    def save_error_logs(self):
        if self._es_host:
            self.__data_dict['run_artifacts_url'] = os.path.join(self._run_artifacts_url,
                                                                f'{self._get_run_artifacts_hierarchy(workload_name=self._get_workload_file_name(self.__workload_name), is_file=True)}.tar.gz')
            self._upload_to_elasticsearch(index=self.__es_index, kind=self.__kind, status='failed',
                                          result=self.__data_dict)
            self._verify_elasticsearch_data_uploaded(index=self.__es_index, uuid=self._uuid)

    def __create_vm_scale(self, vm_num: str):
        try:
            self._oc.create_async(yaml=self._get_vm_yaml(vm_num))
            self._oc.wait_for_vm_create(vm_name=f'{self.__vm_name}-{vm_num}')
        except Exception as err:
            raise err

    def __run_vm_scale(self, vm_num: str):
        try:
            self._oc.wait_for_ready(label=f'app=fio-{self._trunc_uuid}-{vm_num}', run_type='vm', label_uuid=False)
            scale_vm_name = f'{self.__vm_name}-{vm_num}'
            expected_count = self._get_expected_file_count()
            self._virtctl.wait_for_vm_completed_by_file_count(
                vm_name=scale_vm_name, remote_dir='/workload/',
                expected_count=expected_count, file_type='fio_summary.json', namespace=self.__namespace, key_path=self._ssh_key_path, username=self.__username)
            self._scp_and_parse_json_results(vm_name=scale_vm_name)
            self._collect_raw_fio_results(vm_name=scale_vm_name)
            self._oc.delete_vm_sync(
                yaml=self._get_vm_yaml(vm_num),
                vm_name=scale_vm_name)
        except Exception as err:
            raise err

    def __delete_vm_scale(self, vm_num: str):
        try:
            self._oc.delete_async(yaml=self._get_vm_yaml(vm_num))
        except Exception as err:
            raise err

    @logger_time_stamp
    def run(self):
        try:
            if 'lvms' in self._workload:
                self.verify_lvms()
            if self._enable_prometheus_snapshot:
                self._prometheus_metrics_operation.init_prometheus()
            workload = self._workload.removesuffix('_ephemeral')
            # strip _lvms/_scale for template lookup (both suffixes, any order)
            base_workload = workload
            while base_workload.endswith(('_lvms', '_scale')):
                base_workload = base_workload.rsplit('_', 1)[0]
            self.__name = base_workload
            if self._run_type == 'test_ci':
                self.__es_index = 'fio-test-ci-results'
            else:
                self.__es_index = 'fio-results'
            self.__workload_name = base_workload.replace('_', '-')
            self.__vm_name = f'{self.__workload_name}-{self._trunc_uuid}'
            self.__kind = 'vm'
            self._environment_variables_dict['kind'] = 'vm'
            self._oc.create_async(yaml=os.path.join(f'{self._run_artifacts_path}', 'namespace.yaml'))
            self._oc.create_async(yaml=os.path.join(f'{self._run_artifacts_path}', 'fio_configmap.yaml'))
            if not self._scale:
                self._oc.create_vm_sync(yaml=os.path.join(f'{self._run_artifacts_path}', f'{self.__name}.yaml'), vm_name=self.__vm_name)
                self._oc.wait_for_ready(label=f'app=fio-{self._trunc_uuid}', run_type='vm', label_uuid=False)
                expected_count = self._get_expected_file_count()
                self.__status = self._virtctl.wait_for_vm_completed_by_file_count(
                vm_name=self.__vm_name, remote_dir='/workload/',
                expected_count=expected_count, file_type='fio_summary.json', namespace=self.__namespace, key_path=self._ssh_key_path, username=self.__username)
                self.__status = 'complete' if self.__status else 'failed'
                result_list = self._scp_and_parse_json_results()
                self._collect_raw_fio_results(vm_name=self.__vm_name)
                if self._enable_prometheus_snapshot:
                    self._prometheus_metrics_operation.finalize_prometheus()
                    metric_results = self._prometheus_metrics_operation.run_prometheus_queries()
                    self._prometheus_result = self._prometheus_metrics_operation.parse_prometheus_metrics(data=metric_results)
                if self._es_host:
                    for result in result_list:
                        self._upload_fio_result(result)
                self._oc.delete_vm_sync(
                    yaml=os.path.join(f'{self._run_artifacts_path}', f'{self.__name}.yaml'),
                    vm_name=self.__vm_name)
            else:
                self.__scale = int(self._scale)
                vm_count = self._scale * len(self._scale_node_list)
                bulks = tuple(self.split_run_bulks(iterable=range(vm_count), limit=self._threads_limit))
                for target in (self.__create_vm_scale, self.__run_vm_scale, self.__delete_vm_scale):
                    proc = []
                    for bulk in bulks:
                        for vm_num in bulk:
                            p = Process(target=target, args=(str(vm_num),))
                            p.start()
                            proc.append(p)
                        for p in proc:
                            p.join()
                        time.sleep(self._bulk_sleep_time)
                        proc = []
                if self._enable_prometheus_snapshot:
                    self._prometheus_metrics_operation.finalize_prometheus()
                    metric_results = self._prometheus_metrics_operation.run_prometheus_queries()
                    self._prometheus_result = self._prometheus_metrics_operation.parse_prometheus_metrics(data=metric_results)
                if self._es_host:
                    for vm_num in range(vm_count):
                        result_json = os.path.join(self._run_artifacts_path, f'{self.__vm_name}-{vm_num}.json')
                        if not os.path.exists(result_json):
                            continue
                        with open(result_json) as f:
                            result_list = json.load(f)
                        for result in result_list:
                            self._upload_fio_result(result)
                    self._verify_elasticsearch_data_uploaded(index=self.__es_index, uuid=self._uuid)
            self._oc.delete_async(yaml=os.path.join(f'{self._run_artifacts_path}', 'namespace.yaml'))
        except ElasticSearchDataNotUploaded as err:
            self._oc.delete_vm_sync(
                yaml=os.path.join(f'{self._run_artifacts_path}', f'{self.__name}.yaml'),
                vm_name=self.__vm_name)
            raise err
        except Exception as err:
            self.save_error_logs()
            raise err
