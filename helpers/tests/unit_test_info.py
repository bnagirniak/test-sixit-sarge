# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco


from pathlib import Path
from typing import List

from common.utils.system import PlatformInfo

# Provides info required for unit tests processing


class UnitTestInfo:

    def __init__(
        self,
        platform: PlatformInfo,
        bin_dir: Path,
        lib_dir: Path,
        build_dir: Path,
        test_dir: Path,
        target: str,
        project_name: str,
        cmd_parameters: List[str] = [],
        debug_cc_flags: List[str] = None,
        debug_warning_flags: List[str] = None,
        release_cc_flags: List[str] = None,
        release_warning_flags: List[str] = None,
        debug_linker_flags: List[str] = None,
        release_linker_flags: List[str] = None,
        name_index: int = 0,
        dependencies=None,
        extra_sources=None,
    ):
        self._platoform = platform
        self._bin_dir = bin_dir
        self._lib_dir = lib_dir
        self._test_dir = test_dir
        self._build_dir = build_dir
        self._target = target
        self._project_name = project_name
        self._cmd_parameters = cmd_parameters
        self._debug_cc_flags = debug_cc_flags
        self._debug_warning_flags = debug_warning_flags
        self._release_cc_flags = release_cc_flags
        self._release_warning_flags = release_warning_flags
        self._debug_linker_flags = debug_linker_flags
        self._release_linker_flags = release_linker_flags
        # don't make it part of __hash__ and __eq__ methods
        self._name_index = name_index
        self._dependencies = dependencies
        self._extra_sources = extra_sources

    def __eq__(self, other):
        if isinstance(other, UnitTestInfo):
            return (
                self._bin_dir == other._bin_dir
                and self._lib_dir == other._lib_dir
                and self._build_dir == other._build_dir
                and self._test_dir == other._test_dir
                and self._target == other._target
                and self._project_name == other._project_name
                and self.is_executable == other.is_executable
                and self._cmd_parameters == other._cmd_parameters
                and self._debug_cc_flags == other._debug_cc_flags
                and self._debug_warning_flags == other._debug_warning_flags
                and self._release_cc_flags == other._release_cc_flags
                and self._release_warning_flags == other._release_warning_flags
                and self._debug_linker_flags == other._debug_linker_flags
                and self._release_linker_flags == other._release_linker_flags
            )
        return False

    def __hash__(self):
        # Using hash of a tuple of fields for uniqueness
        return hash(
            (
                self._bin_dir,
                self._lib_dir,
                self._build_dir,
                self._test_dir,
                self._target,
                self._project_name,
                tuple(self._cmd_parameters),
                tuple(self._debug_cc_flags or []),
                tuple(self._debug_warning_flags or []),
                tuple(self._release_cc_flags or []),
                tuple(self._release_warning_flags or []),
                tuple(self._debug_linker_flags or []),
                tuple(self._release_linker_flags or []),
            )
        )

    def get_log_string(self) -> str:
        return f"{self.target if self.is_executable else Path(self.target).stem}"
        f" {''.join(f'{item}' for item in self.cmd_parameters) if len(self.cmd_parameters) > 0 else ''}"

    def get_bin_name(self) -> str:
        if self._name_index == 0:
            return f"{Path(self.target).stem}"
        else:
            return f"{Path(self.target).stem}_{self._name_index}"

    @property
    def dependencies(self):
        return self._dependencies

    @property
    def extra_sources(self):
        return self._extra_sources

    @property
    def project_name(self):
        return self._project_name

    @property
    def platform(self):
        return self._platoform.platform

    @property
    def bin_dir(self):
        return self._bin_dir

    @property
    def lib_dir(self):
        return self._lib_dir

    @property
    def build_dir(self):
        return self._build_dir

    @property
    def test_dir(self):
        return self._test_dir

    @property
    def target(self):
        return self._target

    @property
    def cmd_parameters(self):
        return self._cmd_parameters

    @property
    def is_executable(self):
        return not self._target.endswith((".c", ".cpp", ".cxx"))

    @property
    def debug_cc_flags(self):
        return self._debug_cc_flags

    @property
    def release_cc_flags(self):
        return self._release_cc_flags

    @property
    def debug_warning_flags(self):
        return self._debug_warning_flags

    @property
    def release_warning_flags(self):
        return self._release_warning_flags

    @property
    def debug_linker_flags(self):
        return self._debug_linker_flags

    @property
    def release_linker_flags(self):
        return self._release_linker_flags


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
