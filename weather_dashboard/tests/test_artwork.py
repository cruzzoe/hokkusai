"""Exercise the standalone artwork scripts without network or Inky hardware."""
import importlib.util
import io
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[2]
import download_hokusai as downloader
import pytest


class TestArtwork:
    def test_slideshow_waits_when_no_usable_images(self, caplog):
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
                     pytest.raises(StopIteration):
                    slideshow.main()
                assert ('Could not read' if damaged else 'No images found') in caplog.text
                wait.assert_called_once_with(slideshow.INTERVAL_SECONDS)
                screen.show.assert_not_called()

    def test_rate_limit_respects_retry_after(self):
        error = HTTPError('https://example.invalid', 429, 'busy', {'Retry-After': '90'}, None)
        with patch.object(downloader, '_last_request', 0), \
             patch.object(downloader, 'REQUEST_INTERVAL', 0), \
             patch('urllib.request.urlopen', side_effect=[error, 'success']) as fetch, \
             patch('time.sleep') as sleep:
            assert downloader.open_with_retry('https://example.invalid') == 'success'
        sleep.assert_called_once_with(90)
        assert fetch.call_count == 2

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
                assert downloader.main() == 1
            copy.assert_called_once()
            assert list(target.parent.iterdir()) == []
