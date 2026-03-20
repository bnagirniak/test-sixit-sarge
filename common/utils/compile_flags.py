# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import re

# =======================================
# WARNING_FLAGS_PREFIXES
#
# Prefixes identifying compiler warning-related flags.
# These prefixes are used to detect, filter, or validate warning controls
# across supported toolchains.
#
# ──────────────────────────────────────────────────────────────────────
# GCC / Clang / AppleClang
#
#   -Wall                  Enable common warnings
#   -Wextra                Enable extra warnings
#   -Wpedantic             Enable pedantic warnings
#
#   -Wno-<warning>         Disable a specific warning
#     e.g. -Wno-unused-parameter
#
#   -Werror                Treat all warnings as errors
#   -Werror=<warning>      Treat a specific warning as an error
#     e.g. -Werror=conversion
#
#   -Wno-error=<warning>   Disable error promotion for a specific warning
#
# IMPORTANT:
#   Do NOT treat bare "-W" as a warning prefix, because flags like:
#     -Wl,<args>   (linker flags)
#     -Wp,<args>   (preprocessor flags)
#   are NOT warning-related and must not be filtered out.
#
# ──────────────────────────────────────────────────────────────────────
# MSVC (Microsoft Visual C++)
#
#   /W<number>             Set global warning level
#     e.g. /W3, /W4
#
#   /Wall                  Enable all warnings
#
#   /wd<number>            Disable a specific warning
#     e.g. /wd4267
#
#   /we<number>            Treat a specific warning as an error
#     e.g. /we4267
#
#   /WX                    Treat all warnings as errors
#
WARNING_FLAGS_PREFIXES = [
    # GCC / Clang
    re.compile(r"^-W(?![lp],)"),
    # MSVC
    "/W",  # /W3, /W4
    "/Wall",
    "/wd",  # disable warning
    "/we",  # warning as error
    "/WX",  # all warnings as errors
]


def _matches_warning_prefix(flag: str) -> bool:
    return any(flag.startswith(m) if isinstance(m, str) else m.match(flag) for m in WARNING_FLAGS_PREFIXES)


def detect_non_warning_flags(text: str) -> list[str]:
    """Return flags which are NOT supposed to be warning flags for compilers."""
    return [w for w in text.split() if not _matches_warning_prefix(w)]


def detect_warning_flags(text: str) -> list[str]:
    """Return flags which ARE supposed to be warning flags for compilers."""
    return [w for w in text.split() if _matches_warning_prefix(w)]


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
