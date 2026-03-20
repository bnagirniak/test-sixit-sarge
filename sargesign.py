# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import argparse
from pathlib import Path
from typing import Any, OrderedDict

import common.utils.smart_json as json
from common.types.enums import LogLevel
from common.utils.log import init_logger, log_error, log_info
from common.utils.system import get_sarge_project_file
from common.utils.crypto import (
    generate_ecdsa_keys,
    is_valid_signature,
    load_private_key,
    load_public_key_for_user,
    sign_message,
)


def _canonical_signature_payload(cfg: Any) -> str:
    """
    Canonical payload for signing/verifying.
    For plugin-config we must exclude signing metadata.
    """
    import json as json_old

    if not isinstance(cfg, dict):
        # Should never happen, but keep deterministic behavior
        return json_old.dumps(cfg, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload = {k: v for k, v in cfg.items() if k not in ("signed-by", "signature")}
    return json_old.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def create_cmd_arguments():
    """
    Creates command line arguments for guideline checker script
    """
    # Parse command-line arguments
    description = (
        "SIXIT SARGE signing tool.\n"
        "\n"
        "Why this tool exists\n"
        "  Some parts of sarge.json are expected to be controlled by project leads (compiler flags, warning flags,\n"
        "  defines, etc.). To prevent unauthorized or accidental changes, such blocks can be signed.\n"
        "  CI / validators can then verify signatures and fail early if signed settings were modified.\n"
        "\n"
        "What is signed / verified\n"
        "  1) Legacy 'signed-config' blocks (guideline checker exceptions).\n"
        "  2) Target 'plugin-config' blocks when 'signed-by' is present.\n"
        "     - The signature payload is the entire plugin-config dict EXCLUDING 'signed-by' and 'signature'.\n"
        "     - Any change to flags/defines/options (or adding new fields) invalidates the signature.\n"
        "\n"
        "How it works\n"
        "  - We serialize a canonical JSON payload (stable ordering, no whitespace differences).\n"
        "  - The signer produces an ECDSA signature with their private key.\n"
        "  - Verification loads the public key for 'signed-by' and validates the signature.\n"
        "\n"
        "Copyright (C) 2026 Six Impossible Things Before Breakfast Limited. All rights reserved.\n"
    )
    epilog = (
        "Typical flow\n"
        "  1) Create a keypair for a user (once): generates <user>.public.pem and <user>.private.pem.\n"
        "     - The public key must be available to the verification environment (repo/CI).\n"
        "     - The private key must be kept secret (local machine / password-protected).\n"
        "     - Each AUTHORIZED person who can sign sarge.json should store public key in sarge/public_keys folder\n"
        "  2) Update sarge.json to introduce signed ownership:\n"
        "     - For plugin-config: add 'signed-by': \"<user>\" into plugin-config of the target.\n"
        "     - For guideline exceptions: use existing 'signed-config' blocks.\n"
        "  3) Run --signoff-project as the same user to generate or refresh signatures.\n"
        "     - Only blocks where signed-by == --username will be updated.\n"
        "  4) Commit the updated sarge.json.\n"
        "  5) Run --verify-signature in CI (or locally) to validate.\n"
        "\n"
        "Examples\n"
        "  1) Generate keys (one-time):\n"
        "     python3 sargesign.py \\\n"
        "       --generate-keys /home/xx/keys/ \\\n"
        "       --username xx \\\n"
        "       --password 12345\n"
        "\n"
        "  2) Sign/update signatures in a project:\n"
        "     # Signs legacy 'signed-config' blocks missing signature, and updates plugin-config signatures\n"
        "     # for targets where plugin-config.signed-by == xx.\n"
        "     python3 sargesign.py \\\n"
        "       --signoff-project ./sixit/core \\\n"
        "       --username xx \\\n"
        "       --private-key-path /home/xx/keys/xx.private.pem \\\n"
        "       --password 12345\n"
        "\n"
        "  3) Verify signatures (CI/local):\n"
        "     # Verifies signatures for 'signed-config' and signed plugin-config blocks.\n"
        "     python3 sargesign.py --verify-signature ./sixit/core\n"
    )
    parser = argparse.ArgumentParser(
        description=description, epilog=epilog, formatter_class=argparse.RawTextHelpFormatter
    )
    # Mutually exclusive group for the two modes
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--generate-keys", dest="generate_path", type=Path, help="Path to directory where keys must be created"
    )
    mode_group.add_argument(
        "--signoff-project",
        dest="signoff_path",
        type=Path,
        help="Path to directory with SARGE project to sign off or JSON file with config to sign off",
    )
    mode_group.add_argument(
        "--verify-signature",
        dest="verify_signature_path",
        type=Path,
        help="Path to directory with SARGE project to verify signatures",
    )
    # Extra arguments only valid for signoff
    parser.add_argument("--username", type=str, help="Username performing the signoff. Mandatory for --signoff-project")
    parser.add_argument(
        "--private-key-path",
        type=Path,
        help="Path to private key file used for signing. Mandatory for --signoff-project",
    )
    parser.add_argument(
        "--password", type=str, help="Password string for encrypted private key. Optional for --signoff-project"
    )
    args = parser.parse_args()
    # Validation logic:
    if args.generate_path:
        if not args.username or not args.password:
            parser.error("Generate keys requires specify --username and --password")
    elif args.signoff_path:
        # If signoff, then both username and private-key must be specified
        if not args.username or not args.private_key_path:
            parser.error("Signoff requires specify --username and --private-key-path")
    else:
        # If not signoff, username/private-key must not be given
        if args.username or args.private_key_path or args.password:
            parser.error("[--username/--private-key-path/--password] can only be used with --signoff-project parameter")
    return args


def _validate_signed_config_block(obj: dict, path: str) -> int:
    """
    Validate legacy 'signed-config' blocks (guideline checker exceptions).
    Returns 1 if validated successfully, otherwise 0.
    """
    if "signed-config" not in obj:
        return 0

    result_message = f"Found signed-config for {path}: "
    if "signed-by" not in obj or obj["signed-by"] == "":
        result_message += " ABSENT 'signed-by' info;"
    if "signature" not in obj or obj["signature"] == "":
        result_message += " ABSENT 'signature' info"

    if "signed-by" in obj and "signature" in obj:
        json_message_string = json.dumps(obj["signed-config"], separators=(",", ":"), sort_keys=True).encode("utf-8")
        if public_key := load_public_key_for_user(obj["signed-by"]):
            if is_valid_signature(public_key, json_message_string, obj["signature"]):
                log_info(f"{result_message} SUCCESSFULLY VALIDATED")
                return 1
            log_error(f"{result_message} VALIDATION FAILS" f'(user={obj["signed-by"]}, signature={obj["signature"]})')
        else:
            log_error(f'{result_message} Cannot load public key for user {obj["signed-by"]}')
    else:
        log_error(result_message)
    return 0


def _validate_plugin_config_block(obj: dict, path: str) -> int:
    """
    Validate 'plugin-config' signature if signed-by/signature are present.
    Returns 1 if validated successfully, otherwise 0.
    """
    pcfg = obj.get("plugin-config")
    if not isinstance(pcfg, dict):
        return 0

    if not pcfg.get("signed-by"):
        # unsigned config - do nothing
        return 0

    result_message = f"Found signed plugin-config for {path}: "
    if not pcfg.get("signature"):
        log_error(result_message + "ABSENT 'signature' info")
        return 0

    payload = _canonical_signature_payload(pcfg)
    if public_key := load_public_key_for_user(pcfg["signed-by"]):
        if is_valid_signature(public_key, payload, pcfg["signature"]):
            log_info(result_message + "SUCCESSFULLY VALIDATED")
            return 1
        log_error(result_message + "VALIDATION FAILS" + f'(user={pcfg["signed-by"]}, signature={pcfg["signature"]})')
    else:
        log_error(result_message + f'Cannot load public key for user {pcfg["signed-by"]}')
    return 0


def validate_signatures(project_json: Path):
    """
    Validates project config signatures, if any
    """

    def _recursive_validate(obj: Any, path: str = ""):
        """Recursively traverses the JSON structure to validate signed-config blocks"""
        validated_items = 0
        if isinstance(obj, dict):
            validated_items += _validate_signed_config_block(obj, path)
            validated_items += _validate_plugin_config_block(obj, path)
            for k, v in obj.items():
                validated_items += _recursive_validate(v, f"{path}.{k}" if path else k)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                validated_items += _recursive_validate(item, f"{path}[{idx}]")
        return validated_items

    log_info(f"Validating signatures in {project_json.as_posix()}")
    with open(project_json, "r", encoding="utf-8") as f:
        data = json.load(f, object_pairs_hook=OrderedDict)
        if validated_items := _recursive_validate(data):
            log_info(f"Found and checked {validated_items} signed config blocks in project")


def _signoff_signed_config_block(obj: dict, path: str, *, uname: str, private_key: Path, password=None) -> int:
    """
    Sign legacy 'signed-config' blocks (guidelin_signoff_signed_config_blocke checker exceptions) if missing signature.
    Returns 1 if signature was added, otherwise 0.
    """
    if "signed-config" not in obj:
        return 0

    result_message = f"Found signed-config for {path}: "
    if "signed-by" in obj and "signature" in obj:
        log_info(f"{result_message} Already signed")
        return 0

    json_message_string = json.dumps(obj["signed-config"], separators=(",", ":"), sort_keys=True).encode("utf-8")
    if loaded_private_key := load_private_key(private_key, password):
        if signature := sign_message(loaded_private_key, json_message_string):
            obj["signed-by"] = uname
            obj["signature"] = signature
            log_info(f"{result_message} SUCCESSFULLY SIGNED")
            return 1
        log_error(f"{result_message} FAIL TO GENERATE SIGNATURE" f"(user={uname}, key={private_key.as_posix()})")
    else:
        log_error(f"{result_message} Cannot load private key {private_key.as_posix()}")
    return 0


def _signoff_plugin_config_block(obj: dict, path: str, *, uname: str, private_key: Path, password=None) -> int:
    """
    Ensure 'plugin-config' signature matches payload.
    Rule:
    - If plugin-config has "signed-by" and it matches uname -> generate signature over payload
      (excluding 'signed-by' and 'signature') and update if missing/mismatched.
    - If "signed-by" missing -> unsigned config, do nothing.
    - If signed by someone else -> do not touch.
    Returns 1 if signature was updated/added, otherwise 0.
    """
    pcfg = obj.get("plugin-config")
    if not isinstance(pcfg, dict):
        return 0

    signer = pcfg.get("signed-by")
    if not signer:
        return 0  # unsigned config
    if signer != uname:
        return 0  # signed by someone else; do not touch

    result_message = f"Found signed plugin-config for {path}: "
    payload = _canonical_signature_payload(pcfg)

    if loaded_private_key := load_private_key(private_key, password):
        new_sig = sign_message(loaded_private_key, payload)
        if not new_sig:
            log_error(result_message + f"FAIL TO GENERATE SIGNATURE (user={uname}, key={private_key.as_posix()})")
            return 0

        old_sig = pcfg.get("signature")
        if old_sig == new_sig:
            log_info(result_message + "Signature already up-to-date")
            return 0

        if old_sig:
            log_info(result_message + "Signature differs; will update it")
        else:
            log_info(result_message + "Signature absent; will add it")
        pcfg["signature"] = new_sig
        return 1
    else:
        log_error(result_message + f"Cannot load private key {private_key.as_posix()}")
    return 0


def signoff_project(project_json: Path, uname: str, private_key: Path, password=None):
    """
    Signoff non-signed project configs
    """

    def _recursive_signoff(obj: Any, path: str = ""):
        """Recursively traverses the JSON structure to validate signed-config blocks"""
        signed_items = 0
        if isinstance(obj, dict):
            signed_items += _signoff_signed_config_block(
                obj, path, uname=uname, private_key=private_key, password=password
            )
            signed_items += _signoff_plugin_config_block(
                obj, path, uname=uname, private_key=private_key, password=password
            )

            for k, v in obj.items():
                signed_items += _recursive_signoff(v, f"{path}.{k}" if path else k)
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                signed_items += _recursive_signoff(item, f"{path}[{idx}]")
        return signed_items

    log_info(f'Signoff "signed-config" in {project_json.as_posix()}')
    with open(project_json, "r", encoding="utf-8") as f:
        data = json.load(f, object_pairs_hook=OrderedDict)
    if signed_items := _recursive_signoff(data):
        log_info(f"Found and signoff {signed_items} non-signed config items")
        with open(project_json, "w", encoding="utf-8") as f:
            # Pretty-print with indentation
            import json as json_old

            json_old.dump(data, f, indent=4, ensure_ascii=True)


def get_project_json(project_dir: Path):
    """
    checks if directory argument is correct
    """
    if not project_dir.exists():
        log_error(f"Path '{project_dir}' does not exist.")
    elif project_dir.is_dir():
        return get_sarge_project_file(project_dir)
    elif project_dir.is_file() and (
        project_dir.as_posix().endswith("sarge.json") or project_dir.as_posix().endswith("sarge-local.json")
    ):
        return project_dir
    else:
        log_error(f"'{project_dir}' must be regular file or directory")


def main():
    init_logger(LogLevel.INFO)
    args = create_cmd_arguments()
    if args.signoff_path:
        if project_json := get_project_json(args.signoff_path):
            signoff_project(project_json, args.username, args.private_key_path, args.password)
    elif args.generate_path:
        generate_ecdsa_keys(args.generate_path, args.username, args.password)
    else:
        if project_json := get_project_json(args.verify_signature_path):
            validate_signatures(project_json)


if __name__ == "__main__":
    main()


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
