# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from typing import List, Optional
from abc import abstractmethod

from pathlib import Path

from common.interfaces.plugin_interface import PluginInterface
from common.types.enums import PluginType
from common.types.string_config_type import ConfigurationType
from common.utils.system import PlatformInfo


class SourceControlPluginInterface(PluginInterface):
    """
    Abstract base class for all source control plugins
    Extends basin plugin interface with additional functionality which provides functionality related to source code.
    """

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.SOURCE_CONTROL

    @abstractmethod
    def checkout_external_repo(
        self, repo_url: str, path: Path, user: Optional[str] = None, password: Optional[str] = None
    ):
        """
        Checks out an external repository into a specified local path.
        This method should be implemented by subclasses to perform a checkout operation
        from the given SVN repository URL into the specified local directory.

        Args:
        repo_url : str
            The URL of the external SVN repository to be checked out.
            Example: 'svn://localhost/trunk/my_module'
        path : Path
            The local filesystem path where the repository contents should be checked out.
            This must be a non-versioned or properly ignored subdirectory to avoid conflicts
            with existing SVN working copies.
        user : str, optional
            The username for authenticating with the SVN server. If not provided, the client
            may attempt an anonymous or default user name checkout
        password : str, optional
            The password for the specified user. If not provided and user is given, the
            client may prompt for a password or system one will be used
        """
        pass

    @abstractmethod
    def checkout_project(
        self, platform_info: PlatformInfo, config: ConfigurationType, local_repo: Path, projects: List[Path]
    ):
        """
        Checks out the project from the repository based on the provided build profile.

        Args:
            local_repo (Path): The local repository path.
            projects (List[Path]): List of items to checkout
        """
        pass

    @abstractmethod
    def reset_repo_state(self, local_repo: Path):
        """
        Resets the state of the repository, reverting all changes and removing unversioned files.

        Args:
            local_repo (Path): The local repository path to reset.
        """
        pass

    @abstractmethod
    def get_repo_root(self, any_repo_item: Path) -> Path:
        """
        Retrieves the root path of the repository for the given item.

        Args:
            any_repo_item (Path): Any item within the repository.

        Returns:
            Path: The root path of the repository.
        """
        pass

    @abstractmethod
    def get_current_revision(self, repo_path: [Path, str]) -> str:
        """
        Retrieves the current revision of the repository or item.

        Args:
            repo_path (Path or str): The path or URL to the repository or item.

        Returns:
            str: The current revision number as a string.
        """
        pass

    @abstractmethod
    def get_last_changed_revision(self, repo_path: Path) -> str:
        """
        Retrieves the last changed revision of the repository or item.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            str: The last changed revision number as a string.
        """
        pass

    @abstractmethod
    def get_url(self, repo_path: Path) -> str:
        """
        Retrieves remote URL of the repository or item.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            str: remote URL.
        """
        pass

    @abstractmethod
    def get_branch_name(self, repo_path: Path) -> str:
        """
        Retrieves branch name of the repository or item.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            str: Branch name.
        """
        pass

    @abstractmethod
    def is_clean(self, repo_path: Path) -> bool:
        """
        Checks if repository is clean.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            bool: True if repository is clean.
        """
        pass

    @abstractmethod
    def is_pure(self, repo_path: Path) -> bool:
        """
        Checks if repository is pure.

        Args:
            repo_path (Path): The path to the repository or item.

        Returns:
            bool: True if repository is pure.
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
