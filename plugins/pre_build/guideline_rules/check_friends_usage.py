# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import re

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.interfaces.guideline.parse_event import ParseEvent
from common.types.plugin_description_info import PluginDescriptionInfo
from common.interfaces.guideline.guideline_violation_info import ViolationInfo


class CheckFriendsUsage(GuidelineRulePluginInterface):
    """Check for friends keyword usage. Prohibit friends outside of project"""

    # global class fields to hold class/struct and function names of parent projects
    project_class_names = {}
    project_function_names = {}

    def __init__(self):
        super().__init__(message="'friends' outside project are forbidden")
        self._friend_class_def = re.compile(
            r"^friend\s+(?:(?:struct|class)\s+)?(?:::)?(?:\w+::)*(?P<name>\w+)\s*(?:<.*>)?\s*;$"
        )
        self._class_def = re.compile(r"\b(?:class|struct)\s+(?:\w+::)*(?P<name>\w+).+{$")
        self._friend_function_def = re.compile(r"^friend\s+.*\s+(?:::)?(?:\w+::)*(?P<name>\w+)\s*\(.*\)\s*;$")
        self._function_def = re.compile(
            r"^(?P<type>(?:(?:::)?(?:\w+::)*\w+(?:<.*>)?(?:&|\*|&&)?\s+)+)(?P<name>\w+)\s*\(.*\)[\w\s]*{$"
        )
        self._nonfunc_statements = re.compile(r"\b(friend|return|if|else)\b")
        self._using_def = re.compile(r"^using\s+(?P<name>\w+)\s*=\s*(?:::)?(?:\w+::)*(?P<cls_name>\w+)\s*(?:<)?")
        self._braces_def = re.compile(r"<[^<>]*>")

        self._class_names = set()  # holds class/struct names in project
        self._class_friends = {}  # holds names of friends types and info about potential error for that case
        self._function_names = set()  # holds function names in project
        self._function_friends = {}  # holds names of friend functions and info about potential error for that case
        self._using_names = {}  # holds (<using_name>, <file>) => <cls_name>

    @staticmethod
    def name():
        return "CheckFriendsUsage"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "Check for friends keyword usage. Prohibit friends outside of project ", CheckFriendsUsage
        )

    def _generate_error(self, event: ParseEvent, line_num, search_name):
        while line_num >= 1 and search_name not in event.modified_lines[line_num - 1]:
            line_num -= 1
        if line_num == 0:
            raise ValueError("Didn't find proper code line during 'friends' usage check")

        return ViolationInfo(
            self.name(),
            self._violation_type,
            self._error_message,
            event.orig_lines[line_num - 1],
            line_num,
            event.file_path,
        )

    def on_parse_event(self, event: ParseEvent):
        """
        Collects info about types and check for prohibited cases when 'friends' is used
        """
        if event.current_event_type.is_end_parse:
            self._parse_file(event)

        if event.current_event_type.is_end_project:
            return self._end_project(event)

    def _parse_file(self, event: ParseEvent):
        do_get_friends = not isinstance(self, _CheckFriendsUsageHelper)

        line_num = 0
        line = ""
        add_line = False
        for line_num, mline in enumerate(event.modified_lines, 1):
            mline = mline.replace("/*", "").replace("*/", "").replace("//", "").strip()
            if not mline:
                continue

            # concatenating lines if necessary
            if mline.startswith("#") or mline.endswith(":"):
                add_line = False
                line = ""
                continue
            if add_line:
                line += " " + mline
            else:
                line = mline

            add_line = not (";" in mline or "{" in mline or "}" in mline)
            if add_line:
                continue

            # line simplification: removing template and angle braces <...>
            line = line.removeprefix("template")
            while m := self._braces_def.search(line):
                line = line[: m.start()] + line[m.end() :]
            line = line.strip()

            if do_get_friends:
                m = self._friend_class_def.match(line)
                if m:
                    name = m["name"]
                    if name in self._class_friends:
                        self._class_friends[name].append(self._generate_error(event, line_num, name))
                    else:
                        self._class_friends[name] = [self._generate_error(event, line_num, name)]
                    continue

                m = self._friend_function_def.match(line)
                if m:
                    name = m["name"]
                    if name in self._function_friends:
                        self._function_friends[name].append(self._generate_error(event, line_num, name))
                    else:
                        self._function_friends[name] = [self._generate_error(event, line_num, name)]
                    continue

            m = self._class_def.search(line)
            if m:
                self._class_names.add(m["name"])
                continue

            m = self._function_def.match(line)
            if m:
                if self._nonfunc_statements.search(m["type"]):
                    continue
                self._function_names.add(m["name"])
                continue

            m = self._using_def.search(line)
            if m:
                self._using_names[(m["name"], event.file_path)] = m["cls_name"]
                continue

    def _end_project(self, event):
        if isinstance(self, _CheckFriendsUsageHelper):
            project_path = event.project.json_file.parent.relative_to(event.manager.repo_root_path)
            self.project_class_names[project_path] = self._class_names
            self.project_function_names[project_path] = self._function_names
            return

        results = []
        for name, info_list in self._class_friends.items():
            if name in self._class_names:
                continue

            cls_name = next(
                (
                    self._using_names[(name, info.file_path)]
                    for info in info_list
                    if (name, info.file_path) in self._using_names
                ),
                None,
            )
            if cls_name and cls_name in self._class_names:
                continue

            if event.project.build_profile.dependencies.has_value():
                ok = False
                for dep in event.project.build_profile.dependencies.get():
                    class_names = self.project_class_names.get(dep.name.get(), set())
                    if name in class_names:
                        ok = True
                        break
                    if cls_name and cls_name in class_names:
                        ok = True
                        break
                if ok:
                    continue

            results.extend(info_list)

        for name, info_list in self._function_friends.items():
            if name in self._function_names:
                continue

            if event.project.build_profile.dependencies.has_value():
                ok = False
                for dep in event.project.build_profile.dependencies.get():
                    function_names = self.project_function_names.get(dep.name.get(), set())
                    if name in function_names:
                        ok = True
                        break
                if ok:
                    continue

            results.extend(info_list)

        if results:
            return results


class _CheckFriendsUsageHelper(CheckFriendsUsage):
    """Helper class for collecting class_names and function_names of parent projects"""

    @staticmethod
    def name():
        return "_CheckFriendsUsageHelper"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        return PluginDescriptionInfo("Internal helper class for CheckFriendsUsage", _CheckFriendsUsageHelper)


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
