# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import os
import re
import subprocess
from pathlib import Path
from collections import OrderedDict
from typing import Dict, Set, List

import common.utils.smart_json as json

"""
Guideline Sarge Update Script

This script modifies `sarge.json`-like project configuration files by adding or removing
guideline-checker (`GDC`) rules. It ensures that project configurations are correctly updated
before and after running `sarge`.

## Features:
- **Remove existing guideline checker rules** (`remove_rules`).
- **Add new guideline checker rules** (`add_rules`).
- **Generate a valid guideline plugin configuration** (`generate_plugin_config`).

## Usage:
``` python ./sixit/sarge/tools/guideline_sarge_update.py (in trunk root dir) ```
"""

GDC = "guideline-checker"


def get_sarge_project_file(project_dir: Path) -> Path:
    return (
        project_dir / "sarge-local.json" if (project_dir / "sarge-local.json").exists() else project_dir / "sarge.json"
    )


def update_plugin_config(rules: Set[str], config):
    if "skip-rules" in config:
        config["skip-rules"].extend(sorted(rules))
    else:
        config["skip-rules"] = sorted(rules)


def generate_plugin_config(rules: Dict[str, Set[str]]):
    """
    Generate a plugin configuration dictionary for guideline rules.

    This function creates a dictionary that maps the given sets of rules to the appropriate categories
    (`application` and `infrastructure`). The resulting dictionary is used for configuring guideline checking.

    :param rules: A set of rules applicable to domain-level guidelines.
    :return: A dictionary structure representing the guideline plugin configuration.
    """
    result = {}
    for domain, rules_set in rules:
        result[domain] = {"skip-rules": list(rules_set)}
    return result


def remove_rules(file_path: Path):
    """
    Remove all guideline checker rules from a project's JSON configuration file.

    This function loads a JSON file, removes any existing entries related to the guideline checker (`GDC`),
    and writes the cleaned-up JSON back to the file. It is typically used before running `sarge` to ensure
    a clean state.

    :param file_path: Path to the JSON file to be modified.
    """
    # Read JSON while preserving order:
    with open(file_path, "r", encoding="ascii") as f:
        data = json.load(f, object_pairs_hook=OrderedDict)
    print(f"Remove rules for {file_path.as_posix()}")
    if "project" in data and "targets" in data["project"]:
        targets = data["project"]["targets"]
        for t in targets:
            if t["plugin"] != GDC:
                continue
            if "plugin-config" in t:
                t["plugin-config"].pop("application", None)
                t["plugin-config"].pop("infrastructure", None)
                t["plugin-config"].pop("testing", None)
        with open(file_path, "w", encoding="ascii") as f:
            import json as json_old

            # Pretty-print with indentation
            json_old.dump(data, f, indent=4, ensure_ascii=True)


def add_rules(file_path: Path, rules: Dict[str, Set[str]]):
    """
    Add or update guideline checker rules in a project's JSON configuration.

    This function loads a JSON file, modifies or inserts the guideline checker (`GDC`) configuration,
    and writes the updated JSON back to the file. If no rules are provided, the function exits early.

    :param file_path: Path to the JSON file to be modified.
    :param rules: A set of rules for 'domain'-level guidelines.
    """
    # Read JSON while preserving order
    with open(file_path, "r", encoding="ascii") as f:
        data = json.load(f, object_pairs_hook=OrderedDict)
    if not rules or len(rules) == 0:
        print(f"Nothing to update in {file_path.as_posix()}")
        return
    project = data.get("project")
    if "targets" not in project:
        project["targets"] = [{"plugin": GDC}]
    updated = False

    for target in project["targets"]:
        if "plugin" in target and target["plugin"] == GDC:
            for domain, rules_set in rules.items():
                if domain not in target["plugin-config"]:
                    target["plugin-config"][domain] = {}
                update_plugin_config(rules_set, target["plugin-config"][domain])
            updated = True
    if not updated:
        project["targets"].append({"plugin": GDC, "plugin-config": generate_plugin_config(rules)})
    print(f"Updated {file_path.as_posix()} project")
    with open(file_path, "w", encoding="ascii") as f:
        # Pretty-print with indentation
        import json as json_old

        json_old.dump(data, f, indent=4, ensure_ascii=True)


def get_parent_sarge(file: Path):
    """
    Finds the nearest `sarge.json` file by traversing parent directories.

    This function starts from the given file's directory and moves up the directory tree
    until it finds a `sarge.json` file. If found, it returns the path to that file;
    otherwise, it returns `None` if no such file is found up to the root (`/`).

    This is useful for determining the project configuration associated with a file.

    :param file: The starting file or directory path.
    :return: The path to the nearest `sarge.json` file, or None if not found.
    """
    file = file.parent
    while file != Path("/"):
        candidate = get_sarge_project_file(file)
        if candidate.exists() and candidate.is_file():
            return candidate
        file = file.parent


def parse_violations(fpath: Path, output: List[str], rules: Dict[str, Set[str]]):
    """
    Parses output from `sarge` and extracts rule violation codes for updating `sarge.json`.

    This function processes the output from the `sarge` guideline checker, identifying
    violations for application and infrastructure rules. It determines which project
    each violation belongs to and categorizes rules accordingly.

    - Extracts rule violation codes (`[ERROR] [RULE_CODE]`) from the output.
    - Identifies whether a violation belongs to an **application** or **infrastructure** file.
    - Stores extracted rule codes into `app_rules` or `infra_rules` sets.

    :param fpath: The `sarge.json` file path being analyzed.
    :param output: List of lines from the `sarge` output.
    :param rules: A set to store extracted application rule codes.
    """
    current_domain = ""  # Tracks whether the current file belongs to infrastructure
    process_errors = False
    for line in output:
        # Check for a new file entry
        match = re.match(r"\[INFO\] Guideline violations for '(.+?)':", line)
        if match:
            file_path = match.group(1)
            if parent_project := get_parent_sarge(Path(file_path)):
                if fpath == parent_project:
                    if "/test/" in file_path or "/testing/" in file_path or "/tests/" in file_path:
                        current_domain = "testing"
                    elif "/infrastructure/" in file_path or "/sixit/" in file_path:
                        current_domain = "infrastructure"
                    else:
                        current_domain = "application"
                    process_errors = True
                else:
                    process_errors = False
            else:
                process_errors = False
                print(f"Failed to find sarge for {file_path}")
            continue
        if not process_errors:
            continue
        # Check for an error line and extract the violation code
        error_match = re.match(r"\[ERROR\] \[([^\]]+)\]", line)
        if error_match:
            rule_code = error_match.group(1)
            if current_domain:
                rules.setdefault(current_domain, set()).add(rule_code)


def find_sarge_json_files(root_dir):
    """
    Recursively searches for all `sarge.json` files within the specified root directory,
    while **excluding** directories containing `/3rdparty/`.

    This function scans the directory tree using `os.walk()`, collecting paths of `sarge.json`
    files and returning them as a list of their **parent directories** (not the files themselves).

    :param root_dir: The root directory where the search begins.
    :return: A list of Paths representing directories containing `sarge.json` files.
    """
    sarge_files = []
    for dirpath, _, filenames in os.walk(root_dir):
        if any(folder in dirpath.replace(os.sep, "/") for folder in ["/3rdparty/", "/attic/", "/frozen/"]):
            # skip or handle specially
            continue
        for filename in filenames:
            if filename in ("sarge.json", "sarge-local.json"):
                rel_path = os.path.relpath(os.path.join(dirpath, filename), root_dir)
                sarge_files.append(Path(rel_path).parent)
    return sarge_files


def execute_sarge_command(sarge_file: Path):
    """
    Executes the Sarge build command for a given `sarge.json` file.

    This function:
    1. Removes existing rules from the `sarge.json` file.
    2. Runs the Sarge build script (`sixit/sarge/build.py`) with predefined arguments.
    3. Captures and filters the output to extract relevant guideline violations.
    4. Classifies violations into application-specific and infrastructure-related rule sets.
    5. Updates the `sarge.json` file with the extracted rules.

    If an error occurs during execution, it prints an error message but does not halt execution.

    :param sarge_file: Path to the directory containing `sarge.json`
    """
    (
        remove_rules(sarge_file / "sarge.json")
        if (sarge_file / "sarge.json").exists()
        else (sarge_file / "sarge-local.json")
    )
    command = [
        "python3",
        "./sixit/sarge/build.py",
        sarge_file.as_posix(),
        "--conf",
        "debug",
        "--smartco",
        "--platforms",
        "native",
        "--clean",
        "--dev-generate",
        "--unofficial",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        filtered_output = extract_relevant_output(result.stdout).splitlines()
        rules = {}
        parse_violations(get_sarge_project_file(sarge_file).absolute(), filtered_output, rules)
        add_rules(get_sarge_project_file(sarge_file), rules)
    except Exception as e:
        print(f"Failed to handle file {sarge_file.as_posix()}: {e}")


def extract_relevant_output(output):
    """Extract lines between '[guideline-checker] >--< Begin' and 'Guideline validation time'."""
    lines = output.splitlines()
    extracting = False
    extracted_lines = []
    for line in lines:
        if "[guideline-checker] >--< Begin" in line:
            extracting = True
            continue  # Skip the start marker itself
        if "Guideline validation time" in line:
            break  # Stop at the end marker
        if extracting:
            extracted_lines.append(line)
    return "\n".join(extracted_lines)


def main():
    root_dir = os.getcwd()  # Current working directory
    print("Getting sarge.json files")
    sarge_files = find_sarge_json_files(root_dir)
    if not sarge_files:
        print("Didnt find sarge files!!!!")
        return
    print(f'\n\nFound files: {"; ".join(map(str, sarge_files))}')
    for file_path in sarge_files:
        execute_sarge_command(file_path)
    print("update completed!")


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
