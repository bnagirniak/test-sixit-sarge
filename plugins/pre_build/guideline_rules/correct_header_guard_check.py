# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from pathlib import Path

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.interfaces.guideline.parse_event import ParseEvent
from common.interfaces.guideline.guideline_violation_info import ViolationInfo
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.system import get_project_repo_root
from common.vars import HEADER_GUARD_PREFIX_REPLACEMENT


class CorrectHeaderGuardCheck(GuidelineRulePluginInterface):
    """ Check header guard correctness """

    def __init__(self):
        self._repo_root = get_project_repo_root(Path(__file__))

    def skip_line(self, line: str):
        return len(line) == 0 or line.startswith("//") or line.startswith("/*") or line.startswith("*/")

    @staticmethod
    def name():
        return "CorrectHeaderGuardCheck"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Rule to check #if(n)def presence (skip header guard) ", CorrectHeaderGuardCheck)

    def on_parse_event(self, event: ParseEvent):
        """
        Verify if header guard is correct one
        """
        if not event.file_path or event.file_path.suffix.lower() not in ['.h', '.hpp', '.hxx'] or not event.current_event_type.is_end_parse:
            return
        try:
            relative_path = event.file_path.relative_to(self._repo_root)
        except ValueError:
            print(
                f"PARSE ERROR: {event.file_path.as_posix()} is not relative to {self._repo_root.as_posix()}")
            return

        guard_name = (relative_path.parent /
                      relative_path.stem).as_posix().lower() + "_h_included"
        for pref, repl in HEADER_GUARD_PREFIX_REPLACEMENT:
            if guard_name.startswith(pref):
                guard_name = guard_name.replace(pref, repl, 1)
                break
        guard_name = guard_name.translate(str.maketrans('-/', '__'))

        for pos, line in enumerate(event.modified_lines):
            strip_line = line.strip()
            if self.skip_line(strip_line):
                continue
            if strip_line.startswith(f'#ifndef {guard_name}') and pos < (len(event.modified_lines)-1) and event.modified_lines[pos+1].strip().startswith(f"#define {guard_name}"):
                # now check final endif statement
                for reversed_pos, reversed_line in reversed(list(enumerate(event.modified_lines))):
                    strip_line = reversed_line.strip()
                    if self.skip_line(strip_line):
                        continue
                    if strip_line.lower().startswith("#endif") and event.orig_lines[reversed_pos].endswith(f"{guard_name}"):
                        return
                    break
            break
        return ViolationInfo(self.name(), self._violation_type, f"'header guard' is incorrect or missing, expected pattern: \n#ifndef {guard_name}\n#define {guard_name}\n#endif //{guard_name}", file_path=event.file_path)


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
