# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco
# TBD: REMOVE this functionality
import datetime
import time
from typing import Callable, List, Optional

from common.utils.log import log_warning, log_info
from common.types.exceptions import RetryHelperException

POTENTIAL_NETWORK_FAILURE = 1
POTENTIAL_LOCAL_STATE_FAILURE = 2
POTENTIAL_SPORADIC_FAILURE = 4


class RetryHelper:
    """
    Provides configurable retry handler mechanism which can according to provided configuration
    provide info about timeout delay between retry steps and execute some recovery or clean callbacks
    """

    def __init__(self, flags: int, state_reverter: Optional[Callable[[], None]], cleanup_callable: Optional[Callable[[], None]]):
        self._cmd_array = self._get_sleep_array(flags)
        self._index = 0
        self._state_reverter = state_reverter
        self._cleanup_callable = cleanup_callable

    def _get_sleep_array(self, flags: int) -> List[int]:
        """
        Gets sleep time interval array for particular set of predefined flags

        Args:
            flags (int): Flag integer mask with set bits which corresponds to appropriate supported error
        """
        if flags == 0:
            return []
        elif flags == POTENTIAL_NETWORK_FAILURE:
            return [2, 10, -15, -30, -60, -60, -60, -60, -60, -60, -60, -60, -60, -60, -60]
        elif flags == POTENTIAL_LOCAL_STATE_FAILURE:
            return [1]
        elif flags == POTENTIAL_NETWORK_FAILURE | POTENTIAL_LOCAL_STATE_FAILURE:
            return [2, 5, -15, -30, -60, -60, -60, -60, -60, -60, 1, 2, 3, -15, -30, -60, -60, -60, -60]
        elif flags == POTENTIAL_SPORADIC_FAILURE:
            return [0, 0]
        elif flags == POTENTIAL_SPORADIC_FAILURE | POTENTIAL_NETWORK_FAILURE:
            return self._get_sleep_array(POTENTIAL_NETWORK_FAILURE)
        elif flags == POTENTIAL_SPORADIC_FAILURE | POTENTIAL_NETWORK_FAILURE | POTENTIAL_LOCAL_STATE_FAILURE:
            return self._get_sleep_array(POTENTIAL_NETWORK_FAILURE | POTENTIAL_LOCAL_STATE_FAILURE)
        elif flags == POTENTIAL_SPORADIC_FAILURE | POTENTIAL_LOCAL_STATE_FAILURE:
            return [0, 1, 0]
        log_warning(
            f"Unexpected flags passed ({flags}) into get_sleep_array", component_name=self.__class__.__name__)
        return []

    def get_next_command(self) -> int:
        if len(self._cmd_array) == 0:
            raise RetryHelperException(
                f"{self.__class__.__name__}: No retry instructions provided - won't retry")

        if self._index >= len(self._cmd_array):
            raise RetryHelperException(
                f"{self.__class__.__name__}: Retry sequence finished - won't retry any more")

        cmd = self._cmd_array[self._index]
        self._index += 1

        if cmd == 0:
            if self._cleanup_callable:
                log_info(f"Cleanup function provided, will cleanup before retry",
                         component_name=self.__class__.__name__)
                self._cleanup_callable()
            return 0

        elif cmd == 1:
            if self._state_reverter:
                log_info(f"Will revert state and retry",
                         component_name=self.__class__.__name__)
                self._state_reverter()
                return 0
            else:
                log_info(f"Revert state function not supplied",
                         component_name=self.__class__.__name__)

            if self._index >= len(self._cmd_array):
                raise RetryHelperException(
                    f"{self.__class__.__name__}: Failed to revert state - won't retry any more")
            else:
                return 0

        elif cmd == 2:
            # timed retry sequence
            self._total_time = self._cmd_array[self._index]
            self._index += 1
            self._start_time = datetime.datetime.now()
            self._timeout_time = self._start_time + \
                datetime.timedelta(seconds=self._total_time * 60)
            return self.get_next_command()

        elif cmd < 0:
            # first check the timeout
            sleep = -cmd
            next = datetime.timedelta(seconds=sleep)
            if datetime.datetime.now() + next >= self._timeout_time:
                # move forward to check if we have other command
                while (self._index < len(self._cmd_array) and self._cmd_array[self._index] < 0):
                    self._index += 1
                if self._index >= len(self._cmd_array):
                    # no more retry options
                    raise RetryHelperException(
                        f"{self.__class__.__name__}: Already used {self._total_time} minutes retrying - won't retry any more")
                else:
                    log_info(
                        f"Already used {self._total_time} minutes retrying", component_name=self.__class__.__name__)
                    return self.get_next_command()
            else:
                log_info(f"Will retry in {sleep} seconds",
                         component_name=self.__class__.__name__)
                time.sleep(sleep)
                if self._cleanup_callable:
                    log_info(f"Cleanup function provided, will cleanup before retry",
                             component_name=self.__class__.__name__)
                    self._cleanup_callable()
                return 0
        else:
            raise RetryHelperException(
                f"{self.__class__.__name__}: Unknown command {cmd} in retry sequence")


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
