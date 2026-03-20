# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from enum import Enum, IntEnum, unique


class BaseStrEnum(Enum):
    """
    A base enum class that ensures string values are compared and used in a case-insensitive manner.

    This class extends the standard Enum class and overrides the necessary methods to make
    string comparisons case-insensitive. It also ensures that string values are stored in
    lower case to maintain consistency.
    """

    def __new__(cls, value):
        """
        Creates a new instance of the enum, ensuring that string values are stored in lower case.

        Args:
            value (str): The value of the enum member.
            *args: Additional positional arguments.
            **kwargs: Additional keyword arguments.
        Returns:
            BaseEnum: A new instance of the BaseEnum class.
        """
        if isinstance(value, str):
            value = value.lower()
        obj = object.__new__(cls)
        obj._value_ = value
        return obj

    def __lt__(self, other):
        """
        Check if the other object is also an instance of BaseStrEnum
        """
        if isinstance(other, BaseStrEnum):
            return self.name < other.name  # or self.value < other.value
        return NotImplemented

    def __eq__(self, other):
        """
        Compares the enum member with another value, using case-insensitive comparison for strings.

        Args:
            other (Any): The value to compare with.
        Returns:
            bool: True if the values are equal, False otherwise.
        """
        if isinstance(other, Enum):
            return self.value == other.value
        elif isinstance(other, str):
            return self.value == other.lower()
        return NotImplemented

    def __getattr__(self, name):
        """
        Dynamically 'creates' check properties for enum items.

        This method is called when an attribute is accessed that doesn't exist in the usual places.
        It checks if the attribute name starts with 'is_' and matches it to enum members.
        If a match is found, it returns True if the current enum item matches the attribute, otherwise False.

        Arguments:
            name (str): The name of the attribute being accessed.
        Returns:
            True if the enum item matches the attribute, False otherwise.
        Raises:
            AttributeError: If the attribute name doesn't start with 'is_' or doesn't match any enum members.
        """
        if name.startswith("is_"):
            item = name[3:].upper()
            if item in self.__class__.__members__:
                return self == self.__class__.__members__[item]
            raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")
        return None

    def __str__(self):
        """
        Gets string representation of str enum
        """
        return self.value

    def __hash__(self):
        """
        Returns the hash value of the enum member, ensuring consistency with case-insensitive storage.

        Returns:
            int: The hash value of the enum member.
        """
        return hash(self.value)

    @classmethod
    def from_str(cls, value):
        """
        Returns the enum member corresponding to the given string, using case-insensitive lookup.

        Args:
            value (str): The string value to look up.
        Returns:
            BaseStrEnum: The corresponding enum member.
        Raises:
            KeyError: If the string value does not correspond to any enum member.
        """
        value = value.lower()
        for member in cls:
            if member.value.lower() == value:
                return cls(member)
        raise KeyError(f"{value} is not a valid {cls.__name__}")


@unique
class FileType(BaseStrEnum):
    """Set of supported files"""

    CPP = "cpp"
    H = "h"
    Y = "y"
    C = "c"
    CC = "cc"
    OBJC = "m"
    OBJCPP = "mm"
    ASM = "s"
    ASM_MASM = "asm"
    QRC = "qrc"
    SO = "so"
    A = "a"
    LIB = "lib"
    DLL = "dll"
    RES = "res"
    PCH = "pch"
    NONE = ""

    @property
    def is_shared_lib(self):
        """
        checks if type belongs to shared library file
        """
        return self.is_dll or self.is_so

    @property
    def is_static_lib(self):
        """
        checks if type belongs to static library file
        """
        return self.is_a or self.is_lib

    @property
    def is_library_file(self):
        """
        Checks if type belongs to library file
        """
        return self.is_so or self.is_a or self.is_lib or self.is_dll

    @property
    def is_resource(self):
        """
        Checks if type belongs to resource file
        """
        return self.is_res


@unique
class TargetType(BaseStrEnum):
    """Defines unique values of target type"""

    STATIC_LIB = "STATIC_LIB"
    SHARED_LIB = "SHARED_LIB"
    EXECUTABLE = "EXECUTABLE"
    HEADER_LIB = "HEADER_LIB"
    IMPORT_LIB = "IMPORT_LIB"


@unique
class ProjectLanguage(BaseStrEnum):
    """Defines unique values of supported project language"""

    CPP = "c++"
    JS = "JS"


@unique
class SourceControlType(BaseStrEnum):
    """SourceControlTypes values"""

    SVN = "svn"
    GIT = "git"


@unique
class BoxType(BaseStrEnum):
    """Supported types of BuildBox"""

    VM = "vm"
    HOST = "host"


@unique
class BuildPlatforms(BaseStrEnum):
    """Supported types of various build platforms"""

    MACOS = "macos"
    WINDOWS = "windows"
    LINUX = "linux"
    IOS = "ios"
    ANDROID = "android"
    EMSCRIPTEN = "emscripten"
    DOXYGEN = "doxygen"
    NODEJS = "nodejs"
    MKDOCS = "mkdocs"


@unique
class BuildArch(BaseStrEnum):
    """Supported types of various build architectures"""

    NONE = "NA"
    X86 = "x86"
    X86_64 = "x86_64"
    ARM64 = "arm64"
    RISCV64 = "riscv64"


@unique
class BuildCompiler(BaseStrEnum):
    """Supported compilers"""

    AUTO_DETECTED = ""
    MSVC = "msvc"
    GCC = "gcc"
    CLANG = "clang"


@unique
class BuildEngine(BaseStrEnum):
    """Supported build engine types"""

    CMAKE = "cmake"
    NINJA = "ninja"
    GRADLE = "gradle"


@unique
class BuildCmdFlags(BaseStrEnum):
    """Supported build enum flags for build.py cmd"""

    UNOFFICIAL = "unofficial"
    OFFICIAL = "official"
    DIRTY = "dirty"
    EXPERIMENTAL = "experimental"
    CLEAN = "clean"
    NOTEST = "notest"
    SILENT = "silent"
    SMARTCO = "smartco"
    PROFILE_BUILD = "profile-build"
    DEV_GENERATE = "dev-generate"
    DEV_COMPILE = "dev-compile"
    RETURN_DEPENDENCIES = "return-dependencies"


@unique
class StageType(BaseStrEnum):
    """Supported stage values for build.py cmd"""

    DEPLOY = "deploy"
    BUILD = "build"
    TEST = "test"
    CLANG_TIDY = "clang-tidy"


@unique
class LogLevel(BaseStrEnum):
    """Supported logging levels"""

    FATAL = "FATAL"
    ERROR = "ERROR"
    WARNING = "WARNING"
    INFO = "INFO"
    DEBUG = "DEBUG"
    TRACE = "TRACE"


@unique
class PluginType(BaseStrEnum):
    """Supported plugin types"""

    BUILD = "build"
    SOURCE_CONTROL = "source_control"
    PRE_BUILD = "pre_build"
    POST_BUILD = "post_build"
    TEST = "test"
    CMAKE = "cmake"
    GUIDELINE_RULE = "guideline_rule"


@unique
class PluginTimeoutType(BaseStrEnum):
    """Supported timeout types"""

    TOTAL_PIPELINE = "total"


@unique
class GuidelineViolationType(BaseStrEnum):
    """Type of error to be used in case of guideline rule violation"""

    WARNING = "warning"
    ERROR = "error"
    NONE = "none"


@unique
class GuidelineParseEventType(BaseStrEnum):
    """Type of guideline checker parsing event"""

    START_PROJECT = "start_project"
    START_PARSE = "start_parse"
    PARSE_ONGOING = "parse_ongoing"
    END_PARSE = "end_parse"
    END_PROJECT = "end_project"


@unique
class BuildIssueCode(IntEnum):
    """Supported build issue codes which are used as exit codes"""

    NONE = 0
    EXTERNAL = 1
    ENVIRONMENT_RUNTIME = 101
    PROFILE_ACCESS = 102
    PLUGIN_ACCESS = 103
    PLUGIN_IMPLEMENTATION = 104
    JSON_CONFIG_VALUE = 105
    RETRY_HELPER = 106
    SVN_PLUGIN_COMMAND = 107
    FILE_SYSTEM = 108
    WARNING_AS_ERROR = 109
    ENVIRONMENT_CONFIG = 110
    EXTERNAL_PROCESS = 111
    CMD_PARAMETERS = 112
    TEST_ERROR = 113
    BUILD_ERRORS = 114
    CMAKE_ERROR = 115
    ENVIRONMENT_TEMPORARY_ISSUE = 116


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
