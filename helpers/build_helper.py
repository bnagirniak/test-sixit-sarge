# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
from pathlib import Path
from typing import List, Dict
from functools import cmp_to_key

from common.types.enums import BuildCmdFlags, PluginType, SourceControlType, StageType
from common.types.exceptions import JsonConfigValueIssue, PluginAccessIssue
from common.interfaces.base_plugin_config import BasePluginConfig
from common.utils.log import (
    init_logger,
    log_debug,
    log_error,
    log_trace,
    log_info,
    log_warning,
    reported_errors,
    log_time_info,
)
from common.utils.system import PlatformInfo, get_project_repo_root, log_environment, get_sarge_project_file
from helpers.cmd.build_arguments import BuildArguments
from helpers.sarge_json_parser import SargeJsonParser, SargeProject
from helpers.plugins_accessor import PluginsAccessor

# Defines stateless helper functions to perform build process


def checkout(cmd_args: BuildArguments, dependencies: List[Path] = []):
    """
    Performs dependencies checkout via source control (SVN) plugin

    Arguments:
        dependencies (List[Path]): List of deps to be checkout for current build profile
        root_project_path (Path): Path to root project (or cwd)
    """
    root_project_path = cmd_args.project_directory
    if not root_project_path:
        raise PluginAccessIssue("Cannot do checkout since in project_directory is missing in arguments")
    with log_time_info("checkout"):

        repo_root = get_project_repo_root(root_project_path, SourceControlType.SVN.value)
        log_debug(f"Detected repo root folder: {repo_root.absolute().as_posix()}")
        sc_plugin = PluginsAccessor().get_plugin_descriptor(SourceControlType.SVN.value).plugin_constructor()
        if sc_plugin.type() is not PluginType.SOURCE_CONTROL:
            raise PluginAccessIssue(f"Obtain plugin with wrong type '{sc_plugin.type().value}' for name 'svn'")

        log_debug(f"Checkout root project {root_project_path.as_posix()}, and dependencies")
        co = [root_project_path.relative_to(repo_root)] + dependencies
        sc_plugin.checkout_project(cmd_args.platform, cmd_args.configuration, repo_root, co)


def validate_platform_configuration(platform_info: PlatformInfo, targets: List[BasePluginConfig]):
    """
    Checks if for particular configurations we can use appropriate platform

    Arguments:
        platform_info (PlatformInfo): Platform which we want to verify
        targets (List[BasePluginConfig]): List of possible targets to execute
    Returns:
        True if at least one target which matches platform was found
    """
    return any(not target.platform.has_value() or (target.platform.value == platform_info) for target in targets)


def validate_cmd_platform(cmd_args: BuildArguments, project: SargeProject):
    """
    Validates command line platform value with supported target configuration for particular project
    Arguments:
        cmd_args (BuildArguments): CMD parameters for SARGE build
        project (BuildProfile): Project to be verified for support of particular platform
    """
    platform = cmd_args.platform
    if not project.build_profile.project.value:
        raise JsonConfigValueIssue("Project configuration is missing in parsed json")
    elif not project.build_profile.project.value.targets.value:
        raise JsonConfigValueIssue("Missing targets configs for project 'project.project.name.value'")
    elif not validate_platform_configuration(platform, project.build_profile.project.value.targets.value):
        raise JsonConfigValueIssue(
            f"Project '{project.build_profile.project.value.name.value}' dont supports"
            f" target '{platform.platform.value}_{platform.architecture.value}'"
        )


def prepare_test_artifacts(cmd_args: BuildArguments, root_project: SargeProject, loaded_deps: Dict[Path, SargeProject]):
    """
    Iterates over all test plugins and in creates zip artifact
    """
    from common.interfaces.test_runner_plugin_interface import TestRunnerPluginInterface
    from common.types.build_manager import BuildManager

    for plugin in root_project.build_profile.project.get().iterate_target_plugins(
        cmd_args.platform, PluginType.TEST, TestRunnerPluginInterface
    ):
        plugin.zip_test_artifact(
            copy.deepcopy(
                BuildManager(
                    cmd_args.platform,
                    cmd_args.configuration,
                    cmd_args.engine,
                    cmd_args.stage,
                    cmd_args.flags,
                    root_project,
                    loaded_deps,
                    plugin.name(),
                )
            )
        )


def execute_jobs(
    cmd_args: BuildArguments, root_project: SargeProject, loaded_deps: Dict[Path, SargeProject], plugin_type: PluginType
):
    """
    Iterates over user parameters and map them to project configuration
    If some parameter is not mapped eg json config dont support dubug type then we will report about failed job.
    If validation passes we will try to run build of such configuration

    Arguments:
        cmd_args (BuildArguments): CMD parameters for SARGE build
        root_project (BuildProfile): Profile for root project to be build
        loaded_deps (Dict[str, SargeProject]): Collection of parsed dependencies to build
                                               root project or its dependencies
        plugin_type (PluginType): Type of plugins to be run
    """
    from common.interfaces.executing_plugin_interface import ExecutingPluginInterface

    if not root_project.build_profile.project.has_value():
        log_error("No root project found for job execution")
        return
    validate_cmd_platform(cmd_args, root_project)
    for profile in loaded_deps.values():
        validate_cmd_platform(cmd_args, profile)
    from common.types.build_manager import BuildManager

    for plugin in root_project.build_profile.project.get().iterate_target_plugins(
        cmd_args.platform, plugin_type, ExecutingPluginInterface
    ):
        if not plugin:
            log_debug(f"Skip root project executing for [{plugin_type.value};{cmd_args.platform}]")
            continue
        build_info = copy.deepcopy(
            BuildManager(
                cmd_args.platform,
                cmd_args.configuration,
                cmd_args.engine,
                cmd_args.stage,
                cmd_args.flags,
                root_project,
                loaded_deps,
                plugin.name(),
            )
        )
        if not plugin.can_execute(build_info):
            continue

        log_info(
            f"Run {plugin_type.value} job '{plugin.name()}' for root project"
            f" '{root_project.build_profile.project.get().name.get()}' configuration:"
            f" {cmd_args.platform.platform.value}_{cmd_args.platform.architecture.value}_{cmd_args.configuration.value}"
        )
        with log_time_info(plugin.name()):
            plugin.execute(copy.deepcopy(build_info))


def load_project_dependencies(
    platform: PlatformInfo,
    root_project_name: str,
    project: SargeProject,
    loaded_deps: Dict[Path, SargeProject],
    test_dependency=None,
):
    """
    Recursively loads all project dependencies into loaded_deps

    Arguments:
        root_project_name (str): Name of main project target
        project (SargeProject(build_profile, json_file)): Loaded (parsed) build configuration profile
        loaded_deps (Dict[Path, SargeProject]): Loaded dependencies stored by Path
    """

    def process_dependency(dependency, is_test_dependency):
        dep_name = Path(dependency.name.get().as_posix().strip("/\\"))
        if dep_name in loaded_deps:
            # if project was loaded earlier as test dep but now we consider it as one of work deps - change status
            if loaded_deps[dep_name].is_test_dependency and not is_test_dependency:
                loaded_deps[dep_name].is_test_dependency = False
            return
        dep_json = get_sarge_project_file(get_project_repo_root(project.json_file) / dependency.name.get()).absolute()
        if not dep_json.exists():
            log_error(
                f"Project '{dep_name.as_posix()}' is specified as dependency but doesnt have 'sarge.json' file."
                f"\nPossible reason that this project '{dep_name.as_posix()}' is missing"
                f" in {root_project_name} sarge.json file as dependency"
            )
            return
        try:
            dep_build_profile = SargeJsonParser.safe_parse_sarge_json(dep_json, is_test_dependency)
            # Check first if there are not cross deps with root project
            if not is_test_dependency and dep_build_profile.build_profile.project.get().name.get() == root_project_name:
                log_warning(
                    f"Project {root_project_name} has cross dependency on "
                    f"itself via {project.build_profile.project.get().name.get()}"
                )
            loaded_deps[dep_name] = dep_build_profile
            load_project_dependencies(platform, root_project_name, dep_build_profile, loaded_deps, is_test_dependency)
        except Exception as e:
            log_error(f"Project '{dependency.name.get().as_posix()}/sarge.json' failed to load due error: {e}")

    # Regular project dependencies
    if project.build_profile.dependencies.has_value() and len(project.build_profile.dependencies.get()) > 0:
        for dependency in project.build_profile.dependencies.get():
            # TBD: maybe its better to add all deps and filter them later?
            # But it means we need to have some filtering mechanism for deps...
            # For now we simply skip deps not supported by current user build request
            if not dependency.supports_platform(platform):
                continue
            process_dependency(dependency, False if test_dependency is None else test_dependency)
    else:
        log_debug(
            f"Project {project.build_profile.project.value if project.build_profile.project.value else 'NA'} "
            f"doesnt have dependencies to parse"
        )
    # Load possible test dependencies
    if test_config := project.build_profile.project.get().get_plugin_config("sixit-cpp-test", platform):
        if test_deps := test_config.get_config("test_dependencies"):
            for test_dep in test_deps:
                if test_dep.supports_platform(platform):
                    process_dependency(test_dep, True)


def build():
    """
    Build Flow:
     - parse arguments
     - parse configs
     - checkout deps by SVN plugin
     - load dependencies configs
     - trigger build per user cmd arguments
    """
    cmd_args = BuildArguments.parse()
    init_logger(cmd_args.log_level)
    log_info(f"Command Line Parameters:\n{cmd_args}", component_name="build.py")
    log_environment()
    # TBD: exclude game_platform_abstraction when TR-5411 will be done
    # since its test dependency and we need to reorganise checkout feature
    # and not cmd_args.sarge_project_file.exists():
    if BuildCmdFlags.SMARTCO in cmd_args.flags:
        log_info(f"Checkout project {cmd_args.project_directory.as_posix()}")
        checkout(cmd_args, [])
    sarge_project = SargeJsonParser.safe_parse_sarge_json(cmd_args.sarge_project_file)
    log_trace(f"Processed Build Profile ({sarge_project.json_file.as_posix()}):\n{sarge_project.build_profile}")

    loaded_deps: Dict[Path, SargeProject] = {}
    if StageType.DEPLOY not in cmd_args.stage:
        if BuildCmdFlags.SMARTCO in cmd_args.flags:
            deps = [Path("sixit/game_platform_abstraction"), Path("sixit/rw"), Path("sixit/core")]
            if sarge_project.build_profile.dependencies.has_value():
                deps += [dep.name.get() for dep in sarge_project.build_profile.dependencies.get()]
            log_info(
                f"Checkout project dependencies ({len(deps)} items to check)"
                f" for {cmd_args.sarge_project_file.as_posix()}"
            )
            checkout(cmd_args, deps)

        with log_time_info("load_project_dependencies"):
            load_project_dependencies(
                cmd_args.platform, sarge_project.build_profile.project.get().name.get(), sarge_project, loaded_deps
            )

    # sort dependencies by their internal dependency between each other
    def deps_cmp(x, y):
        x_path, x_dep = x
        y_path, y_dep = y
        if x_dep.build_profile.dependencies.has_value():
            if any(dep.name.get() == y_path for dep in x_dep.build_profile.dependencies.get()):
                return 1
        if y_dep.build_profile.dependencies.has_value():
            if any(dep.name.get() == x_path for dep in y_dep.build_profile.dependencies.get()):
                return -1
        return 0

    deps_list = sorted(loaded_deps.items(), key=cmp_to_key(deps_cmp))
    loaded_deps = {path: dep for path, dep in deps_list}
    for job_type in (PluginType.PRE_BUILD, PluginType.BUILD, PluginType.TEST, PluginType.POST_BUILD):
        # do no execute any type of job if previosuly any errors were reported
        if reported_errors() > 0:
            return
        execute_jobs(cmd_args, sarge_project, loaded_deps, job_type)

    # If needed (build test without test run) prepare test artifacts
    if StageType.BUILD in cmd_args.stage and StageType.TEST not in cmd_args.stage:
        prepare_test_artifacts(cmd_args, sarge_project, loaded_deps)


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
