# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import sys
from typing import Dict, List, Iterable, Optional, FrozenSet
from pathlib import Path
from dataclasses import dataclass, field

from common.utils.log import log_debug, log_error, log_info, log_warning
from common.types.enums import GuidelineParseEventType, GuidelineViolationType
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.config_types import SargeProject
from common.types.guideline_config_types import GuidelineException
from common.interfaces.guideline.guideline_violation_info import ViolationInfo
from common.interfaces.guideline.parse_event import ParseEvent
from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.utils.system import get_sarge_project_file, PlatformInfo, parse_platforms
from common.types.build_manager import BuildManager
from common.interfaces.guideline.meta_plugin_interface import MetaPluginInterface


class GuidelineChecker:
    """Stores set of rule to be applied and executes them on file processing"""

    class _UsedExceptionsStat:
        """
        Helper which collects info about configured signed exceptions and can be used to detect
        which one was used and whcih not.
        How it works: we collect info about all configured signed exceptions, violation matching
        we reduce matched info from stat. If after validation some items are still in stat then we have
        unused rules which should be removed
        """

        @dataclass
        class _ExceptionInfo:
            rules: List[str] = field(default_factory=list)
            projects: List[str] = field(default_factory=list)
            files: List[str] = field(default_factory=list)
            statements: List[str] = field(default_factory=list)

        def __init__(self, signed_exceptions, platform_info: PlatformInfo):
            self.exceptions_info: Dict[
                Optional[FrozenSet[str]], GuidelineChecker._UsedExceptionsStat._ExceptionInfo
            ] = {}

            signed_exceptions = signed_exceptions.get_config("signed_exceptions")
            if not signed_exceptions:
                return
            for exception in signed_exceptions:
                if exception_config := exception.get_config("signed_config"):
                    info = self.exceptions_info.setdefault(
                        ", ".join(exception_config.platforms.value),
                        GuidelineChecker._UsedExceptionsStat._ExceptionInfo(),
                    )
                    if exception_config.suppressed_rules.has_value():
                        for rule in exception_config.suppressed_rules.get():
                            info.rules.append(rule)
                    if exception_config.projects.has_value():
                        for project in exception_config.projects.get():
                            info.projects.append(project)
                    if exception_config.files.has_value():
                        for file in exception_config.files.get():
                            info.files.append(file)
                    if exception_config.statements.has_value():
                        for st in exception_config.statements.get():
                            info.statements.append(st)

        def check_unused_exceptions(self, project: Path, platform_info: PlatformInfo):
            for key, info in self.exceptions_info.items():
                if key != "*":
                    if platform_info.platform not in [
                        pl.platform for pl in parse_platforms([item.strip() for item in key.split(",")])
                    ]:
                        log_info(
                            f"Skip unused exception for {key}, since current build is for {platform_info.platform}"
                        )
                        continue
                if not len(info.rules) and not len(info.projects) and not len(info.files) and not len(info.statements):
                    continue
                message = f"Detected unused exception info in project {project.as_posix()} for platforms[{key}]\n"
                if info.projects:
                    message += f"\tUnused projects: {', '.join(str(p) for p in info.projects)}\n"
                if info.files:
                    message += f"\tUnused files: {', '.join(str(p) for p in info.files)}\n"
                if info.rules:
                    message += f"\tUnused rules: {', '.join(info.rules)}\n"
                if info.statements:
                    message += "\tUnused statements:\n"
                    for p in info.statements:
                        message += f"\t\t{p}\n"
                log_error(message)

    def __init__(self, project: SargeProject, config: BasePluginConfig, domains_cfg, manager: BuildManager):
        self._project = project
        self._config = config
        self._sign_statement_match: dict[tuple[str, str, str], int] = dict()
        self._domains_cfg = domains_cfg
        self._manager = manager
        self._signed_exceptions_stat = GuidelineChecker._UsedExceptionsStat(config, manager.platform_info)

    def validate(
        self,
        sources: Iterable[Path],
        collected_rules: Dict[str, List[GuidelineRulePluginInterface]],
        meta_plugins: Iterable[MetaPluginInterface],
    ):
        """Performs batch sources validation for single project"""
        parsing_results = {}
        self._sign_statement_match.clear()
        event = ParseEvent(self._project, self._config, self._manager, GuidelineParseEventType.START_PROJECT)
        rules_project = self._select_rules(self._project.json_file, collected_rules)
        if not rules_project:
            return
        self._merge_results_info(parsing_results, self._apply_rules(rules_project, event))
        for file in sources:
            # filter sources from another projects
            file_project = self._get_nearest_sarge(file.absolute())
            if file_project and file_project.absolute() != self._project.json_file.absolute():
                log_debug(
                    f"File {file.as_posix()} will be skipped for project {self._project.json_file.as_posix()} "
                    f"since has own sarge {file_project.as_posix()}"
                )
                continue
            # filter by specifiec file
            if any(file.absolute().as_posix().endswith(skip_item) for skip_item in ["/lest.hpp"]):
                continue
            rules = self._select_rules(file.absolute(), collected_rules)
            if not rules and not meta_plugins:
                continue
            event.set_file_info(file)
            log_debug(f"File: {file.as_posix()}")
            new_results = self._process_file_content(rules, meta_plugins, event)
            self._merge_results_info(parsing_results, new_results)

        event.set_file_info(Path())  # for project level reset file path
        event.current_event_type = GuidelineParseEventType.END_PROJECT
        self._merge_results_info(parsing_results, self._apply_rules(rules_project, event))
        self._process_result(parsing_results)
        self._signed_exceptions_stat.check_unused_exceptions(self._project.json_file, self._manager.platform_info)

    def _select_rules(self, file: Path, collected_rules: Dict[str, List[GuidelineRulePluginInterface]]):
        """
        Gets collection of rules whcih matches for current file
        """
        if not self._domains_cfg or len(self._domains_cfg) == 0:
            return None
        for domain in self._domains_cfg:
            if domain.name.get() not in collected_rules:
                continue
            if domain.match_path(
                file, self._project.json_file.parent, self._manager.configuration, self._manager.platform_info
            ):
                return collected_rules[domain.name.get()]
        return None

    def _merge_results_info(self, destination_dict: dict[Path, list[ViolationInfo]], new_results: list[ViolationInfo]):
        """
        Merges results violation info from new_results to destination_dict
        """
        for violation in new_results:
            if not violation.file_path:
                log_warning(f"Missing file path for rule {violation.rule}")
                continue
            file_path = violation.file_path
            if violation.file_path in destination_dict:
                destination_dict[file_path].append(violation)
            else:
                destination_dict[file_path] = [violation]

    def _get_nearest_sarge(self, file: Path):
        """Gets nearest sarge project for file"""
        file = file.parent
        while file != Path("/"):
            candidate = get_sarge_project_file(file)
            if candidate.exists() and candidate.is_file():
                return candidate
            file = file.parent

    def _process_result(self, results):
        """Perform results processing"""
        if not results:
            return
        for info, violations in results.items():
            if not any(item.violation_type.is_error for item in violations):
                continue
            log_info(f"Guideline violations for '{info}':")
            for item in violations:
                file_info = "" if item.line_num == -1 else f"Line {item.line_num}: {item.line_str}"
                if item.violation_type.is_error:
                    log_error(f"[{item.rule}]: {item.message}\n{file_info}".encode("utf-8").decode(sys.stdout.encoding))

    def _check_non_used_signed_exceptions(self, collected_errors: List[ViolationInfo]):
        """
        Checks if we have ex ceptions whcih was fixed or not detected in such
        scenarious we raise descriptive guideline  error about it
        """
        pass

    def _apply_rules(self, rules: Iterable[GuidelineRulePluginInterface], event: ParseEvent) -> List[ViolationInfo]:
        """Run all available rules and collect validation results"""
        results: List[ViolationInfo] = []
        # Extract results from tasks, filtering out None values
        for rule in rules:
            if rule.violation_type.is_none:
                continue
            result = rule.on_parse_event(event)
            if result:
                if isinstance(result, list):
                    for info in result:
                        if info.file_path and not self._match_signed_exceptions(info):
                            results.append(info)
                elif result.file_path and not self._match_signed_exceptions(result):
                    results.append(result)
        return results

    def _apply_meta_plugins(
        self, meta_plugins: Iterable[MetaPluginInterface], event: ParseEvent
    ) -> List[ViolationInfo]:
        """Run all available meta_plugins and collect validation results"""
        results: List[ViolationInfo] = []
        for meta_plugin in meta_plugins:
            domain = next(
                (
                    d
                    for d in self._domains_cfg
                    if d.match_path(
                        event.file_path,
                        self._project.json_file.parent,
                        self._manager.configuration,
                        self._manager.platform_info,
                    )
                ),
                None,
            )
            if domain:
                skip_rules = self._config.get_config(domain.name.get()).skip_rules.get()
                if meta_plugin.name() in skip_rules:
                    continue

            violations: Iterable[MetaPluginInterface.Violation] = meta_plugin.validate(
                MetaPluginInterface.ValidateData(event.file_path, event.orig_lines, event.modified_lines)
            )
            if not violations:
                continue
            for v in violations:
                info = ViolationInfo(
                    meta_plugin.name(),
                    GuidelineViolationType.ERROR,
                    v.message,
                    event.orig_lines[v.line_num],
                    v.line_num + 1,
                    event.file_path,
                )
                if not self._match_signed_exceptions(info):
                    results.append(info)

        return results

    def _match_file(self, exception: GuidelineException, file_name: Path) -> bool:
        """
        Checks if exception matches file_name
        """
        if exception.files.has_value():
            for file in exception.files.get():
                if file_name.as_posix().endswith(file.as_posix()):
                    for info in self._signed_exceptions_stat.exceptions_info.values():
                        if file in info.files:
                            info.files.remove(file)
                    return True
            return False
        # missing files we interpret as always match everything (ANY file)
        return True

    def _match_rule(self, exception: GuidelineException, rule_name: str) -> bool:
        """
        Checks if config contains any exceptions for particular rule name
        """
        # Suppressed-rules is mandatory fields, but lets put error check to ensure we dont fail
        if not exception.suppressed_rules.has_value():
            log_error(f"Missing rule names in <suppressed_rules> list (rationale: {exception.rationale.value})")
            return False
        for rule in exception.suppressed_rules.get():
            if rule_name == rule:
                for info in self._signed_exceptions_stat.exceptions_info.values():
                    if rule_name in info.rules:
                        info.rules.remove(rule_name)
                return True
        return False

    def _match_project(self, exception: GuidelineException, current_project: Path) -> bool:
        """
        Check if config contains any exception related to current sarge project
        """
        # if project not specified we match current one always
        if exception.projects.has_value():
            for proj in exception.projects.get():  # proj is Path
                if current_project.as_posix().endswith(proj.as_posix()):
                    for info in self._signed_exceptions_stat.exceptions_info.values():
                        if proj in info.projects:
                            info.projects.remove(proj)  # remove the matched Path
                    return True
            return False
        else:
            return True

    def _match_signed_exceptions(self, result: ViolationInfo) -> bool:
        """
        Checks signed exceptions if any exists and match any possible violation candidate
        """

        def _norm(s: str) -> str:
            return s.strip().replace(" ", "").replace("\t", "")

        if not result.file_path:
            log_error(f"Missing file info in result for rule {result.rule}")
            return False
        if signed_exceptions := self._config.get_config("signed_exceptions"):
            for exception in signed_exceptions:
                if exception_config := exception.get_config("signed_config"):
                    if (
                        self._match_rule(exception_config, result.rule)
                        and self._match_project(exception_config, self._project.json_file.parent)
                        and self._match_file(exception_config, result.file_path)
                    ):
                        if not exception_config.statements.has_value():
                            return True  # no statements then entire file is included for particular rule
                        # validate statements (need to care about identical code lines)
                        for statement in exception_config.statements.get():
                            if _norm(statement) == _norm(result.line_str):
                                # We found statement match write to cache
                                key = (result.file_path.as_posix(), result.rule, statement)
                                self._sign_statement_match[key] = self._sign_statement_match.get(key, 0) + 1
                                # Now check if count is not bigger
                                if self._sign_statement_match[key] <= exception_config.statements.get().count(
                                    statement
                                ):
                                    for info in self._signed_exceptions_stat.exceptions_info.values():
                                        for idx, value in enumerate(info.statements):
                                            if _norm(value) == _norm(statement):
                                                info.statements.pop(idx)  # remove first match only
                                                break
                                    return True
                                return False
        return False

    def _get_modified_lines(self, orig_lines: Iterable[str]):
        inside_multi_comment = False
        inside_literal = False
        literal_marker = ""
        # Replaces char with space ' ' if its ascii or non special char

        def modify_char(char):
            return " " if char.isascii() and char not in ["\r", "\n", "\t", "\v", "\b"] else char

        # During parsing file we prepare copy content with replaced comments literals by spaces
        # Such trick simplifies further rules matching
        for line in orig_lines:
            inside_comment = False
            modified_line = ""
            line_length = len(line)
            pos = 0
            while pos < line_length:
                char = line[pos]
                if inside_comment:
                    # For // comment simply replace all chars till the end of string
                    modified_line += modify_char(char)
                elif inside_multi_comment:
                    # Inside a multiline comment
                    if char == "*" and pos < (line_length - 1) and line[pos + 1] == "/":
                        inside_multi_comment = False
                        modified_line += "*/"
                        pos = pos + 1
                    else:
                        modified_line += modify_char(char)
                elif inside_literal:
                    exit_literal = False
                    if literal_marker == '"' and char == '"':
                        backslash_count = 0
                        i = pos - 1
                        while i >= 0 and line[i] == "\\":
                            backslash_count += 1
                            i -= 1
                        exit_literal = (backslash_count % 2) == 0
                    if exit_literal:
                        # End of double quotes
                        inside_literal = False
                        modified_line += char
                    elif (
                        char == ")"
                        and len(literal_marker) > 1
                        and (line_length >= (pos + len(literal_marker)))
                        and line[pos : pos + len(literal_marker)] == literal_marker
                    ):
                        # End of string literal like R"(...)"
                        inside_literal = False
                        modified_line += literal_marker
                        pos = pos + len(literal_marker)
                        continue
                    else:
                        # Replace content inside quotes with spaces
                        modified_line += modify_char(char)
                else:
                    # Outside comments and quotes
                    if char == "/" and pos > 0 and line[pos - 1] == "/":
                        # Ignore the rest of the line after '//'
                        inside_comment = True
                    elif char == "*" and pos > 0 and line[pos - 1] == "/":
                        # Inside a multiline comment /*...*/
                        inside_multi_comment = True
                    # for char literal - replace them as well
                    elif char == "'":
                        if line[pos + 1] == "\\":
                            pos = pos + 4
                        else:
                            pos = pos + 3
                        modified_line += "''"
                        continue
                    elif char == '"':
                        # Inside double literals (R|L|...)"......"
                        inside_literal = True
                        literal_marker = '"'
                        # Do we have raw string literal?
                        if pos > 0 and line[pos - 1] == "R" and pos < (line_length - 1):
                            sep = line[pos + 1 : line.find("(", pos + 1)] if "(" in line[pos:] else line[pos:]
                            literal_marker = f"){sep}{literal_marker}"
                            pos = pos + len(sep) + 2
                            modified_line += f'"{sep}('
                            continue
                    # Keep other characters as they are
                    modified_line += char
                # Go to next char
                pos += 1

            yield modified_line

    def _process_file_content(
        self,
        rules: Iterable[GuidelineRulePluginInterface],
        meta_plugins: Iterable[MetaPluginInterface],
        event: ParseEvent,
    ):
        """
        Reads file content and during reading populates event with read data.
        Also triggers rules when before we start parsing, during parsing and at the end
        """
        result: List[ViolationInfo] = []
        try:
            event.current_event_type = GuidelineParseEventType.START_PARSE
            result.extend(self._apply_rules(rules, event))

            event.current_event_type = GuidelineParseEventType.PARSE_ONGOING
            for modified_line in self._get_modified_lines(event.orig_lines):
                event.modified_lines.append(modified_line)
                result.extend(self._apply_rules(rules, event))

            self.modified_content = "\n".join(event.modified_lines)
            event.current_event_type = GuidelineParseEventType.END_PARSE
            result.extend(self._apply_rules(rules, event))
            result.extend(self._apply_meta_plugins(meta_plugins, event))

        except Exception as e:
            log_error(f"Check file error '{type(e).__name__}': {e}", component_name=self.__class__.__name__)
        return result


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
