# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

"""
# Guidelines Meta-Plugin

A meta-plugin is defined as a subclass of `MetaPluginInterface` and should override `validate()` method.

As a parent class `MetaPluginInterface` provides:
* Property `self.plugin_config`: Configuration dictionary passed to the plugin instance
* Method `self.raise_error()`: Returns `MetaPluginInterface.Violation` object

After instantiation, meta-plugin is indistinguishable from normal plugins and participate in all guideline plugin
mechanics (including signed overrides).

## Example Implementation

### Python Code

```
from common.interfaces.guideline.meta_plugin_interface import MetaPluginInterface


class TestPlugin(MetaPluginInterface):
    def validate(self, data: MetaPluginInterface.ValidateData):
        prohibit_words = self.plugin_config["prohibit-words"]
        for line_num, line in enumerate(data.modified_lines):
            if any(word in line.split() for word in prohibit_words):
                yield self.raise_error(f"Don't use {prohibit_words}", line_num)
```

### Corresponding `sarge.json` Configuration

```
{
    "plugin": "guideline-checker",
    "plugin-config": {
        "meta-plugins": [
            {
                "plugin": "TestDontUse-pragma",
                "file-path": "{SARGE_PROJECT_PATH}/test_plugin.py",
                "class-name": "TestPlugin",
                "plugin-config": {
                    "prohibit-words": ["#pragma"]
                }
            },
            {
                "plugin": "TestDontUse-union-goto",
                "file-path": "{SARGE_PROJECT_PATH}/test_plugin.py",
                "class-name": "TestPlugin",
                "plugin-config": {
                    "prohibit-words": ["union", "goto"]
                }
            }
        ]
    }
}
```
"""

from pathlib import Path
from abc import abstractmethod
from typing import Any, Dict, Iterable, Union
from dataclasses import dataclass, field

from common.interfaces.plugin_interface import PluginInterface
from common.types.enums import PluginType
from common.types.plugin_description_info import PluginDescriptionInfo
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.json_property import JsonProperty


class MetaPluginInterface(PluginInterface):
    @dataclass
    class Config(BasePluginConfig):
        """Provides settings for file which must be copied and modified before builds"""

        file_path: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        class_name: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        plugin_config: JsonProperty[Dict[str, Any]] = field(default_factory=lambda: JsonProperty[Dict[str, Any]]())

        def from_dict(self, config_dict: Dict[str, Any]):
            # super().from_dict(config_dict)
            self.validate_cfg_elements(
                config_dict, [("plugin", str), ("file-path", str), ("class-name", str), ("plugin-config", dict)]
            )
            self.plugin.value = config_dict["plugin"]
            self.file_path.value = config_dict["file-path"]
            self.class_name.value = config_dict.get("class-name")
            self.plugin_config.value = config_dict.get("plugin-config", {})
            return self

    @dataclass
    class ValidateData:
        """Data which is provided for validate() function"""

        file_path: Path
        orig_lines: list[str]
        modified_lines: list[str]

    @dataclass
    class Violation:
        """validate() should return Iterable[Violation]"""

        message: str
        line_num: int

    def __init__(self, config: Config):
        super().__init__()
        self.config = config

    @staticmethod
    def type():
        return PluginType.GUIDELINE_RULE

    def name(self):
        return self.config.plugin.get()

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """Provides information about plugin capabilities."""
        return PluginDescriptionInfo(
            "Guideline meta-plugin for validation sources against guideline rules",
            MetaPluginInterface,
            MetaPluginInterface.Config,
        )

    @property
    def plugin_config(self) -> dict:
        """Provides plugin-config settings"""
        return self.config.plugin_config.get()

    def raise_error(self, message: str, line_num: int) -> Violation:
        """"""
        return self.Violation(message, line_num)

    @abstractmethod
    def validate(self, data: ValidateData) -> Union[None, Iterable[Violation]]:
        """validate() method should be overrided in child classes"""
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
