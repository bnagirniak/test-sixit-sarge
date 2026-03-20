# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco
import copy
from dataclasses import dataclass, field
from typing import Any, Dict, Type

import common.utils.smart_json as json
from common.types.json_property import JsonProperty
from common.types.exceptions import JsonConfigValueIssue
from common.interfaces.config_type_interface import ConfigTypeInterface
from common.utils.log import log_error


@dataclass
class Signature(ConfigTypeInterface):
    """
    Contain signarue info (only)
    """

    signed_by: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
    signature: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

    def _validate_message(self, json_message_string: str) -> bool:
        """
        Validate signature for configuration block
        """
        from common.utils.crypto import is_valid_signature, load_public_key_for_user

        if public_key := load_public_key_for_user(self.signed_by.get()):
            return is_valid_signature(public_key, json_message_string, self.signature.get())
        else:
            return False

    def _validate_signature(self, json_message_string: str):
        """
        Validates signature for the signed configuration
        """
        if not self.signed_by.has_value():
            log_error(
                f"Configuration {json_message_string} cannot be validated since"
                " Signature doesnt have signed_by info, skip validation"
            )
            if not json._USING_JSON5:
                log_error("Please install json5 module: 'sudo pip3 install json5'")
            return False
        if not self.signature.has_value():
            log_error(
                f"Configuration {json_message_string} cannot be validated since"
                " Signature doesn have signature info, skip validation"
            )
            if not json._USING_JSON5:
                log_error("Please install json5 module: 'sudo pip3 install json5'")
            return False

        if not self._validate_message(json_message_string):
            log_error(
                f"Signature validation fails for data: {json_message_string}\n"
                f"User {self.signed_by.get()}; Signature: {self.signature.get()}"
            )
            if not json._USING_JSON5:
                log_error("Please install json5 module: 'sudo pip3 install json5'")
            return False
        return True

    def from_dict(self, config_dict: Dict[str, Any]):
        self.validate_cfg_elements(config_dict, [("signed-by", str), ("signature", str)])
        self.signed_by.value = config_dict.get("signed-by")
        if "signature" in config_dict:
            self.signature.value = config_dict.get("signature")
        return self


def SignatureConfig(cls: Type):
    """
    Decorator that adds signing logic to the decorated config class.
    The difference with Signature is:
    Signature only for cases when we dont want to use extra signature configuration info
    SignatureConfig when we want to use signature + some extra config info to be verified
    """

    @dataclass
    class Wrapper(Signature):
        signed_config: JsonProperty[cls] = field(default_factory=lambda: JsonProperty[cls]())
        signed_config_str: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        signed_by: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())
        signature: JsonProperty[str] = field(default_factory=lambda: JsonProperty[str]())

        def validate_signature(self):
            """
            Validates signature for the signed configuration
            """
            return self._validate_signature(self.signed_config_str.get())

        def has_signature_info(self):
            """
            Checks if configuration has proper signature info
            """
            return self.signed_by.has_value() and self.signature.has_value()

        def from_dict(self, config_dict: Dict[str, Any]):
            self.validate_cfg_elements(config_dict, [("signed-config", dict), ("signed-by", str), ("signature", str)])
            if "signed-config" not in config_dict:
                raise JsonConfigValueIssue(f"Missing 'signed-config' json parameter in {config_dict}")
            self.signed_config.value = cls().from_dict(config_dict.get("signed-config"))
            self.signed_config_str.value = json.dumps(
                config_dict.get("signed-config"), separators=(",", ":"), sort_keys=True
            ).encode("utf-8")
            signature = copy.deepcopy(Signature.from_dict(self, config_dict))
            if signature.has_signature_info():
                signature.validate_signature()
            else:
                log_error(f"Missing full signature info in {config_dict}")
            return signature

        def __getattr__(self, name: str):
            """
            Implements accessor for self.*, since we have wrapper we should properly map 'name'
            NOTE: we can raise ONLY AttributeError! (to keep support of deepcopy)
            """
            if name == "signature":
                return object.__getattribute__(self, "signature")
            elif name == "signed_by":
                return object.__getattribute__(self, "signed_by")
            elif name == "signed_config":
                return object.__getattribute__(self, "signed_config")
            else:
                try:
                    # Check if attribute exists directly on self without triggering __getattr__ again
                    return object.__getattribute__(self, name)
                except AttributeError:
                    pass
                # Delegate to signed_config.value if it has the attribute
                signed_config = object.__getattribute__(self, "signed_config")
                if signed_config.has_value() and hasattr(signed_config.value, name):
                    return getattr(signed_config.value, name)
                # Do NOT raise a custom exception here
                raise AttributeError(f"{self.__class__.__name__} object has no attribute '{name}'")

    return Wrapper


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
