# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from dataclasses import dataclass, field
import sys
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from common.types.config_types import SargeProject
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.enums import SourceControlType, StageType
from common.utils.log import log_error, log_info
from common.interfaces.test_runner_plugin_interface import TestRunnerPluginInterface
from common.vars import HOST_IS_DARWIN, HOST_IS_LINUX
from common.types.exceptions import EnvironmentRuntimeError
from common.utils.system import find_files_with_extension, get_qa_repo_user_password
from helpers.plugins_accessor import PluginsAccessor


class RpgEditorTestPlugin(TestRunnerPluginInterface):
    """
    Provides basic SIXIT Functional Test Run logic for SARGE projects
    """

    @dataclass
    class RpgEditorTestConfig(TestRunnerPluginInterface.TestRunnerConfig):
        """
        Derived target JSON setup for OSXApp projects configuration
        """

        test_repo: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        test_repo_rev: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                return self
            plugin_config = config_dict["plugin-config"]
            self.validate_cfg_elements(plugin_config, [("test-repo", str), ("test-repo-rev", str)])
            self.test_repo.value = plugin_config.get("test-repo")
            self.test_repo_rev.value = plugin_config.get("test-repo-rev")
            return self

    @staticmethod
    def name():
        return "rpgeditor-test"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SARGE RPGEDITOR Functional Test Processing plugin for collecting, configuring and running "
            "functional tests",
            RpgEditorTestPlugin,
            RpgEditorTestPlugin.RpgEditorTestConfig,
        )

    def _check_xvfb_run_exists(self):
        """Returns True if 'xvfb-run' is available in PATH, False otherwise."""
        import shutil

        try:
            return shutil.which("xvfb-run") is not None
        except Exception:
            return False

    def _has_osx_gui_session(self) -> bool:
        """
        Helper to check that we have real UI session in OSX
        """
        try:
            subprocess.check_call(
                ["launchctl", "print", f"gui/{os.getuid()}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return True
        except Exception:
            return False

    def _process_project(self, project: SargeProject, build):
        """
        Checks if project has functional test setup and runs its tests
        """
        config = project.build_profile.project.get().get_plugin_config(self.name(), build.platform_info, False)
        if not config:
            return
        if HOST_IS_DARWIN:
            if not build.platform_info.is_native:
                log_info("Skip rpgeditor tests for non-native architecture. Should be run separetely")
                return
            if not self._has_osx_gui_session():
                raise EnvironmentRuntimeError("UI session is not available and cannot run rpg-editor test")
        if test_repo := config.get_config("test-repo"):
            test_repo_rev = config.get_config("test-repo-rev")
            external_test_repo = build.build_path / "external_repo_tests/"
            external_test_repo.mkdir(exist_ok=True, parents=True)
            if sc_plugin := PluginsAccessor().get_plugin_descriptor(SourceControlType.SVN.value).plugin_constructor():
                if user_password := get_qa_repo_user_password():
                    sc_plugin.checkout_external_repo(
                        test_repo, external_test_repo, user_password[0], user_password[1], test_repo_rev
                    )
                else:
                    sc_plugin.checkout_external_repo(test_repo, external_test_repo, revision=test_repo_rev)
                self._run_tests_for_dir(build, external_test_repo)
            else:
                log_error(f"Failed to create SourceControl plugin to checkout {test_repo}")
        if (project.json_file.parent / "test").exists():
            self._run_tests_for_dir(build, (project.json_file.parent / "test"))

    def _run_tests_for_dir(self, build, test_folder: Path):
        """
        Checks if project has functional test setup and runs its tests
        """
        rpg_binary = (build.bin_build_path / "rpgeditor").absolute().as_posix()
        cwd = build.bin_build_path.absolute()
        if build.platform_info.platform.is_macos:
            if archiver := build.get_osxapp_archiver():
                if bundle_id := archiver.extra_config(build, "bundle_name"):
                    cwd = build.bin_build_path / bundle_id / Path("Contents/MacOS/")
                    rpg_binary = cwd.as_posix() + "/rpgeditor"
        before = {p.name for p in cwd.iterdir() if p.is_file() or p.is_symlink()}
        log_info(f"Used CWD {cwd.as_posix()}, test folder {test_folder.as_posix()}")
        failed_tests = []
        test_cases = find_files_with_extension(test_folder.as_posix(), "zip")
        if not test_cases:
            log_info(f"Didnt found tests in {cwd.as_posix()}")
            return
        for test in test_cases:
            if test.as_posix().endswith("fail.zip"):
                log_info(f"Skip test case {test.as_posix()}")
                continue
            log_info(f"==========================\nTEST: {test.name}")
            test_command = [rpg_binary]
            if build.platform_info.platform.is_linux and self._check_xvfb_run_exists():
                test_command = ["xvfb-run", "--auto-servernum"] + test_command
            test_command.extend(["--replay-run-and-quit", f"{test}"])
            py_file = Path(test.as_posix().replace(".zip", ".py"))
            log_info(
                f'Executing test "{test.name}"'
                f'{" with post validation" if py_file.exists() else " without post validation"}'
            )
            result = False
            try:
                result = self._run_command(cwd, test_command, build)
                if py_file.exists() and result:
                    log_info("Execute validation step")
                    result = result and self._run_command(cwd, [f"{sys.executable}", f"{py_file.as_posix()}"], build)
                else:
                    log_info("Skip validation stage")
            except subprocess.TimeoutExpired as e:
                log_error(f"Timeout issue: {e}")
                result = False
            except Exception as e:
                log_error(f"Test command failed: {e}")
                result = False
            if not result:
                log_error(f'"FAIL" - {test.name}')
                failed_tests.append(f"Case: {test.name}, failed command: {test_command}")
        for p in cwd.iterdir():
            if p.name not in before and (p.is_file() or p.is_symlink()):
                p.unlink(missing_ok=True)
        if len(failed_tests) > 0:
            result_str = f"{len(failed_tests)} FAILED"
        else:
            failed_tests = ["NONE"]
            result_str = "ALL PASS"
        log_info(
            f"=================================\nExecuted {len(test_cases)} tests: {result_str}\nFailed cases:\n\t"
            + "\n\t".join(failed_tests)
        )

    @staticmethod
    def _run_command(cwd: Path, cmd: List[str], build):
        """
        Runs a command with the given working directory.
        """
        env = os.environ.copy()
        env["PATH"] = str(cwd) + os.pathsep + env["PATH"]
        env["QT_QPA_FONTDIR"] = ""
        if HOST_IS_DARWIN:
            env["DYLD_LIBRARY_PATH"] = f"{str(build.lib_build_path)}:{env.get('DYLD_LIBRARY_PATH', '')}"
        elif HOST_IS_LINUX:
            env["LD_LIBRARY_PATH"] = f"{str(build.lib_build_path)}:{env.get('LD_LIBRARY_PATH', '')}"
            if "DISPLAY" not in env:
                # setting DISPLAY env var by analising display file name from /tmp/.X11-unix
                display_file = next(Path("/tmp/.X11-unix").glob("X*"), None)
                if display_file:
                    env["DISPLAY"] = f":{display_file.name[1:]}"

        log_info(f"Command:  {' '.join(cmd)}")
        result = subprocess.run(
            args=cmd,
            cwd=cwd.absolute().as_posix(),
            env=env,
            timeout=300,
            check=False,
            text=True,  # string output, not bytes
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,  # merge into one stream
        )
        output = result.stdout or ""
        sys.stdout.write(output)
        sys.stdout.flush()
        # detect UI-related failure (even if returncode != 0)
        if HOST_IS_DARWIN and any(
            pat in output
            for pat in (
                "PasteBoard: Error creating pasteboard",
                "no screens available",
                "Cannot create window",
            )
        ):
            raise EnvironmentRuntimeError(
                "Detected missing GUI session while running UI test "
                "(WindowServer/Pasteboard unavailable). "
                "Run under a logged-in Aqua session or set QT_QPA_PLATFORM=offscreen."
            )
        # if returncode != 0 but no UI error → normal failure
        if result.returncode != 0:
            log_error(f"Error (non-zero return code {result.returncode}) during running: {cmd}")
            return False
        return True

    def build_test_folder(self, build_info) -> Path:
        """
        Get build test path

        For rpgeditor we need to copy rgpeditor binaries for test
        """
        return build_info.bin_build_path

    def execute(self, build_info):
        """
        Performs test run process.
        """
        if StageType.BUILD not in build_info.stage:
            self.unzip_test_artifact(build_info)

        log_info("Executing command test cases for all projects")
        # ONLY main project is processed
        self._process_project(build_info.root_project, build_info)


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
