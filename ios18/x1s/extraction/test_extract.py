from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from extract import check_tool, unpack


class ExtractionTests(unittest.TestCase):
    def test_bad_tool(self):
        with self.assertRaises(ValueError):
            check_tool(Path(__file__))

    @patch('extract.shutil.which', return_value='/usr/bin/7z')
    @patch('extract.subprocess.run')
    def test_unrelated_failure(self, run, which):
        run.return_value.returncode = 2
        run.return_value.stdout = 'ERROR: Data Error'
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(RuntimeError):
            unpack(Path('image'), Path(tmp), (), Path('helper'))
        run.assert_called_once()
