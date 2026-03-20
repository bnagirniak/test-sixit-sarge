# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco
import platform

from pathlib import Path

# Predefined plugins directory for all sarge plugins# Sarge module version
SARGE_VERSION = "0.0.1"

# =======================================
# Directories info

# Define the base sarge project directory path
SARGE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = SARGE_DIR.parent.parent

UPLOAD_ARTIFACT_FOLDER = "sixit-upload"
EARTH_SARGE_FILE = "earth_to_sarge.txt"

# Predefined plugins directory for all sarge plugins
SARGE_PLUGINS_DIR = SARGE_DIR / "plugins"
# Predefined configs directory with various project configurations
SARGE_CONFIGS_DIR = SARGE_DIR / "configs"
# Predefined dir with user public keys
SARGE_PUBLICKEYS_DIR = SARGE_DIR / "public_keys"
# Build directory name
BUILD_DIR_NAME = "build"
# Build directory name
OUT_BUILD_DIR_NAME = f"out/{BUILD_DIR_NAME}"
# Default timeout for project build = 120 minutes (in seconds)
SARGE_PROJECT_BUILD_TIMEOUT = 120 * 60
# SIXIT env var names
SIXIT_CCACHE_BIN = "SIX_IT_CCACHE_BIN"
SIXIT_LLVM_PATH = "SIX_IT_LLVM_PATH"

# =======================================
# Platform related information

# Host names
HOST_SYSTEM_NAME = platform.system()
HOST_IS_WINDOWS = HOST_SYSTEM_NAME == "Windows"
HOST_IS_DARWIN = HOST_SYSTEM_NAME == "Darwin"
HOST_IS_LINUX = HOST_SYSTEM_NAME == "Linux"

ANDROID_NDK_ENV_VAR_NAME = "SIX_IT_ANDROIDNDK"
EMSDK_VAR_NAME = "SIX_IT_EMSDK"
OFFICIAL_BUILD_VAR_NAME = "SIX_IT_OFFICIAL_BUILD"
SNAPSHOT_TIMESTAMP_VAR_NAME = "SIX_IT_SNAPSHOT_TIMESTAMP"

NOTARYTOOL_PASSWORD = "/Users/dev/6it_macos_notarytool_password.txt"

# =======================================
# EnvVars to be used by sarge module:

# Points to json cred file which contains uname and password
SIXIT_SVN_CREDENTIALS_FILE = "SIX_IT_SVN_CREDENTIALS_FILE"
# Points to directory with sarge public keys for authorized users
SIXIT_SARGE_PUBLIC_KEYS = "SIXIT_SARGE_PUBLIC_KEYS"
# =======================================

OFFICIAL_BUILD_IP = (
    "5.79.102.187",  # Windows_DEV/CI, UBUNTU_CI/DEV
    "164.215.5.8",  # MacM2_at_SR
    "62.210.163.119",  # risc-v machine
)

TELL_MY_IP = "http://3.79.214.17:6920/"

HEADER_GUARD_PREFIX_REPLACEMENT = (
    ("1st", "first"),
    ("2nd", "second"),
    ("3rd", "third"),
    ("4th", "fourth"),
    ("5th", "fifth"),
    ("6th", "sixth"),
    ("7th", "seventh"),
    ("8th", "eighth"),
    ("9th", "ninth"),
    ("0", "zero"),
    ("1", "one"),
    ("2", "two"),
    ("3", "three"),
    ("4", "four"),
    ("5", "five"),
    ("6", "six"),
    ("7", "seven"),
    ("8", "eight"),
    ("9", "nine"),
    ("-", "minus"),
    ("_", "underscore"),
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
