# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
import subprocess
from dataclasses import dataclass, field
from typing import Dict, Any

from common.interfaces.build_plugin_interface import BuildPluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.build_manager import BuildManager
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.exceptions import JsonConfigValueIssue
from common.utils.log import log_info


class MkdocsPlugin(BuildPluginInterface):
    """
    Provides basic SIXIT configuration for MkDocs documentation generation.
    """

    @dataclass
    class MkdocsConfig(BasePluginConfig):
        """
        Derived target JSON setup for MkDocs plugin.

        Attributes:
            config_file (JsonProperty[str]): Path to the MkDocs configuration file.
            site_dir (JsonProperty[str]): Target directory for site.
        """

        config_file: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        site_dir: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} does not have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("config-file", str), ("site-dir", str)])
            self.config_file.value = plugin_config.get("config-file")
            self.site_dir.value = plugin_config.get("site-dir")
            return self

    @staticmethod
    def name():
        return "mkdocs-plugin"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "Base SIXIT MkDocs plugin for generating documentation", MkdocsPlugin, MkdocsPlugin.MkdocsConfig
        )

    def can_execute(self, build_info):
        return super().can_execute(build_info) and build_info.platform_info.platform.is_mkdocs

    def execute(self, build_info: BuildManager):
        """
        Performs the documentation generation process.
        """
        config = build_info.root_project.build_profile.project.get().get_plugin_config(
            self.name(), build_info.platform_info
        )
        config_file = build_info.root_project.json_file.parent / config.config_file.value
        args = ["mkdocs", "build", "--config-file", str(config_file), "--site-dir", str(build_info.bin_build_path)]
        log_info(f"Running: {args}")
        subprocess.run(check=True, args=args, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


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
