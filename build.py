#!/usr/bin/env python3

# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import sys


from common.utils.log import log_error, log_info, log_time_info, reported_errors, reported_warnings, log_exception
from helpers.build_helper import build
from common.types.exceptions import BuildIssue, EnvironmentRuntimeError
from common.types.enums import BuildIssueCode


if __name__ == "__main__":

    result_code = BuildIssueCode.NONE
    try:
        log_info("SARGE Build Start")
        with log_time_info("Total build"):
            build()

    except EnvironmentRuntimeError as e:
        log_error(f"ENV Exception reason: {e}")
        result_code = e.code

    except BuildIssue as e:
        log_error(f"Fatal error occurred with code {e.code}\nError description: {e}")
        result_code = e.code

    except Exception as e:
        log_exception(e)
        result_code = BuildIssueCode.EXTERNAL

    message = ""
    if reported_errors() == 0:
        message = "Build completed!\nSARGE has successfully completed your request.\n"
    else:
        message = f"During SARGE build reported {reported_errors()} error(s).\nPlease fix them ALL. Good luck!\n"

    if reported_warnings() > 0:
        message += f"Please take a look at {reported_warnings()} reported warning(s).\n"
    elif reported_errors() == 0:
        message += "Have a nice day!\n"

    log_info(message)
    if result_code == BuildIssueCode.NONE and reported_errors() > 0:
        result_code = BuildIssueCode.BUILD_ERRORS

    sys.exit(int(result_code))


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
