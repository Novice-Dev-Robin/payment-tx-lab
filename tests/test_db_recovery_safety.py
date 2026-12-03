"""Refusal checks must finish before any Docker mutation."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('recovery',Path(__file__).resolve().parents[1]/'scripts/db-recovery.py')
recovery=importlib.util.module_from_spec(spec);spec.loader.exec_module(recovery)


class RecoverySafetyTest(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root=Path(self.directory.name)
        self.archive=root/'database.dump';self.archive.write_bytes(b'fixture')
        self.manifest=root/'manifest.json'
        self.manifest.write_text(json.dumps({'sha256':hashlib.sha256(b'fixture').hexdigest()}))
        self.args=argparse.Namespace(run_id='20261203test',archive=self.archive,manifest=self.manifest)

    def test_bad_hash_refuses_before_resource_inspection_or_mutation(self):
        self.archive.write_bytes(b'corrupted')
        with patch.object(recovery,'run') as command, patch.object(recovery,'exists') as exists:
            with self.assertRaisesRegex(RuntimeError,'SHA-256'): recovery.restore(self.args)
            command.assert_not_called();exists.assert_not_called()

    def test_existing_target_refuses_before_docker_mutation(self):
        with patch.object(recovery,'exists',return_value=True), patch.object(recovery,'run') as command:
            with self.assertRaisesRegex(RuntimeError,'Existing recovery'): recovery.restore(self.args)
            command.assert_not_called()

    def test_invalid_identifier_refuses_before_file_or_docker_access(self):
        self.args.run_id='../../payment-lab-db'
        with patch.object(recovery,'run') as command:
            with self.assertRaises(ValueError): recovery.restore(self.args)
            command.assert_not_called()

    def test_equivalent_enum_casts_normalize_but_changed_values_do_not(self):
        source="CHECK (((status)::text = ANY ((ARRAY['SUCCEEDED'::character varying, 'FAILED'::character varying])::text[])))"
        restored="CHECK (((status)::text = ANY (ARRAY[('SUCCEEDED'::character varying)::text, ('FAILED'::character varying)::text])))"
        self.assertEqual(recovery.canonical_constraint(source),recovery.canonical_constraint(restored))
        self.assertNotEqual(recovery.canonical_constraint(source),recovery.canonical_constraint(restored.replace('FAILED','INVALID')))
        self.assertNotEqual(recovery.canonical_constraint('CHECK (balance >= 0)'),recovery.canonical_constraint('CHECK (balance > 0)'))


if __name__=='__main__': unittest.main()
