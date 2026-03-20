# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from abc import ABC, abstractmethod

from common.types.exceptions import JsonConfigValueIssue


class InitializationSingleton(ABC):
    """
    Abstract base class which provides singleton design to create initialized global instance

    This class ensures that only a single instance of the class exists (Singleton pattern).
    Derived classes must implement the `initialize` method to provide custom initialization logic.
    """

    _instance = None
    # Flag to check if __init__ has been called
    _initialized = False

    def __init__(self) -> None:
        """
        Initialize the AccessorBase instance.

        This method calls the `initialize` method of the derived class to perform custom initialization.
        If the instance has already been initialized, it does nothing.
        """
        if not self._initialized:
            self._initialized = True
            try:
                self._initialize()
            except Exception as e:
                raise JsonConfigValueIssue(
                    f"Initialization of '{self.__class__.__name__}' failed, due: \n{e}")

    @abstractmethod
    def _initialize(self):
        """
        Abstract method to be implemented by derived classes for custom initialization.

        This method should populate the `_info` dictionary with the necessary data.
        """
        pass

    def __new__(cls, *args, **kwargs):
        """
        Create or return the singleton instance of AccessorBase.

        Args:
            cls (Type[T]): The class being instantiated.
            *args: Variable length argument list.
            **kwargs: Arbitrary keyword arguments.

        Returns:
            T: The singleton instance of AccessorBase.
        """
        if not cls._instance:
            cls._instance = super(InitializationSingleton,
                                  cls).__new__(cls, *args, **kwargs)
        return cls._instance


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
