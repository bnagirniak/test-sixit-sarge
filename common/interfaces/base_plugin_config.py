# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Any, TYPE_CHECKING, Optional, List
from copy import deepcopy

if TYPE_CHECKING:
    from common.types.config_types import Project

from common.types.json_property import JsonProperty
from common.utils.system import PlatformInfo, parse_single_platform
from common.utils.type_utils import is_subclass
from common.utils.log import log_error, log_fatal, log_debug
from common.types.exceptions import JsonConfigValueIssue, PluginImplementationIssue
from common.interfaces.config_type_interface import ConfigTypeInterface
from common.interfaces.signature_config_type import Signature
from helpers.plugins_accessor import PluginsAccessor


@dataclass
class BasePluginConfig(ConfigTypeInterface):
    """
    Defines base target setup for project
    Each must provide own implementation of target setup

    Attributes:
        main_project (Project):
            Reference to the parent project configuration which owns this plugin
            configuration instance.

        loaded_targets (List[BasePluginConfig]):
            Collection of targets from same (current) project or profile

        plugin (JsonProperty[str]):
            Plugin name used to build the current target.

        run_first (JsonProperty[bool]):
            Indicates whether this plugin should run before other plugins.

        platform (JsonProperty[PlatformInfo]):
            Platform configuration specifying OS/architecture constraints
            for the plugin execution.

        base-target (JsonProperty[str]):
            Optional base configuration name used for inheritance
    """

    main_project: Optional["Project"] = field(default=None, repr=False, compare=False)
    loaded_targets: List[BasePluginConfig] = field(default_factory=list, repr=False, compare=False)

    plugin: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str](is_final=True))
    run_first: JsonProperty[bool] = field(default_factory=lambda: JsonProperty[bool](is_final=True))
    platform: JsonProperty[PlatformInfo] = field(default_factory=lambda: JsonProperty[PlatformInfo](is_final=True))
    base_target: JsonProperty[PlatformInfo] = field(default_factory=lambda: JsonProperty[PlatformInfo](is_final=True))

    def validate_signature(self, plugin_config: Dict[str, Any]):
        """
        Validate the cryptographic signature of the plugin configuration.

        If the configuration contains signature metadata ("signed-by" and/or "signature"),
        we reconstruct the exact payload that was originally signed by removing those
        metadata fields (old json) and serializing the remaining configuration in a deterministic way
        (sorted keys, compact JSON separators, UTF-8 encoding).
        The resulting byte sequence must match the data that was signed; otherwise
        Signature._validate_signature() will raise an error. If no signature fields
        are present, validation is skipped.
        """
        if "signed-by" not in plugin_config and "signature" not in plugin_config:
            return
        import json as json_old

        signature = Signature().from_dict(plugin_config)
        payload = {k: v for k, v in plugin_config.items() if k not in ("signed-by", "signature")}
        payload_str = json_old.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        signature._validate_signature(payload_str)

    def _store_derived_target(self, base_target_config: BasePluginConfig, config_dict: Dict[str, Any]):
        """
        Create a derived target from an existing base target, apply overrides from
        the provided configuration, store it in the parent project targets list,
        and return the created target.

        Args:
            base_target (BasePluginConfig):
                Already loaded target used as the inheritance source.

            config_dict (Dict[str, Any]):
                Configuration dictionary for the currently processed target.
        """
        copied_target = deepcopy(base_target_config)
        copied_target.main_project = self.main_project
        copied_target.loaded_targets = self.loaded_targets
        copied_target.base_target = self.base_target
        copied_target.run_first.value = config_dict.get("run-first")
        copied_target.plugin.value = config_dict.get("plugin")
        copied_target.platform.value = parse_single_platform(config_dict.get("platform", "native"))
        if self.main_project is None:
            log_error("Failed to store derived target: main_project is not set")
        if not self.main_project.targets.has_value():
            self.main_project.targets.value = []
        self.main_project.targets.value.append(copied_target)
        log_debug(f"Prepared derived {config_dict['plugin']} configuration from base profile")

    def _inherit_from_base_profile(self, config_dict: Dict[str, Any]):
        """
        Creates a new target configuration by inheriting from an existing base target.

        This method searches for an already loaded target in the current project
        configuration whose plugin name matches the plugin specified in the
        provided configuration dictionary. Once found, a copy of that target is
        created and updated with parameters defined in the current configuration.

        The following fields from the current configuration override the values
        inherited from the base target: base-target, run-first, platform

        The resulting copied target is appended to the project's targets list.
        """
        if not self.main_project:
            log_error(f"Missed main project info during '{config_dict['plugin']}' processing, cannot perform derrive")
            return
        if not self.main_project.targets.has_value():
            log_error(
                "Base profiles doesnt have targets in configuration.\n"
                f"Failed to find target with name '{config_dict['base-target']}' for target '{config_dict['plugin']}'"
            )
            return
        for target in self.main_project.targets.get():
            if target.plugin.get() == config_dict["plugin"] and self.base_target == target.platform:
                self._store_derived_target(target, config_dict)
                return
        log_error(
            f"Failed to find base-target with platform '{config_dict['base-target']}' "
            f"for target '{config_dict['plugin']}'"
        )

    def _inherit_from_current_targets(self, config_dict: Dict[str, Any]):
        """
        The method searches through the provided collection of already processed
        targets and tries to find a target whose plugin name matches the plugin
        specified in the given configuration dictionary. If such a target is found,
        a derived target configuration is created based on it
        """
        if not self.main_project:
            log_error(f"Missed main project info during '{config_dict['plugin']}' processing, cannot perform derrive")
            return False
        for target in self.loaded_targets:
            if target.plugin.get() == config_dict["plugin"] and self.base_target == target.platform:
                self._store_derived_target(target, config_dict)
                return True
        return False

    def from_dict(self, config_dict: Dict[str, Any]):
        """
        Creates and returns an instance of BasePluginConfig or its subclass from a given dictionary.

        This method initializes the configuration instance based on the provided `config_dict`, which must include
        a 'plugin' key and optionally a 'platform' key. It validates the input data, retrieves the appropriate plugin
        descriptor, and ensures that the configuration type is compatible with the current class. If 'platform' is
        present, it is parsed and set accordingly.

        Args:
            config_dict (Dict[str, Any]): Dictionary containing configuration parameters.
        Returns:
            BasePluginConfig: Instance of BasePluginConfig or its subclass, configured with values from `config_dict`.
        Raises:
            PluginImplementationIssue: If the configuration type from the plugin descriptor is incompatible.
            JsonConfigValueIssue: If there is an error parsing the 'platform' value.
        """
        self.validate_cfg_elements(
            config_dict, [("plugin", str), ("base-target", str), ("run-first", bool), ("platform", str)]
        )
        if "plugin" not in config_dict:
            log_fatal(PluginImplementationIssue, "Missed plugin name in target configuration")
        if "base-target" in config_dict:
            self.base_target.value = parse_single_platform(config_dict.get("base-target"))
            # First check if we can derrive from local targets if not then check base profile targets
            if not self._inherit_from_current_targets(config_dict):
                self._inherit_from_base_profile(config_dict)
        descriptor = PluginsAccessor().get_plugin_descriptor(config_dict["plugin"])
        result = descriptor.plugin_config_type
        if not result:
            result = self
        else:
            result = result()
            if not is_subclass(type(result), type(self)):
                raise PluginImplementationIssue(
                    f"Plugin '{descriptor.plugin_constructor().name()}' has target config of invalid type "
                    f"'{self.__class__.__name__}'.\n"
                    f"Should be instanciated or inherited from '{self.__class__.__name__}'"
                )
            result = result.from_dict(config_dict)
        result.plugin.value = config_dict["plugin"]
        result.run_first.value = config_dict.get("run-first")
        if "platform" in config_dict:
            try:
                # at this point we validated that platform its a string not a list
                result.platform.value = parse_single_platform(config_dict["platform"])
            except ValueError as e:
                raise JsonConfigValueIssue(f"Failed to parse 'platform' json parameter, error: {e}")
        return result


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
