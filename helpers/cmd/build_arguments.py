# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import argparse
import sys
import re
from typing import Optional, Set
from dataclasses import dataclass, field
from pathlib import Path

from common.types.enums import BuildEngine, BuildCmdFlags, LogLevel, StageType
from common.utils.log import log_debug, log_info
from common.utils.system import (
    PlatformInfo,
    get_project_repo_root,
    parse_single_platform,
    get_sarge_project_file,
    check_ninja_available,
)
from common.types.exceptions import CmdParametersError
from common.types.string_config_type import ConfigurationType


@dataclass
class BuildArguments:
    """
    Dataclass to encapsulate the build arguments parsing logic for SARGE build.py script

    Attributes:
        engine (BuildEngine): The build engine to use.
        configurations (ConfigurationType): The build type configurations.
        platforms (Set[BuildPlatforms]): The platforms to build for.
        flags (Set[BuildCmdFlags]): The set of enabled flags.
        build_path (Optional[Path]): The build path.
    """

    project_directory: Optional[Path] = None
    project_file: Optional[Path] = None
    engine: BuildEngine = BuildEngine.CMAKE
    configuration: ConfigurationType = ConfigurationType("release")
    platform: PlatformInfo = PlatformInfo()
    flags: Set[BuildCmdFlags] = field(default_factory=set)
    log_level: LogLevel = LogLevel.INFO
    build_path: Optional[Path] = None
    stage: Set[StageType] = field(default_factory=set)

    @property
    def sarge_project_file(self) -> Path:
        if not self.project_file:
            raise CmdParametersError("Failed to get sarge.json/sarge-local.json from input parameters configuration")
        return self.project_file

    def validate_parameters(self):
        """
        Checks if specified parameters are valid, in case of issue raise an error

        Raises:
            CmdParametersError in case if any issue with specified parameter is detected
        """
        self._validate_project_directory()

        if not self.engine.is_ninja and check_ninja_available():
            log_info("NINJA build engine is recommented to use for better performance")

        if BuildCmdFlags.DIRTY in self.flags:
            # dirty build is always unofficial
            self.flags.add(BuildCmdFlags.UNOFFICIAL)

        if StageType.DEPLOY in self.stage:
            if BuildCmdFlags.OFFICIAL in self.flags or BuildCmdFlags.UNOFFICIAL in self.flags:
                raise CmdParametersError("--deploy flag cannot be used with --official or --unofficial build")
        elif BuildCmdFlags.OFFICIAL in self.flags:
            if BuildCmdFlags.UNOFFICIAL in self.flags:
                raise CmdParametersError("--official flag cannot be used with --unofficial or --dirty build")
        elif BuildCmdFlags.UNOFFICIAL not in self.flags:
            # we don't have --deploy, --official or --unofficial flags, so we assume OFFICIAL build
            self.flags.add(BuildCmdFlags.OFFICIAL)
        if re.search(r"\s", self.configuration.value):
            raise CmdParametersError(f"--conf variant cannot have spaces or tabs ({self.configuration.value})")

        # official build is always clean
        if BuildCmdFlags.UNOFFICIAL not in self.flags:
            self.flags.add(BuildCmdFlags.CLEAN)

    def _validate_project_directory(self):
        """
        Checks if specified project directory is valid

        Raises:
            CmdParametersError in case if any issue with specified parameter is detected
        """
        # Validate project directory
        if not self.project_directory:
            raise CmdParametersError("Project directory is not provided in build.py arguments")
        elif not self.project_directory.exists():
            if BuildCmdFlags.SMARTCO not in self.flags:
                raise CmdParametersError(f"Project directory {self.project_directory.as_posix()} doesnt exists")
            log_debug(
                f"Project directory dont exists {self.project_directory.as_posix()}. Will use smartco for checkout."
            )
        elif not self.project_directory.is_dir():
            raise CmdParametersError(f"Provided path {self.project_directory.as_posix()} doesnt point to DIRECTORY")
        elif not get_sarge_project_file(self.project_directory).exists():
            if BuildCmdFlags.SMARTCO not in self.flags:
                raise CmdParametersError(
                    f"Project file sarge.json/sarge-local.json doesn exists in directory {self.project_directory.as_posix()}"
                )
            log_debug(
                f"Project file don't exists {self.project_directory.as_posix()}/sarge.json. Will use smartco for checkout."
            )

        self.project_file = get_sarge_project_file(self.project_directory)

    @staticmethod
    def _get_parser():
        """
        Create argument parser
        """
        parser = argparse.ArgumentParser(description="SARGE build.py cmd parameters")
        parser.add_argument(
            "project_directory",
            nargs="?",
            default=Path.cwd(),
            type=Path,
            help="Specify the sarge project directory (either relative to CWD or absolute). Defaults to CWD if not provided.",
        )
        parser.add_argument(
            "--engine",
            choices=[e.value for e in BuildEngine],
            default=BuildEngine.CMAKE.value,
            help="Specify build engine",
        )
        parser.add_argument(
            "--conf",
            type=lambda v: (
                v if v.strip() else (_ for _ in ()).throw(argparse.ArgumentTypeError("--conf cannot be empty"))
            ),
            required=True,
            help="Specify non-empty build configuration (usage: --conf example_config_name)",
        )
        parser.add_argument(
            "--stage",
            metavar="STAGE",
            nargs="+",  # allows multiple values: --stage build test deploy
            choices=[s.value for s in StageType],
            default=[StageType.BUILD.value, StageType.TEST.value],
            help=(
                "Specify one or more build stages. "
                f"Available values: {', '.join(s.value for s in StageType)}. "
                "Example: --stage build test"
            ),
        )
        parser.add_argument(
            "--platforms",
            default="native",
            help="Specify platform to build (native, windows, linux, android, android_arm64, ios, etc)",
        )
        parser.add_argument(
            "--log-level", choices=[ll.value for ll in LogLevel], default=LogLevel.INFO.value, help="Log Level mode"
        )
        # For each supported flag lets add a cmd parameter
        for flag in BuildCmdFlags:
            parser.add_argument(f"--{flag.value}", action="store_true", help=f"Enable {flag.value} flag")
        parser.add_argument("--buildpath", type=Path, help="Specify the build path")
        return parser

    @staticmethod
    def get_platform_info():
        """
        Gets only platform information from arguments
        """
        parser = BuildArguments._get_parser()
        parsed_args = parser.parse_args()
        return parse_single_platform(parsed_args.platforms)

    @staticmethod
    def get_configuration():
        """
        Gets only configuration from arguments
        """
        parser = BuildArguments._get_parser()
        parsed_args = parser.parse_args()
        return ConfigurationType(parsed_args.conf)

    @staticmethod
    def parse():
        """
        Parses command line arguments and assigns them to the instance variables.

        Raises:
            ValueError: If deprecated parameters are used.
        """
        log_info(f"Full command line: {' '.join(sys.argv)}")
        parser = BuildArguments._get_parser()
        parsed_args = parser.parse_args()
        args = BuildArguments()
        args.project_directory = (
            parsed_args.project_directory
            if parsed_args.project_directory.is_absolute()
            else (get_project_repo_root(Path(__file__)).absolute() / parsed_args.project_directory).resolve().absolute()
        )
        args.engine = BuildEngine.from_str(parsed_args.engine)
        args.stage = {StageType.from_str(name) for name in parsed_args.stage}
        args.log_level = LogLevel.from_str(parsed_args.log_level)
        args.configuration = ConfigurationType(parsed_args.conf)
        args.platform = parse_single_platform(parsed_args.platforms)
        args.flags = {flag for flag in BuildCmdFlags if getattr(parsed_args, flag.value.replace("-", "_"))}
        args.build_path = parsed_args.buildpath
        args.validate_parameters()
        return args

    def __str__(self):
        return (
            f"Sarge Project Dir: {self.project_directory.absolute().as_posix() if self.project_directory else 'N/A'}\n"
            f"Build Engine: {self.engine}\n"
            f"Configuration: {self.configuration}\n"
            f"Build Path: {self.build_path}\n"
            f"Platform: {self.platform}\n"
            f"Flags: {self.flags}\n"
            f"Log Level: {self.log_level}\n"
            f"Stages: {self.stage}\n"
        )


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
