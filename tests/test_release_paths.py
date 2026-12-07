import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import app_runtime
from vision.config import VisionConfig


class ReleasePathTests(unittest.TestCase):
    def test_compiled_data_is_beside_executable_not_working_directory(self):
        executable = Path(tempfile.gettempdir()) / "переносимая папка" / "color_profile_helper.exe"
        with patch.object(app_runtime, "compiled_app", return_value=True), patch.object(app_runtime.sys, "executable", str(executable)):
            self.assertEqual(app_runtime.config_path(), executable.parent / "config" / "vision.local.json")

    def test_calibration_survives_folder_relocation_without_mutating_live_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            origin = Path(directory) / "первая папка"
            origin.mkdir()
            image = origin / "zone.local.png"
            image.write_bytes(b"fixture")
            config = VisionConfig(templates={"zone": str(image)})
            config.save(origin / "vision.local.json")
            self.assertEqual(json.loads((origin / "vision.local.json").read_text(encoding="utf-8"))["templates"]["zone"], image.name)
            self.assertEqual(config.snapshot().templates["zone"], str(image))
            destination = Path(directory) / "другая папка"
            shutil.copytree(origin, destination)
            relocated = VisionConfig.load(destination / "vision.local.json")
            self.assertEqual(Path(relocated.snapshot().templates["zone"]), destination / image.name)

