
import mock
import pytest

from benchmark_runner.workloads.workloads_operations import WorkloadsOperations
from benchmark_runner.workloads.workloads_exceptions import LVMSNotInstalled
from benchmark_runner.common.ssh.ssh_exceptions import SSHSubprocessError


def _workloads_operations(scale_node_list, storage_class='lvms-nvme'):
    """Build a WorkloadsOperations instance without its heavy constructor"""
    operations = object.__new__(WorkloadsOperations)
    operations._environment_variables_dict = {'vm_storage_class': storage_class}

    class _OC:
        def is_storage_class_exists(self, storage_class):
            return True

    operations._oc = _OC()
    operations._scale = True
    operations._scale_node_list = scale_node_list
    return operations


def test_verify_lvms_rejects_empty_scale_nodes():
    """all([]) is True, so an empty SCALE_NODES list must be rejected explicitly"""
    operations = _workloads_operations(scale_node_list=[])
    with pytest.raises(LVMSNotInstalled):
        operations.verify_lvms()


def test_verify_lvms_rejects_empty_entry_in_scale_nodes():
    operations = _workloads_operations(scale_node_list=['worker-0', ''])
    with pytest.raises(LVMSNotInstalled):
        operations.verify_lvms()


def test_verify_lvms_accepts_valid_scale_nodes():
    operations = _workloads_operations(scale_node_list=['worker-0', 'worker-1'])
    assert operations.verify_lvms() is None


def test_verify_lvms_rejects_missing_storage_class():
    operations = _workloads_operations(scale_node_list=['worker-0'])
    operations._oc = mock.Mock()
    operations._oc.is_storage_class_exists.return_value = False
    with pytest.raises(LVMSNotInstalled):
        operations.verify_lvms()


def test_get_lvms_node_ignores_failed_worker_discovery():
    """A Forbidden/NotFound worker lookup must not be stored as the LVMS node"""
    operations = _workloads_operations(scale_node_list=[])
    operations._scale = False
    operations._environment_variables_dict.update({'lvms_node': '', 'pin_node1': ''})
    operations._oc = mock.Mock()
    operations._oc.get_worker_nodes.side_effect = SSHSubprocessError()
    assert operations.get_lvms_node() == ''


def test_get_lvms_node_picks_first_worker():
    operations = _workloads_operations(scale_node_list=[])
    operations._scale = False
    operations._environment_variables_dict.update({'lvms_node': '', 'pin_node1': ''})
    operations._oc = mock.Mock()
    operations._oc.get_worker_nodes.return_value = 'worker-0\nworker-1\n'
    assert operations.get_lvms_node() == 'worker-0'


def test_get_lvms_node_requests_checked_discovery():
    operations = _workloads_operations(scale_node_list=[])
    operations._scale = False
    operations._environment_variables_dict.update({'lvms_node': '', 'pin_node1': ''})
    operations._oc = mock.Mock()
    operations._oc.get_worker_nodes.return_value = 'worker-0\n'
    operations.get_lvms_node()
    operations._oc.get_worker_nodes.assert_called_once_with(is_check=True)
