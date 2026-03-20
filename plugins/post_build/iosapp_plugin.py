# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
import os
import subprocess

from dataclasses import dataclass, field
from typing import Dict, Any
from pathlib import Path

import common.utils.smart_json as json
from common.interfaces.plugin_interface import PluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.enums import BuildCmdFlags, PluginType, StageType
from common.types.json_property import JsonProperty
from common.types.exceptions import JsonConfigValueIssue
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_error, log_info, log_warning
from common.vars import HOST_IS_DARWIN, SIXIT_SVN_CREDENTIALS_FILE
from common.utils.system import try_unlock_keychain, unzip_file


class IOSAppArchivePlugin(PluginInterface):
    """
    Helper build plugin which provides extra configuration for iOS executables
    """

    @dataclass
    class IOSAppConfig(BasePluginConfig):
        """
        Derived target JSON setup for IOSApp projects configuration
        """

        bundle_id: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        plist_file: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        sign_id: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        dev_team: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        profile: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        icon_name: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        xcode_scheme: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        deploy_plist_file: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if not "plugin-config" in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(
                plugin_config,
                [
                    ("bundle-id", str),
                    ("plist-file", str),
                    ("sign-id", str),
                    ("dev-team", str),
                    ("profile", str),
                    ("icon-name", str),
                    ("xcode-scheme", str),
                    ("deploy-plist-file", str),
                ],
            )
            self.bundle_id.value = plugin_config.get("bundle-id")
            self.plist_file.value = plugin_config.get("plist-file")
            self.sign_id.value = plugin_config.get("sign-id")
            self.dev_team.value = plugin_config.get("dev-team")
            self.profile.value = plugin_config.get("profile")
            self.icon_name.value = plugin_config.get("icon-name")
            self.xcode_scheme.value = plugin_config.get("xcode-scheme")
            self.deploy_plist_file.value = plugin_config.get("deploy-plist-file")
            return self

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.POST_BUILD

    @staticmethod
    def name():
        return "iosapp-archive"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SIXIT IOSApp Executable Archive plugin for iOS projects build",
            IOSAppArchivePlugin,
            IOSAppArchivePlugin.IOSAppConfig,
        )

    def _get_config(self, build_info):
        """
        Gets cmake configuration to be used for cmake project generation
        """
        iosapp_config = build_info.root_project.build_profile.project.get().get_plugin_config(
            self.name(), build_info.platform_info
        )
        if not iosapp_config:
            log_warning(
                f'Configuration "iosapp-archive" for project {build_info.root_project.json_file.as_posix()} is missing'
            )
            return
        return iosapp_config

    def _get_testflight_password(self):
        """
        Reads returns password for TestFlight upload
        """
        testflight_password_path = Path("/Users/dev/ci-agent/sixit_credentials.json")
        # Check that file exists

        def get_password(path):
            if path.exists() and path.is_file():
                with open(path, encoding="utf-8") as password_file:
                    # Return the value of "testflight_pass"
                    # Default to an empty string if key is missing
                    return json.load(password_file).get("testflight_pass")

        if result := get_password(testflight_password_path):
            return result
        else:
            log_info(f"{testflight_password_path} does not exist, try to use env variable {SIXIT_SVN_CREDENTIALS_FILE}")
            if SIXIT_SVN_CREDENTIALS_FILE in os.environ:
                path = Path(os.environ[SIXIT_SVN_CREDENTIALS_FILE])
                if result := get_password(path):
                    return result
        log_error("Failed to fetch passwords for build2@sweetdreams3d.com account. Skip uploading to AppStore")

    def extra_config(self, build_info):
        """
        Gets cmake configuration to be used for cmake project generation
        """
        return self._get_config(build_info)

    def sign_and_upload_to_appstore(self, build_info, zip_file: Path):
        """
        Parforms actions (build/archive/export ipa/upload) to upload final app file to appstore
        """
        if not HOST_IS_DARWIN or not build_info.platform_info.platform.is_ios:
            return
        if StageType.DEPLOY not in build_info.stage:
            log_info("Build is not DEPLOY, skip sign/upload step")
            return
        if build_info.platform_info.is_simulator_config:
            log_info("Build is simulator, skip sign/upload step")
            return
        config = self.extra_config(build_info)
        if not config:
            return
        deploy_plist = config.get_config("deploy_plist_file")
        if not deploy_plist:
            log_error(f"Invalid configuration for iosapp-plugin, missing 'deploy_plist_file'")
        deploy_plist = build_info.root_project.json_file.parent / deploy_plist

        try_unlock_keychain()
        name = build_info.root_project.build_profile.project.get().name.get()
        xc = build_info.build_path / f"{name}.xcarchive"
        unzip_file(zip_file, build_info.build_path.parent)
        args = [
            "xcodebuild",
            "-archivePath",
            xc.absolute().as_posix(),
            "-exportPath",
            f"{build_info.build_path.as_posix()}/bin/{name}.export",
            "-exportArchive",
            "-exportOptionsPlist",
            deploy_plist.as_posix(),
        ]
        log_info(f"Exporting binaries: {args}")
        subprocess.run(check=True, args=args)

        # fetch password from env files
        build2_password = self._get_testflight_password()
        if not build2_password:
            return

        args = [
            "xcrun",
            "altool",
            "--upload-app",
            "--type",
            "ios",
            "-f",
            f"{build_info.build_path.as_posix()}/bin/{name}.export/{name}.ipa",
            "-u",
            "build2@sweetdreams3d.com",
            "-p",
            build2_password,
        ]

        log_args = args[:-1]
        log_args.append("********")
        log_info(f"Uploading to AppStore: {log_args}")
        subprocess.run(check=True, args=args)
        log_info("Application successfully deployed to AppStore")

    def generate_xcarchive(self, build_info):
        """
        Parforms actions (build/archive/export ipa/upload) to upload final app file to appstore
        """
        if not HOST_IS_DARWIN or not build_info.platform_info.platform.is_ios:
            return
        if BuildCmdFlags.UNOFFICIAL in build_info.cmd_flags:
            log_info("Build is not official, skip xcarchive creation")
            return
        if build_info.platform_info.is_simulator_config:
            log_info("Build is simulator, skip xcarchive creation")
            return
        name = build_info.root_project.build_profile.project.get().name.get()
        xc = build_info.build_path / f"{name}.xcarchive"
        args = [
            "xcodebuild",
            "-project",
            f"{build_info.build_path.as_posix()}/{name}.xcodeproj",
            "-scheme",
            name,
            "-destination",
            "generic/platform=iOS",
            "-archivePath",
            xc.absolute().as_posix(),
            "archive",
        ]
        log_info("Execute XCODE Command (xcarchive creation): " + " ".join(args))
        params = {}
        try:
            subprocess.run(check=True, args=args, **params)
        except subprocess.CalledProcessError as e:
            log_error(f"XCodebuild archive failed due to error: {e}")
            return None
        return xc.absolute()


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
