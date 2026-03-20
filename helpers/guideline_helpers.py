# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import re


def contains_keyword(line: str, keyword: str) -> bool:
    """
    Checks whether the given `keyword` appears in `line` as a standalone word.

    A standalone word means it's not part of another identifier (e.g., 'some_keyword' won't match 'keyword'),
    but it may be surrounded by spaces, punctuation, or other symbols like '::', '(', ',', etc.

    Args:
        line (str): The line of text to search.
        keyword (str): The word to look for.

    Returns:
        bool: True if the keyword appears as a separate word in the line; False otherwise.
    """
    pattern = r"\b{}\b".format(re.escape(keyword))
    return re.search(pattern, line) is not None


def contains_function_call(line: str, func_name: str) -> bool:
    """
    Checks whether the given line contains a function call to `func_name`.

    The function name must appear as a standalone identifier, optionally followed by
    whitespace, and then a `(` character indicating a function call.

    This avoids false positives such as:
    - variable names like `some_func_name`
    - member access like `obj.func_name` or `ptr->func_name`
    - function declarations or types like `void func_name`

    Args:
        line (str): The input line of code to search.
        func_name (str): The name of the function to detect.

    Returns:
        bool: True if a call to `func_name` is detected, False otherwise.
    """
    pattern = r"(?<![\w.>])\b{}\b\s*\(".format(re.escape(func_name))
    return re.search(pattern, line) is not None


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
