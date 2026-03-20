# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.types.plugin_description_info import PluginDescriptionInfo


class DontUseNewDeleteMallocFree(GuidelineRulePluginInterface):
    """
    Check for new delete malloc free keywords

    Check list:
        Match:
            int* p = new int;
            int* arr = new int[10];
            delete p;
            delete[] arr;
            void* m = malloc(sizeof(int));
            free(m);
            SomeType* obj = new (buffer) SomeType;
            auto x = ::new int;
            ::delete obj;
            malloc (
               free   (
            malloc   (256);
            void operator delete(void*, size_t);
            void operator new(size_t);
            delete   obj;
            if (condition) new int;
        Not match:
            pos_free(ff);
            int newValue = 42;
            void new_function();
            my_allocator.malloc();
            int renewed = 1;
            my_allocator.free();
            some_ptr->deleteLater();
            ptr = custom_malloc(size);
            "free memory"
            void foo() = delete;
    """

    def __init__(self):
        super().__init__(keywords=["new"], functions=[
            "malloc", "free"], custom_patterns=[r"(?<![\w=\.])\bdelete\b(?!\s*;)"], message="'new|delete|malloc|free' are forbidden")

    @staticmethod
    def name():
        return "DontUseNewDeleteMallocFree"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Rule to check for new, delete, malloc and free calls", DontUseNewDeleteMallocFree)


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
