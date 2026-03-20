# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import base64
import os
from pathlib import Path
from typing import Optional

from common.utils.log import log_error, log_info
from common.utils.system import get_user_public_key_path

try:
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization, hashes
    from cryptography.hazmat.primitives.asymmetric import padding
except ImportError as e:
    log_error(
        "The 'cryptography' module is required for using SARGE signoff feature but not installed.")
    log_error("You can install it with: 'pip3 install cryptography'")
    log_error(f"Error details: {e}")
    exit(1)


def load_public_key_for_user(username: str, file_type="pub.pem"):
    """
    Load public key for specifiec user from a file

    Arguments:
     username (str): user name string
     file_type (str): string with custom file type expected in public key file
    """
    if path := get_user_public_key_path(f"{username}.{file_type}"):
        with open(path, "rb") as f:
            return serialization.load_pem_public_key(f.read())


def load_private_key(key_path: Path, password=None):
    """
    Loads private key file

    Arguments:
     key_path: Path to private key file
     password: Password string, is needed if key file is encrypted and secured by password
    """
    if isinstance(password, str):
        password = password.encode('utf-8')
    with open(key_path, "rb") as f:
        try:
            return serialization.load_pem_private_key(f.read(), password)
        except TypeError as e:
            if 'password was not given' in str(e).lower():
                log_error(
                    f'Private key is secured by password, but password was not provided to read a key ({key_path.as_posix()}): {e}')
            else:
                log_error(
                    f'Failed to read private_key ({key_path.as_posix()}): {e}')


def sign_message(private_key, message: bytes):
    """
    Generetes unique signature for specified message

    Arguments:
     private_key (_PRIVATE_KEY_TYPES): loaded privet key for authorized user
     message (bytes): Message bytes which must be signoff
    """
    try:
        if isinstance(private_key, ec.EllipticCurvePrivateKey):
            signature = private_key.sign(message, ec.ECDSA(hashes.SHA256()))
        else:
            signature = private_key.sign(
                message, padding.PKCS1v15(), hashes.SHA256())
        return base64.b64encode(signature).decode("utf-8")
    except Exception as e:
        log_error(f'Failed to signoff message due to error: {e}')


def is_valid_signature(public_key, message: bytes, signature_b64: str) -> bool:
    """
    Validates that message (bytes) has proper signature from authorized user

    Arguments:
     public_key (_PUBLIC_KEY_TYPES): public key loaded from file
     message (bytes): Bytes sequence to validate signature
     signature_b64 (str): String with signature from authorized user to verify
    """
    signature = base64.b64decode(signature_b64)
    try:
        if isinstance(public_key, ec.EllipticCurvePublicKey):
            public_key.verify(signature, message, ec.ECDSA(hashes.SHA256()))
        else:
            public_key.verify(signature, message,
                              padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception as e:
        if len(str(e)):
            log_error(f"Failed to verify message signature due error: {e}")
        return False


def generate_ecdsa_keys(key_dir: str, uname: str, password: Optional[str] = None):
    """
    Generate ECDSA private and public key pair for the given username.

    Arguments:
     key_dir: Directory to store the keys
     uname: Username (used as file prefix)
     password: Optional password to encrypt the private key (str)
    """
    private_key = ec.generate_private_key(
        ec.SECP256R1(), backend=default_backend())
    # Ensure directory exists
    os.makedirs(key_dir, exist_ok=True)
    private_path = os.path.join(key_dir, f"{uname}.private.pem")
    public_path = os.path.join(key_dir, f"{uname}.pub.pem")
    # Write private key
    with open(private_path, "wb") as priv_file:
        priv_file.write(
            private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.BestAvailableEncryption(
                    password.encode("utf-8")) if password else serialization.NoEncryption(),
            )
        )
    # Write public key
    public_key = private_key.public_key()
    with open(public_path, "wb") as pub_file:
        pub_file.write(
            public_key.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
    log_info(f"Keys generated for user '{uname}' in '{key_dir}'")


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
