"""Persistence, activation boundaries, revisions and capture/editor concurrency."""
import copy
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from core import Rule
from trainings import TrainingStore


class TrainingLifecycle(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.store = TrainingStore(self.directory)
        self.store.initialize()
        self.frame = np.random.default_rng(23).integers(0,255,(90,160,3),dtype=np.uint8)
        (self.directory / 'templates').mkdir()
        cv2.imwrite(str(self.directory / 'templates/kill.png'), self.frame[10:30,10:50])
        self.rule = Rule('Kill notification','Game','templates/kill.png',[10,10,40,20],[160,90],
                         search_roi=[0,0,160,90])

    def tearDown(self):
        self.temp.cleanup()

    def test_capture_is_durable_draft_with_exact_full_frame_and_no_active_rule(self):
        entry = self.store.capture(self.frame,'Game')
        reopened = TrainingStore(self.directory)
        self.assertEqual(reopened.get(entry['id']), entry)
        self.assertEqual(entry['state'], 'draft')
        self.assertIsNone(entry['rule'])
        self.assertTrue(entry['captured_at'])
        np.testing.assert_array_equal(reopened.image(entry)[0],self.frame)
        self.assertEqual(reopened.active_rules(),[])

    def test_untrained_draft_cannot_activate(self):
        entry = self.store.capture(self.frame,'Game')
        with self.assertRaisesRegex(ValueError,'select its notification'):
            self.store.set_active(entry['id'],0,True)
        self.assertEqual(self.store.get(entry['id']),entry)
        self.assertFalse(self.store.active_rules())

    def test_draft_can_be_named_and_saved_without_selecting_a_graphic(self):
        entry = self.store.capture(self.frame,'Game')
        result = self.store.save(entry['id'],0,None,False,dict(name='Review later',threshold=.94,delay=2))
        self.assertEqual(result['name'],'Review later')
        self.assertIsNone(result['rule'])
        self.assertEqual(result['options']['delay'],2)
        self.assertFalse(self.store.active_rules())
        with self.assertRaises(ValueError):
            self.store.save(entry['id'],1,None,False,dict(name='Invalid',threshold=2))

    def test_trained_draft_activates_and_pauses_without_losing_its_frame(self):
        entry = self.store.capture(self.frame,'Game')
        trained = self.store.save(entry['id'],0,self.rule,False)
        self.assertFalse(self.store.active_rules())
        active = self.store.set_active(entry['id'],trained['revision'],True)
        self.assertEqual(self.store.active_rules(),[asdict(self.rule)])
        paused = self.store.set_active(entry['id'],active['revision'],False)
        self.assertFalse(self.store.active_rules())
        self.assertEqual(paused['frame'],entry['frame'])
        self.assertEqual(paused['rule'],asdict(self.rule))

    def test_active_edit_keeps_identity_full_frame_and_updates_saved_settings(self):
        entry = self.store.capture(self.frame,'Game')
        active = self.store.save(entry['id'],0,self.rule,True)
        edited = replace(self.rule,name='Edited',threshold=.95,delay=4,hits=3,cooldown=40,search_roi=[5,5,100,60])
        result = self.store.save(entry['id'],active['revision'],edited,True)
        reopened = TrainingStore(self.directory)
        self.assertEqual(reopened.active_rules(),[asdict(edited)])
        self.assertEqual(result['id'],entry['id'])
        self.assertEqual(result['frame'],entry['frame'])
        np.testing.assert_array_equal(reopened.image(result)[0],self.frame)

    def test_stale_editor_cannot_overwrite_pause_or_removed_entry(self):
        entry = self.store.capture(self.frame,'Game')
        active = self.store.save(entry['id'],0,self.rule,True)
        paused = self.store.set_active(entry['id'],active['revision'],False)
        with self.assertRaisesRegex(ValueError,'changed or was removed'):
            self.store.save(entry['id'],active['revision'],self.rule,True)
        self.assertEqual(self.store.get(entry['id']),paused)
        self.store.remove(entry['id'],paused['revision'])
        with self.assertRaises(ValueError):
            self.store.save(entry['id'],paused['revision'],self.rule,True)

    def test_failed_draft_index_save_keeps_old_library_and_removes_new_frame(self):
        original = self.store.path.read_bytes()
        with patch.object(self.store,'_write',side_effect=OSError('Synthetic disk error')):
            with self.assertRaises(OSError):
                self.store.capture(self.frame,'Game')
        self.assertEqual(self.store.path.read_bytes(),original)
        self.assertEqual(list((self.directory/'training_frames').iterdir()),[])

    def test_failed_edit_keeps_the_previous_active_rule(self):
        entry = self.store.capture(self.frame,'Game')
        active = self.store.save(entry['id'],0,self.rule,True)
        with patch.object(self.store,'_write',side_effect=OSError('Synthetic disk error')):
            with self.assertRaises(OSError):
                self.store.save(entry['id'],active['revision'],replace(self.rule,delay=5),True)
        self.assertEqual(self.store.active_rules(),[asdict(self.rule)])

    def test_background_captures_and_edit_preserve_every_record(self):
        entry = self.store.capture(self.frame,'Game')
        active = self.store.save(entry['id'],0,self.rule,True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            captures = [pool.submit(self.store.capture,self.frame,'Game') for _ in range(8)]
            edit = pool.submit(self.store.save,entry['id'],active['revision'],replace(self.rule,delay=3),True)
            for future in captures: future.result()
            edit.result()
        reopened = TrainingStore(self.directory)
        self.assertEqual(len(reopened.entries()),9)
        self.assertEqual(len({e['id'] for e in reopened.entries()}),9)
        self.assertEqual(reopened.active_rules()[0]['delay'],3)

    def test_legacy_rules_migrate_once_keep_active_and_expose_original_crop(self):
        self.store.path.unlink()
        self.store.initialize([asdict(self.rule)])
        old = self.store.entries()[0]
        self.assertEqual(old['state'],'active')
        image, bounds = self.store.image(old)
        self.assertEqual(bounds,self.rule.roi)
        np.testing.assert_array_equal(image[10:30,10:50],self.frame[10:30,10:50])
        self.store.set_active(old['id'],0,False)
        self.store.initialize([asdict(self.rule)])
        self.assertFalse(self.store.active_rules())
        self.assertEqual(len(self.store.entries()),1)

    def test_corrupt_library_is_preserved_instead_of_overwritten(self):
        self.store.path.write_text('broken synthetic JSON')
        with self.assertRaises(ValueError): self.store.initialize([asdict(self.rule)])
        with self.assertRaises(ValueError): self.store.capture(self.frame,'Game')
        self.assertEqual(self.store.path.read_text(),'broken synthetic JSON')

    def test_duplicate_active_names_and_source_changes_are_rejected(self):
        first = self.store.capture(self.frame,'Game');self.store.save(first['id'],0,self.rule,True)
        second = self.store.capture(self.frame,'Game')
        with self.assertRaisesRegex(ValueError,'Another active'):
            self.store.save(second['id'],0,self.rule,True)
        with self.assertRaisesRegex(ValueError,'source cannot change'):
            self.store.save(second['id'],0,replace(self.rule,source='Other source'),False)

    def test_remove_archives_record_and_stops_active_detection(self):
        entry = self.store.capture(self.frame,'Game');active=self.store.save(entry['id'],0,self.rule,True)
        self.store.remove(entry['id'],active['revision'])
        self.assertFalse(self.store.active_rules())
        archived = list((self.directory/'training_archive').glob('*.json'))
        self.assertEqual(json.loads(archived[0].read_text()),active)
        self.assertTrue((self.directory/entry['frame']).is_file())

    def test_import_keeps_drafts_and_moves_previous_active_to_draft(self):
        draft = self.store.capture(self.frame,'Game')
        old = self.store.capture(self.frame,'Game');self.store.save(old['id'],0,self.rule,True)
        self.store.import_active([asdict(replace(self.rule,name='Imported'))])
        self.assertEqual(self.store.get(draft['id'])['state'],'draft')
        self.assertEqual(self.store.get(old['id'])['state'],'draft')
        self.assertEqual(self.store.active_rules()[0]['name'],'Imported')
