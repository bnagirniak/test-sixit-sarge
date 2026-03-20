# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from pathlib import Path
from typing import List, Optional

from common.types.config_types import SargeProject
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.enums import GuidelineParseEventType
from common.types.build_manager import BuildManager


class ParseEvent:
    """
    Represents the parsing event that provides the necessary context for guideline verification rules to operate on.

    Attributes:
        file_path (Path): The path to the file being parsed.
        orig_content (str): The original content of the file before any modifications.
        orig_lines (List[str]): The original lines of the file split by lines.
        modified_content (str): The content of the file after modifications (initially empty).
        modified_lines (List[str]): The lines of the file after modifications (initially empty).
        current_event_type (GuidelineParseEventType): The type of parse event (e.g., start or end of parsing).
        config (BasePluginConfig): Guideline checker plugin config
    """

    def __init__(
        self,
        project: SargeProject,
        config: BasePluginConfig,
        manager: BuildManager,
        event_type=GuidelineParseEventType.START_PROJECT,
    ):
        self.file_path: Optional[Path] = None
        self.orig_content: str = ""
        self.orig_lines: List[str] = []
        self.modified_content: str = ""
        self.modified_lines: List[str] = []
        self.current_event_type: GuidelineParseEventType = event_type
        self.project: SargeProject = project
        self.config: BasePluginConfig = config
        self.manager: BuildManager = manager

    def set_file_info(self, file_path: Path):
        """
        Updates file info
        """
        self.modified_content = ""
        self.modified_lines = []
        if file_path == Path():
            self.file_path = None
            self.orig_content = ""
            self.orig_lines = []
        else:
            self.file_path = file_path
            self.orig_content = file_path.read_text(encoding="utf-8")
            self.orig_lines = self.orig_content.splitlines()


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
