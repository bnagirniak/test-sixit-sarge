# Guidelines Meta-Plugin

This document describes the concept, purpose, and configuration rules for **meta-plugins** within the **sarge guidelines** system.

## Overview

In addition to regular `plugins`, the guideline system now supports **meta-plugins**. A meta-plugin is a special type of plugin that:

* Is defined as a Python class in its own file.
* Requires both **code** and **configuration** (stored in `sarge.json`) to be instantiated.
* Can be instantiated **multiple times**, each time with different configuration and a unique plugin name.
* Once instantiated, meta-plugin is indistinguishable from normal plugins and participate in all guideline plugin mechanics (including signed overrides).

## Configuration in `sarge.json`

Each meta-plugin is declared in the `meta-plugins` array inside the guideline plugin configuration block. Each meta-plugin configuration block defining:

* `plugin`: Unique plugin name
* `file-path`: Python file containing the class
* `class-name`: Class implementing the meta-plugin
* `plugin-config`: Configuration dictionary passed to the plugin instance

## Meta-Plugin definition

A meta-plugin is defined as a subclass of `MetaPluginInterface` and should override `validate()` method.

As a parent class `MetaPluginInterface` provides:

* Property `self.plugin_config`: Configuration dictionary passed to the plugin instance
* Method `self.raise_error()`: Returns `MetaPluginInterface.Violation` object

## Example Implementation

### Python Code

```
from common.interfaces.guideline.meta_plugin_interface import MetaPluginInterface

class TestPlugin(MetaPluginInterface):
    def validate(self, data: MetaPluginInterface.ValidateData):
        restricted_words = self.plugin_config["restricted-words"]
        for line_num, line in enumerate(data.modified_lines):
            if any(word in line.split() for word in restricted_words):
                yield self.raise_error(f"Don't use {restricted_words}", line_num)
```

### Corresponding `sarge.json` Configuration

```
{
    "plugin": "guideline-checker",
    "plugin-config": {
        "meta-plugins": [
            {
                "plugin": "TestDontUse-pragma",
                "file-path": "{SARGE_PROJECT_PATH}/test_plugin.py",
                "class-name": "TestPlugin",
                "plugin-config": {
                    "restricted-words": ["#pragma"]
                }
            },
            {
                "plugin": "TestDontUse-union-goto",
                "file-path": "{SARGE_PROJECT_PATH}/test_plugin.py",
                "class-name": "TestPlugin",
                "plugin-config": {
                    "restricted-words": ["union", "goto"]
                }
            }
        ]
    }
}
```
