import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('backup',Path(__file__).resolve().parents[1]/'scripts/scheduled-backup.py')
backup=importlib.util.module_from_spec(spec);spec.loader.exec_module(backup)


class ScheduledBackupSafetyTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'scheduled';self.root.mkdir()
        (self.root/'owner.json').write_text(json.dumps(dict(owner=backup.OWNER)))

    def create(self,number):
        name='20261203T%06dZ_%08x'%(number,number)
        directory=self.root/name;directory.mkdir();data=directory/'data';data.mkdir()
        digest=hashlib.sha256(b'fixture').hexdigest()
        (directory/'owner.json').write_text(json.dumps(dict(owner=backup.OWNER,run=name)))
        (directory/'success.json').write_text(json.dumps(dict(owner=backup.OWNER,run=name,sha256=digest)))
        (directory/'execution.private.log').write_text('')
        (data/'manifest.json').write_text(json.dumps(dict(sha256=digest)))
        (data/'database.dump').write_bytes(b'fixture')
        (data/'catalog.txt').write_text('catalog')
        (data/'backup.private.stderr').write_text('')
        return directory

    def test_thirty_one_successes_delete_only_oldest_and_keep_thirty(self):
        paths=[self.create(n) for n in range(31)]
        self.assertEqual(backup.rotate(self.root),[paths[0].name])
        self.assertFalse(paths[0].exists());self.assertTrue(all(p.exists() for p in paths[1:]))

    def test_manual_failed_foreign_and_corrupt_backups_are_preserved(self):
        manual=self.root/'manual';manual.mkdir();(manual/'important').write_text('keep')
        failed=self.create(1);(failed/'success.json').unlink()
        foreign=self.create(2);(foreign/'owner.json').write_text('{}')
        corrupt=self.create(3);(corrupt/'data/database.dump').write_bytes(b'corrupted')
        self.create(4);self.create(5)
        backup.rotate(self.root,keep=1)
        self.assertTrue(all(p.exists() for p in [manual,failed,foreign,corrupt]))

    def test_symlink_and_unexpected_file_prevent_deletion(self):
        outside=Path(self.temp.name)/'outside';outside.write_text('keep')
        directory=self.create(1);(directory/'data/catalog.txt').unlink();(directory/'data/catalog.txt').symlink_to(outside)
        extra=self.create(2);(extra/'unrelated').write_text('keep')
        self.create(3);backup.rotate(self.root,keep=1)
        self.assertTrue(directory.exists() and extra.exists());self.assertEqual(outside.read_text(),'keep')

    def test_unowned_root_and_zero_retention_are_refused(self):
        directory=self.create(1)
        with self.assertRaises(ValueError):backup.rotate(self.root,keep=0)
        (self.root/'owner.json').write_text('{}')
        with self.assertRaises(ValueError):backup.rotate(self.root)
        self.assertTrue(directory.exists())

    def test_stale_snapshot_is_not_marked_fresh(self):
        (self.root/'status.json').write_text(json.dumps(dict(last_success=dict(snapshot_observed_at='2020-01-01T00:00:00+00:00'))))
        self.assertFalse(backup.status(self.root)['local_snapshot_fresh'])


if __name__=='__main__':unittest.main()
