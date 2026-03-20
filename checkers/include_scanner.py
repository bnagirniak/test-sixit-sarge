# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from pathlib import Path
import re
from typing import Dict, Iterable, List, NamedTuple

from common.types.build_manager import BuildManager
from common.types.config_types import SargeProject
from common.types.enums import FileType
from common.utils.log import log_debug, log_error, log_info
from common.utils.system import find_files_with_extension


class IncludeIssue(NamedTuple):
    line_num: int
    missing_dep: bool
    should_be_text: str


class IncludeDirectiveScanner:

    def __init__(self, base_path: Path, is_experimental: bool):
        self.base_path: Path = base_path
        self.include_regex = re.compile(
            "^\\s*#\\s*include\\s+\\\"([^\\\"]+)\\\"|^\\s*#\\s*include\\s+\\<([^\\>]+)\\>")
        self.file_count = 0
        self.error_count = 0
        self.project_name: str = ''
        self.project_error_count = 0
        self.project_include_paths = None
        self.project_path = Path()
        self.is_experimental = is_experimental
        self._log_file_buffer: List[str] = []
        self._projects_with_errors: List[str] = []

    def log_error_text(self, text: str, append_to_last_line: bool = False):
        if append_to_last_line:
            self._log_file_buffer[-1] = self._log_file_buffer[-1] + f"\n{text}"
        else:
            self._log_file_buffer.append(text)

    def final_report(self):
        if self.error_count == 0:
            return
        for line in self._log_file_buffer[:100]:
            log_error(line)

        if len(self._log_file_buffer) > 100:
            log_error(
                f"Scanning found {self.error_count} files with #include directives errors out of {self.file_count} scanned files\nSee file six_it_fix_includes.txt for more details. Please fix all include issues.")
            with open("six_it_fix_includes.txt", 'w', newline='', encoding='utf-8') as log_file:
                for each in self._log_file_buffer:
                    log_file.write(each + '\n')

    def report_issues(self, path: Path, current_file_issues: Iterable[IncludeIssue]):
        if len(current_file_issues) == 0:
            return
        self.error_count += 1
        self.project_error_count += 1
        try:
            path = path.relative_to(self.base_path)
        except:
            pass
        self.log_error_text(
            f"Project '{self.project_name}' File '{path.as_posix()}' contains following include's which are missing (absent deps) or invalid:")
        if any(not issue.missing_dep for issue in current_file_issues):
            for each in current_file_issues:
                if not each.missing_dep:
                    self.log_error_text(
                        f"\tLine {each.line_num}: {each.should_be_text}", True)
        if any(issue.missing_dep for issue in current_file_issues):
            for each in current_file_issues:
                if each.missing_dep:
                    self.log_error_text(
                        f"\tLine {each.line_num}: {each.should_be_text}", True)

    def scan_project(self, manager: BuildManager, project: SargeProject):
        """
        Scans includes for specifiec project
        """
        # skip check for 3rdparty projects
        parent_path = project.json_file.parent.as_posix()
        if (project.is_test_dependency or any(p in parent_path for p in ["/3rdparty", "/attic/", "/frozen/"])):
            return
        config = project.build_profile.project.get().get_plugin_config(
            "include-checker", manager.platform_info)
        if not config:
            log_error(
                f'Failed to get include-checker configuration for {project.json_file.as_posix()}')
        all_include_paths = [project.json_file.parent, *[
            dep.parent for dep in manager.get_dependencies_jsons_for_project(project.json_file)]]
        self.begin_project(project.build_profile.project.get(
        ).name.get(), all_include_paths, project.json_file.parent)
        sys_config = config.get_config('exclude_sys_headers')
        user_config = config.get_config('exclude_user_headers')
        log_info(f'Process includes for {project.json_file.parent.as_posix()}')
        root_deps = manager.get_dependencies_jsons_for_project(manager.root_project.json_file)
        files = project.build_profile.get_files_by_type_platform(
            {FileType.CPP, FileType.C, FileType.H, FileType.OBJCPP, FileType.PCH}, manager.configuration, manager.platform_info, project.json_file.parent, root_deps)
        if project.has_tests:
            for ext in [FileType.CPP, FileType.C, FileType.H, FileType.OBJCPP, FileType.PCH]:
                files.extend([i for i in find_files_with_extension(project.test_directory, ext.value)])
        for file in files:
            self.scan_file(file, sys_config if sys_config else {},
                           user_config if user_config else {})

    def begin_project(self, proj_name: str, include_paths: Iterable[Path], project_path: Path):

        self.project_name = proj_name
        self.project_error_count = 0
        self.project_include_paths = include_paths
        self.project_path = project_path

    def validate_include_by_dirs(self, include: Path):
        """Checks if include was related to deps paths"""
        def is_relative_to(path: Path, parent_path: Path):
            try:
                path.relative_to(parent_path)
                return True
            except:
                return False

        include = include.resolve()
        if not include.exists() or not include.is_file():
            return False
        # Stage 1. Check that include is relative to current project directory
        if is_relative_to(include, self.project_path):
            return True
        # Stage 2. Check if we have 3rdparty and it belongs either to global 3rdparty ot project level 3rdparty
        elif '3rdparty' in include.parts and not is_relative_to(include, self.base_path / '3rdparty'):
            return False
        # Stage 3. Try find at least one dep include dir
        return any(is_relative_to(include, include_path) for include_path in self.project_include_paths)

    def filter_issues(self, path: Path, current_file_issues: Iterable[IncludeIssue]):
        """
        Checks if particular detected issue should be skipped (eg for sixit or some other projects and conditions)
        """
        if not any(item in path.absolute().as_posix() for item in ["/sixit/", "/infrastructure/"]):
            return current_file_issues
        filtered_list = []
        with open(path, 'r', encoding='utf-8') as target_file:
            all_lines = target_file.readlines()
            for issue in current_file_issues:
                if issue.line_num > 1 and issue.line_num <= len(all_lines) and any(pattern in all_lines[issue.line_num-2] for pattern in ["_USE_EXTERNAL_"]):
                    continue
                filtered_list.append(issue)
        return filtered_list

    def scan_file(self, path: Path, exclude_sys_headers: Dict[str, List[str]], exclude_user_headers: Dict[str, List[str]]):
        if not path.exists() or path.is_dir():
            return
        # skip check for 3rdparty
        if any(item in path.absolute().as_posix() for item in ["/3rdparty/", "sixit/sarge", "/build/", "/generated"]):
            return
        self.file_count += 1

        current_file_issues = []
        test_parts = {"test", "tests", "testing"}

        current_base = path.parent
        with open(path, 'r', encoding='utf-8') as f:

            line = 0
            for l in f:
                line += 1
                m = self.include_regex.search(l)
                if m:
                    inc_user = m.group(1)
                    inc_sys = m.group(2)

                    # if user include exists then check that it belongs to project dependencies
                    # if user include doesnt exists of is incorrect - its issue with include
                    if inc_user:
                        if any([True for headers_list in exclude_user_headers.values() if inc_user in headers_list]):
                            log_debug(
                                f"Header {inc_user} found in white-list ('exclude_user_headers' config) for IncludeChecker")
                            continue

                        if (current_base / inc_user).exists():
                            if self.validate_include_by_dirs(current_base / inc_user):
                                if any(part in test_parts for part in (current_base / inc_user).parts) and not any(part in path.absolute().as_posix() for part in test_parts):
                                    current_file_issues.append(IncludeIssue(
                                        line, False, f'"{inc_user}" is a test header and cannot be used in {path}'))
                                pass
                            else:
                                current_file_issues.append(
                                    IncludeIssue(line, True, l))
                        elif (self.base_path / inc_user).exists():
                            if self.validate_include_by_dirs(self.base_path / inc_user):
                                if any(part in test_parts for part in (self.base_path / inc_user).parts) and not any(part in path.absolute().as_posix() for part in test_parts):
                                    current_file_issues.append(IncludeIssue(
                                        line, False, f'"{inc_user}" is a test header and cannot be used in {path}'))
                                pass
                            else:
                                current_file_issues.append(
                                    IncludeIssue(line, True, l))
                        elif any([True for headers_list in exclude_sys_headers.values() if inc_user in headers_list]):
                            current_file_issues.append(IncludeIssue(
                                line, False, f'"{inc_user}" should be standart (system) include <{inc_user}>'))
                        else:
                            current_file_issues.append(
                                IncludeIssue(line, False, l))

                    elif inc_sys:
                        try_qt = inc_sys.partition('/')
                        if try_qt[0].startswith('Qt') and try_qt[1] == '/':
                            # this is qt include let it go
                            pass
                        elif any([True for headers_list in exclude_sys_headers.values() if inc_sys in headers_list]):
                            log_debug(
                                f"Header {inc_sys} found in white-list ('exclude_sys_headers' config) for IncludeChecker")
                            pass
                        elif (current_base / inc_sys).exists() or (self.base_path / inc_sys).exists():
                            current_file_issues.append(IncludeIssue(
                                line, False, f'<{inc_sys}> should be user include "{inc_sys}"'))
                        else:
                            current_file_issues.append(
                                IncludeIssue(line, False, l))

        self.report_issues(path, self.filter_issues(path, current_file_issues))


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
