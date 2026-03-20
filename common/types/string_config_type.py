# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import re


class StringConfigType:
    """
    Simple type holding a string value with token-exact `has()` and `is_*` checks.
    Tokens are separated by underscores ('_'), case-insensitive.
    """

    def __init__(self, value: str = ""):
        self.value = (value or "").strip().lower()

    def __str__(self) -> str:
        return self.value

    def __repr__(self) -> str:
        return f"StringConfigType(value={self.value!r})"

    def __fspath__(self) -> str:
        """To be used for Path convertion"""
        return self.value

    def __eq__(self, other):
        if isinstance(other, StringConfigType):
            return self.value == other.value
        if isinstance(other, str):
            return self.value == other
        raise AttributeError(f"{self.__class__.__name__!s} cannot be compared with {other.__class__.__name__!s}")

    def __hash__(self) -> int:
        return hash(self.value)

    @staticmethod
    def _token_present(haystack: str, word: str) -> bool:
        """
        Return True if `word` appears in `haystack` as a full token delimited by underscores, or at start/end.
        Case-insensitive.
        Examples that return True (for haystack='debug_with_asan'):
          'debug', 'with', 'asan', 'with_asan'
        Examples that return False:
          'deb', 'san', 'bug', 'ith', 'as'
        """
        if not isinstance(word, str) or not word:
            return False
        pat = rf"(?:(?<=_)|^){re.escape(word)}(?:(?=_)|$)"
        return re.search(pat, haystack, flags=re.IGNORECASE) is not None

    def has(self, part) -> bool:
        """
        True if `part` (string or ConfigurationType) is present as a whole token or valid token sequence.
        """
        if isinstance(part, StringConfigType):
            part = str(part)
        if not isinstance(part, str):  # get string value from other instance
            return False
        return self._token_present(self.value, (part or "").lower())

    def __getattr__(self, name: str):
        """
        Support token-exact `is_<token>` checks (case-insensitive)
        """
        if isinstance(name, str) and name.startswith("is_"):
            token = name[3:]
            return self._token_present(self.value, token)
        raise AttributeError(f"{self.__class__.__name__!s} has no attribute {name!r}")


# Lets define alias for config type (it future it might be a child class)
ConfigurationType = StringConfigType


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
