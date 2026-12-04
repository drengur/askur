"""
Using environment var tables for configuration settingsfor data folder path.
To override the default path, set the ASKUR_DATA_FOLDER environment variable
to your desired path before the first build or search (the config file
is read lazily, on first use).
"""

import os
from functools import cache
from pathlib import Path


@cache
def load_config() -> "Config":
    """Load config.env into os.environ once, on first use.

    Importing askur has no side effects; anything that needs a setting
    calls this (or data_folder()) first. Environment variables that are
    already set take precedence over the file.
    """
    return Config()


def data_folder() -> str:
    """The folder where collections are stored (ASKUR_DATA_FOLDER)."""
    load_config()
    return os.environ["ASKUR_DATA_FOLDER"]


class Config:
    def __init__(self):
        self.env_variables: dict[str, str] = {}
        self.config_env_file: str = ""
        self.load_from_env_file()

    def __str__(self) -> str:
        output = "\nCurrent configuration variables:\n"
        output += f"Config file: {self.config_env_file}\n"
        output += "-" * 50 + "\n"
        for key, value in self.env_variables.items():
            if os.environ.get(key) is not None:
                output += f"{key}: {os.environ[key]}\n"
            else:
                output += f"{key}: {value}\n"
        output += "-" * 50 + "\n"
        return output

    def list_variables(self):
        output = ""
        for key, value in self.env_variables.items():
            if os.environ.get(key) is not None:
                output += f"{key}: {os.environ[key]}\n"
            else:
                output += f"{key}: {value}\n"
        return output

    def get_default_folders(self) -> list[str]:
        if os.name == "nt":
            base_dir: str = os.getenv(
                "LOCALAPPDATA", str(Path.home() / "AppData" / "Local")
            )
            data_dir: str = os.path.join(base_dir, "askur", "data")
            config_env_file: str = os.path.join(base_dir, "askur", "config.env")
        else:
            data_dir: str = os.path.join(
                str(Path.home()), ".local", "share", "askur", "data"
            )
            config_env_file: str = os.path.join(
                str(Path.home()), ".config", "askur", "config.env"
            )
        return data_dir, config_env_file

    def pre_create_config_file(self, path: str) -> None:
        """Pre-create the config.env file with default values if it does not exist."""
        if os.path.exists(path):
            return

        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for key, value in self.defaults().items():
                os.environ.setdefault(key, value)
                self.env_variables[key] = os.environ[key]
                f.write(f"{key}={value}\n")

    def load_from_env_file(self) -> None:
        """Load environment variables from the config.env file. If the file does not exist, create it with default values."""
        self.config_env_file: str = self.get_default_folders()[1]
        self.pre_create_config_file(self.config_env_file)
        key: str = ""
        value: str = ""

        with open(self.config_env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                [key, value] = line.split("=", 1)
                self.env_variables[key] = os.environ[key] = os.environ.get(
                    key, value or ""
                )

        self.add_missing_defaults()

    def add_missing_defaults(self) -> None:
        """Add settings introduced after the config file was created.

        The file is only written with defaults when it is first created, so an
        older file can lack newer keys. Missing keys get their default value
        (unless set in the environment) and are appended to the file so they
        show up there and can be edited.
        """
        missing = {
            key: value
            for key, value in self.defaults().items()
            if key not in self.env_variables
        }
        if not missing:
            return
        for key, value in missing.items():
            self.env_variables[key] = os.environ[key] = os.environ.get(key, value)
        with open(self.config_env_file, "r+", encoding="utf-8") as f:
            content = f.read()
            if content and not content.endswith("\n"):
                f.write("\n")
            f.writelines(f"{key}={value}\n" for key, value in missing.items())

    def defaults(self) -> dict[str, str]:
        """Initialize environment variables."""
        return {
            "ASKUR_ALPHABET": "0123456789AaÁáBbCcDdÐðEeÉéFfGgHhIiÍíJjKkLlMmNnOoÓóPpQqRrSsTtUuÚúVvWwXxYyÝýZzÞþÆæÖöØøßÅå -",  # default sort order for the alphabet
            "ASKUR_DATA_FOLDER": self.get_default_folders()[
                0
            ],  # default data folder path based on OS
            "ASKUR_MEMORY_THRESHOLD": "60",  # % system memory used before stopping the build process
        }
