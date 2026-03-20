# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
import subprocess
import multiprocessing
import math
import os
from dataclasses import dataclass, field
from typing import Dict, List
from pathlib import Path
import common.utils.smart_json as json
from common.types.config_types import SargeProject
from common.types.string_config_type import ConfigurationType
from common.types.enums import (
    BuildCmdFlags,
    BuildEngine,
    BuildPlatforms,
    BuildCompiler,
    TargetType,
    StageType,
)
from common.types.exceptions import (
    EnvironmentConfigIssue,
    EnvironmentRuntimeError,
    ExternalProcessIssue,
    PluginImplementationIssue,
    WarningAsError,
)
from common.utils.log import log_debug, log_error, log_info, log_time_info, log_warning, log_fatal
from common.utils.system import (
    PlatformInfo,
    build_folder_name,
    clean_directory,
    get_android_ndk_path,
    get_emscripten_sdk_path,
    get_project_repo_root,
    target_folder_subpath,
    get_sarge_project_file,
    check_ninja_available,
    get_ccache_info,
    get_llvm_info,
)
from common.vars import BUILD_DIR_NAME, HOST_IS_DARWIN, HOST_IS_WINDOWS, OUT_BUILD_DIR_NAME
from helpers.tests.unit_tests_manager import UnitTestsManager
from helpers.plugins_accessor import PluginsAccessor


@dataclass
class BuildManager:
    """
    Provides access to build related info
    Stores all info about target project, configuration and deps
    """

    platform_info: PlatformInfo
    configuration: ConfigurationType
    build_engine: BuildEngine
    stage: set[StageType]
    cmd_flags: set[BuildCmdFlags]
    root_project: SargeProject
    dependencies: Dict[Path, SargeProject]
    current_target: str
    repo_root_path: Path = field(init=False)

    def __post_init__(self):
        """
        Initialize some extra fields afterwards
        """
        if not self.current_target:
            log_fatal(PluginImplementationIssue, "Current target name is empty or missing")
        self.repo_root_path = get_project_repo_root(self.root_project.json_file).absolute()

    @property
    def root_project_path(self):
        return self.root_project.json_file.parent.absolute()

    @property
    def build_path(self):
        """
        Gets build path (target directory path)
        """
        return self.root_project_path / BUILD_DIR_NAME / build_folder_name(self.platform_info, self.configuration)

    @property
    def installer_build_path(self) -> Path:
        return self.bin_build_path / "installer"

    @property
    def bin_build_path(self) -> Path:
        if self.platform_info.platform.is_mkdocs:
            return self.build_path / "site"
        return self.build_path / target_folder_subpath("bin", self.platform_info, self.configuration)

    @property
    def lib_build_path(self) -> Path:
        return self.build_path / target_folder_subpath("lib", self.platform_info, self.configuration)

    @property
    def all_source_files(self):
        """
        Gets complete list for all sources to be build
        """
        resulted_list = copy.deepcopy(
            self.root_project.build_profile.source_files.get()
            if self.root_project.build_profile.source_files.has_value()
            else []
        )
        for dep in self.dependencies.values():
            if dep.build_profile.source_files.has_value():
                resulted_list.extend(dep.build_profile.source_files.get())
        return resulted_list

    def clean_build_directory(self):
        """
        Clean target build directory
        """
        clean_directory(self.build_path)
        if (
            self.platform_info.platform.is_windows
            and BuildCmdFlags.DEV_GENERATE in self.cmd_flags
            and self.build_engine.is_cmake
        ):
            # on Visual Studio, also clean 'out' that is default build folder when opening CMakeLists.txt
            clean_directory(self.root_project_path / OUT_BUILD_DIR_NAME)

    def _find_vs_dev_batch(self):
        # Try vswhere (best)
        vswhere = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
        if os.path.exists(vswhere):
            out = subprocess.run(
                [
                    vswhere,
                    "-latest",
                    "-products",
                    "*",
                    "-requires",
                    "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                    "-format",
                    "json",
                ],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
            data = json.loads(out) if out.strip() else []
            if data:
                root = Path(data[0]["installationPath"])
                vsdev = root / "Common7" / "Tools" / "VsDevCmd.bat"
                if vsdev.exists():
                    return str(vsdev), "vsdev"
                vcvars = root / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"
                if vcvars.exists():
                    return str(vcvars), "vcvars"
        # fallback: dynamically search for any matching files
        for root in [
            Path(r"C:\Program Files\Microsoft Visual Studio"),
            Path(r"C:\Program Files (x86)\Microsoft Visual Studio"),
        ]:
            if not root.exists():
                continue
            for bat_name in ("VsDevCmd.bat", "vcvarsall.bat"):
                matches = list(root.rglob(bat_name))
                for m in matches:
                    if "BuildTools" in str(m) or "Community" in str(m):
                        return str(m), ("vsdev" if "vsdevcmd" in m.name.lower() else "vcvars")
        raise FileNotFoundError("Could not locate VsDevCmd/vcvarsall. Install VS Build Tools + Windows SDK.")

    def _apply_msvc_env(self, arch="x64", start_dir=None):
        """
        Updates os.environ in-place with the MSVC developer environment.
        Call once before configure, then run ninja normally.
        """
        bat, kind = self._find_vs_dev_batch()
        base = os.environ.copy()
        if start_dir:
            base["VSCMD_START_DIR"] = start_dir
        # Build a one-liner that: calls batch to set env, then prints env with `set`
        if kind == "vcvars":
            setup = f'"{bat}" {arch}'
        else:
            setup = f'"{bat}" -arch={arch}'
        cmd = f'cmd.exe /s /c "call {setup} && set"'
        proc = subprocess.run(cmd, capture_output=True, text=True, env=base, check=True)
        # Merge back into current Python process environment
        for line in proc.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                os.environ[k] = v

    def sort_dependencies(self, dependencies: Dict[Path, SargeProject]) -> List[Path]:

        def has_deps_satisfied(proj: SargeProject, done: List[Path]) -> bool:

            for each in proj.build_profile.dependencies.get():
                if each.name.get() not in done:
                    return False

            return True

        # First make a copy, so we don't modify the original dict
        deps = dependencies.copy()
        done_path: List[Path] = []

        for [path, proj] in deps.copy().items():
            if not proj.build_profile.dependencies.has_value():
                done_path.append(path)
                deps.pop(path)

        has_progress = True
        while has_progress and deps:
            has_progress = False
            for [path, proj] in deps.copy().items():
                if has_deps_satisfied(proj, done_path):
                    done_path.append(path)
                    deps.pop(path)
                    has_progress = True

        if deps:
            log_error("Some of dependencies couldn't be sorted", component_name="cmake_build_args_timming")
            for [path, proj] in deps.items():
                log_error(f"Dependency at {path}")

        log_info("Build order")
        for each in done_path:
            log_info(f"Library at {each}")

        return done_path

    def _cmake_build_args_timming(self):
        """
        Builds generated cmake directory in specified configuration, one library at the time
        """
        log_info("Start cmake-build profile", True, "cmake_build_args_timming")

        # first we sort the paths by dependency order, then we try to build in that order
        sorted_deps = self.sort_dependencies(self.dependencies)
        for path in sorted_deps:
            dependency = self.dependencies[path]

            if not dependency.build_profile.project.has_value():
                log_error(
                    "Some of dependencies didnt have valid project configuration",
                    component_name="cmake_build_args_timming",
                )
                continue

            target_list = dependency.build_profile.project.get().get_config(
                "cpp-tight-ship", "target_type", self.platform_info
            )
            is_interface = all(ext.is_h for ext in dependency.build_profile.list_source_types())
            target_type = (
                target_list if target_list else (TargetType.HEADER_LIB if is_interface else TargetType.STATIC_LIB)
            )

            # if dependency is cmake project we should add is as subdirectory
            cmake_block = dependency.build_profile.project.get().get_config(
                "cpp-tight-ship", "cmake", self.platform_info
            )

            if not cmake_block:
                if target_type == TargetType.HEADER_LIB or target_type == TargetType.IMPORT_LIB:
                    log_info(
                        f"Skip build for {dependency.build_profile.project.get().name.get()} "
                        "since it is header or import library",
                        component_name="cmake_build_args_timming",
                    )
                    continue

            args = [
                "cmake",
                "--build",
                self.build_path.absolute().as_posix(),
                "--config",
                self.configuration.value.capitalize(),
                "--target",
                dependency.build_profile.project.get().name.get(),
            ]

            if self.platform_info.platform.is_windows and self.build_engine.is_cmake:
                # see https://gitlab.kitware.com/cmake/cmake/-/issues/20564
                # make it really single thread
                args += ["--", "/p:CL_MPcount=1"]
            elif self.platform_info.platform.is_ios and not target_type.is_executable:
                args += [
                    "--",
                    "-sdk",
                    "iphonesimulator",
                    "-destination",
                    "platform=iOS Simulator,name=iPhone 13,OS=16.2",
                ]

            log_info(
                f"CMAKE Build Command for {dependency.build_profile.project.get().name.get()}: " + " ".join(args),
                component_name="cmake_build_args_timming",
            )
            with log_time_info(f"build {dependency.build_profile.project.get().name.get()}"):
                try:
                    self._run_build(args)
                except EnvironmentRuntimeError:
                    raise
                except Exception as e:
                    log_fatal(
                        ExternalProcessIssue,
                        f"CMAKE Build Command FAILED due to: {e}",
                        True,
                        "cmake_build_args_timming",
                    )

    def _cmake_build_args(self):
        """
        Builds generated cmake directory in specified configuration
        """
        args = [
            "cmake",
            "--build",
            self.build_path.absolute().as_posix(),
            "--config",
            self.configuration.value.capitalize(),
        ]
        cpu = str(multiprocessing.cpu_count())
        if cpu_percents := self.root_project.build_profile.project.get().get_config(
            "cpp-tight-ship", "cpu_usage_percent", self.platform_info
        ):
            total_count = multiprocessing.cpu_count()
            cpu = str(max(1, math.floor(total_count * int(cpu_percents) / 100)))

        if self.platform_info.platform.is_windows and self.build_engine.is_cmake:
            # see https://gitlab.kitware.com/cmake/cmake/-/issues/20564
            args += ["--", "/m" if str(multiprocessing.cpu_count()) == cpu else f"/p:CL_MPcount={cpu}"]
        else:
            args += ["--parallel", cpu]
            target_list = self.root_project.build_profile.project.get().get_config(
                "cpp-tight-ship", "target_type", self.platform_info
            )
            is_interface = all(ext.is_h for ext in self.root_project.build_profile.list_source_types())
            target_type = (
                target_list if target_list else (TargetType.HEADER_LIB if is_interface else TargetType.STATIC_LIB)
            )
            # Use simulator for iPhone
            if self.platform_info.platform.is_ios == "ios" and not target_type.is_executable:
                args += [
                    "--",
                    "-sdk",
                    "iphonesimulator",
                    "-destination",
                    "platform=iOS Simulator,name=iPhone 13,OS=16.2",
                ]
            elif (
                self.platform_info.platform in [BuildPlatforms.LINUX, BuildPlatforms.ANDROID]
                and not self.build_engine.is_ninja
            ):
                # on linux and android, we use make, so sync the output
                args += ["--", "--output-sync=line"]
        log_info("CMAKE Build Command: " + " ".join(args), True, "cmake_build_args")
        try:
            self._run_build(args)
        except EnvironmentRuntimeError:
            raise
        except Exception as e:
            log_fatal(ExternalProcessIssue, f"CMAKE Build Command FAILED due to: {e}", True, "cmake_build_command")

        log_info("CMAKE Build Command Completed:", True, "cmake_build_args")

    def _run_build(self, args):
        if BuildCmdFlags.EXPERIMENTAL in self.cmd_flags:
            subprocess.run(check=True, args=args, **{})
            return

        from helpers.compiler_output_check import CompilerOutputCheck

        CompilerOutputCheck(self, args).run()

    def _get_cmake_configure_args(self):
        """
        Prepares arguments for cmake configuration run
        """
        args = [
            "cmake",
            "-S",
            self.build_path.absolute().as_posix(),
            "-B",
            self.build_path.absolute().as_posix(),
            f"-DCMAKE_BUILD_TYPE={self.configuration.value.capitalize()}",
            "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON",
        ]

        ccache_bin = get_ccache_info(
            cmd_flags=self.cmd_flags, platform=self.platform_info.platform, build_engine=self.build_engine
        )
        if ccache_bin:
            args += [f"-DCMAKE_C_COMPILER_LAUNCHER={ccache_bin}", f"-DCMAKE_CXX_COMPILER_LAUNCHER={ccache_bin}"]

        # first set the build system
        if self.build_engine.is_ninja:
            args += ["-G", "Ninja", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"]
            # if self.platform_info.platform.is_windows:
            #     args += [
            #         "-DCMAKE_NINJA_FORCE_RESPONSE_FILE=ON",
            #         "-DCMAKE_C_USE_RESPONSE_FILE_FOR_INCLUDES=0",
            #         "-DCMAKE_CXX_USE_RESPONSE_FILE_FOR_INCLUDES=1",
            #     ]
            if self.platform_info.platform.is_macos:
                try:
                    sdk_path = subprocess.run(
                        ["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"],
                        capture_output=True,
                        text=True,
                        check=True,
                    ).stdout.strip()
                except subprocess.CalledProcessError:
                    sdk_path = ""  # fallback if xcrun fails
                if sdk_path:
                    args += [f"-DCMAKE_OSX_SYSROOT={sdk_path}"]
                args += ["-DCMAKE_CXX_STANDARD_REQUIRED=ON", "-DCMAKE_CXX_EXTENSIONS=OFF"]
        elif self.platform_info.platform in [BuildPlatforms.MACOS, BuildPlatforms.IOS]:
            # on macos, force Xcode instead of default Make
            args += ["-G", "Xcode"]
        elif self.platform_info.platform.is_android and HOST_IS_WINDOWS:
            # on windows, use ninja to build android
            args += ["-G", "Ninja"]

        # then platform specific variables
        if self.platform_info.platform.is_macos:
            # force the arch, it allows cross compile and avoids
            # issues when build runs under rosetta
            args += [f"-DCMAKE_OSX_ARCHITECTURES={self.platform_info.architecture.value}"]
            # if ccache_bin and self.build_engine.is_ninja:
            #     args += [f"-DCMAKE_C_COMPILER_LAUNCHER={ccache_bin}", f"-DCMAKE_CXX_COMPILER_LAUNCHER={ccache_bin}"]
        elif self.platform_info.platform.is_ios:
            args.append("-DCMAKE_SYSTEM_NAME=iOS")
            target_list = self.root_project.build_profile.project.get().get_config(
                "cpp-tight-ship", "target_type", self.platform_info
            )
            is_interface = all(ext.is_h for ext in self.root_project.build_profile.list_source_types())
            target_type = (
                target_list if target_list else (TargetType.HEADER_LIB if is_interface else TargetType.STATIC_LIB)
            )
            if not target_type.is_executable:  # for executable we dont need simulator setup with tests
                args += [
                    "-DCMAKE_SYSTEM_PROCESSOR=arm64",
                    "-DCMAKE_OSX_SYSROOT=iphonesimulator",
                    "-DCMAKE_XCODE_ATTRIBUTE_ONLY_ACTIVE_ARCH=NO",
                ]
            else:
                args += ["-DCMAKE_SYSTEM_PROCESSOR=arm64", "-DCMAKE_OSX_SYSROOT=iphoneos"]
        elif self.platform_info.platform.is_android:
            android_ndk = get_android_ndk_path()
            args += ["-DCMAKE_VERBOSE_MAKEFILE=ON", "-DANDROID_STL=c++_static"]
            if not android_ndk or android_ndk == "":
                log_fatal(EnvironmentConfigIssue, "androidNDK path not exists!")
            if self.platform_info.architecture.is_arm64:
                args += ["-DANDROID_ABI=arm64-v8a"]
            elif self.platform_info.architecture.is_x86_64:
                args += ["-DANDROID_ABI=x86_64"]
            args += [
                "-DANDROID_PLATFORM=android-23",
                f"-DANDROID_NDK={android_ndk}",
                f"-DCMAKE_TOOLCHAIN_FILE={android_ndk}/build/cmake/android.toolchain.cmake",
            ]
        elif self.platform_info.platform.is_emscripten:
            emscripten_sdk = get_emscripten_sdk_path()
            if not emscripten_sdk or emscripten_sdk == "":
                log_fatal(EnvironmentConfigIssue, "Emscripten NDK path not exists!")
            args += [
                f"-DCMAKE_TOOLCHAIN_FILE={emscripten_sdk}/upstream/emscripten/cmake/Modules/Platform/Emscripten.cmake",
                f"-DCMAKE_CROSSCOMPILING_EMULATOR={emscripten_sdk}/node/15.14.0_64bit/bin/node",
            ]
        elif self.platform_info.platform.is_windows:
            if self.platform_info.compiler == BuildCompiler.CLANG:
                is_llvm_installed, llvm_path = get_llvm_info(self.platform_info.platform)
                if not is_llvm_installed:
                    log_fatal(EnvironmentConfigIssue, "Cannot find LLVM installed")
                    raise EnvironmentConfigIssue("Cannot find LLVM installed")
                args += [
                    f"-DCMAKE_C_COMPILER={llvm_path}/clang-cl.exe",
                    f"-DCMAKE_CXX_COMPILER={llvm_path}/clang-cl.exe",
                ]
            # if ccache_bin and self.build_engine.is_ninja:
            #     args += [f'-DCMAKE_C_COMPILER_LAUNCHER={ccache_bin}', f'-DCMAKE_CXX_COMPILER_LAUNCHER={ccache_bin}']
            if self.platform_info.architecture.is_x86:
                args += ["-A", "Win32"]

        return args

    def cmake_configure(self):
        """
        Run cmake configure command
        """
        if self.build_engine.is_ninja:
            if not check_ninja_available():
                log_fatal(
                    ExternalProcessIssue,
                    "Ninja build engine is not available in system. Please use default cmake engine",
                )
            if self.platform_info.platform.is_windows:
                self._apply_msvc_env(arch="x64")
        args = self._get_cmake_configure_args()
        log_info("CMAKE Configure command: " + " ".join(args), True, "cmake_configure")
        try:
            subprocess.run(check=True, args=args, **{})
        except subprocess.CalledProcessError as e:
            log_fatal(ExternalProcessIssue, f"CMAKE configure failed due to error: {e}", True, "cmake_configure")
        log_info("CMAKE Configure command completed successfully", True, "cmake_configure")

    def get_iosapp_archiver(self):
        """
        Gets ios application configuration or None if we dont have applicable setup for it
        """
        if not self.platform_info.platform.is_ios or not HOST_IS_DARWIN:
            return None
        iosapp_plugin_descriptor = PluginsAccessor().get_plugin_descriptor("iosapp-archive")
        if not iosapp_plugin_descriptor:
            log_warning(
                f'Skip ios app cretion due absent "iosapp-archive" for {self.root_project.json_file.parent} project'
            )
            return None
        return iosapp_plugin_descriptor.plugin_constructor()

    def get_osxapp_archiver(self):
        """
        Gets OSX application configuration or None if we dont have applicable setup for it
        """
        if not self.platform_info.platform.is_macos or not HOST_IS_DARWIN:
            return None
        osxapp_plugin_descriptor = PluginsAccessor().get_plugin_descriptor("osxapp-archive")
        if not osxapp_plugin_descriptor:
            log_warning(
                f'Skip osx app cretion due absent "osxapp-archive" for {self.root_project.json_file.parent} project'
            )
            return None
        return osxapp_plugin_descriptor.plugin_constructor()

    def pretty_print(self):
        """
        Runs pretty-print build plugin
        """
        pretty_print_plugin_descriptor = PluginsAccessor().get_plugin_descriptor("pretty-print")
        if not pretty_print_plugin_descriptor:
            return
        pretty_print_plugin_descriptor.plugin_constructor().build(self)

    def gradle_build(self):
        """
        Runs gradle build command
        """
        if BuildCmdFlags.DEV_GENERATE in self.cmd_flags:
            log_info("Skip build process since dev-generate mode specified")
            return
        gradle_plugin_descriptor = PluginsAccessor().get_plugin_descriptor("gradle-build")
        if not gradle_plugin_descriptor:
            log_error(f'Failed to get "gradle-plugin" for {self.root_project.json_file.parent} project')
        gradle_plugin_descriptor.plugin_constructor().build(self)

    def cmake_build(self):
        """
        Runs cmake build command
        """
        if BuildCmdFlags.DEV_GENERATE in self.cmd_flags:
            log_info("Skip build process since dev-generate mode specified")
            return
        try:
            if BuildCmdFlags.PROFILE_BUILD in self.cmd_flags:
                self._cmake_build_args_timming()
            else:
                self._cmake_build_args()
        except (subprocess.CalledProcessError, WarningAsError) as e:
            log_fatal(ExternalProcessIssue, f"build triggered by cmake failed due to error: {e}")

    def get_project_name_by_path(self, project_json: Path):
        """
        Returns project name for current projects (root+deps) which has appropriate path or nothing if not found
        """
        if self.root_project.json_file.absolute() == project_json.absolute():
            return self.root_project.build_profile.project.get().name.get()
        else:
            for dep_project in self.dependencies.values():
                if dep_project.json_file.absolute() == project_json.absolute():
                    return dep_project.build_profile.project.get().name.get()
        log_debug(f"Project {project_json.as_posix()} without name", component_name=self.__class__.__name__)

    def get_dependencies_jsons_for_project(self, sarge_json: Path):
        """
        Gets list of dependencies json Paths for project (defined by sarge.json file)
        """
        if self.root_project.json_file.absolute() == sarge_json.absolute():
            if self.root_project.build_profile.dependencies.has_value():
                return [
                    get_sarge_project_file(self.repo_root_path / dep_of_dep.name.get())
                    for dep_of_dep in self.root_project.build_profile.dependencies.get()
                    if dep_of_dep.supports_platform(self.platform_info)
                ]
        else:
            for dep in self.dependencies.values():
                if dep.json_file.absolute() == sarge_json.absolute():
                    if dep.build_profile.dependencies.has_value():
                        return [
                            get_sarge_project_file(self.repo_root_path / dep_of_dep.name.get())
                            for dep_of_dep in dep.build_profile.dependencies.get()
                            if dep_of_dep.supports_platform(self.platform_info)
                        ]
        log_debug(f"Project {sarge_json.as_posix()} without dependencies", component_name=self.__class__.__name__)
        return []

    def get_dependencies_names_for_project(self, sarge_json: Path):
        """
        Gets list of dependencies name for project (defined by sarge.json file)
        """
        if self.root_project.json_file.absolute() == sarge_json.absolute():
            if self.root_project.build_profile.dependencies.has_value():
                return [
                    self.get_project_name_by_path(get_sarge_project_file(self.repo_root_path / dep_of_dep.name.get()))
                    for dep_of_dep in self.root_project.build_profile.dependencies.get()
                    if dep_of_dep.supports_platform(self.platform_info)
                    and self.get_project_name_by_path(
                        get_sarge_project_file(self.repo_root_path / dep_of_dep.name.get())
                    )
                ]
        else:
            for dep in self.dependencies.values():
                if dep.json_file.absolute() == sarge_json.absolute():
                    if dep.build_profile.dependencies.has_value():
                        return [
                            self.get_project_name_by_path(
                                get_sarge_project_file(self.repo_root_path / dep_of_dep.name.get())
                            )
                            for dep_of_dep in dep.build_profile.dependencies.get()
                            if dep_of_dep.supports_platform(self.platform_info)
                            and self.get_project_name_by_path(
                                get_sarge_project_file(self.repo_root_path / dep_of_dep.name.get())
                            )
                        ]
        log_debug(f"Project {sarge_json.as_posix()} without dependencies", component_name=self.__class__.__name__)
        return []

    # TBD Move to manager or appropriate test plugin

    def collect_tests_info(self):
        """
        Collects unit tests information either from test json or for all builable cpp tests
        """
        unit_tests: Dict[Path, UnitTestsManager] = {}

        def add_ut_project_manager(project, all_names):
            config = project.build_profile.project.get().get_plugin_config("sixit-cpp-test", self.platform_info)
            if not config:
                return
            unit_tests[project.json_file.parent] = UnitTestsManager(
                project.json_file.parent,
                project.build_profile.project.get().name.get(),
                self.bin_build_path,
                self.lib_build_path,
                self.build_path,
                self.platform_info,
                "static",
            )
            unit_tests[project.json_file.parent].parse_and_match_tests(all_names, config)

        if BuildCmdFlags.NOTEST in self.cmd_flags:
            log_info("Skip unit tests parsing since NOTEST flag provided")
            return unit_tests

        if "/3rdparty/" not in self.root_project.json_file.parent.absolute().as_posix():
            add_ut_project_manager(self.root_project, [self.root_project.build_profile.project.get().name.get()])
        return copy.deepcopy(unit_tests)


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
