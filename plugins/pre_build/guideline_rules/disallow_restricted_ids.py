# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import re

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.interfaces.guideline.parse_event import ParseEvent
from common.types.plugin_description_info import PluginDescriptionInfo


class DisallowRestrictedIds(GuidelineRulePluginInterface):
    """Check for union keyword"""

    def __init__(self):
        self.regexps = (
            (re.compile(r"for_(?!(?:export_from_|import_to_))(\w+)_only"), "'for_*_only' should be allowed explicitly"),
            (
                re.compile(r"dont_use_outside_of_(?!export_)([a-zA-Z0-9]+)"),
                "'dont_use_outside_of_*' should be allowed explicitly",
            ),
            (
                re.compile(r"for_((?:export_from|import_to)_\w+)_only"),
                "'for_export_from_*_only' and 'for_import_to_*_only' should be allowed explicitly",
            ),
        )

    @staticmethod
    def name():
        return "DisallowRestrictedIds"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Rule to check restricted ids (names) are used", DisallowRestrictedIds)

    def on_parse_event(self, event: ParseEvent):
        """
        Check for allowing constructions: for_*_only, dont_use_outside_of_, dont_use_outside_of_export_, for_export_from_*
        """
        if not event.current_event_type.is_parse_ongoing:
            return

        for regexp, msg in self.regexps:
            self._error_message = msg
            violation_info = self.check_event_line(event, regexp)
            if not violation_info:
                continue

            match = regexp.search(event.modified_lines[-1].strip())
            if not event.config.allow_restricted_ids.has_value():
                return violation_info
            for item in event.config.allow_restricted_ids.value:
                if item.id.value == match[1] and event.file_path == event.project.json_file.parent / item.file.value:
                    break
            else:
                return violation_info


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
