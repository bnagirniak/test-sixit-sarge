# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import os
from dataclasses import dataclass, field
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict
import copy

from common.interfaces.prebuild_plugin_interface import PrebuildPluginInterface
from common.interfaces.source_control_plugin_interface import SourceControlPluginInterface
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.build_manager import BuildManager
from common.utils import log
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.exceptions import EnvironmentConfigIssue
from common.types.enums import BuildCmdFlags, SourceControlType, StageType
from helpers.plugins_accessor import PluginsAccessor
from common.types.config_types import SargeProject
from common.vars import OFFICIAL_BUILD_VAR_NAME, OFFICIAL_BUILD_IP, TELL_MY_IP


class OfficialBuildPlugin(PrebuildPluginInterface):
    """
    Provides basic SIXIT C++ includes validation logic for SARGE projects
    """

    @dataclass
    class OfficialBuildConfig(BasePluginConfig):
        """
        Official build configuration
        """

        version_file: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if not "plugin-config" in config_dict:
                return self
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("version_file", str)])
            if "version_file" in plugin_config:
                self.version_file.value = plugin_config["version_file"]
            return self

    @staticmethod
    def name():
        return "official-build"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SARGE Official Build plugin", OfficialBuildPlugin, OfficialBuildPlugin.OfficialBuildConfig
        )

    def _verify_env_var(self):
        if OFFICIAL_BUILD_VAR_NAME not in os.environ:
            log.log_fatal(EnvironmentConfigIssue, f"Fail official build: Env var '{OFFICIAL_BUILD_VAR_NAME}' not found")

        if os.environ[OFFICIAL_BUILD_VAR_NAME] != "1":
            log.log_fatal(
                EnvironmentConfigIssue,
                f"Fail official build: Env var '{OFFICIAL_BUILD_VAR_NAME}="
                f"{os.environ[OFFICIAL_BUILD_VAR_NAME]} (expected to be '1')",
            )

        log.log_info(f"Official build env var '{OFFICIAL_BUILD_VAR_NAME}={os.environ[OFFICIAL_BUILD_VAR_NAME]}'")

    def _verify_official_build_ip(self):
        log.log_info(f"Try to discover public ip connecting to '{TELL_MY_IP}'")

        def get_public_ip(addr: str) -> str:
            """Discover the public ip of this host"""

            contents = urllib.request.urlopen(addr, timeout=5)

            ip = contents.read().decode("utf-8").strip()
            if ip.startswith("::ffff:"):
                # ipv6 address, remove prefix
                ip = ip[7:]

            return ip

        # we retry 3 times before error, with delay
        ip = ""
        try:
            ip = get_public_ip(TELL_MY_IP)
        except:
            log.log_warning(f"Failed to discover public ip connecting to '{TELL_MY_IP}', wait 5 seconds before retry")
            time.sleep(5)

        if not ip:
            try:
                ip = get_public_ip(TELL_MY_IP)
            except:
                log.log_warning(
                    f"Failed again to get public ip connecting to {TELL_MY_IP}, wait 30 seconds before retry"
                )
                time.sleep(30)

        if not ip:
            try:
                ip = get_public_ip(TELL_MY_IP)
            except:
                log.log_fatal(
                    EnvironmentConfigIssue, f"Failed third time to get public ip connecting to {TELL_MY_IP}, giving up"
                )

        if ip in OFFICIAL_BUILD_IP:
            log.log_info(f"Official build ip '{ip}'")
        else:
            # log.log_warning(f"Fail official build. Public ip {ip} not allowed")
            log.log_fatal(EnvironmentConfigIssue, f"Fail official build. Public ip {ip} not allowed")

    def _verify_svn_repos_status(self):
        sc_plugin: SourceControlPluginInterface = (
            PluginsAccessor().get_plugin_descriptor(SourceControlType.SVN.value).plugin_constructor()
        )
        root = sc_plugin.get_repo_root(Path(__file__))

        if not sc_plugin.is_pure(root):
            # log.log_warning("Cannot perform official build. Repository is not pure.")
            log.log_fatal(EnvironmentConfigIssue, "Cannot perform official build. Repository is not pure.")

        if not sc_plugin.is_clean(root):
            # log.log_warning("Cannot perform official build. Repository is not clean.")
            log.log_fatal(EnvironmentConfigIssue, "Cannot perform official build. Repository is not clean.")

    def _get_revision(self):
        sc_plugin: SourceControlPluginInterface = (
            PluginsAccessor().get_plugin_descriptor(SourceControlType.SVN.value).plugin_constructor()
        )
        root = sc_plugin.get_repo_root(Path(__file__))

        branch = sc_plugin.get_branch_name(root)
        if branch == "trunk":
            return sc_plugin.get_current_revision(root)

        url = sc_plugin.get_url(root)
        trunk_url = url[: -len(branch)] + "trunk"
        revision = sc_plugin.get_current_revision(trunk_url)
        return f"{revision}+"

    def _update_project_version(self, project: SargeProject, revision: str, platform_info):
        """
        Performs validation for certain project source files

        Arguments:
            project (SargeProject): Project file to be verified
            platform_info (PlatformInfo): info about current build platform
        """
        if project.is_test_dependency:
            return

        log.log_debug(
            f"Official build verify for {project.build_profile.project.get().name.get()}", component_name=self.name()
        )

        config = project.build_profile.project.get().get_plugin_config(self.name(), platform_info)
        if (
            not config
            or not isinstance(config, OfficialBuildPlugin.OfficialBuildConfig)
            or not config.version_file.has_value()
        ):
            log.log_debug(
                f"Project {project.build_profile.project.get().name.get()} doesnt have official build "
                f"settings for {platform_info}"
            )
            return

        version_file: Path = project.json_file.parent / config.version_file.get()
        if not version_file.is_file():
            log.log_error(f"File {version_file} doesn't exist")
            return

        log.log_info(f"Writing revision {revision} to {version_file}")
        text = version_file.read_text("utf-8")
        REPLACEMENT = '"UNOFFICIAL"'
        replacement_count = text.count(REPLACEMENT)
        if replacement_count == 0:
            log.log_warning(f"There is no {REPLACEMENT} in {version_file}")
            return
        if replacement_count > 1:
            log.log_warning(f"There are several {REPLACEMENT} in {version_file}")

        text = text.replace(REPLACEMENT, f'"{revision}"')
        version_file.write_text(text)
        log.log_debug(f"Written revision {revision} to {version_file}")

    def execute(self, build_manager: BuildManager):
        """
        Performs project PRE-build action according to provided build setup
        """
        is_official = (
            StageType.DEPLOY not in build_manager.stage and BuildCmdFlags.UNOFFICIAL not in build_manager.cmd_flags
        )
        if not is_official:
            log.log_info("Build is not official")
            return

        start = time.time()

        self._verify_env_var()
        self._verify_official_build_ip()
        self._verify_svn_repos_status()

        revision = self._get_revision()
        log.log_info(f"!!!!!   Official build   !!!!!\n" f"Revision: {revision}.")

        self._update_project_version(build_manager.root_project, revision, build_manager.platform_info)
        for dep_project in build_manager.dependencies.values():
            self._update_project_version(dep_project, revision, build_manager.platform_info)

        log.log_info(f"Verification time: {time.time() - start:.2f}s")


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
