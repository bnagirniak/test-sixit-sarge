# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import platform
import subprocess
import os
import re
import plistlib

from pathlib import Path
from typing import Iterable, List
from time import time, sleep
import common.utils.smart_json as json
from common.types.enums import BuildArch, BuildPlatforms
from common.types.string_config_type import ConfigurationType
from common.types.exceptions import TestError
from common.utils.log import log_debug, log_error, log_info, log_warning, check_earth_to_sarge_msg
from common.utils.system import (
    PlatformInfo,
    SubProccessOutCheck,
    supports_android_emulator_tests,
    supports_macos_rosseta_x86_64,
    use_err_to_stdout_for_platform,
)

from helpers.tests.unit_test_info import UnitTestInfo

# defines unit test run timeout in seconds
UT_START_TIMEOUT_SEC = 30
UT_RUN_TIMEOUT_SEC = 300


def get_test_reference_files(path: Path):
    """
    Gets list of reference files in current 'path'
    Will return list of absolute paths
    """
    reference_files: List[str] = []

    # Define the file extensions to exclude (C/C++/C#/Python/ObjC files)
    exclude_extensions = [
        ".c",
        ".h",
        ".hpp",
        ".hxx",
        ".cpp",
        ".cxx",
        "*.cs",
        ".m",
        ".mm",
        ".DS_Store",
        "exe",
        "sixit-test.json",
    ]

    # Walk through the directory and its subdirectories
    for root, _, files in os.walk(path):
        for filename in files:
            # Check if the file extension is in the exclude list
            if any(filename.endswith(ext) for ext in exclude_extensions):
                continue
            # Get the absolute path of the file
            reference_files.append(os.path.abspath(os.path.join(root, filename)))

    return reference_files


# Provides unit test running mechanism
class UnitTestRunner:

    # Runs UT executables in Android simulators as application bundles
    class __AndroidSimulatorTestExecutor:
        def __init__(self, arch: BuildArch):
            self._abi = "x86_64" if arch.is_x86_64 else "arm64-v8a"
            self._is_win_host = True if platform.system().lower() == "windows" else False
            self._exe_ext = ".exe" if self._is_win_host else ""
            self._bat_ext = ".bat" if self._is_win_host else ""
            self._emulator_id = None
            self._emulator_process = None
            self._emulator_name = f"sixit_unit_test_{self._abi}"

            self._setup()
            # Check installer service
            if not self._check_install_service(180):
                log_info("Installer service not ready, awaiting installer service...")
                if not self._check_install_service(700):
                    log_info("Install package service wasnt started at emulator startup. Perform cleanup")
                    self._cleanup_env()
                    raise TestError("Failed to start test suite due to issues with emulator.")

        def __del__(self):
            self._cleanup_env()

        @staticmethod
        def _safe_check_call(args, error: str = "", ok_msg: str = ""):
            """Wraps check call try/catch block"""
            try:
                subprocess.check_call(args)
                if ok_msg:
                    log_info(f"{ok_msg}")
            except subprocess.CalledProcessError as e:
                if error:
                    log_error(f"{error}: {e}")

        def kill_qemu_process(self):
            """Try to kill qemu if its still running"""
            try:
                # Find and kill the QEMU process in one-liner
                subprocess.check_call("ps -aux | grep '[q]emu' | awk '{print $2}' | xargs kill -9", shell=True)
                log_debug("QEMU process killed")
            except subprocess.CalledProcessError as e:
                log_debug(f"No QEMU process found or an error occurred while killing: {e}")
            except Exception as e:
                log_debug("QEMU killing error: {e}")

        def _setup(self):
            # Same Emulator image will be reused for multiple run
            # Otherwise startup time will increase up to 5 mins... Oo
            try:
                subprocess.check_call([f"adb{self._exe_ext}", "start-server"])
            except subprocess.CalledProcessError as e:
                raise TestError(f"Failed to start adb server: {e}")
            self._emulator_name = f"sixit_unit_test_{self._abi}"

            start_time = time()

            self._try_create_emulator()

            # Run emulator
            command = f"emulator{self._exe_ext} @{self._emulator_name} -cache-size 1000 -accel on -no-boot-anim -no-skin  -no-audio -no-window -skip-adb-auth -writable-system -no-snapshot-load -no-snapshot-save -no-sim {'' if self._is_win_host else '-no-qt'}"
            log_info(f"Launch emulator '{self._emulator_name}: {command}'")
            self._emulator_process = subprocess.Popen(
                command, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )

            self._emulator_id = self._get_emulator_id_by_name(self._emulator_name, 90)
            if self._emulator_id is None:
                raise TestError(
                    f"Cannot identify emulator id for emulator name '{self._emulator_name}'. Device is still non booted, {int(time()-start_time)} seconds elapsed!!!"
                )

            if not self._is_emulator_ready(self._emulator_id, 400):
                raise TestError(f"Emulator didnt start in 300 sec. Failed to run unit tests")

            log_info(f"Android emulator {self._emulator_name} booted in {int(time()-start_time)} seconds")

        def _try_create_emulator(self):
            """
            Creates emulator if not present. If present reuse old one
            """
            # At first check emulator image presence in system
            output = None
            try:
                output = subprocess.check_output([f"avdmanager{self._bat_ext}", "list", "avd"]).decode("utf-8")
                for line in output.splitlines():
                    if f"Name: {self._emulator_name}" in line:
                        log_debug(f"\n\nEmulator image '{self._emulator_name}' is available in system")
                        return
            except:
                pass

            # Lets create new one image
            log_debug(f"\n\nCreating new android emulator image '{self._emulator_name}'")
            try:
                subprocess.check_call(
                    [
                        f"avdmanager{self._bat_ext}",
                        "create",
                        "avd",
                        "--force",
                        "--name",
                        self._emulator_name,
                        "--abi",
                        f"google_apis/{self._abi}",
                        "--package",
                        f"system-images;android-34;google_apis;{self._abi}",
                        "--device",
                        "pixel",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except subprocess.CalledProcessError as e:
                raise TestError(f"Failed to create emulator {self._emulator_name} for Android tests: {e}")
            self._check_avd_image_readyness()

        def _check_avd_image_readyness(self, timeout_sec=60):
            """
            Cheks that avd image is ready to use
            """
            start_time = time()
            while (time() - start_time) < timeout_sec:
                try:
                    output = subprocess.check_output([f"avdmanager{self._bat_ext}", "list", "avd"]).decode("utf-8")
                    if self._emulator_name in output:
                        return
                except subprocess.CalledProcessError as e:
                    log_warning(f"Failed to list of emulators for Android: {e}")
                sleep(2)
            raise TestError(f"Cannot found avd image '{self._emulator_name}'")

        def _clear_logcat(self):
            """
            Clears logcat from all messages
            """
            self._safe_check_call(
                [f"adb{self._exe_ext}", "logcat", "-c"], f"Failed to clear logcat for emulator {self._emulator_name}"
            )

        def _fetch_wrapper_logcat_info(self):
            """
            Fetch existing logcat records for wrapper application, can be used to get only
            messages which has certain search word pattern
            """
            try:
                output = subprocess.check_output(
                    [f"adb{self._exe_ext}", "logcat", "-d", "-s", "android_unit_test_wrapper"]
                ).decode("utf-8")
                return output
            except subprocess.CalledProcessError:
                pass
            return ""

        def _wait_wrapper_logcat_info(self, search_word, timeout_sec) -> bool:
            """
            Fetch existing logcat records for wrapper application, can be used to get only
            messages which has certain search word pattern
            """
            start_time = time()
            while (time() - start_time) < timeout_sec:
                output = self._fetch_wrapper_logcat_info()
                if search_word in output:
                    return True
                sleep(1)
            return False

        def _wait_wrapper_logcat_info_or_pid(self, search_word: str, test_name: str, timeout_sec: float) -> bool:
            """
            Fetch existing logcat records for wrapper application, can be used to get only
            messages which has certain search word pattern
            """

            start_time = time()
            while (time() - start_time) < timeout_sec:

                output = self._fetch_wrapper_logcat_info()
                if search_word in output:
                    return True

                pid = subprocess.run(
                    [f"adb{self._exe_ext}", "shell", "pidof", f"com.sixit.{test_name}"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if pid.returncode != 0:
                    return True

                sleep(1)
            return False

        def _is_emulator_ready(self, emulator_id, timeout_sec=100):
            """
            Checks is emulator ready or not, it takes about ~50 sec on prepared image
            NOTE: if emulator image was created first time awaiting time will be about 4-6 MINUTES!!!
            """
            start_time = time()
            while (time() - start_time) < timeout_sec:
                sleep(3)
                devices = self._get_devices_list()
                if devices is None:
                    continue
                for device_info in devices:
                    if device_info.startswith(emulator_id) and device_info.endswith("device"):
                        return True
            return False

        def _cleanup_env(self):
            """
            Destroys emulators
            """
            if self._emulator_id is None:
                # _" + str(int(time()))
                self._emulator_name = f"sixit_unit_test_{self._abi}"
                self._emulator_id = self._get_emulator_id_by_name(self._emulator_name)
            if self._emulator_id is not None:
                self._safe_check_call(
                    [f"adb{self._exe_ext}", "-s", self._emulator_id, "emu", "kill"],
                    f"Failed to stop Android emulator {self._emulator_name}",
                )

            self._emulator_id = None
            # Delete emulator image from system
            if self._emulator_name and len(self._emulator_name):
                try:
                    subprocess.check_call(
                        [f"avdmanager{self._bat_ext}", "delete", "avd", "-n", self._emulator_name],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                except subprocess.CalledProcessError as e:
                    log_warning(f"Failed cleanup environment for testing {e}")
                    pass
            self._emulator_name = ""
            self._emulator_id = None
            self._emulator_process = None
            self._safe_check_call(
                [f"adb{self._exe_ext}", "kill-server"], "Failed to stop adb server", "Cleanup environment for testing"
            )
            self.kill_qemu_process()

        def _get_emulator_id_by_name(self, expected_name, timeout_sec=10):
            """
            Gets emulator id by its name, return None if not found
            """
            start_time = time()
            output = None
            while (time() - start_time) < timeout_sec:
                output = self._get_devices_list()
                if output is not None:
                    break
                sleep(2)
                continue

            if output is None:
                log_warning(f"Command 'adb devices' returns nothing about {timeout_sec} seconds")
                return None
            else:
                log_debug(f"Command 'adb devices' provides following output:\n{output}\n")

            # For each emulator id check if its name fits expected one
            for line in output:
                if line == "":
                    continue
                emulator_id = line.split()[0]
                try:
                    output = subprocess.check_output(
                        [f"adb{self._exe_ext}", "-s", emulator_id, "emu", "avd", "name"]
                    ).decode("utf-8")
                    if not output or output.splitlines()[0] == expected_name:
                        return emulator_id
                except subprocess.CalledProcessError as e:
                    log_warning(f"Failed to get emulator name '{expected_name}' by id '{emulator_id}': {e}")
                    continue
            return None

        def _get_devices_list(self):
            """
            Get list of all available devices
            """
            try:
                output = subprocess.check_output([f"adb{self._exe_ext}", "devices"]).decode("utf-8")
            except subprocess.CalledProcessError as e:
                raise TestError(f"Failed to list of emulators for Android: {e}")
            result = output.splitlines()
            if len(result) > 2:
                return result[1:-1]
            return None

        def _install_apk(self, test_name, apk_path, install_service_available):
            """
            Installs package, also checks if installpackage service is run
            In case install service is not run it will await it
            """
            try:
                self._uninstall_test(test_name)
                self._copy_test_apk(apk_path)
                try:
                    output: str = subprocess.check_output(
                        [
                            f"adb{self._exe_ext}",
                            "shell",
                            "pm",
                            "install",
                            "-r",
                            "-g",
                            f"/data/local/tmp/{test_name}.apk",
                        ],
                        stderr=subprocess.STDOUT,
                    ).decode("utf-8")
                except Exception:
                    output = ""
                    pass
                if "Success" in output and install_service_available:
                    log_info(f"Installed successfully test apk for {test_name}")
                    return True
                elif not install_service_available:
                    # await when service is up...
                    start_time = time()
                    while (time() - start_time) < 200:
                        if self._check_install_service():
                            log_warning(f"com.android.packageinstaller restarted: {time()-start_time:6.2f}s")
                            return True
                        sleep(1)
                        continue
                    raise TestError("com.android.packageinstaller was not restarted in time (180sec)")
            except Exception:
                pass
            raise TestError("Cannot install apk file on emulator")

        def _install_test_app_bundle(self, apk_path: Path, test_name: str):
            """
            Creates application bundle for unit test binary
            """

            # During regular testing found that packageinstaller service is not stable on emulator
            # that's why we don't use 'adb install apk_file' since in case installer service died we are not able to
            # install anything on emulator from outside.
            # The problem becomes more critical since we cannot rerun this service.
            # As workaroud we will install-uninstall package to restart servece from inside emulator.
            if not self._check_install_service():
                log_warning("Install service is dead and requires restart...")
                self._install_apk(test_name, apk_path, False)
            error = ""
            try:
                if self._install_apk(test_name, apk_path, True):
                    return
            except Exception as e:
                error = f"{e}"
                pass
            raise TestError(f"Failed to install package due to {error}")

        def _check_install_service(self, timeout_sec=1):
            """
            Checks is install package service is available
            """
            start_time = time()
            while (time() - start_time) < timeout_sec:
                try:
                    output = subprocess.check_output([f"adb{self._exe_ext}", "shell", "ps"]).decode("utf-8")
                    if "com.google.android.packageinstaller" in output:
                        return True
                except subprocess.CalledProcessError:
                    pass
                sleep(1)
            return False

        def _launch_test_apk(self, test_name):
            """
            Starts test application on emulator
            """

            output = ""
            try:
                output = subprocess.check_output(
                    [
                        f"adb{self._exe_ext}",
                        "shell",
                        "am",
                        "start",
                        "-n",
                        f"com.sixit.{test_name}/android.app.NativeActivity",
                        "-a",
                        "android.intent.action.MAIN",
                        "-c",
                        "android.intent.category.LAUNCHER",
                    ]
                ).decode("utf-8")
                if self._wait_wrapper_logcat_info("ANativeActivity_onCreate", UT_START_TIMEOUT_SEC):
                    log_info(f"Test {test_name}.apk started inside emulator")
                    return
            except subprocess.CalledProcessError:
                pass
            raise TestError(f"Failed to start {test_name} with error:\n {output}")

        def _copy_test_apk(self, apk_path):
            """
            Copies test bundle to device tmp
            """
            output = subprocess.check_output(
                [f"adb{self._exe_ext}", "push", apk_path.as_posix(), "/data/local/tmp/"], stderr=subprocess.STDOUT
            ).decode("utf-8")
            if "1 file pushed" in output:
                return
            raise TestError(f"Cannot copy {apk_path.as_posix()} to device!")

        def _uninstall_test(self, test_name):
            """
            Uninstall test bundle from device
            """
            try:
                subprocess.check_output(
                    [f"adb{self._exe_ext}", "uninstall", f"com.sixit.{test_name}"], stderr=subprocess.STDOUT
                )
            except Exception:
                pass
            try:
                subprocess.check_output(
                    [f"adb{self._exe_ext}", "shell", "rm", f"/data/local/tmp/{test_name}.apk"], stderr=subprocess.STDOUT
                )
            except Exception:
                pass

        def is_ready(self):
            """Check if install service is ready"""
            if not self._emulator_id:
                log_error("Failed to execute Android tests, either emulator or install service are not ready")
                return False
            return True

        def run_test(self, test_info: UnitTestInfo):
            """
            Executes test binary as application in Android device emulator
            """
            bin_name = test_info.get_bin_name()
            test_name = bin_name.replace("-", "_")
            apk_path = test_info.build_dir / f"test/{test_name}/{test_name}.apk"

            if self._emulator_id is None:
                # TBD: Need to raise an error here in future but for now jjst return
                # so that tests will not affect build if test setup is failed
                log_error(f"Failed to execute test {test_name}, simulator '{self._emulator_name}' is not ready")
                return

            self._clear_logcat()
            self._install_test_app_bundle(apk_path, test_name)
            self._launch_test_apk(test_name)

            result = False
            finish = self._wait_wrapper_logcat_info_or_pid("UT_RESULT", test_name, UT_RUN_TIMEOUT_SEC)
            if not finish:
                log_error(f"Test {test_name} exited by timeout ({UT_RUN_TIMEOUT_SEC} sec)")

            log_output = self._fetch_wrapper_logcat_info()
            for line in log_output.splitlines():
                if "android_unit_test_wrapper: " not in line:
                    continue
                log_line = line.split("android_unit_test_wrapper: ")[1]
                check_earth_to_sarge_msg(log_line)
                if "UT_ERROR" in log_line:
                    log_error(log_line)
                elif "UT_RESULT: PASS" in log_line:
                    result = True
                elif "UT_RESULT: FAIL" in log_line or "ANativeActivity_onCreate" in log_line:
                    pass
                else:
                    print(log_line)

            self._uninstall_test(test_name)
            self._clear_logcat()

            if not result:
                raise Exception

    # Runs UT executables in iOS simulators as application bundles

    class __IosSimulatorTestExecutor:
        def __init__(self, config):
            self._config = config
            # Get the list of devices
            try:
                output = subprocess.check_output(["xcrun", "simctl", "list", "devices", "-j"]).decode("utf-8")
            except subprocess.CalledProcessError as e:
                raise Exception(f"Initialize IosSimulator, Failed to list devices: {e}")
            # Parse the JSON output
            try:
                device_data = json.loads(output)
            except json.JSONDecodeError as e:
                raise Exception(f"Initialize IosSimulator, Error parsing JSON output from xcrun, parser error - {e}")
            log_debug("Got available devices for tests.", component_name="IosSimulatorTestExecutor")
            is_booted = False
            # Find an available iPhone 13
            self.target_device: str = ""
            # Find an available iPhone 13
            for sim_info in device_data["devices"].values():
                for device_info in sim_info:
                    if (
                        "iPhone 13" == device_info.get("name", "")
                        and device_info.get("isAvailable", False)
                        and device_info.get("udid", "") != ""
                    ):
                        self.target_device = device_info.get("udid", "")
                        is_booted = device_info.get("state", "Shutdown") == "Booted"
                        break
                if self.target_device != "":
                    break

            # Check if a target device was found
            if self.target_device == "":
                raise Exception("Initialize TargetDevice for IosSimulator, No available iPhone 13 simulator found.")
            log_debug(f"Found iPhone device simulator: {self.target_device}", component_name="IosSimulatorTestExecutor")

            # Boot the device
            if not is_booted:
                try:
                    subprocess.check_call(["xcrun", "simctl", "boot", self.target_device])
                except subprocess.CalledProcessError as e:
                    raise Exception(f"Failed to boot device for for IOS tests due to {e}")
            log_debug(
                f"iPhone device simulator {self.target_device} is loaded", component_name="IosSimulatorTestExecutor"
            )

        def _get_application_bundle_info(self, exec: Path):
            """
            Gets info about ios app bundle
            """
            orig_plist = Path(exec).with_suffix(".plist")
            bundle_id = ""
            try:
                # Open the .plist file for reading
                with orig_plist.open("rb") as plist_file:
                    plist_data = plistlib.load(plist_file)
                    bundle_id = plist_data.get("CFBundleIdentifier", "")
            except Exception as e:
                raise Exception(f"Failed to get bundle id from {exec} during test run, error: {e}")

            bundle_dir = Path(exec).with_suffix("").with_name(exec.stem + ".app")
            log_debug(f"Test AppBundle prepared: {bundle_dir}", component_name="IosSimulatorTestExecutor")
            return (bundle_dir, bundle_id)

        def __del__(self):
            if self.target_device == "":
                return
            try:
                subprocess.check_call(["xcrun", "simctl", "shutdown", self.target_device])
                log_debug(f"iPhone device simulator {self.target_device} shutdown")
            except subprocess.CalledProcessError as e:
                log_error(f"Failed to shutdown iOS simulator device after tests run: {e}")

        def is_ready(self):
            """Check if target device is ready"""
            if self.target_device == "":
                log_error(
                    f"Failed to execute ios tests, simulator is not ready", component_name="IosSimulatorTestExecutor"
                )
                return False
            return True

        def run_test(self, test_info: UnitTestInfo):
            """
            Executes test binary as application in iOS simulator
            """
            bin_name = test_info.get_bin_name()
            exec = test_info.build_dir / f"test/{self._config.value.capitalize()}/{bin_name}/{bin_name}"

            # Get app bundle info
            bundle_dir, bundle_id = self._get_application_bundle_info(exec)

            # Install the app into the booted device
            try:
                subprocess.check_call(
                    ["xcrun", "simctl", "install", self.target_device, str(bundle_dir)],
                    timeout=60,
                )
            except subprocess.CalledProcessError as e:
                raise Exception(f"Failed to install app ({bin_name}) into sim: {e}")

            log_debug("Test bundle {bin_name} is running...")

            def _find_error(line):
                # Define a regex pattern to match LEST error messages
                # Example: `/test/../complex_test.cpp:122: failed: true1: false for false`
                error_pattern = re.compile(r"^(\S+:\d+:\s+failed:.+)$", re.MULTILINE)
                # Use findall to extract error messages from the output
                error_messages = error_pattern.findall(line)

                # If error messages are present, print them and raise an exception
                if error_messages:
                    for message in error_messages:
                        log_info(message)
                    raise Exception

                # Run the app and store the output

            SubProccessOutCheck(
                [check_earth_to_sarge_msg, _find_error],
                err_to_stdout=use_err_to_stdout_for_platform(test_info.platform),
                check=False,
                timeout=UT_RUN_TIMEOUT_SEC,
            ).run(
                ["xcrun", "simctl", "launch", "--console-pty", self.target_device, bundle_id], text=True
            )  # Ensure the output is treated as text

    # Simply runs UT executables

    class __BinaryTestExecutor:
        def __init__(self, config: ConfigurationType):
            self._config = config

        def is_ready(self):
            """For binary runner we are always ready"""
            return True

        def get_fixed_relative_paths(self, test_dir: Path, cmd_param: str) -> List[str]:

            result = []
            for each in cmd_param.split():
                if (test_dir / each).exists():
                    result.append(str((test_dir / each).absolute().resolve()))
                else:
                    result.append(each)

            return result

        def run_test(self, test_info: UnitTestInfo):
            """
            Executes test binary as subprocess
            """
            # we want to run some target binary with different parameters from cfg file
            exec_cmd = Path()
            cwd = Path()
            config_type_folder = ""
            if test_info.platform in [BuildPlatforms.WINDOWS, BuildPlatforms.MACOS, BuildPlatforms.IOS]:
                config_type_folder = f"{self._config.value.capitalize()}"

            if test_info.is_executable:
                exec_cmd = cwd = test_info.bin_dir
                exec_cmd = exec_cmd / test_info.target
            # when cpp was compiled and just need to be executed
            else:
                exec_cmd = test_info.build_dir / f"test/{config_type_folder}"
                exec_cmd = cwd = exec_cmd / test_info.get_bin_name()
                exec_cmd = exec_cmd / test_info.get_bin_name()

            # when testing a .dll we need to add it to the PATH
            env = os.environ.copy()
            if test_info.platform.is_windows:
                exec_cmd = exec_cmd.with_suffix(".exe")
                env["PATH"] = f"{str(test_info.bin_dir)};{env['PATH']}"
            elif test_info.platform.is_macos:
                env["DYLD_LIBRARY_PATH"] = f"{str(test_info.lib_dir)}:{env.get('DYLD_LIBRARY_PATH', '')}"
            elif test_info.platform.is_linux:
                env["LD_LIBRARY_PATH"] = f"{str(test_info.lib_dir)}:{env.get('LD_LIBRARY_PATH', '')}"

            if len(test_info.cmd_parameters):
                for parameters in test_info.cmd_parameters:
                    parms = self.get_fixed_relative_paths(test_info.test_dir, parameters)
                    log_info(f"Execute test for {exec_cmd.stem} with parameters '{parms}'")
                    SubProccessOutCheck(
                        [check_earth_to_sarge_msg],
                        err_to_stdout=use_err_to_stdout_for_platform(test_info.platform),
                        timeout=UT_RUN_TIMEOUT_SEC,
                    ).run(args=[exec_cmd.absolute().as_posix()] + parms, cwd=cwd, env=env, text=True)
            else:
                SubProccessOutCheck(
                    [check_earth_to_sarge_msg],
                    err_to_stdout=use_err_to_stdout_for_platform(test_info.platform),
                    timeout=UT_RUN_TIMEOUT_SEC,
                ).run(args=[exec_cmd.absolute().as_posix()], cwd=cwd, env=env, text=True)

    # Runs UT as JS executables in NodeJS

    class __EmscriptenTestExecutor:
        def __init__(self, config: ConfigurationType):
            self._config = config

        def is_ready(self):
            """For binary runner we are always ready"""
            return True

        @staticmethod
        def is_supported():
            """Check if Node.js is found with required version to support tests"""
            # mb TODO: Implement this
            return True

        def get_fixed_relative_paths(self, test_dir: Path, cmd_param: str) -> List[str]:

            result = []
            for each in cmd_param.split():
                if (test_dir / each).exists():
                    result.append(str((test_dir / each).absolute().resolve()))
                else:
                    result.append(each)

            return result

        def run_test(self, test_info: UnitTestInfo):
            """
            Executes test binary as subprocess
            """

            # we want to run some target binary with different parameters from cfg file
            exec_cmd = Path()
            cwd = Path()
            config_type_folder = ""

            if test_info.is_executable:
                exec_cmd = cwd = test_info.bin_dir
                exec_cmd /= test_info.target
            # when cpp was compiled and just need to be executed
            else:
                exec_cmd = test_info.build_dir / f"test/{config_type_folder}"
                exec_cmd /= test_info.get_bin_name()
                cwd = exec_cmd
                exec_cmd /= test_info.get_bin_name()

            exec_cmd = exec_cmd.with_suffix(".js")

            # when testing a .dll we  need to add it to the PATH
            env = os.environ.copy()
            node_cmd = ["node", exec_cmd.absolute().as_posix()]
            for parameters in test_info.cmd_parameters:
                node_cmd += self.get_fixed_relative_paths(test_info.test_dir, parameters)

            log_info(f"Execute test for {exec_cmd.stem}: {node_cmd}")
            SubProccessOutCheck(
                [check_earth_to_sarge_msg],
                err_to_stdout=use_err_to_stdout_for_platform(test_info.platform),
                timeout=UT_RUN_TIMEOUT_SEC,
            ).run(args=node_cmd, cwd=cwd, env=env)

    def __init__(self, platform: PlatformInfo, executor):
        # Stores active build settings
        self._platform_info = platform
        self._test_executor = executor

    @staticmethod
    def create_test_runner(platform: PlatformInfo, config: ConfigurationType):
        """
        Creates a test runner based on the platform
        """
        _test_executor = None

        if platform.is_native:
            log_info("Tests will run in the native platform")
            _test_executor = UnitTestRunner.__BinaryTestExecutor(config)
        elif platform.platform.is_ios:
            log_info("Tests will run in ios simulator")
            _test_executor = UnitTestRunner.__IosSimulatorTestExecutor(config)
        elif platform.platform.is_android and platform.is_simulator_config and supports_android_emulator_tests():
            log_info("Tests will run in android simulator")
            _test_executor = UnitTestRunner.__AndroidSimulatorTestExecutor(platform.architecture)
        elif platform.platform.is_emscripten and UnitTestRunner.__EmscriptenTestExecutor.is_supported():
            log_info("Tests will run in emscripten node.js")
            _test_executor = UnitTestRunner.__EmscriptenTestExecutor(config)
        elif platform.platform.is_macos and platform.architecture.is_x86_64 and supports_macos_rosseta_x86_64():
            log_info("Tests will run in native rosseta emulator")
            _test_executor = UnitTestRunner.__BinaryTestExecutor(config)

        return UnitTestRunner(platform, _test_executor) if _test_executor else None

    def run_tests(self, all_tests: Iterable[UnitTestInfo]):
        """
        Runs all unit tests and count stat info
        """
        total_count = 0
        fails = 0
        if self._test_executor.is_ready():
            for test_info in all_tests:
                total_count += 1
                start = time()
                try:
                    log_info(f"Running {test_info.get_bin_name():40}")
                    self._test_executor.run_test(test_info)
                    log_info(f"                                           Total {time()-start:6.2f}s  Ok")
                except subprocess.TimeoutExpired:
                    fails += 1
                    log_error(
                        f"Test {test_info.get_bin_name()} failed due to expired execution time frame ({UT_RUN_TIMEOUT_SEC} sec)"
                    )
                except Exception as e:
                    fails += 1
                    log_error(f"{e}\n                                           Total {time()-start:6.2f}s  Failed")
        else:
            log_warning("Issues with test run environment, skip unit test running!")

        return (total_count, total_count - fails, fails)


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
