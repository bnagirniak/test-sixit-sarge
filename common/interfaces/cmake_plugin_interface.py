# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from abc import abstractmethod
from typing import List

from common.interfaces.plugin_interface import PluginInterface
from common.types.enums import PluginType
from common.types.string_config_type import ConfigurationType
from common.utils.system import PlatformInfo
from common.interfaces.base_plugin_config import BasePluginConfig


class CMakeProjectConfiguration:
    cmake_code: str = ""
    properties: List = []
    ppdefines: List[str] = []
    include_dirs: List[str] = []


class CMakePluginInterface(PluginInterface):
    """
    Abstract base class for all plugins which provides cmake instructions for certain projects
    """

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.CMAKE

    @abstractmethod
    def cmake_project_configuration(
        self,
        project,
        config: BasePluginConfig,
        platform: PlatformInfo,
        configuration_type: ConfigurationType,
        deps: List[str],
    ) -> CMakeProjectConfiguration:
        """
        Gets CMAKE script for certain project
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
