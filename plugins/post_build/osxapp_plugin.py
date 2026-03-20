# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
import shutil
import subprocess
import plistlib
import datetime

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
from pathlib import Path

from common.interfaces.plugin_interface import PluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.enums import BuildCmdFlags, PluginType, StageType
from common.types.json_property import JsonProperty
from common.types.exceptions import JsonConfigValueIssue
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_error, log_info, log_warning, log_time_info
from common.vars import HOST_IS_DARWIN
from common.utils.system import get_macos_notarytool_password, try_unlock_keychain, unzip_file
from common.interfaces.config_type_interface import ConfigTypeInterface
from helpers.deploy_helper import zip_file_or_folder
from common.types.build_manager import BuildManager


class OSXAppArchivePlugin(PluginInterface):
    """
    Helper build plugin which provides extra configuration for iOS executables
    """

    @dataclass
    class EntitlementFile(ConfigTypeInterface):
        """
        Provides settings for resource entitlements files
        """

        plist_file: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        resource_name: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            self.validate_cfg_elements(config_dict, [("plist-file", str), ("resource-name", str)])
            self.plist_file.value = config_dict.get("plist-file", None)
            self.resource_name.value = config_dict.get("resource-name", None)
            return self

    @dataclass
    class OSXAppConfig(BasePluginConfig):
        """
        Derived target JSON setup for OSXApp projects configuration
        """

        bundle_name: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        plist_file: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        sign_id: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        notary_apple_id: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        notary_team_id: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        entitlement_files: JsonProperty[List["OSXAppArchivePlugin.EntitlementFile"]] = field(
            default_factory=lambda: JsonProperty[List[OSXAppArchivePlugin.EntitlementFile]]()
        )

        def from_dict(self, config_dict: Dict[str, Any]):
            if not "plugin-config" in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(
                plugin_config,
                [
                    ("bundle-name", str),
                    ("plist-file", str),
                    ("sign-id", str),
                    ("notary-apple-id", str),
                    ("notary-team-id", str),
                    ("entitlement-files", list),
                ],
            )
            self.bundle_name.value = plugin_config.get("bundle-name")
            self.plist_file.value = plugin_config.get("plist-file")
            self.sign_id.value = plugin_config.get("sign-id")
            self.notary_team_id.value = plugin_config.get("notary-team-id")
            self.notary_apple_id.value = plugin_config.get("notary-apple-id")
            if "entitlement-files" in plugin_config:
                self.entitlement_files.value = [
                    OSXAppArchivePlugin.EntitlementFile().from_dict(item) for item in plugin_config["entitlement-files"]
                ]
            return self

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.POST_BUILD

    @staticmethod
    def name():
        return "osxapp-archive"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SIXIT OSXApp Executable Archive plugin for OSX DMG projects build",
            OSXAppArchivePlugin,
            OSXAppArchivePlugin.OSXAppConfig,
        )

    def extra_config(self, build_info, name):
        """
        Gets cmake configuration to be used for cmake project generation
        """
        return self._get_config(build_info, name)

    def _get_config(self, build_info, cfg_name: str):
        """
        Gets cmake configuration to be used for cmake project generation
        """
        osxapp_config = build_info.root_project.build_profile.project.get().get_plugin_config(
            self.name(), build_info.platform_info
        )
        if not osxapp_config:
            log_warning(
                f'Configuration "osxapp-archive" for project {build_info.root_project.json_file.as_posix()} is missing'
            )
            return
        cfg_value = osxapp_config.get_config(cfg_name)
        if not cfg_value:
            log_error(f"Invalid configuration for osxapp-archive, missing '{cfg_name}'")
        return cfg_value

    def _update_bundle_version(self, build_info, info_plist):
        """
        Updated info.plist file with unique bundle id
        """
        timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
        info_plist = build_info.build_path / info_plist
        with open(info_plist.as_posix(), "rb") as plist_file:
            plist_data = plistlib.load(plist_file)
        plist_data["CFBundleVersion"] = timestamp
        with open(info_plist.as_posix(), "wb") as plist_file:
            plistlib.dump(plist_data, plist_file)

    def prepeare_dmg(self, build_info):
        """
        Creates and deploys DMG zip file, to be used during post build action
        """
        if not HOST_IS_DARWIN or not build_info.platform_info.platform.is_macos:
            return
        if StageType.DEPLOY in build_info.stage:
            log_info("Build is DEPLOY, skip zip/upload step")
            return
        bundle_name = self._get_config(build_info, "bundle_name")
        if not bundle_name:
            return
        # name = build_info.root_project.build_profile.project.get().name.get()
        # shutil.copy(build_info.bin_build_path / name, build_info.bin_build_path / bundle_name / "Contents/MacOS/")
        if BuildCmdFlags.UNOFFICIAL not in build_info.cmd_flags:
            info_plist = self._get_config(build_info, "plist_file")
            if not info_plist:
                return
            plist_path = build_info.bin_build_path / bundle_name / "Contents/Info.plist"
            shutil.copy(build_info.root_project.json_file.parent / info_plist, plist_path)
            self._update_bundle_version(build_info, plist_path)
        return (build_info.bin_build_path / bundle_name).absolute()

    def _sign_mac_app(
        self, signature_id: str, appPath: Path, entitlementsPath: Optional[Path] = None, preserve_metadata: str = ""
    ):
        """
        Sign mac application
        """
        log_info("Signing .app bundle")
        try_unlock_keychain()
        args = ["codesign"]
        if preserve_metadata:
            args += ["--preserve-metadata=" + preserve_metadata]
        args += ["--force", "--options", "runtime", "--timestamp", "--sign", signature_id, str(appPath)]
        if entitlementsPath:
            args.append("--entitlements")
            args.append(str(entitlementsPath))
        log_info(f'Signing: {" ".join(args)}')
        subprocess.run(check=True, args=args)

    def _dmg_and_upload(
        self,
        signature_id: str,
        name: str,
        dmg_file_path: Path,
        appPath: Path,
        notary_apple_id: str,
        notary_team_id: str,
    ):
        """
        Prepare DMG and upload
        """
        log_info(f"Creating .dmg for {name}")
        subprocess.run(
            check=True,
            args=[
                "hdiutil",
                "create",
                "-volname",
                name,
                "-srcfolder",
                str(appPath),
                "-ov",
                "-format",
                "UDZO",
                str(dmg_file_path),
            ],
        )

        with log_time_info("Notarizing .dmg bundle"):
            log_info("Signing .dmg", True)
            try_unlock_keychain()
            subprocess.run(check=True, args=["codesign", "--timestamp", "--sign", signature_id, str(dmg_file_path)])
            log_info("Uploading .dmg for notarization", True)
            password = get_macos_notarytool_password()
            if not password:
                return
            # here is using app-specific password, but it needs to be moved like in iOS 'build2_password'
            subprocess.run(
                check=True,
                args=[
                    "xcrun",
                    "notarytool",
                    "submit",
                    str(dmg_file_path),
                    "--apple-id",
                    notary_apple_id,
                    "--password",
                    password,
                    "--team-id",
                    notary_team_id,
                    "--wait",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
            )

            log_info("Stapling .dmg", True)
            subprocess.run(
                check=True,
                args=["xcrun", "stapler", "staple", str(dmg_file_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
            )

        return dmg_file_path

    def _asan_adjustments(self, build_info: BuildManager, app_bundle_path: Path):
        config_paths = ["ccflags", "cflags", "cxxflags"]
        if build_info.configuration.is_debug:
            config_paths.append("variants/debug/ccflags")
        else:
            config_paths.append("variants/release/ccflags")

        def check_copy(asan_flag, dylib_name):
            has_asan = False
            for conf in config_paths:
                flags = build_info.root_project.build_profile.project.get().get_config(
                    "cpp-tight-ship", conf, build_info.platform_info
                )
                if flags and asan_flag in flags:
                    has_asan = True
                    break
            if not has_asan:
                return

            dylibs = tuple(Path("/Library/Developer/CommandLineTools").rglob(dylib_name))
            dylib = dylibs[-1]
            log_info(f"Copying {dylib} to {app_bundle_path / 'Contents/Frameworks' / dylib_name}")
            (app_bundle_path / "Contents/Frameworks").mkdir(exist_ok=True)
            shutil.copy(str(dylib), str(app_bundle_path / "Contents/Frameworks" / dylib_name))
            self._sign_mac_app(
                self._get_config(build_info, "sign_id"), app_bundle_path / "Contents/Frameworks" / dylib_name
            )
            executable_path = (
                app_bundle_path / "Contents/MacOS" / build_info.root_project.build_profile.project.get().name.get()
            )
            log_info(f"Adjusting @rpath for {executable_path}")
            subprocess.run(
                check=True,
                args=[
                    "install_name_tool",
                    "-change",
                    f"@rpath/{dylib_name}",
                    f"@executable_path/../Frameworks/{dylib_name}",
                    str(executable_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
            )

        check_copy("-fsanitize=signed-integer-overflow", "libclang_rt.ubsan_osx_dynamic.dylib")
        check_copy("-fsanitize=address", "libclang_rt.asan_osx_dynamic.dylib")

    def sign_dmg_and_upload(self, build_info, zip_file: Path):
        """
        Parforms actions (sign/upload) to upload final app
        """
        if not HOST_IS_DARWIN or not build_info.platform_info.platform.is_macos:
            return
        if StageType.DEPLOY not in build_info.stage:
            log_info("Build is not DEPLOY, skip sign/upload step")
            return
        if build_info.platform_info.is_simulator_config:
            log_info("Build is simulator, skip sign/upload step")
            return
        sign_id = self._get_config(build_info, "sign_id")
        if not sign_id:
            return
        bundle_name = self._get_config(build_info, "bundle_name")
        if not bundle_name:
            return
        apple_id = self._get_config(build_info, "notary_apple_id")
        if not apple_id:
            return
        team_id = self._get_config(build_info, "notary_team_id")
        if not team_id:
            return
        unzip_file(zip_file, build_info.build_path.parent)
        name = build_info.root_project.build_profile.project.get().name.get()
        app_bundle_path = build_info.bin_build_path / bundle_name
        self._asan_adjustments(build_info, app_bundle_path)

        if entitlements := self._get_config(build_info, "entitlement_files"):
            for ent in entitlements:
                plist = (
                    app_bundle_path / build_info.root_project.json_file.parent / ent.plist_file.get()
                    if ent.plist_file.has_value()
                    else None
                )
                self._sign_mac_app(sign_id, app_bundle_path / ent.resource_name.get(), plist)
        self._sign_mac_app(sign_id, app_bundle_path, preserve_metadata="entitlements")
        dmgImage_name = "{}_{}_{}_{}.dmg".format(
            name,
            build_info.platform_info.platform.value,
            build_info.platform_info.architecture.value,
            build_info.configuration.value,
        )
        dmg_file_path = build_info.build_path / dmgImage_name
        resulted_dmg = self._dmg_and_upload(sign_id, name, dmg_file_path, app_bundle_path, apple_id, team_id)
        if resulted_dmg and resulted_dmg.exists():
            dmg_zip = resulted_dmg.with_suffix(resulted_dmg.suffix + ".zip")
            zip_file_or_folder(resulted_dmg, resulted_dmg.parent, dmg_zip)
            return dmg_zip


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
