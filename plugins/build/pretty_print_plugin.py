# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import copy
import re
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, Any

import common.utils.smart_json as json
from common.interfaces.plugin_interface import PluginInterface
from common.interfaces.base_plugin_config import BasePluginConfig
from common.types.enums import PluginType
from common.types.json_property import JsonProperty
from common.types.plugin_description_info import PluginDescriptionInfo
from common.types.build_manager import BuildManager
from common.utils.log import log_info, log_time_info


class NatvisConstructor:
    def __init__(self, build_path: Path, json_files: list, natvis_files: list):
        self.build_path = build_path
        self.json_files = json_files
        self.natvis_files = natvis_files

    def format_name(self, name):
        return name.replace("<", "&lt;").replace(">", "&gt;").replace("fp", "*")

    def write_header(self, f):
        f.write('<?xml version="1.0" encoding="utf-8"?>\n')
        f.write('<AutoVisualizer xmlns="http://schemas.microsoft.com/vstudio/debugger/natvis/2010">\n\n')

    def write_footer(self, f):
        f.write("</AutoVisualizer>\n")

    def format_members_sequential(self, entry, f):
        members = ""
        if len(entry["members"]) > 1:
            members += "{{"
        for member in entry["members"]:
            members += "{" + member + "}, "
        members = re.sub(", $", "", members)
        if len(entry["members"]) > 1:
            members += "}}"
        f.write(f"      <DisplayString>{members}</DisplayString>\n")

    def format_members_cascade(self, entry, f):
        f.write("		<Expand>\n")
        for i in range(len(entry["members"])):
            f.write('			<Item  Name="{0}">{1}</Item>\n'.format(entry["member_names"][i], entry["members"][i]))
        f.write("		</Expand>\n")

    def entry_to_natvis(self, entry, f):
        name = entry["name"]
        name = self.format_name(name)
        f.write('   <Type Name="{}">\n'.format(name))
        if entry["layout"] == "sequential":
            self.format_members_sequential(entry, f)
        elif entry["layout"] == "cascade":
            self.format_members_sequential(entry, f)
            self.format_members_cascade(entry, f)
        f.write("   </Type>\n\n")

    def construct_pretty_printers(self):
        if not self.json_files:
            return
        pp_natvis = self.build_path / "pretty_printers.natvis"
        log_info(f"Generating {pp_natvis}", component_name="pretty-print")
        with open(pp_natvis, "w") as pp_file:
            self.write_header(pp_file)
            for json_file in self.json_files:
                js = json.loads(json_file.read_text())
                for entry in js["natvis"]:
                    self.entry_to_natvis(entry, pp_file)
            self.write_footer(pp_file)
        self.natvis_files.append(pp_natvis)

    def install_natvis_files(self):
        vcxproj = self.build_path / "ALL_BUILD.vcxproj"
        lines = vcxproj.read_text().splitlines(True)
        project_start = next((i for i, line in enumerate(lines) if re.match("<Project .*>", line)), -1)

        includes_str = "\n".join(f'    <Natvis Include="{natvis_file}"/>' for natvis_file in self.natvis_files)
        lines.insert(
            project_start + 1,
            f"""  <ItemGroup>
{includes_str}
  </ItemGroup>
""",
        )

        vcxproj.write_text("".join(lines))
        log_info(f"Installed natvis into {self.build_path}", component_name="pretty-print")


class PrettyPrintPlugin(PluginInterface):
    """
    Helper build plugin which adds pretty print IDE configuration
    """

    @dataclass
    class PrettyPrintConfig(BasePluginConfig):
        """
        Derived target JSON configuration

        Attributes:
            ide_helpers_path (JsonProperty[str]): path to IDE helpers folder
        """

        ide_helpers_path: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]("ide-helpers"))

        def from_dict(self, config_dict: Dict[str, Any]):
            if "plugin-config" not in config_dict:
                return self
            plugin_config = copy.deepcopy(config_dict["plugin-config"])
            self.validate_cfg_elements(plugin_config, [("ide-helpers-path", str)])
            if "ide-helpers-path" in plugin_config:
                self.ide_helpers_path.value = plugin_config["ide-helpers-path"]
            return self

    @staticmethod
    def type():
        """
        Returns the type of the plugin.
        """
        return PluginType.BUILD

    @staticmethod
    def name():
        return "pretty-print"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo(
            "SIXIT build plugin for pretty print values in IDEs", PrettyPrintPlugin, PrettyPrintPlugin.PrettyPrintConfig
        )

    def build(self, build_info: BuildManager):
        """
        Construct and install pretty-print configuration in IDEs
        """
        if not build_info.platform_info.platform.is_windows or build_info.build_engine.is_ninja:
            return

        with log_time_info(self.name()):
            paths = []
            ide_helpers_path = build_info.root_project.get_config(
                self.name(), "ide-helpers-path", build_info.platform_info
            )
            if ide_helpers_path:
                paths.append(build_info.root_project_path / ide_helpers_path)
            if build_info.dependencies:
                for dep_path, dep in build_info.dependencies.items():
                    ide_helpers_path = dep.get_config(self.name(), "ide-helpers-path", build_info.platform_info)
                    if ide_helpers_path:
                        paths.append(build_info.repo_root_path / dep_path / ide_helpers_path)

            json_files = [f for path in paths for f in path.glob("pretty_printers.json")]
            natvis_files = [f for path in paths for f in path.glob("*.natvis")]
            if not json_files and not natvis_files:
                return

            natvis = NatvisConstructor(build_info.build_path, json_files, natvis_files)
            natvis.construct_pretty_printers()
            natvis.install_natvis_files()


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
