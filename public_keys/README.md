# Public Keys for Authorized Sign-Off Users

This directory contains public key (`.pub.pem`) files for all authorized users who are permitted to sign off on `sarge.json` configuration changes—particularly for guideline exceptions and other sensitive config elements.

## Purpose

These keys are used to **verify digital signatures** created by trusted users during the configuration sign-off process. Each key corresponds to a specific user, and the signatures they generate help ensure the integrity and authenticity of approved configuration updates.

## File Format

Each file must follow the naming convention:
`<username>.pub.pem`
- `<username>` should match the unique name of authorized user.
- The contents of each file must be a valid **PEM-encoded** public key, typically generated using ECDSA (e.g., `ecdsa.generate_private_key()` in Python).

### Example
dev.pub.pem      # Public key for user ‘dev’
zz.pub.pem      # Public key for user ‘zz’

## Security Notes

- Only public keys should be stored in this directory. **Do not commit private keys.**
- Keys must be added through a secure and traceable process (e.g., pull requests reviewed by maintainers).
- If a user should no longer have sign-off permission, their key must be removed and changes re-signed by another authorized user.

## Integration

The `guideline.py` script will use these keys to verify the signatures associated with `signed-config` entries in project configuration files.
If a configuration is altered after being signed, the verification will fail, ensuring that all accepted changes are explicitly approved by trusted contributors.
