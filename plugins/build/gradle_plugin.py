# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
from dataclasses import dataclass, field
from typing import Dict, Any

from common.interfaces.plugin_interface import PluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.enums import PluginType
from common.types.json_property import JsonProperty
from common.types.exceptions import JsonConfigValueIssue
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_error, log_info
from common.utils.system import clean_directory
from common.vars import HOST_IS_WINDOWS


class GradleBuildPlugin(PluginInterface):
    """
    Helper build plugin which just triggers gradle build
    """

    @dataclass
    class GradleConfig(BasePluginConfig):
        """
        Derived target JSON setup for gradle configuration

        Attributes:
            gradle_project_path (JsonProperty[Path]): Gradle project path string
        """

        gradle_project_path: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("gradle-project-path", str)])
            if "gradle-project-path" in plugin_config:
                self.gradle_project_path.value = plugin_config.get("gradle-project-path")
            return self

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.BUILD

    @staticmethod
    def name():
        return "gradle-build"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SIXIT Gradle Build plugin for gradle projects build", GradleBuildPlugin, GradleBuildPlugin.GradleConfig
        )

    def build(self, build_info):
        """
        Performs project build according to provided plugin configuration
        """
        gradle_project = build_info.root_project.build_profile.project.get().get_config(
            self.name(), "gradle_project_path", build_info.platform_info
        )
        if not gradle_project:
            log_error(
                f'Failed to get "gradle_project_path" config for project {build_info.root_project.json_file.as_posix()}'
            )
            return
        gradle_project = build_info.root_project.json_file.parent / gradle_project
        if not gradle_project.exists():
            log_error(f'Directory "{gradle_project.as_posix()}" doesnt exists')
            return
        clean_directory(gradle_project / ".gradle")
        clean_directory(gradle_project / "app/.cxx")
        args = [
            f"gradle{'.bat' if HOST_IS_WINDOWS  else ''}",
            "--no-daemon",
            "-Dorg.gradle.caching=false",
            # setup 10GB vm mem size
            "-Dorg.gradle.jvmargs=-Xmx10G",
            f"-PcmakePath={(build_info.build_path / 'CMakeLists.txt').absolute().as_posix()}",
            f"-PbuildDir={build_info.build_path.resolve().as_posix()}",
            f"-PabiFilter={'arm64-v8a' if build_info.platform_info.architecture.is_arm64 else 'x86_64'}",
            f"-PcmakePath={(build_info.build_path.resolve() / 'CMakeLists.txt').as_posix()}",
            "-p",
            gradle_project.absolute().as_posix(),
            "assembleDebug" if build_info.configuration.is_debug else "assembleRelease",
        ]
        log_info("Execute Gradle Command: " + " ".join(args))
        from helpers.compiler_output_check import CompilerOutputCheck

        CompilerOutputCheck(build_info, args).run()
        log_info("Gradle build succeeded.")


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
