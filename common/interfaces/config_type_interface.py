# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import functools
import copy

from abc import ABCMeta, abstractmethod
from typing import Dict, Any, Type, List, TypeVar, Generic, Tuple

from common.types.json_property import JsonProperty
from common.utils.log import log_debug, log_error
from common.utils.type_utils import is_subclass
from common.types.exceptions import JsonConfigValueIssue
from helpers.profiles_accessor import ProfilesAccessor

T = TypeVar("T", bound="ConfigTypeInterface")


def _from_string_handler_decorator(func):
    """
    Decorator to ensure the base handler is called before the method logic, expecting a str parameter.
    """

    @functools.wraps(func)
    def wrapper(self: T, obj: Dict[str, Any]) -> T:
        # If from string handler returns non None value os same type as self
        # we replace self with new value
        base_result = self._from_string_base_handler(obj)
        # Perform extract and repalce of is-final nodes
        self._process_final_configuration(obj)
        result = copy.deepcopy(func(base_result if base_result else self, obj))
        if result and is_subclass(result.__class__, ConfigTypeInterface):
            result._final_properties_info = [*self._final_properties_info]
            result._is_final = self._is_final
            if "plugin-config" in obj:
                # Lets store current plugin config example for further override usage
                result._stored_cfg = copy.deepcopy(obj["plugin-config"])
                result._deleted_cfg = {}
        return result

    return wrapper


class _CombinedMeta(ABCMeta, type):
    """
    Combined metaclass that merges ABCMeta with custom metaclass behavior.
    """

    def __new__(cls, name, bases, dct):
        if "from_dict" in dct:
            dct["from_dict"] = _from_string_handler_decorator(dct["from_dict"])
        return super().__new__(cls, name, bases, dct)


class ConfigTypeInterface(Generic[T], metaclass=_CombinedMeta):
    """
    Provides common interface required for all confiruration types supported in sarge
    """

    # From_Dict wrapper stores here json example
    _stored_cfg = {}
    # Signals that entire configuration is final
    _is_final = False
    # Stores info about elements names which are marked as final
    _final_properties_info = []
    # Stored deleted settings
    _deleted_cfg = {}

    def _process_final_configuration(self, obj: Dict[str, Any]):
        """
        Checks if configuration has root 'is-final' block
        In such case entire configuration is marked as FINAL and it cannot be overriden in projects
        """

        def extract_final_properties(obj: Dict[str, Any], final_path=None):
            # remove 'is_final' from obj and copy all final elements
            final_dict = obj.pop("is-final")
            for k, v in final_dict.items():
                if final_path is not None:
                    self._final_properties_info.append([*final_path, k.replace("-", "_")])
                if k not in obj:
                    obj[k] = v

        def recursively_extract_final_properties(obj, final_path=[]):
            if isinstance(obj, dict):
                if "is-final" in obj.keys():
                    extract_final_properties(obj, [*final_path])
                for key, value in obj.items():
                    recursively_extract_final_properties(value, [*final_path, key])
            elif isinstance(obj, list):
                for item in obj:
                    recursively_extract_final_properties(item, [*final_path])

        # Process global FINAL configuration
        self._is_final = "is-final" in obj
        if self._is_final:
            if not isinstance(obj["is-final"], dict):
                log_error("Configuration contains 'is-final' key which is not dictionary")
            log_debug(f"Detected 'is-final': '{obj['is-final']}'", component_name=self.__class__.__name__)
            extract_final_properties(obj)
        # Recursively process plugin-config in sam manner and store keys in _final_properties_info:
        if pc := obj.get("plugin-config"):
            recursively_extract_final_properties(pc)

    def _from_string_base_handler(self, obj: Dict[str, Any]):
        """
        Custom handler for from_string call which process only base profile name
        This handler will be called before each from_string call automagically.
        During this call we will process some magic properties like: 'base' (other can be added later)
        """
        if "base" not in obj:
            return
        log_debug(f"Detected config inheritance from '{obj['base']}'", component_name=self.__class__.__name__)
        result = ProfilesAccessor().get_project_profile(obj["base"])
        log_debug(
            f"Loaded profile '{result.name.value}' for '{obj['name'] if 'name' in obj else 'NA'}'",
            component_name=self.__class__.__name__,
        )
        return result

    def _modify_json_property(self, property_name: str, other: "ConfigTypeInterface", parent_path=[]):
        """
        Performs 'partial' override of configuration parameter, can be used to add or remove
        certain values in original parameter

        Arguments:
            property_name (str): String with property name we want to override
            other (config): Part of configuration dictionary to be used as source of add/del parameters
            parent_path (list): Sequence of parent level properties
        """
        if not hasattr(self, property_name):
            return
        self_property = getattr(self, property_name)
        if not isinstance(self_property, JsonProperty):
            return
        json_property_name = property_name.replace("_", "-")
        # Case 1: ADD-propname
        if f"add-{json_property_name}" in other._stored_cfg:
            if [*parent_path, property_name] in self._final_properties_info:
                log_error(
                    f"Cannot ADD value to property {'::'.join([*parent_path, property_name])} "
                    f"for type '{self.__class__.__name__}' its  FINAL and forbidden to override/ADD/DEL"
                )
            if isinstance(other._stored_cfg[f"add-{json_property_name}"], list):
                for item in other._stored_cfg[f"add-{json_property_name}"]:
                    self_property.append_value(item)
            elif isinstance(other._stored_cfg[f"add-{json_property_name}"], dict):
                self_property.append_value(other._stored_cfg[f"add-{json_property_name}"])
            elif isinstance(other._stored_cfg[f"add-{json_property_name}"], str):
                self_property.append_value(other._stored_cfg[f"add-{json_property_name}"])
            else:
                log_debug(
                    f"Non LIST or STR is passed to add-{json_property_name} parameter",
                    component_name=self.__class__.__name__,
                )
        # Case 1: DEL-propname
        if f"del-{json_property_name}" in other._stored_cfg:
            if [*parent_path, property_name] in self._final_properties_info:
                log_error(
                    f"Cannot DELETE value to property {'::'.join([*parent_path, property_name])} "
                    f"for type '{self.__class__.__name__}' its  FINAL and forbidden to override/ADD/DEL"
                )
            self._deleted_cfg.setdefault(f"del-{json_property_name}", "")
            self._deleted_cfg[f"del-{json_property_name}"] += (
                " " if self._deleted_cfg[f"del-{json_property_name}"] else ""
            )
            if isinstance(other._stored_cfg[f"del-{json_property_name}"], list):
                for item in other._stored_cfg[f"del-{json_property_name}"]:
                    self_property.remove_value(item)
                    self._deleted_cfg[f"del-{json_property_name}"] += f"{item} "
            elif isinstance(other._stored_cfg[f"del-{json_property_name}"], dict):
                self_property.remove_value(other._stored_cfg[f"del-{json_property_name}"])
            elif isinstance(other._stored_cfg[f"del-{json_property_name}"], str):
                self_property.remove_value(other._stored_cfg[f"del-{json_property_name}"])
            else:
                log_debug(
                    f"Non LIST or STR is passed to del-{json_property_name} parameter",
                    component_name=self.__class__.__name__,
                )

    @classmethod
    def validate_missing_field(cls: Type[T], property_name: str):
        """
        Checks if mandatory field is initialized or no
        """
        for name, value in cls().__dict__.items():
            if property_name == name and isinstance(value, JsonProperty) and (value.value or not value.is_mandatory):
                return True
        return False

    def validate_cfg_elements(
        self, data: Dict[str, Any], elements_info: List[Tuple[str, Type]], allow_empty_config: bool = True
    ):
        """
        Checks if the cfg dictionary has a specific key and if the value associated
        with that key is of the expected type.
        Args:
            data (Dict[str, Any]): The dictionary to check.
            elements_info (List[Tuple[str, Type]]): Elements info (name:type) to be validated
            allow_empty_config (bool): Signals that empty data is possible

        Raises:
            JsonConfigValueIssue with appropriate details description in case validation fails
        """
        if not data and not allow_empty_config:
            log_error(f"Plugin {self.plugin.get()} has empty config session. Please remove it.")
            return
        # self.validate_overriden_fields(data)
        for key, expected_type in elements_info:
            # in json we use '-' instead of '_'
            key = key.replace("_", "-")
            if key not in data:
                if self.validate_missing_field(key.replace("-", "_")):
                    continue
                raise JsonConfigValueIssue(
                    f"Configueration item '{key}' is not available "
                    f"in config instance of type '{self.__class__.__name__}'"
                )
            elif not isinstance(data[key], expected_type):
                raise JsonConfigValueIssue(
                    f"Configuration item '{key}' has different type. "
                    f"Expected '{Type.__name__}' but has '{type(data[key]).__name__}'"
                )

    @abstractmethod
    def from_dict(self, config_dict: Dict[str, Any]) -> T:
        """
        Deserialize dictionary which represents config type model and creates config instance entity
        with appropriate setting from dictionary

        Args:
            config_dict (Dict[str, Any]): Input dictionary which represents parsed
                JSON (or any other source) configuration with appropriate 'config item name' (Key)
                and 'config item value' (Value)
        """
        pass

    def get_config(self, path: str):
        """
        Gets configuration value by its path (string which holds path to configuration)

        Arguments:
            path (str): String with '/' separated path to config property we want to get

        Returns:
            Proper values of JsonProperty if present or None if such config property wasnt setup (missing)
        """
        parts = path.lower().replace("-", "_").split("/")
        for i, name in enumerate(parts):
            if not hasattr(self, name):
                if name.startswith("del_"):
                    if self._deleted_cfg.get(name.replace("_", "-")):
                        return self._deleted_cfg.get(name.replace("_", "-"))
                    else:
                        return
                else:
                    log_error(f'Cannot find config name "{name}" (from {path}) in {self.__class__.__name__}')
                    return
            config_attr = getattr(self, name)
            if not isinstance(config_attr, JsonProperty):
                log_error(
                    f'Config parameter "{name}" (from {path}) doesnt represents'
                    f"JsonProperty in {self.__class__.__name__}"
                )
                return
            rest_str = "/".join(parts[i + 1 :]) if i + 1 < len(parts) else None
            if rest_str:
                if not config_attr.has_value():
                    return
                elif is_subclass(type(config_attr.value), ConfigTypeInterface):
                    return config_attr.value.get_config(rest_str)
                else:
                    log_error(
                        f'Parameter "{name}" is not nested ConfigType instance,'
                        f' expected that it will hold following items: "{rest_str}"'
                    )
                    return
            return config_attr.value

    def override_json_property(self, property_name: str, other: "ConfigTypeInterface", parent_path=[]):
        """
        Performs overriding of json property fields in configuration

        Arguments:
            property_name (str): String with property name we want to override
            other (ConfigTypeInterface): Alternative configuration which property we want to use for overriding
        """
        if not hasattr(self, property_name) or not hasattr(other, property_name):
            return
        self_property = getattr(self, property_name)
        other_property = getattr(other, property_name)
        if type(self_property) is not type(other_property) or not isinstance(self_property, JsonProperty):
            return
        if other_property.has_value():
            # Two possible cases:
            # 1) we have another ConfigType instance - in this case rerun override for it
            # 2) we have simple property - just change value to new one
            if isinstance(other_property.value, ConfigTypeInterface):
                other_property.value._stored_cfg = other._stored_cfg[property_name.replace("_", "-")]
                if self_property.has_value():
                    self_property.value.override(other_property.value, [*parent_path, property_name])
                else:
                    self_property.value = other_property.value
            else:
                self_property.value = other_property.value

    def override(self, other: "ConfigTypeInterface", parent_path: List[str] = []) -> None:
        """
        Generic override method that updates all JsonProperty attributes in the current instance
        using values from another instance of the same type.
        Determine whether the configuration can be overridden
        by another instance of ConfigTypeInterface. If override is possible should override parameters and return True

        :param other: Another instance of ConfigTypeInterface.
        """

        # Helper which overrides self property
        def override_property(name, other, parent_path: List[str] = []):
            other_value = getattr(other, self_name, None)
            if other_value.has_value():
                if [*parent_path, name] in self._final_properties_info:
                    log_error(
                        f"Cannot override proeprty {'::'.join([*parent_path, name])} for type '{self.__class__.__name__}' its  FINAL and forbidden to override"
                    )
                self.override_json_property(self_name, other, [*parent_path])
            self._modify_json_property(self_name, other, [*parent_path])

        if not isinstance(other, self.__class__):
            return
        # Precondition check for is-final in global level
        if self._is_final:
            log_error(f"Base config for type '{self.__class__.__name__}' are FINAL and cannot be overidden")

        # Step 1. Configuration might have non-overridable properties (type(Debug/Release) or platform etc)
        # in such case we will first check if we have such properties and if they match if not skip further override logic
        # Also check if any configs are related to local is-final blocks
        for self_name, self_value in vars(self).items():
            if isinstance(self_value, JsonProperty) and hasattr(other, self_name):
                other_value = getattr(other, self_name, None)
                if not self_value.is_final:
                    continue
                elif not self_value.has_value() and other_value.has_value():
                    override_property(self_name, other, [*parent_path])
                elif self_value.has_value() and other_value.has_value() and (other_value.get() != self_value.get()):
                    return

        # Step 2. Now we can override all other overridable properties
        # and dont forget to skip is_final properties
        for self_name, self_value in vars(self).items():
            if isinstance(self_value, JsonProperty) and hasattr(other, self_name) and not self_value.is_final:
                override_property(self_name, other, [*parent_path])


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
