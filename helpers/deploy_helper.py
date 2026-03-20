# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import posixpath
import re
import shutil
import subprocess
from pathlib import Path

from common.utils.log import log_debug, log_error, log_info
from common.vars import HOST_IS_WINDOWS, UPLOAD_ARTIFACT_FOLDER


def zip_file_or_folder(file_or_folder: Path, base_folder: Path, output_zip_file: Path, chunk_size_mb: int = 0):
    """
    Creates a zip file with file or full folder

    Arguments:
        file_or_folder (Path): File or folder to put inside the zip file
        base_folder (Path): Base folder from which relative paths are calculated
        output_zip_file (Path): Path to the output zip file
        chunk_size_mb (int): If 0 (default) create a single archive.
                             If > 0, create a multi-volume archive with each
                             volume of approximately this size (in MB).
    """
    if output_zip_file.exists():
        log_info(f"Delete existing {output_zip_file}")
        output_zip_file.unlink()

    if not file_or_folder.exists():
        log_error(f"Folder {file_or_folder} does not exist")
        return

    relative_path = file_or_folder.relative_to(base_folder)

    try:
        if HOST_IS_WINDOWS:
            bin7z = shutil.which("7z.exe")
            if not bin7z:
                bin7z = shutil.which("7za.exe")

            if bin7z:
                # 7z supports multi-volume with -v{size}m
                args = [bin7z, "a", "-mx1"]
                if chunk_size_mb and chunk_size_mb > 0:
                    args.append(f"-v{chunk_size_mb}m")
                args.extend(
                    [
                        str(output_zip_file),
                        str(relative_path),
                        "-xr!my-socket-*",
                    ]
                )
                subprocess.run(
                    check=True,
                    cwd=base_folder,
                    args=args,
                )
            else:
                # Fallback to tar.exe – does NOT support multi-volume in this helper
                if chunk_size_mb and chunk_size_mb > 0:
                    log_error("chunk_size_mb > 0 is not supported without 7z on Windows")
                    raise RuntimeError("Multi-volume archives require 7z/7za on Windows")
                subprocess.run(
                    check=True,
                    cwd=base_folder,
                    args=[
                        "tar.exe",
                        "-a",
                        "-c",
                        "-v",
                        "--options",
                        "compression-level=1",
                        "-f",
                        str(output_zip_file),
                        str(relative_path),
                    ],
                )
        else:
            # On Linux/macOS use `zip`. Info-ZIP supports split archives via `-s`.
            args = ["zip", "-y", "-r"]
            # If chunk size is set → add multi-volume splitting
            if chunk_size_mb and chunk_size_mb > 0:
                args += ["-s", f"{chunk_size_mb}m"]
            # Add output file + path to compress
            args += [str(output_zip_file), str(relative_path)]
            subprocess.run(
                check=True,
                cwd=base_folder,
                args=args,
            )
    except subprocess.CalledProcessError as e:
        log_info(f"Failed to zip {file_or_folder} to file {output_zip_file}")
        log_error(f"Failed to create zip file: {e}")
        raise

    log_info(f"Created {output_zip_file}")


def zip_and_upload_to_ci_central(
    file_or_folder: Path, base_folder: Path, repo_root: Path, name: str = "build_artifact.zip"
) -> Path:
    """
    Creates a zip file with file or full folder, and upload it to ci-central

    Arguments:
        file_or_folder (Path): File or folder to put inside the zip file
        repo_root (Path): Path of the root folder of the repository
        name (str): Default zip name (build_artifact.zip by default)
    """

    upload_folder = repo_root.parent / UPLOAD_ARTIFACT_FOLDER

    if not upload_folder.exists():
        upload_folder.mkdir(parents=True)

    zip_file_path = upload_folder / name
    # TBD: add MAX chunk value in MB
    zip_file_or_folder(file_or_folder, base_folder, zip_file_path)

    log_info(f"File {zip_file_path} will be automatically upload to ci-central by agent")

    return zip_file_path


def get_artifact_zip_path(repo_root: Path, pattern: str) -> Path:
    """
    Gets path for possible zip file
    """
    upload_folder = repo_root.parent / UPLOAD_ARTIFACT_FOLDER
    matching_files = list(upload_folder.rglob(pattern))
    zip_file_path = matching_files[0] if matching_files else None

    return zip_file_path


def find_download_from_ci_central(repo_root: Path, pattern: str = "build_*.zip") -> Path:
    """
    Finds a file downloaded from ci-central

    Arguments:
        repo_root (Path): Path of the root folder of the repository
    """
    zip_file_path = get_artifact_zip_path(repo_root, pattern)

    if not zip_file_path:
        log_error(f"Cannot find file {pattern} in {(repo_root.parent / UPLOAD_ARTIFACT_FOLDER).as_posix()}")
        return None

    log_info(f"File {zip_file_path} found automatically downloaded from ci-central by agent")

    return zip_file_path


def download_with_scp(file: str, host: str, port: str, user: str, path: str):
    """
    Uploads a file with scp
    """
    log_debug(f"About to download {file} to {path}")
    subprocess.run(
        check=True,
        timeout=120,
        args=["scp", "-o", "StrictHostKeyChecking=no", "-P", port, f"{user}@{host}:{file}", path],
    )
    log_info(f"Downloaded {user}@{host}:{port}/{file} to {path}")


def upload_with_scp(file: Path, host: str, port: str, user: str, path: str):
    """
    Uploads a file with scp

    Arguments:
        file (Path): File to upload
        host (str): Host to upload to
        port (str): Port to upload to
        user (str): User to upload as
        path (str): Path to upload to
    """

    log_info(f"About to download {file} to {user}@{host}:{port} {path}")
    subprocess.run(
        check=True,
        timeout=120,
        args=["scp", "-o", "StrictHostKeyChecking=no", "-P", port, str(file), f"{user}@{host}:{path}"],
    )

    log_info(f"Uploaded {file} to {user}@{host}:{port} {path}")


def make_file_name(project: str, platform: str, config: str, ext: str) -> str:
    """
    Creates a file name based on the platform

    Arguments:
        project (str): Name of the project
        platform (str): Name of the platform
        config (str): Name of the configuration
        ext (str): Expected file extention
    """
    return f"{sanitize_name(project)}_{platform}_{config}.{ext}"


def sanitize_host(input_string: str) -> str:
    # mb we don't let name to have slash '/' or space ' '

    if not input_string:
        return input_string

    sanitized = re.sub(r"[^A-Za-z0-9_\-.]+", "", input_string)
    return sanitized


def sanitize_name(input_string: str) -> str:
    # mb we don't let name to have slash '/', space ' ' or dot '.'

    if not input_string:
        return input_string

    sanitized = re.sub(r"[^A-Za-z0-9_\-]+", "", input_string)
    return sanitized


def sanitize_number(input_string: str) -> str:
    # mb we allow only digits

    if not input_string:
        return input_string

    sanitized = re.sub(r"[^0-9]+", "", input_string)
    return sanitized


def sanitize_posix_path(input_string: str) -> str:
    # mb we don't let path to have dot '.' or space ' '

    if not input_string:
        return input_string

    sanitized = posixpath.normpath(input_string)
    sanitized = sanitized.strip("/")
    sanitized = re.sub(r"[^A-Za-z0-9_\-\/]+", "", input_string)
    return sanitized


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
