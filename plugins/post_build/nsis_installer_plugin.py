# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
from dataclasses import dataclass, field
import os
import sys
from pathlib import Path
import subprocess
from typing import Any, Dict, Optional
from common.interfaces.plugin_interface import PluginInterface
from common.types.exceptions import JsonConfigValueIssue
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_error, log_info, log_time_info
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.build_manager import BuildManager
from common.types.enums import PluginType
from common.utils.system import get_project_repo_root
from common.utils.temporary_directory import create_dir
from common.vars import BUILD_DIR_NAME


class NSISInstallerPlugin(PluginInterface):
    """
    Provides functionality to create nsis installation bundle
    """

    @dataclass
    class NSISInstallerPluginConfig(BasePluginConfig):
        """
        Derived target JSON setup for installer creation plugin
        """
        nsis_plugin: JsonProperty[Path] = field(default_factory=lambda: JsonProperty[Path]())
        installer_script: JsonProperty[Path] = field(default_factory=lambda: JsonProperty[Path](is_mandatory=True))

        def from_dict(self, config_dict: Dict[str, Any]):
            if not 'plugin-config' in config_dict:
                raise JsonConfigValueIssue(
                    f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict['plugin-config'])
            self.validate_cfg_elements(plugin_config, [('nsis-plugin', str), ('installer-script', str)])
            if 'nsis-plugin' in plugin_config:
                self.nsis_plugin.value = Path(plugin_config['nsis-plugin'])
            if 'installer-script' in plugin_config:
                self.installer_script.value = Path(plugin_config['installer-script'])
            return self

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.POST_BUILD

    @staticmethod
    def name():
        return "nsis-installer"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("SARGE NSIS installation bundle creator plugin",
                                     NSISInstallerPlugin, NSISInstallerPlugin.NSISInstallerPluginConfig)

    def _build_nsis_plugin(self, nsis_project: Path):
        """
        Build each external nsis plugin project
        """
        repo_root_path = get_project_repo_root(nsis_project)
        config = "Release"
        env = os.environ.copy()
        env["PATH"] = str(repo_root_path) + os.pathsep + env["PATH"]
        log_info(f'Preparing {config} NSIS plugin {nsis_project}')
        cmd = [f'{sys.executable}', f'{repo_root_path}/sixit/sarge/build.py', f'{nsis_project}', '--conf',
               f'{config.lower()}', '--smartco', '--platforms', 'windows_x86', '--clean', '--log-level=error']
        log_info(f'CWD: {repo_root_path}\nBuild nsis plugin: {" ".join(cmd)}')
        subprocess.run(check=True, args=cmd, cwd=repo_root_path, env=env, timeout=400)
        return Path(repo_root_path / nsis_project / f'{BUILD_DIR_NAME}/windows_x86_{config}/bin/{config}')

    def _make_nsis_command(self, build_project_dir: Path, output_dir: Path, nsis_plugin: Optional[Path], installer_script: Path):
        """
        Generates installer for specified project and includes compiled nsis plugins
        """
        plugin_parameter = f'/DPLUGIN_FOLDER={nsis_plugin.as_posix()}' if nsis_plugin else ""
        cmd = ['makensis', f'/DBUILD_FOLDER={build_project_dir.as_posix()}', f'/DOUTPUT_DIR={output_dir.as_posix()}',
               f'{plugin_parameter}', f'{installer_script.as_posix()}']
        log_info(f'OUT DIR: {output_dir.as_posix()}\nGenerate installer: {" ".join(cmd)}')
        create_dir(output_dir)
        subprocess.run(check=True, args=cmd)

    def create_installer(self, build: BuildManager):
        """
        Creates installer file for target root project
        """
        config = build.root_project.build_profile.project.get().get_plugin_config(self.name(), build.platform_info)
        if not config:
            log_info(f'Skip nsis installer creation - no configs')
            return
        nsis_script = config.get_config("installer_script")
        if not nsis_script:
            log_error(f'Missing installer script (nsi) for {self.name()} plugin, cannot generate installer')
            return
        with log_time_info(f"Run {self.name()} to generate installer file"):
            compiled_nsis_plugin: Optional[Path] = None
            nsis_plugin = config.get_config("nsis_plugin")
            if nsis_plugin:
                log_info(f"Prepare NSIS plugin")
                compiled_nsis_plugin = self._build_nsis_plugin(nsis_plugin)
            self._make_nsis_command(build.bin_build_path, build.installer_build_path, compiled_nsis_plugin,
                                    Path(build.root_project_path / nsis_script))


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
