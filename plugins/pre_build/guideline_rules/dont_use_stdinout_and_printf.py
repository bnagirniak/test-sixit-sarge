# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

from common.interfaces.guideline.guideline_rule_interface import GuidelineRulePluginInterface
from common.types.plugin_description_info import PluginDescriptionInfo


class DontUseStdInOutAndPrintf(GuidelineRulePluginInterface):
    """ Check for printf, cin, cout, stdout, stdin usage """

    def __init__(self):
        super().__init__(custom_patterns=[r'(\b(cin)\s*(>>))|(\b(cout)\s*(<<))|(\b(printf)\s*(\())|(\bstdcout\b)|(\bstdcin\b)|(^#(\s*)(include)\s*[<|\"](ios)[>|\"])|(^#(\s*)(include)\s*[<|\"](streambuf)[>|\"])|(^#(\s*)(include)\s*[<|\"]([i|o|f|s]|(span)|(str)|(sync)|(io))(stream)[>|\"])'],
                         message="'printf', 'cin', 'cout', 'stdout', 'stdin', and the following standard #includes: ios, streambuf, strstream, istream, ostream, fstream, sstream, spanstream, syncstream, iostream are prohibited")

    @staticmethod
    def name():
        return "DontUseStdInOutAndPrintf"

    @staticmethod
    def descriptor() -> PluginDescriptionInfo:
        """
        Provides information about plugin capabilities.
        """
        return PluginDescriptionInfo("Rule to check for printf, cin, cout, stdout, stdin usage", DontUseStdInOutAndPrintf)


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
