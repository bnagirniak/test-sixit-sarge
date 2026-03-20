# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import subprocess
import time
import math
from common.utils.log import log_error, log_info


class TaskQueue:
    def __init__(self):
        self.queue: list = []

    def push(self, name, cmd):
        self.queue.append((name, cmd))
        log_info(f"TaskQueue, queued [{name}]:{cmd}")

    def run(self, timeout):
        log_info(f"TaskQueue, run: {timeout} sec")
        task_timeout = timeout
        return_codes = []
        while len(self.queue) > 0:
            name, cmd = self.queue.pop(0)
            ts_start = time.perf_counter()
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, universal_newlines=True
            )
            log_info(f"[{name}] started, pid={proc.pid}, timeout={task_timeout:.2f}")
            try:
                for line in proc.stdout:
                    print(">>>   ", line.strip())
                    if timeout > 0 and (time.perf_counter() - ts_start > task_timeout):
                        rounded_tm = round(math.floor(task_timeout / 0.2) * 0.2, 10)
                        raise subprocess.TimeoutExpired(cmd, rounded_tm)
                proc.wait()
            except subprocess.TimeoutExpired as e:
                log_error(f"[{name}] ERROR: {e}")
                log_error(f"TaskQueue, timed out after {timeout:.2f} sec")
                break
            except Exception as e:
                log_error(f"[{name}] ERROR: {e}")
                break
            finally:
                proc.terminate()
                proc.wait()
                return_codes.append(proc.returncode)
                log_info(f"[{name}] terminated, pid={proc.pid}, return_code={proc.returncode}")

        ts_end = time.perf_counter()
        task_work_time = ts_end - ts_start
        log_info(f"EARTH-TO-SARGE:INFO:[{name}] finished in {task_work_time:.2f} sec")
        task_timeout = task_timeout - task_work_time

        log_info("TaskQueue finished")
        return return_codes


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
