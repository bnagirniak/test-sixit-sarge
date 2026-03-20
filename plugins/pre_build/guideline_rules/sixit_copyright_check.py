# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from pathlib import Path

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.interfaces.guideline.parse_event import ParseEvent
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.system import get_project_repo_root
from common.interfaces.guideline.guideline_violation_info import ViolationInfo


class SixitCopyrightCheck(GuidelineRulePluginInterface):
    """  Checks that SIXIT project files has correct Copyright header and footer """

    def __init__(self):
        self._repo_root = get_project_repo_root(Path(__file__))

    @staticmethod
    def name():
        return "SixitCopyrightCheck"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Rule to check correctness of SIXIT source copyright header/footer", SixitCopyrightCheck)

    def on_parse_event(self, event: ParseEvent):
        if not event.current_event_type.is_end_parse or not event.file_path:
            return
        elif event.file_path.suffix.lower() not in ['.h', '.hpp', '.cpp', '.c', '.cxx']:
            return
        try:
            event.file_path.relative_to(self._repo_root / "sixit")
        except:
            return
        error_header = "copyright header doesnt match expected pattern"
        # Check copyright header
        skip_dmath_bsd = False
        for index, line in enumerate(event.orig_lines):
            line = line.strip()
            if line == "":
                continue
            if line != "/*":
                # Following check is for dmath BSD license (borrowed and modified license) we need to skip first license block
                if "The author of this software is David M. Gay" in event.orig_lines[index+2]:
                    skip_dmath_bsd = True
                    continue
                elif skip_dmath_bsd:
                    continue
                return ViolationInfo(self.name(), self._violation_type, "sixit source files must start from copyright header", file_path=event.file_path)
            if len(event.orig_lines) <= (5 + index):
                return ViolationInfo(self.name(), self._violation_type, error_header, line_num=index+2, file_path=event.file_path)
            if not event.orig_lines[index+1].startswith("Copyright (C) ") or not event.orig_lines[index+1].endswith(" Six Impossible Things Before Breakfast Limited."):
                return ViolationInfo(self.name(), self._violation_type, error_header, event.orig_lines[index+1], index+2, file_path=event.file_path)
            if event.orig_lines[index+2] != "This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.":
                return ViolationInfo(self.name(), self._violation_type, error_header, event.orig_lines[index+2], index+3, file_path=event.file_path)
            if not event.orig_lines[index+3].startswith("Contributors:"):
                return ViolationInfo(self.name(), self._violation_type, error_header, event.orig_lines[index+3], index+4, file_path=event.file_path)
            break

        # Check copyright footer
        # it consists from two parts, to omit Contributors which are not hardcoded
        copyright_footer_2 = \
            """Redistribution and use in source and binary forms, with or without modification,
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
*/
"""
        for index, line in reversed(list(enumerate(event.orig_lines))):
            line = line.strip()
            if line == "":
                continue
            # First check footer ending
            for tmpl_line in reversed(copyright_footer_2.splitlines()):
                if line.strip() != tmpl_line.strip():
                    return ViolationInfo(self.name(), self._violation_type, "copyright footer doesnt match expected pattern", line, index+1, file_path=event.file_path)
                index = index - 1
                line = event.orig_lines[index]
                if index == 0:
                    return ViolationInfo(self.name(), self._violation_type, "copyright footer doesnt match expected pattern", line, index+1, file_path=event.file_path)
            # Check potential Contributors list
            while index >= 0:
                if index == 0:
                    return ViolationInfo(self.name(), self._violation_type, "copyright footer doesnt match expected pattern, missing 'Contributors list'", file_path=event.file_path)
                index = index - 1
                line = event.orig_lines[index]
                if line.startswith("Contributors:"):
                    # Found Contributors start point so go to next check
                    break
                elif line.strip().startswith("/*"):
                    return ViolationInfo(self.name(), self._violation_type, "copyright footer doesnt match expected pattern, missing 'Contributors list'", file_path=event.file_path)

            # Check footer starting part
            if index == 0:
                return ViolationInfo(self.name(), self._violation_type, "copyright footer doesnt match expected pattern, missing 'Copyright (C)' block ", file_path=event.file_path)
            footer_matches = 0
            while index > 0:
                index = index - 1
                line = event.orig_lines[index].strip()
                if line == "":
                    continue
                elif line == "The 3-Clause BSD License":
                    footer_matches = footer_matches + 1
                    continue
                elif line == "/*":
                    break
                elif line.startswith("Copyright (C) ") and line.endswith(" Six Impossible Things Before Breakfast Limited."):
                    footer_matches = footer_matches + 1
                    continue
                else:
                    return ViolationInfo(self.name(), self._violation_type, "copyright footer doesnt match expected pattern", line, index+1, file_path=event.file_path)

            if index == 0 or footer_matches != 2:
                return ViolationInfo(self.name(), self._violation_type, "copyright footer doesnt match expected pattern, missing 'Copyright footer' block", file_path=event.file_path)
            break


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
