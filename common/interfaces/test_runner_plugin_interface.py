# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar
from common.interfaces.base_plugin_config import BasePluginConfig
from common.interfaces.postbuild_plugin_interface import PostbuildPluginInterface
from common.types.enums import PluginType, StageType, BuildCmdFlags
from common.utils.log import log_error, log_info
from common.utils.system import unzip_file
from helpers import deploy_helper


class TestRunnerPluginInterface(PostbuildPluginInterface):
    """
    Abstract base class for all postbuild test runners
    Provides basic test runner logic
    This type cannot be instantiated used only as basic test executor interface
    """

    # shared across ALL TestRunnerPlugin instances / subclasses
    _artifact_already_unpacked: ClassVar[bool] = False

    def can_execute(self, build_info):
        return (
            StageType.TEST in build_info.stage
            and BuildCmdFlags.NOTEST not in build_info.cmd_flags
            and BuildCmdFlags.DEV_GENERATE not in build_info.cmd_flags
            and StageType.DEPLOY not in build_info.stage
        )

    def build_test_folder(self, build_info) -> Path:
        """
        Get build test path
        Base implementation which returns build/test folder
        """
        return build_info.build_path / "test"

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.TEST

    def zip_test_artifact(self, build_manager):
        """
        Helper method which creates test artifact archive
        """
        if not self.build_test_folder(build_manager).exists():
            log_info(f"Skip TEST Artifact creation for {self.name()} since tests bin are missing")
            return
        log_info(
            f"Prepare test artifact for {self.name()}\n"
            f"Using bin folder at {self.build_test_folder(build_manager).as_posix()} with base"
            f" at {build_manager.build_path.parent.as_posix()}, zip for upload TESTs to ci-central"
        )
        return deploy_helper.zip_and_upload_to_ci_central(
            self.build_test_folder(build_manager),
            build_manager.build_path.parent,
            build_manager.repo_root_path,
            f"test_artifact_{build_manager.root_project.build_profile.project.value.name.value}.zip",
        )

    def unzip_test_artifact(self, build_manager):
        """
        Helper method which unpacks test artifact if any exists
        """
        if StageType.TEST not in build_manager.stage:
            return
        if StageType.BUILD in build_manager.stage:
            return
        if TestRunnerPluginInterface._artifact_already_unpacked:
            log_info("Downloaded test artifact already unpacked. Check tests availability.")
            return
        if not deploy_helper.get_artifact_zip_path(build_manager.repo_root_path, "test_artifact_*.zip"):
            log_error(f"TEST artifact is missing for {self.name()}")
            return
        log_info(f"UNZIP TEST artifact, find download from ci-central and execute for {self.name()}")
        zip_file = deploy_helper.find_download_from_ci_central(build_manager.repo_root_path, "test_artifact_*.zip")
        if not zip_file:
            log_info(f"Failed to find downloaded test zip file for {self.name()}")
            return
        unzip_file(zip_file, build_manager.build_path.parent)
        log_info(f"TEST artifact for {self.name()} unzipped")
        TestRunnerPluginInterface._artifact_already_unpacked = True
        if zip_file.exists() and zip_file.is_file():
            log_info(f"TEST artifact for {self.name()} removed")
            zip_file.unlink(True)

    @dataclass
    class TestRunnerConfig(BasePluginConfig):
        """
        Derived target JSON setup for test runner pluggin
        Defines interface to get test manager which orchestrates all tests acording to configuration
        """

        pass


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
