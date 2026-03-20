# Copyright (C) 2024-2026 Six Impossible Things Before Breakfast Limited.
# This file is licensed under The 3-Clause BSD License, with full text available at the end of the file.
# Contributors: Oleksii Zeidel, Bogdan Nagirniak, Marcos Bracco

import importlib.util
import inspect
import pkgutil
import sys
from pathlib import Path
from typing import Iterator


from common.interfaces.plugin_interface import PluginInterface
from common.interfaces.initialization_singleton import InitializationSingleton
from common.vars import SARGE_PLUGINS_DIR
from common.utils.log import log_error, log_warning
from common.types.exceptions import PluginAccessIssue


class PluginsAccessor(InitializationSingleton):
    """
    Singleton class to manage plugin information.

    This class loads plugin information and provides methods to access plugin descriptors.
    It ensures that only a single instance of the class exists (Singleton pattern).
    """

    def _initialize(self):
        """
        Initialize the PluginsAccessor instance.
        This method loads the plugins and stores them in the _info dictionary.
        """
        self._info = {}
        for key, value in self._load_plugins().items():
            if key not in self._info:
                self._info[key] = value

    def iter_plugins(self) -> Iterator[tuple]:
        """Returns an iterator over (key, value) pairs of loaded plugins."""
        return iter(self._info.items())

    def get_plugin_descriptor(self, name: str):
        """
        Get the plugin descriptor for a given plugin name.

        Args:
            name (str): The name of the plugin.
        Returns:
            PluginDescriptionInfo: The descriptor for the specified plugin.
        Raises:
            PluginAccessIssue: If the specified plugin is not found.
        """
        descriptor = None
        for key, value in self._info.items():
            if name == key:
                descriptor = value
                break
        if not descriptor:
            raise PluginAccessIssue(
                f"Failed to create plugin '{name}' since it's missing. "
                f"Available plugins: {'; '.join(self._info.keys())}"
            )
        return descriptor

    @staticmethod
    def _load_plugins(folder: Path = SARGE_PLUGINS_DIR):
        """
        Find all plugins implementations (PluginInterface) in Python files within a given folder.
        If Python file is found we will load it as a module and check if it contains any implementation of
        PluginInterface. Discovered PluginInterface types will be stored in result with their official name

        Args:
            folder (Path): The folder to search for Python files.
                           By default points to sarge/plugins directory.

        Returns:
            Dict[str, Type[Any]]: A dictionary where keys are plugins 'names' and values are class types.
        """
        implementations = {}

        def load_module(module_dir: Path):
            for module_info in pkgutil.iter_modules([module_dir.absolute().as_posix()]):
                if module_info.ispkg:
                    implementations.update(PluginsAccessor()._load_plugins(module_dir / module_info.name))
                    continue
                module_name = module_info.name
                module_path = module_dir / f"{module_name}.py"
                is_module_loaded = module_name in sys.modules
                if not is_module_loaded:
                    spec = importlib.util.spec_from_file_location(module_name, module_path)
                    if not spec or not spec.loader:
                        log_warning(
                            f"Cannot get module {'spec.loader' if spec else 'spec'} for {module_name} with "
                            f"path {module_path.as_posix()}",
                            component_name="load_plugins",
                        )
                        continue
                    module = importlib.util.module_from_spec(spec)
                    try:
                        spec.loader.exec_module(module)
                    except Exception as e:
                        log_warning(
                            f"Failed to load module {module_name} with path {module_path.as_posix()}. Error: {e}",
                            component_name="load_plugins",
                        )
                        continue
                else:
                    module = sys.modules[module_name]
                # Inspect the module for classes
                for class_name, obj in inspect.getmembers(module, inspect.isclass):
                    if obj.__module__ == module.__name__ and issubclass(obj, PluginInterface):
                        if obj.name():
                            if (
                                module_path.parent.stem != obj.descriptor().plugin_constructor().type().value
                                and module_path.parent.stem[:-1] != obj.descriptor().plugin_constructor().type().value
                            ):
                                log_error(
                                    f'Plugin "{module_name}" is located "{module_path.parent.stem}" in and should be '
                                    f'located in "{obj.descriptor().plugin_constructor().type().value}" '
                                    f"plugins (sub)directory,"
                                )
                            implementations[obj.name()] = obj.descriptor()
                        else:
                            log_warning(
                                f"Class '{class_name}' from '{module_path}' doesnt have valid plugin config with name",
                                component_name="load_plugins",
                            )
                # Unload module if it wasnt loaded originally
                if not is_module_loaded:
                    # Safely remove the module if it exists
                    sys.modules.pop(module_name, None)

        # Iterate over all modules in the folder, if module is loaded dont load just verify it
        # if module is not loaded we load it check internals and unload it
        load_module(folder)
        for subdir in folder.iterdir():
            if not subdir.is_dir():
                continue
            load_module(subdir)
        return implementations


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
