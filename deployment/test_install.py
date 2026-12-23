from pathlib import Path

import install
import pytest


class TestDeployment:
    @pytest.fixture(autouse=True)
    def setup_paths(self, tmp_path, monkeypatch):
        home = tmp_path
        self.live = home / 'live'
        self.stage = home / 'stage'
        for folder in [self.live, self.stage]:
            folder.mkdir()
            (folder / 'same').write_text('unchanged')
        (self.live / 'app').write_text('old')
        (self.live / 'cache').write_text('runtime')
        (self.stage / 'app').write_text('updated')
        (self.stage / 'new').write_text('new')
        self.files = [Path(name) for name in ('app', 'same', 'new')]
        monkeypatch.setattr(install, 'HOME', home)
        monkeypatch.setattr(install, 'LIVE', self.live)
        monkeypatch.setattr(install, 'LOCK', home / 'lock')

    def test_apply_preserves_runtime_and_skips_unchanged_files(self):
        install.install(self.stage, self.files)
        assert (self.live / 'app').read_text() == 'updated'
        assert (self.live / 'cache').read_text() == 'runtime'
        backup, = install.backup_root().iterdir()
        assert (backup / 'app').read_text() == 'old'
        assert not (backup / 'same').exists()
        assert (backup / 'new-files.txt').read_text() == 'new'

    def test_failed_update_restores_previous_files(self):
        self.files.append(Path('missing'))
        with pytest.raises(FileNotFoundError):
            install.install(self.stage, self.files)
        assert (self.live / 'app').read_text() == 'old'
        assert not (self.live / 'new').exists()

    def test_active_refresh_blocks_deployment(self):
        with install.LOCK.open('a') as lock:
            install.fcntl.flock(lock, install.fcntl.LOCK_EX)
            with pytest.raises(SystemExit, match='in progress'):
                install.install(self.stage, self.files)
        assert (self.live / 'app').read_text() == 'old'
