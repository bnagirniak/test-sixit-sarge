# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco


import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set
from pathlib import Path
import subprocess

from common.types.exceptions import JsonConfigValueIssue
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_info, log_time_info, log_debug
from common.interfaces.base_plugin_config import BasePluginConfig
from common.interfaces.test_runner_plugin_interface import TestRunnerPluginInterface
from common.types.build_manager import BuildManager
from common.types.enums import StageType
from common.types.exceptions import TestError


@dataclass
class WererabbitTestCaseConfig(TestRunnerPluginInterface.TestRunnerConfig):
    """Defines wererabbit-test plugin test-case configuration"""

    UNIVERSAL_PIPELINES = [
        "input-py-py-ts-ts-py-cpp",
        "input-ts-ts-py-py-ts-cpp",
    ]

    file: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str](is_mandatory=True, is_final=True))
    flags: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
    pipelines: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())

    def _infer_pipelines_from_file(self) -> List[str]:
        """Infers pipeline list from file extension if not explicitly provided."""
        file_path = Path(self.file.get())
        file_ext = file_path.suffix.lstrip(".")

        if file_ext not in ("py", "ts"):
            raise JsonConfigValueIssue(f"Invalid or unsupported file extension: '.{file_ext}'")

        inferred = [p.replace("input", file_ext) for p in self.UNIVERSAL_PIPELINES]
        log_debug(f"Inferred pipelines for .{file_ext}: {inferred}")
        return inferred

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("file", str), ("flags", list), ("pipelines", list)])
        self.file.value = config_dict.get("file")
        self.flags.value = config_dict.get("flags", [])
        self.pipelines.value = config_dict.get("pipelines") or self._infer_pipelines_from_file()
        return self


class WererabbitTestPlugin(TestRunnerPluginInterface):
    """
    Provides logic for building and running generated wererabbit tests
    """

    @dataclass
    class WererabbitTestConfig(BasePluginConfig):
        """
        Attributes:
            test_cases (JsonProperty[List[WererabbitTestCaseConfig]]): Test case configuration
        """

        flags: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
        test_cases: JsonProperty[List[WererabbitTestCaseConfig]] = field(
            default_factory=lambda: JsonProperty[List[WererabbitTestCaseConfig]](is_mandatory=False)
        )

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesn\'t have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("flags", list), ("test-cases", list)])

            self.flags.value = plugin_config.get("flags", [])

            for test_case_json in plugin_config.get("test-cases", []):
                test_case = WererabbitTestCaseConfig().from_dict(test_case_json)
                if not self.test_cases.value:
                    self.test_cases.value = []
                self.test_cases.value.append(test_case)
            return self

    @staticmethod
    def name():
        return "wererabbit-test"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """Provides information about plugin capabilities."""
        return PluginDescriptionInfo(
            "SARGE wererabbit test plugin for building and running generated c++ tests",
            WererabbitTestPlugin,
            WererabbitTestPlugin.WererabbitTestConfig,
        )

    def _generate_pipeline(
        self, pipeline: str, test_case: WererabbitTestCaseConfig, build: BuildManager
    ) -> Optional[str]:
        source_file = build.repo_root_path / test_case.file.get()
        test_name = source_file.stem
        pipeline_dir = build.build_path / "compiled" / test_name / pipeline
        pipeline_dir.mkdir(parents=True, exist_ok=True)

        log_info(f"Pipeline {test_name}/{pipeline} ...")
        pipes = pipeline.split("-")
        for i in range(1, len(pipes)):
            # set target name with calculating same previous target names
            target_file = pipeline_dir / f"{test_name}.{pipes[i]}"
            self._compile_with_wererabbit(build, test_case, source_file, target_file)

            source_file = target_file

        if target_file.suffix != ".cpp":
            return None

        # Compile common modules (every from 'helpers' folder)
        helpers_dir = build.repo_root_path / "sixit/wererabbit-test/e2e-tests/test/helpers"
        target_helpers_dir = pipeline_dir / "helpers"
        target_helpers_dir.mkdir(parents=True, exist_ok=True)
        for module_path in helpers_dir.iterdir():
            if not module_path.is_file():
                continue

            module_name = module_path.stem
            module_target = target_helpers_dir / f"{module_name}.h"

            log_debug(f"Compiling common module {str(module_path)} to {str(module_target)}")
            self._compile_with_wererabbit(build, test_case, module_path, module_target)

        return target_file

    def _build_test(self, test_file: Path, test_case: WererabbitTestCaseConfig, build: BuildManager):
        cmake_file = test_file.parent / "CMakeLists.txt"
        wererabbit_support_dir = Path(build.bin_build_path / "wererabbit").as_posix()
        log_info(f"Generating {cmake_file}")
        cmake_file.write_text(
            f"""
cmake_minimum_required(VERSION 3.16)
project({Path(test_case.file.get()).stem})
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CONFIGURATION_TYPES "{build.configuration.value.capitalize()}" CACHE STRING "Single config only" FORCE)
message(STATUS "CMAKE_BUILD_TYPE: ${{CMAKE_BUILD_TYPE}}")
include_directories("{wererabbit_support_dir}")
add_executable(${{PROJECT_NAME}} "{test_file.name}")
"""
        )

        conf_args = [
            "cmake",
            "-S",
            ".",
            "-B",
            "build",
            "-DCMAKE_C_COMPILER_WORKS=1",
            "-DCMAKE_CXX_COMPILER_WORKS=1",
            "-DCMAKE_EXPORT_COMPILE_COMMANDS=OFF",
        ]
        log_info(f"Configuring: `{' '.join(conf_args)}`")
        subprocess.check_call(conf_args, cwd=str(test_file.parent))

        build_args = ["cmake", "--build", "build", "--config", build.configuration.value.capitalize()]
        log_info(f"Building: `{' '.join(build_args)}`")
        subprocess.check_call(build_args, cwd=str(test_file.parent))

    def _run_test(self, test_file: Path, test_case: WererabbitTestCaseConfig, build: BuildManager):
        test_exe = test_file.parent / "build"
        test_exe /= (
            f"{build.configuration.value.capitalize()}/{Path(test_case.file.get()).stem}.exe"
            if build.platform_info.platform.is_windows
            else Path(test_case.file.get()).stem
        )

        log_info(f"Running: {test_exe}")
        try:
            subprocess.check_call([str(test_exe)], cwd=str(test_file.parent))
        except subprocess.CalledProcessError as e:
            raise TestError(f"Test {test_exe} failed with exit code {e.returncode}")

    def _compile_with_wererabbit(
        self, build: BuildManager, test_case: WererabbitTestCaseConfig, source: Path, target: Path
    ):
        """Compile source file into target with wererabbit."""
        wererebbit_cli = build.bin_build_path / build.root_project.build_profile.project.get().name.get()
        common_flags = self._normalize_include_flags(
            build.root_project.build_profile.project.get()
            .get_plugin_config(self.name(), build.platform_info)
            .flags.get(),
            build.repo_root_path,
        )

        try:
            args = [str(wererebbit_cli), str(source), str(target), *common_flags, *test_case.flags.get()]
            log_info(f"Compiling wererabbit: `{' '.join(args)}`")
            subprocess.check_call(args, cwd=str(build.bin_build_path))
        except subprocess.CalledProcessError as e:
            raise TestError(f"{wererebbit_cli.name} failed with exit code {e.returncode}")

    @staticmethod
    def _normalize_include_flags(flags, repo_root: Path):
        result = []
        it = iter(flags)

        for flag in it:
            if flag != "-I":
                result.append(flag)
                continue

            p = Path(next(it))
            if not p.is_absolute():
                p = repo_root / p

            result.extend(("-I", str(p.resolve())))

        return result

    @staticmethod
    def _add_tests_from_test_dir(
        repo_root: Path, existing_test_cases: List[WererabbitTestCaseConfig]
    ) -> List[WererabbitTestCaseConfig]:
        include_dir = repo_root / "sixit/wererabbit-test/e2e-tests/test"
        if not include_dir.is_dir():
            return []

        already_listed: Set[str] = {Path(tc.file.get()).as_posix() for tc in (existing_test_cases or [])}

        discovered: List[WererabbitTestCaseConfig] = []

        for p in sorted(include_dir.rglob("*"), key=lambda x: x.as_posix()):
            is_file = p.is_file()
            is_test_ext = p.suffix in (".py", ".ts")
            is_test_name = p.stem.endswith("_test")

            if not (is_file and is_test_ext and is_test_name):
                continue

            rel_path = p.relative_to(repo_root).as_posix()
            if rel_path in already_listed:
                continue

            discovered.append(WererabbitTestCaseConfig().from_dict({"file": rel_path}))
            log_info(f"Auto-discovered test file: {rel_path}")

        return discovered

    def can_execute(self, build):
        return super().can_execute(build) and build.platform_info.is_native

    def execute(self, build: BuildManager):
        """Performs building and running generated c++ tests."""
        if StageType.BUILD not in build.stage:
            self.unzip_test_artifact(build)

        config = build.root_project.build_profile.project.get().get_plugin_config(self.name(), build.platform_info)

        auto_cases = self._add_tests_from_test_dir(build.repo_root_path, config.test_cases.value or [])
        if auto_cases:
            config.test_cases.value = config.test_cases.value or []
            config.test_cases.value.extend(auto_cases)
            log_info(f"Auto-discovered {len(auto_cases)} additional *_test files.")

        test_files = []
        with log_time_info("generate_pipelines"):
            for test_case in config.test_cases.get():
                for pipeline in test_case.pipelines.get():
                    test_file = self._generate_pipeline(pipeline, test_case, build)
                    if test_file:
                        test_files.append((test_file, test_case))

        if test_files:
            with log_time_info("build_tests"):
                for test_file, test_case in test_files:
                    self._build_test(test_file, test_case, build)

            with log_time_info("run_tests"):
                for test_file, test_case in test_files:
                    self._run_test(test_file, test_case, build)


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
