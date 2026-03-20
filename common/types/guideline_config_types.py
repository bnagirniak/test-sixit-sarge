# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from dataclasses import dataclass, field
from typing import List, Dict, Any
from pathlib import Path

from common.types.string_config_type import ConfigurationType
from common.types.json_property import JsonProperty
from common.types.exceptions import JsonConfigValueIssue
from common.interfaces.config_type_interface import ConfigTypeInterface
from common.utils.system import (
    PlatformInfo,
    parse_platforms,
    expand_config_path_string,
    is_subdir,
)
from common.utils.log import log_error, log_fatal


@dataclass
class GuidelineExceptionRuleConfig(ConfigTypeInterface):
    """
    Provides settings for guideline single rule configuration exception
    """

    rule_name: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    config: JsonProperty[Dict[str, Any]] = field(default_factory=lambda: JsonProperty[Dict[str, Any]]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("rule-name", str), ("config", list)])
        self.rule_name.value = config_dict.get("rule-name")
        if not self.rule_name.has_value():
            log_fatal(
                JsonConfigValueIssue, f"Missing rule-name in guideline signed exception configuration: {config_dict}"
            )
        self.config.value = config_dict.get("config")
        if not self.config.has_value():
            log_fatal(
                JsonConfigValueIssue, f"Missing config in guideline signed exception configuration: {config_dict}"
            )
        return self


@dataclass
class GuidelineException(ConfigTypeInterface):
    """
    Provides settings for guideline exceptions
    This exception type must be signed by authorized person, any change requires new signoff
    """

    rationale: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    suppressed_rules: JsonProperty[List[Any]] = field(
        default_factory=lambda: JsonProperty[List[Any]](is_mandatory=True)
    )
    platforms: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
    projects: JsonProperty[List[Path]] = field(default_factory=lambda: JsonProperty[List[Path]]())
    files: JsonProperty[List[Path]] = field(default_factory=lambda: JsonProperty[List[Path]]())
    classes: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
    functions: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
    statements: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(
            config_dict,
            [
                ("rationale", str),
                ("suppressed-rules", list),
                ("platforms", list),
                ("projects", list),
                ("files", list),
                ("classes", list),
                ("functions", list),
                ("statements", list),
            ],
        )
        self.rationale.value = config_dict.get("rationale")

        self.suppressed_rules.value = config_dict.get("suppressed-rules")
        if not self.suppressed_rules.value or len(self.suppressed_rules.value) == 0:
            log_error(f'Missing list of suppressed rules ("suppressed-rules") in {config_dict}')
        if "projects" in config_dict:
            self.projects.value = [Path(path) for path in config_dict["projects"]]
        if "files" in config_dict:
            self.files.value = [Path(file) for file in config_dict["files"]]
        self.classes.value = config_dict.get("classes")
        self.functions.value = config_dict.get("functions")
        self.statements.value = config_dict.get("statements")
        self.platforms.value = config_dict.get("platforms", ["*"])
        return self


@dataclass
class GuidelineDomain(ConfigTypeInterface):
    """
    Defines domain info for guideline rules, will be used for exceptions from rules for specifiec projects/files
    """

    name: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str](is_mandatory=True))
    exclude_folders: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
    include_folders: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("name", str), ("include-folders", list), ("exclude-folders", list)])
        if "exclude-folders" not in config_dict and "include-folders" not in config_dict:
            log_error("Missing proper configuration in GuidelineDomain section")
        self.name.value = config_dict.get("name")
        self.exclude_folders.value = config_dict.get("exclude-folders")
        self.include_folders.value = config_dict.get("include-folders")
        return self

    def match_path(self, path: Path, project_dir: Path, config: ConfigurationType, platform_info: PlatformInfo):
        """
        Checks if path is macthed exclude/include options
        """
        default_value = False
        # Check exclude first
        if self.exclude_folders.has_value():
            default_value = True  # we have exclude folders so lets set up True if not pass them
            for exclude_folder in self.exclude_folders.get():
                updated_path = Path(expand_config_path_string(exclude_folder, project_dir, config, platform_info))
                if is_subdir(path, updated_path) or (
                    exclude_folder.startswith("*/") and exclude_folder[1:] in path.as_posix()
                ):
                    return False
        # Check include first
        if self.include_folders.has_value():
            default_value = False
            for include_folder in self.include_folders.get():
                updated_path = Path(expand_config_path_string(include_folder, project_dir, config, platform_info))
                if is_subdir(path, updated_path) or (
                    include_folder.startswith("*/") and include_folder[1:] in path.as_posix()
                ):
                    return True
        return default_value


@dataclass
class GuidelineRules(ConfigTypeInterface):
    """
    Provides settings for guideline rule configuration
    (TBD: obsolete?)
    """

    skip_rules: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
    exceptions_from_rules: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("skip-rules", list), ("exceptions-from-rules", list)])
        self.skip_rules.value = config_dict.get("skip-rules")
        self.exceptions_from_rules.value = config_dict.get("exceptions-from-rules")
        return self


@dataclass
class RestrictedId(ConfigTypeInterface):
    """
    Provides settings for file which must be copied and modified before builds
    """

    id: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    file: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("id", str), ("file", str)])
        self.id.value = config_dict["id"]
        self.file.value = config_dict["file"]
        return self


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
