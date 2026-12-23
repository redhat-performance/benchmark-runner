
import json
import os
import shutil
import tarfile
import time
from multiprocessing import Process

from benchmark_runner.common.logger.logger_time_stamp import logger_time_stamp, logger
from benchmark_runner.common.elasticsearch.elasticsearch_exceptions import ElasticSearchDataNotUploaded
from benchmark_runner.workloads.workloads_operations import WorkloadsOperations


class FioPod(WorkloadsOperations):
    """
    This class runs fio pod
    """
    def __init__(self):
        super().__init__()
        self.__name = ''
        self.__workload_name = ''
        self.__es_index = ''
        self.__kind = ''
        self.__status = ''
        self.__pod_name = ''
        self.__scale = ''
        self.__data_dict = {}
        self.__namespace = self._environment_variables_dict.get('namespace', 'benchmark-runner')

    def _get_pod_yaml(self, pod_num: str = '') -> str:
        base_name = self.__name
        while base_name.endswith(('_scale', '_lvms')):
            base_name = base_name.rsplit('_', 1)[0]
        if pod_num:
            return os.path.join(self._run_artifacts_path, f'{base_name}_{pod_num}.yaml')
        if self._scale:
            return os.path.join(self._run_artifacts_path, f'{base_name}_0.yaml')
        return os.path.join(self._run_artifacts_path, f'{base_name}.yaml')

    FIO_RESULTS_START = '@@~@@FIO-RESULTS-START@@~@@'
    FIO_RESULTS_END = '@@~@@FIO-RESULTS-END@@~@@'

    def _create_pod_run_artifacts_json(self, pod_name: str):
        """
        This method creates pod run artifacts from FIO JSON output.
        Extracts JSON between FIO-RESULTS-START/END delimiters in pod log.
        """
        result_list = []
        pod_log_file = self._create_pod_log(pod=pod_name, log_type='.log')
        workload_name = self._environment_variables_dict.get('workload', '').replace('_', '-')
        try:
            with open(pod_log_file, 'r') as f:
                content = f.read()
            start_idx = content.find(self.FIO_RESULTS_START)
            end_idx = content.find(self.FIO_RESULTS_END)
            if start_idx == -1 or end_idx == -1:
                logger.warning(f'FIO result delimiters not found in {pod_log_file}')
                return result_list
            json_str = content[start_idx + len(self.FIO_RESULTS_START):end_idx].strip()
            summary = json.loads(json_str)
        except (json.JSONDecodeError, FileNotFoundError) as e:
            logger.warning(f'Failed to parse FIO JSON from {pod_log_file}: {e}')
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
                    'pod_name': pod_name,
                    'run_artifacts_url': run_artifacts_url,
                }
                result_list.append(result)
        result_json_path = os.path.join(self._run_artifacts_path, f'{pod_name}.json')
        with open(result_json_path, 'w') as f:
            json.dump(result_list, f, indent=2)
        logger.info(f'FIO results saved to {result_json_path}')
        return result_list

    def _collect_raw_via_helper(self, pvc_name: str, pod_name: str):
        """Helper pod for ODF: mount same PVC after original pod Completed to tar raw files."""
        helper_name = f'fio-helper-{self._trunc_uuid}'
        # Avoid collision for scale: include pod suffix
        if '-' in pod_name and pod_name.rsplit('-', 1)[-1].isdigit():
            helper_name = f'{helper_name}-{pod_name.rsplit("-", 1)[-1]}'
        helper_yaml = os.path.join(self._run_artifacts_path, f'{helper_name}.yaml')
        helper_spec = f"""apiVersion: v1
kind: Pod
metadata:
  name: {helper_name}
  namespace: {self.__namespace}
  labels:
    app: {helper_name}
spec:
  containers:
  - name: helper
    image: {self._environment_variables_dict.get('fedora', 'quay.io/benchmark-runner/fedora:43')}
    command: ["/bin/bash", "-c", "sleep 3600"]
    volumeMounts:
    - name: data
      mountPath: /workload
  volumes:
  - name: data
    persistentVolumeClaim:
      claimName: {pvc_name}
  restartPolicy: Never
"""
        try:
            with open(helper_yaml, 'w') as f:
                f.write(helper_spec)
            self._oc.create_async(yaml=helper_yaml)
            self._oc.wait_for_ready(label=f'app={helper_name}', label_uuid=False)
            return helper_name, helper_yaml
        except Exception as e:
            logger.warning(f'Failed to create helper pod for raw collection {pvc_name}: {e}')
            return None, None

    @logger_time_stamp
    def _collect_raw_fio_results(self, pod_name: str):
        """
        Package the raw per-job FIO JSON files (results/<bs>_<op>.json) on the pod and copy them
        into the run artifacts, so they are included in the uploaded tar.gz.
        For ODF (PVC) we use a helper pod after Completed; for ephemeral we must be Running.
        """
        # Determine PVC name for helper (ODF case) — infer from pod name, verify PVC exists in cluster
        pvc_name = None
        # fio-pod-pvc-claim or fio-pod-pvc-claim-<scale>
        if pod_name.rsplit('-', 1)[-1].isdigit():
            scale_num = pod_name.rsplit('-', 1)[-1]
            pvc_name = f'fio-pod-pvc-claim-{scale_num}'
        else:
            pvc_name = 'fio-pod-pvc-claim'
        # Verify PVC actually exists (ODF), otherwise treat as ephemeral (emptyDir)
        try:
            pvc_check = self._oc.run(f'oc get pvc {pvc_name} -n {self.__namespace} -o name 2>&1')
            if pvc_name not in pvc_check:
                pvc_name = None
        except Exception:
            pvc_name = None

        remote_tar = '/tmp/raw_fio_results.tar.gz'
        local_tar = os.path.join(self._run_artifacts_path, f'{pod_name}-raw_fio_results.tar.gz')
        tar_cmd = (
            f"bash -c 'ls /workload/*.json 2>/dev/null | grep -v fio_summary.json > /tmp/raw_list.txt; "
            f"if [ ! -s /tmp/raw_list.txt ]; then echo no-raw-files: $(ls -lh /workload/*.json 2>&1 | head -5); "
            f"else tar -czf {remote_tar} -C /workload $(cat /tmp/raw_list.txt | xargs -n1 basename | tr \"\\n\" \" \") 2>&1 && echo zipped: $(wc -l < /tmp/raw_list.txt) files || echo tar-failed; fi'"
        )
        helper_name = None
        helper_yaml = None
        target_pod = pod_name
        try:
            # Try direct exec first (Running pod, ephemeral or ODF before Completed)
            output = None
            try:
                output = self._oc.exec(command=tar_cmd, pod_name=pod_name, namespace=self.__namespace)
            except Exception as e:
                output = str(e)
                # If Completed and ODF, fallback to helper pod
                if 'cannot exec into a container in a completed pod' in output and pvc_name:
                    logger.info(f'Pod {pod_name} Completed, trying helper PVC {pvc_name} for raw collection')
                    helper_name, helper_yaml = self._collect_raw_via_helper(pvc_name, pod_name)
                    if helper_name:
                        target_pod = helper_name
                        output = self._oc.exec(command=tar_cmd, pod_name=helper_name, namespace=self.__namespace)
                else:
                    raise

            if not output or 'zipped' not in output:
                logger.warning(f'No raw FIO JSON files to collect on pod {pod_name}: {output}')
                return
            logger.info(f'Raw tar output on pod {pod_name} (via {target_pod}): {output.strip()}')
            # oc cp from target (helper if used, else original)
            self._oc.run(f'oc cp -n {self.__namespace} {target_pod}:{remote_tar} {local_tar} 2>&1')
            if not os.path.exists(local_tar):
                logger.warning(f'Failed to SCP raw FIO results from pod {pod_name}')
                return
            raw_dir = os.path.join(self._run_artifacts_path, 'raw_fio_results', pod_name)
            os.makedirs(raw_dir, exist_ok=True)
            with tarfile.open(local_tar, 'r:gz') as archive:
                members = archive.getmembers()
                logger.info(f'Tar members on pod {pod_name}: {[m.name for m in members]}')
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
                            logger.warning(f'Failed to extract {member.name} from {pod_name}: {e}')
                            continue
            os.remove(local_tar)
            logger.info(f'Raw FIO results saved to {raw_dir} ({len(os.listdir(raw_dir))} files)')
        except Exception as err:
            logger.warning(f'Failed to collect raw FIO results from pod {pod_name}: {err}')
        finally:
            if helper_name:
                try:
                    self._oc.delete_async(yaml=helper_yaml)
                    if os.path.exists(helper_yaml):
                        os.remove(helper_yaml)
                except Exception:
                    pass

    def save_error_logs(self):
        if self._es_host:
            self.__data_dict['run_artifacts_url'] = os.path.join(self._run_artifacts_url,
                                                                f'{self._get_run_artifacts_hierarchy(workload_name=self._get_workload_file_name(self.__workload_name), is_file=True)}.tar.gz')
            self._upload_to_elasticsearch(index=self.__es_index, kind=self.__kind, status='failed',
                                          result=self.__data_dict)
            self._verify_elasticsearch_data_uploaded(index=self.__es_index, uuid=self._uuid)

    def __create_pod_scale(self, pod_num: str):
        try:
            self._oc.create_async(yaml=self._get_pod_yaml(pod_num))
            self._oc.wait_for_pod_create(pod_name=f'{self.__pod_name}-{pod_num}')
        except Exception as err:
            raise err

    def _wait_for_file_in_pod(self, pod_name: str, file_path: str = '/workload/fio_summary.json', timeout: int = 3600):
        """Poll pod via oc exec until file exists or timeout; pod may still be Running."""
        import time as _time
        start = _time.time()
        while _time.time() - start < timeout:
            # If pod already Completed, exec will fail — no raw to collect via exec
            try:
                phase = self._oc.run(f'oc get pod {pod_name} -n {self.__namespace} -o jsonpath="{{.status.phase}}" 2>&1').strip()
                if phase in ('Succeeded', 'Failed', 'Completed'):
                    logger.info(f'Pod {pod_name} already {phase}, skipping raw wait (file may not be reachable via exec)')
                    return False
            except Exception:
                pass
            try:
                out = self._oc.exec(command=f'test -f {file_path} && echo exists || echo missing', pod_name=pod_name, namespace=self.__namespace)
                if out and 'exists' in out:
                    logger.info(f'File {file_path} found on pod {pod_name}')
                    return True
                # Log periodically to avoid appearing stuck
                if int(_time.time() - start) % 30 == 0:
                    logger.info(f'Waiting for {file_path} on pod {pod_name} ({int(_time.time() - start)}s, phase check) ...')
            except Exception as e:
                # Exec fails on Completed pods — will be caught by phase check next loop
                logger.debug(f'Exec check for {file_path} on pod {pod_name} failed: {e}')
            _time.sleep(2)
        logger.warning(f'Timeout waiting for {file_path} on pod {pod_name}')
        return False

    def __run_pod_scale(self, pod_num: str):
        try:
            self._oc.wait_for_initialized(label=f'app=fio-{self._trunc_uuid}-{pod_num}', label_uuid=False)
            self._oc.wait_for_ready(label=f'app=fio-{self._trunc_uuid}-{pod_num}', label_uuid=False)
            # Raw files are created before pod exits; collect while still Running
            self._wait_for_file_in_pod(pod_name=f'{self.__pod_name}-{pod_num}', file_path='/workload/fio_summary.json')
            self._collect_raw_fio_results(pod_name=f'{self.__pod_name}-{pod_num}')
            self._oc.wait_for_pod_completed(label=f'app=fio-{self._trunc_uuid}-{pod_num}', label_uuid=False, job=False)
            self._create_pod_run_artifacts_json(pod_name=f'{self.__pod_name}-{pod_num}')
        except Exception as err:
            raise err

    def __delete_pod_scale(self, pod_num: str):
        try:
            self._oc.delete_async(yaml=self._get_pod_yaml(pod_num))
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
            base_workload = workload
            while base_workload.endswith(('_lvms', '_scale')):
                base_workload = base_workload.rsplit('_', 1)[0]
            self.__kind = 'pod'
            self.__name = base_workload
            self.__workload_name = base_workload.replace('_', '-')
            self.__pod_name = f'{self.__workload_name}-{self._trunc_uuid}'
            if self._run_type == 'test_ci':
                self.__es_index = 'fio-test-ci-results'
            else:
                self.__es_index = 'fio-results'
            self._environment_variables_dict['kind'] = self.__kind
            self._oc.create_async(yaml=os.path.join(f'{self._run_artifacts_path}', 'namespace.yaml'))
            self._oc.create_async(yaml=os.path.join(f'{self._run_artifacts_path}', 'fio_configmap.yaml'))
            if not self._scale:
                self._oc.create_pod_sync(yaml=os.path.join(f'{self._run_artifacts_path}', f'{self.__name}.yaml'), pod_name=self.__pod_name)
                self._oc.wait_for_initialized(label=f'app=fio-{self._trunc_uuid}', label_uuid=False)
                self._oc.wait_for_ready(label=f'app=fio-{self._trunc_uuid}', label_uuid=False)
                # Raw files exist before pod exits; must collect while Running
                self._wait_for_file_in_pod(pod_name=self.__pod_name, file_path='/workload/fio_summary.json')
                self._collect_raw_fio_results(pod_name=self.__pod_name)
                self.__status = self._oc.wait_for_pod_completed(label=f'app=fio-{self._trunc_uuid}', label_uuid=False, job=False)
                self.__status = 'complete' if self.__status else 'failed'
                if self._enable_prometheus_snapshot:
                    self._prometheus_metrics_operation.finalize_prometheus()
                    metric_results = self._prometheus_metrics_operation.run_prometheus_queries()
                    self._prometheus_result = self._prometheus_metrics_operation.parse_prometheus_metrics(data=metric_results)
                result_list = self._create_pod_run_artifacts_json(pod_name=self.__pod_name)
                self._collect_raw_fio_results(pod_name=self.__pod_name)
                if self._es_host:
                    for result in result_list:
                        if self._enable_prometheus_snapshot:
                            result.update(self._prometheus_result)
                        self._upload_to_elasticsearch(index=self.__es_index, kind=self.__kind, status=self.__status, result=result)
                    self._verify_elasticsearch_data_uploaded(index=self.__es_index, uuid=self._uuid)
                self._oc.delete_pod_sync(
                    yaml=os.path.join(f'{self._run_artifacts_path}', f'{self.__name}.yaml'),
                    pod_name=self.__pod_name)
            else:
                self.__scale = int(self._scale)
                pod_count = self._scale * len(self._scale_node_list)
                bulks = tuple(self.split_run_bulks(iterable=range(pod_count), limit=self._threads_limit))
                for target in (self.__create_pod_scale, self.__run_pod_scale, self.__delete_pod_scale):
                    proc = []
                    for bulk in bulks:
                        for pod_num in bulk:
                            p = Process(target=target, args=(str(pod_num),))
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
                    for pod_num in range(pod_count):
                        result_json = os.path.join(self._run_artifacts_path, f'{self.__pod_name}-{pod_num}.json')
                        if not os.path.exists(result_json):
                            continue
                        with open(result_json) as f:
                            result_list = json.load(f)
                        for result in result_list:
                            if self._enable_prometheus_snapshot:
                                result.update(self._prometheus_result)
                            self._upload_to_elasticsearch(index=self.__es_index, kind=self.__kind, status='complete', result=result)
                    self._verify_elasticsearch_data_uploaded(index=self.__es_index, uuid=self._uuid)
            self._oc.delete_async(yaml=os.path.join(f'{self._run_artifacts_path}', 'namespace.yaml'))
        except ElasticSearchDataNotUploaded as err:
            self._oc.delete_pod_sync(
                yaml=os.path.join(f'{self._run_artifacts_path}', f'{self.__name}.yaml'),
                pod_name=self.__pod_name)
            raise err
        except Exception as err:
            if self._oc.pod_exists(pod_name=self.__pod_name):
                self._create_pod_log(pod=self.__pod_name)
            self.save_error_logs()
            self._oc.delete_pod_sync(
                yaml=os.path.join(f'{self._run_artifacts_path}', f'{self.__name}.yaml'), pod_name=self.__pod_name)
            raise err
