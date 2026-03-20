# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import pytest
import os
from pathlib import Path
from common.types.string_config_type import StringConfigType


def test_basic_has_and_is():
    cfg1 = StringConfigType("debug_with-asan")
    cfg2 = StringConfigType("asan")
    cfg3 = StringConfigType("release_cpu")
    cfg4 = StringConfigType("with-asan")

    # String form
    assert not cfg1.has("with")
    assert not cfg1.has("asan")
    assert not cfg1.has("cpu")
    assert cfg1.has("with-asan")

    # Overload (StringConfigType argument)
    assert not cfg1.has(cfg2)
    assert not cfg1.has(cfg3)

    # Dynamic is_ checks
    assert cfg1.is_debug
    assert not cfg1.is_asan
    assert not cfg1.is_release
    assert cfg2.is_asan


def test_path_integration(tmp_path):
    cfg1 = StringConfigType("debug_with_asan")
    cfg2 = StringConfigType("asan")

    # `os.fspath` must work (requires __fspath__ -> str)
    assert os.fspath(cfg1) == "debug_with_asan"
    assert os.fspath(cfg2) == "asan"

    # Join with Path using `/` operator
    p = tmp_path / "out" / cfg1
    assert isinstance(p, Path)
    assert p.name == "debug_with_asan"  # last segment is the cfg string

    # Actually write/read a file at that path to prove full integration
    (tmp_path / "out").mkdir(parents=True, exist_ok=True)
    p.write_text("ok")
    assert p.read_text() == "ok"
    assert (tmp_path / "out" / "debug_with_asan").exists()

    # String/repr sanity (optional but useful)
    assert str(cfg1) == "debug_with_asan"  # if you implemented __str__ to return value
    assert "StringConfigType(" in repr(cfg1)  # __repr__ stays informative


def test_token_boundaries():
    cfg = StringConfigType("debug_with_asan")
    assert cfg.has("debug")
    assert cfg.has("with")
    assert cfg.has("asan")
    assert cfg.has("with_asan")
    assert not cfg.has("deb")
    assert not cfg.has("ith")
    assert not cfg.has("bug")

    assert cfg.is_debug
    assert cfg.is_with
    assert cfg.is_asan
    assert not cfg.is_release


def test_multitoken_and_case():
    cfg3 = StringConfigType("release_with_lto_cpu")
    assert cfg3.has("with_lto")
    assert cfg3.has("lto_cpu")
    assert not cfg3.has("to_cp")
    assert not cfg3.has("lease")

    cfg4 = StringConfigType("DeBuG_With_ASAN")
    assert cfg4.has("debug")
    assert cfg4.has("with_asan")
    assert cfg4.is_debug
    assert cfg4.is_with
    assert cfg4.is_asan


def test_empty_and_invalid():
    cfg = StringConfigType("")
    assert not cfg.has("anything")
    with pytest.raises(AttributeError):
        _ = cfg.not_is_attr


def test_invalid_type():
    cfg = StringConfigType("")
    # Invalid type passed to has() should just return False
    assert not cfg.has(111)


def test_equality_and_hash():
    a = StringConfigType("debug")
    b = StringConfigType("debug")
    c = StringConfigType("release")
    assert a == b
    assert a != c
    assert {a, b, c}  # should hash fine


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
