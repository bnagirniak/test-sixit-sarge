# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import datetime
import os
import sys
import time
import traceback
from typing import TextIO
import re

from common.types.enums import LogLevel
from common.vars import EARTH_SARGE_FILE, UPLOAD_ARTIFACT_FOLDER, ROOT_DIR


class _Logger:
    """Internal Logger class for handling logging operations."""

    def __init__(self, output: TextIO = sys.stdout, level: LogLevel = LogLevel.INFO):
        """
        Initialize the Logger instance.

        Args:
            output (TextIO): The output stream to log messages to. Defaults to sys.stdout.
            level (LogLevel): The logging level threshold. Defaults to LogLevel.INFO.
        """
        self.errors = 0
        self.warnings = 0
        self.output = output
        self.level = level
        self._earth_to_sarge_txt = "EARTH-TO-SARGE:"
        self.earth_to_sarge_re = re.compile(rf"^{self._earth_to_sarge_txt}.*$", re.MULTILINE)
        self._try_clean_earth_to_sarge_file()

    def should_log(self, level: LogLevel) -> bool:
        """
        Check if the message should be logged based on the current log level.

        Args:
            level (LogLevel): The log level of the message.

        Returns:
            bool: True if the message should be logged, False otherwise.
        """
        return list(LogLevel).index(level) <= list(LogLevel).index(self.level)

    def log(self, level: LogLevel, message: str, print_time: bool, component_name: str):
        """
        Log the message if the log level is appropriate.

        Args:
            level (LogLevel): The log level of the message.
            message (str): The message to log.
            print_time (bool): Whether to print the timestamp with the message.
            component_name (str): Possible component name (used to highlight source of log)
        """
        if level == LogLevel.ERROR:
            self.errors += 1
            self._write_error_earth_to_sarge_msg(message)
        elif level == LogLevel.WARNING:
            self.warnings += 1

        if not self.should_log(level):
            return
        self.check_earth_to_sarge_msg(message)
        parts = []
        if print_time:
            parts.append(f"[{datetime.datetime.now().isoformat(timespec='seconds')}]")
        if level:
            parts.append(f"[{level.value.upper()}]")
        if component_name:
            parts.append(f"[{component_name}]")

        # Some aligment of multiline messages
        prefix = " ".join(parts)
        message_lines = message.split("\n")
        formatted_message = "\n".join(
            [message_lines[0]] + [f"{' ' * len(prefix)} {line}" for line in message_lines[1:]]
        )

        print(f"{prefix} {formatted_message}", file=self.output)
        self.output.flush()

    def check_earth_to_sarge_msg(self, line: str):
        # search messages ex. EARTH-TO-SARGE:INFO:This is a test message.
        res = self.earth_to_sarge_re.match(line)
        if not res:
            return
        # check if  line have many earth-to-sarge msg
        splited_msg = line.split(self._earth_to_sarge_txt)
        for each in splited_msg:
            if len(each) != 0:
                write_line = f"{self._earth_to_sarge_txt}{each}"
                self._write_earth_to_sarge_msg(write_line if write_line.endswith("\n") else f"{write_line}\n")

    def _try_clean_earth_to_sarge_file(self):
        """Remove previous sarge log file if exist."""
        path_to_upload = self._try_get_upload_artifact_folder()
        if not path_to_upload:
            return
        earth_to_sarge_file = path_to_upload / EARTH_SARGE_FILE
        if earth_to_sarge_file.exists():
            earth_to_sarge_file.unlink()

    def _try_get_upload_artifact_folder(self):
        if ROOT_DIR.parent.as_posix() == "/":
            # its root / skip it
            return None
        if (ROOT_DIR.parent / UPLOAD_ARTIFACT_FOLDER).exists():
            return ROOT_DIR.parent / UPLOAD_ARTIFACT_FOLDER
        return None

    def _write_earth_to_sarge_msg(self, msg: str):
        """Write msg to file"""
        path_to_upload = self._try_get_upload_artifact_folder()
        if not path_to_upload:
            return
        earth_to_sarge_file = path_to_upload / EARTH_SARGE_FILE
        with open(earth_to_sarge_file, mode="a+") as f:
            f.write(msg)

    def _write_error_earth_to_sarge_msg(self, line: str):
        """Write error msg to file"""
        formatted_message = "EARTH-TO-SARGE:ERROR:" + line.replace("\n", "") + "\n"
        self._write_earth_to_sarge_msg(formatted_message)


class _DummyLogger(_Logger):
    """Logger that performs no operations."""

    def log(self, level: LogLevel, message: str, print_time: bool, component_name: str):
        """
        Override the log method to perform no operations.
        """
        print(f"[N/A Logger]: {message}")


# Initialize logger with a dummy logger instance
_logger: _Logger = _DummyLogger()


def accepts_log_level(log_level):
    """
    Checks if specifiec log level can be applied
    """
    return _logger.should_log(log_level) if isinstance(_logger, _Logger) else False


def reported_warnings():
    """
    Gets count of reported warnings in log
    """
    return _logger.warnings if isinstance(_logger, _Logger) else 0


def reported_errors():
    """
    Gets count of reported errors in log
    """
    return _logger.errors if isinstance(_logger, _Logger) else 0


def init_logger(level: LogLevel = LogLevel.INFO, output: TextIO = sys.stdout):
    """
    Initialize the global logger instance.

    Args:
        output (TextIO): The output stream to log messages to. Defaults to sys.stdout.
        level (LogLevel): The logging level threshold. Defaults to LogLevel.INFO.
        component_name (str): Possible component name (used to highlight source of log)
    """
    global _logger
    _logger = _Logger(output, level)


def log_info(message: str, print_time: bool = False, component_name: str = ""):
    """
    Log an info-level message.

    Args:
        message (str): The message to log.
        print_time (bool): Whether to print the timestamp with the message. Defaults to False.
        component_name (str): Possible component name (used to highlight source of log)
    """
    _logger.log(LogLevel.INFO, message, print_time, component_name)


def log_warning(message: str, print_time: bool = False, component_name: str = ""):
    """
    Log a warning-level message.

    Args:
        message (str): The message to log.
        print_time (bool): Whether to print the timestamp with the message. Defaults to False.
        component_name (str): Possible component name (used to highlight source of log)
    """
    _logger.log(LogLevel.WARNING, message, print_time, component_name)


def log_error(message: str, print_time: bool = False, component_name: str = ""):
    """
    Log an error-level message.

    Args:
        message (str): The message to log.
        print_time (bool): Whether to print the timestamp with the message. Defaults to False.
        component_name (str): Possible component name (used to highlight source of log)
    """
    _logger.log(LogLevel.ERROR, message, print_time, component_name)


def log_fatal(build_issue_cls: type, message: str, print_time: bool = False, component_name: str = ""):
    """
    Log a fatal-level message with stack lines and raising exception.

    Args:
        build_issue_cls (BuildIssue): Exception type.
        message (str): The message to log.
        print_time (bool): Whether to print the timestamp with the message. Defaults to False.
        component_name (str): Possible component name (used to highlight source of log)
    """
    _logger.log(LogLevel.FATAL, message, print_time, component_name)
    stack_lines = traceback.format_stack()
    _logger.log(LogLevel.FATAL, "Traceback:\n" + "".join(stack_lines[:-1]), False, "")

    raise build_issue_cls(message)


def log_debug(message: str, print_time: bool = False, component_name: str = ""):
    """
    Log a debug-level message.

    Args:
        message (str): The message to log.
        print_time (bool): Whether to print the timestamp with the message. Defaults to False.
        component_name (str): Possible component name (used to highlight source of log)
    """
    _logger.log(LogLevel.DEBUG, message, print_time, component_name)


def log_trace(message: str, print_time: bool = False, component_name: str = ""):
    """
    Log a trace-level message.

    Args:
        message (str): The message to log.
        print_time (bool): Whether to print the timestamp with the message. Defaults to False.
        component_name (str): Possible component name (used to highlight source of log)
    """
    _logger.log(LogLevel.TRACE, message, print_time, component_name)


def log_exception(e: Exception):
    """
    Log exception info
    """
    log_error(
        "Caught exception type:\n"
        f"{type(e).__name__}\n"
        f"Exception reason: {e}\n"
        f"filename: {getattr(e, 'filename', None)}\n"
        f"errno: {getattr(e, 'errno', None)}; "
        f"winerror: {getattr(e, 'winerror', None)}\n"
        f"cwd: {os.getcwd()}\n"
        f"PATH: {os.environ.get('PATH')}\n"
        f"traceback:\n{traceback.format_exc()}"
    )


def check_earth_to_sarge_msg(line: str):
    """
    Check line for earth to sarge messages

    Args:
        line (str): The line to check.
    """
    _logger.check_earth_to_sarge_msg(line)


# Allow many nested instances of _LogTimeInfo
_log_indent: int = 0


class _LogTimeInfo:
    def __init__(self, component_name: str, level: LogLevel):
        self.start_time = time.time()
        self.component_name = component_name
        self.level = level

    def __enter__(self):
        global _log_indent
        _log_indent += 1
        message = f"{ ''.join(['>--']*_log_indent) }< Begin"
        _logger.log(self.level, message, True, self.component_name)

    def __exit__(self, *args):
        end = time.time()
        elapsed = int(end) - int(self.start_time)
        global _log_indent
        message1 = f"{ ''.join(['>--']*_log_indent) }>>> End, took {elapsed // 60}:{(elapsed % 60):02}"
        _logger.log(self.level, message1, True, self.component_name)
        message2 = f"EARTH-TO-SARGE:INFO:[{self.component_name}] {''.join(['']*_log_indent) }{elapsed // 60}:{(elapsed % 60):02}\n"
        _logger.log(self.level, message2, True, self.component_name)
        _log_indent -= 1


class _LogNone:
    def __init__(self):
        pass

    def __enter__(self):
        pass

    def __exit__(self, *args):
        pass


def log_time_info(component_name: str, enabled: bool = True, level: LogLevel = LogLevel.INFO):
    return _LogTimeInfo(component_name, level) if enabled else _LogNone()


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
