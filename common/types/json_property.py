# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from dataclasses import dataclass
from typing import Generic, TypeVar, Optional

from common.types.exceptions import JsonConfigValueIssue

# Generic 'native' property type
PropertyType = TypeVar('PropertyType')


@dataclass
class JsonProperty(Generic[PropertyType]):
    """
    A class representing a property with a value that can optionally be overridden or final.

    Attributes:
        value (PropertyType): The value of the property, its optional only to allow default value. Dont use directly only via setter/getter
        is_mandatory (bool): Whether the property must be initialized or not, if True and property is not initialized we will raise exception during config validation
        is_final (bool): Wherever is set True signals that default value during reusing cfg cannot be overridden.
    """
    # TBD made _internal
    value: Optional[PropertyType] = None
    is_mandatory: bool = False
    is_final: bool = False

    def get(self):
        """
        Value getter (unsafe)
        Raise an exception if value is missing
        """
        if self.value is None:
            raise JsonConfigValueIssue(
                f"Attempt to access non initialized JsonProperty value")
        return self.value

    def has_value(self):
        """
        Checks if value is assigned or no
        """
        return self.value is not None

    def remove_value(self, val):
        """
        Performs removal of some value from current one
        """
        if self.has_value():
            if isinstance(self.value, list):
                self.value.remove(val)
            if isinstance(self.value, dict):
                for key in list(val.keys()):
                    self.value.pop(key)
            elif isinstance(self.value, str):
                self.value = self.value.replace(val, '')

    def append_value(self, val):
        """
        Performs append some value to existing one
        """
        if self.has_value():
            if isinstance(self.value, list):
                self.value.append(val)
            if isinstance(self.value, dict):
                self.value.update(val)
            elif isinstance(self.value, str):
                self.value = f'{self.value} {val}'
        else:
            self.value = val

    def update_value(self, new_value: PropertyType):
        """
        Set custom value
        """
        if self.is_final:
            raise JsonConfigValueIssue(
                "Cannot modify a final value (type: {self.__class__.__name__}; value: {self.value}; new value: {new_value})")
        self.value = new_value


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
