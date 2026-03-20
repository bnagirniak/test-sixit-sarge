# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

"""
smart_json
==========

A small compatibility wrapper around Python's standard :mod:`json` module and
the optional :mod:`json5` module.

Goals
-----

* Prefer :mod:`json5` when it is installed (allows comments, trailing commas,
  unquoted keys and other JSON5 extensions).
* Fall back to the standard library :mod:`json` module when :mod:`json5` is not
  available.
* Expose a drop-in compatible subset of the :mod:`json` API:
  :func:`loads`, :func:`load`, :func:`dumps`, :func:`dump`,
  as well as :data:`JSONDecodeError`.
* When running without :mod:`json5` and parsing fails, emit a one-time hint
  suggesting to install json5 (useful when files contain JSON5 syntax but the
  environment only has std json).

Typical usage
-------------

Instead of importing the standard json module directly:

    import common.utils.smart_json as json

    data = json.load(open("config.json", "r", encoding="utf-8"))
    text = json.dumps(data, indent=2)

Behavior
--------

* If :mod:`json5` is available:
    * :func:`loads` and :func:`load` delegate to :func:`json5.loads` and
      :func:`json5.load`.
    * :func:`dumps` and :func:`dump` delegate to :func:`json5.dumps` and
      :func:`json5.dump`.
    * :data:`JSONDecodeError` is an alias for :class:`Exception` (json5 does not
      define a dedicated JSONDecodeError type).
* If :mod:`json5` is not available:
    * All operations are delegated to the standard :mod:`json` module.
    * :data:`JSONDecodeError` is an alias for :class:`json.JSONDecodeError`.
    * On any :class:`JSONDecodeError` from :func:`loads` or :func:`load`, a
      single warning message is printed to stderr suggesting to install json5,
      then the original exception is re-raised.

This module is intended for internal use wherever configuration files may
contain JSON5 features, but the runtime environment is not guaranteed to have
:mod:`json5` installed.
"""

from __future__ import annotations
from functools import lru_cache
from typing import Any

from common.utils.log import log_info, log_fatal
from common.types.exceptions import JsonConfigValueIssue

_USING_JSON5 = False
_WARNED_JSON5_MISSING = False


@lru_cache(maxsize=1)
def _log_backend_selected(message: str) -> None:
    # one-time per process (even if module is importlib.reload()'d)
    log_info(message)


try:
    import json5 as _impl

    # json5 typically raises ValueError or a generic exception; we alias a broad
    # base so callers can catch JSONDecodeError uniformly.
    JSONDecodeError = Exception
    _USING_JSON5 = True
    log_info("smart_json: using JSON5 as backend.")
except ImportError:
    import json as _impl

    JSONDecodeError = _impl.JSONDecodeError
    _USING_JSON5 = False
    log_info("smart_json: JSON5 not available, falling back to std json.")


def _maybe_warn_json5_hint(exc: BaseException) -> None:
    """
    Emit a one-time hint that JSON5 may be required.
    This helper is called when parsing fails while the module is currently
    using the standard :mod:`json` backend. Its purpose is to guide users who
    might be trying to parse files that rely on JSON5 extensions (comments,
    trailing commas, etc.) without having :mod:`json5` installed.

    The warning is printed at most once per process lifetime.
    Args:
        exc:
            The exception raised by the underlying JSON parser. It is not
            modified or suppressed; this function only logs additional context.
    """
    global _WARNED_JSON5_MISSING

    if _USING_JSON5:
        return

    if _WARNED_JSON5_MISSING:
        return

    _WARNED_JSON5_MISSING = True
    log_fatal(
        JsonConfigValueIssue,
        "smart_json: failed to parse JSON. "
        "If your json file contains comments, trailing commas or other JSON5 syntax, "
        "please install json5:\n    `pip install json5`",
    )


def loads(s: str, *args: Any, **kwargs: Any) -> Any:
    """
    Parse a JSON or JSON5 document from a string.
    This function is intended as a drop-in replacement for :func:`json.loads`.
    Behavior:
        * If :mod:`json5` is available, this calls :func:`json5.loads` and thus
          supports JSON5 extensions (comments, trailing commas, etc.).
        * If :mod:`json5` is not available, this calls :func:`json.loads`.
          If parsing fails with :class:`JSONDecodeError`, a one-time warning
          is logged suggesting to install :mod:`json5`, and the original
          exception is re-raised.
    Args:
        s:
            The JSON/JSON5 document as a string.
        *args:
            Positional arguments forwarded as-is to the underlying implementation
            (:func:`json5.loads` or :func:`json.loads`).
        **kwargs:
            Keyword arguments forwarded as-is to the underlying implementation.
    Returns:
        The Python object resulting from parsing the input string.
    Raises:
        JSONDecodeError:
            If the input cannot be parsed as valid JSON (or JSON5 when using
            the :mod:`json5` backend). When using std :mod:`json`, a hint about
            installing :mod:`json5` may be logged before re-raising.
    """
    try:
        return _impl.loads(s, *args, **kwargs)
    except JSONDecodeError as exc:  # type: ignore[misc]
        _maybe_warn_json5_hint(exc)
        raise


def load(fp, *args: Any, **kwargs: Any) -> Any:
    """
    Parse a JSON or JSON5 document from a file-like object.
    This function is intended as a drop-in replacement for :func:`json.load`.
    Behavior:
        * If :mod:`json5` is available, this calls :func:`json5.load` and thus
          supports JSON5 extensions (comments, trailing commas, etc.).
        * If :mod:`json5` is not available, this calls :func:`json.load`.
          If parsing fails with :class:`JSONDecodeError`, a one-time warning
          is logged suggesting to install :mod:`json5`, and the original
          exception is re-raised.
    Args:
        fp:
            A text or binary file-like object supporting ``.read()`` from which
            the JSON/JSON5 document will be read.
        *args:
            Positional arguments forwarded as-is to the underlying implementation
            (:func:`json5.load` or :func:`json.load`).
        **kwargs:
            Keyword arguments forwarded as-is to the underlying implementation.
    Returns:
        The Python object resulting from parsing the contents of ``fp``.
    Raises:
        JSONDecodeError:
            If the input cannot be parsed as valid JSON (or JSON5 when using
            the :mod:`json5` backend). When using std :mod:`json`, a hint about
            installing :mod:`json5` may be logged before re-raising.
    """
    try:
        return _impl.load(fp, *args, **kwargs)
    except JSONDecodeError as exc:  # type: ignore[misc]
        _maybe_warn_json5_hint(exc)
        raise


def dumps(obj: Any, *args: Any, **kwargs: Any) -> Any:
    """
    Serialize a Python object to a JSON/JSON5-formatted string.
    This function is intended as a drop-in replacement for :func:`json.dumps`.
    Behavior:
        * If :mod:`json5` is available, this calls :func:`json5.dumps` and
          may produce JSON5-compatible output.
        * If :mod:`json5` is not available, this calls :func:`json.dumps` and
          produces standard JSON output.
    Args:
        obj:
            The Python object to serialize.
        *args:
            Positional arguments forwarded as-is to the underlying implementation
            (:func:`json5.dumps` or :func:`json.dumps`).
        **kwargs:
            Keyword arguments forwarded as-is to the underlying implementation.
            Typical options include ``indent``, ``sort_keys``, etc.
    Returns:
        A string containing the serialized JSON (or JSON5-style) representation.
    """
    return _impl.dumps(obj, *args, **kwargs)


def dump(obj: Any, fp, *args: Any, **kwargs: Any):
    """
    Serialize a Python object to JSON/JSON5 and write it to a file-like object.
    This function is intended as a drop-in replacement for :func:`json.dump`.
    Behavior:
        * If :mod:`json5` is available, this calls :func:`json5.dump`.
        * If :mod:`json5` is not available, this calls :func:`json.dump`.
    Args:
        obj:
            The Python object to serialize.
        fp:
            A text or binary file-like object with a ``.write()`` method where
            the serialized JSON (or JSON5-style) data will be written.
        *args:
            Positional arguments forwarded as-is to the underlying implementation
            (:func:`json5.dump` or :func:`json.dump`).
        **kwargs:
            Keyword arguments forwarded as-is to the underlying implementation.
            Typical options include ``indent``, ``sort_keys``, etc.
    Returns:
        None. The result is written directly to ``fp``.
    """
    _impl.dump(obj, fp, *args, **kwargs)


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
