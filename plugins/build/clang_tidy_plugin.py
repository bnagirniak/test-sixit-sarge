# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco


import copy
from dataclasses import dataclass, field
from typing import Dict, Any, List
from pathlib import Path
import asyncio
import os
import shlex

from common.interfaces.build_plugin_interface import BuildPluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.build_manager import BuildManager
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.exceptions import JsonConfigValueIssue
from common.types.enums import BuildCmdFlags, StageType
from common.utils.log import log_info, log_error, log_time_info, log_debug
from helpers.cmake_file_generator import generate_cmake_file
import common.utils.smart_json as json


CLANG_TIDY_CMD = "clang-tidy-21"


class ClangTidyPlugin(BuildPluginInterface):
    """
    Additional code check with clang-tidy tool
    """

    @dataclass
    class ClangTidyConfig(BasePluginConfig):
        """
        Derived target JSON setup for clang-tidy plugin.

        Attributes:
            checks (JsonProperty[str]): clang-tidy -checks parameter
            exclude (JsonProperty[List[str]]): list of files to exclude from clang-tidy analysis
        """

        checks: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        exclude: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} does not have "plugin-config" object')

            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("checks", str), ("exclude", list)])
            self.validate_signature(plugin_config)
            self.checks.value = plugin_config.get("checks")
            self.exclude.value = plugin_config.get("exclude")
            return self

    @staticmethod
    def name():
        return "clang-tidy"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "Plugin which runs clang-tidy tool over project's source code",
            ClangTidyPlugin,
            ClangTidyPlugin.ClangTidyConfig,
        )

    def can_execute(self, build_info):
        # Note: not calling super(), because it chacks StageType.BUILD in build_info.stage, which isn't required
        return StageType.CLANG_TIDY in build_info.stage

    def execute(self, build_info: BuildManager):
        """
        Runs clang-tidy tool over project's source code
        """
        config = build_info.root_project.build_profile.project.get().get_plugin_config(
            self.name(), build_info.platform_info
        )
        with log_time_info("cmake-configure"):
            if BuildCmdFlags.CLEAN in build_info.cmd_flags:
                build_info.clean_build_directory()
            generate_cmake_file(build_info)
            build_info.cmake_configure()

        excludes = []
        if config.exclude.has_value():
            excludes.extend(build_info.root_project_path / f for f in config.exclude.value)

        if build_info.dependencies:
            for dep_path, dep_proj in build_info.dependencies.items():
                dep_config = dep_proj.build_profile.project.get().get_plugin_config(
                    self.name(), build_info.platform_info
                )
                if dep_config and dep_config.exclude.has_value():
                    excludes.extend(build_info.repo_root_path / dep_path / f for f in dep_config.exclude.value)

        def compile_args(cmd):
            ignore = True
            args = []
            for a in shlex.split(cmd):
                if ignore:
                    ignore = False
                    continue
                if a in ("-c", "-o"):
                    ignore = True
                    continue
                args.append(a)
            return args

        commands_args = []
        compile_commands = json.loads((build_info.build_path / "compile_commands.json").read_text())
        for compile_cmd in compile_commands:
            file = Path(compile_cmd["file"])
            if file in excludes:
                continue
            rfile = file.relative_to(build_info.repo_root_path)
            if "generated" in rfile.parts or "3rdparty" in rfile.parts:
                continue
            if not file.exists():
                continue

            commands_args.append(
                [
                    str(file),
                    f"-checks={config.checks.value}",
                    f"-warnings-as-errors={config.checks.value}",
                    "--",
                    *compile_args(compile_cmd["command"]),
                ]
            )

        #
        # Performing clang-tidy running by asynchronously creating subrocess on every source file,
        # and limiting number of simultaneuos subprocesses with number of cpu cores.
        #

        commands_count = 0

        async def run_clang_tidy(args, sem):
            nonlocal commands_count, commands_args
            async with sem:
                commands_count += 1
                command_num = commands_count
                log_info(f"Checking ({command_num}/{len(commands_args)}): {args[0]}")
                log_debug(f"Running ({command_num}/{len(commands_args)}): '{CLANG_TIDY_CMD} {' '.join(args)}'")
                proc = await asyncio.create_subprocess_exec(
                    CLANG_TIDY_CMD, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
                )
                stdout, stderr = await proc.communicate()
                stdout = stdout.decode()
                stderr = stderr.decode()
                log_info(f"Finished ({command_num}/{len(commands_args)}): {args[0]}")
                if stdout:
                    print(stdout)
                if stderr:
                    print(stderr)
                return proc.returncode

        async def run_commands():
            num_cores = os.cpu_count() or 4
            sem = asyncio.Semaphore(num_cores)
            tasks = [run_clang_tidy(args, sem) for args in commands_args]
            results = await asyncio.gather(*tasks)
            if any(r != 0 for r in results):
                log_error("Found clang-tidy errors")

        with log_time_info("build"):
            asyncio.run(run_commands())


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
