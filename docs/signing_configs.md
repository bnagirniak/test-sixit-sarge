# SARGE Configuration Signing


SARGE configuration signing is a security mechanism used to protect **sensitive configuration blocks** inside `sarge.json` from unauthorized or accidental changes.

Certain configuration options directly affect:
- compiler and linker behavior
- warning suppression
- guideline enforcement

Uncontrolled modification of these options may hide real problems or introduce long-term technical debt.
Signing enforces **explicit authorization, traceability, and integrity** for such changes.

**Why Signing Is Needed**

Signing solves the following problems:
- Silent modification of compiler flags or warning suppressions
- Lack of ownership for guideline exceptions
- No traceability of who approved a sensitive change
- CI cannot detect unauthorized config drift

With signing enabled:
- Any signed configuration block becomes **immutable** unless re-signed.
- Any unauthorized change causes **validation failure**.
- Ownership is explicit via `signed-by`.

**What Is Signed**

Currently, the following configuration types support signing:
	1.	Guideline checker signed exceptions. Used to suppress guideline violations (e.g. DontUseIfDef) in specific files/statements.
	2.	cpp-tight-ship plugin configuration. Used to control compiler, linker, warning, and define flags for build targets.

Each signed block has:
- payload (what is actually signed),
- signer identity (signed-by),
-	cryptographic signature (signature).

**Authorization Model and Prerequisites**

Only **authorized persons** may sign configuration blocks.

Authorization is based on **public key presence** in:
```
sixit/sarge/public_keys/<username>.public.pem
```
Public keys are reviewed and committed to the repository.
> **Important**
>
> Private keys must never be committed/shared

Key ownership
- Each signer owns exactly one key pair:
- username.public.pem, public key to be stored in `sixit/sarge/public_keys`
- username.private.pem, private key, keep in safe place, never share
- The signed-by field must match the username of the key owner.

## 1. sargesign Tool

**Purpose**
Some parts of sarge.json are expected to be controlled by project leads (compiler flags, warning flags, defines, etc.).
To prevent unauthorized or accidental changes, such blocks can be signed. CI / validators can then verify signatures and fail early if signed settings were unintentionaly modified.

`sargesign.py` is the official tool used to:
- generate signing keys,
- sign configuration blocks,
- validate signatures in sarge.json.

It operates on:
- a single sarge.json, or
- an entire SARGE project directory (recursive scan).

How it works:
- We serialize a canonical JSON payload (stable ordering, no whitespace differences).
- The signer produces an ECDSA signature with their private key.
- Verification loads the public key for 'signed-by' and validates the signature.

**Installation / Location**

The tool lives in the SARGE tooling and is executed directly via Python:
```bash
python sixit\sarge\sargesign.py <parameters>
```

**High-level Workflow**

1.	[Generate keys (one-time per user)](#generate-keys)
2.	[Modify sarge.json file](#modify-sargejson-file)
3.	[Run signoff](#sign-configs)
4.	[Validate sarge.json](#validate)

### Generate keys

```bash
python3 sargesign.py --generate-keys ./keys --username alice --password secret
```
When keys are generated:
- Place the **public key** into the `sixit/sarge/public_keys/` directory.
- Store the **private key** in a secure, private location.
- The `--password` parameter is optional and is used to encrypt the private key.
  If a password was specified during key generation, *the same password must be provided for all future signing operations*

### Modify sarge.json file

Before running the signoff tool, sarge.json must be updated to explicitly indicate which configuration blocks are owned and require signing. There are two supported cases.


#### Case 1. cpp-tight-ship plugins Configuration

To make a cpp-tight-ship target protected, add the `signed-by` field to its plugin-config.
Unsigned config example:
```json
{
  "plugin": "cpp-tight-ship",
  "platform": "linux",
  "plugin-config": {
    "add-warning-flags": ["-Wno-unused-variable"]
  }
}
```
- No signed-by
- Not protected
- No validation performed

To initiate signing of this config block we need to add `signed-by` field with user name.
> **Important**
>
> After modifying sarge.json, run the [signoff command](#sign-configs) to generate or update signatures.
```json
{
  "plugin": "cpp-tight-ship",
  "platform": "linux",
  "plugin-config": {
    "signed-by": "alice",
    "add-warning-flags": ["-Wno-address"]
  }
}
```
Notes:
- `signed-by` must match the username of the signer.
- The signature field will be generated automatically by the signoff tool.
- Any future change to this plugin-config requires re-signing.

> **Important**
>
> Guideline-Checker plugin configuration cannot be signed in a such way and uses special [signed exception config](#2-guideline-checker-signed-exceptions)

#### Case 2. Signing Guideline Checker Signed Exception

To protect a guideline exception, wrap it into a signed-config block and add the signed-by field.
More detailed info about `signed-config` privided in [Guideline Checker Signed Exceptions](#2-guideline-checker-signed-exceptions)
```json
{
    "plugin": "guideline-checker",
    "plugin-config": {
        "signed-exceptions": [
           {
              "signed-config": {
                 "rationale": "Legacy platform-specific code",
                 "suppressed-rules": ["DontUseIfDef"],
                 "files": ["platform_win.cpp"]
              },
              "signed-by": "alice"
          }
          ... // other signed exceptions
        ],
      ... //other guideline checker configs
    }
}
```
Notes:
- The entire signed-config content is signed.
- `signed-by` indicates who approved the exception.
- The signature field will be generated during signoff.

> **Important**
>
> After modifying sarge.json, run the [signoff command](#sign-configs) to generate or update signatures.

### Sign configs

```bash
python3 sargesign.py --signoff-project ./sixit/core --username alice --private-key-path ./secret/location/alice.private.pem --password secret
```
Behavior:
- Signs unsigned guideline exceptions
- Updates signatures for:
	*	cpp-tight-ship blocks and guideline exceptions where signed-by == alice
	*	Does not touch blocks signed by other users

### Validate

```bash
python3 sargesign.py --verify-signature ./sixit/core
```
Behavior:
-	Validates all signed blocks
-	Fails on:
  *	missing signature
  * invalid signature
  * unknown signer
  * modified payload


## 2. Guideline Checker Signed Exception Overview

Guideline checker exceptions allows temporary violations of guideline rules such as:
  *	DontUseIfDef
	*	DontUseUnion
	*	DontUseConstCast
  ... (other)

Following example shown unsigned exceptions in guideline-checker plugin for skipping certain guideline rules for infrastructure domain:
```json
{
    "plugin": "guideline-checker",
    "plugin-config": {
        "infrastructure": {
            "skip-rules": [
                "CheckFriendsUsage",
                "DontUseConstCast",
                "DontUseDefineMacro",
                "DontUseMemFunc",
                "DontUseNewDeleteMallocFree"
            ]
         }
    }
}
```
The problem is that developers might unintentionaly add some exceptions during developent and forgot to remove it.
Instead of unsigned exceptions more safer way is explicitly define list of `signed-exceptions` where each item is signed by authorized developer.

```json
{
    {
        "plugin": "guideline-checker",
        "plugin-config": {
            "signed-exceptions": [
                {
                    "signed-config": {
                        "rationale": "see TR-6270, pre existing exceptions",
                        "suppressed-rules": [
                            "DontUseIfDef"
                        ],
                        "files": [
                            "comparsers/_internal/comparsers_common.h"
                        ],
                        "statements": [
                            "#ifdef RESTORE_AFTER_SWITCHING_TO_NEW_INTERFACE",
                            "#ifdef RESTORE_AFTER_SWITCHING_TO_NEW_INTERFACE",
                            "#ifdef RESTORE_AFTER_SWITCHING_TO_NEW_INTERFACE"
                        ]
                    },
                    "signed-by": "mb",
                    "signature": "MEUCIQdTDRA9tSp2KuVTK8FuweALmp13QhbCAciaeCAGI="
                }
            ]
        }
    }
}
```
This signed exception authorizes the use of a specific preprocessor conditional (#ifdef RESTORE_AFTER_SWITCHING_TO_NEW_INTERFACE) in the file
comparsers/_internal/comparsers_common.h - 3 times, even though it violates the `DontUseIfDef` guideline rule.
The exception is justified as a `pre-existing, legacy case (referenced by ticket TR-6270)` and has been explicitly approved by the user `mb`.
The attached cryptographic signature guarantees that the rationale, affected rule, files, and statements cannot be modified without re-approval.
Any change to this exception would invalidate the signature and be rejected during validation.

**Signing Complex Restriction Rules With Own Config**

To protect a guideline exception which contains own configurable settings we use following setup:
```json
{
    "plugin": "guideline-checker",
    "plugin-config": {
        "signed-exceptions": [
           {
              "signed-config": {
                 "rationale": "Allow restricted IDs",
                 "suppressed-rules": [
                     {
                         "rule-name": "DisallowRestrictedIds",
                         "config": [
                            {
                                "id": "renderer",
                                "file": "units.h"
                            },
                            {
                                "id": "simd_and_linear_algebra_internals",
                                "file": "cpu_abstraction/gpu_friendly/dimensional_simd128_mat4.h"
                            }
                         ]
                     }
                 ],
              },
              "signed-by": "alice"
          }
          ... // other signed exceptions
        ],
      ... //other guideline checker configs
    }
}
```
In described above scenario we specify that rule with name `DisallowRestrictedIds` is put into exception list (`suppressed-rules`). But its non-trivial rule which has own configuration and own exceptions list. In this case we specify suppressed rule as `Dict` whcih has following structure:
```json
{
    "rule-name": "NAME" // GuidelineRule plugin name (example: `DisallowRestrictedIds`),
    "config": []        // List of configuration settings of specified guideline rule with NAME
}
```


### `signed-config` content for `guideline-checker` plugin

`GuidelineException` defines the payload stored inside a `signed-config` block.
This payload is **cryptographically signed**, and **any change to its content requires re-signing by an authorized person**.

| Name | Description | Example |
|------|------------|---------|
| `rationale` | Human-readable justification explaining why the exception is required. Optional in schema, but strongly recommended for traceability and reviews. | `"rationale": "see TR-6270, legacy platform code"` |
| `suppressed-rules` | **Mandatory.** Non-empty list of guideline rule IDs that should be suppressed by this exception. | `"suppressed-rules": ["DontUseIfDef"]`. Also can be represented as List of configurations `Dict` for configurable rules |
| `projects` | Optional list of project paths (relative to repo root) that scope where this exception applies. Parsed as filesystem paths. | `"projects": ["sixit/core", "sixit/gpal"]` |
| `files` | Optional list of file paths where the suppressed rules are allowed. Parsed as filesystem paths. | `"files": ["comparsers/_internal/comparsers_common.h"]` |
| `classes` | Optional list of class names or patterns that further scope the exception. Interpretation depends on guideline checker implementation. | `"classes": ["LegacyParser", "WinCompat"]` |
| `functions` | Optional list of function names or patterns where the exception applies. Interpretation depends on guideline checker implementation. | `"functions": ["restore_func", "initCompatibilityMode"]` |
| `statements` | Optional list of exact source-level statements (typically preprocessor directives) that are allowed despite violating a guideline rule. | `"statements": ["#ifdef RESTORE_AFTER_SWITCHING_TO_NEW_INTERFACE"]` |

> **Important:**
> The signature is generated over the entire `signed-config` content.
> Modifying **any** field (rules, files, statements, rationale, etc.) will invalidate the signature and require re-signing
