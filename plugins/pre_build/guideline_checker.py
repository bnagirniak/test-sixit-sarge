# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
from time import time
from dataclasses import dataclass, field
from typing import Dict, Any, List
from pathlib import Path
import importlib.util
import sys

from checkers.guideline_checker import GuidelineChecker
from common.interfaces.base_plugin_config import BasePluginConfig
from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.interfaces.guideline.meta_plugin_interface import MetaPluginInterface
from common.interfaces.prebuild_plugin_interface import PrebuildPluginInterface
from common.interfaces.signature_config_type import SignatureConfig
from common.types.config_types import SargeProject
from common.types.guideline_config_types import (
    GuidelineException,
    GuidelineDomain,
    GuidelineRules,
    RestrictedId,
    GuidelineExceptionRuleConfig,
)
from common.types.enums import GuidelineViolationType, FileType
from common.types.exceptions import JsonConfigValueIssue
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.build_manager import BuildManager, BuildCmdFlags
from common.utils.log import log_debug, log_error, log_info, log_warning, reported_errors, log_fatal
from common.utils.type_utils import is_subclass
from common.utils.system import expand_config_path_string, find_files_with_extension
from helpers.plugins_accessor import PluginsAccessor


# GuidelineException type which requires signoff from authorized users
@SignatureConfig
class SignedGuidelineException(GuidelineException):
    pass


class GuidelineCheckerPlugin(PrebuildPluginInterface):
    """
    Provides basic SIXIT guideline check configuration for C++ projects
    """

    @dataclass
    class GuidelineCppConfig(BasePluginConfig):
        """
        Derived target JSON setup for c++ guideline cheker

        Attributes:
            signed_exceptions (JsonProperty[GuidelineException()]]): List of signed (approved) guideline exceptions
            domains (JsonProperty[List[GuidelineDomain()]]): Set of applicable domains
            allow_restricted_ids (): Provides exception list for restricted identifiers
                                     TBD (get rid of such config in this class)
        """

        signed_exceptions: JsonProperty[List[SignedGuidelineException]] = field(
            default_factory=lambda: JsonProperty[List[SignedGuidelineException]]()
        )
        domains: JsonProperty[List[GuidelineDomain]] = field(
            default_factory=lambda: JsonProperty[List[GuidelineDomain]]()
        )
        allow_restricted_ids: JsonProperty[List[RestrictedId]] = field(
            default_factory=lambda: JsonProperty[List[RestrictedId]]()
        )
        meta_plugins: JsonProperty[List[MetaPluginInterface.Config]] = field(
            default_factory=lambda: JsonProperty[List[MetaPluginInterface.Config]]()
        )

        def extract_complex_rules(self):
            for se in self.signed_exceptions.get():
                if (
                    se.signed_config.has_value()
                    and se.signed_config.get().suppressed_rules.has_value()
                    and len(se.signed_config.get().suppressed_rules.get())
                ):
                    suppressed_rules = se.signed_config.get().suppressed_rules.get()
                    for sr in suppressed_rules[:]:
                        if isinstance(sr, dict):
                            if rule_config := GuidelineExceptionRuleConfig().from_dict(sr):
                                if rule_config.rule_name.get() == "DisallowRestrictedIds":
                                    if not isinstance(rule_config.config.get(), list):
                                        log_error("Expected config type for signed DisallowRestrictedIds is a list")
                                    elif self.allow_restricted_ids.has_value():
                                        self.allow_restricted_ids.extend(
                                            [RestrictedId().from_dict(conf) for conf in rule_config.config.get()]
                                        )
                                    else:
                                        self.allow_restricted_ids.value = [
                                            RestrictedId().from_dict(conf) for conf in rule_config.config.get()
                                        ]
                                else:
                                    log_error(f"Unkown rule config with name {rule_config.rule_name.get()}")
                            suppressed_rules.remove(sr)

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(
                plugin_config,
                [
                    ("signed-exceptions", list),
                    ("domains", list),
                    ("allow-restricted-ids", list),
                    ("meta-plugins", list),
                ],
            )
            if "signed-by" in plugin_config:
                log_error(
                    "guideline-checker plugin config cannot be signed, allowed only signed-exceptions: {plugin_config}"
                )

            if "domains" in plugin_config:
                self.domains.value = [GuidelineDomain().from_dict(domain) for domain in plugin_config["domains"]]
                for domain in self.domains.value:
                    if not hasattr(self, domain.name.get()):
                        setattr(self, domain.name.get(), JsonProperty[GuidelineRules]())
            if "allow-restricted-ids" in plugin_config:
                self.allow_restricted_ids.value = [
                    RestrictedId().from_dict(conf) for conf in plugin_config["allow-restricted-ids"]
                ]
            if "meta-plugins" in plugin_config:
                self.meta_plugins.value = [
                    MetaPluginInterface.Config().from_dict(conf) for conf in plugin_config["meta-plugins"]
                ]
            if "signed-exceptions" in plugin_config:
                errors = reported_errors()
                self.signed_exceptions.value = [
                    SignedGuidelineException().from_dict(conf) for conf in plugin_config["signed-exceptions"]
                ]
                if errors < reported_errors():
                    log_fatal(JsonConfigValueIssue, "Detected signature issues in config")
                self.extract_complex_rules()

            # Process posible domains rules exceptions if any
            for key, value in plugin_config.items():
                if key in [
                    "signed-exceptions",
                    "domains",
                    "allow-restricted-ids",
                    "meta-plugins",
                ]:
                    continue
                if not isinstance(value, dict):
                    log_error(
                        f'Config contains item "{key}" which is not supported and is not known domain configuration',
                        component_name=self.__class__.__name__,
                    )
                if not hasattr(self, key):
                    setattr(self, key, JsonProperty[GuidelineRules]())
                getattr(self, key).value = GuidelineRules().from_dict(value)
            return self

    @staticmethod
    def name():
        return "guideline-checker"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "Base C++ Guideline Check plugin for validation sources against guideline rules",
            GuidelineCheckerPlugin,
            GuidelineCheckerPlugin.GuidelineCppConfig,
        )

    @staticmethod
    def _get_all_rules_plugin_names():
        """
        Gets list of unique guideline rule names (plugins) which can be used during guideline verification stage
        """
        for name, descriptor in PluginsAccessor().iter_plugins():
            if is_subclass(type(descriptor.plugin_constructor()), GuidelineRulePluginInterface):
                yield name

    def _validate_project(self, project: SargeProject, manager: BuildManager, processed_files: set[Path]):
        """
        Performs validation for certain project source files
        """
        configuration_type = manager.configuration
        platform_info = manager.platform_info
        if project.is_test_dependency or "3rdparty" in project.json_file.parent.parts:
            return
        log_info(f"Validate project: {project.build_profile.project.get().name.get()}", component_name=self.name())
        config = project.build_profile.project.get().get_plugin_config(self.name(), platform_info)
        if not config or not isinstance(config, GuidelineCheckerPlugin.GuidelineCppConfig):
            log_debug(
                f"Project {project.build_profile.project.get().name.get()} doesnt have guideline settings "
                f"for {platform_info}"
            )
            return
        domains_cfg = config.get_config("domains")
        if not domains_cfg or len(domains_cfg) == 0:
            log_info(f"Missing domains cfg for guideline-checker setup for project {project.json_file.as_posix()}")
        root_deps = manager.get_dependencies_jsons_for_project(manager.root_project.json_file)
        sources = project.build_profile.get_files_by_type_platform(
            {FileType.CPP, FileType.H, FileType.OBJCPP},
            configuration_type,
            platform_info,
            project.json_file.parent,
            root_deps,
        )
        if project.has_tests:
            for ext in [FileType.CPP, FileType.H, FileType.OBJCPP]:
                sources.extend([i for i in find_files_with_extension(project.test_directory, ext.value)])
        sources = [x for x in sources if x not in processed_files]
        collected_rules = {}

        for domain in domains_cfg:
            rule_names = self._get_all_rules_plugin_names()
            domain_rules = config.get_config(domain.name.get())
            for rule_name in rule_names:
                violation_type = GuidelineViolationType.ERROR
                if domain_rules:
                    if domain_rules.skip_rules.has_value() and rule_name in domain_rules.skip_rules.get():
                        continue
                    if (
                        domain_rules.exceptions_from_rules.has_value()
                        and rule_name in domain_rules.exceptions_from_rules.get()
                    ):
                        violation_type = GuidelineViolationType.WARNING
                curr_rules = collected_rules.setdefault(domain.name.get(), [])
                curr_rules.append(PluginsAccessor().get_plugin_descriptor(rule_name).plugin_constructor())
                curr_rules[-1].update_violation_type(violation_type)

        if not collected_rules:
            log_warning("Missing guideline rules to validate source code. Skip validation")
            return

        meta_plugins: list[MetaPluginInterface] = []
        meta_plugins_cfg = config.get_config("meta_plugins")
        if meta_plugins_cfg:
            for meta_plugin_cfg in meta_plugins_cfg:
                file_path = Path(
                    expand_config_path_string(
                        meta_plugin_cfg.file_path.get(),
                        project.json_file.parent,
                        manager.configuration,
                        manager.platform_info,
                    )
                )
                if not file_path.is_file():
                    log_error(
                        f"Meta plugin file {file_path.as_posix()} doesnt exist for project "
                        f"{project.build_profile.project.get().name.get()}"
                    )
                    continue
                module_name = (
                    file_path.relative_to(manager.repo_root_path).as_posix().replace("/", ".").replace(".py", "")
                )
                module = sys.modules.get(module_name)
                if not module:
                    spec = importlib.util.spec_from_file_location(module_name, file_path)
                    module = importlib.util.module_from_spec(spec)
                    sys.modules[module_name] = module
                    spec.loader.exec_module(module)

                meta_plugin_cls = getattr(module, meta_plugin_cfg.class_name.get())
                if not issubclass(meta_plugin_cls, MetaPluginInterface):
                    log_error(f"Class {meta_plugin_cls} is not a subclass of {MetaPluginInterface}")
                    continue

                meta_plugin: MetaPluginInterface = meta_plugin_cls(meta_plugin_cfg)
                meta_plugins.append(meta_plugin)

        guideline_checker = GuidelineChecker(project, config, domains_cfg, manager)
        guideline_checker.validate(sources, collected_rules, meta_plugins)
        processed_files.update(sources)

    def execute(self, build_manager: BuildManager):
        """
        Performs project PRE-build action according to provided build setup
        """
        if BuildCmdFlags.DIRTY in build_manager.cmd_flags:
            log_info("Skip guideline validation since build is DIRTY")
            return
        start = time()
        processed_files: set[Path] = set()
        for dep_project in build_manager.dependencies.values():
            self._validate_project(dep_project, build_manager, processed_files)
        self._validate_project(build_manager.root_project, build_manager, processed_files)
        log_info(f"Guideline validation time: {time() - start:.2f}s ({len(processed_files)} files)")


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
