# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import shutil
import tempfile
from pathlib import Path


def delete_dir(path: Path) -> None:
    """
    Deletes the directory at the given path.

    Args:
        path (Path): The path to the directory to be deleted.
    Raises:
        OSError: If the directory cannot be deleted.
    """
    if path.exists() and path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def create_dir(path: Path) -> None:
    """
    Creates a directory at the given path. If the directory already exists, it is deleted first.

    Args:
        path (Path): The path to the directory to be created.
    Raises:
        OSError: If the directory cannot be created or existed directory cannot be deleted at start.
    """
    if path.exists():
        delete_dir(path)
    path.mkdir(parents=True, exist_ok=True)


class TemporaryDirectory:
    """
    Context manager for creating and automatically deleting a temporary directory.

    This class provides a convenient way to create a temporary directory for use within a
    specific block of code and ensures that the directory is deleted once the block is exited,
    regardless of whether an exception was raised within the block.

    Example usage:
        with TemporaryDirectory() as temp_dir:
            # Use the temporary directory
            pass
        # Temporary directory is automatically deleted here

    Attributes:
        path (Path): The path to the temporary directory.
    """

    def __init__(self) -> None:
        """
        Initializes the TemporaryDirectory with a random temporary dir name.
        """
        self._path: Path = Path(tempfile.mkdtemp())

    @property
    def path(self):
        return self.path

    def __enter__(self) -> Path:
        """
        Enters the runtime context related to this object.
        Creates the temporary directory.

        Returns:
            Path: The path to the created temporary directory.
        """
        create_dir(self._path)
        return self._path

    def __exit__(self, _, __, ___) -> None:
        """
        Exits the runtime context related to this object.
        Deletes the temporary directory.
        """
        delete_dir(self._path)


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
