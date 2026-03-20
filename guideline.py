# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import argparse
import copy
from pathlib import Path
from typing import Dict, List

from common.types.config_types import SargeProject
from common.types.enums import BuildEngine, LogLevel, PluginType, SourceControlType
from common.types.string_config_type import ConfigurationType
from common.types.build_manager import BuildManager
from common.utils.system import (
    PlatformInfo,
    get_project_repo_root,
    parse_single_platform,
    resolve_native_arch,
    resolve_native_platform,
    get_sarge_project_file,
)
from common.utils.log import init_logger, log_error, log_info, log_time_info, reported_errors, reported_warnings
from helpers.build_helper import load_project_dependencies
from helpers.sarge_json_parser import SargeJsonParser
from helpers.plugins_accessor import PluginsAccessor
from common.types.exceptions import PluginAccessIssue


def create_cmd_arguments():
    """
    Creates command line arguments for guideline checker script
    """
    # Parse command-line arguments
    parser = argparse.ArgumentParser(
        description="SIXIT Guideline tool.\nThis tool validates SARGE C++ projects against SIXIT C++ coding policies to ensure guideline compliance.\n\nCopyright (C) 2025 Six Impossible Things Before Breakfast Limited. All rights reserved."
    )
    parser.add_argument(
        "--log-level", choices=[ll.value for ll in LogLevel], default=LogLevel.INFO.value, help="Log Level mode"
    )
    parser.add_argument(
        "--validate-project", dest="project_path", type=Path, help="Path to directory with project to validate"
    )
    return parser.parse_args()


def checkout_project(root_project_path: Path, dependencies: List[Path] = []):
    """
    Performs dependencies checkout via source control (SVN) plugin
    """
    if not root_project_path:
        raise PluginAccessIssue("Cannot do checkout since in project_directory is missing in arguments")
    with log_time_info("checkout"):
        repo_root = get_project_repo_root(root_project_path, SourceControlType.SVN.value)
        log_info(f"Detected repo root folder: {repo_root.absolute().as_posix()}")
        sc_plugin = PluginsAccessor().get_plugin_descriptor(SourceControlType.SVN.value).plugin_constructor()
        if sc_plugin.type() is not PluginType.SOURCE_CONTROL:
            raise PluginAccessIssue(f"Obtain plugin with wrong type '{sc_plugin.type().value}' for name 'svn'")
        log_info(f"Checkout root project {root_project_path.as_posix()}, and dependencies")
        co = [root_project_path.relative_to(repo_root)] + dependencies
        sc_plugin.checkout_project(parse_single_platform("native"), ConfigurationType("release"), repo_root, co)


def validate_guidelines(project_json: Path):
    """
    Cheks projects for guideline
    """
    sarge_project = SargeJsonParser.safe_parse_sarge_json(project_json)
    log_info(f"Processed Build Profile ({project_json.as_posix()})")
    if sarge_project.build_profile.dependencies.has_value() and len(sarge_project.build_profile.dependencies.get()):
        log_info(
            f"Checkout project dependencies ({len(sarge_project.build_profile.dependencies.get())} items to check)"
        )
        checkout_project(
            project_json.parent, [dep.name.get() for dep in sarge_project.build_profile.dependencies.get()]
        )
    loaded_deps: Dict[Path, SargeProject] = {}
    load_project_dependencies(
        parse_single_platform("native"),
        sarge_project.build_profile.project.get().name.get(),
        sarge_project,
        loaded_deps,
    )
    descriptor = PluginsAccessor().get_plugin_descriptor("guideline-checker")
    plugin = descriptor.plugin_constructor()
    log_info(
        f"Run guideline check for sarge project '{sarge_project.build_profile.project.get().name.get()}' platform: {resolve_native_platform().value} {resolve_native_arch().value}"
    )
    plugin.execute(
        copy.deepcopy(
            BuildManager(
                PlatformInfo(),
                ConfigurationType("release"),
                BuildEngine.CMAKE,
                set(),
                set(),
                sarge_project,
                loaded_deps,
                plugin.name(),
            )
        )
    )
    if reported_warnings() > 0:
        log_info(
            f"There are {reported_warnings()} warnings. Its not blocking but WARNINGS needs to be fixed too, please take a look on them if they can be fixed."
        )
    if reported_errors() > 0:
        log_info(f"GuidelineChecker found issues, need to fix {reported_errors()} errors. Good luck!")
    else:
        log_info("GuidelineChecker didnt found issues. Good job there are no ERRORs")


def main():
    args = create_cmd_arguments()
    project_dir = Path(args.project_path).resolve()
    init_logger(args.log_level)
    if not project_dir.exists():
        log_error(f"Error: Path '{project_dir}' does not exist.")
        return
    elif project_dir.is_dir():
        project_json = get_sarge_project_file(project_dir)
    elif project_dir.is_file():
        project_json = project_dir
    else:
        log_error(f"Error: '{project_dir}' must be regular file or directory")
        return
    validate_guidelines(project_json)


if __name__ == "__main__":
    main()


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
