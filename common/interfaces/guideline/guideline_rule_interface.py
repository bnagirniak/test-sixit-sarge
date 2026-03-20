# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import re
from typing import List, Union

from common.types.enums import GuidelineViolationType, PluginType
from common.interfaces.plugin_interface import PluginInterface
from common.interfaces.guideline.parse_event import ParseEvent
from common.interfaces.guideline.guideline_violation_info import ViolationInfo
from helpers.guideline_helpers import contains_function_call, contains_keyword


class GuidelineRulePluginInterface(PluginInterface):
    """
    Abstract base class for all guideline rules plugins
    Represents the base class for all guideline rules, providing a common interface and metadata for each rule.

    Each rule should inherit from this class and define its specific logic for checking guideline violations.
    Attributes:
        _violation_type (GuidelineViolationType): The type of violation the rule is associated with.
    """

    def __init__(
        self,
        violation_type: GuidelineViolationType = GuidelineViolationType.ERROR,
        keywords: list[str] = [],
        functions: list[str] = [],
        custom_patterns: list[str] = [],
        message: str = "NONE",
    ):
        self._violation_type: GuidelineViolationType = violation_type
        self._check_keywords: list[str] = keywords
        self._check_functions: list[str] = functions
        self._custom_patterns: list[re.Pattern] = [re.compile(p) for p in custom_patterns]
        self._error_message: str = message

    def _generate_error_for_last_line(self, event: ParseEvent):
        line_num = len(event.modified_lines)
        return ViolationInfo(
            self.name(),
            self._violation_type,
            self._error_message,
            event.orig_lines[line_num - 1],
            line_num,
            event.file_path,
        )

    def check_event_line(self, event: ParseEvent, regexp: re.Pattern[str]):
        """Check event last line for specific pattern and in case of error returns parse error"""
        # checking only last parsed line
        if regexp.search(event.modified_lines[-1].strip()):
            return self._generate_error_for_last_line(event)

    def update_violation_type(self, violation_type: GuidelineViolationType):
        """
        Allows dynamically updating the violation type associated with this rule.

        Args:
            violation_type (GuidelineViolationType): New violation type to use.
        """
        self._violation_type = violation_type

    @property
    def violation_type(self):
        return self._violation_type

    def on_parse_event(self, event: ParseEvent) -> Union[None, ViolationInfo, List[ViolationInfo]]:
        """
        Called when a parsing event occurs.
        Subclasses must implement this to define their specific violation detection logic.
        Current implementation contain only some basic checks for simple cases
        Args:
            event (ParseEvent): The event to analyze.
        Returns:
            None, ViolationInfo, or List[ViolationInfo]: Detected violations, or None.
        """
        if not event.current_event_type.is_parse_ongoing:
            return

        # if user specified keywords or functions check them
        if any(contains_keyword(event.modified_lines[-1], keyword) for keyword in self._check_keywords):
            return self._generate_error_for_last_line(event)
        elif any(contains_function_call(event.modified_lines[-1], func_name) for func_name in self._check_functions):
            return self._generate_error_for_last_line(event)
        for pattern in self._custom_patterns:
            if result := self.check_event_line(event, pattern):
                return result

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.GUIDELINE_RULE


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
