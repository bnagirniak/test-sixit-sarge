# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from dataclasses import dataclass, field
from typing import Optional, Callable

from common.types.exceptions import PluginAccessIssue
from common.interfaces.plugin_interface import PluginInterface


@dataclass
class PluginDescriptionInfo:
    """
    Provides common information about plugin

    Attributes:
        requirements_info (str): Information about system and other requirements for current plugin
        plugin_constructor (Callable[[], PluginInterface]): Callable constructor for an instance derived from PluginInterfacetarget (Optional[BaseTarget]): Configurable info about target configuration and JSON representation
    """
    requirements_info: str = ''
    plugin_constructor: Callable[[], PluginInterface] = field(default_factory=lambda: lambda: (
        _ for _ in ()).throw(PluginAccessIssue(f"Plugin constructor is not specified!!!")))
    plugin_config_type: Optional[type] = None

    def __init__(self, info: str, ctor: Callable[[], PluginInterface], config_type: Optional[type] = None):
        """
        Default ctor for project info struct
        """
        self.requirements_info = info
        self.plugin_constructor = ctor
        self.plugin_config_type = config_type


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
