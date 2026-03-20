# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from common.interfaces.test_runner_plugin_interface import TestRunnerPluginInterface
from common.types.config_types import Dependency, SourceFile
from common.types.exceptions import JsonConfigValueIssue
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.enums import StageType
from common.types.build_manager import BuildManager
from common.utils.log import log_error, log_info


class SixitCppTestPlugin(TestRunnerPluginInterface):
    """
    Provides basic SIXIT C++ Test Run logic for SARGE projects
    """

    @dataclass
    class SixitCppTestConfig(TestRunnerPluginInterface.TestRunnerConfig):
        """
        Derived target JSON setup for test runner pluggins

        Atributes:
            test_dependencies (JsonProperty[List[str]]): List of other sarge projects as a dependencies of current
                                                         test targets (projects)
            extra_source_files (JsonProperty[List[SourceFile]]): List of additional files to be used in current to
                                                                 build each test project
            test_cases (JsonProperty[List[Dict]]): Tests configuration collection in current project
        """

        test_dependencies: JsonProperty[List[Dependency]] = field(
            default_factory=lambda: JsonProperty[List[Dependency]]()
        )
        extra_source_files: JsonProperty[List[SourceFile]] = field(
            default_factory=lambda: JsonProperty[List[SourceFile]]()
        )
        test_cases: JsonProperty[List[Dict]] = field(default_factory=lambda: JsonProperty[List[Dict]]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(
                plugin_config, [("test_cases", list), ("test-dependencies", list), ("extra-source-files", list)]
            )
            if "test-dependencies" in plugin_config:
                self.test_dependencies.value = [
                    Dependency().from_str(item) if isinstance(item, str) else Dependency().from_dict(item)
                    for item in plugin_config["test-dependencies"]
                ]
            if "extra-source-files" in plugin_config:
                self.extra_source_files.value = [
                    SourceFile().from_dict(file) for file in plugin_config["extra-source-files"]
                ]
            if "test-cases" in plugin_config:
                self.test_cases.value = plugin_config["test-cases"]
            return self

    @staticmethod
    def name():
        return "sixit-cpp-test"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SARGE SIXIT C++ Test Processing plugin for collecting, configuring and running C++ tests",
            SixitCppTestPlugin,
            SixitCppTestPlugin.SixitCppTestConfig,
        )

    def execute(self, build: BuildManager):
        """
        Performs test run process.
        """
        if StageType.BUILD not in build.stage:
            self.unzip_test_artifact(build)
        # TBD: somehow we need to propagate already parsed tests from cmake generator
        tests_setup = build.collect_tests_info()
        if sum([len(list(value.test_cases_iterator)) for value in tests_setup.values()]) == 0:
            log_info("No tests to execute", component_name=self.__class__.__name__)
            return
        log_info("Executing test cases for all projects")
        start = time.time()
        results: Tuple[int, int, int] = (0, 0, 0)
        executed_projects = 0
        for each in tests_setup.values():
            project_results = each.run_tests(build.cmd_flags, build.platform_info, build.configuration)
            if project_results == (0, 0, 0):
                continue
            executed_projects = executed_projects + 1
            results = (
                results[0] + project_results[0],
                results[1] + project_results[1],
                results[2] + project_results[2],
            )
        log_info(f"Executed {results[0]} tests in {executed_projects} projects: {time.time()-start:6.2f}s")
        if results[2] > 0:
            log_error(f"Passed {results[1]} tests; Failed {results[2]} tests. Please fix failures...")
        elif results[0] > 0:
            log_info(f"All {results[0]} tests passed. Great job!")
        else:
            log_info("Tests wasnt executed.")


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
