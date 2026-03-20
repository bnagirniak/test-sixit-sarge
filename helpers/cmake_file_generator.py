# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from datetime import datetime
import io
import os
import shutil
import time
import plistlib
import re

from pathlib import Path
from typing import Iterable, List, Tuple, Optional

from common.interfaces.build_plugin_interface import BuildManager
from common.types.config_types import CopySourceFile, SargeProject, SourceFile
from common.types.string_config_type import ConfigurationType
from common.types.enums import (
    BuildPlatforms,
    BuildCmdFlags,
    LogLevel,
    FileType,
    PluginType,
    TargetType,
    StageType,
)
from common.utils.log import accepts_log_level, log_debug, log_error, log_info, log_fatal
from common.utils.system import (
    BUILD_BIN_PATH_PLH,
    PlatformInfo,
    clean_directory,
    expand_config_path_string,
    find_files_with_extension,
    supports_android_emulator_tests,
    get_sarge_project_file,
)
from common.vars import HOST_IS_WINDOWS
from common.types.exceptions import CMakeGenerationIssue
from helpers.tests.unit_tests_manager import UnitTestsManager
from helpers.tests.unit_tests_runner import get_test_reference_files
from common.interfaces.cmake_plugin_interface import CMakePluginInterface


def get_cmake_lang_codes(source_info: List[SourceFile], platform: PlatformInfo, config: ConfigurationType):
    """
    Gets a list of CMake language codes for a CMake file according to the provided projects and dependencies.

    Arguments:
        source_info (List[SourceFile]): A list of SourceFile objects, where each object represents a source file
                                        and its associated metadata, including its type (e.g., C, C++, ASM, etc.).

    Returns:
        list[str]: A list of unique CMake language codes corresponding to the source file types found in source_info.
                   The order of language codes in the list is preserved based on their first appearance in source_info.
    """
    type_to_code = {
        FileType.CPP: "CXX",
        FileType.C: "C",
        FileType.ASM_MASM: "ASM_MASM",
        FileType.ASM: "ASM",
        FileType.OBJC: "OBJC",
        FileType.OBJCPP: "OBJCXX",
    }
    # C/CPP related flags set always
    result = set(["CXX", "C"])
    for sf in source_info:
        if sf.type.value and sf.type.get() in type_to_code:
            if not sf.match_setup(config, platform):
                continue
            type = sf.type.get()
            result.add(type_to_code[type])
            if type == FileType.ASM_MASM and platform.platform.is_macos:
                result.add("ASM")
    return sorted(result)


def generate_cmake_file(build_manager: BuildManager):  # cmake_file_path:Path):
    """
    Public helper function which performs generation of CMakeFile from BuildInfo

    Arguments:
        build_manager (BuildInfo): project build info to generate resulted cmake file
    """
    log_info("Generating CMake file", component_name="generate_cmake_file")
    if not build_manager.build_path.exists():
        build_manager.build_path.mkdir(parents=True)

    buffer = io.StringIO()
    cmg = _CMakeFileGenerator(buffer, build_manager)
    cmg.builder_header()
    cmg.use_bin_folder()
    # TBD: do we really need to have global compiler flags?
    cmg.compiler_options()
    cmg.linker_options()
    # Do we really need to set project defines globally?
    cmg.compiler_definitions()
    cmg.enable_msvc_asan_if_available(build_manager.root_project)
    # process external cmake list files
    cmg.add_cmake_dependencies()
    # process generated projects scripts (eg for QT)
    cmg.process_generated_targets()
    # if root project its cmake sarge target then simply add subdirectory with project cmake
    if build_manager.root_project.build_profile.project.get().get_config(
        "cpp-tight-ship", "cmake", build_manager.platform_info
    ):
        cmg.add_subdirectory(build_manager.root_project)
    else:
        for each in build_manager.dependencies.values():
            cmg.add_project_info(each)
        cmg.add_project_info(build_manager.root_project)
        cmg.copy_msvc_asan_dll_if_available(build_manager.root_project)
        cmg.add_test_targets()

    file = build_manager.build_path / "CMakeLists.txt"
    if file.exists():
        text = file.read_text(encoding="utf-8")
        if text == buffer.getvalue():
            log_info(f"File {file.as_posix()} is unchanged, don't overwrite it", component_name="generate_cmake_file")
            return
        # else:
        #     (build_manager.build_path / 'CMakeLists.txt.other').write_text(text, encoding='utf-8')

    file.write_text(buffer.getvalue(), encoding="utf-8")
    log_info(f"Generated {file.as_posix()}", component_name="generate_cmake_file")


class _CMakeFileGenerator:
    """
    Generates cmake code into specified output stream
    """

    _COPYRIGHT_AUTOGENERATED = [
        "#-----------------------------------------------------------------------------------------#",
        "#         Copyright (C) 2022-2024 Six Impossible Things Before Breakfast Limited.         #",
        "#                               All rights reserved.                                      #",
        "#                                                                                         #",
        "#                              Automatically generated file.                              #",
        "#                                                                                         #",
        "#                             Do not edit!!! Do not commit!!!                             #",
        "#-----------------------------------------------------------------------------------------#",
    ]

    def __init__(self, out: io.TextIOBase, build_manager: BuildManager, version: Tuple[int, int] = (3, 16)):
        self._out = out
        self._build_manager = build_manager
        self._version = version
        self._languages = get_cmake_lang_codes(
            build_manager.all_source_files, build_manager.platform_info, build_manager.configuration
        )
        self._languages.sort()  # to have always the same order
        self._added_targets = set()
        self._added_cmake_targets = set()
        self._generated_targets = dict()
        self._del_flags = dict()
        # to be used for items which should be copied on post build stage
        self._copy_targets: List[str] = []
        # TBD: CPP Tight Ship is responsible for that
        # quite hacky approach, since we need to detect when root project uses MT or MD flag
        # on Windows dependencies MUST use same flag. Its only for Windows and only for those two flags
        # contains a list to replace: MT -> MD or vice versa
        self._replace_flags = []

        self._msvc_asan_dir = None
        if build_manager.platform_info.platform.is_windows and build_manager.configuration.has("with_asan"):
            msvc_asan_files = build_manager.root_project.build_profile.project.get().get_config(
                "cpp-tight-ship", "variants/with_asan/asan_files", self._build_manager.platform_info
            )
            if msvc_asan_files is None:
                log_info("msvc_asan_files is missing, disabling ASAN")
                return

            for each in os.environ["PATH"].split(os.pathsep):
                if (Path(each) / msvc_asan_files[0]).exists():
                    self._msvc_asan_dir = Path(each)
                    log_info(f"{msvc_asan_files[0]} found in PATH, enabling ASAN")
                    break
            else:
                log_info(f"{msvc_asan_files[0]} not found in PATH, disabling ASAN")
                is_official = (
                    StageType.DEPLOY not in self._build_manager.cmd_flags
                    and BuildCmdFlags.UNOFFICIAL not in self._build_manager.cmd_flags
                )
                if is_official:
                    log_fatal(
                        CMakeGenerationIssue,
                        f"ASAN {msvc_asan_files[0]} not found in PATH, on official build, something is broken",
                    )

    def _add_block_separator(self, block_name: str):
        """
        Adds comment with block name and separator
        """
        self._write_line(("#" * 50))
        for line in block_name.splitlines():
            self._write_line(f"#\t{line}")
        self._write_line(("#" * 50))

    def _write(self, text: str):
        """
        Just writes text
        """
        self._out.write(text)

    def _write_array(self, array: Iterable[str], sep=""):
        """
        Writes iterable strings with specified separator (if specified)
        """
        for i, element in enumerate(array):
            if i > 0:
                self._write(sep)
            self._write(element)

    def _eol(self):
        """Writes end of line"""
        self._write("\n")

    def _write_line(self, text: str):
        """
        Write one string and adds end of line
        """
        self._write(text)
        self._eol()

    def _write_lines(self, lines: Iterable[str]):
        """
        Writes lines from iterable
        """
        for line in lines:
            self._write_line(line)

    def builder_header(self):
        """
        Comments with information about the builder
        """
        self._write_lines(self._COPYRIGHT_AUTOGENERATED)
        self._eol()
        self._add_block_separator("Global Project Settings")
        self._write_line(f"# platform={self._build_manager.platform_info.platform.value}")
        self._write_line(f"# machine={self._build_manager.platform_info.architecture.value}")
        self._write_line(f"# config={self._build_manager.configuration.value}")
        self._eol()
        self._write_line(f"project({self._build_manager.root_project.build_profile.project.get().name.get()})")
        self._write_line(f"cmake_minimum_required(VERSION {self._version[0]}.{self._version[1]})")
        self._write_lines((f"enable_language({lang})" for lang in self._languages))
        self._eol()
        self._write_line("if(CMAKE_CONFIGURATION_TYPES)")
        self._write_line(
            f'set(CMAKE_CONFIGURATION_TYPES "{self._build_manager.configuration.value.capitalize()}" '
            f'CACHE STRING "Single config only" FORCE)'
        )
        self._write_line("endif()")
        self._eol()
        # Gradle can override basic out directories to omit potential issues enforce correct values usage
        if self._build_manager.build_engine.is_gradle:
            build_path = os.path.normpath(self._build_manager.build_path.as_posix()).replace("\\", "/")
            self._write_line(f'set(CMAKE_BINARY_DIR "{build_path}")')
            self._write_line(f'set(CMAKE_CURRENT_BINARY_DIR "{build_path}")')
        if self._build_manager.platform_info.platform.is_android and supports_android_emulator_tests():
            self._add_block_separator("Android tools, SDK, NDK - everything we need to create app package")
            bin_ext, bat_ext = (".exe", ".bat") if HOST_IS_WINDOWS else ("", "")
            # Android.jar for build unit tests native action wrapper
            self._write_line('set(ANDROID_HOME  "$ENV{ANDROID_HOME}")')
            self._write_line('file(GLOB ANDROID_PLATFORM_VERSIONS "${ANDROID_HOME}/platforms/*")')
            self._write_line("list(POP_BACK ANDROID_PLATFORM_VERSIONS ANDROID_PLATFORMS_LATEST)")
            # Build tools for android: ANDROID_HOME is required
            self._write_line('file(GLOB ANDROID_BUILD_TOOLS_VERSIONS "${ANDROID_HOME}/build-tools/*")')
            self._write_line("list(POP_BACK ANDROID_BUILD_TOOLS_VERSIONS ANDROID_BUILD_TOOLS_LATEST)")
            self._write_line('set(ANDROID_JAR "${ANDROID_PLATFORMS_LATEST}/android.jar")')
            self._write_line(f'set(AAPT "${{ANDROID_BUILD_TOOLS_LATEST}}/aapt2{bin_ext}")')
            self._write_line(f'set(ZIPALIGN "${{ANDROID_BUILD_TOOLS_LATEST}}/zipalign{bin_ext}")')
            self._write_line(f'set(APKSIGNER "${{ANDROID_BUILD_TOOLS_LATEST}}/apksigner{bat_ext}")')
            self._write_line(f'set(KEYTOOL "$ENV{{JAVA_HOME}}/bin/keytool{bin_ext}")')
        self._eol()
        self._add_block_separator("Global system, platform information")
        self._write_line('message(STATUS "CMAKE_SYSTEM_PROCESSOR: ${CMAKE_SYSTEM_PROCESSOR}")')
        for each in self._languages:
            self._write_line(f'message(STATUS "CMAKE_{each}_PLATFORM_ID: ${{CMAKE_{each}_PLATFORM_ID}}")')
            self._write_line(f'message(STATUS "CMAKE_{each}_COMPILER_ID: ${{CMAKE_{each}_COMPILER_ID}}")')
        self._eol()
        if accepts_log_level(LogLevel.DEBUG):
            self._write_line("#Enable cmake trace mode for debugging")
            self._write_line("set(CMAKE_VERBOSE_MAKEFILE ON)")
        self._eol()

    def use_bin_folder(self):
        """
        Use lib/bin folders for output when using ninja, adjust to match the native builder
        """
        self._add_block_separator("Directories (output, source etc) configuration")
        self._write_line(f"set(SIXIT_TRUNK_SOURCE_DIR {self._build_manager.repo_root_path.absolute().as_posix()})")
        self._write_line("set(CMAKE_INCLUDE_CURRENT_DIR ON)")
        if self._build_manager.build_engine.is_ninja and self._build_manager.platform_info.platform in [
            BuildPlatforms.WINDOWS,
            BuildPlatforms.MACOS,
            BuildPlatforms.IOS,
        ]:
            conf = self.configuration_name.capitalize()
            self._write_line(f'set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${{CMAKE_CURRENT_BINARY_DIR}}/bin/{conf}")')
            self._write_line(f'set(CMAKE_LIBRARY_OUTPUT_DIRECTORY "${{CMAKE_CURRENT_BINARY_DIR}}/lib/{conf}")')
            self._write_line(f'set(CMAKE_ARCHIVE_OUTPUT_DIRECTORY "${{CMAKE_CURRENT_BINARY_DIR}}/lib/{conf}")')
        else:
            self._write_line('set(CMAKE_RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/bin")')
            self._write_line('set(CMAKE_LIBRARY_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/lib")')
            self._write_line('set(CMAKE_ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/lib")')

        if accepts_log_level(LogLevel.DEBUG):
            self._write_line('message("Runtime Output Directory: ${CMAKE_RUNTIME_OUTPUT_DIRECTORY}")')
            self._write_line('message("Library Output Directory: ${CMAKE_LIBRARY_OUTPUT_DIRECTORY}")')
            self._write_line('message("Archive Output Directory: ${CMAKE_ARCHIVE_OUTPUT_DIRECTORY}")')

        if self._build_manager.platform_info.platform.is_macos:
            self._write_line('set(CMAKE_OSX_DEPLOYMENT_TARGET "10.15")')
        elif self._build_manager.platform_info.platform.is_ios:
            self._write_line('set(CMAKE_OSX_DEPLOYMENT_TARGET "13")')
        self._eol()

    def _max_compiler_version_flag(self, project: SargeProject):
        """
        Parses settings flags and gets maximum compiler verion, or none for it
        """
        flags = ""
        for cfg in ["ccflags", "cxxflags"]:
            flag = project.build_profile.project.get().get_config(
                "cpp-tight-ship", cfg, self._build_manager.platform_info
            )
            if flag:
                flags += " " + flag
        cpp_std_versions = {"C++23": 23, "C++20": 20, "C++17": 17, "C++14": 14, "C++11": 11}
        versions = set(
            [value for flag in flags.split() for key, value in cpp_std_versions.items() if key in flag.upper()]
        )
        return f"{max(versions)}" if versions else None

    def get_cpp_variants_names(self) -> List[str]:
        """
        Gets actual cpp variant names or empty list
        """
        if variants := self._build_manager.root_project.build_profile.project.get().get_config(
            "cpp-tight-ship", "variants", self._build_manager.platform_info
        ):
            return variants.get_variants_names()
        return []

    def compiler_options(self):
        """
        Writes cmake code necessary to set specified compiler flags
        """
        self._add_block_separator("Common (toplevel) compiler configurations")

        def collect_del_flags(cfg_info: List[str]):
            for cfg in cfg_info:
                flags = self._build_manager.root_project.build_profile.project.get().get_config(
                    "cpp-tight-ship", cfg, self._build_manager.platform_info
                )
                if flags:
                    self._del_flags.setdefault(cfg, "")
                    self._del_flags[cfg] += (" " if self._del_flags[cfg] else "") + flags

        def set_flags(name: str, cfg_info: List[str]):
            all_flags = ""
            for cfg in cfg_info:
                flags = self._build_manager.root_project.build_profile.project.get().get_config(
                    "cpp-tight-ship", cfg, self._build_manager.platform_info
                )
                if self._build_manager.platform_info.platform.is_windows and flags:
                    if any("/MT" in flag for flag in flags.split()):
                        self._replace_flags.append(("/MD", "/MT"))
                    elif any("/MD" in flag for flag in flags.split()):
                        self._replace_flags.append(("/MT", "/MD"))
                if flags:
                    all_flags += " " + flags
            if not all_flags:
                return
            self._write_line(f'set({name} "{all_flags}")')
            self._eol()

        variants = self.get_cpp_variants_names()
        if "C" in self._languages:
            set_flags("CMAKE_C_FLAGS", ["cflags", "ccflags"])
            collect_del_flags(["del-cflags", "del-ccflags"])
            if variants:
                set_flags(
                    f"CMAKE_C_FLAGS_{self.configuration_name.upper()}",
                    [f"variants/{name}/ccflags" for name in variants if self._build_manager.configuration.has(name)],
                )

        if "CXX" in self._languages:
            set_flags("CMAKE_CXX_FLAGS", ["ccflags", "cxxflags"])
            collect_del_flags(["del-ccflags", "del-cxxflags"])
            if variants:
                set_flags(
                    f"CMAKE_CXX_FLAGS_{self.configuration_name.upper()}",
                    [f"variants/{name}/ccflags" for name in variants if self._build_manager.configuration.has(name)],
                )
        # currently we use Obj-C++ equal as C++
        # because Xcode generator uses C++ flags and not this Obj-C++ ones
        # but ninja generator uses these
        if "OBJCXX" in self._languages:
            set_flags("CMAKE_OBJCXX_FLAGS", ["ccflags", "cxxflags"])
            collect_del_flags(["del-ccflags", "del-cxxflags"])
            if variants:
                set_flags(
                    f"CMAKE_OBJCXX_FLAGS_{self.configuration_name.upper()}",
                    [f"variants/{name}/ccflags" for name in variants if self._build_manager.configuration.has(name)],
                )
            if version := self._max_compiler_version_flag(self._build_manager.root_project):
                self._write(f"set(CMAKE_OBJCXX_STANDARD {version})")
        self._eol()

    def linker_options(self):
        """
        Writes cmake code necessary to set specified linker flags
        """
        self._add_block_separator("Global linker options")
        # this are the default flags for the incremental linker on windows, remove them
        if self._build_manager.configuration.is_release:
            self._write_line(
                f'string(REPLACE "/INCREMENTAL:NO" "" CMAKE_EXE_LINKER_FLAGS_{self.configuration_name.upper()} '
                f'"${{CMAKE_EXE_LINKER_FLAGS_RELEASE}}")'
            )
            self._write_line(
                f'string(REPLACE "/INCREMENTAL:NO" "" CMAKE_SHARED_LINKER_FLAGS_{self.configuration_name.upper()} '
                f'"${{CMAKE_SHARED_LINKER_FLAGS_RELEASE}}")'
            )
        else:
            self._write_line(
                f'string(REPLACE "/INCREMENTAL" "" CMAKE_EXE_LINKER_FLAGS_{self.configuration_name.upper()} '
                f'"${{CMAKE_EXE_LINKER_FLAGS_DEBUG}}")'
            )
            self._write_line(
                f'string(REPLACE "/INCREMENTAL" "" CMAKE_SHARED_LINKER_FLAGS_{self.configuration_name.upper()} '
                f'"${{CMAKE_SHARED_LINKER_FLAGS_DEBUG}}")'
            )

        # RPATH SETUP, do we really need it? to be verified
        # Test: do we realy need to specify rpath options for linux and osx?
        if self._build_manager.platform_info.platform.is_linux or self._build_manager.platform_info.platform.is_macos:
            if self._build_manager.platform_info.platform.is_linux:
                # Set rpath globally for all targets
                self._write_line('set(CMAKE_INSTALL_RPATH "$ORIGIN")')
            else:
                # Set rpath globally for all targets (use @executable_path for macOS)
                self._write_line('set(CMAKE_INSTALL_RPATH "@executable_path")')
            # Optionally, ensure that the RPATH is not stripped when installing the binaries
            self._write_line("set(CMAKE_BUILD_WITH_INSTALL_RPATH TRUE)")

        if self._build_manager.platform_info.platform.is_android:
            flags = self._build_manager.root_project.build_profile.project.get().get_config(
                "cpp-tight-ship", "shared_ldflags", self._build_manager.platform_info
            )
            if flags:
                flags = [" ".join(part for part in item.split() if not part.startswith("-l")) for item in flags.split()]
                flags = [flag for flag in flags if flag.strip() != ""]
                if len(flags):
                    self._write('set(CMAKE_SHARED_LINKER_FLAGS "')
                    self._write_array(flags, sep=" ")
                    self._write('")')
        self._eol()

    def _ppdefines(self, project: SargeProject):
        defines = []
        val = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "ppdefines", self._build_manager.platform_info
        )
        if val:
            defines.extend(val.split())  # split on any whitespace
        for name in self.get_cpp_variants_names():
            if self._build_manager.configuration.has(name):
                val = project.build_profile.project.get().get_config(
                    "cpp-tight-ship", f"variants/{name}/ppdefines", self._build_manager.platform_info
                )
                if val:
                    defines.extend(val.split())

        # selecting defines which aren't marked to remove (started from '~')
        defines = [d for d in defines if not d.startswith("~") and f"~{d}" not in defines]
        return defines

    def compiler_definitions(self):
        """
        Set target preprocessor definitions
        """
        if ppdefines := self._ppdefines(self._build_manager.root_project):
            self._write_line("add_compile_definitions(")
            for d in ppdefines:
                self._write_line(f"\t{d}")
            self._write_line(")")
            self._eol()

    def target_compiler_definitions(self, project: SargeProject, target_type: TargetType):
        """
        Set target preprocessor definitions per target as PUBLIC
        """
        ppdefines = self._ppdefines(project)
        # check if any generated cmake code must be used as well
        for dep in self.list_generated_dependencies(project):
            if dep not in self._generated_targets:
                continue
            ppdefines.extend(self._generated_targets[dep].ppdefines)
        if ppdefines:
            self._write_line(
                f"target_compile_definitions({project.build_profile.project.get().name.get()} "
                f'{"INTERFACE" if target_type.is_header_lib or target_type.is_import_lib else "PUBLIC"}'
            )
            for each in ppdefines:
                self._write_line(f"\t{each}")
            self._write_line(")")
            self._eol()

    def copy_file_but_not_overrite(self, src_file: Path, dst_path: Path, copy_info: CopySourceFile):

        # Read file content
        file_content = src_file.read_text(encoding="utf-8")

        # Perform the replacement
        if copy_info.replace.has_value() and len(copy_info.replace.get()):
            for rt in copy_info.replace.get():
                log_debug(f'File "{src_file.as_posix()}": replace "{rt.replace_from.get()}" to "{rt.replace_to.get()}"')
                file_content = file_content.replace(rt.replace_from.get(), rt.replace_to.get())

        # don't overwrite if identical, so we don't trigger a rebuild
        if dst_path.exists():
            dst_content = dst_path.read_text(encoding="utf-8")
            if dst_content == file_content:
                log_info(f"File unchanged, don't overwrite {dst_path.as_posix()}")
                return

        # Write updated content to file
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        log_info(f"Write file {dst_path.as_posix()}")
        dst_path.write_text(file_content, encoding="utf-8")

    def process_copy_file(self, project: SargeProject, copy_info: CopySourceFile):
        """
        Process copy info file
        """
        # For now just copy src to dst
        if not copy_info.src.has_value() or not copy_info.dst.has_value():
            return None
        dst_path = Path(
            expand_config_path_string(
                copy_info.dst.get().as_posix(),
                self._build_manager.root_project_path,
                self._build_manager.configuration,
                self._build_manager.platform_info,
            )
        )
        is_bin = BUILD_BIN_PATH_PLH in copy_info.dst.get().as_posix()
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        src_path = Path(
            expand_config_path_string(
                copy_info.src.get().as_posix(),
                self._build_manager.root_project_path,
                self._build_manager.configuration,
                self._build_manager.platform_info,
            )
        )
        if not src_path.exists():
            src_path = Path(
                expand_config_path_string(
                    copy_info.src.get().as_posix(),
                    project.json_file.parent,
                    self._build_manager.configuration,
                    self._build_manager.platform_info,
                )
            )
            if not src_path.exists():
                log_fatal(
                    CMakeGenerationIssue,
                    f"For project {project.build_profile.project.get().name.get()} cannot"
                    f" find copy-file src '{copy_info.src.get().as_posix()}'",
                )
                return None
        if src_path.is_file():
            has_replace = copy_info.replace.has_value() and len(copy_info.replace.get())
            if (
                is_bin and not has_replace
            ):  # bin files may be binaries or text files, just in case, don't try to read as text
                shutil.copy2(src_path, dst_path)
            else:
                self.copy_file_but_not_overrite(src_path, dst_path, copy_info)

        else:
            clean_directory(dst_path)
            shutil.copytree(src_path, dst_path, symlinks=True, copy_function=shutil.copy2)
        log_debug(f"Copied: {src_path.as_posix()} to {dst_path.as_posix()}")
        # return dst Path only for copied source files (skip for binaries and directories)
        if (
            dst_path.is_file()
            and dst_path.suffix
            and dst_path.suffix.lower() in [".c", ".h", ".cpp", ".hpp", ".cxx", ".hxx", ".m", ".mm", ".asm", ".s"]
        ):
            return dst_path
        return None

    def process_resource_copy(self, project: SargeProject, copy_info: CopySourceFile):
        """
        Process copy info file
        """
        # For now just copy src to dst
        if not copy_info.src.has_value():
            return None

        src_path = Path(
            expand_config_path_string(
                copy_info.src.get().as_posix(),
                self._build_manager.root_project_path,
                self._build_manager.configuration,
                self._build_manager.platform_info,
            )
        )
        if not src_path.exists():
            src_path = Path(
                expand_config_path_string(
                    copy_info.src.get().as_posix(),
                    project.json_file.parent,
                    self._build_manager.configuration,
                    self._build_manager.platform_info,
                )
            )
            if not src_path.exists():
                log_fatal(
                    CMakeGenerationIssue,
                    f"For project {project.build_profile.project.get().name.get()} cannot"
                    f" find copy-file src '{copy_info.src.get().as_posix()}'",
                )
                return None
        if copy_info.do_copy.has_value() and not copy_info.do_copy.get():
            return src_path

        dst_path = self._build_manager.bin_build_path
        if copy_info.dst.has_value():
            dst_path = Path(
                expand_config_path_string(
                    copy_info.dst.get().as_posix(),
                    self._build_manager.root_project_path,
                    self._build_manager.configuration,
                    self._build_manager.platform_info,
                )
            )
        if src_path.is_dir():
            clean_directory(dst_path)
            shutil.copytree(src_path, dst_path, symlinks=True, copy_function=shutil.copy2)
            log_debug(f"Copied folder: {src_path.as_posix()} to {dst_path.as_posix()}")
        elif src_path.is_file():
            dst_path.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dst_path)
            if dst_path.is_dir():
                dst_path = dst_path / src_path.name
            log_debug(f"Copied file: {src_path.as_posix()} to {dst_path.as_posix()}")
        else:
            log_error(f"Copy files error, source is neither a file nor a folder: {src_path.as_posix()}")

        return dst_path

    def _is_valid_import_project(self, project: SargeProject):
        """
        Checks if source file in project are not compilable (a, lib, so, dll, h)
        """
        return all(ext.is_library_file or ext.is_h for ext in project.build_profile.list_source_types())

    def add_precompiled_headers(self, project: SargeProject):
        """
        Adds precompiled file headers for particular project
        """
        name = project.build_profile.project.get().name.get()
        if not project.build_profile.source_files.has_value():
            return
        pch_files = set()
        root_deps = self._build_manager.get_dependencies_jsons_for_project(self._build_manager.root_project.json_file)
        for source_files in project.build_profile.source_files.get():
            if (
                not source_files.match_setup(self._build_manager.configuration, self._build_manager.platform_info)
                or not source_files.type.get().is_pch
            ):
                continue
            if not source_files.match_root_dependencies(root_deps):
                continue
            # assume its simple list of files (no dirs, * or anything else)
            pch_files.update([(project.json_file.parent / file).as_posix() for file in source_files.files.get()])
        if len(pch_files) == 0:
            return
        self._write_line(f"target_precompile_headers({name} PRIVATE")
        for pch in sorted(pch_files):
            self._write_line(f"\t {pch}")
        self._write_line(")")

    def add_target(self, project: SargeProject, target_type: TargetType):
        """
        Adds target command
        """
        root_deps = self._build_manager.get_dependencies_jsons_for_project(self._build_manager.root_project.json_file)
        sources: List[SourceFile] = []
        resources: List[SourceFile] = []
        if project.build_profile.source_files.has_value():
            for each in project.build_profile.source_files.get():
                if not each.match_root_dependencies(root_deps):
                    continue
                if each.match_setup(self._build_manager.configuration, self._build_manager.platform_info):
                    if each.type.has_value() and each.type.get().is_pch:
                        continue
                    if each.type.has_value() and each.type.get().is_resource:
                        resources.append(each)
                    else:
                        sources.append(each)

        name = project.build_profile.project.get().name.get()
        if target_type.is_import_lib:
            if not self._is_valid_import_project(project):
                raise CMakeGenerationIssue(
                    f"Project {name} is configured as import library but contains source files which "
                    f"should be compiled. Accepted types are: a, so, dll, lib and h"
                )
            tp = "SHARED" if any(ext.is_shared_lib for ext in project.build_profile.list_source_types()) else "STATIC"
            self._write_line(f"add_library({name} {tp} IMPORTED)")
            for source_files in sources:
                if source_files.copy_files.has_value() and len(source_files.copy_files.get()):
                    for cp in source_files.copy_files.get():
                        self.process_copy_file(project, cp)
            return
        elif target_type.is_header_lib:
            self._write_line(f"add_library({name} INTERFACE")
            # dont add files but lets see if commethign should be copied
            for source_files in sources:
                if not source_files.type.get().is_h:
                    continue
                if source_files.copy_files.has_value() and len(source_files.copy_files.get()):
                    for cp in source_files.copy_files.get():
                        self.process_copy_file(project, cp)
            if self._version < (3, 19):
                # cmake less than 3.19 does not support the list of sources
                # in interface libraries. But it may be useful to list them
                # so that we can see a list of headers for header-only library
                self._write_line(")")
                return
        elif target_type.is_executable:
            self._write_line(f"add_executable({name}")
        else:
            self._write_line(f'add_library({name} {"STATIC" if target_type.is_static_lib else "SHARED"}')

        project_dir = project.json_file.parent
        # helpers which writes files info and omits duplicates
        added_files = list()  # to have always the same order

        def add_file_info(name: Path):
            if (file_path := name.absolute().as_posix()) not in added_files:
                self._write_line(f"\t{file_path}")
                added_files.append(file_path)

        def add_files_info_from_dir(path: Path, type_value):
            files = list(find_files_with_extension(path, type_value))
            files.sort()  # to have always the same order
            for name in files:
                add_file_info(name)

        # process files
        for source_files in sources:
            files_list = []
            if source_files.copy_files.has_value() and len(source_files.copy_files.get()):
                for cp in source_files.copy_files.get():
                    result = self.process_copy_file(project, cp)
                    if result and result.exists():
                        files_list.append(result)
            if source_files.files.has_value() and len(source_files.files.get()):
                # if not source_files.type.has_value() or not source_files.type.get().is_resource:
                files_list.extend(source_files.files.get())
            elif not source_files.copy_files.has_value():  # no files then just find all for such type
                add_files_info_from_dir(project_dir.absolute(), source_files.type.get().value)

            files_list.sort()
            for file_name in files_list:
                if file_name.stem == "*":
                    file_name = file_name.parent
                if not file_name.is_absolute() or not file_name.exists():
                    file_name = project_dir / file_name
                if not file_name.exists():
                    log_error(f"Cannot find file {(project_dir / file_name).as_posix()}. Skip it.")
                    continue
                if file_name.is_dir():
                    add_files_info_from_dir(file_name, source_files.type.get().value)
                else:
                    add_file_info(file_name)

        self._write_line(")")

        if self._build_manager.platform_info.platform == BuildPlatforms.WINDOWS:
            added_asm_files = [
                f for f in added_files if f.endswith(FileType.ASM.value) or f.endswith(FileType.ASM_MASM.value)
            ]
            if len(added_asm_files) > 0:
                self._write_line("set_source_files_properties(")
                for asm_file_path in added_asm_files:
                    self._write_line(f"\t{asm_file_path}")
                self._write_line("\tPROPERTIES LANGUAGE ASM_MASM")
                self._write_line(")")

        if target_type.is_executable:
            if self._build_manager.platform_info.platform.is_ios:
                self.add_target_ios_attributes(project)
            elif self._build_manager.platform_info.platform.is_macos:
                self.add_target_osx_attributes(project)

        for source_files in resources:
            files_list = []
            if source_files.copy_files.has_value() and len(source_files.copy_files.get()):
                for cp in source_files.copy_files.get():
                    result = self.process_resource_copy(project, cp)

                    # mb: TODO review if we need to add on other platforms
                    if result and self._build_manager.platform_info.platform in [
                        BuildPlatforms.MACOS,
                        BuildPlatforms.IOS,
                    ]:
                        self._write_line(f"target_sources({name} PRIVATE {result.resolve().as_posix()})")
                        self._write_line(
                            f"set_source_files_properties({result.resolve().as_posix()} PROPERTIES "
                            f'MACOSX_PACKAGE_LOCATION "{cp.package.get() if cp.package.has_value() else ""}")'
                        )

        self._eol()

    def update_bundle_version(self, info_plist):
        """
        Updated info.plist file with unique bundle id
        """
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        # Set uniqye Bundle ID for current build
        # Read the plist file
        info_plist = self._build_manager.build_path / info_plist
        with open(info_plist.as_posix(), "rb") as plist_file:
            plist_data = plistlib.load(plist_file)
        # Set the CFBundleVersion to the timestamp
        plist_data["CFBundleVersion"] = timestamp
        # Write the updated plist back to the file
        with open(info_plist.as_posix(), "wb") as plist_file:
            plistlib.dump(plist_data, plist_file)

    def add_target_osx_attributes(self, project: SargeProject):
        """
        Adds target attributes for building app for MAC AppStore
        """
        archiver = self._build_manager.get_osxapp_archiver()
        if not archiver:
            return
        bundle_id = archiver.extra_config(self._build_manager, "bundle_name")
        if not bundle_id:
            return
        name = project.build_profile.project.get().name.get()
        self._add_block_separator(f"XCODE attributes for executable OSX project {name}")
        self._write_line(f"set_target_properties( {name} PROPERTIES")
        # Hack to omit creation of Debug/Release at the end of path
        self._write_line(
            f"\t RUNTIME_OUTPUT_DIRECTORY_DEBUG {self._build_manager.bin_build_path / bundle_id / 'Contents/MacOS/'}"
        )
        self._write_line(
            f"\t RUNTIME_OUTPUT_DIRECTORY_RELEASE {self._build_manager.bin_build_path / bundle_id / 'Contents/MacOS/'}"
        )
        self._write_line(")")
        self._eol()

    def add_target_ios_attributes(self, project: SargeProject):
        """
        Adds target attributes for building app for AppStore
        """
        archiver = self._build_manager.get_iosapp_archiver()
        if not archiver:
            return
        config = archiver.extra_config(self._build_manager)
        if not config:
            return
        name = project.build_profile.project.get().name.get()
        self._add_block_separator(f"XCODE attributes for executable IOS project {name}")
        self._write_line("set(CMAKE_MACOSX_BUNDLE YES)")
        self._write_line(f"set_target_properties( {name} PROPERTIES")
        self._write_line(f"\tXCODE_ATTRIBUTE_PRODUCT_BUNDLE_IDENTIFIER {config.bundle_id.get()}")
        self._write_line("\tMACOSX_BUNDLE 1")
        if config.plist_file.has_value():
            copy_info = CopySourceFile()
            copy_info.src.value = Path(project.json_file.parent / config.plist_file.get())
            copy_info.dst.value = Path(f"{{SARGE_BUILD_PATH}}/{Path(config.plist_file.get()).name}")
            self.process_copy_file(project, copy_info)
            self.update_bundle_version(Path(config.plist_file.get()).name)
            plist_file = self._build_manager.build_path / Path(config.plist_file.get()).name
            self._write_line(f'\tMACOSX_BUNDLE_INFO_PLIST "{plist_file.absolute().as_posix()}"')
        self._write_line('\tMACOSX_BUNDLE_SHORT_VERSION_STRING "1.0"')
        self._write_line('\tMACOSX_BUNDLE_BUNDLE_VERSION "1"')
        self._write_line('\tXCODE_ATTRIBUTE_SUPPORTED_PLATFORMS "iphoneos iphonesimulator"')
        self._write_line("\tXCODE_ATTRIBUTE_IPHONEOS_DEPLOYMENT_TARGET 13.0")
        self._write_line("\tXCODE_ATTRIBUTE_CLANG_ENABLE_OBJC_ARC YES")
        self._write_line('\tXCODE_ATTRIBUTE_TARGETED_DEVICE_FAMILY "1,2"')
        self._write_line("\tXCODE_ATTRIBUTE_USE_HEADERMAP YES")
        self._write_line("\tXCODE_ATTRIBUTE_COMBINE_HIDPI_IMAGES NO")
        self._write_line('\tXCODE_ATTRIBUTE_OTHER_LDFLAGS ""')
        self._write_line('\tXCODE_ATTRIBUTE_INSTALL_PATH "$(LOCAL_APPS_DIR)"')
        self._write_line("\tXCODE_ATTRIBUTE_SKIP_INSTALL NO")
        if config.sign_id.has_value():
            self._write_line('\tXCODE_ATTRIBUTE_CODE_SIGNING_ALLOWED  "NO"')
            self._write_line('\tXCODE_ATTRIBUTE_SIGNING_STYLE "Manual"')
            self._write_line(f'\tXCODE_ATTRIBUTE_CODE_SIGN_IDENTITY  "{config.sign_id.get()}"')
        if config.profile.has_value():
            self._write_line(f'\tXCODE_ATTRIBUTE_PROVISIONING_PROFILE_SPECIFIER "{config.profile.get()}"')
        if config.dev_team.has_value():
            self._write_line(f'\tXCODE_ATTRIBUTE_DEVELOPMENT_TEAM "{config.dev_team.get()}"')
        if config.icon_name.has_value():
            self._write_line(f'\tXCODE_ATTRIBUTE_ASSETCATALOG_COMPILER_APPICON_NAME "{config.icon_name.get()}"')
        if config.xcode_scheme.has_value():
            self._write_line(f'\tXCODE_SCHEME "{config.xcode_scheme.get()}"')
            if self._build_manager.configuration.is_debug:
                self._write_line("\tXCODE_SCHEME_UNDEFINED_BEHAVIOUR_SANITIZER ON")
                self._write_line("\tXCODE_GENERATE_SCHEME ON")
        self._write_line(")")
        self._eol()

    def include_directories(self, project: SargeProject, access: Optional[str] = None):
        """
        Adds target include directories
        """
        name = project.build_profile.project.get().name.get()
        dirs: set[Path] = set()
        # helper which iterates over parents and adds them to dirs list

        def add_parents(start_dir: Path, end_parent_name: str):
            party_path = start_dir.absolute().as_posix()
            while party_path:
                if os.path.basename(party_path) == end_parent_name:
                    break
                dirs.add(Path(party_path))
                party_path = os.path.dirname(party_path)

        ####################
        # add basic paths
        dirs.add(project.json_file.parent.absolute())
        # if project has any generated dependency we must use their include dirs too
        # for dep in self.list_generated_dependencies(project):
        for dep in self._generated_targets.values():
            # if dep not in self._generated_targets:
            #    continue
            dirs.update(dep.include_dirs)
        if (project.json_file.parent / "include").exists():
            dirs.add((project.json_file.parent / "include").absolute())
        elif "/3rdparty/" in project.json_file.parent.absolute().as_posix():
            add_parents(project.json_file.parent.absolute(), "3rdparty")
        if not access:
            access = "PUBLIC" if "/3rdparty/" in project.json_file.parent.absolute().as_posix() else "PRIVATE"
        self._write_line(f"target_include_directories({name} {access}")
        # Add also deps projects dirs
        if project.build_profile.dependencies.has_value():
            for dep in project.build_profile.dependencies.get():
                dirs.add((self._build_manager.repo_root_path / dep.name.get()).absolute())
                if (self._build_manager.repo_root_path / dep.name.get() / "include").exists():
                    dirs.add((self._build_manager.repo_root_path / dep.name.get() / "include").absolute())
        # added as private dirs which has headers
        if project.build_profile.source_files.has_value() and len(project.build_profile.source_files.get()):
            root_deps = self._build_manager.get_dependencies_jsons_for_project(
                self._build_manager.root_project.json_file
            )
            for source in project.build_profile.source_files.get():
                if not source.files.has_value() or not source.type.has_value() or not source.type.get().is_h:
                    continue
                if not source.match_setup(self._build_manager.configuration, self._build_manager.platform_info):
                    continue
                elif not source.match_root_dependencies(root_deps):
                    continue
                for file in source.files.get():
                    if file.stem in ["*", "."]:
                        add_parents((project.json_file.parent / file.parent).absolute(), project.json_file.parent.name)
                    else:
                        dirs.update(
                            [(project.json_file.parent / file.parent).absolute() for file in source.files.get()]
                        )
        # we want to use ALL directories for projects
        use_project_dirs = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "use_project_include_dirs", self._build_manager.platform_info
        )
        if not use_project_dirs:
            dirs = {p for p in dirs if "3rdparty" in str(p)}
        dirs.add(self._build_manager.build_path.absolute())
        dirs.add(self._build_manager.repo_root_path.absolute())

        dir_list = sorted(dirs)
        for directory in dir_list:
            self._write_line(f"\t{directory.as_posix()}")
        self._write_line(")")
        self._eol()

    def link_libraries(self, project: SargeProject, target_type: TargetType):
        """
        Target_link_libraries
        """
        if not project.build_profile.dependencies.has_value() or not project.build_profile.dependencies.get():
            log_debug(
                f"Project {project.build_profile.project.get().name.get()} doesnt have dependencies. "
                f"Skip adding target_link_libraries block for it."
            )
            return
        deps_names = set()
        for dep in project.build_profile.dependencies.get():
            if not dep.supports_platform(self._build_manager.platform_info):
                continue
            candidate = get_sarge_project_file(self._build_manager.repo_root_path / dep.name.get())
            if candidate.exists():
                if dep_name := self._build_manager.get_project_name_by_path(candidate):
                    deps_names.add(dep_name)
                    continue
            log_error(
                f"Found project {project.build_profile.project.get().name.get()} with unknown dependency "
                f"{dep.name.get().as_posix()}"
            )
        deps_names.update(self.list_generated_dependencies(project))
        if not deps_names:
            return
        access = "INTERFACE" if target_type.is_header_lib or target_type.is_import_lib else "PUBLIC"
        name: str = project.build_profile.project.get().name.get()
        external_cmake_deps = []
        self._write_line(f"target_link_libraries({name}")
        deps_list = sorted(deps_names)
        for dep in deps_list:
            self._write_line(f"\t{access} {dep}")
            if dep in self._added_cmake_targets:
                external_cmake_deps.append(dep)
        flags = self._get_ldflags(project)
        flag_list = list(flags)
        flag_list.sort()  # to have always the same order

        # remove non link libs flags
        flags = [flag for flag in flag_list if (flag.startswith(("-l", "-framework")) or flag.endswith(".lib"))]
        for flag in flags:
            self._write_line(f'\t{access} "{flag}"')
        self._write_line(")")
        if len(external_cmake_deps):
            self._write_line(f'add_dependencies({name} {" ".join(external_cmake_deps)})')
        self._eol()

    def set_target_properties(self, project: SargeProject, target_type: TargetType):
        """
        Adds target property with language code for linker
        """
        name = project.build_profile.project.get().name.get()
        import_location = ""
        if target_type.is_import_lib and project.build_profile.source_files.has_value():
            # for import library project all libs goes to imported location block
            for sf in project.build_profile.source_files.get():
                if (
                    not sf.files.has_value()
                    or not sf.match_setup(self._build_manager.configuration, self._build_manager.platform_info)
                    or not sf.type.get().is_library_file
                ):
                    continue
                for lib in sf.files.get():
                    import_location = (
                        import_location
                        + (";" if import_location else "")
                        + (project.json_file.parent / lib).absolute().as_posix()
                    )
            if import_location:
                import_location = "IMPORTED_LOCATION " + import_location
        self._write_line(
            f"set_target_properties({name} PROPERTIES {import_location} "
            f'{"LINKER_LANGUAGE CXX" if not import_location else ""})'
        )
        # check if any generated cmake code must be used as well
        properties = set()
        for dep in self.list_generated_dependencies(project):
            if dep not in self._generated_targets:
                continue
            for property in self._generated_targets[dep].properties:
                if property not in properties:
                    self._write_line(f"set_target_properties({name} PROPERTIES {property})")
                    properties.add(property)
        self._eol()

    def add_subdirectory(self, project: SargeProject):
        """
        Adds subdirectory record for cmake project
        """
        name = project.build_profile.project.get().name.get()
        self._add_block_separator(
            f"Project {name}. Is external cmake project and will be processed by native CMakeList.txt file"
        )
        self._write_line(f"if(NOT TARGET {name})")
        if ppdefines := self._ppdefines(project):
            self._write_line(f'\tset_directory_properties(PROPERTIES COMPILE_DEFINITIONS "{";".join(ppdefines)}")')
        self._write_line(
            f"\tadd_subdirectory({project.json_file.parent.absolute().as_posix()} "
            f"${{CMAKE_LIBRARY_OUTPUT_DIRECTORY}}/{name})"
        )
        self.target_link_options(project, 1)
        # Add extra c++ version if specified since its matter for certain 3rdparties
        if version := self._max_compiler_version_flag(project):
            self._write_line("\t#After adding the subdirectory, enforce the C++ standard")
            self._write_line(f"\tset_target_properties({name} PROPERTIES CXX_STANDARD {version})")
        self._write_line("endif()")
        self._eol()

    def process_generated_targets(self):
        """
        Iterates over all dependencies and those which are cmake plugins adds to cmake and stores info about them
        """
        for dependency in self._build_manager.dependencies.values():
            name = dependency.build_profile.project.get().name.get()
            if name in self._generated_targets:
                continue
            if dependency.json_file in self._added_targets:
                continue
            dep_names = self._build_manager.get_dependencies_names_for_project(dependency.json_file)
            for plugin, config in dependency.build_profile.project.get().iterate_targets(
                self._build_manager.platform_info, PluginType.CMAKE, CMakePluginInterface
            ):
                self._generated_targets[name] = plugin.cmake_project_configuration(
                    dependency, config, self._build_manager.platform_info, self._build_manager.configuration, dep_names
                )
                self._added_targets.add(dependency.json_file)
                continue
        if not self._generated_targets:
            return
        for dep_name, config in self._generated_targets.items():
            self._add_block_separator(f"CMake plugin-generated script block for {dep_name}")
            self._write(config.cmake_code)
            self._eol()

    def list_generated_dependencies(self, project: SargeProject):
        """
        Gets list for direct or indirect (via root project) dependencies for particular project
        """
        resulted_list: List[str] = []
        # project can have 'direct' dependency (listed in 'dependencies' section)
        direct_dep_names = self._build_manager.get_dependencies_names_for_project(project.json_file)
        resulted_list.extend([dep for dep in direct_dep_names if dep in self._generated_targets])
        # also project can have some source files to be used only if root project has some certain dep
        # in such case we should check if source files depends on root dependencies

        def process_include_exclude_rules(deps: List[Path]):
            for dep in deps:
                dep_name = self._build_manager.get_project_name_by_path(
                    get_sarge_project_file(self._build_manager.repo_root_path / dep).absolute()
                )
                if not dep_name:
                    continue
                elif dep_name in self._generated_targets:
                    resulted_list.append(dep_name)

        # main loop to process include/exclude deps
        if project.build_profile.source_files.has_value() and len(project.build_profile.source_files.get()):
            for sf in project.build_profile.source_files.get():
                if sf.include_if_root_has_deps.has_value() and len(sf.include_if_root_has_deps.get()):
                    process_include_exclude_rules(sf.include_if_root_has_deps.get())
                elif sf.exclude_if_root_has_deps.has_value() and len(sf.exclude_if_root_has_deps.get()):
                    process_include_exclude_rules(sf.exclude_if_root_has_deps.get())
        return list(set(resulted_list))

    def add_cmake_dependencies(self):
        """
        Iterates over all dependencies and those which are cmake project adds as subdirectories
        """
        external_projects = []
        for dependency in self._build_manager.dependencies.values():
            # if dependency is cmake project we should add is as subdirectory
            cmake_block = dependency.build_profile.project.get().get_config(
                "cpp-tight-ship", "cmake", self._build_manager.platform_info
            )
            if not cmake_block:
                continue
            external_projects.append(dependency)
        if not external_projects:
            return
        self._add_block_separator(
            f"External CMAKE dependencies for {self._build_manager.root_project.json_file.as_posix()}"
        )
        # if dependency is cmake project we should add is as subdirectory
        for dependency in external_projects:
            if dependency.json_file in self._added_targets:
                continue
            self._added_targets.add(dependency.json_file)
            self._added_cmake_targets.add(dependency.build_profile.project.get().name.get())
            self.add_subdirectory(dependency)

    def add_project_info(self, project: SargeProject):
        """
        Adds info about particular SargeProject
        """
        if project.json_file in self._added_targets:
            return
        self._added_targets.add(project.json_file)

        self._add_block_separator(
            f"Project {project.build_profile.project.get().name.get()}. "
            f"{'Used as a test dependency' if project.is_test_dependency else ''}\n"
            f"Configuration file {project.json_file.as_posix()}"
        )
        is_interface = all(ext.is_h for ext in project.build_profile.list_source_types())
        target_list = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "target_type", self._build_manager.platform_info
        )
        target_type = target_list if target_list else (TargetType.HEADER_LIB if is_interface else TargetType.STATIC_LIB)
        self.add_target(project, target_type)
        self.target_compiler_definitions(project, target_type)
        if not target_type.is_header_lib:
            default_access_type = "INTERFACE" if target_type.is_import_lib else None
            self.set_target_properties(project, target_type)
            self.target_compile_options(project, default_access_type)
            if not target_type.is_import_lib:
                self.target_link_options(project, access=default_access_type)
            self.include_directories(project, default_access_type)
        self.add_precompiled_headers(project)
        self.link_libraries(project, target_type)
        # For each shared (dll) library add post build action to copy to bin dir with executables
        if target_type.is_shared_lib:
            self._copy_targets.append(project.build_profile.project.get().name.get())
            self._copy_shared_libs(self._copy_targets[-1], "${CMAKE_RUNTIME_OUTPUT_DIRECTORY}")

    # TBD move to system but refactor and made universal

    def _get_relative_directory(self, first_path: Path, second_path: Path):
        """
        Gets relative path according to parameters
        """
        if second_path.parts[: len(first_path.parts)] == first_path.parts:
            relative_path = second_path.relative_to(first_path)
            if relative_path.parent == Path("."):
                return ""
            else:
                return relative_path.parent.as_posix()
        else:
            return ""

    def _copy_shared_libs(self, target_name: str, destination: str):
        """
        Copies so and dll targets deps to specified destination location
        """
        self._add_block_separator("Copy *.SO (*.DLL) to target binary directory as a post build action")
        self._write_line(f"add_custom_command(TARGET {target_name} POST_BUILD")
        # Ensure the destination directory exists
        self._write_line(f"\tCOMMAND ${{CMAKE_COMMAND}} -E make_directory {destination}")
        self._write_line(f"\tCOMMAND ${{CMAKE_COMMAND}} -E copy $<TARGET_FILE:{target_name}> {destination}/")
        self._write_line(")")
        self._eol()

    def copy_test_resources(self, name: str, resources: List[Tuple[Path, str]], is_android: bool = False):
        """
        Copy resource files for target instance
        """
        if len(resources) == 0:
            return
        self._eol()
        for resource in resources:
            destination = "" if name == "" else f'/test/{name}{"/assets" if is_android else ""}/{resource[1]}'
            # Create the destination directory if it doesn't exist
            self._write_line(f"file(MAKE_DIRECTORY ${{CMAKE_CURRENT_BINARY_DIR}}{destination})")
            # Copy the file to the destination
            self._write_line(
                f"file(COPY {resource[0].resolve().as_posix()} DESTINATION ${{CMAKE_CURRENT_BINARY_DIR}}{destination})"
            )
        self._eol()

    @staticmethod
    def _list_grouped_flags(flags: str):
        """
        Transform string with flags into list where we might have items with complex flags (several words)
        """
        if flags is None or flags == "":
            return []
        list_combine = ["-framework"]
        merged_result = []
        # Flag to indicate if the last element needs to be merged
        merge_next = False
        for item in flags.split():
            if merge_next:
                merged_result[-1] = merged_result[-1] + " " + item
                merge_next = False  # Reset the flag after merging
            elif item in list_combine:
                merged_result.append(item)
                merge_next = True
            else:
                merged_result.append(item)
        return merged_result

    def _get_ldflags(self, project: SargeProject):
        """
        Gets set of unique LDFLAGS for project
        """
        flags = {}
        if ld_flags := project.build_profile.project.get().get_config(
            "cpp-tight-ship", "ldflags", self._build_manager.platform_info
        ):
            flags.update(dict.fromkeys(self._list_grouped_flags(ld_flags)))
        if self._build_manager.configuration.is_debug:
            if ld_flags := project.build_profile.project.get().get_config(
                "cpp-tight-ship", "variants/debug/ldflags", self._build_manager.platform_info
            ):
                flags.update(dict.fromkeys(self._list_grouped_flags(ld_flags)))
        else:
            if ld_flags := project.build_profile.project.get().get_config(
                "cpp-tight-ship", "variants/release/ldflags", self._build_manager.platform_info
            ):
                flags.update(dict.fromkeys(self._list_grouped_flags(ld_flags)))
        return flags

    def target_link_options(self, project: SargeProject, tabs_cnt=0, access: Optional[str] = None):
        """
        Adds target link options
        """
        flags = self._get_ldflags(project)
        # remove link libs flags
        flags = [flag for flag in flags if not (flag.startswith(("-l", "-framework")) or flag.endswith(".lib"))]
        if flags:
            tabs = "\t" * tabs_cnt
            self._write_line(
                f"{tabs}target_link_options({project.build_profile.project.get().name.get()} "
                f'{access if access else "PUBLIC"} {" ".join(flags)})'
            )
            self._eol()
        self._add_specific_flags(project, False)

    def target_compile_options(self, project: SargeProject, access: Optional[str] = None):
        """
        Adds target compile options
        """

        def print_compile_options(flags: dict[str], first_time, lang: str):
            if not flags:
                return False
            elif self._build_manager.platform_info.platform.is_windows and self._replace_flags:
                flags = dict.fromkeys(s.replace(old, new) for s in flags for old, new in self._replace_flags)
            if first_time:
                self._write_line(
                    f"target_compile_options({project.build_profile.project.get().name.get()}"
                    f' {access if access else "PRIVATE"}'
                )
            else:
                self._eol()
            self._write(f"\t$<$<COMPILE_LANGUAGE:{lang}>: ")
            flags_list = [f.replace("#", r"\#") for f in flags]
            self._write_array(flags_list, " ")
            self._write(">")
            return True

        def add_flags(dst: dict, key: str, del_key: str) -> None:
            if raw := project.build_profile.project.get().get_config(
                "cpp-tight-ship", key, self._build_manager.platform_info
            ):
                deleted = set(self._del_flags.get(del_key, "").split())
                dst.update(dict.fromkeys(f for f in self._list_grouped_flags(raw) if f not in deleted))

        flags = {}
        variant = "debug" if self._build_manager.configuration.is_debug else "release"
        project_languages = get_cmake_lang_codes(
            project.build_profile.source_files.get() if project.build_profile.source_files.has_value() else [],
            self._build_manager.platform_info,
            self._build_manager.configuration,
        )

        # --- C ---
        if "C" in project_languages:
            add_flags(flags, "cflags", "del-cflags")
            add_flags(flags, "ccflags", "del-ccflags")
            add_flags(flags, f"variants/{variant}/ccflags", "del-ccflags")

        has_c_flags = print_compile_options(flags, True, "C")
        flags.clear()
        # --- CXX / OBJCXX ---
        if {"CXX", "OBJCXX"} & set(project_languages):
            add_flags(flags, "ccflags", "del-ccflags")
            add_flags(flags, "cxxflags", "del-cxxflags")
            add_flags(flags, "warning-flags", "del-warning-flags")
            # Use warnings only for cxx
            add_flags(flags, f"variants/{variant}/ccflags", "del-ccflags")
            add_flags(flags, f"variants/{variant}/warning-flags", "del-warning-flags")

        has_cxx_flags = print_compile_options(flags, not has_c_flags, "CXX")

        if "OBJCXX" in project_languages:
            has_cxx_flags |= print_compile_options(flags, not has_c_flags, "OBJCXX")
        if has_c_flags or has_cxx_flags:
            self._write_line(")")
        if not access or access != "INTERFACE":
            self._add_specific_flags(project, True)
        self._eol()

    def _get_specific_flags(self, is_compiler: bool):
        flags = {}

        def get_flags(key: str, path: str):
            if compiler_flags := self._build_manager.root_project.build_profile.project.get().get_config(
                "cpp-tight-ship", path, self._build_manager.platform_info
            ):
                if key not in flags:
                    flags[key] = {}
                flags[key].update(dict.fromkeys(self._list_grouped_flags(compiler_flags)))

        def process_flags(flags_path: str):
            get_flags("MSVC", f"{flags_path}/msvc")
            get_flags("Clang", f"{flags_path}/clang")
            get_flags("GNU", f"{flags_path}/gcc")

        tp = "compiler" if is_compiler else "linker"
        flags_paths = [f"{tp}_specific_flags"]
        if is_compiler:
            flags_paths.append(f"{tp}_specific_warning_flags")

        # dividing configuration into variants: <debug|release>[_<variant>]:
        # example: debug_with_asan -> [debug, with_asan]
        m = re.fullmatch(r"(debug|release)(?:_(.*))?", self._build_manager.configuration.value)
        if m:
            flags_paths.append(f"variants/{m[1]}/{tp}_specific_flags")
            if m[2]:
                flags_paths.append(f"variants/{m[2]}/{tp}_specific_flags")

        for p in flags_paths:
            process_flags(p)
        return flags

    def _add_specific_flags_for_test(self, target_name: str, is_compiler: bool):
        """
        Process compiler cpecifiec configuration for test target
        """
        flags = self._get_specific_flags(is_compiler)
        if not flags:
            return

        cmake_lines = ["\n"]
        func = "target_compile_options" if is_compiler else "target_link_options"
        for i, (compiler, ff) in enumerate(flags.items()):
            cmake_lines.append(f'{"if" if i == 0 else "elseif"} (CMAKE_CXX_COMPILER_ID STREQUAL "{compiler}")\n')
            cmake_lines.append(f'\t{func}({target_name} PRIVATE {" ".join(ff.keys())})\n')
        cmake_lines.append("endif()\n")
        self._write_array(cmake_lines)
        self._eol()

    def _add_specific_flags(self, project: SargeProject, is_compiler: bool):
        """
        Process compiler cpecifiec configuration for project
        """
        flags = self._get_specific_flags(is_compiler)
        if not flags:
            return

        cmake_lines = ["\n"]
        func = "target_compile_options" if is_compiler else "target_link_options"
        for i, (compiler, ff) in enumerate(flags.items()):
            cmake_lines.append(f'{"if" if i == 0 else "elseif"} (CMAKE_CXX_COMPILER_ID STREQUAL "{compiler}")\n')
            cmake_lines.append(
                f'\t{func}({project.build_profile.project.get().name.get()} PRIVATE {" ".join(ff.keys())})\n'
            )
        cmake_lines.append("endif()\n")
        self._write_array(cmake_lines)
        self._eol()

    # TBD: need to revisit approach flags should be defined in project and specified via compile_options call

    def private_compiler_flags(self, name: str, private_flags: Iterable[str]):
        """
        Writes target specific private compile flags
        """

        # for now, just target flags to each languaje herea
        self._write_line(f"target_compile_options({name} PRIVATE")
        for each in private_flags:
            if each.startswith("/std:c++") or each.startswith("-std=c++"):
                self._write_line(f"\t$<$<COMPILE_LANGUAGE:OBJCXX,CXX>:{each}>")
            elif each.startswith("/std:c") or each.startswith("-std=c"):
                self._write_line(f"\t$<$<COMPILE_LANGUAGE:C>:{each}>")
            elif each in [
                # gcc complains about flags for other languages
                "-Wno-deprecated-copy",
                "-Wno-deprecated-copy-with-user-provided-copy",
                "-Wno-catch-value",
                "-Wno-class-memaccess",
                "-Wno-conversion-null",
                "-fpermissive",
            ]:
                self._write_line(f"\t$<$<COMPILE_LANGUAGE:CXX>:{each}>")
            elif each in [
                # gcc complains about flags for other languages
                "-Wno-implicit-function-declaration",
                "-Wno-old-style-declaration",
            ]:
                self._write_line(f"\t$<$<COMPILE_LANGUAGE:C>:{each}>")
            elif each in [
                # on clang we want these on Obj-C++ also
                "-Wno-deprecated-declarations",
                "-Wno-deprecated-volatile",
                "-Wno-inconsistent-missing-override",
                "-Wno-switch",
                "-fobjc-arc",
                "-fvisibility=hidden",
                "-fvisibility-inlines-hidden",
            ]:
                self._write_line(f"\t$<$<COMPILE_LANGUAGE:C,CXX,OBJCXX>:{each}>")
            else:
                # assembler complains about flags, so restrict everything else to C and C++
                self._write_line(f"\t$<$<COMPILE_LANGUAGE:C,CXX>:{each}>")
        self._write_line(")")

    def add_target_resources(self, name: str, platform: BuildPlatforms, resources: List[Tuple[Path, str]]):
        """
        Added resource files for target instance
        """
        for resource in resources:
            self._write_line("")
            self._write_line(f"target_sources({name} PRIVATE {resource[0].resolve().as_posix()})")
            self._write_line(
                f"set_source_files_properties({resource[0].resolve().as_posix()} PROPERTIES "
                f'{"MACOSX_PACKAGE_LOCATION" if platform in [BuildPlatforms.IOS, BuildPlatforms.MACOS] else ""} '
                f'"{resource[1] if resource[1] else ""}")'
            )
        self._eol()
        self._eol()

    def add_test_targets(self):
        """
        Adds targets for all tests projects to be compiled.
        Uses build manager as source of proper test info providers
        """
        log_info("Collecting information about tests")
        start = time.time()
        tests_setup = self._build_manager.collect_tests_info()
        tests_count = sum([len(list(value.test_cases_iterator)) for value in tests_setup.values()])
        log_info(f"Found {tests_count} tests in {len(tests_setup)} projects: {time.time()-start:6.2f}s")
        for project_dir, ut_manager in tests_setup.items():
            self.add_tests(get_sarge_project_file(project_dir), ut_manager)

    def add_android_test_bundle_creation(self, current_file_dir, test_name, has_assets):
        """
        Generates cmake block for compiling test apk for android
        """
        if not supports_android_emulator_tests():
            return

        test_folder = f"${{CMAKE_CURRENT_BINARY_DIR}}/test/{test_name}/"
        string_resource_file = test_folder + "res/values/strings.xml"
        alias_prefix = str(int(time.time()))
        if HOST_IS_WINDOWS:
            string_resource_file = string_resource_file.replace("/", "\\\\")
        self._eol()

        # copy and prepare info AndroidManifest and string resource files for test bundle
        self._add_block_separator(f"Copy test resources for {test_name}")
        self._write_line(f'set(UT_NAME "{test_name}")')
        self._write_line(f'configure_file("{current_file_dir + "/tests/data/AndroidManifest.xml.tmpl"}"')
        self._write_line(f'\t"{test_folder}/AndroidManifest.xml" @ONLY \n)')
        self._write_line(f'configure_file("{current_file_dir + "/tests/data/android_unit_test_strings.xml.tmpl"}"')
        self._write_line(f'\t"{test_folder}/res/values/strings.xml" @ONLY \n)')
        self._write_line("")
        # add apk and manifest vars for bundle compilation
        self._write_line(f'set(MANIFEST "{test_folder}/AndroidManifest.xml")')
        self._eol()
        # APK creation process
        self._add_block_separator(f"APK creation for {test_name}")
        self._write_line(f"add_custom_target(apk_create_{test_name}")
        assets_block = f"-A {test_folder}/assets/" if has_assets else ""
        self._write_line(f"\tWORKING_DIRECTORY {test_folder}")
        self._write_line(f'\tCOMMAND ${{AAPT}} compile -o "{test_folder}" "{string_resource_file}"')
        self._write_line(
            f"\tCOMMAND ${{AAPT}} link {test_folder}/values_strings.arsc.flat --manifest "
            f"{test_folder}/AndroidManifest.xml {assets_block} -I ${{ANDROID_JAR}} "
            f"-o {test_folder}/resource_{test_name}.apk"
        )
        self._write_line(
            f"\tCOMMAND ${{CMAKE_COMMAND}} -E chdir {test_folder}/apk/ ${{CMAKE_COMMAND}} -E tar x "
            f"{test_folder}/resource_{test_name}.apk "
        )
        self._write_line(
            f"\tCOMMAND ${{CMAKE_COMMAND}} -E chdir {test_folder}/apk/ ${{CMAKE_COMMAND}} -E tar c "
            f"{test_folder}/non_aligned_{test_name}.apk --format=zip ."
        )
        self._write_line(f"\tCOMMAND ${{ZIPALIGN}} -p -f -v 4 ./non_aligned_{test_name}.apk ./{test_name}.apk")
        self._write_line(
            f"\tCOMMAND ${{KEYTOOL}} -genkeypair -keystore keystore.jks -alias androidkey{test_name}{alias_prefix} "
            f"-validity 10000 -keyalg RSA -keysize 2048 -storepass android -keypass android -dname "
            f'"CN=YourName, OU=YourUnit, O=YourOrg, L=YourCity, ST=YourState, C=YourCountry"'
        )
        self._write_line(
            f"\tCOMMAND ${{APKSIGNER}} sign --in ./{test_name}.apk -ks ./keystore.jks "
            f"--ks-key-alias androidkey{test_name}{alias_prefix} --ks-pass pass:android --key-pass pass:android"
        )
        self._write_line(")")

        # Add a post-build step for your library target
        self._add_block_separator(f"POST-BUILD stage for apk creation for {test_name}")
        self._write_line(f"add_custom_command(TARGET {test_name} POST_BUILD")
        self._write_line(f"\tCOMMAND ${{CMAKE_COMMAND}} --build . --target apk_create_{test_name}")
        self._write_line(")")

        self._eol()

    def copy_link_emscripten_test_resources(self, test_name: str, resources: List[Tuple[Path, str]]):
        """
        Generates cmake block for copying and linking emscripten test resources
        """
        if not resources:
            return

        self._add_block_separator(f"Copy and preload emscripten test resources for {test_name}")
        self._write_line(f"add_custom_target({test_name}__resources ALL")
        created_dirs = set()
        for resource in resources:
            destination = f"/test/{test_name}/{resource[1]}"
            if destination not in created_dirs:
                self._write_line(
                    f"\tCOMMAND ${{CMAKE_COMMAND}} -E make_directory ${{CMAKE_CURRENT_BINARY_DIR}}{destination}"
                )
                created_dirs.add(destination)
            self._write_line(
                f"\tCOMMAND ${{CMAKE_COMMAND}} -E copy {resource[0].resolve().as_posix()} "
                f"${{CMAKE_CURRENT_BINARY_DIR}}{destination}"
            )
        self._write_line(")")
        self._write_line(f"add_dependencies({test_name} {test_name}__resources)")

        self._eol()
        self._write_line(f"target_link_options({test_name} PRIVATE")
        for resource in resources:
            local_path = Path(resource[1]) / resource[0].name
            self._write_line(
                f"\t--preload-file=${{CMAKE_CURRENT_BINARY_DIR}}/test/{test_name}/{local_path.as_posix()}@"
                f"{local_path.as_posix()}"
            )
        self._write_line(")")
        self._eol()

    @property
    def configuration_name(self) -> str:
        """
        Gets string with configuration name
        """
        return self._build_manager.configuration.value

    def enable_msvc_asan_if_available(self, project: SargeProject):
        """
        Enables MSVC ASAN
        """
        if not self._msvc_asan_dir:
            return

        self._add_block_separator("Enable ASAN")

        ccflags = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "variants/with_asan/ccflags", self._build_manager.platform_info
        )
        cxxflags = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "variants/with_asan/cxxflags", self._build_manager.platform_info
        )
        shared_ldflags = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "variants/with_asan/shared_ldflags", self._build_manager.platform_info
        )
        exe_ldflags = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "variants/with_asan/exe_ldflags", self._build_manager.platform_info
        )
        self._write_line(f'string(APPEND CMAKE_C_FLAGS_{self.configuration_name.upper()} " {ccflags}")')
        self._write_line(f'string(APPEND CMAKE_CXX_FLAGS_{self.configuration_name.upper()} " {cxxflags}")')
        self._write_line(f'string(APPEND CMAKE_EXE_LINKER_FLAGS_{self.configuration_name.upper()} " {exe_ldflags}")')
        self._write_line(
            f'string(APPEND CMAKE_SHARED_LINKER_FLAGS_{self.configuration_name.upper()} " {shared_ldflags}")'
        )
        self._eol()

    def copy_msvc_asan_dll_if_available(self, project: SargeProject):
        """
        Copies ASan dll/pdb to specified destination location
        """
        if not self._msvc_asan_dir:
            return

        target = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "target_type", self._build_manager.platform_info
        )
        if not target:
            return
        msvc_asan_files = project.build_profile.project.get().get_config(
            "cpp-tight-ship", "variants/with_asan/asan_files", self._build_manager.platform_info
        )
        if msvc_asan_files is None:
            log_info("msvc_asan_files is missing")
            return
        if target.is_executable:
            self._add_block_separator("Copy ASAN dlls")
            for asan_file in msvc_asan_files:
                self._write_line(
                    f'file(COPY "{(self._msvc_asan_dir.absolute() / asan_file).as_posix()}" '
                    f"DESTINATION ${{CMAKE_RUNTIME_OUTPUT_DIRECTORY}})"
                )
            self._eol()

    def _copy_ubsan_dll(self, target_name: str, destination: str):
        """
        Copies UBSan dll to specified destination location
        """
        android_ndk = os.environ.get("SIX_IT_ANDROIDNDK")
        if not android_ndk:
            return

        self._add_block_separator("Copy UBSan dll")
        self._write_line(f"add_custom_command(TARGET {target_name} POST_BUILD")

        prebuilt_dir = "windows-x86_64" if HOST_IS_WINDOWS else "linux-x86_64"
        ubsan_lib_name = (
            "libclang_rt.ubsan_standalone-aarch64-android.so"
            if self._build_manager.platform_info.architecture == "arm64"
            else "libclang_rt.ubsan_standalone-x86_64-android.so"
        )

        #        ubsan_dir = "$ENV{SIX_IT_ANDROIDNDK}/toolchains/llvm/prebuilt/linux-x86_64/lib/clang/17/lib/linux/"
        ubsan_path = (
            Path(android_ndk) / f"toolchains/llvm/prebuilt/{prebuilt_dir}/lib/clang/17/lib/linux" / ubsan_lib_name
        )

        self._write_line(f"\tCOMMAND ${{CMAKE_COMMAND}} -E make_directory {destination}")
        self._write_line(f"\tCOMMAND ${{CMAKE_COMMAND}} -E copy {ubsan_path.as_posix()} {destination}/")
        self._write_line(")")
        self._eol()

    # TBD: requires refactoring

    def add_tests(self, project_json: Path, ut_manager: UnitTestsManager):
        """
        Adds tests targets
        """
        current_file_dir = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")

        for each in ut_manager.test_cases_iterator:
            platform = each.platform
            test_name = each.get_bin_name()

            self._add_block_separator(
                f"Test {test_name} for project {each.project_name}\n"
                f"Configuration file {ut_manager.project_file.as_posix()}"
            )
            # Skip executable tests for cmake generation
            if each.is_executable:
                if platform not in [BuildPlatforms.WINDOWS, BuildPlatforms.LINUX, BuildPlatforms.MACOS]:
                    # Executable tests can be run only on win lin osx
                    continue

                # Get list of resources for test, grep them from test folder
                test_resources = get_test_reference_files(each.test_dir.absolute())
                complete_resources_info = []
                for resource in test_resources:
                    complete_resources_info.append(
                        (Path(resource), self._get_relative_directory(each.test_dir.absolute(), Path(resource)))
                    )
                self.copy_test_resources("", complete_resources_info, False)
                continue

            extra_sources = []
            if each.extra_sources:
                for source in each.extra_sources:
                    if not source.match_setup(self._build_manager.configuration, self._build_manager.platform_info):
                        continue
                    for sf in source.files.get():
                        extra_sources.append(self._build_manager.repo_root_path / sf)

            if platform.is_android:
                # Android Manifests forbidds '-' in xml fields
                test_name = test_name.replace("-", "_")
                self._write_line(f"add_library({test_name} SHARED {each.target}")
            else:
                self._write_line(f"add_executable({test_name} {each.target}")
            self._write_lines([f"\t{f.as_posix()}" for f in extra_sources])
            self._write_line(")\n")

            self._eol()
            # For ios build each test needs to be prepared as app bundle
            if platform.is_ios:
                # prepare placeholders for ios info.plist module
                self._write_line(f'set(UT_BUNDLE_ID "com.app.sixit.{test_name}")')
                self._write_line(f'set(UT_BUNDLE_EXEC "{test_name}")')
                self._write_line(f'set(UT_BUNDLE_NAME "{test_name}.app")')
                self._write_line(f'set(UT_BUNDLE_VERSION "{int(time.time())}")')
                self._write_line("")
                # copy and prepare info plist file
                self._write_line(f'configure_file("{current_file_dir + "/tests/data/unit_tests_info.plist.tmpl"}"')
                self._write_line(
                    f'\t"${{CMAKE_CURRENT_BINARY_DIR}}/test/{self.configuration_name.capitalize()}/'
                    f'{test_name}/{test_name}.plist" @ONLY \n)'
                )
                self._eol()

            link_libs = []
            # TBD for now we dont have executable targets in deps
            # if lib.build_type != "exe":
            link_libs.append(each.project_name)
            if each.dependencies and len(each.dependencies):
                for dep in each.dependencies:
                    if dep.supports_platform(self._build_manager.platform_info):
                        link_libs.append(
                            self._build_manager.get_project_name_by_path(
                                get_sarge_project_file(self._build_manager.repo_root_path / dep.name.get()).absolute()
                            )
                        )

            if platform.is_android:
                link_libs.append("log")
                link_libs.append("-landroid")
                # link_libs.append('c++_shared')

            self._write_line(f'target_link_libraries({test_name} PRIVATE {" ".join(link_libs)})')
            self._write_line(f"target_include_directories({test_name} PRIVATE")
            # for everybody until better rule
            self._write_line(f"\t{self._build_manager.build_path.as_posix()}")
            # if single_include_path:
            self._write_line(f"\t{self._build_manager.repo_root_path.as_posix()}")
            self._write_line(")")

            test_compile_flags = []
            if raw := self._build_manager.root_project.build_profile.project.get().get_config(
                "cpp-tight-ship", "warning-flags", self._build_manager.platform_info
            ):
                test_compile_flags.extend(flag.replace("#", r"\#") if "#" in flag else flag for flag in raw.split())
            # Override compile flags if they are set in the test
            if self._build_manager.configuration.is_debug:
                if raw := self._build_manager.root_project.build_profile.project.get().get_config(
                    "cpp-tight-ship", "variants/debug/warning-flags", self._build_manager.platform_info
                ):
                    test_compile_flags.extend(flag.replace("#", r"\#") if "#" in flag else flag for flag in raw.split())
                if each.debug_cc_flags is not None:
                    test_compile_flags += each.debug_cc_flags
                if each.debug_warning_flags is not None:
                    test_compile_flags += each.debug_warning_flags
            elif self._build_manager.configuration.is_release:
                if raw := self._build_manager.root_project.build_profile.project.get().get_config(
                    "cpp-tight-ship", "variants/release/warning-flags", self._build_manager.platform_info
                ):
                    test_compile_flags.extend(flag.replace("#", r"\#") if "#" in flag else flag for flag in raw.split())
                if each.release_cc_flags is not None:
                    test_compile_flags += each.release_cc_flags
                if each.release_warning_flags is not None:
                    test_compile_flags += each.release_warning_flags

            test_linker_flags = []
            if self._build_manager.configuration.is_debug and each.debug_linker_flags:
                test_linker_flags += each.debug_linker_flags
            elif self._build_manager.configuration.is_release and each.release_linker_flags:
                test_linker_flags += each.release_linker_flags

            if test_linker_flags:
                self._write_line(f'target_link_options({test_name} PRIVATE {" ".join(test_linker_flags)})')

            if test_compile_flags:
                self.private_compiler_flags(f"{test_name}", test_compile_flags)

            self._add_specific_flags_for_test(test_name, True)
            self._add_specific_flags_for_test(test_name, False)

            self._write_line(f"set_target_properties({test_name} PROPERTIES")

            output_type_directory = "LIBRARY_OUTPUT_DIRECTORY" if platform.is_android else "RUNTIME_OUTPUT_DIRECTORY"

            test_out_dir = ""
            if self._build_manager.build_engine.is_ninja and platform in [
                BuildPlatforms.WINDOWS,
                BuildPlatforms.MACOS,
                BuildPlatforms.IOS,
            ]:
                test_out_dir = f"${{CMAKE_CURRENT_BINARY_DIR}}/test/{self.configuration_name.capitalize()}/{test_name}"
            elif platform.is_android:
                test_out_dir = (
                    f"${{CMAKE_CURRENT_BINARY_DIR}}/test/{test_name}/apk/lib/"
                    f'{"x86_64" if self._build_manager.platform_info.architecture.is_x86_64 else "arm64_v8a"}'
                )
            elif platform in [BuildPlatforms.WINDOWS, BuildPlatforms.MACOS, BuildPlatforms.IOS]:
                test_out_dir = f"${{CMAKE_CURRENT_BINARY_DIR}}/test/$<CONFIG>/{test_name}"
            else:
                test_out_dir = f"${{CMAKE_CURRENT_BINARY_DIR}}/test/{test_name}"
            self._write_line(f'{output_type_directory}  "{test_out_dir}"')

            if platform in [BuildPlatforms.MACOS, BuildPlatforms.IOS]:
                self._write_line(f'MACOSX_BUNDLE  "{"NO" if platform.is_macos else "YES"}"')
                self._write_line('XCODE_ATTRIBUTE_CODE_SIGNING_ALLOWED  "NO"')
                if platform.is_ios:
                    self._write_line(
                        f"MACOSX_BUNDLE_INFO_PLIST ${{CMAKE_CURRENT_BINARY_DIR}}/test/"
                        f"{self.configuration_name.capitalize()}/{test_name}/{test_name}.plist"
                    )

            if platform.is_emscripten:
                # TODO: temporary switching to .js (not .html) because of conflict with -sEXPORT_NAME
                #       in rpg-editor compile flags
                self._write_line('SUFFIX  ".js"')

            self._write_line(")")
            self._eol()

            # Get list of resources for test, grep them from test folder
            test_resources = get_test_reference_files(each.test_dir.absolute())
            complete_resources_info = []
            for resource in test_resources:
                complete_resources_info.append(
                    (Path(resource), self._get_relative_directory(each.test_dir.absolute(), Path(resource)))
                )
            if platform.is_ios:
                self.add_target_resources(test_name, platform, complete_resources_info)
            elif platform.is_android:
                # simply need to copy them
                self.copy_test_resources(test_name, complete_resources_info, True)
                self._copy_ubsan_dll(test_name, test_out_dir)
                self.add_android_test_bundle_creation(current_file_dir, test_name, len(complete_resources_info) > 0)
            elif platform in ["windows", "macos"]:
                self.copy_test_resources(
                    f"{self.configuration_name.capitalize()}/{test_name}", complete_resources_info, False
                )
            elif platform.is_emscripten:
                self.copy_link_emscripten_test_resources(test_name, complete_resources_info)
            else:
                self.copy_test_resources(test_name, complete_resources_info, False)

            # If any shared libs or dll were collected in various deps let's copy them to same location as test
            for target in self._copy_targets:
                self._copy_shared_libs(target, test_out_dir)

            self._eol()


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
