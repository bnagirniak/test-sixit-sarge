# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any, Dict

from common.interfaces.postbuild_plugin_interface import PostbuildPluginInterface
from common.types.exceptions import JsonConfigValueIssue
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_error, log_info, log_warning
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.build_manager import BuildManager
from common.types.enums import BuildCmdFlags, StageType
from common.utils.system import remove_folder_from_zip, unzip_file
from helpers.plugins_accessor import PluginsAccessor
from helpers import deploy_helper


class SixitScpUploadPlugin(PostbuildPluginInterface):
    """
    Provides basic SIXIT C++ Upload logic for SARGE projects
    """

    @dataclass
    class SixitScpUploadConfig(BasePluginConfig):
        """
        Derived target JSON setup for upload pluggin

        Atributes:
        """

        host: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        port: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        user: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        remote_path: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])

            self.validate_cfg_elements(
                plugin_config, [("host", str), ("port", str), ("user", str), ("remote_path", str)]
            )

            self.host.value = plugin_config.get("host")
            self.port.value = plugin_config.get("port")
            self.user.value = plugin_config.get("user")
            self.remote_path.value = plugin_config.get("remote-path")
            return self

    @staticmethod
    def name():
        return "sixit-scp-upload"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SARGE SIXIT C++ Upload Processing plugin for uploading build artifact with scp",
            SixitScpUploadPlugin,
            SixitScpUploadPlugin.SixitScpUploadConfig,
        )

    def _find_apk(self, apk_folder: Path) -> Path:

        if apk_folder.exists():
            for filename in os.listdir(apk_folder):
                if filename.endswith(".apk"):
                    apk_file = apk_folder / filename
                    return apk_file

        return None

    def _upload_to_server(self, file: Path, build: BuildManager, ext: str = "zip"):

        project_name = build.root_project.build_profile.project.value.name.value
        config = build.root_project.build_profile.project.get().get_plugin_config(self.name(), build.platform_info)
        if not config:
            log_error(f"Failed to get config for {self.name()} plugin in project {project_name}")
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
        remote_path_cfg = config.get_config("remote_path")
        if not remote_path_cfg:
            log_error(f"Failed to get remote_path for {self.name()} plugin in project {project_name}")
            return
        remote_path = deploy_helper.sanitize_posix_path(remote_path_cfg)

        target_name = deploy_helper.make_file_name(
            project_name, build.platform_info.full_name, str(build.configuration), ext
        )

        remote_path = f"{remote_path}/{target_name}"

        deploy_helper.upload_with_scp(file, host, port, user, remote_path)

    def can_execute(self, build_info):
        return super().can_execute(build_info) and BuildCmdFlags.DEV_GENERATE not in build_info.cmd_flags

    def execute(self, build: BuildManager):
        """
        Performs upload process via scp.
        """
        is_deploy = StageType.DEPLOY in build.stage
        # Safe, does nothing if the flag isn't in the set
        is_official = not is_deploy and BuildCmdFlags.UNOFFICIAL not in build.cmd_flags

        if is_official:
            log_info("Official build, zip for upload to ci-central")
            base_path = build.build_path.parent

            def simple_zip_bin_build():
                if build.bin_build_path.exists():
                    log_info(f"Using bin folder at {build.bin_build_path}, zip for upload to ci-central")
                    return deploy_helper.zip_and_upload_to_ci_central(
                        build.bin_build_path, base_path, build.repo_root_path
                    )

            zip_file = None
            if build.platform_info.platform.is_ios:
                if iosapp := build.get_iosapp_archiver():
                    log_info("Generate xcarchive for ios application")
                    if archive := iosapp.generate_xcarchive(build):
                        log_info(f"Generated xcarchive at {archive}, for upload to ci-central")
                        zip_file = deploy_helper.zip_and_upload_to_ci_central(archive, base_path, build.repo_root_path)
            elif build.platform_info.platform.is_macos:
                if osxapp := build.get_osxapp_archiver():
                    log_info("Prepeare DMG app folder (copy files)")
                    if app_folder := osxapp.prepeare_dmg(build):
                        log_info("Official candidate zip and upload to ci-central")
                        zip_file = deploy_helper.zip_and_upload_to_ci_central(
                            app_folder, base_path, build.repo_root_path
                        )
                    else:
                        zip_file = simple_zip_bin_build()
            elif build.platform_info.platform.is_android:
                apk_folder = build.build_path / "outputs/apk" / str(build.configuration)
                if apk_file := self._find_apk(apk_folder):
                    log_info(f"Found apk file at {apk_file}, zip for upload to ci-central")
                    zip_file = deploy_helper.zip_and_upload_to_ci_central(apk_file, base_path, build.repo_root_path)
            elif build.platform_info.platform.is_windows:
                # Only for windows we want check if nsis installed should be created
                if build.configuration.is_release:  # only for release builds
                    if nsis_plugin_descriptor := PluginsAccessor().get_plugin_descriptor("nsis-installer"):
                        nsis_plugin = nsis_plugin_descriptor.plugin_constructor()
                        nsis_plugin.create_installer(build)
                zip_file = simple_zip_bin_build()
            else:
                zip_file = simple_zip_bin_build()

            if zip_file:
                log_info("ZIP created")
            else:
                log_warning("Failed to create zip file")
            return

        elif is_deploy:
            log_info("Deploy build, find download from ci-central and deploy")
            zip_file = deploy_helper.find_download_from_ci_central(build.repo_root_path)
            orig_zip_file = zip_file
            if not zip_file:
                log_error("Failed to find downloaded zip file")
                return

            if build.platform_info.platform.is_ios:
                if iosapp := build.get_iosapp_archiver():
                    log_info("Perform signing and upload to appstore")
                    iosapp.sign_and_upload_to_appstore(build, zip_file)
                else:
                    log_warning("Deploy parameter specified for IOS project which is not configured to deploy")

            elif build.platform_info.platform.is_macos:
                if osxapp := build.get_osxapp_archiver():
                    log_info("Perform signing and upload of resulted DMG")
                    if dmg_image := osxapp.sign_dmg_and_upload(build, zip_file):
                        self._upload_to_server(dmg_image, build)
                    else:
                        log_warning("Upload build ZIP to server since OSX plugin is missing or misconfigured")
                        self._upload_to_server(zip_file, build)

            elif build.platform_info.platform.is_emscripten:
                log_info("Upload to server")
                self._upload_to_server(zip_file, build)

                deploy_plugin_descriptor = PluginsAccessor().get_plugin_descriptor("sixit-scp-deploy")
                if deploy_plugin_descriptor:
                    deploy_plugin = deploy_plugin_descriptor.plugin_constructor()
                    deploy_plugin.upload(build, zip_file)
                else:
                    log_warning(f"Skip sixit-scp-deploy creation for {build.root_project.json_file.parent} project")

            elif build.platform_info.platform.is_mkdocs:
                log_info("Upload to server")
                self._upload_to_server(zip_file, build)

                deploy_plugin_descriptor = PluginsAccessor().get_plugin_descriptor("sixit-scp-deploy")
                if deploy_plugin_descriptor:
                    deploy_plugin = deploy_plugin_descriptor.plugin_constructor()
                    deploy_plugin.upload(build, zip_file)
                else:
                    log_warning(f"Skip sixit-scp-deploy creation for {build.root_project.json_file.parent} project")

            elif build.platform_info.platform.is_windows:
                log_info("Upload to server")
                # Only for windows we want check if nsis installer was created
                unzip_file(zip_file, build.build_path.parent)
                if build.configuration.is_release:  # only for release builds
                    if build.installer_build_path.exists():
                        for exe_file in build.installer_build_path.glob("*.exe"):
                            self._upload_to_server(exe_file, build, "installer.exe")
                    remove_folder_from_zip(zip_file, "installer")
                self._upload_to_server(zip_file, build)

            else:
                log_info("Upload to server")
                self._upload_to_server(zip_file, build)

            # After all deploy lets cleanup original zip file
            if orig_zip_file.exists() and orig_zip_file.is_file():
                orig_zip_file.unlink(True)
        else:
            log_info("Skip zip and upload, unofficial build")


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
