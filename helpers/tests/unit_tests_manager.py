# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from pathlib import Path
from collections import OrderedDict
from typing import Iterator, List, Optional, Tuple
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.config_types import Dependency, SourceFile
from common.types.enums import BuildCmdFlags
from common.types.string_config_type import ConfigurationType
from common.types.exceptions import TestError
from common.utils.log import log_debug, log_info
from common.utils.system import PlatformInfo, get_sarge_project_file
from common.utils.compile_flags import detect_non_warning_flags, detect_warning_flags

from helpers.tests.unit_test_info import UnitTestInfo
from helpers.tests.unit_tests_runner import UnitTestRunner

# Controls unit tests configuration, build and run processes


class UnitTestsManager:

    # Prepresents possible action info to be done with particular ser of test cases
    class _ActionInfo:
        def __init__(self, executable: str, parameters: str):
            self.exec = executable
            self.parameters = parameters

        @property
        def shortened_parameters(self) -> str:
            """
            Replace exec name and following space with an empty string
            """
            return self.parameters.replace(f"{self.exec} ", "")

    # Represents parsed test configuration info

    class _TestConfiguration:
        def __init__(
            self,
            name_index: int = 0,
            actions=None,
            files_pattern: str = "",
            platforms=None,
            exclude_platforms=None,
            debug_cc_flags=None,
            debug_warning_flags=None,
            release_cc_flags=None,
            release_warning_flags=None,
            debug_linker_flags=None,
            release_linker_flags=None,
            dependencies=None,
            extra_source_files=None,
        ):
            self.name_index = name_index
            self.files_pattern = files_pattern
            self.platforms = [platform.replace("-", "_") for platform in platforms] if platforms else []
            self.exclude_platforms = (
                [platform.replace("-", "_") for platform in exclude_platforms] if exclude_platforms else []
            )
            self.actions = actions if actions is not None else []
            self.debug_cc_flags: Optional[List[str]] = debug_cc_flags
            self.debug_warning_flags: Optional[List[str]] = debug_warning_flags
            self.relase_cc_flags: Optional[List[str]] = release_cc_flags
            self.relase_warning_flags: Optional[List[str]] = release_warning_flags
            self.debug_linker_flags: Optional[List[str]] = debug_linker_flags
            self.relase_linker_flags: Optional[List[str]] = release_linker_flags
            self.dependencies: Optional[List[Dependency]] = dependencies
            self.extra_source_files: Optional[List[SourceFile]] = extra_source_files

    def __init__(
        self,
        project_dir: Path,
        project_name: str,
        bin_dir: Path,
        lib_dir: Path,
        build_dir: Path,
        platform_info: PlatformInfo,
        build_type: str,
    ) -> None:
        if not project_dir.is_dir():
            raise TestError(
                f"Invalid folder path provided for tests '{project_dir.as_posix()}'",
                component_name=self.__class__.__name__,
            )

        self._project_name = project_name
        self._project_dir = project_dir
        self._build_dir = build_dir
        self._bin_dir = bin_dir
        self._lib_dir = lib_dir
        self._platform_info = platform_info
        self._build_type = build_type

        self._test_folder = None
        if (self._project_dir / "test").exists():
            self._test_folder = self._project_dir / "test"
        elif (self._project_dir / "tests").exists():
            self._test_folder = self._project_dir / "tests"
        # Matched test cases
        self._test_cases = OrderedDict()

    @property
    def test_cases_iterator(self) -> Iterator[UnitTestInfo]:
        return iter(self._test_cases.keys())

    @property
    def platform(self):
        return self._platform_info.platform

    @property
    def build_type(self):
        return self._build_type

    @property
    def project_file(self):
        return get_sarge_project_file(self._project_dir)

    def _add_test_case(self, test_case: UnitTestInfo):
        """
        Adds unique test case, each test case has unique target
        """
        if test_case not in self._test_cases:
            log_debug(f"Added test case {test_case.get_log_string()}", component_name=self.__class__.__name__)
            self._test_cases[test_case] = None
        else:
            log_debug(
                f"Test case {test_case.get_log_string()} already here, skipping", component_name=self.__class__.__name__
            )

    def _check_flags_syntax(self, flags) -> Optional[List[str]]:
        """
        Check if flags are valid
        """
        if flags is not None:
            if isinstance(flags, str):
                return flags.split()
            elif isinstance(flags, list):
                if not all(isinstance(flag, str) for flag in flags):
                    raise TestError(
                        f"{self.__class__.__name__}::_check_cc_flags:\n"
                        f"Invalid flags format '{str(flags)}' in test configuration."
                    )
            else:
                raise TestError(
                    f"{self.__class__.__name__}::_check_cc_flags:\n"
                    f"Invalid flags format '{str(flags)}' in test configuration"
                )

        return flags

    def _check_flags(self, flags, is_warning):
        if not flags:
            return
        flags = " ".join(flags)
        if wrong_flags := (detect_non_warning_flags(flags) if is_warning else detect_warning_flags(flags)):
            raise TestError(
                f"Test configuration contains"
                f" invalid {'warning' if is_warning else 'compiler'} flags: {' '.join(wrong_flags)}"
            )

    def _parse_sixit_json(self, configuration: BasePluginConfig):
        """
        Parse config json file and return list of valid test configurations
        """
        deps = configuration.get_config("test_dependencies")
        sources = configuration.get_config("extra_source_files")
        cases = configuration.get_config("test_cases")
        if not cases:
            return
        index = 0
        for test_pattern in cases:
            index += 1
            files_pattern = test_pattern.get("files", "")
            platforms = test_pattern.get("platforms", [])
            exclude_platforms = test_pattern.get("exclude_platforms", [])
            actions = test_pattern.get("actions", [])
            debug_cc_flags = test_pattern.get("debug_cc_flags", None)
            debug_cc_flags = self._check_flags_syntax(debug_cc_flags)
            self._check_flags(debug_cc_flags, False)
            debug_warning_flags = test_pattern.get("debug_warning_flags", None)
            debug_warning_flags = self._check_flags_syntax(debug_warning_flags)
            self._check_flags(debug_warning_flags, True)
            release_cc_flags = test_pattern.get("release_cc_flags", None)
            release_cc_flags = self._check_flags_syntax(release_cc_flags)
            self._check_flags(release_cc_flags, False)
            release_warning_flags = test_pattern.get("release_warning_flags", None)
            release_warning_flags = self._check_flags_syntax(release_warning_flags)
            self._check_flags(release_warning_flags, True)
            debug_linker_flags = test_pattern.get("debug_linker_flags", None)
            release_linker_flags = test_pattern.get("release_linker_flags", None)

            parsed_actions: list[UnitTestsManager._ActionInfo] = []

            # If we dont have files patters then some custom build/run action should be specified
            executable, cmd = "", ""
            for action in actions:
                # Extract executable target and cmd parameters
                action_type, action_data = action.popitem()
                if action_type == "build":
                    executable = action_data.get("out", "")
                elif action_type == "run":
                    cmd = action_data
                    if executable == "":
                        executable = cmd.split()[0] if " " in cmd else cmd
                        if cmd == executable:
                            cmd = ""
                    parsed_actions.append(self._ActionInfo(executable, cmd))
            yield self._TestConfiguration(
                index,
                parsed_actions,
                files_pattern,
                platforms,
                exclude_platforms,
                debug_cc_flags,
                debug_warning_flags,
                release_cc_flags,
                release_warning_flags,
                debug_linker_flags,
                release_linker_flags,
                deps,
                sources,
            )

    def _fetch_test_files(self, cwd: Path, pattern: str):
        """
        Provides generator with matched file names for tests
        """
        # Use Path.glob to find files matching the pattern
        matching_files = cwd.rglob(pattern)
        for file_path in matching_files:
            yield file_path

    def _fetch_tests(self, test_config: _TestConfiguration, build_targets: List[str]):
        """
        Determine the type of test cases to fetch based on the presence of a files pattern
        """
        if test_config.files_pattern:
            return self._fetch_compilable_tests(test_config)
        else:
            return self._fetch_executable_tests(test_config, build_targets)

    def _fetch_executable_tests(self, test_config: _TestConfiguration, build_targets: List[str]):
        """
        Provides generator for tests to be only executed without need to compile test file
        """
        for action in test_config.actions:
            found_binary = False
            # usually we use build target for external tests
            if action.exec in build_targets:
                found_binary = True
                yield UnitTestInfo(
                    platform=self._platform_info,
                    bin_dir=self._bin_dir,
                    lib_dir=self._lib_dir,
                    test_dir=self._test_folder,
                    build_dir=self._build_dir,
                    target=action.exec,
                    project_name=self._project_name,
                    cmd_parameters=[action.shortened_parameters],
                    dependencies=test_config.dependencies,
                    extra_sources=test_config.extra_source_files,
                )
            if not found_binary:
                log_info(f"Test binary {action.exec} wasnt found in targets. Skip test case.")

    def _fetch_compilable_tests(self, test_config: _TestConfiguration):
        """
        Provides generator with test cases to be compiled
        """
        if not self._test_folder or self._build_type == "exe":
            return
        for file in self._fetch_test_files(self._test_folder, test_config.files_pattern):
            if file.is_file():
                yield UnitTestInfo(
                    platform=self._platform_info,
                    bin_dir=self._bin_dir,
                    lib_dir=self._lib_dir,
                    test_dir=self._test_folder,
                    build_dir=self._build_dir,
                    target=file.absolute().as_posix(),
                    project_name=self._project_name,
                    cmd_parameters=(
                        [action.shortened_parameters for action in test_config.actions]
                        if len(test_config.actions)
                        else []
                    ),
                    debug_cc_flags=test_config.debug_cc_flags if test_config.debug_cc_flags else [],
                    debug_warning_flags=test_config.debug_warning_flags if test_config.debug_warning_flags else [],
                    release_cc_flags=test_config.relase_cc_flags if test_config.relase_cc_flags else [],
                    release_warning_flags=test_config.relase_warning_flags if test_config.relase_warning_flags else [],
                    debug_linker_flags=test_config.debug_linker_flags if test_config.debug_linker_flags else [],
                    release_linker_flags=test_config.relase_linker_flags if test_config.relase_linker_flags else [],
                    name_index=test_config.name_index,
                    dependencies=test_config.dependencies,
                    extra_sources=test_config.extra_source_files,
                )

    def _process_test_items(self, configuration: BasePluginConfig, build_targets: List[str]):
        """
        Parses and processes test configurations to add test cases.
        Handles both simple and complex (future regex) pattern configs, and filters test cases accordingly.
        """
        # Parse test configurations from JSON file
        parsed_test_configs = list(self._parse_sixit_json(configuration))
        already_processed_files = set()
        for test_config in parsed_test_configs:
            plt_match = self._should_process_test_item_on_platform(test_config)
            test_cases = self._fetch_tests(test_config, build_targets)

            for case in test_cases:
                if plt_match:
                    self._add_test_case(case)
                if not case.is_executable and case.target:
                    already_processed_files.add(case.target)

        # mb finally add all files which were not processed yet with legacy regex
        for case in self._fetch_tests_in_legacy_way(configuration):
            if case.target and (case.target not in already_processed_files):
                already_processed_files.add(case.target)
                self._add_test_case(case)

    def _should_process_test_item_on_platform(self, test_item: _TestConfiguration):
        """
        Determines if a test item should be processed based on platform compatibility.
        Returns True if the test item's platforms include the current platform or if no platforms are specified.
        """
        # Check if the current platform or full configuration is in the test item's exclude_platforms
        if self._platform_info.platform in test_item.exclude_platforms:
            return False
        if self._platform_info.full_name in test_item.exclude_platforms:
            return False

        if not test_item.platforms:
            return True

        # Check if the current platform or full configuration is in the test item's platforms
        is_platform_matched = self._platform_info.platform in test_item.platforms
        is_full_config_matched = self._platform_info.full_name in test_item.platforms

        return is_platform_matched or is_full_config_matched

    def _fetch_tests_in_legacy_way(self, configuration: BasePluginConfig):
        # Process in old way just *.test.cpp sources
        return self._fetch_compilable_tests(
            self._TestConfiguration(
                name_index=0,
                files_pattern="*test.cpp",
                dependencies=configuration.get_config("test_dependencies"),
                extra_source_files=configuration.get_config("extra_source_files"),
            )
        )

    def parse_and_match_tests(self, build_targets: List[str], configuration: BasePluginConfig):
        """
        Scan test folder and match test cases according to parsed configuration
        """
        if not self._test_folder:
            return 0
        self._process_test_items(configuration, build_targets)
        return len(self._test_cases)

    def run_tests(
        self, cmd_flags: set[BuildCmdFlags], platform: PlatformInfo, config: ConfigurationType
    ) -> Tuple[int, int, int]:
        """
        Main function which runs unit tests
        """
        if not any(self.test_cases_iterator):
            return (0, 0, 0)
        if BuildCmdFlags.NOTEST in cmd_flags:
            log_info(f"Build has '--notest' flag, tests for {self.project_file.parent.stem} will not run")
            return (0, 0, 0)

        runner = UnitTestRunner.create_test_runner(platform, config)

        if runner:
            return runner.run_tests(self.test_cases_iterator)
        else:
            log_info(
                f"Tests for {self.project_file.parent.stem} not running in the native or simulator platform, tests will not run"
            )
            return (0, 0, 0)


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
