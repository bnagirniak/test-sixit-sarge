# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import re

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.interfaces.guideline.parse_event import ParseEvent
from common.interfaces.guideline.guideline_violation_info import ViolationInfo
from common.types.plugin_description_info import PluginDescriptionInfo


class DontUseDefineMacro(GuidelineRulePluginInterface):
    """ Check #define presence (skip header guard) """

    def __init__(self):
        self.regexp_define = re.compile(r'^#\s*define\s+(\w+)')
        self.regexp_undef = re.compile(r'^#\s*undef\s+(\w+)$')

    @staticmethod
    def name():
        return "DontUseDefineMacro"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Rule to check #define presence (skip header guard) ", DontUseDefineMacro)

    def on_parse_event(self, event: ParseEvent):
        """
        Check for #define - except in include guards, and in project’s infrastructure folder
        """
        if not event.current_event_type.is_parse_ongoing or not event.file_path:
            return

        define_match = self.regexp_define.match(
            event.modified_lines[-1].strip())
        if not define_match:
            return

        define = define_match[1]
        # check for header guard
        if define.endswith("_h_included") and event.file_path.suffix.lower() in ['.h', '.hpp', '.hxx']:
            return
        if define in ("NOMINMAX", "QT_NO_KEYWORDS"):
            return

        # looking for #undef <define>
        undef_match = None
        line_num = len(event.modified_lines)
        for line in event.orig_lines[line_num:]:
            undef_match = self.regexp_undef.match(line)
        if undef_match and undef_match[1] == define:
            return

        return ViolationInfo(self.name(), self._violation_type, f"'#define' is forbidden: {define}", event.orig_lines[line_num - 1], line_num, event.file_path)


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
