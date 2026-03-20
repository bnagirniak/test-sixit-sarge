# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import re

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.interfaces.guideline.parse_event import ParseEvent
from common.interfaces.guideline.guideline_violation_info import ViolationInfo
from common.types.plugin_description_info import PluginDescriptionInfo


class DontUseIfDef(GuidelineRulePluginInterface):
    """ Check #if(n)def presence (skip header guard) """

    def __init__(self):
        self.regexp_ifdef = re.compile(
            r'^#\s*((ifdef)|(ifndef\s+(\w+))|(if\s+defined)|(if\s+not\s+defined)|(if\s+!defined))')

    @staticmethod
    def name():
        return "DontUseIfDef"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Rule to check #if(n)def presence (skip header guard) ", DontUseIfDef)

    def on_parse_event(self, event: ParseEvent):
        """
        Check for #if(n)def - except in include guards, and in project’s infrastructure folder
        """
        if not event.current_event_type.is_parse_ongoing or not event.file_path:
            return

        ifdef_match = self.regexp_ifdef.match(event.modified_lines[-1].strip())
        if not ifdef_match:
            return

        if ifdef_match[4] and ifdef_match[4].endswith("_h_included") and event.file_path.suffix.lower() in ['.h', '.hpp', '.hxx']:
            return

        line_num = len(event.modified_lines)
        return ViolationInfo(self.name(), self._violation_type, "'#if(n)def' is forbidden", event.orig_lines[line_num-1], line_num, event.file_path)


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
