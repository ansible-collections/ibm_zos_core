# -*- coding: utf-8 -*-

# Copyright (c) IBM Corporation 2019, 2026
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

import tempfile
import re
import os
import yaml
from shellescape import quote
import pytest
from datetime import datetime
import subprocess

from ibm_zos_core.tests.helpers.volumes import Volume_Handler
from ibm_zos_core.tests.helpers.dataset import get_tmp_ds_name
from ibm_zos_core.tests.helpers.utils import get_random_file_name

# ##############################################################################
# Configure the job card as needed, most common keyword parameters:
#   CLASS: Used to achieve a balance between different types of jobs and avoid
#          contention between jobs that use the same resources.
#   MSGLEVEL: controls hpw the allocation messages and termination messages are
#             printed in the job's output listing (SYSOUT).
#   MSGCLASS: assign an output class for your output listing (SYSOUT)
# ##############################################################################
TMP_DIRECTORY = "/tmp/"
JCL_FILE_CONTENTS = """//*
//******************************************************************************
//* Happy path job that prints hello world, returns RC 0 as is.
//******************************************************************************
//HELLO    JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
HELLO, WORLD
/*
//SYSUT2   DD SYSOUT=*
//
"""

JCL_FILE_CONTENTS_BACKSLASH_R = """//*
//******************************************************************************
//* Happy path job containing backslash r's, returns RC 0 after
//* zos_job_sbumit strips backslash r's, prints Hello world.
//******************************************************************************
//HELLOR    JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=* \r
//SYSUT1   DD * \r
HELLO, WORLD
/*
//SYSUT2   DD SYSOUT=*
//
"""

JCL_FILE_CONTENTS_BAD = """//*
//******************************************************************************
//* Negative path job containing !!'s.
//* Returns:
//*   ret_code->(code=null, msg=JCL ERROR <int>, msg_text=JCLERR)
//*   msg --> The JCL submitted with job id JOB00604 but there was an error,
//*           please review the error for further details: The job completion
//*           code (CC) was not in the job log. Please review the error
//*           JCL ERROR  555 and the job log.",
//******************************************************************************
//HELLO    JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=*!!
//SYSUT1   DD *
HELLO, WORLD
/*
//SYSUT2   DD SYSOUT=*
//
"""

JCL_FILE_CONTENTS_30_SEC = """//SLEEP30 JOB MSGCLASS=A,MSGLEVEL=(1,1),NOTIFY=&SYSUID,REGION=0M
//USSCMD EXEC PGM=BPXBATCH
//STDERR  DD SYSOUT=*
//STDOUT  DD SYSOUT=*
//STDPARM DD *
SH ls -la /;
sleep 30;
/*
//
"""

JCL_FILE_CONTENTS_05_SEC = """//SLEEP05 JOB MSGCLASS=A,MSGLEVEL=(1,1),NOTIFY=&SYSUID,REGION=0M
//USSCMD EXEC PGM=BPXBATCH
//STDERR  DD SYSOUT=*
//STDOUT  DD SYSOUT=*
//STDPARM DD *
SH ls -la /;
sleep 05;
/*
//
"""

# Should return a max RC of 8
JCL_FILE_CONTENTS_RC_8 = """//RCBADJCL JOB MSGCLASS=A,MSGLEVEL=(1,1),NOTIFY=&SYSUID,REGION=0M
//S1 EXEC PGM=IDCAMS
//SYSPRINT DD SYSOUT=*
//SYSIN DD *
 DELETE THIS.DATASET.DOES.NOT.EXIST
/*
"""

JCL_TEMPLATES = {
    "Default": """//{{ pgm_name }}    JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM
{# This comment should not be part of the JCL #}
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD {{ input_dataset }}
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
{{ message  }}
/*
//SYSUT2   DD SYSOUT=*
//
""",

    "Custom": """//(( pgm_name ))    JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM
//STEP0001 EXEC PGM=IEBGENER
(# This comment should not be part of the JCL #)
//SYSIN    DD (( input_dataset ))
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
(( message  ))
/*
//SYSUT2   DD SYSOUT=*
//
""",

    "Loop": """//JINJA    JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM
//STEP0001 EXEC PGM=IEFBR14
{% for item in steps %}
//SYS{{ item.step_name }}    DD {{ item.dd }}
{% endfor %}
Hello, world!
/*
//SYSUT2   DD SYSOUT=*
//
""",
    "Autoescape": """//{{ pgm_name }}    JOB (T043JM,JM00,1,0,0,0),{{ parameter }},CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM
{# This comment should not be part of the JCL #}
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD {{ input_dataset }}
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
{{ message  }}
/*
//SYSUT2   DD SYSOUT=*
//
"""
}

JCL_FILE_CONTENTS_NO_DSN = """//*
//******************************************************************************
//* Job containing a non existent DSN that will force an error.
//* Returns:
//*   ret_code->(code=null, msg=JCLERR, msg_txt=JCLERR, msg_code=None)
//*   msg --> The JCL submitted with job id JOB00532 but there was an error,
//*           please review the error for further details: The job completion
//*           code (CC) was not in the job log. Please review the error
//*           JCLERR ? and the job log.",
//******************************************************************************
//JOBLIBPM JOB MSGCLASS=A,MSGLEVEL=(1,1),NOTIFY=&SYSUID,REGION=0M
//JOBLIB DD DSN=DATASET.NOT.EXIST,DISP=SHR
//STEP1    EXEC PGM=HELLOPGM
//SYSPRINT DD SYSOUT=*
//SYSOUT   DD SYSOUT=*
//
"""

# Do not use this test case, although its fine, the problem is it does not trigger
# the correct behavior because ZOAU has a bug such that it will return the last
# job when it can not find what we requested, so this causes the wrong job
# go be found and analyzed. See JCL_FILE_CONTENTS_JCL_ERROR_INT that does actually
# force the code properly find the correct job.
# Fix coming in zoau 1.2.3
# JCL_FILE_CONTENTS_NO_JOB_CARD = """//STEP0001 EXEC PGM=IEBGENER
# //SYSIN    DD DUMMY
# //SYSPRINT DD SYSOUT=*
# //SYSUT1   DD *
# HELLO, WORLD
# /*
# //SYSUT2   DD SYSOUT=*
# //
# """

JCL_FILE_CONTENTS_JCL_ERROR_INT = """//*
//******************************************************************************
//* Another job containing no job card resulting in a JCLERROR with an value. It
//* won't always be 952, it will increment.
//* Returns:
//*   ret_code->(code=null, msg=JCLERR, msg_text=JCLERR, msg_code=null)
//*   msg --> The JCL submitted with job id JOB00728 but there was an error,
//*           please review the error for further details: The job completion
//*           code (CC) was not in the job log. Please review the error
//*           JCL ERROR  952 and the job log.
//******************************************************************************
//CLGP JOB
//CLG EXEC IGYWCLG
//COBOL.SYSIN DD DSN=IBMUSER.ANSIBLE.COBOL(HELLO),DISP=SHR
"""

JCL_FILE_CONTENTS_INVALID_USER = """//*
//******************************************************************************
//* Job containing a USER=FOOBAR that will cause JES to return a SEC ERROR which
//* is a security error.
//* Returns:
//*   ret_code->(code=None, msg=SEC, msg_txt=<msg>, msg_code=?)
//*   msg --> The JCL submitted with job id JOB01062 but there was an error,
//*           please review the error for further details: The job return code
//*           was not available in the job log, please review the job log and
//*           status SEC.
//******************************************************************************
//INVUSER JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM,USER=FOOBAR
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
HELLO, WORLD
/*
//SYSUT2   DD SYSOUT=*
//
"""

JCL_FILE_CONTENTS_TYPRUN_SCAN = """//*
//******************************************************************************
//* Job containing a TYPRUN=SCAN will cause JES to run a syntax check and
//* not actually run the JCL. The job will be put on the H output queue, DDs
//* JESJCL and JESMSGLG are available. Ansible considers this a passing job.
//* Returns:
//*   ret_code->(code=null, msg=TYPRUN=SCAN, msg_txt=<msg>, msg_code=null)
//*   msg --> The job JOB00551 was run with special job processing TYPRUN=SCAN.
//*           This will result in no completion, return code or job steps and
//*           changed will be false."
//******************************************************************************
//SCAN JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=H,MSGLEVEL=1,NOTIFY=S0JM,TYPRUN=SCAN
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
HELLO, WORLD. SCAN OPERATION
/*
//SYSUT2   DD SYSOUT=*
//
"""

JCL_FILE_CONTENTS_TYPRUN_COPY = """//*
//******************************************************************************
//* Job containing a TYPRUN=COPY will cause JES to copy the input job
//* (source content) stream directly to a sysout data set (device specified in
//* the message class parameter (H)) and schedule it for output processing, in
//* other words, the job will be put on the H output queue; DD's
//* JESMSGLG and JESJCLIN are available. Ansible considers this a failing job
//* given currently the jobs status can not be determined so it times out.
//* Returns:
//*   ret_code->(code=None, msg=None, msg_txt=<msg>, msg_code=None)
//*   msg --> The JCL submitted with job id JOB00555 but appears to be a long
//*           running job that exceeded its maximum wait time of 10 second(s).
//*           Consider using module zos_job_query to poll for a long running
//*           job or increase option 'wait_times_s' to a value greater than 11.
//******************************************************************************
//COPY JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=H,MSGLEVEL=1,NOTIFY=S0JM,TYPRUN=COPY
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
HELLO, WORLD. COPY OPERATION
/*
//SYSUT2   DD SYSOUT=*
//
"""

JCL_FILE_CONTENTS_TYPRUN_HOLD = """//*
//******************************************************************************
//* Job containing a TYPRUN=HOLD will cause JES to hold this JCL without
//* executing it until a special event occurs at which time, the operator will
//* release the job from HOLD and allow the job to continue processing.
//* Ansible considers this a failing job
//* given currently the jobs status can not be determined so it times out.
//* Returns:
//*   ret_code->(code=None, msg=None, msg_txt=<msg>, msg_code=None)
//*   msg --> The JCL submitted with job id JOB00555 but appears to be a long
//*           running job that exceeded its maximum wait time of 10 second(s).
//*           Consider using module zos_job_query to poll for a long running
//*           job or increase option 'wait_times_s' to a value greater than 11.
//******************************************************************************
//HOLD JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=H,MSGLEVEL=1,NOTIFY=S0JM,TYPRUN=HOLD
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
HELLO, WORLD. HOLD OPERATION
/*
//SYSUT2   DD SYSOUT=*
//
"""

JCL_FILE_CONTENTS_TYPRUN_JCLHOLD = """//*
//******************************************************************************
//* Job containing a TYPRUN=JCLHOLD will cause JES to will keep the submitted
//* job in the input queue until it's released by an operator or by the default
//* time assigned to the class parameter. As the operator you enter 'A' or 'R'
//* to release it from the queue.
//* Ansible considers this a failing job
//* given currently the jobs status can not be determined so it times out.
//* Returns:
//*   ret_code->(code=None, msg=None, msg_txt=<msg>, msg_code=None)
//*   msg --> The JCL submitted with job id JOB00555 but appears to be a long
//*           running job that exceeded its maximum wait time of 10 second(s).
//*           Consider using module zos_job_query to poll for a long running
//*           job or increase option 'wait_times_s' to a value greater than 11.
//******************************************************************************
//JCLHOLD JOB (T043JM,JM00,1,0,0,0),'HELLO WORLD - JRM',CLASS=R,
//             MSGCLASS=H,MSGLEVEL=1,NOTIFY=S0JM,TYPRUN=JCLHOLD
//STEP0001 EXEC PGM=IEBGENER
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
HELLO, WORLD. JCLHOLD OPERATION
/*
//SYSUT2   DD SYSOUT=*
//
"""

JCL_FULL_INPUT = """//HLQ0  JOB MSGLEVEL=(1,1),
//  MSGCLASS=A,CLASS=A,NOTIFY=&SYSUID
//STEP1 EXEC PGM=BPXBATCH,PARM='PGM /bin/sleep 5'"""

C_SRC_INVALID_UTF8 = """#include <stdio.h>
int main()
{
    /* Generate and print all EBCDIC characters to stdout to
     * ensure non-printable chars can be handled by Python.
     * This will included the non-printable hex from DBB docs:
     * nl=0x15, cr=0x0D, lf=0x25, shiftOut=0x0E, shiftIn=0x0F
    */

    for (int i = 0; i <= 255; i++) {
        printf("Hex 0x%X is character: (%c)\\\\n",i,(char)(i));
    }

    return 0;
}
"""

JCL_INVALID_UTF8_CHARS_EXC = """//*
//******************************************************************************
//* Job that runs a C program that returns characters outside of the UTF-8 range
//* expected by Python. This job tests a bugfix present in ZOAU v1.3.0 and
//* later that deals properly with these chars.
//* The JCL needs to be formatted to give it the directory where the C program
//* is located.
//******************************************************************************
//NOEBCDIC JOB (T043JM,JM00,1,0,0,0),'NOEBCDIC - JRM',
//             MSGCLASS=H,MSGLEVEL=1,NOTIFY=&SYSUID
//NOPRINT  EXEC PGM=BPXBATCH
//STDPARM DD *
SH (
cd {0};
./noprint;
exit 0;
)
//STDIN  DD DUMMY
//STDOUT DD SYSOUT=*
//STDERR DD SYSOUT=*
//
"""

PLAYBOOK_ASYNC_TEST = """- hosts: zvm
  collections:
    - ibm.ibm_zos_core
  gather_facts: False
  environment:
    _BPXK_AUTOCVT: "ON"
    ZOAU_HOME: "{0}"
    PYTHONPATH: "{0}/lib/{2}"
    LIBPATH: "{0}/lib:{1}/lib:/lib:/usr/lib:."
    PATH: "{0}/bin:/bin:/usr/lpp/rsusr/ported/bin:/var/bin:/usr/lpp/rsusr/ported/bin:/usr/lpp/java/java180/J8.0_64/bin:{1}/bin:"
    _CEE_RUNOPTS: "FILETAG(AUTOCVT,AUTOTAG) POSIX(ON)"
    _TAG_REDIR_ERR: "txt"
    _TAG_REDIR_IN: "txt"
    _TAG_REDIR_OUT: "txt"
    LANG: "C"
    PYTHONSTDINENCODING: "cp1047"

  tasks:
    - name: Submit async job.
      ibm.ibm_zos_core.zos_job_submit:
        src: {3}
        remote_src: false
      async: 45
      poll: 0
      register: job_task

    - name: Query async task.
      async_status:
        jid: "{{{{ job_task.ansible_job_id }}}}"
      register: job_result
      until: job_result.finished | bool
      retries: 20
      delay: 5
"""

INVENTORY_ASYNC_TEST = """all:
  hosts:
    zvm:
      ansible_host: {0}
      ansible_ssh_private_key_file: {1}
      ansible_user: {2}
      ansible_python_interpreter: {3}"""

# Playbook that validates nested variable resolution (templar) for zos_job_submit.
# The JCL template uses {{ pgm_name }}, and pgm_name is composed from another
# variable: pgm_prefix + "GENER".  Without templar pre-processing the submit
# would receive the literal string "{{ pgm_prefix }}GENER" rather than "IEBGENER".
PLAYBOOK_JOB_SUBMIT_NESTED_VAR = """- hosts: zvm
  collections:
    - ibm.ibm_zos_core
  gather_facts: False
  vars:
    pgm_prefix: "IEBGE"
    pgm_name: "{{{{ pgm_prefix }}}}NER"
  environment:
    _BPXK_AUTOCVT: "ON"
    ZOAU_HOME: "{0}"
    PYTHONPATH: "{0}/lib/{2}"
    LIBPATH: "{0}/lib:{1}/lib:/lib:/usr/lib:."
    PATH: "{0}/bin:/bin:/usr/lpp/rsusr/ported/bin:/var/bin:/usr/lpp/rsusr/ported/bin:/usr/lpp/java/java180/J8.0_64/bin:{1}/bin:"
    _CEE_RUNOPTS: "FILETAG(AUTOCVT,AUTOTAG) POSIX(ON)"
    _TAG_REDIR_ERR: "txt"
    _TAG_REDIR_IN: "txt"
    _TAG_REDIR_OUT: "txt"
    LANG: "C"
    PYTHONSTDINENCODING: "cp1047"

  tasks:
    - name: Submit JCL with nested variable reference resolved by templar.
      ibm.ibm_zos_core.zos_job_submit:
        src: {3}
        remote_src: false
        use_template: true
        template_parameters:
          autoescape: false
      register: job_result

    - name: Assert the job completed successfully.
      ansible.builtin.assert:
        that:
          - job_result.changed == true
          - job_result.jobs | length > 0
          - job_result.jobs[0].ret_code.msg == "CC"
          - job_result.jobs[0].ret_code.code == 0
"""

# Playbook that validates loop-item dict unpacking for zos_job_submit templates.
# Each loop item carries a "message" key; the JCL template references
# {{ message }} directly (flat name) instead of {{ item.message }}.
PLAYBOOK_JOB_SUBMIT_LOOP_ITEMS = """- hosts: zvm
  collections:
    - ibm.ibm_zos_core
  gather_facts: False
  environment:
    _BPXK_AUTOCVT: "ON"
    ZOAU_HOME: "{0}"
    PYTHONPATH: "{0}/lib/{2}"
    LIBPATH: "{0}/lib:{1}/lib:/lib:/usr/lib:."
    PATH: "{0}/bin:/bin:/usr/lpp/rsusr/ported/bin:/var/bin:/usr/lpp/rsusr/ported/bin:/usr/lpp/java/java180/J8.0_64/bin:{1}/bin:"
    _CEE_RUNOPTS: "FILETAG(AUTOCVT,AUTOTAG) POSIX(ON)"
    _TAG_REDIR_ERR: "txt"
    _TAG_REDIR_IN: "txt"
    _TAG_REDIR_OUT: "txt"
    LANG: "C"
    PYTHONSTDINENCODING: "cp1047"

  tasks:
    - name: Submit templated JCL with loop - direct var name.
      ibm.ibm_zos_core.zos_job_submit:
        src: {3}
        remote_src: false
        wait_time: 60
        use_template: true
      loop:
        - ds_name: "{4}"
          mclass: "H"
      register: loop_result

    - name: Assert job completed successfully.
      ansible.builtin.assert:
        that:
          - item.changed == true
          - item.jobs | length > 0
          - item.jobs[0].ret_code.msg == "CC"
          - item.jobs[0].ret_code.code == 0
      loop: "{{{{ loop_result.results }}}}"
"""

# JCL template staged with zos_copy (use_template) before it is submitted from
# the remote host. Mirrors the scenario in issue #2563 / #2607.
JCL_TEMPLATE_PTY = """//REPRO   JOB (ACCT),'TTY REPRO',CLASS=A,MSGCLASS=K,
//             MSGLEVEL=(1,1),NOTIFY=&SYSUID
//STEP1   EXEC PGM=IEFBR14
//SYSPRINT DD SYSOUT=*
"""

# Playbook that reproduces the customer flow: render and stage a JCL template
# with zos_copy, then submit it with remote_src. Ansible runs module execution
# over a pseudo-TTY (ssh -tt) , which merges stderr into stdout, so
# with -vvv the module logger's DEBUG records land in the module result stream.
# Before the fix a continuation line of a multi-line log record that started
# with '{' was taken as the start of the module JSON and the task failed with
# "Module result deserialization failed".
PLAYBOOK_JOB_SUBMIT_PTY = """- hosts: zvm
  collections:
    - ibm.ibm_zos_core
  gather_facts: False
  environment:
    _BPXK_AUTOCVT: "ON"
    ZOAU_HOME: "{0}"
    PYTHONPATH: "{0}/lib/{2}"
    LIBPATH: "{0}/lib:{1}/lib:/lib:/usr/lib:."
    PATH: "{0}/bin:/bin:/usr/lpp/rsusr/ported/bin:/var/bin:/usr/lpp/rsusr/ported/bin:/usr/lpp/java/java180/J8.0_64/bin:{1}/bin:"
    _CEE_RUNOPTS: "FILETAG(AUTOCVT,AUTOTAG) POSIX(ON)"
    _TAG_REDIR_ERR: "txt"
    _TAG_REDIR_IN: "txt"
    _TAG_REDIR_OUT: "txt"
    LANG: "C"

  tasks:
    - block:
        - name: Create remote working dir.
          ansible.builtin.file:
            path: "{4}"
            state: directory
            mode: "0755"

        - name: Copy, render and stage the JCL template.
          ibm.ibm_zos_core.zos_copy:
            src: "{3}"
            dest: "{4}/repro_job.jcl"
            use_template: true
            template_parameters:
              autoescape: false
            replace: true

        - name: Submit the staged JCL.
          ibm.ibm_zos_core.zos_job_submit:
            src: "{4}/repro_job.jcl"
            remote_src: true
            wait_time: 30
            return_output: false
            max_rc: 4
          register: job_result

        - name: Assert the job RC is reported and the result was deserialized.
          ansible.builtin.assert:
            that:
              - job_result.jobs | length > 0
              - job_result.jobs[0].ret_code.msg == "CC"
              - job_result.jobs[0].ret_code.code == 0

      always:
        - name: Cleanup.
          ansible.builtin.file:
            path: "{4}"
            state: absent
          ignore_errors: true
"""


@pytest.mark.parametrize(
    "location", [
        {
            "default_location":True
        },
        {
            "default_location":False
        },
    ]
)
def test_job_submit_pds(ansible_zos_module, location):
    """
    Test zos_job_submit with a PDS(MEMBER), also test the default
    value for 'location', ensure it works with and without the
    value "data_set". If default_location is True, then don't
    pass a 'location:data_set' allow its default to come through.
    """
    try:
        results = None
        hosts = ansible_zos_module
        data_set_name = get_tmp_ds_name()
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        hosts.all.file(path=temp_path, state="directory")
        hosts.all.shell(
            cmd="echo {0} > {1}/SAMPLE".format(quote(JCL_FILE_CONTENTS), temp_path)
        )

        hosts.all.zos_data_set(
            name=data_set_name, state="present", type="pds", replace=True
        )

        hosts.all.shell(
            cmd="cp {0}/SAMPLE \"//'{1}(SAMPLE)'\"".format(temp_path, data_set_name)
        )
        if bool(location.get("default_location")):
            results = hosts.all.zos_job_submit(
                src="{0}(SAMPLE)".format(data_set_name), remote_src=True, wait_time=30
            )
        else:
            results = hosts.all.zos_job_submit(
                src="{0}(SAMPLE)".format(data_set_name), remote_src=True, wait_time=30
            )

        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") is not None
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")
        hosts.all.zos_data_set(name=data_set_name, state="absent")


def test_job_submit_pds_special_characters(ansible_zos_module):
    try:
        hosts = ansible_zos_module
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        data_set_name_special_chars = get_tmp_ds_name(symbols=True)
        hosts.all.file(path=temp_path, state="directory")
        hosts.all.shell(
            cmd="echo {0} > {1}/SAMPLE".format(quote(JCL_FILE_CONTENTS), temp_path)
        )
        results = hosts.all.zos_data_set(
            name=data_set_name_special_chars, state="present", type="pds", replace=True
        )
        hosts.all.shell(
            cmd="cp {0}/SAMPLE \"//'{1}(SAMPLE)'\"".format(
                temp_path, data_set_name_special_chars.replace('$', '\\$')
            )
        )
        results = hosts.all.zos_job_submit(
            src="{0}(SAMPLE)".format(data_set_name_special_chars),
            remote_src=True,
        )
        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") is not None
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")
        hosts.all.zos_data_set(name=data_set_name_special_chars, state="absent")


def test_job_submit_uss(ansible_zos_module):
    try:
        hosts = ansible_zos_module
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        hosts.all.file(path=temp_path, state="directory")
        hosts.all.shell(
            cmd="echo {0} > {1}/SAMPLE".format(quote(JCL_FILE_CONTENTS), temp_path)
        )
        results = hosts.all.zos_job_submit(
            src=f"{temp_path}/SAMPLE", remote_src=True, volume=None
        )
        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") is not None
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")


def test_job_submit_and_forget_uss(ansible_zos_module):
    try:
        hosts = ansible_zos_module
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        hosts.all.file(path=temp_path, state="directory")
        hosts.all.shell(
            cmd="echo {0} > {1}/SAMPLE".format(quote(JCL_FILE_CONTENTS), temp_path)
        )
        results = hosts.all.zos_job_submit(
            src=f"{temp_path}/SAMPLE", remote_src=True, volume=None, wait_time=0,
        )
        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is None
            assert job.get("content_type") is None
            assert job.get("duration") is None
            assert job.get("execution_time") is None
            assert job.get("job_class") is None
            assert job.get("svc_class") is None
            assert job.get("system") is  None
            assert job.get("subsystem") is  None
            assert job.get("origin_node") is  None
            assert job.get("cpu_time") is None
            assert job.get("execution_node") is None
            assert job.get("priority") is None
            assert job.get("asid") is None
            assert job.get("creation_date") is None
            assert job.get("creation_time") is None
            assert job.get("queue_position") is None
            assert job.get("program_name") is None
            assert job.get("dds") is not None
            assert len(job.get("dds")) == 0
            assert job.get("steps") is not None
            assert len(job.get("steps")) == 0
            rc = job.get("ret_code")
            assert rc.get("msg") is None
            assert rc.get("code") is None
            assert rc.get("msg_code") is None
            assert rc.get("msg_txt") is None
    finally:
        hosts.all.file(path=temp_path, state="absent")


def test_job_submit_local(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name, remote_src=False, wait_time=10)

    for result in results.contacted.values():
        assert result.get("changed") is True
        assert result.get("msg", False) is False
        assert result.get("jobs") is not None

        job = result.get("jobs")[0]
        assert job.get("job_id") is not None
        assert job.get("job_name") is not None
        assert job.get("content_type") is not None
        assert job.get("duration") is not None
        assert job.get("execution_time") is not None
        assert job.get("job_class") is not None
        assert job.get("svc_class") is None
        assert job.get("system") is not None
        assert job.get("subsystem") is not None
        assert job.get("origin_node") is not None
        assert job.get("cpu_time") is not None
        assert job.get("execution_node") is not None
        assert job.get("priority") is not None
        assert job.get("asid") is not None
        assert job.get("creation_date") is not None
        assert job.get("creation_time") is not None
        assert job.get("queue_position") is not None
        assert job.get("program_name") is not None

        dds = job.get("dds")[0]
        assert dds.get("dd_name") is not None
        assert dds.get("record_count") != 0
        assert dds.get("id") is not None
        assert dds.get("stepname") is not None
        assert dds.get("procstep") is not None
        assert dds.get("byte_count") != 0
        assert dds.get("content") is not None

        step = job.get("steps")[0]
        assert step.get("step_name") is not None
        assert step.get("step_cc") is not None

        rc = job.get("ret_code")
        assert rc.get("msg") == "CC"
        assert rc.get("code") == 0
        assert rc.get("msg_code") == "0000"
        assert rc.get("msg_txt") == "CC"


def test_job_submit_local_extra_r(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS_BACKSLASH_R)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name, remote_src=False, wait_time=10)

    for result in results.contacted.values():
        assert result.get("changed") is True
        assert result.get("msg", False) is False
        assert result.get("jobs") is not None

        job = result.get("jobs")[0]
        assert job.get("job_id") is not None
        assert job.get("job_name") is not None
        assert job.get("content_type") is not None
        assert job.get("duration") is not None
        assert job.get("execution_time") is not None
        assert job.get("job_class") is not None
        assert job.get("svc_class") is None
        assert job.get("system") is not None
        assert job.get("subsystem") is not None
        assert job.get("origin_node") is not None
        assert job.get("cpu_time") is not None
        assert job.get("execution_node") is not None
        assert job.get("priority") is not None
        assert job.get("asid") is not None
        assert job.get("creation_date") is not None
        assert job.get("creation_time") is not None
        assert job.get("queue_position") is not None
        assert job.get("program_name") is not None

        dds = job.get("dds")[0]
        assert dds.get("dd_name") is not None
        assert dds.get("record_count") != 0
        assert dds.get("id") is not None
        assert dds.get("stepname") is not None
        assert dds.get("procstep") is not None
        assert dds.get("byte_count") != 0
        assert dds.get("content") is not None

        step = job.get("steps")[0]
        assert step.get("step_name") is not None
        assert step.get("step_cc") is not None

        rc = job.get("ret_code")
        assert rc.get("msg") == "CC"
        assert rc.get("code") == 0
        assert rc.get("msg_code") == "0000"
        assert rc.get("msg_txt") == "CC"


def test_job_submit_local_badjcl(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS_BAD)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name, remote_src=False, wait_time=10)

    for result in results.contacted.values():
        assert result.get("changed") is False
        assert result.get("msg") is not None
        assert result.get("failed") is True
        assert re.search(r'completion code', repr(result.get("msg")))


def test_job_submit_pds_volume(ansible_zos_module, volumes_on_systems):
    try:
        hosts = ansible_zos_module
        data_set_name = get_tmp_ds_name()
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        volumes = Volume_Handler(volumes_on_systems)
        volume_1 = volumes.get_available_vol()
        hosts.all.file(path=temp_path, state="directory")

        hosts.all.shell(
            cmd="echo {0} > {1}/SAMPLE".format(quote(JCL_FILE_CONTENTS), temp_path)
        )

        hosts.all.zos_data_set(
            name=data_set_name, state="present", type="pds", replace=True, volumes=volume_1
        )

        hosts.all.shell(
            cmd="cp {0}/SAMPLE \"//'{1}(SAMPLE)'\"".format(temp_path, data_set_name)
        )

        hosts.all.zos_data_set(
            name=data_set_name, state="uncataloged", type="pds"
        )

        results = hosts.all.zos_job_submit(
            src=data_set_name+"(SAMPLE)",
            remote_src=True,
            volume=volume_1
        )
        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") is not None
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")
        hosts.all.zos_data_set(name=data_set_name, state="absent")


def test_job_submit_pds_5_sec_job_wait_15(ansible_zos_module):
    try:
        hosts = ansible_zos_module
        data_set_name = get_tmp_ds_name()
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        hosts.all.file(path=temp_path, state="directory")
        wait_time_s = 15

        hosts.all.shell(
            cmd=f"echo {quote(JCL_FILE_CONTENTS_05_SEC)} > {temp_path}/BPXSLEEP"
        )

        hosts.all.zos_data_set(
            name=data_set_name, state="present", type="pds", replace=True
        )

        hosts.all.shell(
            cmd=f"cp {temp_path}/BPXSLEEP \"//'{data_set_name}(BPXSLEEP)'\""
        )

        hosts = ansible_zos_module
        results = hosts.all.zos_job_submit(src=data_set_name+"(BPXSLEEP)",
                    remote_src=True, wait_time=wait_time_s)

        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") <= wait_time_s
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")
        hosts.all.zos_data_set(name=data_set_name, state="absent")


def test_job_submit_pds_30_sec_job_wait_60(ansible_zos_module):
    try:
        hosts = ansible_zos_module
        data_set_name = get_tmp_ds_name()
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        hosts.all.file(path=temp_path, state="directory")
        wait_time_s = 60

        hosts.all.shell(
            cmd=f"echo {quote(JCL_FILE_CONTENTS_30_SEC)} > {temp_path}/BPXSLEEP"
        )

        hosts.all.zos_data_set(
            name=data_set_name, state="present", type="pds", replace=True
        )

        hosts.all.shell(
            cmd=f"cp {temp_path}/BPXSLEEP \"//'{data_set_name}(BPXSLEEP)'\""
        )

        hosts = ansible_zos_module
        results = hosts.all.zos_job_submit(src=data_set_name+"(BPXSLEEP)",
                    remote_src=True, wait_time=wait_time_s)

        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") <= wait_time_s
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")
        hosts.all.zos_data_set(name=data_set_name, state="absent")


def test_job_submit_pds_30_sec_job_wait_10_negative(ansible_zos_module):
    """This submits a 30 second job and only waits 10 seconds"""
    try:
        hosts = ansible_zos_module
        data_set_name = get_tmp_ds_name()
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        hosts.all.file(path=temp_path, state="directory")
        wait_time_s = 10

        hosts.all.shell(
            cmd=f"echo {quote(JCL_FILE_CONTENTS_30_SEC)} > {temp_path}/BPXSLEEP"
        )

        hosts.all.zos_data_set(
            name=data_set_name, state="present", type="pds", replace=True
        )

        hosts.all.shell(
            cmd=f"cp {temp_path}/BPXSLEEP \"//'{data_set_name}(BPXSLEEP)'\""
        )

        hosts = ansible_zos_module
        results = hosts.all.zos_job_submit(src=data_set_name+"(BPXSLEEP)",
                    remote_src=True, wait_time=wait_time_s)

        for result in results.contacted.values():
            assert result.get("changed") is False
            assert result.get("msg") is not None
            assert result.get("failed") is True
            assert re.search(r'exceeded', repr(result.get("msg")))
            assert result.get("jobs") is not None
            job = result.get("jobs")[0]

            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") >= wait_time_s
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is not None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is None
            assert len(job.get("steps")) == 0

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") == 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") == 0
            assert dds.get("content") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "AC"
            assert rc.get("code") is None
            assert rc.get("msg_code") is None
            assert rc.get("msg_txt") is not None
    finally:
        hosts.all.file(path=temp_path, state="absent")
        hosts.all.zos_data_set(name=data_set_name, state="absent")


@pytest.mark.parametrize("args", [
    {
        "max_rc":None,
        "wait_time_s":20
    },
    {
        "max_rc":4,
        "wait_time_s":20
    },
    {
        "max_rc":12,
        "wait_time_s":20
    }
])
def test_job_submit_max_rc(ansible_zos_module, args):
    """This"""
    try:
        hosts = ansible_zos_module
        tmp_file = tempfile.NamedTemporaryFile(delete=True)
        with open(tmp_file.name, "w",encoding="utf-8") as f:
            f.write(JCL_FILE_CONTENTS_RC_8)

        results = hosts.all.zos_job_submit(
            src=tmp_file.name,
            remote_src=False,
            max_rc=args["max_rc"],
            wait_time=args["wait_time_s"]
        )

        for result in results.contacted.values():
            # Should fail normally as a non-zero RC will result in job submit failure
            if args["max_rc"] is None:
                assert result.get("changed") is False
                assert result.get("msg") is not None
                assert result.get("failed") is True
                # On busy systems, it is possible that the duration even for a job with a non-zero return code
                # will take considerable time to obtain the job log and thus you could see either error msg below
                #Expecting: - "The job return code 8 was non-zero in the job output, this job has failed"
                #           - Consider using module zos_job_query to poll for a long running job or
                #             increase option \\'wait_times_s` to a value greater than 10.",
                duration = result.get("jobs")[0].get('duration')

                if duration >= args["wait_time_s"]:
                    re.search(r'long running job', repr(result.get("msg")))
                else:
                    assert re.search(r'non-zero', repr(result.get("msg")))

            # Should fail with normally as well, job fails with an RC 8 yet max is set to 4
            elif args["max_rc"] == 4:
                # Expecting "The job return code,
                # 'ret_code[code]' 8 for the submitted job is greater
                # than the value set for option 'max_rc' 4.
                # Increase the value for 'max_rc' otherwise
                # this job submission has failed.
                assert result.get("changed") is False
                assert result.get("msg") is not None
                assert result.get("failed") is True
                assert re.search(
                    r'the submitted job is greater than the value set for option',
                    repr(result.get("msg"))
                )

            elif args["max_rc"] == 12:
                # Will not fail and as the max_rc is set to 12 and the rc is 8 is a change true
                # there are other possibilities like an ABEND or JCL ERROR will fail this even
                # with a MAX RC
                assert result.get("changed") is True
                assert result.get("msg", False) is False
                assert result.get("jobs") is not None

                job = result.get("jobs")[0]
                assert job.get("job_id") is not None
                assert job.get("job_name") is not None
                assert job.get("content_type") is not None
                assert job.get("duration") is not None
                assert job.get("execution_time") is not None
                assert job.get("job_class") is not None
                assert job.get("svc_class") is None
                assert job.get("system") is not None
                assert job.get("subsystem") is not None
                assert job.get("origin_node") is not None
                assert job.get("cpu_time") is not None
                assert job.get("execution_node") is not None
                assert job.get("priority") is not None
                assert job.get("asid") is not None
                assert job.get("creation_date") is not None
                assert job.get("creation_time") is not None
                assert job.get("queue_position") is not None
                assert job.get("program_name") is not None

                dds = job.get("dds")[0]
                assert dds.get("dd_name") is not None
                assert dds.get("record_count") != 0
                assert dds.get("id") is not None
                assert dds.get("stepname") is not None
                assert dds.get("procstep") is not None
                assert dds.get("byte_count") != 0
                assert dds.get("content") is not None

                step = job.get("steps")[0]
                assert step.get("step_name") is not None
                assert step.get("step_cc") is not None

                rc = job.get("ret_code")
                assert rc.get("msg") == "CC"
                assert rc.get("code") < 12
                assert rc.get("msg_code") != "0000"
                assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=tmp_file.name, state="absent")


@pytest.mark.template
@pytest.mark.parametrize("args", [
    {
        "template":"Default",
        "options":{
            "keep_trailing_newline":False
        }
    },
    {
        "template":"Custom",
        "options":{
            "keep_trailing_newline":False,
            "variable_start_string":"((",
            "variable_end_string":"))",
            "comment_start_string":"(#",
            "comment_end_string":"#)"
        }
    },
    {
        "template":"Loop",
        "options":{
            "keep_trailing_newline":False
        }
    },
    {
        "template":"Autoescape",
        "options":{
            "keep_trailing_newline":False,
            "autoescape":False
        }
    }
])
def test_job_submit_jinja_template(ansible_zos_module, args):
    try:
        hosts = ansible_zos_module

        tmp_file = tempfile.NamedTemporaryFile(delete=False)
        with open(tmp_file.name, "w",encoding="utf-8") as f:
            f.write(JCL_TEMPLATES[args["template"]])

        template_vars = {
            "pgm_name":"HELLO",
            "input_dataset":"DUMMY",
            "message":"Hello, world",
            "parameter":"'HELLO WORLD - &JRM'",
            "steps":[
                {
                    "step_name":"IN",
                    "dd":"DUMMY"
                },
                {
                    "step_name":"PRINT",
                    "dd":"SYSOUT=*"
                },
                {
                    "step_name":"UT1",
                    "dd":"*"
                }
            ]
        }
        for host in hosts["options"]["inventory_manager"]._inventory.hosts.values():
            host.vars.update(template_vars)

        results = hosts.all.zos_job_submit(
            src=tmp_file.name,
            remote_src=False,
            use_template=True,
            template_parameters=args["options"]
        )

        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") is not None
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"

    finally:
        os.remove(tmp_file.name)


def test_job_submit_full_input(ansible_zos_module):
    try:
        hosts = ansible_zos_module
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        hosts.all.file(path=temp_path, state="directory")
        hosts.all.shell(
            cmd=f"echo {quote(JCL_FULL_INPUT)} > {temp_path}/SAMPLE"
        )
        results = hosts.all.zos_job_submit(
            src=f"{temp_path}/SAMPLE",
            remote_src=True,
            volume=None,
            # This job used to set wait=True, but since it has been deprecated
            # and removed, it now waits up to 30 seconds.
            wait_time=30
        )
        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") is not None
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")


def test_negative_job_submit_local_jcl_no_dsn(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS_NO_DSN)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name, wait_time=20, remote_src=False)
    for result in results.contacted.values():
        assert result.get("changed") is False
        assert result.get("msg") is not None
        assert re.search(r'completion code', repr(result.get("msg")))
        assert result.get("failed") is True
        assert result.get("jobs") is not None
        job = result.get("jobs")[0]

        assert job.get("job_id") is not None
        assert job.get("job_name") is not None
        assert job.get("content_type") is not None
        assert job.get("duration") is not None
        assert job.get("execution_time") is not None
        assert job.get("job_class") is not None
        assert job.get("svc_class") is None
        assert job.get("system") is not None
        assert job.get("subsystem") is not None
        assert job.get("origin_node") is not None
        assert job.get("cpu_time") is not None
        assert job.get("execution_node") is not None
        assert job.get("priority") is not None
        assert job.get("asid") is not None
        assert job.get("creation_date") is not None
        assert job.get("creation_time") is not None
        assert job.get("queue_position") is not None
        assert job.get("program_name") is not  None
        assert len(job.get("steps")) == 0

        dds = job.get("dds")[0]
        assert dds.get("dd_name") is not None
        assert dds.get("record_count") != 0
        assert dds.get("id") is not None
        assert dds.get("stepname") is not None
        assert dds.get("procstep") is not None
        assert dds.get("byte_count") != 0
        assert dds.get("content") is not None

        rc = job.get("ret_code")
        assert rc.get("msg") == "JCLERR"
        assert rc.get("code") is None
        assert rc.get("msg_code") is None
        assert rc.get("msg_txt") is not None


def test_negative_job_submit_local_jcl_invalid_user(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS_INVALID_USER)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name, remote_src=False)

    for result in results.contacted.values():
        assert result.get("changed") is False
        assert re.search(r'please review the error for further details', repr(result.get("msg")))
        assert re.search(r'please review the job log for status SEC', repr(result.get("msg")))
        assert result.get("failed") is True
        assert result.get("jobs") is not None
        job = result.get("jobs")[0]

        assert job.get("job_id") is not None
        assert job.get("job_name") is not None
        assert job.get("content_type") is not None
        assert job.get("duration") is not None
        assert job.get("execution_time") is None
        assert job.get("job_class") is not None
        assert job.get("svc_class") is None
        assert job.get("system") is not None
        assert job.get("subsystem") is not None
        assert job.get("origin_node") is not None
        assert job.get("cpu_time") is not None
        assert job.get("execution_node") is not None
        assert job.get("priority") is not None
        assert job.get("asid") is not None
        assert job.get("creation_date") is not None
        assert job.get("creation_time") is not None
        assert job.get("queue_position") is not None
        assert job.get("program_name") is  None
        assert len(job.get("steps")) == 0

        dds = job.get("dds")[0]
        assert dds.get("dd_name") is not None
        assert dds.get("record_count") != 0
        assert dds.get("id") is not None
        assert dds.get("stepname") is not None
        assert dds.get("procstep") is not None
        assert dds.get("byte_count") != 0
        assert dds.get("content") is not None

        rc = job.get("ret_code")
        assert rc.get("msg") == "SEC"
        assert rc.get("code") is None
        assert rc.get("msg_code") is None
        assert rc.get("msg_txt") is not None
        assert re.search(
            r'please review the job log for status SEC',
            repr(rc.get("msg_txt"))
        )


def test_job_submit_local_jcl_typrun_scan(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS_TYPRUN_SCAN)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name,
                                       remote_src=False,
                                       wait_time=20,
                                       encoding={
                                            "from": "UTF-8",
                                            "to": "IBM-1047"
                                        },)
    for result in results.contacted.values():
        assert result.get("changed") is False
        assert result.get("jobs") is not None
        job = result.get("jobs")[0]

        assert job.get("job_id") is not None
        assert job.get("job_name") is not None
        assert job.get("content_type") is not None
        assert job.get("duration") is not None
        assert job.get("execution_time") is None
        assert job.get("job_class") is not None
        assert job.get("svc_class") is None
        assert job.get("system") is not None
        assert job.get("subsystem") is not None
        assert job.get("origin_node") is not None
        assert job.get("cpu_time") is not None
        assert job.get("execution_node") is not None
        assert job.get("priority") is not None
        assert job.get("asid") is not None
        assert job.get("creation_date") is not None
        assert job.get("creation_time") is not None
        assert job.get("queue_position") is not None
        assert job.get("program_name") is  None
        assert len(job.get("steps")) == 0

        dds = job.get("dds")[0]
        assert dds.get("dd_name") is not None
        assert dds.get("record_count") != 0
        assert dds.get("id") is not None
        assert dds.get("stepname") is not None
        assert dds.get("procstep") is not None
        assert dds.get("byte_count") != 0
        assert dds.get("content") is not None

        rc = job.get("ret_code")
        assert rc.get("msg") == "TYPRUN=SCAN"
        assert rc.get("code") is None
        assert rc.get("msg_code") is None
        assert rc.get("msg_txt") is not None
        assert re.search(
            r'run with special job processing TYPRUN=SCAN',
            repr(rc.get("msg_txt"))
        )


def test_job_submit_local_jcl_typrun_copy(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS_TYPRUN_COPY)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name,
                                       remote_src=False,
                                       wait_time=20,
                                       encoding={
                                            "from": "UTF-8",
                                            "to": "IBM-1047"
                                        },)
    for result in results.contacted.values():
        # With ZOAU 1.3.6 changes now code and return msg_code are both None, now
        # being consistent with the rest of the possible TYPRUN cases.
        # When running a job with TYPRUN=COPY, a copy of the JCL will be kept in the JES spool, so
        # effectively, the system is changed even though the job didn't run.
        assert result.get("changed") is True
        assert result.get("jobs") is not None
        job = result.get("jobs")[0]

        assert job.get("job_id") is not None
        assert job.get("job_name") is not None
        assert job.get("content_type") is not None
        assert job.get("duration") is not None
        assert job.get("execution_time") is None
        assert job.get("job_class") is not None
        assert job.get("svc_class") is None
        assert job.get("system") is not None
        assert job.get("subsystem") is not None
        assert job.get("origin_node") is not None
        assert job.get("cpu_time") is not None
        assert job.get("execution_node") is not None
        assert job.get("priority") is not None
        assert job.get("asid") is not None
        assert job.get("creation_date") is not None
        assert job.get("creation_time") is not None
        assert job.get("queue_position") is not None
        assert job.get("program_name") is  None
        assert len(job.get("steps")) == 0

        dds = job.get("dds")[0]
        assert dds.get("dd_name") is not None
        assert dds.get("record_count") != 0
        assert dds.get("id") is not None
        assert dds.get("stepname") is not None
        assert dds.get("procstep") is not None
        assert dds.get("byte_count") != 0
        assert dds.get("content") is not None

        rc = job.get("ret_code")
        assert rc.get("msg") == "TYPRUN=COPY"
        assert rc.get("code") is None
        assert rc.get("msg_code") is None
        assert re.search(
            r'The job was run with TYPRUN=COPY.',
            repr(rc.get("msg_txt"))
        )


def test_job_submit_local_jcl_typrun_hold(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS_TYPRUN_HOLD)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name,
                                       remote_src=False,
                                       wait_time=20,
                                       encoding={
                                            "from": "UTF-8",
                                            "to": "IBM-1047"
                                        },)
    for result in results.contacted.values():
        print(result)
        assert result.get("changed") is False
        assert result.get("jobs") is not None
        job = result.get("jobs")[0]

        assert job.get("job_id") is not None
        assert job.get("job_name") is not None
        assert job.get("content_type") is not None
        assert job.get("duration") is not None
        assert job.get("execution_time") is None
        assert job.get("job_class") is not None
        assert job.get("svc_class") is not None
        assert job.get("system") is None
        assert job.get("subsystem") is not None
        assert job.get("origin_node") is not None
        assert job.get("cpu_time") is not None
        assert job.get("execution_node") is not None
        assert job.get("priority") is not None
        assert job.get("asid") is not None
        assert job.get("creation_date") is not None
        assert job.get("creation_time") is not None
        assert job.get("queue_position") is not None
        assert job.get("program_name") is  None
        assert len(job.get("steps")) == 0
        assert len(job.get("dds")) == 0

        rc = job.get("ret_code")
        assert re.search(
            r'The job was run with TYPRUN=HOLD or TYPRUN=JCLHOLD',
            repr(result.get("jobs")[0].get("ret_code").get("msg_txt"))
        )
        assert result.get("jobs")[0].get("ret_code").get("code") is None
        assert result.get("jobs")[0].get("ret_code").get("msg") == "HOLD"
        assert result.get("jobs")[0].get("ret_code").get("msg_code") is None


def test_job_submit_local_jcl_typrun_jclhold(ansible_zos_module):
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS_TYPRUN_JCLHOLD)
    hosts = ansible_zos_module
    results = hosts.all.zos_job_submit(src=tmp_file.name,
                                       remote_src=False,
                                       wait_time=20,
                                       encoding={
                                            "from": "UTF-8",
                                            "to": "IBM-1047"
                                        },)
    for result in results.contacted.values():
        print(result)
        assert result.get("changed") is False
        assert result.get("jobs") is not None
        job = result.get("jobs")[0]

        assert job.get("job_id") is not None
        assert job.get("job_name") is not None
        assert job.get("content_type") is not None
        assert job.get("duration") is not None
        assert job.get("execution_time") is None
        assert job.get("job_class") is not None
        assert job.get("svc_class") is None
        assert job.get("system") is None
        assert job.get("subsystem") is not None
        assert job.get("origin_node") is not None
        assert job.get("cpu_time") is not None
        assert job.get("execution_node") is not None
        assert job.get("priority") is not None
        assert job.get("asid") is not None
        assert job.get("creation_date") is not None
        assert job.get("creation_time") is not None
        assert job.get("queue_position") is not None
        assert job.get("program_name") is  None
        assert len(job.get("steps")) == 0
        assert len(job.get("dds")) == 0

        rc = job.get("ret_code")
        assert re.search(
            r'The job was run with TYPRUN=HOLD or TYPRUN=JCLHOLD',
            repr(result.get("jobs")[0].get("ret_code").get("msg_txt"))
        )
        assert result.get("jobs")[0].get("ret_code").get("code") is None
        assert result.get("jobs")[0].get("ret_code").get("msg") == "HOLD"
        assert result.get("jobs")[0].get("ret_code").get("msg_code") is None


@pytest.mark.parametrize("generation", ["0", "-1"])
def test_job_from_gdg_source(ansible_zos_module, generation):
    hosts = ansible_zos_module

    try:
        # Creating a GDG for the test.
        source = get_tmp_ds_name()
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        gds_name = f"{source}({generation})"
        hosts.all.zos_data_set(name=source, state="present", type="gdg", limit=3)
        hosts.all.zos_data_set(name=f"{source}(+1)", state="present", type="seq")
        hosts.all.zos_data_set(name=f"{source}(+1)", state="present", type="seq")

        # Copying the JCL to the GDS.
        hosts.all.file(path=temp_path, state="directory")
        hosts.all.shell(
            cmd="echo {0} > {1}/SAMPLE".format(quote(JCL_FILE_CONTENTS), temp_path)
        )
        hosts.all.shell(
            cmd="dcp '{0}/SAMPLE' '{1}'".format(temp_path, gds_name)
        )

        results = hosts.all.zos_job_submit(src=gds_name, remote_src=True)
        for result in results.contacted.values():
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") is not None
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")
        hosts.all.zos_data_set(name=f"{source}(0)", state="absent")
        hosts.all.zos_data_set(name=f"{source}(-1)", state="absent")
        hosts.all.zos_data_set(name=source, state="absent")


def test_inexistent_negative_gds(ansible_zos_module):
    hosts = ansible_zos_module

    try:
        # Creating a GDG for the test.
        source = get_tmp_ds_name()
        gds_name = f"{source}(-1)"
        hosts.all.zos_data_set(name=source, state="present", type="gdg", limit=3)
        # Only creating generation 0.
        hosts.all.zos_data_set(name=f"{source}(+1)", state="present", type="seq")

        results = hosts.all.zos_job_submit(src=gds_name, remote_src=True)
        for result in results.contacted.values():
            assert result.get("changed") is False
            assert result.get("msg") is not None
            assert result.get("failed") is True
            assert re.search(r'was not found', repr(result.get("msg")))
    finally:
        hosts.all.zos_data_set(name=f"{source}(0)", state="absent")
        hosts.all.zos_data_set(name=source, state="absent")


def test_inexistent_positive_gds(ansible_zos_module):
    hosts = ansible_zos_module

    try:
        # Creating a GDG for the test.
        source = get_tmp_ds_name()
        gds_name = f"{source}(+1)"
        hosts.all.zos_data_set(name=source, state="present", type="gdg", limit=3)
        # Only creating generation 0.
        hosts.all.zos_data_set(name=gds_name, state="present", type="seq")

        results = hosts.all.zos_job_submit(src=gds_name, remote_src=True)
        for result in results.contacted.values():
            assert result.get("changed") is False
            assert result.get("msg") is not None
            assert result.get("failed") is True
            assert re.search(r'was not found', repr(result.get("msg")))
    finally:
        hosts.all.zos_data_set(name=f"{source}(0)", state="absent")
        hosts.all.zos_data_set(name=source, state="absent")


# This test case is related to the following GitHub issues:
# - https://github.com/ansible-collections/ibm_zos_core/issues/677
# - https://github.com/ansible-collections/ibm_zos_core/issues/972
# - https://github.com/ansible-collections/ibm_zos_core/issues/1160
# - https://github.com/ansible-collections/ibm_zos_core/issues/1255
def test_zoau_bugfix_invalid_utf8_chars(ansible_zos_module):
    try:
        hosts = ansible_zos_module
        temp_path = get_random_file_name(dir=TMP_DIRECTORY)
        # Copy C source and compile it.
        hosts.all.file(path=temp_path, state="directory")
        hosts.all.shell(
            cmd=f"echo {quote(C_SRC_INVALID_UTF8)} > {temp_path}/noprint.c"
        )
        hosts.all.shell(cmd=f"xlc -o {temp_path}/noprint {temp_path}/noprint.c")
        # Create local JCL and submit it.
        tmp_file = tempfile.NamedTemporaryFile(delete=True)
        with open(tmp_file.name, "w",encoding="utf-8") as f:
            f.write(JCL_INVALID_UTF8_CHARS_EXC.format(temp_path))

        results = hosts.all.zos_job_submit(
            src=tmp_file.name,
            remote_src=False,
            wait_time=15
        )

        for result in results.contacted.values():
            # We shouldn't get an error now that ZOAU handles invalid/unprintable
            # UTF-8 chars correctly.
            assert result.get("changed") is True
            assert result.get("msg", False) is False
            assert result.get("jobs") is not None

            job = result.get("jobs")[0]
            assert job.get("job_id") is not None
            assert job.get("job_name") is not None
            assert job.get("content_type") is not None
            assert job.get("duration") is not None
            assert job.get("execution_time") is not None
            assert job.get("job_class") is not None
            assert job.get("svc_class") is None
            assert job.get("system") is not None
            assert job.get("subsystem") is not None
            assert job.get("origin_node") is not None
            assert job.get("cpu_time") is not None
            assert job.get("execution_node") is not None
            assert job.get("priority") is not None
            assert job.get("asid") is not None
            assert job.get("creation_date") is not None
            assert job.get("creation_time") is not None
            assert job.get("queue_position") is not None
            assert job.get("program_name") is not None

            dds = job.get("dds")[0]
            assert dds.get("dd_name") is not None
            assert dds.get("record_count") != 0
            assert dds.get("id") is not None
            assert dds.get("stepname") is not None
            assert dds.get("procstep") is not None
            assert dds.get("byte_count") != 0
            assert dds.get("content") is not None

            step = job.get("steps")[0]
            assert step.get("step_name") is not None
            assert step.get("step_cc") is not None

            rc = job.get("ret_code")
            assert rc.get("msg") == "CC"
            assert rc.get("code") == 0
            assert rc.get("msg_code") == "0000"
            assert rc.get("msg_txt") == "CC"
    finally:
        hosts.all.file(path=temp_path, state="absent")


def test_job_submit_async(get_config):
    # Creating temp JCL file used by the playbook.
    tmp_file = tempfile.NamedTemporaryFile(delete=True)
    with open(tmp_file.name, "w",encoding="utf-8") as f:
        f.write(JCL_FILE_CONTENTS)

    # Getting all the info required to run the playbook.
    path = get_config
    with open(path, 'r') as file:
        enviroment = yaml.safe_load(file)

    ssh_key = enviroment["ssh_key"]
    hosts = enviroment["host"].upper()
    user = enviroment["user"].upper()
    python_path = enviroment["python_path"]
    cut_python_path = python_path[:python_path.find('/bin')].strip()
    zoau = enviroment["environment"]["ZOAU_ROOT"]
    python_version = cut_python_path.split('/')[2]

    playbook = tempfile.NamedTemporaryFile(delete=True)
    inventory = tempfile.NamedTemporaryFile(delete=True)

    os.system("echo {0} > {1}".format(
        quote(PLAYBOOK_ASYNC_TEST.format(
            zoau,
            cut_python_path,
            python_version,
            tmp_file.name
        )),
        playbook.name
    ))

    os.system("echo {0} > {1}".format(
        quote(INVENTORY_ASYNC_TEST.format(
            hosts,
            ssh_key,
            user,
            python_path
        )),
        inventory.name
    ))

    command = "ansible-playbook -i {0} {1}".format(
        inventory.name,
        playbook.name
    )

    result = subprocess.run(
        command,
        capture_output=True,
        shell=True,
        timeout=120,
        encoding='utf-8'
    )

    assert result.returncode == 0
    assert "ok=2" in result.stdout
    assert "changed=2" in result.stdout
    # Commented this because with new alias deprecation messages those will fail the test
    # assert result.stderr == ""



# JCL template used by the playbook-based template resolution tests below.
# Uses {{ pgm_name }} (nested var test) and {{ message }} (loop-item test).
JCL_TEMPLATE_NESTED_VAR = """//*
//TPLTNEST JOB (T043JM,JM00,1,0,0,0),'NESTED VAR TEST',CLASS=R,
//             MSGCLASS=X,MSGLEVEL=1,NOTIFY=S0JM
//STEP0001 EXEC PGM={{ pgm_name }}
//SYSIN    DD DUMMY
//SYSPRINT DD SYSOUT=*
//SYSUT1   DD *
HELLO, WORLD
/*
//SYSUT2   DD SYSOUT=*
//
"""

# JCL template for the loop-item dict-unpacking test.
# Replicates the exact bug scenario from issue #1499:
#   loop: [ { ds_name: "...", mclass: "H" } ]
# The template references {{ ds_name }} and {{ mclass }} as flat names
# (not {{ item.ds_name }}). Without the loop-item unpack fix these would
# be undefined and the JCL would fail at submission.
JCL_TEMPLATE_LOOP_DS = """//*
//SIMPLE   JOB (T043JM,JM00,1,0,0,0),'CREATE DEL',
//             MSGCLASS={{ mclass }},MSGLEVEL=(1,1),NOTIFY=&SYSUID
//CREATE   EXEC PGM=IEFBR14
//TEMPDS   DD DSN={{ ds_name }},
//            DISP=(NEW,CATLG,DELETE),
//            SPACE=(TRK,(1,1)),
//            UNIT=SYSDA,
//            DCB=(RECFM=FB,LRECL=80,BLKSIZE=800)
//*
//DELETE   EXEC PGM=IEFBR14
//TEMPDS   DD DSN={{ ds_name }},
//            DISP=(OLD,DELETE,DELETE)
/*
"""

# This tests is added to validate the fix for the GitHub issue #1499 and #1071
@pytest.mark.template
def test_job_submit_template_nested_variable_resolution(get_config):
    """Verify zos_job_submit resolves a nested Jinja2 variable via Ansible templar.

    The playbook defines:
        pgm_prefix: "IEBGE"
        pgm_name:   "{{ pgm_prefix }}NER"

    The JCL template contains ``{{ pgm_name }}``.  Without templar
    pre-processing the rendered JCL would have the literal string
    ``{{ pgm_prefix }}NER`` as the EXEC PGM= value instead of ``IEBGENER``,
    causing a JCL error.  The fix passes ``templar`` to
    ``render_file_template`` so nested expressions are expanded first.
    """
    tmp_file = tempfile.NamedTemporaryFile(
        mode="w", suffix=".jcl", delete=False, encoding="utf-8"
    )
    try:
        tmp_file.write(JCL_TEMPLATE_NESTED_VAR)
        tmp_file.close()

        path = get_config
        with open(path, "r") as fh:
            environment = yaml.safe_load(fh)

        ssh_key = environment["ssh_key"]
        hosts_str = environment["host"].upper()
        user = environment["user"].upper()
        python_path = environment["python_path"]
        cut_python_path = python_path[: python_path.find("/bin")].strip()
        zoau = environment["environment"]["ZOAU_ROOT"]
        python_version = cut_python_path.split("/")[2]

        playbook = tempfile.NamedTemporaryFile(delete=True)
        inventory = tempfile.NamedTemporaryFile(delete=True)

        os.system(
            "echo {0} > {1}".format(
                quote(
                    PLAYBOOK_JOB_SUBMIT_NESTED_VAR.format(
                        zoau,
                        cut_python_path,
                        python_version,
                        tmp_file.name,
                    )
                ),
                playbook.name,
            )
        )

        os.system(
            "echo {0} > {1}".format(
                quote(
                    INVENTORY_ASYNC_TEST.format(
                        hosts_str,
                        ssh_key,
                        user,
                        python_path,
                    )
                ),
                inventory.name,
            )
        )

        command = "ansible-playbook -i {0} {1}".format(
            inventory.name, playbook.name
        )

        result = subprocess.run(
            command,
            capture_output=True,
            shell=True,
            timeout=120,
            encoding="utf-8",
        )

        # ok=2  → zos_job_submit task + assert task
        # changed=1 → only the submit task
        assert result.returncode == 0, (
            "Playbook failed.\nSTDOUT:\n{0}\nSTDERR:\n{1}".format(
                result.stdout, result.stderr
            )
        )
        assert "ok=2" in result.stdout
        assert "changed=1" in result.stdout
    finally:
        if os.path.exists(tmp_file.name):
            os.remove(tmp_file.name)


# This tests is added to validate the fix for the GitHub issue #1499 and #1071:
@pytest.mark.template
def test_job_submit_template_loop_item_dict_unpacking(get_config):
    """Verify zos_job_submit unpacks loop dict items so flat keys resolve in JCL.

    Replicates issue #1499: the playbook loops with
        loop: [ { ds_name: "...", mclass: "H" } ]
    and the JCL template references ``{{ ds_name }}`` and ``{{ mclass }}``
    as flat names (not ``{{ item.ds_name }}``).  Without the loop-item unpack
    fix in TemplateRenderer._prepare_template_variables() those variables would
    be undefined at render time and the submitted JCL would be malformed.
    """
    tmp_file = tempfile.NamedTemporaryFile(
        mode="w", suffix=".jcl", delete=False, encoding="utf-8"
    )
    try:
        tmp_file.write(JCL_TEMPLATE_LOOP_DS)
        tmp_file.close()

        # Use a temporary dataset name as the loop item's ds_name value.
        ds_name = get_tmp_ds_name()

        path = get_config
        with open(path, "r") as fh:
            environment = yaml.safe_load(fh)

        ssh_key = environment["ssh_key"]
        hosts_str = environment["host"].upper()
        user = environment["user"].upper()
        python_path = environment["python_path"]
        cut_python_path = python_path[: python_path.find("/bin")].strip()
        zoau = environment["environment"]["ZOAU_ROOT"]
        python_version = cut_python_path.split("/")[2]

        playbook = tempfile.NamedTemporaryFile(delete=True)
        inventory = tempfile.NamedTemporaryFile(delete=True)

        os.system(
            "echo {0} > {1}".format(
                quote(
                    PLAYBOOK_JOB_SUBMIT_LOOP_ITEMS.format(
                        zoau,
                        cut_python_path,
                        python_version,
                        tmp_file.name,
                        ds_name,
                    )
                ),
                playbook.name,
            )
        )

        os.system(
            "echo {0} > {1}".format(
                quote(
                    INVENTORY_ASYNC_TEST.format(
                        hosts_str,
                        ssh_key,
                        user,
                        python_path,
                    )
                ),
                inventory.name,
            )
        )

        command = "ansible-playbook -i {0} {1}".format(
            inventory.name, playbook.name
        )

        result = subprocess.run(
            command,
            capture_output=True,
            shell=True,
            timeout=120,
            encoding="utf-8",
        )

        # ok=2  → zos_job_submit loop task (1 item) + assert loop task
        # changed=1 → one submit task
        assert result.returncode == 0, (
            "Playbook failed.\nSTDOUT:\n{0}\nSTDERR:\n{1}".format(
                result.stdout, result.stderr
            )
        )
        assert "ok=2" in result.stdout
        assert "changed=1" in result.stdout
    finally:
        if os.path.exists(tmp_file.name):
            os.remove(tmp_file.name)


# This test validates the fix for GitHub issue #2607 / #2563: Ansible runs the
# module over a pseudo-TTY (ssh -tt; forced here by disabling pipelining via
# ANSIBLE_KEEP_REMOTE_FILES=True), stderr is merged into stdout, and with
# -vvv the module logger emits DEBUG records. A record whose continuation line
# started with '{' was mistaken for the module JSON and the task failed with
# "Module result deserialization failed".
def test_job_submit_forced_pty_debug_logging(get_config):
    """Verify a templated JCL staged with zos_copy can be submitted with
    zos_job_submit under -vvv, over a pseudo-TTY, without breaking the module
    result."""
    tmp_file = tempfile.NamedTemporaryFile(
        mode="w", suffix=".j2", delete=False, encoding="utf-8"
    )
    remote_dir = get_random_file_name(dir=TMP_DIRECTORY, prefix="pty_repro_")
    try:
        tmp_file.write(JCL_TEMPLATE_PTY)
        tmp_file.close()

        path = get_config
        with open(path, "r") as fh:
            environment = yaml.safe_load(fh)

        ssh_key = environment["ssh_key"]
        hosts_str = environment["host"].upper()
        user = environment["user"].upper()
        python_path = environment["python_path"]
        cut_python_path = python_path[: python_path.find("/bin")].strip()
        zoau = environment["environment"]["ZOAU_ROOT"]
        python_version = cut_python_path.split("/")[2]

        playbook = tempfile.NamedTemporaryFile(delete=True)
        inventory = tempfile.NamedTemporaryFile(delete=True)

        os.system(
            "echo {0} > {1}".format(
                quote(
                    PLAYBOOK_JOB_SUBMIT_PTY.format(
                        zoau,
                        cut_python_path,
                        python_version,
                        tmp_file.name,
                        remote_dir,
                    )
                ),
                playbook.name,
            )
        )

        os.system(
            "echo {0} > {1}".format(
                quote(
                    INVENTORY_ASYNC_TEST.format(
                        hosts_str,
                        ssh_key,
                        user,
                        python_path,
                    )
                ),
                inventory.name,
            )
        )

        # ANSIBLE_KEEP_REMOTE_FILES disables pipelining, so the module is run
        # as a file with no stdin payload and ssh allocates a pseudo-TTY (-tt).
        # Without it, an ansible.cfg with pipelining enabled would run the
        # module over stdin and never reproduce the issue.
        command = "ANSIBLE_KEEP_REMOTE_FILES=True ansible-playbook -i {0} {1} -vvv".format(
            inventory.name, playbook.name
        )

        result = subprocess.run(
            command,
            capture_output=True,
            shell=True,
            timeout=180,
            encoding="utf-8",
        )

        output = result.stdout + result.stderr
        assert result.returncode == 0, (
            "Playbook failed.\nSTDOUT:\n{0}\nSTDERR:\n{1}".format(
                result.stdout, result.stderr
            )
        )
        assert "deserialization failed" not in output
        assert "MODULE FAILURE" not in output
        assert "failed=0" in result.stdout
        assert "ok=5" in result.stdout
    finally:
        if os.path.exists(tmp_file.name):
            os.remove(tmp_file.name)
