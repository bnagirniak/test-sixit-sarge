# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import os
import platform
import shutil
import subprocess
import sys
import threading
import traceback
import zipfile
import common.utils.smart_json as json
from typing import NamedTuple, List, Optional
from pathlib import Path
from common.types.enums import BuildArch, BuildPlatforms, BuildCompiler, BuildCmdFlags, BuildEngine
from common.types.string_config_type import ConfigurationType
from common.types.exceptions import EnvironmentConfigIssue, EnvironmentRuntimeError, FileSystemIssue
from common.utils.log import log_debug, log_error, log_info, log_warning
from common.vars import (
    ANDROID_NDK_ENV_VAR_NAME,
    BUILD_DIR_NAME,
    EMSDK_VAR_NAME,
    HOST_IS_DARWIN,
    HOST_IS_LINUX,
    HOST_IS_WINDOWS,
    NOTARYTOOL_PASSWORD,
    SARGE_PUBLICKEYS_DIR,
    SIXIT_SARGE_PUBLIC_KEYS,
    SIXIT_SVN_CREDENTIALS_FILE,
    SIXIT_CCACHE_BIN,
    SIXIT_LLVM_PATH,
)

# global path placeholders to be used in json config
REPO_PATH_PLH = "{SARGE_REPO_PATH}"
BUILD_PATH_PLH = "{SARGE_BUILD_PATH}"
BUILD_BIN_PATH_PLH = "{SARGE_BUILD_BIN_PATH}"
PROJECT_PATH_PLH = "{SARGE_PROJECT_PATH}"


def is_subdir(child: Path, parent: Path) -> bool:
    """
    Checks if child Path is real subpath for parent Path
    """
    return child.is_relative_to(parent)


def get_sarge_project_file(project_dir: Path) -> Path:
    return (
        project_dir / "sarge-local.json" if (project_dir / "sarge-local.json").exists() else project_dir / "sarge.json"
    )


def remove_folder_from_zip(zip_path: Path, folder_to_remove: str) -> None:
    """
    Remove all files under `folder_to_remove` from the zip archive.
    The zip file is rewritten in place.
    :param zip_path: Path to the zip file.
    :param folder_to_remove: Folder prefix inside zip to remove (use '/' as separator).
    """
    temp_zip_path = zip_path.with_suffix(".temp.zip")
    with zipfile.ZipFile(zip_path, "r") as original_zip, zipfile.ZipFile(temp_zip_path, "w") as new_zip:
        for item in original_zip.infolist():
            if folder_to_remove not in item.filename:
                new_zip.writestr(item, original_zip.read(item.filename))
    shutil.move(temp_zip_path, zip_path)


def unzip_file(zip_file: Path, path: Path) -> None:
    """
    Uzip zip file into directory
    """
    log_info(f"Unzip {zip_file.as_posix()} to {path.as_posix()}")
    # Ensure build_path exists
    path.mkdir(parents=True, exist_ok=True)
    # Open the zip file and extract all contents
    if HOST_IS_DARWIN or HOST_IS_LINUX:
        subprocess.run(check=True, args=["unzip", zip_file.absolute().as_posix(), "-d", path.absolute().as_posix()])
    else:
        with zipfile.ZipFile(zip_file, "r") as zip_ref:
            zip_ref.extractall(path)


def get_user_public_key_path(key_file_name: str):
    """
    Returns Path for user key file or none if cannot find such file in system
    """
    key_path = None
    # First check environment var
    if SIXIT_SARGE_PUBLIC_KEYS in os.environ:
        path_var = Path(os.environ[SIXIT_SVN_CREDENTIALS_FILE])
        if path_var.exists() and path_var.is_dir() and (path_var / key_file_name).exists():
            key_path = path_var / key_file_name
    # check predefined sarge public keys directory
    elif (
        SARGE_PUBLICKEYS_DIR.exists()
        and SARGE_PUBLICKEYS_DIR.is_dir()
        and (SARGE_PUBLICKEYS_DIR / key_file_name).exists()
    ):
        key_path = SARGE_PUBLICKEYS_DIR / key_file_name
    if not key_path:
        log_warning(f"Failed to locate public key '{key_file_name}'")
    return key_path


def get_qa_repo_user_password():
    """
    Get uname/password for qa repository
    """
    log_info(f"Try to use env variable {SIXIT_SVN_CREDENTIALS_FILE}, to get QA repo user/password")
    if SIXIT_SVN_CREDENTIALS_FILE in os.environ:
        path = Path(os.environ[SIXIT_SVN_CREDENTIALS_FILE])
        if path.exists():
            with open(path) as f:
                data = json.load(f)
                user = data.get("qa_repo_user")
                password = data.get("qa_repo_password")
                if user and password:
                    log_info("Found QA Repo user/password")
                    return (user, password)
    log_error("Failed to fetch passwords for QA repo")


def get_macos_notarytool_password():
    """
    Get password for subscribing
    """
    if Path(NOTARYTOOL_PASSWORD).is_file():
        with open(NOTARYTOOL_PASSWORD, encoding="utf-8") as password_file:
            return password_file.readline()
    else:
        log_info(f"{NOTARYTOOL_PASSWORD} does not exist, try to use env variable {SIXIT_SVN_CREDENTIALS_FILE}")
        if SIXIT_SVN_CREDENTIALS_FILE in os.environ:
            path = Path(os.environ[SIXIT_SVN_CREDENTIALS_FILE])
            if path.exists():
                with open(path) as f:
                    data = json.load(f)
                    if "notarytool_pass" in data:
                        log_info("Found notarytool_pass")
                        return data["notarytool_pass"]
    log_error("Failed to fetch passwords for notary tool")


def try_unlock_keychain():
    """
    Unlock keychain in OSX
    """
    if not HOST_IS_DARWIN:
        return
    try:
        if SIXIT_SVN_CREDENTIALS_FILE in os.environ:
            path = Path(os.environ[SIXIT_SVN_CREDENTIALS_FILE])
            if path.exists():
                with open(path) as f:
                    data = json.load(f)
                    cmd = ["security", "unlock-keychain", "-p", data["keychain_pass"]]
                    log_info("security unlock-keychain -p ********")
                    subprocess.run(cmd, check=True)
                    return
            else:
                log_error(f"Cannot find credentials file {path.as_posix()}")
    except Exception:
        log_error(traceback.format_exc())
        log_warning("Exception trying to unlock keychain")
    log_warning("Keychain unlock password not found")
    return None


def replace_text_in_file(file_path: Path, from_string: str, to_string: str):
    """
    Replaces all occurrences of `from_string` with `to_string` in the specified file.
    If `to_string` is an empty string, occurrences of `from_string` will be removed.

    Arguments:
        file_path (Path): The path to the file where the replacement will be performed.
        from_string (str): The string to search for in the file.
        to_string (str): The string to replace `from_string` with. If empty, `from_string` will be removed.
    Notes:
        - The function handles missing files or read/write errors gracefully and does not raise exceptions.
        - If `from_string` is empty, no operation will be performed.
    """
    # Ensure `file_path` exists
    if not file_path.is_file():
        return
    # If `from_string` is empty, no replacement can be made
    if not from_string:
        return
    # Read file content
    file_content = file_path.read_text(encoding="utf-8")
    # Perform the replacement
    updated_content = file_content.replace(from_string, to_string)
    # Write updated content back to file
    file_path.write_text(updated_content, encoding="utf-8")


def find_files_with_extension(directory_path, file_extension):
    """
    Recursively find all files with the specified extension in the given directory and its subdirectories.

    Arguments:
        directory_path (str): The path to the directory to search.
        file_extension (str): The file extension to search for (e.g., 'h' or 'cpp').
    Returns:
        set: A set of file paths matching the specified extension.
    """
    file_extension = file_extension.lower()
    directory = Path(directory_path)
    matching_files = {
        file for file in directory.rglob(f"*.{file_extension}") if file.suffix.lower() == f".{file_extension}"
    }
    return matching_files


def get_project_repo_root(project_path: Path, sc_name: str = "svn"):
    """
    Gets repo root directory for particular file
    Arguments:
        sc_name (str): String with source control name to be used for checkout
    Returns:
        Repo root (trunk) directory path with current project
    Raises:
        PluginAccessIssue if sc repo cannot be found
    """
    current_path = project_path.resolve().absolute()
    if current_path.is_file():
        current_path = current_path.parent
    while current_path.as_posix() != "/":
        if (current_path / f".{sc_name}").exists():
            return current_path
        current_path = current_path.parent
    raise EnvironmentConfigIssue(f"Cannot find .{sc_name} directory")


def resolve_native_platform() -> BuildPlatforms:
    """
    Converts native target to specific platform
    Returns:
        Matched build platfrorm
    Raise:
        EnvironmentRuntimeError if current platform is not supported by SARGE
    """
    host_platform = platform.system().lower()
    if host_platform == "windows":
        return BuildPlatforms.WINDOWS
    elif host_platform == "darwin":
        return BuildPlatforms.MACOS
    elif host_platform == "linux":
        return BuildPlatforms.LINUX
    else:
        raise EnvironmentRuntimeError(
            f"SARGE is running on unexpected OS '{host_platform}', expected values: 'windows', 'darwin', 'linux'"
        )


def get_android_ndk_path(default_value=None):
    """
    Gets android NDK path from env, or return default value
    """
    if ANDROID_NDK_ENV_VAR_NAME not in os.environ:
        raise EnvironmentConfigIssue(f"{ANDROID_NDK_ENV_VAR_NAME} environment variable does not exist.")
    return os.environ.get(ANDROID_NDK_ENV_VAR_NAME, default_value)


def get_emscripten_sdk_path(default_value=None):
    """
    Gets Emscripted SDK path from env or returns default value
    """
    if EMSDK_VAR_NAME not in os.environ:
        raise EnvironmentConfigIssue(f"{EMSDK_VAR_NAME} environment variable does not exist.")
    return os.environ.get(EMSDK_VAR_NAME, default_value)


def resolve_native_arch() -> BuildArch:
    """
    Gets the native architecture of this host

    Raise:
        EnvironmentRuntimeError if current architecture is not supported by SARGE
    """
    host_arch = platform.machine().lower()
    if host_arch in ["amd64", "x86_64"]:
        # windows reports 'amd64', while mac and linux 'x86_64'
        return BuildArch.X86_64
    elif host_arch in ["arm64", "aarch64"]:
        return BuildArch.ARM64
    elif host_arch == "riscv64":
        return BuildArch.RISCV64
    else:
        raise EnvironmentRuntimeError(
            f"SARGE is running on unexpected architecture '{host_arch}', "
            f"expected values: 'x86_64', 'amd64', 'arm64', 'riscv64'"
        )


def clean_directory(path: Path):
    """
    Proper clean up of directories with content

    Arguments:
        path (Path): Path to directory to be removed
    Raise:
        FileSystemIssue if during dir removel issue occurs
    """
    if os.path.exists(path):
        try:
            log_debug(f"Remove directory {path.as_posix()}")
            shutil.rmtree(path)
        except Exception as e:
            # on windows sometimes fails to remove the top directory,
            # but as long as directory is empty we are ok with that
            if os.listdir(path):
                raise FileSystemIssue(f"Failed to remove directory {path.as_posix()} due to issue: {e}")
            else:
                pass


def log_environment():
    """
    Logs all env variables available in system
    """
    var_info = [f"\t{key}:  {value}\n" for key, value in os.environ.items()]
    log_info(f'Environment:\n{"".join(var_info)}')


class PlatformInfo(NamedTuple):
    """
    Wraps information which points to target platfrom and its architecture

    Arguments:
        platform (BuildPlatforms): Target platform name
        architecture (BuildArch): Architecture available on target platform
    """

    platform: BuildPlatforms = resolve_native_platform()
    compiler: BuildCompiler = BuildCompiler.AUTO_DETECTED
    architecture: BuildArch = resolve_native_arch()

    @property
    def is_native(self):
        return resolve_native_platform() == self.platform and resolve_native_arch() == self.architecture

    @property
    def is_simulator_config(self):
        """
        Checks whether we want to have build for x86 and one of devices platforms
        In such case its simmulator build since it will require simulator/emulator
        """
        return self.architecture.is_x86_64 and (self.platform.is_android or self.platform.is_ios)

    @property
    def full_name(self):
        """
        Gets string with platform and arch
        """
        name = self.platform.value.lower()
        if self.platform.is_mkdocs:
            return name
        if self.compiler != BuildCompiler.AUTO_DETECTED:
            name = f"{name}_{self.compiler.value.lower()}"
        if self.architecture != BuildArch.NONE:
            name = f"{name}_{self.architecture.value.lower()}"
        return name


def parse_single_platform(platform: str, use_native_arch=True):
    """
    Helper checker to parse/validate 'platforms' parameter values and map them to real PlatformInfo items

    Arguments:
        platforms (List[str]): List of strings to be converted to platforms info
    Returns:
        PlatformInfo item to be supported in configuration/user request
    """
    result = PlatformInfo()
    if "native" == platform:
        return result
    parsed_platform: Optional[BuildPlatforms] = None
    for bp in BuildPlatforms:
        if platform.lower().startswith(bp.value.lower()):
            parsed_platform = bp
            break
    if not parsed_platform:
        raise ValueError(f"Platform value is incorrect/missing or unsupported: '{platform}'")
    parsed_compiler: BuildCompiler = BuildCompiler.AUTO_DETECTED
    for bc in BuildCompiler:
        if parsed_compiler != bc and platform.lower().find(bc.value.lower()) != -1:
            parsed_compiler = bc
            break
    parsed_arch = resolve_native_arch() if use_native_arch and not parsed_platform.is_doxygen else BuildArch.NONE
    if not parsed_platform.is_doxygen:
        for ba in BuildArch:
            if platform.lower().endswith(ba.value.lower()) or platform.lower().endswith(
                ba.value.replace("_", "-").lower()
            ):
                return PlatformInfo(parsed_platform, parsed_compiler, ba)
    return PlatformInfo(parsed_platform, parsed_compiler, parsed_arch)


def parse_platforms(platforms: List[str]):
    """
    Helper checker to parse/validate 'platforms' parameter values and map them to real PlatformInfo items
    NOTE: this function also will translate "windows" (arch not specified) -> "windows x86" , "windows arm64" ...
    Arguments:
        platforms (List[str]): List of strings to be converted to platforms info
    Returns:
        List of PlatformInfo items to be supported in configuration/user request
    Raise:
        ValueError if any parameters string cannot be mapped to PlatformProfile
    """
    if not platforms:
        raise ValueError("Empty platforms list provided")
    result: List[PlatformInfo] = []
    for platform_arch in platforms:
        if "native" == platform_arch:
            # by default we use native setup for platform
            result.append(PlatformInfo())
            continue
        parsed_platform: Optional[BuildPlatforms] = None
        for bp in BuildPlatforms:
            if platform_arch.lower().startswith(bp.value.lower()):
                parsed_platform = bp
                break
        if not parsed_platform:
            raise ValueError(f"Platform value is incorrect/missing or unsupported: '{platform_arch}'")
        parsed_compiler: BuildCompiler = BuildCompiler.AUTO_DETECTED
        for bc in BuildCompiler:
            if platform_arch.lower().find(bc.value.lower()) != -1:
                parsed_compiler = bc
        if not parsed_platform.is_doxygen:
            match_arch = False
            for ba in BuildArch:
                if platform_arch.lower().endswith(ba.value.lower()) or platform_arch.lower().endswith(
                    ba.value.replace("_", "-").lower()
                ):
                    match_arch = True
                    result.append(PlatformInfo(parsed_platform, parsed_compiler, ba))
                    break
            # we have simple platform without arch - use all possible archs (try_match)
            if not match_arch:
                for ba in BuildArch:
                    result.append(PlatformInfo(parsed_platform, parsed_compiler, ba))
    return result


def supports_android_emulator_tests():
    """
    Checks if android emulator and dev environment is available
    And tests are supported for android emulator on HOST environment
    """
    # To support android UT we must have all tools for that
    # Check if all specified environment variables are present
    env_var = ["JAVA_HOME", "ANDROID_AVD_HOME", "ANDROID_HOME", "SIX_IT_ANDROIDNDK"]
    if missing_envs := [var for var in env_var if os.environ.get(var) is None]:
        log_info(
            f"Android Unit Tests are not supported since the following required env vars "
            f"are not set: {', '.join(missing_envs)}"
        )
        return False
    bin_ext, bat_ext = (".exe", ".bat") if HOST_IS_WINDOWS else ("", "")
    exec_list = [
        f"emulator{bin_ext}",
        f"adb{bin_ext}",
        f"zipalign{bin_ext}",
        f"apksigner{bat_ext}",
        f"aapt2{bin_ext}",
        f"avdmanager{bat_ext}",
        f"keytool{bin_ext}",
    ]
    if missing_tools := [exe for exe in exec_list if not shutil.which(exe)]:
        log_info(f"Android Unit Tests are not supported since following tools are not available {missing_tools}")
        return False
    return True


def supports_macos_rosseta_x86_64():

    if HOST_IS_DARWIN and resolve_native_arch() == BuildArch.ARM64:
        try:
            result = subprocess.run(["arch", "-x86_64", "/usr/bin/true"], capture_output=True)
            if result.returncode == 0:
                log_info("Rosetta is available")
                return True
        except Exception as e:
            log_info(f"Error checking Rosetta: {e}")

    log_info("Rosetta not available")
    return False


def build_folder_name(platform_info: PlatformInfo, configuration: ConfigurationType) -> str:
    """
    Generate build folder name for current build info
    """
    if platform_info.platform.is_doxygen:
        return "doxygen"
    if platform_info.platform.is_mkdocs:
        return "mkdocs"
    return f"{platform_info.full_name}_{configuration.value.capitalize()}"


def target_folder_subpath(target: str, platform_info: PlatformInfo, config: ConfigurationType) -> str:
    """
    Resulted target folder for resulted outcome (bin or lib) inside build directory
    """
    # Visual Studio and Xcode defaults
    # Main sub dir is Debug or Release lets use them if any debug/release
    if platform_info.platform in [BuildPlatforms.WINDOWS, BuildPlatforms.MACOS, BuildPlatforms.IOS]:
        return f"{target}/{config.value.capitalize()}"
    else:
        return target


def expand_config_path_string(path_str: str, project_dir: Path, config: ConfigurationType, platform_info: PlatformInfo):
    """
    Checks if string contains special PATH placeholders to replace and replaces them
    with appropriate values
    """
    placeholders_map = {
        REPO_PATH_PLH: get_project_repo_root(project_dir).as_posix(),
        BUILD_PATH_PLH: f"{project_dir.as_posix()}/{BUILD_DIR_NAME}/{build_folder_name(platform_info, config)}",
        BUILD_BIN_PATH_PLH: f"{project_dir.as_posix()}/{BUILD_DIR_NAME}/{build_folder_name(platform_info, config)}/"
        f"{target_folder_subpath('bin', platform_info, config)}",
        PROJECT_PATH_PLH: project_dir.as_posix(),
    }
    for placeholder, value in placeholders_map.items():
        path_str = path_str.replace(placeholder, value)
    return path_str


def use_err_to_stdout_for_platform(platform: BuildPlatforms):
    """Check platform for use stderr then stdout"""
    return platform.is_windows or platform.is_macos or platform.is_ios


def check_ninja_available() -> bool:
    """
    Check if 'ninja' build tool is available on the current system.

    Works on Windows, Linux, and macOS.

    Returns:
        True if ninja is found and executable, False otherwise.
    """
    ninja_path = shutil.which("ninja")
    if not ninja_path:
        return False
    try:
        # Run 'ninja --version' to verify it's callable
        result = subprocess.run(
            [ninja_path, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=3,
            check=False,
        )
        return result.returncode == 0 and bool(result.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


class SubProccessOutCheck:
    """
    Provides logic which handlers catch of stderr or stdout and delegating output to external callback
    """

    def __init__(
        self, out_put_handlers: List, err_to_stdout: bool, check: bool = True, timeout: Optional[float] = None
    ):
        """
        Initialize the SubProccessOutCheck instance.

        Args:
            out_put_handlers (List of functions): The functiosn what check stdout and stderr output.
            platform (BuildPlatforms): The current platform for properly check output.
            check (bool): The parameter for rise exeption. Like 'check' in subprocess.run.
            timeout (float|none): The parameter for timeout run process. Like 'timeout' in subprocess.run.
        """

        self.handlers = out_put_handlers
        self.check = check
        self.timeout = timeout
        self.std_stream_read, self.std_stream_write = os.pipe()

        self.proc_stdout = self.std_stream_write  # use default pipe for not error or warninng output
        self.proc_stderr = sys.stderr if err_to_stdout else self.std_stream_write
        self.proc_out = sys.stdout if err_to_stdout else sys.stderr
        self.proc_exeption = None

    def _internal_handler(self):
        """Process the stdout line here using the handler"""
        with os.fdopen(self.std_stream_read, "r", encoding="utf-8") as file:
            for line in file:
                try:
                    for each in self.handlers:
                        each(line)
                except Exception as e:
                    self.proc_exeption = e
                    raise  # re-raises original exception
                finally:
                    self.proc_out.write(line)
                    self.proc_out.flush()

    def run(self, *args, **kwargs):
        proc = subprocess.Popen(*args, **kwargs, stdout=self.proc_stdout, stderr=self.proc_stderr)

        # Start a thread to handle the stderr output
        stderr_thread = threading.Thread(
            target=self._internal_handler, name="SubProccessOutCheck._internal_handler", daemon=True
        )
        stderr_thread.start()

        try:
            proc.wait(self.timeout)
        except subprocess.TimeoutExpired:
            # ensure child does not keep the pipe open forever
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                # Extra check
                proc.wait(5)
            except Exception:
                try:
                    # Double extra check
                    proc.kill()
                except Exception:
                    pass
            raise
        finally:
            # ALWAYS close the write end so the reader thread can see EOF and exit
            try:
                os.close(self.std_stream_write)
            except OSError:
                pass
            # Join briefly (daemon=True means shutdown won't hang even if join fails)
            stderr_thread.join(timeout=2)

        if self.check and proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, args, output="Run subprocess process failed!")
        elif not self.check and self.proc_exeption:
            raise self.proc_exeption

        return proc


def get_ccache_info(
    cmd_flags: set[BuildCmdFlags], platform: BuildPlatforms, build_engine: BuildEngine
) -> Optional[str]:

    if BuildCmdFlags.UNOFFICIAL not in cmd_flags:
        log_info("get_ccache_info: Build is not UNOFFICIAL")
        return None

    # mb: this is quite wrong because is confusing the build platform, with the host platform
    # but we will fix it later, for now I am just moving the code around
    if platform.is_windows and build_engine.is_ninja:
        pass
    elif platform.is_macos and build_engine.is_ninja:
        pass
    elif platform.is_linux:
        pass
    else:
        log_info(f"get_ccache_info: not supported on platform {platform} and engine {build_engine}")
        return None

    ccache_bin = os.getenv(SIXIT_CCACHE_BIN)
    if not ccache_bin:
        print(f"get_ccache_info: {SIXIT_CCACHE_BIN} is not set")
        return None
    if not Path(ccache_bin).exists():
        print(f"get_ccache_info: Path {ccache_bin} does not exist")
        return None
    return Path(ccache_bin).as_posix()


def get_llvm_info(platform: BuildPlatforms):
    if platform.is_windows:
        path_str = "C:/Program Files/LLVM/bin"
        if Path(path_str).exists():
            log_info(f"get_llvm_info: True, {path_str}")
            return True, Path(path_str).as_posix()
        path_str = os.getenv(SIXIT_LLVM_PATH)
        if not path_str:
            log_info(f"get_llvm_info: {SIXIT_LLVM_PATH} is not set")
            return False, ""
        if not Path(path_str).exists():
            log_info(f"get_llvm_info: False, {path_str}")
            return False, ""
        log_info(f"get_llvm_info: True, {path_str}")
        return True, Path(path_str).as_posix()
    return False, ""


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
