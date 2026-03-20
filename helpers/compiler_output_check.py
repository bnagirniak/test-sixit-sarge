# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import subprocess
import re
from pathlib import Path
from common.types.enums import BuildIssueCode
from common.types.exceptions import raise_environment_issue

from common.utils.log import check_earth_to_sarge_msg, log_error, log_warning, log_info
from common.utils.system import (
    SubProccessOutCheck,
    get_project_repo_root,
    use_err_to_stdout_for_platform,
    get_sarge_project_file,
)
from typing import Tuple
from common.types.build_manager import BuildManager


class CompilerOutputCheck:
    """
    Provides logic which handlers catch of stderr or stdout and delegating output to external callback
    """

    def __init__(self, build_manager: BuildManager, args):
        self.build_manager = build_manager
        self.args = args
        self.env_issues = {}  # using dict as a set with insertion order
        self.warning_lines = {}  # using dict as a set with insertion order
        self.error_lines = {}  # using dict for collect all error lines
        self.handler = (
            self.vs_handler
            if build_manager.platform_info.platform.is_windows
            else self.gradle_handler if build_manager.build_engine.is_gradle else self.gcc_handler
        )
        self.repo_dir = get_project_repo_root(Path(__file__))
        self.warning_regex = (
            re.compile(r"^(?P<f>.+)\(\d+(?:,\d+)?\) ?: warning (?P<w>C(?P<d>\d+)): .*$")
            if build_manager.platform_info.platform.is_windows
            else re.compile(r"^(?P<f>[^:]+):\d+:\d+: warning: .*\[(?P<w>-W(?P<d>[\w\-#]+))\]$")
        )
        self.error_regex = re.compile(r":\s+error\s+(C\d+)\b")  # for now only for windows visual studio

        err_to_stdout = (
            use_err_to_stdout_for_platform(platform=build_manager.platform_info.platform)
            or build_manager.build_engine.is_ninja
            or build_manager.build_engine.is_gradle
        )

        self.sub_process_checker = SubProccessOutCheck(
            out_put_handlers=[self._handler, check_earth_to_sarge_msg], err_to_stdout=err_to_stdout, check=False
        )

    def _handler(self, line: str):
        if self.handler(line):
            self.warning_lines[line.rstrip()] = None

    def run(self):
        """Runs process with processing of compiler warnings by external handler"""

        self.warning_lines = {}

        proc = self.sub_process_checker.run(self.args)

        for each in self.error_lines:
            log_error(each)

        if self.env_issues:
            message = ""
            for key, value in self.env_issues.items():
                message += f"\nError Code: {key}\nIssues:\n"
                for issue in value:
                    message += f"  - {issue}\n"
            raise_environment_issue(list(self.env_issues.keys()), message)
        elif self.warning_lines:
            log_error(f"[WARNING as ERROR] Following {len(self.warning_lines)} warnings are restricted by build rules:")
            for ind, item in enumerate(self.warning_lines, 1):
                log_warning(f"{ind}:  {item}")

            per_projects = {}
            for line in self.warning_lines:
                m = self.warning_regex.match(line)
                f = Path(m["f"]).resolve()
                while not get_sarge_project_file(f).is_file():
                    f = f.parent
                if f in per_projects:
                    per_projects[f][m["w"]] = None
                else:
                    per_projects[f] = {m["w"]: None}

            for proj, warns in per_projects.items():
                log_info(f"Warnings in project {get_sarge_project_file(proj)}: {', '.join(warns.keys())}")

        if proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, self.args, output="Build process failed!")

    def vs_handler(self, line: str):
        """catcher for MS VS warnings"""
        self._check_error(line)

        if ": error" in line:
            # for certain errors we might trigger runtime env issue so that CI will RETRY build on other machine
            m = self.error_regex.search(line)
            if m and m.group(1) == "C1060":
                self.env_issues.setdefault(BuildIssueCode.ENVIRONMENT_RUNTIME, []).append(
                    "C1060: Out of HEAP memory for compilation.  {line}"
                )
                return False
            runtime_failure_patterns = (
                "failed to execute compile",
                "error reading compile response from server",
                "Failed to read response header",
                "An existing connection was forcibly closed by the remote host",
            )
            if self._has_runtime_env_issue(line, runtime_failure_patterns):
                return False

        if ": warning " not in line:
            return False

        m = self.warning_regex.match(line)
        if not m or "3rdparty" in m["f"] or self.build_manager.build_path.name in m["f"]:
            return False
        # skip attic project
        if any(part in m[1] for part in ["attic\\", "frozen\\", "\\generated\\"]):
            return False

        # ignoring MS VS Warning C4996
        if m["d"] == "4996":
            return False

        file = Path(m["f"])
        if not file.is_relative_to(self.repo_dir):
            return False

        return self._check_flag(file, f"/wd{m['d']}")

    def gradle_handler(self, line: str):
        """catcher for gradle (android) warnings/errors"""
        self._check_error(line)

        if "java.lang.OutOfMemoryError" in line:
            self.env_issues.setdefault(BuildIssueCode.ENVIRONMENT_RUNTIME, []).append(
                f"JAVA Out Of Memory issue: {line}"
            )
            return False
        pattern = re.compile(r"Could not (GET|get resource) 'https?://[^']+'", re.IGNORECASE)
        if pattern.search(line):
            self.env_issues.setdefault(BuildIssueCode.ENVIRONMENT_TEMPORARY_ISSUE, []).append(
                f"Failed to get resource: {line}"
            )
            return False
        return False

    def _has_runtime_env_issue(self, line: str, patterns: Tuple[str, ...]):
        """
        Detect compiler runtime/environment issue patterns in a compiler output line
        and register them as ENVIRONMENT_RUNTIME issues.
        """
        if any(p in line for p in patterns):
            self.env_issues.setdefault(BuildIssueCode.ENVIRONMENT_RUNTIME, []).append(
                f"Compiler/runtime environment issue: {line}"
            )
            return True
        return False

    def gcc_handler(self, line: str):
        """catcher for gcc/clang warnings"""
        self._check_error(line)

        runtime_failure_patterns = (
            "Killed signal terminated program",
            "Segmentation fault",
            "Aborted (core dumped)",
            "terminated by signal",
            "internal compiler error",
            " Terminated",
        )

        if self._has_runtime_env_issue(line, runtime_failure_patterns):
            return False

        if ": warning: " not in line:
            return False

        m = self.warning_regex.match(line)
        if not m or "3rdparty" in m["f"] or self.build_manager.build_path.name in m["f"]:
            return False
        if any(part in m["f"] for part in ["attic/", "frozen/", "/generated/"]):
            return False

        file = Path(m["f"])
        if not file.is_relative_to(self.repo_dir):
            return False

        return self._check_flag(file, f"-Wno-{m['d']}")

    def _check_flag(self, file, flag):
        dep = max(
            (dep for dep in self.build_manager.dependencies.values() if file.is_relative_to(dep.json_file.parent)),
            key=lambda dep: len(dep.json_file.parts),
            default=None,
        )
        if dep:
            conf = "debug" if self.build_manager.configuration.is_debug else "release"
            config_paths = [
                "warning-flags",
                f"variants/{conf}/warning-flags",
                *(f"compiler-specific-warning-flags/{cl}" for cl in ("clang", "gcc", "msvc")),
                *(f"variants/{conf}/compiler-specific-warning-flags/{cl}" for cl in ("clang", "gcc", "msvc")),
            ]
            for config_path in config_paths:
                flags = dep.get_config("cpp-tight-ship", config_path, self.build_manager.platform_info)
                if flags and flag in flags:
                    return False

        return True

    def _check_error(self, line: str):
        if ": error" in line:
            self.error_lines[line.rstrip()] = None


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
