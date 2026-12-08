# -*- coding: utf-8 -*-

# Copyright (c) IBM Corporation 2020, 2026
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.


from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest

IMPORT_NAME = "ibm_zos_core.plugins.modules.zos_backup_restore"


class DummyModule(object):
    """Used in place of Ansible's module
    so we can easily mock the desired behavior."""

    def __init__(self, rc=0, stdout="", stderr=""):
        self.rc = rc
        self.stdout = stdout
        self.stderr = stderr

    def run_command(self, *args, **kwargs):
        return (self.rc, self.stdout, self.stderr)


@pytest.fixture(scope="function")
def zos_backup_restore_mocker(zos_import_mocker):
    """Pytest fixture in charge of patching unavailable imports
    so we can run z/OS module test cases on x86 for zos_backup_restore.

    Args:
        zos_import_mocker (zos_import_mocker): A pytest fixture

    Yields:
        object: The zos_backup_restore module object
    """
    mocker, importer = zos_import_mocker
    zos_backup_restore = importer(IMPORT_NAME)
    mocker.patch(
        "{0}.AnsibleModule".format(IMPORT_NAME),
        create=True,
        return_value=DummyModule(),
    )
    mocker.patch(
        "{0}.AnsibleModuleHelper".format(IMPORT_NAME),
        create=True,
        return_value=DummyModule(),
    )
    yield zos_backup_restore


def assert_args_valid(zos_backup_restore, arguments):
    """Asserts arguments DO NOT cause parser to raise exception.

    Args:
        zos_backup_restore (zos_backup_restore_mocker): Mocker object which provides access to functions in zos_backup_restore module.
        valid_args (dict): The arguments to pass to parser.
    """
    error_raised = False
    try:
        zos_backup_restore.parse_and_validate_args(arguments)
    except Exception as e:
        print(str(e))
        error_raised = True
    assert not error_raised


def assert_args_invalid(zos_backup_restore, arguments):
    """Asserts arguments DO cause parser to raise exception.

    Args:
        zos_backup_restore (zos_backup_restore_mocker): Mocker object which provides access to functions in zos_backup_restore module.
        valid_args (dict): The arguments to pass to parser.
    """
    error_raised = False
    try:
        zos_backup_restore.parse_and_validate_args(arguments)
    except Exception as e:
        print(repr(e))
        error_raised = True
    assert error_raised


@pytest.mark.parametrize(
    "space_type", ["k", "m", "g", "trk", "cyl"]
)
def test_valid_space_types(zos_backup_restore_mocker, space_type):
    valid_args = dict(
        operation="backup",
        data_sets=dict(include="user.*"),
        space=10,
        space_type=space_type,
        backup_name="backup.name.here",
    )
    assert_args_valid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize("operation", ["backup", "restore"])
def test_valid_operation(zos_backup_restore_mocker, operation):
    valid_args = dict(
        operation=operation,
        data_sets=dict(include="user.*"),
        backup_name="backup.name.here",
    )
    if operation == "restore":
        valid_args["hlq"] = "VALIDQ"
    assert_args_valid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "backup_name",
    [
        "user.private.test",
        "user.PRIVATE",
        "/tmp/mybackup.dzp",
        "/some/very/long/but/totally/valid/path/to/a/file",
        "USER.PR@VATE.TES#T",
    ],
)
def test_valid_backup_name(zos_backup_restore_mocker, backup_name):
    valid_args = dict(
        operation="backup",
        data_sets=dict(include="user.*"),
        backup_name=backup_name,
    )
    assert_args_valid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "sms_class",
    ["MYIclASS", "M0341CSS", "storagec", "s", "$*@@%#1", "#"],
)
def test_valid_sms_classes(zos_backup_restore_mocker, sms_class):
    sms = {
        "storage_class":sms_class,
        "management_class":sms_class
        }
    valid_args = dict(
        operation="backup",
        data_sets=dict(include="user.*"),
        sms=sms
    )
    assert_args_valid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "volume",
    ["000000", "MYVOL1", "0myvol", "0@@", "42143", "M@YV#L"],
)
def test_valid_volumes(zos_backup_restore_mocker, volume):
    valid_args = dict(
        operation="backup",
        data_sets=dict(include="user.*"),
        volume=volume,
    )
    assert_args_valid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "data_set_pattern",
    [
        "user.**",
        "some.*",
        "user.p?ivate.pr?*",
        "U#@R.PRIVATE.p5234",
        ["user.**", "some.*", "user.p?ivate.pr?*", "U#@R.PRIVATE.p5234"],
    ],
)
def test_valid_data_set_patterns(zos_backup_restore_mocker, data_set_pattern):
    valid_args = dict(
        operation="backup",
        data_sets=dict(include=data_set_pattern, exclude=data_set_pattern),
    )
    assert_args_valid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize("space_type", [12, "Hf", "F", -1, "C"])
def test_invalid_space_types(zos_backup_restore_mocker, space_type):
    valid_args = dict(
        operation="backup",
        data_sets=dict(include="user.*"),
        space=10,
        space_type=space_type,
        backup_name="backup.name.here",
    )
    assert_args_invalid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize("operation", ["BACKUP", "restorE", "keep", -1, True, 100, ""])
def test_invalid_operation(zos_backup_restore_mocker, operation):
    valid_args = dict(
        operation=operation,
        data_sets=dict(include="user.*"),
        backup_name="backup.name.here",
    )
    if operation == "restore":
        valid_args["hlq"] = "VALIDQ"
    assert_args_invalid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "backup_name",
    [
        "../relative/path",
        "./",
        ".",
        "5bad.data.set",
        "superlongqualifierdefinitelyovermaxlength",
    ],
)
def test_invalid_backup_name(zos_backup_restore_mocker, backup_name):
    valid_args = dict(
        operation="backup",
        data_sets=dict(include="user.*"),
        backup_name=backup_name,
    )
    assert_args_invalid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "sms_class",
    ["5555bad", "toolongclass", "bad!char", True, False, 100, 0, -1],
)
def test_invalid_sms_classes(zos_backup_restore_mocker, sms_class):
    sms = {
        "storage_class":sms_class,
        "management_class":sms_class
        }
    valid_args = dict(
        operation="backup",
        data_sets=dict(include="user.*"),
        sms=sms
    )
    assert_args_invalid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "volume",
    [pytest.param("0000000", id='six_zeros'),
    pytest.param("", id='empty_string'),
    pytest.param("@!!&$", id='symbols'),
    pytest.param("HELLOWORLD", id='hello_world')]
)
def test_invalid_volumes(zos_backup_restore_mocker, volume):
    valid_args = dict(
        operation="backup",
        data_sets=dict(include="user.*"),
        volume=volume,
    )
    assert_args_invalid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "data_set_pattern",
    [
        "5ser.**",
        "bad!naMe",
        "definitelywaytoolongforadatasethlq",
        "/some/file/path",
        "data.set.member(mem1)",
        True,
        False,
        0,
        1,
        100,
        -100,
    ],
)
def test_invalid_data_set_patterns(zos_backup_restore_mocker, data_set_pattern):
    valid_args = dict(
        operation="backup",
        data_sets=dict(include=data_set_pattern, exclude=data_set_pattern),
    )
    assert_args_invalid(zos_backup_restore_mocker, valid_args)


@pytest.mark.parametrize(
    "write_choice", ["conditional", "unconditional", "replace"]
)
def test_valid_output_write_choices(zos_backup_restore_mocker, write_choice):
    valid_args = dict(
        operation="restore",
        backup_name="backup.name.here",
        output=dict(
            write=write_choice,
            names=[dict(old="user.old.ds", new="user.new.ds")],
        ),
    )
    assert_args_valid(zos_backup_restore_mocker, valid_args)


def test_invalid_output_write_choice(zos_backup_restore_mocker):
    invalid_args = dict(
        operation="restore",
        backup_name="backup.name.here",
        output=dict(
            write="invalid_choice",
            names=[dict(old="user.old.ds", new="user.new.ds")],
        ),
    )
    assert_args_invalid(zos_backup_restore_mocker, invalid_args)


def test_to_dunzip_args_write_conditional(zos_backup_restore_mocker):
    kwargs = dict(
        backup_name="/tmp/backup.dzp",
        output=dict(
            write="conditional",
            names=[dict(old="USER.OLD.DS", new="USER.NEW.DS")],
        ),
    )
    dunzip_args = zos_backup_restore_mocker.to_dunzip_args(**kwargs)
    assert dunzip_args.get("rename") == {"USER.OLD.DS": "USER.NEW.DS"}
    assert dunzip_args.get("no_rename") is False
    assert "renunc" not in dunzip_args
    assert "repunc" not in dunzip_args


def test_to_dunzip_args_write_unconditional(zos_backup_restore_mocker):
    kwargs = dict(
        backup_name="/tmp/backup.dzp",
        output=dict(
            write="unconditional",
            names=[dict(old="USER.OLD.DS", new="USER.NEW.DS")],
        ),
    )
    dunzip_args = zos_backup_restore_mocker.to_dunzip_args(**kwargs)
    assert dunzip_args.get("renunc") == {"USER.OLD.DS": "USER.NEW.DS"}
    assert "rename" not in dunzip_args
    assert "repunc" not in dunzip_args


def test_to_dunzip_args_write_replace(zos_backup_restore_mocker):
    kwargs = dict(
        backup_name="/tmp/backup.dzp",
        output=dict(
            write="replace",
            names=[dict(old="USER.OLD.DS", new="USER.NEW.DS")],
        ),
    )
    dunzip_args = zos_backup_restore_mocker.to_dunzip_args(**kwargs)
    assert dunzip_args.get("renunc") == {"USER.OLD.DS": "USER.NEW.DS"}
    assert dunzip_args.get("repunc") is True
    assert "rename" not in dunzip_args


def test_to_dzip_args_access(zos_backup_restore_mocker):
    kwargs = dict(
        backup_name="/tmp/backup.dzp",
        include_data_sets=["USER.DS"],
        access=dict(auth=True, share=True),
    )
    dzip_args = zos_backup_restore_mocker.to_dzip_args(**kwargs)
    assert "keywords" in dzip_args
    assert dzip_args["keywords"].get("ADMINISTRATOR") == "ADMINistrator"
    assert dzip_args["keywords"].get("SHARE") == "SHAre"


def test_to_dunzip_args_sms_classes(zos_backup_restore_mocker):
    kwargs = dict(
        backup_name="/tmp/backup.dzp",
        sms=dict(storage_class="SC1", management_class="MC1"),
    )
    dunzip_args = zos_backup_restore_mocker.to_dunzip_args(**kwargs)
    assert dunzip_args.get("storage_class_name") == "SC1"
    assert dunzip_args.get("management_class_name") == "MC1"


@pytest.mark.parametrize(
    "dataset_list, expected_str",
    [
        (["A.B"], "A.B"),
        (["A.B", "C.D"], "A.B,C.D"),
        (["A.B", "**"], "**"),
        (["**"], "**"),
    ],
)
def test_set_bypassacs_str(zos_backup_restore_mocker, dataset_list, expected_str):
    res = zos_backup_restore_mocker.set_bypassacs_str(dataset_list)
    assert res == expected_str


def test_to_dzip_args_disable_automatic_class_not_sent(zos_backup_restore_mocker):
    kwargs = dict(
        backup_name="/tmp/backup.dzp",
        include_data_sets=["USER.DS"],
        sms=dict(disable_automatic_class=["USER.DS"]),
    )
    dzip_args = zos_backup_restore_mocker.to_dzip_args(**kwargs)
    assert "bypass_acs" not in dzip_args
    assert "bypass_acs" not in dzip_args.get("keywords", {})


def test_to_dunzip_args_disable_automatic_class(zos_backup_restore_mocker):
    kwargs = dict(
        backup_name="/tmp/backup.dzp",
        sms=dict(disable_automatic_class=["USER.DS", "USER.DS2"]),
    )
    dunzip_args = zos_backup_restore_mocker.to_dunzip_args(**kwargs)
    assert dunzip_args.get("bypass_acs") == "USER.DS,USER.DS2"
    assert "bypass_acs" not in dunzip_args.get("keywords", {})


def test_to_dunzip_args_tmp_hlq(zos_backup_restore_mocker):
    kwargs = dict(
        backup_name="/tmp/backup.dzp",
        tmp_hlq="TMPX",
        output=dict(hlq="NEWH"),
    )
    dunzip_args = zos_backup_restore_mocker.to_dunzip_args(**kwargs)
    assert dunzip_args.get("tmphlq") == "TMPX"
    assert dunzip_args.get("high_level_qualifier") == "NEWH"
    assert "keep_original_hlq" not in dunzip_args


def test_restore_exception_without_return_code_line(zos_backup_restore_mocker, monkeypatch):
    class FakeResponse:
        rc = 8
        stdout_response = "ADR412E Error occurred during restore\n"
        stderr_response = ""

    class FakeZOAUException(Exception):
        def __init__(self, response):
            self.response = response
            super().__init__(str(response))

    def fake_dunzip(**kwargs):
        raise FakeZOAUException(FakeResponse())

    monkeypatch.setattr(
        zos_backup_restore_mocker.datasets, "dunzip", fake_dunzip
    )
    monkeypatch.setattr(
        zos_backup_restore_mocker.zoau_exceptions, "ZOAUException", FakeZOAUException
    )

    with pytest.raises(FakeZOAUException) as exc_info:
        zos_backup_restore_mocker.restore(
            backup_name="/tmp/x.dzp",
            include_data_sets=["A.B"],
            exclude_data_sets=None,
            volume=None,
            full_volume=False,
            temp_volume=None,
            overwrite=False,
            recover=False,
            output=None,
            space=None,
            space_type="m",
            sms=None,
            tmp_hlq=None,
            sphere=False,
            access=None,
        )
    assert "ADR412E" in str(exc_info.value)
    assert "RC=8" in str(exc_info.value)


@pytest.mark.parametrize(
    "zoau_rc, recover, should_fail",
    [
        (4, True, False),
        (4, False, True),
        (8, True, True),
        (12, False, True),
    ],
)
def test_restore_exception_uses_zoau_rc_without_return_code_line(
    zos_backup_restore_mocker, monkeypatch, zoau_rc, recover, should_fail
):
    class FakeResponse:
        rc = zoau_rc
        stdout_response = "dunzip failed\n"
        stderr_response = ""

    class FakeZOAUException(Exception):
        def __init__(self, response):
            self.response = response
            super().__init__(str(response))

    def fake_dunzip(**kwargs):
        raise FakeZOAUException(FakeResponse())

    monkeypatch.setattr(
        zos_backup_restore_mocker.datasets, "dunzip", fake_dunzip
    )
    monkeypatch.setattr(
        zos_backup_restore_mocker.zoau_exceptions, "ZOAUException", FakeZOAUException
    )

    restore_args = dict(
        backup_name="/tmp/x.dzp",
        include_data_sets=["A.B"],
        exclude_data_sets=None,
        volume=None,
        full_volume=False,
        temp_volume=None,
        overwrite=False,
        recover=recover,
        output=None,
        space=None,
        space_type="m",
        sms=None,
        tmp_hlq=None,
        sphere=False,
        access=None,
    )
    if should_fail:
        with pytest.raises(FakeZOAUException) as exc_info:
            zos_backup_restore_mocker.restore(**restore_args)
        assert "RC={0}".format(zoau_rc) in str(exc_info.value)
    else:
        zos_backup_restore_mocker.restore(**restore_args)
