# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
from pathlib import Path
from typing import Dict

from common.vars import SARGE_CONFIGS_DIR
from common.utils.log import log_debug, log_error
from common.types.exceptions import ProfileAccessIssue
from common.interfaces.initialization_singleton import InitializationSingleton


class ProfilesAccessor(InitializationSingleton):
    """
    Singleton class to manage available (public) and decoded from project configuration build profiles information.

    This class loads public profiles configs and provides methods to access parsed info.
    It ensures that only a single instance of the class exists (Singleton pattern).
    """

    def _initialize(self):
        """
        During initialization we will load all public project profiles (configurations)
        """
        self._info = {}
        for key, value in self._load_public_profiles().items():
            if key not in self._info:
                self._info[key] = value

    def get_project_profile(self, profile_name: str):
        """
        Get the build profile configuration for a given profile (project) name.

        Args:
            name (str): The name of the plugin.
        Returns:
            BuildProfile: Configuration for particular build profile
        Raises:
            ProfileAccessIssue: If the specified profile is not found.
        """
        if profile_name not in self._info:
            raise ProfileAccessIssue(
                f"Failed to locate profile '{profile_name}' since it's missing. Available profiles: "
                f"{'; '.join(self._info.keys())}"
            )
        return copy.deepcopy(self._info[profile_name])

    @staticmethod
    def _load_public_profiles(folder: Path = SARGE_CONFIGS_DIR):
        """
        Find all profiles json files within a given folder.
        Discovered Profiles will be decoded and stored in result with their official name

        Args:
            folder (Path): The folder to search for profiles jsonfiles.
                           By default points to sarge/configs directory.
        Returns:
            Dict[str, Type[Any]]: A dictionary where keys are plugins 'names' and values are class types.
        """
        from helpers.sarge_json_parser import SargeJsonParser

        profiles = {}

        def _load_profile(json_file: Path):
            try:
                project = SargeJsonParser.safe_parse_sarge_json(json_file)
            except Exception as e:
                log_error(f"Failed to process {json_file.as_posix()}: {e}", component_name="ProfilesAccessor")
                return
            if not project.build_profile.project.value:
                log_error(
                    f"Loaded public profile {json_file.as_posix()} doesnt have project configuration",
                    component_name="ProfilesAccessor",
                )
                return
            profiles[project.build_profile.project.value.name.value] = copy.deepcopy(
                project.build_profile.project.value
            )

        cross_deps: Dict[str, set[Path]] = {}
        for json_file in list(folder.rglob("*.json")):
            if base := SargeJsonParser.parse_project_base(json_file):
                if base in cross_deps:
                    cross_deps[base].add(json_file)
                else:
                    cross_deps[base] = {json_file}
                log_debug(f"Added {json_file.stem} profile to awaiting list during profiles processing")
                continue
            _load_profile(json_file)
        while len(cross_deps):
            continue_processing = False
            for base, json_files in cross_deps.items():
                if base in profiles:
                    for json_file in json_files:
                        _load_profile(json_file)
                    del cross_deps[base]
                    continue_processing = True
                    break
            if not continue_processing:
                raise ProfileAccessIssue(
                    f"During parsing available profiles found that following profiles: {cross_deps} wasnt loaded"
                )
        return profiles

    def add_custom_profile(self, project):
        """
        Adds custom (parsed) Project profile
        """
        if not project.name.value:
            log_error(
                "Custom profile doesnt have valid project configuration - Name is missing",
                component_name="ProfilesAccessor",
            )
            return
        if project.name.value in self._info:
            log_debug(
                f"Custom profile {project.name.value} already exists in common profiles list. Skip adding it again.",
                component_name="ProfilesAccessor",
            )
            return
        self._info[project.name.value] = copy.deepcopy(project)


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
