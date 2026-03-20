# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Bogdan Nagirniak

"""
Sarge "orphan" projects finder

This script analyzes project configurations within a trunk directory and identifies
"orphan" projects (present in the SVN repository but not referenced in the CI configuration).
Displays last SVN change info for each "orphan" project (revision, date, author)

## Usage:
``` python ./sixit/sarge/tools/orphan_projects.py [<trunk root dir>] ```
"""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path
import subprocess

import common.utils.smart_json as json


def get_last_project_change(project_path: Path) -> dict:
    result = subprocess.run(
        ["svn", "info", "--depth=infinity", "--xml", str(project_path)], capture_output=True, text=True, check=True
    )
    xml = ET.fromstring(result.stdout)
    last_rev = 0
    last_entry = None
    for entry in xml.findall("entry"):
        if entry.attrib["kind"] != "file":
            continue
        rev = int(entry.find("commit").attrib["revision"])
        if rev > last_rev:
            last_rev = rev
            last_entry = entry

    return {
        "revision": last_rev,
        "author": last_entry.find("commit/author").text,
        "date": last_entry.find("commit/date").text,
    }


def main(root_dir: Path):
    build_json = json.loads((root_dir / "build.json").read_text())
    ci_projects = [product["svn_path"][len("/trunk/") :] for product in build_json["products"]]
    ci_projects.sort()
    print(f"Root CI projects from build.json: {len(ci_projects)}")

    i = 0
    while i < len(ci_projects):
        project = ci_projects[i]
        sarge_file = (
            (root_dir / project / "sarge-local.json")
            if (root_dir / project / "sarge-local.json").exists()
            else (root_dir / project / "sarge.json")
        )
        sarge_json = json.loads(sarge_file.read_text())

        for dep in sarge_json.get("dependencies", []):
            if not isinstance(dep, str):
                dep = dep["name"]
            if dep not in ci_projects:
                ci_projects.append(dep)

        for plugin in sarge_json["project"].get("targets", []):
            if "plugin" not in plugin:
                continue
            if plugin["plugin"] == "nsis-installer":
                if "plugin-config" not in plugin:
                    continue
                dep = plugin["plugin-config"]["nsis-plugin"]
                if dep not in ci_projects:
                    ci_projects.append(dep)

        i += 1

    ci_projects.sort()
    print(f"All CI projects: {len(ci_projects)}")

    svn_projects = [
        sarge_file.relative_to(root_dir).parent.as_posix()
        for sarge_file in root_dir.glob("**/sarge*.json")
        if sarge_file.name in ("sarge.json", "sarge-local.json")
    ]
    svn_projects.sort()
    print(f"All SVN projects: {len(svn_projects)}")

    orphan_projects = list(set(svn_projects) - set(ci_projects))
    orphan_projects.sort()
    print(f"\nOrphan projects ({len(orphan_projects)}):")
    for project in orphan_projects:
        change = get_last_project_change(root_dir / project)
        print(f"  r{change['revision']} {change['date'][:16]}  {change['author']:5} {project}")


if __name__ == "__main__":
    root_dir = Path(sys.argv[1]) if len(sys.argv) >= 2 else Path(".")
    main(root_dir)


"""
The 3-Clause BSD License

Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.

Contributors:  Bogdan Nagirniak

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
