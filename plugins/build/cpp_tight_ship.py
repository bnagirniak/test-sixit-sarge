# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy

from dataclasses import dataclass, field
import subprocess
import sys
from typing import Dict, Any

from common.interfaces.build_plugin_interface import BuildPluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.build_manager import BuildManager
from common.types.enums import BuildCmdFlags, TargetType
from common.types.json_property import JsonProperty
from common.types.config_types import CppCompilerFlags, CppConfigurationVariants
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.exceptions import JsonConfigValueIssue
from helpers.cmake_file_generator import generate_cmake_file
from common.utils.log import log_info, log_time_info, log_error, reported_errors
from common.utils.compile_flags import detect_non_warning_flags, detect_warning_flags
from common.utils.system import get_ccache_info
from common.vars import HOST_IS_WINDOWS


class CppTightShipPlugin(BuildPluginInterface):
    """
    Provides basic SIXIT configuration for C++ GCC Linux
    """

    @dataclass
    class CppTightShipConfig(BasePluginConfig):
        """
        Derived target JSON setup for cpp-tight-ship

        Attributes:
           cmake (JsonProperty[bool]):
               Whether this target uses CMake as its build system.
               This property is final and cannot be overridden in derived targets.
           use_project_include_dirs (JsonProperty[bool]):
               If enabled, project include directories will be automatically added
               to the compiler include path.
           cpu_usage_percent (JsonProperty[str]):
               Optional CPU usage limit for the build process, expressed as a percentage.
               Used to throttle parallel compilation on heavily loaded systems.
           target_type (JsonProperty[TargetType]):
               Type of build target (e.g. executable, static library, shared library).
               This property is final and cannot be overridden.
           ccflags (JsonProperty[str]):
               Common compiler flags applied to both C and C++ compilation units
               for all configurations.
           cxxflags (JsonProperty[str]):
               Common compiler flags applied only to C++ compilation units
               for all configurations.
           warning_flags (JsonProperty[str]):
               Common compiler warning flags for all configurations.
           cflags (JsonProperty[str]):
               Common compiler flags applied only to C compilation units
               for all configurations.
           ldflags (JsonProperty[str]):
               Common linker flags applied to all link steps and configurations.
           shared_ldflags (JsonProperty[str]):
               Additional linker flags applied only when producing shared libraries.
           ppdefines (JsonProperty[str]):
               Preprocessor macro definitions passed to the compiler (e.g. -D flags),
               applied across all configurations.
           compiler_specific_flags (JsonProperty[CppCompilerFlags]):
               Compiler-specific flag overrides (e.g. GCC, Clang, MSVC),
               allowing fine-grained control per compiler family.
           compiler_specific_warning_flags (JsonProperty[CppCompilerFlags]):
               Compiler-specific warnings overrides (e.g. GCC, Clang, MSVC),
               allowing fine-grained control per compiler warnings family.
           linker_specific_flags (JsonProperty[CppCompilerFlags]):
               Linker-specific flag overrides, allowing customization of linker
               behavior per toolchain.
           variants (JsonProperty[CppConfigurationVariants]):
               Collection of configuration variants (e.g. Debug, Release, ASAN),
               each providing its own set of compiler and linker settings
        """

        cmake: JsonProperty[bool] = field(default_factory=lambda: JsonProperty[bool](is_final=True))
        use_project_include_dirs: JsonProperty[bool] = field(default_factory=lambda: JsonProperty[bool]())
        cpu_usage_percent: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        target_type: JsonProperty[TargetType] = field(default_factory=lambda: JsonProperty[TargetType](is_final=True))
        warning_flags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        ccflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        cxxflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        cflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        ldflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        shared_ldflags: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        ppdefines: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        compiler_specific_flags: JsonProperty[CppCompilerFlags] = field(
            default_factory=lambda: JsonProperty[CppCompilerFlags]()
        )
        compiler_specific_warning_flags: JsonProperty[CppCompilerFlags] = field(
            default_factory=lambda: JsonProperty[CppCompilerFlags]()
        )
        linker_specific_flags: JsonProperty[CppCompilerFlags] = field(
            default_factory=lambda: JsonProperty[CppCompilerFlags]()
        )
        variants: JsonProperty[CppConfigurationVariants] = field(
            default_factory=lambda: JsonProperty[CppConfigurationVariants]()
        )

        def _check_flags(self, flags, is_warning):
            if flags.has_value() and (
                wrong_flags := (
                    detect_non_warning_flags(flags.get()) if is_warning else detect_warning_flags(flags.get())
                )
            ):
                raise JsonConfigValueIssue(
                    f"CppConfiguration contains"
                    f" invalid {'warning' if is_warning else 'compiler'} flags: {' '.join(wrong_flags)}"
                )

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                raise JsonConfigValueIssue(f'{self.__class__.__name__} doesnt have "plugin-config" object')
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(
                plugin_config,
                [
                    ("cmake", bool),
                    ("ccflags", str),
                    ("cxxflags", str),
                    ("warning-flags", str),
                    ("cflags", str),
                    ("ldflags", str),
                    ("shared-ldflags", str),
                    ("cpu-usage-percent", str),
                    ("ppdefines", str),
                    ("variants", dict),
                    ("target-type", str),
                    ("compiler-specific-flags", dict),
                    ("compiler-specific-warning-flags", dict),
                    ("linker-specific-flags", dict),
                ],
            )
            self.validate_signature(plugin_config)

            self.use_project_include_dirs.value = plugin_config.get("use-project-include-dirs")
            self.cmake.value = plugin_config.get("cmake")
            self.cpu_usage_percent.value = plugin_config.get("cpu-usage-percent")
            self.ccflags.value = plugin_config.get("ccflags")
            self._check_flags(self.ccflags, False)
            self.cxxflags.value = plugin_config.get("cxxflags")
            self._check_flags(self.cxxflags, False)
            self.warning_flags.value = plugin_config.get("warning-flags")
            self._check_flags(self.warning_flags, True)
            self.cflags.value = plugin_config.get("cflags")
            self._check_flags(self.cflags, False)
            self.ldflags.value = plugin_config.get("ldflags")
            self._check_flags(self.ldflags, False)
            self.shared_ldflags.value = plugin_config.get("shared-ldflags")
            self._check_flags(self.shared_ldflags, False)
            self.ppdefines.value = plugin_config.get("ppdefines")
            self.target_type.value = (
                TargetType.from_str(plugin_config["target-type"]) if "target-type" in plugin_config else None
            )
            if "variants" in plugin_config:
                self.variants.value = CppConfigurationVariants().from_dict(plugin_config["variants"])
            if "compiler-specific-flags" in plugin_config:
                self.compiler_specific_flags.value = CppCompilerFlags().from_dict(
                    plugin_config["compiler-specific-flags"]
                )
                if self.compiler_specific_flags.has_value():
                    for flags in self.compiler_specific_flags.get().iter_flags():
                        self._check_flags(flags, False)
            if "compiler-specific-warning-flags" in plugin_config:
                self.compiler_specific_warning_flags.value = CppCompilerFlags().from_dict(
                    plugin_config["compiler-specific-warning-flags"]
                )
                if self.compiler_specific_warning_flags.has_value():
                    for flags in self.compiler_specific_warning_flags.get().iter_flags():
                        self._check_flags(flags, True)
            if "linker-specific-flags" in plugin_config:
                self.linker_specific_flags.value = CppCompilerFlags().from_dict(plugin_config["linker-specific-flags"])
                if self.linker_specific_flags.has_value():
                    for flags in self.linker_specific_flags.get().iter_flags():
                        self._check_flags(flags, False)
            return self

    @staticmethod
    def name():
        return "cpp-tight-ship"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "Base SIXIT C++ plugin enforces the flags to be consistent across configs",
            CppTightShipPlugin,
            CppTightShipPlugin.CppTightShipConfig,
        )

    def execute(self, build_info: BuildManager):
        """
        Performs the build process.
        """
        ccache_bin = get_ccache_info(build_info.cmd_flags, build_info.platform_info.platform, build_info.build_engine)
        # clear ccache stats
        if ccache_bin:
            log_info(f"{ccache_bin} -z:")
            sys.stdout.flush()
            subprocess.run([ccache_bin, "-z"])

        with log_time_info("cmake-configure"):
            if BuildCmdFlags.DEV_COMPILE not in build_info.cmd_flags:
                if BuildCmdFlags.CLEAN in build_info.cmd_flags:
                    build_info.clean_build_directory()
                generate_cmake_file(build_info)
            build_info.cmake_configure()
            build_info.pretty_print()
        if reported_errors() > 0:
            log_error(f"Detected {reported_errors()} error(s) during cmake generation, stop build process")
        with log_time_info("build"):
            if build_info.build_engine.is_gradle:
                build_info.gradle_build()
            else:
                build_info.cmake_build()

        # print ccache stats
        if ccache_bin:
            if HOST_IS_WINDOWS:
                log_info(f"{ccache_bin} --show-adv-stats")
                sys.stdout.flush()
                subprocess.run([ccache_bin, "--show-adv-stats"])
            else:
                log_info(f"{ccache_bin} -sv:")
                sys.stdout.flush()
                subprocess.run([ccache_bin, "-sv"])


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
