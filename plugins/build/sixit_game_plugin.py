# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
import os
import subprocess
from pathlib import Path

from dataclasses import dataclass, field
from typing import Any, Dict

from common.interfaces.build_plugin_interface import BuildPluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.build_manager import BuildManager
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_error, log_info, log_warning
from common.utils.system import clean_directory, unzip_file
from common.vars import HOST_IS_DARWIN, HOST_IS_LINUX, HOST_IS_WINDOWS
from helpers import deploy_helper
from helpers.plugins_accessor import PluginsAccessor


class SixitGamePlugin(BuildPluginInterface):
    """
    Provides basic build implementation for sixit games projects
    """

    @dataclass
    class SixitGameConfig(BasePluginConfig):
        """
        Derived target JSON setup for SIXIT games projects
        """

        rpgeditor_path: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        host: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        port: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        user: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                return self
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(
                plugin_config, [("host", str), ("port", str), ("user", str), ("rpgeditor_path", str)]
            )
            self.rpgeditor_path.value = plugin_config.get("rpgeditor-path")
            self.host.value = plugin_config.get("host")
            self.port.value = plugin_config.get("port")
            self.user.value = plugin_config.get("user")
            return self

    @staticmethod
    def name():
        return "sixit-game"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Base SIXIT Game build plugin", SixitGamePlugin, SixitGamePlugin.SixitGameConfig)

    @staticmethod
    def _run_command(editor_cwd: Path, cmd: str):
        """
        Runs a command with the given working directory.
        """
        env = os.environ.copy()
        env["PATH"] = str(editor_cwd) + os.pathsep + env["PATH"]
        env["QT_QPA_FONTDIR"] = ""
        lib_dir = (editor_cwd / "../lib/").resolve().absolute()
        if not HOST_IS_LINUX:
            if (lib_dir / "Release").exists():
                lib_dir = lib_dir / "Release"
            else:
                lib_dir = lib_dir / "Debug"
        if HOST_IS_DARWIN:
            env["DYLD_LIBRARY_PATH"] = f"{str(lib_dir)}:{env.get('DYLD_LIBRARY_PATH', '')}"
        elif HOST_IS_LINUX:
            env["LD_LIBRARY_PATH"] = f"{str(lib_dir)}:{env.get('LD_LIBRARY_PATH', '')}"
        try:
            log_info(f"Export command: {cmd}")
            log_info(f"Working directory: {editor_cwd.as_posix()}")
            result = subprocess.run(
                check=True, args=cmd.split(), cwd=editor_cwd.absolute().as_posix(), env=env, timeout=200
            )
            if result.returncode != 0:
                log_error(f"Error (non-zero return code {result.returncode}) during running: {cmd}")
                return False
        except Exception as e:
            log_error(f"Unexpected error during export command: {e}, for command: {cmd}")
            return False
        return True

    def _export(self, project_name: str, build: BuildManager, export_folder, rpg_editor: Path):
        """
        Export all assets and scripts to resulted directory
        """
        log_info(f"Exporting {project_name} with {rpg_editor.as_posix()}")
        command = rpg_editor.resolve().absolute().as_posix()
        if HOST_IS_LINUX:
            command = "xvfb-run --auto-servernum " + command
        command = (
            command
            + f" --input {build.root_project.json_file.parent.as_posix()} --export-and-quit {export_folder.as_posix()}"
        )
        self._run_command(rpg_editor.parent, command)
        log_info(f"Project {project_name} exported into {export_folder.as_posix()}")

    def _find_first_executable(self, start_dir, filename):
        """
        Traverse the directory recursively to find the file
        """
        for root, _, files in os.walk(start_dir):
            for file in files:
                if file == filename:
                    # Return the full path to the first match
                    return Path(os.path.join(root, file))
        return None  # If no match is found

    def _prepare_rpgeditor_instance(self, project_name: str, destination: Path, config):
        """
        Downloads and unpacks rpgeditor instance
        """
        rpgeditor_src = config.get_config("rpgeditor_path")
        if not rpgeditor_src:
            log_error(f"Missing rpgeditor config for {project_name}")
            return
        host_cfg = config.get_config("host")
        if not host_cfg:
            log_error(f"Failed to get host for {self.name()} plugin in project {project_name}")
            return
        host = deploy_helper.sanitize_host(host_cfg)
        port_cfg = config.get_config("port")
        if not port_cfg:
            log_error(f"Failed to get port for {self.name()} plugin in project {project_name}")
            return
        port = deploy_helper.sanitize_number(port_cfg)
        user_cfg = config.get_config("user")
        if not user_cfg:
            log_error(f"Failed to get user for {self.name()} plugin in project {project_name}")
            return
        user = deploy_helper.sanitize_host(user_cfg)
        deploy_helper.download_with_scp(rpgeditor_src, host, port, user, destination.as_posix())
        zip_file = next((file for file in os.listdir(destination) if file.endswith(".zip")), None)
        if not zip_file:
            log_error(f"Missing zip file in build folder {destination.as_posix()}")
            return
        rpg_editor_path = destination / "rpgeditor"
        rpg_editor_path.mkdir(parents=True, exist_ok=True)
        unzip_file((destination / zip_file), rpg_editor_path)
        return self._find_first_executable(rpg_editor_path, "rpgeditor.exe" if HOST_IS_WINDOWS else "rpgeditor")

    def _deploy_to_server(self, archive_name: str, build_folder, export_folder, build: BuildManager):
        """
        Deploys exported archive to server
        """
        deploy_plugin_descriptor = PluginsAccessor().get_plugin_descriptor("sixit-scp-deploy")
        if deploy_plugin_descriptor:
            deploy_plugin = deploy_plugin_descriptor.plugin_constructor()
            zip_file_path = build_folder / archive_name
            log_info(f"Archive GAME artifact ({zip_file_path.as_posix()})")
            deploy_helper.zip_file_or_folder(export_folder, build_folder, zip_file_path)
            log_info("Upload GAME artifact to server")
            deploy_plugin.upload(build, zip_file_path)
        else:
            log_warning(f"Skip sixit-scp-deploy creation for {build.root_project.json_file.parent} project")

    def execute(self, build_info: BuildManager):
        """
        Performs the build process.
        """
        project_name = build_info.root_project.build_profile.project.get().name.get()
        log_info(f"Executing SIXIT Game Export for {project_name}")
        config = build_info.root_project.build_profile.project.get().get_plugin_config(
            self.name(), build_info.platform_info
        )
        if not config:
            log_error(f"Missing config for {self.name()} plugin in project {project_name}")
            return
        build_folder = build_info.root_project_path / "build"
        clean_directory(build_folder)
        build_folder.mkdir(parents=True, exist_ok=True)
        rpg_editor = self._prepare_rpgeditor_instance(project_name, build_folder, config)
        if not rpg_editor:
            log_warning(f"Interrupt game plugin for {project_name} due to missing rpgeditor")
            return
        self._export(project_name, build_info, build_folder / f"{project_name}_export", rpg_editor)
        self._deploy_to_server(
            f"{project_name}_export_{build_info.platform_info.platform.value}_"
            f"{build_info.platform_info.architecture.value}.zip",
            build_folder,
            build_folder / f"{project_name}_export",
            build_info,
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
