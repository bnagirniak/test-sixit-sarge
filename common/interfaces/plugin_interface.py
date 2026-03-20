# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from abc import ABC, abstractmethod
from common.types.enums import PluginType


class PluginInterface(ABC):
    """
    Abstract base class for all plugins in sarge.json module

    Each plugin defines specific functionality to a system by providing key functions.
    These functions include: listing requirements, checking compatibility, executing tasks based
    on validated configurations. Plugins must adhere to security guidelines, using predefined
    services for command execution, testing and uploading artifacts.
    Must provide controlled and safe operations.
    """

    @staticmethod
    @abstractmethod
    def name() -> str:
        """
        Gets plugin name for particular instance.

        Returns:
            String with plugin name. Usually its used in sarge.json config
        """
        pass

    @staticmethod
    @abstractmethod
    def type() -> PluginType:
        """
        Gets plugin type

        Returns:
            Type of current plugin instance
        """
        pass

    @staticmethod
    @abstractmethod
    def descriptor():
        """
        Provides information about plugin capabilities.

        Returns:
            PluginDescriptionInfo instance with full info about plugin
        """
        pass

    def check_environment(self) -> bool:
        """
        Checks if the environment is suitable for the plugin.

        Returns:
            bool: True if the environment is suitable, False otherwise.
        """
        return True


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
