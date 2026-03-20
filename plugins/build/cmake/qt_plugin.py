# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List

from common.interfaces.cmake_plugin_interface import CMakePluginInterface, CMakeProjectConfiguration
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.enums import BuildPlatforms
from common.types.string_config_type import ConfigurationType
from common.utils.system import PlatformInfo
from common.types.config_types import SargeProject
from common.types.exceptions import JsonConfigValueIssue
from common.utils.log import log_warning, log_fatal, log_debug
from common.vars import HOST_IS_DARWIN, HOST_IS_LINUX, HOST_IS_WINDOWS, HOST_SYSTEM_NAME


class QtPlugin(CMakePluginInterface):
    """
    Provides basic cmake configuration for QT dependency
    """

    @staticmethod
    def name():
        return "qt-plugin"

    @dataclass
    class QtConfig(BasePluginConfig):
        """
        Derived target JSON setup for qt
        """

        ppdefines: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
        include_dirs: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
        extra_components: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
        system_libs: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = config_dict["plugin-config"]
            self.validate_cfg_elements(
                plugin_config,
                [("ppdefines", list), ("include-dirs", list), ("extra-components", list), ("system-libs", list)],
            )
            if "ppdefines" in plugin_config and len(plugin_config["ppdefines"]):
                self.ppdefines.value = plugin_config["ppdefines"]
            if "include-dirs" in plugin_config and len(plugin_config["include-dirs"]):
                self.include_dirs.value = plugin_config["include-dirs"]
            if "extra-components" in plugin_config and len(plugin_config["extra-components"]):
                self.extra_components.value = plugin_config["extra-components"]
            if "system-libs" in plugin_config and len(plugin_config["system-libs"]):
                self.system_libs.value = plugin_config["system-libs"]
            return self

    class PrlParser:
        """
        Prl modules info parser to identify dependencies in QT modules
        """

        def __init__(self):
            self.libs = list()
            self.system_libs = list()
            self.other_qt_libs = list()

        @staticmethod
        def qt_prl_parse_libs_line2(line: str) -> Iterable[str]:
            for part in line.split(";"):
                part = part.strip()
                if len(part) > 0:
                    yield part

        @staticmethod
        def qt_prl_read_libs2(prl_path: Path) -> Iterable[str]:
            with open(prl_path, "r", encoding="utf-8") as file:
                for line in file.read().splitlines(keepends=False):
                    if line.startswith("QMAKE_PRL_LIBS_FOR_CMAKE "):
                        index = line.find("=")
                        if index != -1:
                            yield from QtPlugin.PrlParser.qt_prl_parse_libs_line2(line[index + 1 :])
                        break

        def add_lib_path(self, lib: Path):
            path = lib.as_posix()
            if path in self.libs:
                self.libs.remove(path)
            self.libs.append(path)

        def add_component(self, root_dir: Path, component: str, static_suffix: str) -> None:
            file = root_dir / component
            if component.endswith(".prl"):
                self.add_lib_path(file.with_suffix(static_suffix))
                for each in self.qt_prl_read_libs2(file):
                    if each.startswith("-l") or each.startswith("-framework "):
                        if each not in self.system_libs:
                            if each.startswith("-licu"):
                                each = each.replace("-l", "lib")
                                each += ".a"
                            self.system_libs.append(each)
                    elif each.startswith("$$[QT_INSTALL_PREFIX]/"):
                        each = each.replace("$$[QT_INSTALL_PREFIX]/", "")
                        self.add_lib_path(root_dir / each)
                    else:
                        self.other_qt_libs.append(each)
            else:
                self.add_lib_path(file)

        def parse_modules_internal(self, root_dir: Path, components: Iterable[str], allowed_system_libs, suffix: str):
            for each in components:
                self.add_component(root_dir, each, suffix)
            for each in self.system_libs:
                if each not in allowed_system_libs:
                    self.system_libs.remove(each)
                    log_debug(f"QT requires system '{each}' and is not provided")

            for each in self.other_qt_libs:
                each = each.replace("$$[QT_INSTALL_LIBS]", "lib")
                each = each.replace("$$[QT_INSTALL_PLUGINS]", "plugins")
                # first search as lib, if not found search as prl
                if each not in components:
                    each = each.replace(suffix, ".prl")
                    if each not in components:
                        log_warning(f"QT requires other '{each}' and is not provided")

        def parse_modules(self, root_dir: Path, components: Iterable[str], allowed_system_libs):
            self.parse_modules_internal(root_dir, components, allowed_system_libs, ".a")

        def parse_windows(self, root_dir: Path, components: Iterable[str], allowed_system_libs):
            self.parse_modules_internal(root_dir, components, allowed_system_libs, ".lib")

    def get_qt_components(
        self,
        platform_info: PlatformInfo,
        config: ConfigurationType,
        qt_dir: Path,
        components: List[str],
        sys_libraries: List[str],
    ):
        parser = self.PrlParser()
        if platform_info.platform.is_windows:
            if config.is_debug:
                components = [
                    each.replace(".lib", "d.lib").replace(".prl", "d.prl").replace("objects-Release", "objects-Debug")
                    for each in components
                ]
            parser.parse_windows(qt_dir / f"{self._get_sub_dir(config,platform_info)}", components, sys_libraries)
            return parser
        elif platform_info.platform.is_linux:
            if config.is_debug:
                components = [each.replace("objects-Release", "objects-Debug") for each in components]
            parser.parse_modules(qt_dir / f"{self._get_sub_dir(config,platform_info)}", components, sys_libraries)
            return parser
        elif platform_info.platform.is_macos:
            parser.parse_modules(qt_dir, components, sys_libraries)
            return parser
        elif platform_info.platform.is_emscripten:
            if config.is_debug:
                components = [each.replace("objects-Release", "objects-Debug") for each in components]
            parser.parse_modules(qt_dir / f"{self._get_sub_dir(config,platform_info)}", components, sys_libraries)
            return parser
        else:
            log_fatal(type(self), f"Unsupported platform {platform_info.platform}")

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "CMake QT plugin - generates cmake code for SARGE builds", QtPlugin, QtPlugin.QtConfig
        )

    def _generate_cmake(
        self,
        name: str,
        qt_dir: Path,
        config: ConfigurationType,
        libs: List[str],
        ppdefs: List[str],
        platform_info: PlatformInfo,
    ):
        host_platform_dirs = {
            BuildPlatforms.WINDOWS: "msvc2022_64",
            BuildPlatforms.LINUX: "gcc_64",
            BuildPlatforms.MACOS: "clang_64",
        }
        version = name[2:].split(".")
        moc_path = ""
        rcc_path = ""
        if HOST_IS_LINUX:
            moc_path = (
                (
                    qt_dir
                    / host_platform_dirs[BuildPlatforms.LINUX]
                    / f"{self._get_sub_dir(config,platform_info)}/libexec/moc"
                )
                .absolute()
                .as_posix()
            )
            rcc_path = (
                (
                    qt_dir
                    / host_platform_dirs[BuildPlatforms.LINUX]
                    / f"{self._get_sub_dir(config,platform_info)}/libexec/rcc"
                )
                .absolute()
                .as_posix()
            )
        elif HOST_IS_DARWIN:
            moc_path = (qt_dir / host_platform_dirs[BuildPlatforms.MACOS] / "libexec/moc").absolute().as_posix()
            rcc_path = (qt_dir / host_platform_dirs[BuildPlatforms.MACOS] / "libexec/rcc").absolute().as_posix()
        elif HOST_IS_WINDOWS:
            moc_path = (
                (
                    qt_dir
                    / host_platform_dirs[BuildPlatforms.WINDOWS]
                    / f"{self._get_sub_dir(config,platform_info)}/bin/moc.exe"
                )
                .absolute()
                .as_posix()
            )
            rcc_path = (
                (
                    qt_dir
                    / host_platform_dirs[BuildPlatforms.WINDOWS]
                    / f"{self._get_sub_dir(config,platform_info)}/bin/rcc.exe"
                )
                .absolute()
                .as_posix()
            )
            libs = [lib.replace("-l", "") for lib in libs]
        else:
            log_fatal(type(self), f"Unsupported host {HOST_SYSTEM_NAME}")

        cmake_script = [f"add_library({name} INTERFACE)"]
        cmake_script.append(f"add_executable(Qt{version[0]}::moc IMPORTED)")
        cmake_script.append(f"add_executable(Qt{version[0]}::rcc IMPORTED)")
        cmake_script.append(f'set_target_properties(Qt{version[0]}::moc PROPERTIES IMPORTED_LOCATION "{moc_path}")')
        cmake_script.append(f'set_target_properties(Qt{version[0]}::rcc PROPERTIES IMPORTED_LOCATION "{rcc_path}")')
        cmake_script.append(f"set(Qt{version[0]}Core_VERSION_MAJOR {version[0]})")
        cmake_script.append(f"set(Qt{version[0]}Core_VERSION_MINOR {version[1]})")
        if ppdefs:
            ppdefines = f"target_compile_definitions({name}"
            for ppdef in ppdefs:
                ppdefines += f"\n\t INTERFACE {ppdef}"
            ppdefines += "\n)"
            cmake_script.append(ppdefines)
        if libs:
            link_libraries = f"target_link_libraries({name}"
            for library in libs:
                library = f'"{library}"' if library.startswith("-framework") else library
                link_libraries += f"\n\t INTERFACE {library}"
            link_libraries += "\n)"
            cmake_script.append(link_libraries)
        return "\n".join(cmake_script)

    def cmake_project_configuration(
        self,
        project: SargeProject,
        config: QtConfig,
        platform_info: PlatformInfo,
        configuration_type: ConfigurationType,
        deps: List[str],
    ) -> CMakeProjectConfiguration:
        """
        Gets CMAKE script for certain project
        """
        platform_dirs = {
            BuildPlatforms.WINDOWS: "msvc2022_64",
            BuildPlatforms.LINUX: "gcc_64",
            BuildPlatforms.MACOS: "clang_64",
            BuildPlatforms.EMSCRIPTEN: "wasm_64",
        }
        qt_dir = project.json_file.parent
        base_path = qt_dir / platform_dirs[platform_info.platform]

        all_include_dirs = []
        if config.include_dirs.has_value():
            for include_dir in config.include_dirs.get():
                if platform_info.platform in [BuildPlatforms.EMSCRIPTEN, BuildPlatforms.WINDOWS, BuildPlatforms.LINUX]:
                    all_include_dirs.append(
                        base_path / f"{self._get_sub_dir(configuration_type,platform_info)}" / include_dir
                    )
                else:
                    # macos doesnt have Debug/Release folders
                    all_include_dirs.append(base_path / include_dir)
        parser = self.get_qt_components(
            platform_info,
            configuration_type,
            base_path,
            config.extra_components.get() if config.extra_components.has_value() else [],
            config.system_libs.get() if config.system_libs.has_value() else [],
        )

        result = CMakeProjectConfiguration()

        if not parser:
            log_fatal(type(self), "Invalid PrlParser instance returned from get_qt_components")
            return result
        result.properties.extend(["AUTOMOC ON", "AUTORCC ON"])
        if platform_info.platform.is_emscripten:
            result.properties.append('AUTORCC_OPTIONS "--no-zstd"')
        link_libs = parser.libs
        link_libs.extend(deps)
        link_libs.extend(parser.system_libs)
        result.ppdefines = config.ppdefines.get() if config.ppdefines.has_value() else []
        result.include_dirs = all_include_dirs
        result.cmake_code = self._generate_cmake(
            project.build_profile.project.get().name.get(),
            qt_dir,
            configuration_type,
            link_libs,
            result.ppdefines,
            platform_info,
        )
        return result

    def _get_sub_dir(self, configuration_type: ConfigurationType, platform_info: PlatformInfo):
        """
        Returns the correct folder name with or without ASAN. Platform dependent.
        """
        sub_dir = "Debug" if configuration_type.is_debug else "Release"
        if platform_info.platform.is_windows:
            sub_dir = "Debug_no_asan" if configuration_type.is_debug else "Release"
            if configuration_type.has("with_asan"):
                sub_dir = "Debug"
        return sub_dir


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
