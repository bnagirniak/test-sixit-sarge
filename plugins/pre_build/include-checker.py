# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
from dataclasses import dataclass, field
from time import time
from typing import Any, Dict, List

from common.interfaces.prebuild_plugin_interface import PrebuildPluginInterface
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.build_manager import BuildManager
from common.utils.log import log_info
from common.types.enums import BuildCmdFlags
from common.interfaces.base_plugin_config import BasePluginConfig
from checkers.include_scanner import IncludeDirectiveScanner


class IncludeCheckerPlugin(PrebuildPluginInterface):
    """
    Provides basic SIXIT C++ includes validation logic for SARGE projects
    """

    @dataclass
    class IncludeCheckerConfig(BasePluginConfig):
        """
        Include checker filter configuration
        """

        exclude_user_headers: JsonProperty[Dict[str, List[str]]] = field(
            default_factory=lambda: JsonProperty[Dict[str, List[str]]]()
        )
        exclude_sys_headers: JsonProperty[Dict[str, List[str]]] = field(
            default_factory=lambda: JsonProperty[Dict[str, List[str]]]()
        )

        @property
        def exclude_user_headers_info(self):
            return self.exclude_user_headers.get() if self.exclude_user_headers.has_value() else {}

        @property
        def exclude_sys_headers_info(self):
            return self.exclude_sys_headers.get() if self.exclude_sys_headers.has_value() else {}

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                return self
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("exclude_sys_headers", dict), ("exclude_user_headers", dict)])
            self.validate_signature(plugin_config)
            if "exclude-sys-headers" in plugin_config:
                self.exclude_sys_headers.value = plugin_config["exclude-sys-headers"]
            if "exclude-user-headers" in plugin_config:
                self.exclude_user_headers.value = plugin_config["exclude-user-headers"]
            return self

    @staticmethod
    def name():
        return "include-checker"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SARGE Include Check plugin for validation project dependencies",
            IncludeCheckerPlugin,
            IncludeCheckerPlugin.IncludeCheckerConfig,
        )

    def execute(self, build_manager: BuildManager):
        """
        Performs project PRE-build action according to provided build setup
        """
        if BuildCmdFlags.DIRTY in build_manager.cmd_flags:
            log_info("Skip includes validation since build is DIRTY")
            return
        start = time()
        scanner = IncludeDirectiveScanner(build_manager.repo_root_path, "experimental" in build_manager.cmd_flags)
        scanner.scan_project(build_manager, build_manager.root_project)
        for dep in build_manager.dependencies.values():
            scanner.scan_project(build_manager, dep)
        scanner.final_report()
        log_info(f"Includes Check time: {time() - start:.3f}s")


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
