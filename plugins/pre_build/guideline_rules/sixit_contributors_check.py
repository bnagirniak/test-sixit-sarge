# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from pathlib import Path
import re

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.interfaces.guideline.parse_event import ParseEvent
from common.types.plugin_description_info import PluginDescriptionInfo
from common.utils.system import get_project_repo_root
from common.interfaces.guideline.guideline_violation_info import ViolationInfo


class SixitContributorsCheck(GuidelineRulePluginInterface):
    """  Checks that SIXIT project files has correct Contributors in header and footer """

    def __init__(self):
        self._repo_root = get_project_repo_root(Path(__file__))
        self._contributors_def = re.compile(r'Contributors:(?:\s+(?P<names>.*))?')

    @staticmethod
    def name():
        return "SixitContributorsCheck"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Rule to check correctness of SIXIT source contributors in header/footer", SixitContributorsCheck)

    def on_parse_event(self, event: ParseEvent):
        if not event.current_event_type.is_end_parse or not event.file_path:
            return
        if event.file_path.suffix.lower() not in ['.h', '.hpp', '.cpp', '.c', '.cxx']:
            return
        if not event.file_path.is_relative_to(self._repo_root / "sixit"):
            return
        
        contributor_lines = [(index, line) for index, line in enumerate(event.orig_lines) if self._contributors_def.match(line)]
        if len(contributor_lines) != 2:
            return ViolationInfo(self.name(), self._violation_type, "sixit source files must have 'Contributors:' line in header and footer only",
                                 file_path=event.file_path)
        
        names1 = self._contributors_def.match(contributor_lines[0][1])['names']
        names2 = self._contributors_def.match(contributor_lines[1][1])['names']
        names1 = set([name.strip() for name in names1.split(',')]) if names1 else set()
        names2 = set([name.strip() for name in names2.split(',')]) if names2 else set()
        if names1 != names2:
            return ViolationInfo(self.name(), self._violation_type, "'Contributors:' line in header and footer must match", 
                                 contributor_lines[0][1], contributor_lines[0][0], file_path=event.file_path)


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
