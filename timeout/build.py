# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
BUILDPY_PATH = (SCRIPT_DIR / "../build.py").resolve()

sys.path.append(SCRIPT_DIR.parent.as_posix())
from common.types.enums import BuildIssueCode
from common.vars import SARGE_PROJECT_BUILD_TIMEOUT
from helpers.cmd.build_arguments import BuildArguments
from helpers.sarge_json_parser import SargeJsonParser

if __name__ == '__main__':

    if len(sys.argv) < 2:
        print(f"Too few command line arguments {len(sys.argv)}")
        sys.exit(2)

    if not BUILDPY_PATH.exists():
        print(f"Path to {BUILDPY_PATH} not found")
        sys.exit(2)

    project_name = sys.argv[1]
    cmd_args = BuildArguments.parse()

    project_timeout = SARGE_PROJECT_BUILD_TIMEOUT

    try:
        sarge_project = SargeJsonParser.safe_parse_sarge_json(cmd_args.sarge_project_file)
        proj = sarge_project.build_profile.project
        if proj.has_value() and proj.value.project_timeouts.has_value():
            for tm in proj.value.project_timeouts.value:
                if tm.type.value.is_total_pipeline and tm.config.value == cmd_args.configuration.value:
                    if tm.timeout_sec.has_value():
                        project_timeout = tm.timeout_sec.value
                        break
    except FileNotFoundError as e:
        print(f'[{cmd_args.sarge_project_file}] file not found')

    print(f'[{project_name}] start build with timeout={project_timeout} sec')
    sys.stdout.flush()

    target = str(BUILDPY_PATH)
    forwarded_args = sys.argv[1:]
    cmd = [sys.executable, target] + forwarded_args

    try:
        proc = subprocess.run(cmd, timeout=project_timeout)

    except subprocess.TimeoutExpired as e:
        print(f'[{project_name}] ERROR: {e}')
        sys.exit(int(BuildIssueCode.ENVIRONMENT_RUNTIME))

    print(f'[{project_name}] build is done, code: {proc.returncode}')
    sys.exit(proc.returncode)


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
