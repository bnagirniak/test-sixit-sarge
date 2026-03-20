# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco


import copy
import subprocess
from dataclasses import dataclass, field
from typing import Any, Dict

from common.interfaces.build_plugin_interface import BuildPluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.build_manager import BuildManager
from common.types.config_types import NpmConfiguration
from common.types.enums import BuildCmdFlags, StageType
from common.types.exceptions import JsonConfigValueIssue
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_error, log_info
from helpers import deploy_helper


class NpmPlugin(BuildPluginInterface):
    """
    Provides basic configuration for NPM
    """

    @dataclass
    class NpmConfig(BasePluginConfig):
        """
        Derived target JSON setup for npm

        Attributes:
        """

        copy_path: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        release: JsonProperty[NpmConfiguration] = field(default_factory=lambda: JsonProperty[NpmConfiguration]())
        debug: JsonProperty[NpmConfiguration] = field(default_factory=lambda: JsonProperty[NpmConfiguration]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("debug", dict), ("release", dict), ("copy-path", str)])
            self.copy_path.value = plugin_config.get("copy-path")
            if "debug" in plugin_config:
                self.debug.value = NpmConfiguration().from_dict(plugin_config.get("debug"))
            if "release" in plugin_config:
                self.release.value = NpmConfiguration().from_dict(plugin_config.get("release"))
            return self

    @staticmethod
    def name():
        return "sixit-npm-server"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Base SIXIT NPM plugin", NpmPlugin, NpmPlugin.NpmConfig)

    def can_execute(self, build_info):
        return (
            super().can_execute(build_info)
            and StageType.DEPLOY not in build_info.stage
            and BuildCmdFlags.DEV_GENERATE not in build_info.cmd_flags
        )

    def execute(self, build_info: BuildManager):
        """
        Performs the build process.
        """
        subprocess.run(["npm", "install"], cwd=build_info.root_project_path, check=True)

        build_config = build_info.root_project.build_profile.project.get().get_config(
            self.name(), f"{build_info.configuration.value}/npm_command", build_info.platform_info
        )
        if not build_config:
            log_error(f"No npm_command found for {build_info.root_project} on {build_info.configuration}")
            return
        log_info(f"Extracted {build_info.configuration.value}/npm_command: {build_config}")
        subprocess.run(["npm", "run", build_config], cwd=build_info.root_project_path, check=True)

        if BuildCmdFlags.UNOFFICIAL not in build_info.cmd_flags:
            log_info("Official candidate build, zip and upload to ci-central")

            path = build_info.root_project.build_profile.project.get().get_config(
                self.name(), "copy_path", build_info.platform_info
            )
            log_info(f'Extracted copy_path: {path if path else "NONE"}')

            if path:
                folder = build_info.root_project_path / deploy_helper.sanitize_posix_path(path)
                base = build_info.root_project_path
            else:
                folder = build_info.root_project_path
                base = build_info.root_project_path.parent

            zip_file = deploy_helper.zip_and_upload_to_ci_central(folder, base, build_info.repo_root_path)
            log_info(f"Deployed: {zip_file}")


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
