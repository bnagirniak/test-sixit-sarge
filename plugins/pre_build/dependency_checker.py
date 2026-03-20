# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco
import copy
import re
from pathlib import Path
from dataclasses import dataclass, field
from time import time
from typing import Any, Dict, List, Optional, Set

from common.interfaces.prebuild_plugin_interface import PrebuildPluginInterface
from common.types.build_manager import BuildManager
from common.types.enums import FileType, BuildCmdFlags
from common.types.json_property import JsonProperty
from common.types.config_types import SargeProject
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.log import log_debug, log_error, log_warning, log_info
from common.interfaces.base_plugin_config import BasePluginConfig
from common.utils.system import (
    expand_config_path_string,
    find_files_with_extension,
    get_project_repo_root,
    is_subdir,
    get_sarge_project_file,
)
from helpers.sarge_json_parser import SargeJsonParser


class DependencyCheckerPlugin(PrebuildPluginInterface):
    """
    Provides basic SIXIT dependencies check logic for SARGE projects
    This plugin doesnt provides any configuration types
    """

    @dataclass
    class DependencyCheckerConfig(BasePluginConfig):
        """
        Dependency checker filter configuration
        """

        restricted_paths: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())
        excluded_libraries: JsonProperty[List[str]] = field(default_factory=lambda: JsonProperty[List[str]]())

        @property
        def excluded_libraries_info(self):
            return self.excluded_libraries.get() if self.excluded_libraries.has_value() else []

        @property
        def restricted_paths_info(self):
            return self.restricted_paths.get() if self.restricted_paths.has_value() else []

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                return self
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("excluded_libraries", list), ("restricted_paths", list)])
            self.validate_signature(plugin_config)
            if "excluded-libraries" in plugin_config:
                self.excluded_libraries.value = plugin_config["excluded-libraries"]
            if "restricted-paths" in plugin_config:
                self.restricted_paths.value = plugin_config["restricted-paths"]
            return self

    @staticmethod
    def name():
        return "dependency-checker"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SARGE Dependency Check plugin for validation project dependencies",
            DependencyCheckerPlugin,
            DependencyCheckerPlugin.DependencyCheckerConfig,
        )

    def _restricted_deps(self, manager: BuildManager):
        """
        Checks that we dont use any restricted dependencies
        """
        project = manager.root_project
        if not project.build_profile.dependencies.has_value():
            return
        if restricted_paths_cfg := project.build_profile.project.get().get_config(
            self.name(), "restricted_paths", manager.platform_info
        ):
            for dep in project.build_profile.dependencies.get():
                dep_path = (get_project_repo_root(project.json_file) / dep.name.get()).as_posix()
                if len(restricted_paths_cfg) > 0 and any(p in dep_path for p in restricted_paths_cfg):
                    log_error(
                        f"Project {project.json_file.as_posix()} uses restricted dep from list: {restricted_paths_cfg}"
                    )

    def _missing_dependencies_check(
        self, manager: BuildManager, project: SargeProject, collected_deps: Optional[Dict[str, Set[str]]] = None
    ):
        """
        Validate root project dependencies
        Root project must contain all deps not only direct bu also indirect
        """
        if not project.build_profile.dependencies.has_value() or project.is_test_dependency:
            return
        is_root = False
        deps = set()
        for dep in project.build_profile.dependencies.get():
            if not dep.supports_platform(manager.platform_info):
                continue
            proj_path = get_sarge_project_file(get_project_repo_root(project.json_file) / dep.name.get())
            deps.add((manager.get_project_name_by_path(proj_path), proj_path))
        if collected_deps is None:
            is_root = True
            collected_deps = {}
        for name, path in deps:
            if name in collected_deps:
                collected_deps[name].add(project.json_file.as_posix())
                continue
            collected_deps.setdefault(name, set()).add(project.json_file.as_posix())
            self._missing_dependencies_check(manager, SargeJsonParser.safe_parse_sarge_json(path), collected_deps)
        if is_root:
            for dep_name, projects in collected_deps.items():
                if not any(dep_name == name for name, _ in deps):
                    project_list = "\n".join(f"- {p}" for p in projects)
                    log_error(
                        f"Project {dep_name} should be specified in {project.json_file.as_posix()} file"
                        f" as a dependency since following projects use it:\n{project_list}"
                    )

    def _cross_dependency_check(
        self, manager: BuildManager, project: SargeProject, chain: List[str] = [], excluded_libs: List[str] = []
    ):
        """
        Checks cross dependency presence
        """
        path_str = project.json_file.absolute().as_posix()
        if project.is_test_dependency or any(p in path_str for p in ["/3rdparty", "/attic/", "/frozen/"]):
            return
        log_debug(f"Dependency check for {'->'.join(chain)}")
        project_name = project.build_profile.project.get().name.get()
        if excluded_libs_cfg := project.build_profile.project.get().get_config(
            self.name(), "excluded_libraries", manager.platform_info
        ):
            excluded_libs.extend(excluded_libs_cfg)
        else:
            log_debug(f'Plugin {self.name()} for {project_name} doesnt have "excluded_libs" cfg parameter')
        if project_name in chain:
            if set(excluded_libs) & set(chain):
                log_warning(f"Found circular dependencies: {'->'.join(chain)}->{project_name}")
            else:
                log_error(f"Found circular dependencies: {'->'.join(chain)}->{project_name}")
            return
        chain.append(project_name)
        for sub_project_name in manager.get_dependencies_names_for_project(project.json_file):
            dep_found = False
            for dep in manager.dependencies.values():
                if dep.build_profile.project.get().name.get() == sub_project_name:
                    dep_found = True
                    self._cross_dependency_check(manager, dep, chain)
                    break
            if not dep_found:
                log_error(
                    f"Didn't find dependency {sub_project_name} for project {project_name} (Chain: {'->'.join(chain)})"
                )
        chain.pop()

    def _detect_unused_dependencies(self, build_manager: BuildManager):
        """Collect all projects referenced by includes across all source files in all projects."""
        include_regex = re.compile('^\\s*#\\s*include\\s+\\"([^\\"]+)\\"|^\\s*#\\s*include\\s+\\<([^\\>]+)\\>')

        def find_longest_parent(inc: Path) -> Path | None:
            current = inc.parent  # start from directory of the file
            while current != current.parent:  # stop at filesystem root
                candidate = get_sarge_project_file(current)
                if candidate.exists():
                    return candidate.parent  # without sarge.json
                current = current.parent
            return None

        def get_includes(file: Path):
            result: Set[str] = set()
            with open(file, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if m := include_regex.search(line):
                        result.add(m.group(1) or m.group(2))
            return result

        def match_project(all_projects: List[SargeProject], include: str):
            path = None
            if Path(include).is_absolute() and Path(include).exists():
                path = Path(include)
            elif (build_manager.repo_root_path / include).exists():
                path = (build_manager.repo_root_path / include).absolute()
            else:
                for project in all_projects:
                    if (project.json_file.parent / include).exists():
                        path = (project.json_file.parent / include).absolute()
                        break
            if not path:
                return None
            return find_longest_parent(path)

        def parse_projects_from_includes(
            project: SargeProject, all_projects: List[SargeProject], root_deps: List[Path]
        ):
            result = []
            files = project.build_profile.get_files_by_type_platform(
                {FileType.CPP, FileType.C, FileType.H, FileType.OBJCPP, FileType.PCH},
                build_manager.configuration,
                build_manager.platform_info,
                project.json_file.parent,
                root_deps,
            )
            if project.has_tests:
                for ext in [FileType.CPP, FileType.C, FileType.H, FileType.OBJCPP, FileType.PCH]:
                    files.extend([i for i in find_files_with_extension(project.test_directory, ext.value)])
            for file in files:
                for include in get_includes(file):
                    if matched_project := match_project(all_projects, include):
                        result.append(matched_project)
            return result

        def is_copy_src_child(parent: Path, child: Path):
            expanded_path = Path(
                expand_config_path_string(
                    child.as_posix(),
                    build_manager.root_project_path,
                    build_manager.configuration,
                    build_manager.platform_info,
                )
            )
            if not is_subdir(expanded_path, parent):
                return False
            if find_longest_parent(expanded_path) == parent:
                return True
            return False

        def has_copy_files_rules(dependency: Path):
            project = build_manager.root_project
            if not project.build_profile.source_files.has_value() or len(project.build_profile.source_files.get()) == 0:
                return False
            for sf in project.build_profile.source_files.get():
                if not sf.match_setup(build_manager.configuration, build_manager.platform_info):
                    continue
                if sf.copy_files.has_value():
                    for cp in sf.copy_files.get():
                        if cp.src.has_value() and is_copy_src_child(dependency, cp.src.get()):
                            return True
            return False

        used_projects: Set[Path] = set()
        all_projects = [build_manager.root_project] + list(build_manager.dependencies.values())
        root_deps = build_manager.get_dependencies_jsons_for_project(build_manager.root_project.json_file)
        for project in all_projects:
            if "3rdparty" in project.json_file.as_posix():
                used_projects.add(project.json_file.parent)
            else:
                parsed_projects = parse_projects_from_includes(project, all_projects, root_deps)
                if not parsed_projects:
                    # Check if project has copy files in root sarge, if project has copy files rules then mark as used
                    if has_copy_files_rules(project.json_file.parent.resolve().absolute()):
                        used_projects.add(project.json_file.parent.resolve().absolute())
                for parsed_proj in parsed_projects:
                    used_projects.add(parsed_proj.resolve().absolute())
        if build_manager.root_project.build_profile.dependencies.has_value():
            for project in build_manager.root_project.build_profile.dependencies.get():
                if project.supports_platform(build_manager.platform_info):
                    if (build_manager.repo_root_path / project.name.get()).absolute() not in used_projects:
                        log_error(
                            f'Project "{build_manager.root_project.build_profile.project.get().name.get()}" '
                            f'has dependency  "{project.name.get()}" but its not used either in'
                            " main project or its dependencies. Please remove it from"
                            f'"{build_manager.root_project.build_profile.project.get().name.get()}" sarge.json file'
                        )

    def execute(self, build_manager: BuildManager):
        """
        Performs project PRE-build action according to provided build setup
        """
        if BuildCmdFlags.DIRTY in build_manager.cmd_flags:
            log_info("Skip dependency validation since build is DIRTY")
            return
        start = time()
        self._restricted_deps(build_manager)
        self._cross_dependency_check(build_manager, build_manager.root_project)
        self._missing_dependencies_check(build_manager, build_manager.root_project)
        self._detect_unused_dependencies(build_manager)
        log_debug(f"Dependency Checker time: {time() - start:.3f}s")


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
