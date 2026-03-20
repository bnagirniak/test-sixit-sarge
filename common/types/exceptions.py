# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from typing import List
from common.types.enums import BuildIssueCode


class BuildIssue(Exception):
    """Common build issue"""
    code: int = BuildIssueCode.EXTERNAL

    def __init__(self, message=None, component_name=""):
        self.message = message if message is not None else f"{self.__class__.__name__} occurred"
        self.component_name = component_name
        super().__init__(self.message, self.component_name)

    def __str__(self):
        return f"[{self.component_name}] {self.message}" if self.component_name else self.message

# DONT USE MANUALLY!!
# should be raised only in case of detected agent/env issue and trigger RETR on CI


class EnvironmentRuntimeError(BuildIssue):
    """Set of issues which describes problem during startup, initialization and setup processes"""
    code = BuildIssueCode.ENVIRONMENT_RUNTIME


class EnvironmentTemporaryIssue(EnvironmentRuntimeError):
    """Set of issues which describes problem with env and setup processes but they can disappear with time (connectivity, dns etc.)"""
    code = BuildIssueCode.ENVIRONMENT_TEMPORARY_ISSUE


def raise_environment_issue(errors: List[BuildIssueCode], message: str):
    """
    Helper which raises proper environment exception with single message according to list of exceptions
    """
    if BuildIssueCode.ENVIRONMENT_RUNTIME in errors:
        raise EnvironmentRuntimeError(message)
    elif BuildIssueCode.ENVIRONMENT_TEMPORARY_ISSUE in errors:
        raise EnvironmentTemporaryIssue(message)

#######################################################


class ProfileAccessIssue(BuildIssue):
    """Raised for errors related to access of public and decoded build profiles"""
    code = BuildIssueCode.PROFILE_ACCESS


class PluginAccessIssue(BuildIssue):
    """Raised for errors when we cannot find, create, get info about particular plugin specified in config"""
    code = BuildIssueCode.PLUGIN_ACCESS


class PluginImplementationIssue(BuildIssue):
    """Raised for errors when plugin or related configuration for plagin has issues"""
    code = BuildIssueCode.PLUGIN_IMPLEMENTATION


class JsonConfigValueIssue(BuildIssue):
    """Raised for errors when we cannot set value for Json config"""
    code = BuildIssueCode.JSON_CONFIG_VALUE


class RetryHelperException(BuildIssue):
    """Error raised during retry flow of external subprocess command execition (RetryHelper)"""
    code = BuildIssueCode.RETRY_HELPER


class SvnPluginCommandIssue(BuildIssue):
    """Error raised when during running suprocess with svn command we got some issue"""
    code = BuildIssueCode.SVN_PLUGIN_COMMAND


class FileSystemIssue(BuildIssue):
    """Error raised when any issue with file system operation or process happens"""
    code = BuildIssueCode.FILE_SYSTEM


class WarningAsError(BuildIssue):
    """Dummy exeption type which triggers on certain build problem when warning is threated as error"""
    code = BuildIssueCode.WARNING_AS_ERROR


class EnvironmentConfigIssue(BuildIssue):
    """Specifies issue when certain environment configuration are invalid or missing"""
    code = BuildIssueCode.ENVIRONMENT_CONFIG


class ExternalProcessIssue(BuildIssue):
    """Issue which occurs during external process execution"""
    code = BuildIssueCode.EXTERNAL_PROCESS


class CmdParametersError(BuildIssue):
    """Issue which occurs during parsing or validating cmd user parameters"""
    code = BuildIssueCode.CMD_PARAMETERS


class CMakeGenerationIssue(BuildIssue):
    """Represents cmake issue which cannot be processed"""
    code = BuildIssueCode.CMAKE_ERROR


class TestError(BuildIssue):
    """Issue which occurs during tests setup or execution"""
    code = BuildIssueCode.TEST_ERROR


"""
The 3-Clause BSD License

Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.

Contributors:  Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

Redistribution and use in source and binary forms, with or without modification,
are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice,
this list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
this list of conditions and the following disclaimer in the documentation
and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors
may be used to endorse or promote products derived from this software
without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
(INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED
AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
"""
