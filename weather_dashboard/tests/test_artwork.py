"""Exercise the standalone artwork scripts without network or Inky hardware."""
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import download_hokusai as downloader


class ArtworkTests(unittest.TestCase):
    def test_slideshow_waits_when_no_usable_images(self):
        screen = Mock()
        spec = importlib.util.spec_from_file_location('slideshow', ROOT / 'slideshow.py')
        slideshow = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'inky.auto': Mock(auto=Mock(return_value=screen))}):
            spec.loader.exec_module(slideshow)
        with tempfile.TemporaryDirectory() as directory:
            slideshow.IMAGE_DIR = Path(directory)
            for damaged in (False, True):
                if damaged:
                    (slideshow.IMAGE_DIR / 'bad.jpg').write_bytes(b'broken')
                with patch.object(slideshow.time, 'sleep', side_effect=StopIteration) as wait, \
                     self.assertLogs(level='WARNING'), self.assertRaises(StopIteration):
                    slideshow.main()
                wait.assert_called_once_with(slideshow.INTERVAL_SECONDS)
                screen.show.assert_not_called()

    def test_rate_limit_respects_retry_after(self):
        error = HTTPError('https://example.invalid', 429, 'busy', {'Retry-After': '90'}, None)
        with patch.object(downloader, '_last_request', 0), \
             patch.object(downloader, 'REQUEST_INTERVAL', 0), \
             patch('urllib.request.urlopen', side_effect=[error, 'success']) as fetch, \
             patch('time.sleep') as sleep:
            self.assertEqual(downloader.open_with_retry('https://example.invalid'), 'success')
        sleep.assert_called_once_with(90)
        self.assertEqual(fetch.call_count, 2)

    def test_interrupted_download_removes_partial_file(self):
        metadata = [{'parse': {'images': ['art.jpg']}},
                    {'query': {'pages': {'1': {'imageinfo': [{'url': 'https://example.invalid/art.jpg'}]}}}}]

        def interrupt(response, stream):
            stream.write(b'partial')
            raise OSError('disconnected')

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'art.jpg'
            with patch.object(downloader, 'Path', return_value=target), \
                 patch.object(downloader, 'get_json', side_effect=metadata), \
                 patch.object(downloader, 'open_with_retry', return_value=io.BytesIO()), \
                 patch('shutil.copyfileobj', side_effect=interrupt) as copy:
                self.assertEqual(downloader.main(), 1)
            copy.assert_called_once()
            self.assertEqual(list(target.parent.iterdir()), [])
