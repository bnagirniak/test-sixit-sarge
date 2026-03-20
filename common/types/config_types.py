# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Iterator
from pathlib import Path
import copy

from common.types.enums import (
    BoxType,
    BuildPlatforms,
    BuildArch,
    PluginType,
    ProjectLanguage,
    FileType,
    PluginTimeoutType,
)
from common.types.string_config_type import ConfigurationType
from common.types.json_property import JsonProperty
from common.types.exceptions import JsonConfigValueIssue
from common.interfaces.config_type_interface import ConfigTypeInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.utils.system import (
    PlatformInfo,
    parse_platforms,
    find_files_with_extension,
    get_project_repo_root,
    get_sarge_project_file,
    parse_single_platform,
)
from common.utils.type_utils import is_subclass
from helpers.plugins_accessor import PluginsAccessor
from helpers.profiles_accessor import ProfilesAccessor
from common.utils.log import log_debug, log_error
from common.utils.compile_flags import detect_warning_flags, detect_non_warning_flags


@dataclass
class BuildBox(ConfigTypeInterface):
    """
    Provides basic info about build host to be used for builing

    Attributes:
        type (JsonProperty[BoxType]): Build Box type description (VM or HOST etc)
        name (JsonProperty[str]): User defined name for build box
    """

    type: JsonProperty[BoxType] = field(default_factory=lambda: JsonProperty[BoxType]())
    name: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("type", str), ("name", str)])
        if "type" in config_dict:
            self.type.value = BoxType.from_str(config_dict["type"])
        self.name.value = config_dict.get("name")
        return self


@dataclass
class CppCompilerFlags(ConfigTypeInterface):
    """
    Defines c++ compiler specifiec flags
    """

    msvc: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    gcc: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    clang: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

    def iter_flags(self) -> Iterator[JsonProperty[str]]:
        """
        Iterate over compiler-specific flag entries.
        """
        yield self.msvc
        yield self.gcc
        yield self.clang

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("msvc", str), ("gcc", str), ("clang", str)])
        self.clang.value = config_dict.get("clang")
        self.gcc.value = config_dict.get("gcc")
        self.msvc.value = config_dict.get("msvc")
        return self


@dataclass
class CppConfiguration(ConfigTypeInterface):
    """
    Defines common base configuration info (eg Release or Debug setup for building)

    Attributes:
        type (JsonProperty[ConfigurationType]): Build configuration type (eg Debug or Release)
        build_box (JsonProperty[BuildBox]): Information about expected build box
        ccflags (JsonProperty[str]): Configuration dependent CPP/C++ flags (C++/C both)
        ldflags (JsonProperty[str]): Configuration dependent LD flags
        upload_to (JsonProperty[str]): Destination where to upload resulted artifacts
        shared_ldflags (JsonProperty[str]): Configuration dependent  sharedLD flags
        exe_ldflags (JsonProperty[str]): Configuration dependent exe LF flags
        cxxflags (JsonProperty[str]): Configuration dependent C flags
        asan_files (JsonProperty[list]): List files for ASAN
    """

    type: JsonProperty[ConfigurationType] = field(
        default_factory=lambda: JsonProperty[ConfigurationType](is_final=True)
    )
    build_box: JsonProperty[BuildBox] = field(default_factory=lambda: JsonProperty[BuildBox]())
    ccflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    ldflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    ppdefines: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    upload_to: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    compiler_specific_flags: JsonProperty[CppCompilerFlags] = field(
        default_factory=lambda: JsonProperty[CppCompilerFlags]()
    )
    compiler_specific_warning_flags: JsonProperty[CppCompilerFlags] = field(
        default_factory=lambda: JsonProperty[CppCompilerFlags]()
    )
    linker_specific_flags: JsonProperty[CppCompilerFlags] = field(
        default_factory=lambda: JsonProperty[CppCompilerFlags]()
    )
    shared_ldflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    exe_ldflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    warning_flags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    cxxflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    asan_files: JsonProperty[list] = field(default_factory=lambda: JsonProperty[list]())

    def _check_flags(self, flags, is_warning):
        if flags.has_value() and (
            wrong_flags := detect_non_warning_flags(flags.get()) if is_warning else detect_warning_flags(flags.get())
        ):
            raise JsonConfigValueIssue(
                f"CppConfiguration contains"
                f" invalid {'warning' if is_warning else 'compiler'} flags: {' '.join(wrong_flags)}"
            )

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(
            config_dict,
            [
                ("type", str),
                ("build_box", dict),
                ("ccflags", str),
                ("ldflags", str),
                ("ppdefines", str),
                ("upload-to", str),
                ("compiler-specific-flags", dict),
                ("compiler-specific-warning-flags", dict),
                ("linker-specific-flags", dict),
                ("shared-ldflags", str),
                ("exe-ldflags", str),
                ("warning-flags", str),
                ("cxxflags", str),
                ("asan-files", list),
            ],
        )
        if "type" in config_dict:
            self.type.value = ConfigurationType(config_dict["type"])
        if "build-box" in config_dict:
            self.build_box.value = BuildBox().from_dict(config_dict["build-box"])
        self.ccflags.value = config_dict.get("ccflags")
        self._check_flags(self.ccflags, False)
        self.ldflags.value = config_dict.get("ldflags")
        self._check_flags(self.ldflags, False)
        self.ppdefines.value = config_dict.get("ppdefines")
        self.upload_to.value = config_dict.get("upload-to")
        self.shared_ldflags.value = config_dict.get("shared-ldflags")
        self._check_flags(self.shared_ldflags, False)
        self.exe_ldflags.value = config_dict.get("exe-ldflags")
        self._check_flags(self.exe_ldflags, False)
        self.cxxflags.value = config_dict.get("cxxflags")
        self._check_flags(self.cxxflags, False)
        self.warning_flags.value = config_dict.get("warning-flags")
        self._check_flags(self.warning_flags, True)
        self.asan_files.value = config_dict.get("asan-files")
        if "compiler-specific-flags" in config_dict:
            self.compiler_specific_flags.value = CppCompilerFlags().from_dict(config_dict["compiler-specific-flags"])
            if self.compiler_specific_flags.has_value():
                for flags in self.compiler_specific_flags.get().iter_flags():
                    self._check_flags(flags, False)
        if "compiler-specific-warning-flags" in config_dict:
            self.compiler_specific_warning_flags.value = CppCompilerFlags().from_dict(
                config_dict["compiler-specific-warning-flags"]
            )
            if self.compiler_specific_warning_flags.has_value():
                for flags in self.compiler_specific_warning_flags.get().iter_flags():
                    self._check_flags(flags, True)
        if "linker-specific-flags" in config_dict:
            self.linker_specific_flags.value = CppCompilerFlags().from_dict(config_dict["linker-specific-flags"])
            if self.linker_specific_flags.has_value():
                for flags in self.linker_specific_flags.get().iter_flags():
                    self._check_flags(flags, False)
        return self


@dataclass
class CppConfigurationVariants(ConfigTypeInterface):
    """
    Defines common holder of different cpp configuration info (eg Release or Debug setup for building)
    By default it doesnt have any members - they will be defines by user in sarge json
    """

    def get_variants_names(self) -> List[str]:
        """
        Gets list of string variants names, returns empty list if nothing found
        """
        result: List[str] = []
        for name, attr in vars(self).items():
            # skip dunder/private/internal attributes if any
            if name.startswith("_"):
                continue
            # Check it's a JsonProperty and holds a CppConfiguration
            if isinstance(attr, JsonProperty):
                val = getattr(attr, "value", None)
                if isinstance(val, CppConfiguration):
                    result.append(name)
        return result

    def from_dict(self, config_dict: Dict[str, Any]):
        if not config_dict:
            raise JsonConfigValueIssue("CppConfigurationVariants cannot be empty")
        # Process posible configs if any
        for key, value in config_dict.items():
            if not isinstance(value, dict):
                log_error(
                    f'Config CppConfigurationVariants contains item "{key}" which is not dictionary',
                    component_name=self.__class__.__name__,
                )
            if not hasattr(self, key):
                setattr(self, key, JsonProperty[CppConfiguration]())
            getattr(self, key).value = CppConfiguration().from_dict(value)
        return self


@dataclass
class NpmConfiguration(ConfigTypeInterface):
    """
    Defines common base configuration info for NPM (eg Release or Debug setup for building and npm command to run)

    Attributes:
        npm_command (JsonProperty[str]): What command should be called
    """

    npm_command: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("npm-command", str)])
        if "npm-command" in config_dict:
            self.npm_command.value = config_dict.get("npm-command")
        return self


@dataclass
class ProjectTimeout(ConfigTypeInterface):
    """
    Provides settings for timeouts per build type
    """

    type: JsonProperty[PluginTimeoutType] = field(
        default_factory=lambda: JsonProperty[PluginTimeoutType](is_mandatory=True)
    )
    config: JsonProperty[ConfigurationType] = field(
        default_factory=lambda: JsonProperty[ConfigurationType](is_mandatory=True)
    )
    timeout_sec: JsonProperty[int] = field(default_factory=lambda: JsonProperty[int](is_mandatory=True))

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("type", str), ("config", str), ("timeout-sec", int)])
        self.timeout_sec.value = 0
        if "type" in config_dict:
            self.type.value = PluginTimeoutType.from_str(config_dict["type"])
        if "config" in config_dict:
            self.config.value = ConfigurationType(config_dict["config"])
        if "timeout-sec" in config_dict:
            self.timeout_sec.value = config_dict["timeout-sec"]
        return self


@dataclass
class Project(ConfigTypeInterface):
    """
    Defines info related to project configuration.

    Attributes:
        name (JsonProperty[str]): Project name (used for identification and further overriding)
        timeouts (JsonProperty[List[ProjectTimeout]]): All timeouts configured for current project setup
        language (JsonProperty[ProjectLanguage]): Language type used by project
        targets (JsonProperty[List[BaseTargets]]): All targets available for current project setup
    """

    name: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str](is_mandatory=True))
    project_timeouts: JsonProperty[List[ProjectTimeout]] = field(
        default_factory=lambda: JsonProperty[List[ProjectTimeout]](is_mandatory=False)
    )
    language: JsonProperty[ProjectLanguage] = field(
        default_factory=lambda: JsonProperty[ProjectLanguage](is_final=True)
    )
    targets: JsonProperty[List[BasePluginConfig]] = field(
        default_factory=lambda: JsonProperty[List[BasePluginConfig]]()
    )

    def iterate_targets(self, platform_info: PlatformInfo, plugin_type: PluginType, plugin_interface: type):
        """
        Gets plugin (target) instance and appropriate config block for particular platform and types

        Attributes:
            platform_info (PlatformInfo): Target platform (os + arch) which we are looking for
            plugin_type (PluginType): Target type of plugin to find
            plugin_interface (type): Type of plugin interface to be implemented by plugin
        """
        if not self.targets.has_value() or len(self.targets.get()) == 0:
            return

        def iterate_targets_sequence(run_first: bool = False):
            for target in self.targets.get():
                # Skip target for other platforms and types
                if target.platform.has_value() and target.platform.get() != platform_info:
                    # for non build plugins relax comparison only to platform match
                    if (
                        plugin_type in [PluginType.BUILD, PluginType.TEST]
                        or target.platform.get().platform != platform_info.platform
                    ):
                        continue
                descriptor = PluginsAccessor().get_plugin_descriptor(target.plugin.get())
                if descriptor.plugin_constructor.type() != plugin_type:
                    continue
                plugin = descriptor.plugin_constructor()
                if not is_subclass(type(plugin), plugin_interface):
                    continue
                if (run_first and target.run_first.has_value() and target.run_first.get()) or (
                    not run_first and (not target.run_first.has_value() or not target.run_first.get())
                ):
                    yield plugin, target

        yield from iterate_targets_sequence(True)
        yield from iterate_targets_sequence(False)

    def iterate_target_configs(self, platform_info: PlatformInfo, plugin_type: PluginType, plugin_interface: type):
        """
        Iterates over matched target configurations
        """
        for _, config in self.iterate_targets(platform_info, plugin_type, plugin_interface):
            yield config

    def iterate_target_plugins(self, platform_info: PlatformInfo, plugin_type: PluginType, plugin_interface: type):
        """
        Iterates over matched target plugin instances
        """
        for plugin, _ in self.iterate_targets(platform_info, plugin_type, plugin_interface):
            yield plugin

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(
            config_dict, [("name", str), ("language", str), ("targets", list), ("project-timeouts", list)]
        )
        self.name.value = config_dict["name"]
        # non madatory fields
        if "project-timeouts" in config_dict:
            self.project_timeouts.value = [
                ProjectTimeout().from_dict(timeout) for timeout in config_dict["project-timeouts"]
            ]
        if "language" in config_dict:
            self.language.value = ProjectLanguage.from_str(config_dict["language"])
        if "targets" in config_dict:
            loaded_targets = []
            for target in config_dict["targets"]:
                if "platform" not in target:
                    loaded_targets.append(BasePluginConfig(self, loaded_targets).from_dict(target))
                    continue

                platform_info = parse_single_platform(target["platform"], False)
                if platform_info.architecture != BuildArch.NONE:
                    loaded_targets.append(BasePluginConfig(self, loaded_targets).from_dict(target))
                    continue

                # if there is no architecture, creating identical loaded targets per architecture
                for ba in BuildArch:
                    if ba == BuildArch.NONE:
                        continue
                    p = PlatformInfo(platform_info.platform, platform_info.compiler, ba)
                    t = copy.deepcopy(target)
                    t["platform"] = p.full_name
                    loaded_targets.append(BasePluginConfig(self, loaded_targets).from_dict(t))

            # If we have idendical targets - try to override
            # If loaded target is missing in new one try to add
            if self.targets.has_value() and len(self.targets.get()) > 0:
                for loaded_target in loaded_targets:
                    # First check that already existing targets have simular target, if no we add such target
                    if (
                        loaded_target.plugin.has_value()
                        and loaded_target.plugin.get()
                        and not any(
                            (
                                target.plugin.has_value()
                                and target.plugin.get() == loaded_target.plugin.get()
                                and (
                                    not target.platform.has_value()
                                    or (
                                        target.platform.get().platform == loaded_target.platform.get().platform
                                        and target.platform.get().compiler == loaded_target.platform.get().compiler
                                        and target.platform.get().architecture
                                        == loaded_target.platform.get().architecture
                                    )
                                )
                            )
                            for target in self.targets.get()
                        )
                    ):
                        self.targets.value.append(loaded_target)
                        continue
                    for target in self.targets.get():
                        target.override(loaded_target)
            else:
                self.targets.value = loaded_targets
        return self

    def get_plugin_config(
        self, plugin_name: str, platform_info: PlatformInfo, full_match: bool = True
    ) -> Optional[BasePluginConfig]:
        """
        Gets configuration for plugin by its name and platform info
        """
        if not self.targets.has_value() or len(self.targets.get()) == 0:
            return
        for config in self.targets.get():
            if not config.plugin.has_value() or config.plugin.get() != plugin_name:
                continue
            elif full_match:
                if config.platform.has_value() and (config.platform.get() != platform_info):
                    continue
            elif config.platform.has_value() and (config.platform.get().platform != platform_info.platform):
                continue
            return config

    def get_config(self, plugin_name: str, config_path: str, platform_info: PlatformInfo, full_match: bool = True):
        """
        Gets specifiec configuration item for for particular plugin and platform.
        Returns None if doesnt found config
        """
        if plugin_config := self.get_plugin_config(plugin_name, platform_info, full_match):
            return plugin_config.get_config(config_path)
        log_debug(
            f'Skip plugin "{plugin_name}" configuration for project "{self.name.get()}" and platform: {platform_info}'
        )


@dataclass
class ReplaceText(ConfigTypeInterface):
    """
    Provides settings for content replacement in copied file
    """

    replace_from: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str](is_mandatory=True))
    replace_to: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str](is_mandatory=True))

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("from", str), ("to", str)])
        if "from" in config_dict:
            self.replace_from.value = config_dict["from"]
        if "to" in config_dict:
            self.replace_to.value = config_dict["to"]
        return self


@dataclass
class CopySourceFile(ConfigTypeInterface):
    """
    Provides settings for file which must be copied and modified before builds
    """

    src: JsonProperty[Path] = field(default_factory=lambda: JsonProperty[Path]())
    dst: JsonProperty[Path] = field(default_factory=lambda: JsonProperty[Path](is_mandatory=True))
    package: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    do_copy: JsonProperty[bool] = field(default_factory=lambda: JsonProperty[bool]())
    replace: JsonProperty[List[ReplaceText]] = field(default_factory=lambda: JsonProperty[List[ReplaceText]]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(
            config_dict, [("src", str), ("dst", str), ("package", str), ("do_copy", bool), ("replace", list)]
        )
        if "src" in config_dict:
            self.src.value = Path(config_dict["src"])
        if "dst" in config_dict:
            self.dst.value = Path(config_dict["dst"])
        self.package.value = config_dict.get("package")
        self.do_copy.value = config_dict.get("do_copy")
        if "replace" in config_dict:
            self.replace.value = [ReplaceText().from_dict(item) for item in config_dict["replace"]]
        return self


@dataclass
class SourceFile(ConfigTypeInterface):
    """
    Defines information about source files to be used in current project (cpp, h, y, ...) and their location

    Attributes:
        type: Source file type for surrent files group
        files: set offiles to be used in project (all excplicit)
    """

    type: JsonProperty[FileType] = field(default_factory=lambda: JsonProperty[FileType]())
    copy_files: JsonProperty[List[CopySourceFile]] = field(default_factory=lambda: JsonProperty[List[CopySourceFile]]())
    files: JsonProperty[List[Path]] = field(default_factory=lambda: JsonProperty[List[Path]]())
    platforms: JsonProperty[List[PlatformInfo]] = field(default_factory=lambda: JsonProperty[List[PlatformInfo]]())
    config_type: JsonProperty[ConfigurationType] = field(default_factory=lambda: JsonProperty[ConfigurationType]())
    include_if_root_has_deps: JsonProperty[List[Path]] = field(default_factory=lambda: JsonProperty[List[Path]]())
    exclude_if_root_has_deps: JsonProperty[List[Path]] = field(default_factory=lambda: JsonProperty[List[Path]]())

    def match_root_dependencies(self, root_deps: List[Path]):
        """
        Checks if source files can be used or restricted in case of particular dependencies were used
        """
        # if not restriction then allow all
        if not self.exclude_if_root_has_deps.has_value() and not self.include_if_root_has_deps.has_value():
            return True
        # if root dont have deps then check only include deps
        elif not root_deps:
            return (
                False
                if self.include_if_root_has_deps.has_value() and len(self.include_if_root_has_deps.get())
                else True
            )
        # we have some root dependencies, check them
        elif self.include_if_root_has_deps.has_value() and len(self.include_if_root_has_deps.get()):
            for dep in root_deps:
                if any(inc_dep.as_posix() in dep.as_posix() for inc_dep in self.include_if_root_has_deps.get()):
                    return True
            return False  # didnt find root dependency which matches MUST one in include deps
        elif self.exclude_if_root_has_deps.has_value() and len(self.exclude_if_root_has_deps.get()):
            for dep in root_deps:
                if any(exc_dep.as_posix() in dep.as_posix() for exc_dep in self.exclude_if_root_has_deps.get()):
                    return False
        return True  # exclude wasnt matched so we can use such files

    def match_setup(self, config: ConfigurationType, platform: PlatformInfo):
        """
        Checks if files matches selected configuration and platform info
        """
        return self.match_config(config) and self.match_platform_info(platform)

    def match_config(self, config: ConfigurationType):
        """
        Checks in file info can be applicable for specifiec configuration type
        """
        # No config-type means - ALL config types
        if not self.config_type.has_value() or self.config_type.get() == config:
            return True
        # since we can have complex configs lets compare parts if any parts is matched then True
        return config.has(self.config_type.get().value)

    def match_platform_info(self, platform: PlatformInfo):
        """
        Checks in file info can be applicable for specifiec platform
        """
        # No platform means - ALL platforms
        if not self.platforms.has_value():
            return True
        return any(
            pl.platform == platform.platform and pl.architecture == platform.architecture for pl in self.platforms.get()
        )

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(
            config_dict,
            [
                ("type", str),
                ("copy-files", list),
                ("files", list),
                ("platforms", list),
                ("config-type", str),
                ("include-if-root-has-deps", list),
                ("exclude-if-root-has-deps", list),
            ],
        )
        self.type.value = FileType.NONE
        if "type" in config_dict:
            self.type.value = FileType.from_str(config_dict["type"])
        if "config-type" in config_dict:
            self.config_type.value = ConfigurationType(config_dict["config-type"])
        if "copy-files" in config_dict:
            self.copy_files.value = [CopySourceFile().from_dict(item) for item in config_dict["copy-files"]]
        if "files" in config_dict:
            self.files.value = [Path(path) for path in config_dict["files"]]
        if "include-if-root-has-deps" in config_dict:
            self.include_if_root_has_deps.value = [Path(path) for path in config_dict["include-if-root-has-deps"]]
        if "exclude-if-root-has-deps" in config_dict:
            self.exclude_if_root_has_deps.value = [Path(path) for path in config_dict["exclude-if-root-has-deps"]]
        if "platforms" in config_dict:
            try:
                self.platforms.value = parse_platforms(config_dict["platforms"])
            except ValueError as e:
                raise JsonConfigValueIssue(
                    f"Failed to parse 'platforms' json parameter from 'SourceFile' record, error: {e}"
                )
        return self


@dataclass
class Dependency(ConfigTypeInterface):
    """
    Describes information about project dependency

    Attributes:
        name: (JsonProperty[Path]): path to dependency project
        only_for_platforms: (JsonProperty[List[BuildPlatforms]]): List of platforms for current dep
        exclude_platforms: (JsonProperty[List[BuildPlatforms]]): List of non supported platforms for current dep
    """

    name: JsonProperty[Path] = field(default_factory=lambda: JsonProperty[Path](is_mandatory=True))
    only_for_platforms: JsonProperty[List[BuildPlatforms]] = field(
        default_factory=lambda: JsonProperty[List[BuildPlatforms]]()
    )
    exclude_platforms: JsonProperty[List[BuildPlatforms]] = field(
        default_factory=lambda: JsonProperty[List[BuildPlatforms]]()
    )

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(
            config_dict, [("name", str), ("only-for-platforms", list), ("exclude-platforms", list)]
        )
        self.name.value = Path(config_dict["name"])
        if "only-for-platforms" in config_dict:
            try:
                self.only_for_platforms.value = [
                    item.platform for item in parse_platforms(config_dict["only-for-platforms"])
                ]
            except ValueError as e:
                raise JsonConfigValueIssue(
                    f"Failed to parse 'only-for-platforms' json parameter from 'Dependency' record, error: {e}"
                )
        if "exclude-platforms" in config_dict:
            try:
                self.exclude_platforms.value = [
                    item.platform for item in parse_platforms(config_dict["exclude-platforms"])
                ]
            except ValueError as e:
                raise JsonConfigValueIssue(
                    f"Failed to parse 'exclude-platforms' json parameter from 'Dependency' record, error: {e}"
                )
        return self

    def from_str(self, path_str: str):
        self.name.value = Path(path_str)
        return self

    def supports_platform(self, platform_info: PlatformInfo):
        """
        Checks is current dependency supports certain platform info

        Arguments:
            platform_info (PlatformInfo): Platform to be verified for support
        """
        # No rules: support everything
        if (not self.exclude_platforms.has_value() or len(self.exclude_platforms.get()) == 0) and (
            not self.only_for_platforms.has_value() or len(self.only_for_platforms.get()) == 0
        ):
            return True
        elif self.only_for_platforms.has_value() and len(self.only_for_platforms.get()):
            return platform_info.platform in self.only_for_platforms.get()
        else:
            return platform_info.platform not in self.exclude_platforms.get()


@dataclass
class BuildProfile(ConfigTypeInterface):
    """
    Defines full configuration for sarge project.
    Includes all main parts parsed from sarge.json.

    Atributes:
        project_type (JsonProperty[Project]): Project configuration
        dependencies (JsonProperty[List[str]]): List of other sarge projects as a dependencies of current project
        source_files (JsonProperty[List[SourceFile]]): List of all files to be used in current project
    """

    project: JsonProperty[Project] = field(default_factory=lambda: JsonProperty[Project](is_mandatory=True))
    dependencies: JsonProperty[List[Dependency]] = field(default_factory=lambda: JsonProperty[List[Dependency]]())
    source_files: JsonProperty[List[SourceFile]] = field(default_factory=lambda: JsonProperty[List[SourceFile]]())

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("project", dict), ("dependencies", list), ("source-files", list)])
        self.project.value = Project().from_dict(config_dict["project"])
        if "dependencies" in config_dict:
            self.dependencies.value = [
                Dependency().from_str(item) if isinstance(item, str) else Dependency().from_dict(item)
                for item in config_dict["dependencies"]
            ]
        if "source-files" in config_dict:
            self.source_files.value = [SourceFile().from_dict(file) for file in config_dict["source-files"]]

        ProfilesAccessor().add_custom_profile(self.project.value)
        return self

    def list_source_types(self):
        """
        Returns set of unique source types
        """
        result: set[FileType] = set()
        if self.source_files.has_value():
            for item in self.source_files.get():
                result.add(item.type.get())
        return sorted(result)

    def get_deps_by_platform(self, platform: PlatformInfo):
        """
        Gets complete dependencies lists (strings from sarge config) for particular config and platform
        """
        result = []
        if not self.dependencies.has_value() or len(self.dependencies.get()) == 0:
            return result
        for dep in self.dependencies.get():
            if dep.supports_platform(platform):
                result.append(dep.name)
        return result

    def get_files_by_type_platform(
        self,
        types: set[FileType],
        config: ConfigurationType,
        platform: PlatformInfo,
        project_path: Optional[Path] = None,
        root_deps: List[Path] = [],
    ):
        """
        Gets list of source files by specifiec type
        """

        def list_files(files_list: list[Path], file_type: Optional[FileType]):
            result = []
            for file in files_list:
                if (file_type and file_type in types) or FileType(file.suffix.strip(".")) in types:
                    result_file = (project_path / file) if project_path else file
                    if file.as_posix().endswith("*") and file_type:
                        result.extend(find_files_with_extension(result_file.parent, file_type.value))
                    elif (
                        result_file.resolve().absolute().exists()
                        and result_file.resolve().absolute().is_dir()
                        and file_type
                    ):
                        result.extend(find_files_with_extension(result_file, file_type.value))
                    else:
                        result.append(result_file)
            return result

        result: set[Path] = set()
        if self.source_files.has_value():
            for item in self.source_files.get():
                if not item.match_setup(config, platform) or not item.match_root_dependencies(root_deps):
                    continue
                if item.files.has_value():
                    result.update(list_files(item.files.get(), item.type.value))
        return sorted(result)

    def scan_header_files(self, json_file: Path):
        """
        Scan folders for header files and add them to source files list
        Probably not the best place to do this
        """

        root = get_project_repo_root(json_file.parent)
        proj = json_file.parent.relative_to(root)
        if len(proj.parts) > 0 and proj.parts[0] == "3rdparty":
            return

        def has_other_sarge(file: Path):
            file = file.parent
            while file != Path("/"):
                candidate = get_sarge_project_file(file)
                if candidate.exists() and candidate.is_file():
                    return candidate != json_file
                file = file.parent

            return False

        pchs = []
        other_h = set()
        if self.source_files.has_value():
            for source_file in self.source_files.get():
                if source_file.type.has_value():
                    if source_file.type.get() == FileType.PCH:
                        if source_file.copy_files.has_value():
                            log_error("Precompiled header has 'copy_files', this is not allowed")
                        if source_file.platforms.has_value():
                            log_error("Precompiled header has 'platforms', this is not allowed")

                        if not source_file.files.has_value():
                            log_error("Precompiled header has no 'files'")
                        else:
                            pchs += source_file.files.get()

                    # not a PCH
                    elif source_file.files.has_value():
                        for file in source_file.files.get():
                            if file.suffix == ".h":
                                if source_file.platforms.has_value():
                                    # this is good
                                    other_h.add(file)
                                else:
                                    log_error(f"Header file {file} shouldn't be explicitly listed")

                            elif file.stem == "*" and source_file.type.get() == FileType.H:
                                log_error(f"Header file {file} shouldn't be explicitly listed")

        if len(pchs) > 1:
            log_error("Precompiled header has more than one file, this is not allowed")

        pch = pchs[0] if len(pchs) == 1 else ""

        sources = []
        for extra_h_abs in find_files_with_extension(json_file.parent, "h"):
            extra_h_abs = extra_h_abs.resolve()
            extra_h = extra_h_abs.relative_to(json_file.parent)
            # we skip precompiled header
            if extra_h == pch:
                continue
            if extra_h in other_h:
                continue
            # we skip 3rdparty, build and test folders
            extra_h_parts = extra_h.parts
            if "3rdparty" in extra_h_parts:
                continue
            if "build" in extra_h_parts:
                continue
            if "test" in extra_h_parts:
                continue
            if "tests" in extra_h_parts:
                continue

            if has_other_sarge(extra_h_abs):
                continue

            sources.append(extra_h)

        if len(sources) > 0:
            data = {}
            data["type"] = FileType.H.value
            data["files"] = sources

            log_debug(f"Adding {len(sources)} header files to source files list")

            source_file = SourceFile().from_dict(data)
            if self.source_files.value is None:
                self.source_files.value = []
            self.source_files.value.append(source_file)


@dataclass
class SargeProject:
    """
    Parsed sarge json information
    Arguments:
        build_profile (BuildProfile): Parsed sarge configuration profile
        json_file (Path): Path to original sarge json file
    """

    build_profile: BuildProfile
    json_file: Path
    is_test_dependency: bool

    @property
    def has_tests(self):
        """
        Returns true if tests directory is presend for project
        """
        if self.json_file:
            result_1 = self.json_file.parent / "tests"
            result_2 = self.json_file.parent / "test"
            if (result_1.exists() and result_1.is_dir()) or (result_2.exists() and result_2.is_dir()):
                return True
        return False

    @property
    def test_directory(self):
        """
        Gets path to test directory or None
        """
        if self.json_file:
            result_1 = self.json_file.parent / "tests"
            result_2 = self.json_file.parent / "test"
            if result_1.exists() and result_1.is_dir():
                return result_1
            elif result_2.exists() and result_2.is_dir():
                return result_2

    def get_config(self, plugin_name: str, config_path: str, platform_info: PlatformInfo):
        return self.build_profile.project.get().get_config(plugin_name, config_path, platform_info)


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
