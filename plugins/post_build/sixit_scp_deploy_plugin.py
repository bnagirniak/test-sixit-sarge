# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
import subprocess
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, Any

from common.interfaces.plugin_interface import PluginInterface
from common.types.build_manager import BuildManager
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.enums import BuildCmdFlags, PluginType
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_info, log_error
from helpers import deploy_helper


class SixitScpDeployPlugin(PluginInterface):
    """
    Post-build plugin which deploys binaries
    """

    @dataclass
    class ScpDeployConfig(BasePluginConfig):
        """
        Provides settings for resource entitlements files
        """

        only_upload: JsonProperty[bool] = field(default_factory=lambda: JsonProperty[bool]())
        host: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        port: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        user: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        remote_path: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                return self
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(
                plugin_config,
                [("host", str), ("port", str), ("user", str), ("remote_path", str), ("only_upload", bool)],
            )
            self.host.value = plugin_config.get("host")
            self.port.value = plugin_config.get("port")
            self.user.value = plugin_config.get("user")
            self.remote_path.value = plugin_config.get("remote-path")
            self.only_upload.value = plugin_config.get("only-upload")
            return self

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.POST_BUILD

    @staticmethod
    def name():
        return "sixit-scp-deploy"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SARGE SIXIT Scp Deploy plugin", SixitScpDeployPlugin, SixitScpDeployPlugin.ScpDeployConfig
        )

    def remote_upload(self, user, host, port, remote_path, zip_file: Path, cwd: Path, use_orig_name=False):
        log_info("Upload zip")
        subprocess.run(
            [
                "scp",
                "-o",
                "StrictHostKeyChecking=no",
                "-P",
                port,
                str(zip_file.absolute()),
                f"{user}@{host}:{remote_path}/{'' if use_orig_name else 'build_artifact.zip'}",
            ],
            cwd=cwd,
            check=True,
            timeout=60,
        )

    def remote_unzip(self, user, host, port, remote_path, zip_root, zip_target_name, cwd: Path):
        log_info("Unzip new folder")
        subprocess.run(
            [
                "ssh",
                "-o",
                "StrictHostKeyChecking=no",
                f"{user}@{host}",
                "-p",
                port,
                f"cd {remote_path} && unzip -o build_artifact.zip && rm build_artifact.zip && "
                f"mv {zip_root}/{zip_target_name} {zip_target_name} && rmdir {zip_root}",
            ],
            cwd=cwd,
            check=True,
            timeout=60,
        )

    def remote_clean(self, user, host, port, remote_path, copy_path: str, cwd: Path):
        log_info(f"Delete old folder {remote_path}/{copy_path}")
        subprocess.run(
            [
                "ssh",
                "-o",
                "StrictHostKeyChecking=no",
                f"{user}@{host}",
                "-p",
                port,
                f"mkdir -p {remote_path} && cd {remote_path} && rm -rf {copy_path}",
            ],
            cwd=cwd,
            check=True,
            timeout=60,
        )

    def upload(self, build_info: BuildManager, zip_file: Path):
        """
        Performs scp deploy process.
        """
        if BuildCmdFlags.UNOFFICIAL in build_info.cmd_flags:
            log_info("Skip scp deploy task since build is unofficial")
            return

        project_name = build_info.root_project.build_profile.project.value.name.get()
        config = build_info.root_project.build_profile.project.get().get_plugin_config(
            self.name(), build_info.platform_info
        )

        if not config:
            return

        host = config.get_config("host")
        if not host:
            log_error(f"Failed to get host for {self.name()} plugin in project {project_name}")
            return
        host = deploy_helper.sanitize_host(host)
        port = config.get_config("port")
        if not port:
            log_error(f"Failed to get port for {self.name()} plugin in project {project_name}")
            return
        port = deploy_helper.sanitize_number(port)
        user = config.get_config("user")
        if not user:
            log_error(f"Failed to get user for {self.name()} plugin in project {project_name}")
            return
        user = deploy_helper.sanitize_host(user)
        remote_path = config.get_config("remote_path")
        if not remote_path:
            log_error(f"Failed to get remote_path for {self.name()} plugin in project {project_name}")
            return
        remote_path = deploy_helper.sanitize_posix_path(remote_path)
        root_path = build_info.repo_root_path
        only_upload = config.get_config("only_upload")
        if only_upload:
            self.remote_upload(user, host, port, remote_path, zip_file, root_path, True)
            return

        if build_info.platform_info.platform.is_mkdocs:
            self.remote_clean(user, host, port, remote_path, build_info.bin_build_path.name, root_path)
            self.remote_upload(user, host, port, remote_path, zip_file, root_path)
            self.remote_unzip(
                user, host, port, remote_path, build_info.build_path.name, build_info.bin_build_path.name, root_path
            )
        else:
            remote_path += f"/{build_info.configuration}"
            self.remote_clean(user, host, port, remote_path, build_info.bin_build_path.name, root_path)
            self.remote_upload(user, host, port, remote_path, zip_file, root_path)
            self.remote_unzip(
                user, host, port, remote_path, build_info.build_path.name, build_info.bin_build_path.name, root_path
            )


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
