# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from dataclasses import dataclass, field
import shutil
import subprocess
import os
import traceback
import re

from pathlib import Path
from typing import Any, Dict, List, Optional, Callable

import common.utils.smart_json as json
from common.interfaces.source_control_plugin_interface import SourceControlPluginInterface
from common.types.exceptions import JsonConfigValueIssue, SvnPluginCommandIssue
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_error, log_info, log_warning, log_trace, log_debug
from common.types.enums import SourceControlType
from common.types.string_config_type import ConfigurationType
from common.utils.system import PlatformInfo, get_project_repo_root, get_sarge_project_file
from common.interfaces.base_plugin_config import BasePluginConfig
from common.vars import SIXIT_SVN_CREDENTIALS_FILE

from helpers.retry_helper import RetryHelper, POTENTIAL_NETWORK_FAILURE
from helpers.sarge_json_parser import SargeJsonParser
from common.types.json_property import JsonProperty


class SvnPlugin(SourceControlPluginInterface):
    """
    SVN source control plugin implementation.

    Provides methods for interacting with an SVN repository, such as updating,
    cleaning, and retrieving repository information.
    """

    @dataclass
    class SVNPluginConfig(BasePluginConfig):
        """
        Derived target JSON setup for SVN plugin

        Attributes:
            checkout_paths (JsonProperty[List[str]]):
        """

        checkout_paths: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
        debug_subdir: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        release_subdir: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        include_host_platform: JsonProperty[bool] = field(default_factory=lambda: JsonProperty[bool]())
        with_asan_subdir: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if not "plugin-config" in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = config_dict["plugin-config"]
            self.validate_cfg_elements(
                plugin_config,
                [
                    ("checkout-paths", list),
                    ("debug-subdir", str),
                    ("release-subdir", str),
                    ("include-host-platform", bool),
                    ("with_asan-subdir", str),
                ],
            )
            self.checkout_paths.value = plugin_config.get("checkout-paths")
            self.debug_subdir.value = plugin_config.get("debug-subdir")
            self.release_subdir.value = plugin_config.get("release-subdir")
            self.include_host_platform.value = plugin_config.get("include-host-platform")
            self.with_asan_subdir.value = plugin_config.get("with_asan-subdir")
            return self

    class _SvnCleanupCallable:
        """
        Callable class for running SVN cleanup commands on a specified path.
        """

        def __init__(self, trunk_path: Path):
            self._trunk = trunk_path

        def __call__(self) -> None:
            """
            Executes the SVN cleanup command on the trunk path.
            """
            SvnPlugin._run_local_command(["svn", "cleanup", self._trunk.absolute().as_posix()])

    def __init__(self):
        """
        Initializes the SVN plugin, verifying the environment and retrieving SVN credentials.

        Raises:
            SvnPluginCommandIssue: If the SVN environment check fails.
        """
        super().__init__()
        if not self.check_environment():
            raise SvnPluginCommandIssue(f"Failed to instantiate due to environment check failure.")
        self._user_pass = self._get_svn_user_pass() or []

    def _get_svn_user_pass(self) -> Optional[List[str]]:
        """
        Retrieves SVN username and password from the environment file.

        Returns:
            Optional[List[str]]: A list containing username and password, or None if retrieval fails.
        """
        try:
            if SIXIT_SVN_CREDENTIALS_FILE in os.environ:
                path = Path(os.environ[SIXIT_SVN_CREDENTIALS_FILE])
                if path.exists():
                    with open(path) as f:
                        data = json.load(f)
                        res = ["--username", data["svn_user"], "--password", data["svn_pass"]]
                        log_debug(
                            "Found SVN username and password from SIXIT_SVN_CREDENTIALS_FILE.",
                            component_name=self.__class__.__name__,
                        )
                        return res
        except Exception:
            log_warning(
                f"Failed to get SVN credentials:\n{traceback.format_exc()}", component_name=self.__class__.__name__
            )
            log_warning("Proceeding without SVN username and password.", component_name=self.__class__.__name__)
        return None

    @classmethod
    def _run_local_command(cls, args: List[str], timeout=60) -> str:
        """
        Runs a local SVN command with the given arguments.

        Args:
            args (List[str]): The command and its arguments.

        Returns:
            str: The command's output.

        Raises:
            subprocess.CalledProcessError: If the command execution fails.
        """
        log_debug(f"Executing SVN command: '{cls._replace_password(args)}'", component_name=cls.__name__)
        try:
            completed_process = subprocess.run(args, check=True, timeout=timeout, capture_output=True)
            output = completed_process.stdout.decode("utf-8").strip()
            log_trace(f"SVN command output:\n{output}")
            return output
        except subprocess.CalledProcessError as error:
            stderr = error.stderr.decode("utf-8", errors="ignore")
            # Check for non-retryable SVN errors (e.g., missing branch)
            if re.search(r"(E160013|E200009)", stderr, re.IGNORECASE):
                raise SvnPluginCommandIssue(
                    f"{cls.__name__}: SVN command failed because the branch or path does not exist:\n{stderr}"
                )
            raise  # Re-raise original CalledProcessError

    def _is_svn_infinity_depth(self, path: Path) -> bool:
        """
        Checks if the SVN working copy at the given path is set to infinite depth.

        Args:
            path (Path): The path to check.

        Returns:
            bool: True if the depth is 'infinity', otherwise False.
        """
        output = self._run_local_command(["svn", "info", "--show-item", "depth", path.absolute().as_posix()])
        return output == "infinity"

    def _get_svn_last_changed_revision(self, repo_path: Path, item: str) -> int:
        """
        Retrieves the last changed revision number for a specific item in the repository.

        Args:
            repo_path (Path): The path to the repository.
            item (str): The specific item to check.

        Returns:
            int: The last changed revision number.
        """
        output = self._run_local_command(
            ["svn", "info", "--show-item", "last-changed-revision", (repo_path / item).absolute().as_posix()]
        )
        return int(output)

    def _update(self, path: Path, depth: str):
        """
        Performs a update on the specified path and depth in the SVN repository.

        Args:
            path (Path): The path to update.
            depth (str): Specified depth parameter to used for update command
        """
        parent = path.parent
        if not parent.exists():
            self._update(parent, "immediates")
        root_path = self.get_repo_root(parent)
        cmd = [
            "svn",
            "update",
            *self._user_pass,
            "--revision",
            self.get_current_revision(root_path),
            "--set-depth",
            depth,
            str(path),
        ]
        output = self._retry_svn_command(cmd, cleanup_callable=self._SvnCleanupCallable(root_path))
        log_trace(f"SVN command output:\n{output}")

    def _update_infinity(self, platform_info: PlatformInfo, config: ConfigurationType, path: Path):
        """
        Performs an update to infinite depth on the specified path in the SVN repository.

        Args:
            path (Path): The path to update.
        """
        # As first stage update shallow and check in sarge.json exists there
        include_host_platform = False
        orig_path = path
        if not path.exists() or not get_sarge_project_file(path).exists():
            self._update(path, "immediates")
        path_list = []
        if sarge_project := self._get_sarge_json_project(path):
            # if sarge.json has SVN plugin checkout settings use them
            path = sarge_project.json_file.parent
            if co_path_list := sarge_project.build_profile.project.get().get_config(
                self.name(), "checkout_paths", platform_info
            ):
                if len(co_path_list) == 0:
                    path_list.append(path)
                for co_path in co_path_list:
                    new_path = path / co_path
                    if len(co_path_list) == 1:
                        if subdir_path := sarge_project.build_profile.project.get().get_config(
                            self.name(), self._get_sub_dir(config, platform_info), platform_info
                        ):
                            new_path = new_path / subdir_path
                    path_list.append(new_path)
            else:
                path_list.append(path)
            include_host_platform = sarge_project.build_profile.project.get().get_config(
                self.name(), "include_host_platform", platform_info
            )
        else:
            log_info(f'Path {path} has missing "sarge.json" file (but was updated)')
        # load full directories
        for path in path_list:
            if path.exists() and self._is_svn_infinity_depth(path):
                log_info(
                    f"[update-infinity] {path.as_posix()} is already available. Skip checkout.",
                    component_name=self.__class__.__name__,
                )
                continue
            log_info(
                f"Updated path value from cfg for checkout: {path.as_posix()}", component_name=self.__class__.__name__
            )
            self._update(path, "infinity")
        # If extra platform must be downloaded according to config
        if include_host_platform:
            self._update_folder(PlatformInfo(), config, orig_path)

    def _update_folder(self, platform_info: PlatformInfo, config: ConfigurationType, path: Path):
        """
        Updates the folder at the specified path in the SVN repository.

        Args:
            path (Path): The folder path to update.
        """
        if path.exists() and self._is_svn_infinity_depth(path):
            log_info(
                f"{path.as_posix()} is already available and has 'infinity' depth",
                component_name=self.__class__.__name__,
            )
        else:
            self._update_infinity(platform_info, config, path)

    def _get_sarge_json_project(self, path: Path):
        """
        Try to get sarge json project
        """
        sarge_file = get_sarge_project_file(path)
        if sarge_file.exists() and sarge_file.is_file():
            log_debug(
                f"Load {sarge_file.as_posix()} for smartco to get svn settings if any",
                component_name=self.__class__.__name__,
            )
            return SargeJsonParser.safe_parse_sarge_json(sarge_file)
        return None

    def _revert_repo(self, path: Path):
        """
        Reverts the repository at the specified path to its last committed state.

        Args:
            path (Path): The repository path to revert.
        """
        if not path.exists():
            log_error(
                f"Repository '{path.as_posix()}' doesn't exist, cannot perform 'svn revert' command.",
                component_name=self.__class__.__name__,
            )
        else:
            self._run_local_command(["svn", "revert", "-R", path.absolute().as_posix(), *self._user_pass])

    def _cleanup_repo(self, path: Path):
        """
        Cleans up the repository at the specified path, removing unversioned and ignored files.

        Args:
            path (Path): The repository path to clean up.
        """
        if not path.exists():
            log_error(
                f"Repository '{path.as_posix()}' doesn't exist, cannot perform 'svn cleanup' command.",
                component_name=self.__class__.__name__,
            )
        else:
            self._run_local_command(
                [
                    "svn",
                    "cleanup",
                    "--remove-unversioned",
                    "--remove-ignored",
                    path.absolute().as_posix(),
                    *self._user_pass,
                ]
            )

    @classmethod
    def _replace_password(cls, args: List[str]) -> str:
        """
        Replaces the password in the command arguments with asterisks for logging.

        Args:
            args (List[str]): The command and its arguments.

        Returns:
            str: The command string with the password replaced.
        """
        log_cmd = " ".join(args)
        if "--password" in args:
            log_cmd = log_cmd.replace(args[args.index("--password") + 1], "********")
        return log_cmd

    def _retry_svn_command(
        self,
        args: List[str],
        flags=POTENTIAL_NETWORK_FAILURE,
        state_reverter: Optional[Callable[[], None]] = None,
        timeout_minutes=15,
        cleanup_callable: Optional[Callable[[], None]] = None,
    ):
        """
        Retries an SVN command with a specified strategy, handling potential network failures.

        Args:
            args (List[str]): The command and its arguments.
            flags (int): Flags indicating potential network failures.
            state_reverter (Optional[Callable[[], None]]): Callable to revert the state in case of failure.
            timeout_minutes (int): Maximum timeout in minutes for the command.
            capture_output (bool): If True, capture the command's output.
            cleanup_callable (Optional[Callable[[], None]]): Callable to clean up before retrying.

        Returns:
            Optional[str]: The command output if `capture_output` is True, otherwise None.

        Raises:
            SvnPluginCommandIssue: If the command fails due to a timeout or other error.
        """
        log_cmd = self._replace_password(args)
        attempt = 0
        helper = RetryHelper(flags, state_reverter, cleanup_callable)
        while True:
            try:
                log_info(f"Executing SVN command: '{log_cmd}'", component_name=self.__class__.__name__)
                attempt += 1
                completed_process = subprocess.run(args, check=True, timeout=timeout_minutes * 60, capture_output=True)
                return completed_process.stdout.decode("utf-8").strip()
            except subprocess.TimeoutExpired:
                raise SvnPluginCommandIssue(
                    f"{self.__class__.__name__}: SVN command timed out after {timeout_minutes} minutes - will not retry"
                )
            except subprocess.CalledProcessError as error:
                stderr = error.stderr.decode("utf-8", errors="ignore")
                log_warning(
                    f"SVN command failed on attempt {attempt}, with error '{stderr}'",
                    component_name=self.__class__.__name__,
                )
                # Check for non-retryable SVN errors (e.g., missing branch)
                if re.search(r"(E160013|E200009)", stderr, re.IGNORECASE):
                    raise SvnPluginCommandIssue(
                        f"{self.__class__.__name__}: SVN command failed because the branch or path does not exist:\n{stderr}"
                    )

                if helper.get_next_command() != 0:  # currently always 0
                    raise SvnPluginCommandIssue(f"SVN command failed after {attempt} attempts: '{log_cmd}'")

    # SourceControlPluginInterface implementation

    @staticmethod
    def name() -> str:
        """
        Returns the name of the plugin.

        Returns:
            str: The plugin name.
        """
        return "svn"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides a description of the plugin's capabilities.

        Returns:
            PluginDescriptionInfo: An object containing plugin information.
        """
        return PluginDescriptionInfo(
            "SVN Source control plugin provides API to work with SVN source control.",
            SvnPlugin,
            SvnPlugin.SVNPluginConfig,
        )

    def check_environment(self) -> bool:
        """
        Checks if the SVN environment is correctly set up.

        Returns:
            bool: True if the environment is set up correctly, otherwise False.
        """
        if shutil.which("svn") is None:
            log_error("SVN client executable is missing in the system.", component_name=self.__class__.__name__)
            return False
        output = self._run_local_command(["svn", "--version"])
        if "svn, version" in output:
            return True
        log_error(
            "Unexpected output from 'svn --version' command, possible SVN client misconfiguration.",
            component_name=self.__class__.__name__,
        )
        return False

    def checkout_external_repo(
        self,
        repo_url: str,
        path: Path,
        user: Optional[str] = None,
        password: Optional[str] = None,
        revision: Optional[str] = None,
    ):
        """
        Checks out external repository to the specifiec local folder
        """
        cmd = ["svn", "co", repo_url, path.absolute().as_posix()]
        if revision and len(revision):
            cmd.extend(["-r", revision])
        if user and len(user):
            cmd.extend(["--username", user])
        if password and len(password):
            cmd.extend(["--password", password])
        log_info(f"Checkout command for external repo: {self._replace_password(cmd)}")
        self._run_local_command(cmd, timeout=300)

    def checkout_project(
        self, platform_info: PlatformInfo, config: ConfigurationType, local_repo: Path, dependencies: List[Path]
    ):
        """
        Checks out the project from the repository based on the provided build profile.
        """
        from helpers.sarge_json_parser import SargeJsonParser

        def recursive_deps_checkout(local_repo: Path, new_deps: List[Path], processed_deps: List[Path]):
            for dependency in new_deps:
                if dependency in processed_deps:
                    log_debug(f"Skip checkout of '{dependency.as_posix()}' since its available already")
                    continue
                path = local_repo / dependency
                log_info(f"Checkout of '{path.as_posix()}'...")
                self._update_folder(platform_info, config, path)
                processed_deps.append(dependency)

                # mb: we shouldn't make recursive checkout, as the clean checkout is our safety-net around
                # missing dependencies for ci-central rebuild logic.
                # When a project has a missing dependency in the main sarge.json, it MUST FAIL to build on a clean checkout

                if get_sarge_project_file(path).exists():
                    log_debug(f"Found 'sarge.json' in {path.as_posix()} folder")
                    # nested_deps = SargeJsonParser.parse_dependencies(path / "sarge.json")
                    # if not nested_deps:
                    #     log_debug(f"No dependencies found in {(local_repo / dependency).as_posix()}", component_name=self.__class__.__name__)
                    #     continue
                    # recursive_deps_checkout(local_repo, nested_deps, processed_deps)
                else:
                    log_debug(f"Didn't find 'sarge.json' in {path.as_posix()} folder")

        recursive_deps = []
        recursive_deps_checkout(local_repo, dependencies, recursive_deps)

        # if len(dependencies) > 1:
        #    # this 'checkout_project' is called 2 times, but only run this the last time,
        #    # when all dependencies are checked out
        #    for each in recursive_deps:
        #        if each not in dependencies:
        #            # log_info(f"EARTH-TO-SARGE:INFO: Missing dependency '{each.as_posix()}'")
        #            log_error(f"Missing dependency '{each.as_posix()}'")

    def reset_repo_state(self, local_repo: Path):
        """
        Resets the state of the repository, reverting all changes and removing unversioned files.

        Args:
            local_repo (Path): The local repository path to reset.
        """
        self._cleanup_repo(local_repo)
        self._revert_repo(local_repo)

    def get_repo_root(self, any_repo_item: Path) -> Path:
        """
        Retrieves the root path of the repository for the given item.

        Args:
            any_repo_item (Path): Any item within the repository.

        Returns:
            Path: The root path of the repository.
        """
        return get_project_repo_root(any_repo_item, SourceControlType.SVN.value)
        # output = self._run_local_command(['svn', 'info', '--show-item', 'wc-root', any_repo_item.absolute().as_posix(), *self._user_pass])
        # return Path(output)

    def get_current_revision(self, repo_path: [Path, str]) -> str:
        """
        Retrieves the current revision of the repository or item.

        Args:
            repo_path (Path or str): The path or URL to the repository or item.

        Returns:
            str: The current revision number as a string.
        """
        p = repo_path.absolute().as_posix() if isinstance(repo_path, Path) else repo_path
        output = self._run_local_command(["svn", "info", "--show-item", "revision", p, *self._user_pass])
        return output

    def get_last_changed_revision(self, repo_path: Path) -> str:
        """
        Retrieves the last changed revision of the repository or item.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            str: The last changed revision number as a string.
        """
        output = self._run_local_command(
            ["svn", "info", "--show-item", "last-changed-revision", repo_path.absolute().as_posix(), *self._user_pass]
        )
        return output

    def get_url(self, repo_path: Path) -> str:
        """
        Retrieves remote URL of the repository or item.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            str: remote URL.
        """
        output = self._run_local_command(
            ["svn", "info", "--show-item", "url", repo_path.absolute().as_posix(), *self._user_pass]
        )
        return output

    def get_branch_name(self, repo_path: Path) -> str:
        """
        Retrieves branch name of the repository or item.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            str: Branch name.
        """
        output = self._run_local_command(
            ["svn", "info", "--show-item", "relative-url", repo_path.absolute().as_posix(), *self._user_pass]
        )
        return output[2:]  # excluding "^/"

    def is_clean(self, repo_path: Path) -> bool:
        """
        Checks if repository is clean.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            bool: True if repository is clean.
        """
        output = self._run_local_command(
            ["svn", "status", "--no-ignore", "--ignore-externals", repo_path.absolute().as_posix(), *self._user_pass]
        )
        status_clean = output.strip().splitlines()

        # Each line starts with 'X' char which means 'external' folder. We will skip all those lines.
        # Each line ending with '__pychache__' is also ignored
        status_lines = sum(1 for each in status_clean if not each.endswith("__pycache__") and not each.startswith("X"))
        return status_lines == 0

    def is_pure(self, repo_path: Path) -> bool:
        """
        Checks if repository is pure.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            bool: True if repository is pure.
        """
        output = self._run_local_command(["svnversion", repo_path.absolute().as_posix()])
        version = output
        if version.endswith("P") or version.endswith("p"):
            version = version[:-1]

        try:
            _v = int(version)  # Pure version has only one number
            return True
        except ValueError:
            return False

    def _get_sub_dir(self, configuration_type: ConfigurationType, platform_info: PlatformInfo):
        """
        Returns the correct folder name with or without ASAN. Platform dependent.
        """
        dir_name = "debug" if configuration_type.is_debug else "release"
        if platform_info.platform.is_windows and configuration_type.has("with_asan"):
            dir_name = "with_asan"
        return f"{dir_name}_subdir"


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
