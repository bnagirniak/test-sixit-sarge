# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco
import re
import sys
from pathlib import Path
from typing import List, Optional

from common.types.config_types import BuildProfile, SargeProject
from common.utils.log import log_debug, log_error, reported_errors
from common.types.exceptions import JsonConfigValueIssue
from common.utils.system import expand_config_path_string, get_project_repo_root
from helpers.cmd.build_arguments import BuildArguments
import common.utils.smart_json as json
from json import JSONDecodeError


class SargeJsonParser:
    """
    Provides common functions to work with sarge.json configuration file
    """

    __validated_files = set()

    @classmethod
    def _validate_single_value(cls, value: str, json_file: Path):
        """
        Executes necessury policy and other checks for certains single value
        """
        path = Path(value)
        rel_paths = ("./", "../", ".\\", "..\\")
        try:
            if path.exists() and path.is_absolute():
                return f"Absolute path ({value}) is forbidden"
        except:
            # value(str) is NOT path string so skip any further checks
            return
        path = Path(
            expand_config_path_string(
                value, json_file.parent, BuildArguments.get_configuration(), BuildArguments.get_platform_info()
            )
        )
        if value.startswith(rel_paths):
            path = json_file.parent / value
        if ".." in Path(value).parts:
            try:
                path = path.resolve().absolute()
            except Exception as e:
                return f"Failed to resolve path ({value if not value.startswith(rel_paths) else (json_file.parent / value).as_posix()}), error: {e}"
            project = get_project_repo_root(json_file)
            try:
                path.relative_to(project)
            except Exception as e:
                return f"Path ({value if not value.startswith(rel_paths) else (json_file.parent / value).as_posix()}) is not relative to repository dir ({project})"

    @classmethod
    def _validate_json_items(cls, value, file):
        """
        Recursively validates json strings for correctnes and policy check
        """
        errors = []
        if isinstance(value, dict):
            for key, value in value.items():
                errors.extend(cls._validate_json_items(key, file))
                errors.extend(cls._validate_json_items(value, file))
        elif isinstance(value, list):
            for item in value:
                errors.extend(cls._validate_json_items(item, file))
        elif isinstance(value, str):
            if '"' in value or "'" in value:
                if matches := re.findall(r'"(.*?)"|\'(.*?)\'', value):
                    errors.extend(cls._validate_json_items(matches, file))
                    return errors
            if error := cls._validate_single_value(value, file):
                errors.append(error)
        return errors

    @classmethod
    def _validate_json(cls, file_path: Path):
        """
        Performs validation for forbidden elements, values etc
        If any violation found - raises JsonConfigValueIssue
        """
        if not sys.argv[0].endswith("build.py") or file_path.absolute().as_posix() in cls.__validated_files:
            return
        cls.__validated_files.add(file_path.absolute().as_posix())
        with open(file_path, "r") as file:
            if errors := cls._validate_json_items(json.load(file), file_path):
                errors = "\n".join(errors)
                message = f"\nDetected SARGE violation in JSON file {file_path.as_posix()}:\n{errors}"
                raise JsonConfigValueIssue(message)

    @classmethod
    def parse_project_base(cls, json_path: Path) -> Optional[str]:
        """
        Parses a JSON file located at the given path. Extracts only base project name if any.
        Args:
            json_path (Path): The path to the JSON file to be parsed.
        Returns:
            str with base project profile name (can be None if missing)
        """
        if not json_path.exists():
            log_debug(f"No sarge.json found: {json_path.as_posix()}")
            return None
        cls._validate_json(json_path)
        with json_path.open("r", encoding="utf-8") as file:
            file_dict = json.load(file)
            if "project" in file_dict:
                project = file_dict["project"]
                if not isinstance(project, dict):
                    raise JsonConfigValueIssue(
                        f"Invalid data format for 'Project' element in file {json_path.as_posix()}"
                    )
                return project.get("base", None)

    @classmethod
    def parse_dependencies(cls, json_path: Path):
        """
        Parses a JSON file located at the given path. Extracts only dependencies list
        Args:
            json_path (Path): The path to the JSON file to be parsed.
        Returns:
            List[Path] dependecies list (can be empty if missing)
        """
        result: List[Path] = []
        try:
            if not json_path.exists():
                log_debug(f"No sarge.json found: {json_path.as_posix()}")
                return result
            with json_path.open("r", encoding="utf-8") as file:
                file_dict = json.load(file)
                if "dependencies" in file_dict:
                    deps = file_dict["dependencies"]
                    if not isinstance(deps, list):
                        log_error(f"Invalid data format for 'dependencies' list in file {json_path.as_posix()}")
                    else:
                        result = [Path(dep) if isinstance(dep, str) else Path(dep["name"]) for dep in deps]
        except Exception as e:
            log_error(f"Failed to get dependecies for '{json_path.as_posix()}':{e}")
        result = [Path(item) for item in result]
        return result

    @classmethod
    def parse_sarge_json(cls, json_path: Path, is_test_project: bool = False):
        """
        Parses a JSON file located at the given path and processes its contents.

        Args:
            json_path (Path): The path to the JSON file to be parsed.
            is_test_project: Signals that loaded project will be used in tests only (skip pre build checks for it)
        Returns:
            BuildProfile instance according to json
        Raises:
            FileNotFoundError: If the JSON file does not exist.
            ValueError: If the JSON file contains invalid JSON.
        """
        if not json_path.exists():
            raise FileNotFoundError(f"File '{json_path.as_posix()}' doesnt exists")
        cls._validate_json(json_path)
        with json_path.open("r", encoding="utf-8") as file:
            try:
                build_profile = BuildProfile().from_dict(json.load(file))
                build_profile.scan_header_files(json_path.absolute())
                return SargeProject(build_profile, json_path.absolute(), is_test_project)
            except JSONDecodeError as e:
                raise ValueError(f"Invalid JSON in file: {e}")

    @classmethod
    def safe_parse_sarge_json(cls, json_path: Path, is_test_project: bool = False):
        """
        Checks parsing errors during sarge json parse
        """
        before = reported_errors()
        result = cls.parse_sarge_json(json_path, is_test_project)
        if reported_errors() > before:
            raise JsonConfigValueIssue(f"Detected errors during {json_path.as_posix()} parsing")
        return result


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
