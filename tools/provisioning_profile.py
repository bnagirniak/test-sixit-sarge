# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import base64
import plistlib
import subprocess
import sys
from typing import List


def run_get(cmd: List[str], input_cert):

    print(" ".join(cmd))
    completed_process = subprocess.run(
        cmd, check=True, input=input_cert, capture_output=True)

    output = completed_process.stdout

    return output


def decode_certificate(cert: bytes):

    cmd = ["openssl", "x509", "-inform", "der", "-text"]
    output = run_get(cmd, cert)
    output = output.decode("utf-8")

    i = 0
    for each in output.splitlines():
        print(each)
        i += 1
        if i > 10:
            break

    print()
    print()


def open_provisioning_profile(profile: str):

    cmd = ["security", "cms", "-D", "-i", profile]
    output = run_get(cmd, None)
    print(output.decode("utf-8"))

    pl = plistlib.loads(output)
    items = pl["DeveloperCertificates"]
    for each in items:
        decode_certificate(each)


if __name__ == '__main__':

    if len(sys.argv) >= 2:
        open_provisioning_profile(sys.argv[1])
    else:
        print("Usage: python3 provisioning_profile.py <provisioning_profile>")
        print()
        print("ls -l /Users/dev/Library/MobileDevice/Provisioning Profiles/")
        print()
        subprocess.run(
            ["ls", "-l", "/Users/dev/Library/MobileDevice/Provisioning Profiles/"])
        print()
        print("ls -l /Users/dev/Library/Developer/Xcode/UserData/Provisioning Profiles/")
        print()
        subprocess.run(
            ["ls", "-l", "/Users/dev/Library/Developer/Xcode/UserData/Provisioning Profiles/"])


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
