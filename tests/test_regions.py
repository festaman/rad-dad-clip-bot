"""A kill graphic can move within its watch area without matching elsewhere."""
import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

import cv2
import numpy as np

from app import migrate_settings
from core import Detector, Rule


class WatchArea(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.background = np.random.default_rng(31).integers(0, 50, (180, 320, 3), dtype=np.uint8)
        self.graphic = np.random.default_rng(77).integers(30, 230, (24, 40, 3), dtype=np.uint8)
        cv2.putText(self.graphic, 'KILL', (1, 16), cv2.FONT_HERSHEY_SIMPLEX, .42, (255,255,255), 1)
        cv2.imwrite(str(self.directory / 'kill.png'), self.graphic)
        self.rule = Rule('Kill notification', 'Game', 'kill.png', [20,20,40,24], [320,180],
                         search_roi=[100,20,130,90])

    def tearDown(self):
        self.temp.cleanup()

    def frame(self, x, y):
        frame = self.background.copy()
        frame[y:y+24, x:x+40] = self.graphic
        return frame

    def test_notification_matches_at_different_positions_inside_watch_area(self):
        for x, y in [(100,20), (145,55), (190,86)]:
            with self.subTest(x=x, y=y):
                detector = Detector(self.rule, self.directory)
                self.assertFalse(detector.update(self.frame(x,y), 0))
                self.assertTrue(detector.update(self.frame(x,y), .5))

    def test_identical_graphic_elsewhere_does_not_match(self):
        for x,y in [(20,20), (235,20), (110,115)]:
            with self.subTest(x=x, y=y):
                detector = Detector(self.rule, self.directory)
                for stamp in range(5):
                    self.assertFalse(detector.update(self.frame(x,y), stamp))
                self.assertLess(detector.score, self.rule.threshold)

    def test_graphic_crossing_watch_edge_is_not_accepted_as_an_inside_match(self):
        detector = Detector(self.rule, self.directory)
        for stamp in range(4):
            self.assertFalse(detector.update(self.frame(80,50), stamp))

    def test_old_trigger_still_searches_near_original_graphic_with_small_margin(self):
        old = asdict(self.rule); old.pop('search_roi')
        detector = Detector(Rule(**old), self.directory)
        self.assertFalse(detector.update(self.frame(23,20), 0))
        self.assertTrue(detector.update(self.frame(23,20), .5))
        detector = Detector(Rule(**old), self.directory)
        self.assertFalse(detector.update(self.frame(145,55), 0))
        self.assertFalse(detector.update(self.frame(145,55), .5))

    def test_watch_area_survives_json_and_settings_migration(self):
        saved = json.loads(json.dumps({'rules':[asdict(self.rule)], 'settings_version':8}))
        loaded = Rule(**migrate_settings(saved)['rules'][0])
        self.assertEqual(loaded.search_roi, self.rule.search_roi)
        loaded.validate()

    def test_same_aspect_source_resizing_keeps_watch_area_coordinates_aligned(self):
        detector = Detector(self.rule, self.directory)
        large = cv2.resize(self.frame(145,55), (640,360), interpolation=cv2.INTER_NEAREST)
        self.assertFalse(detector.update(large,0))
        self.assertTrue(detector.update(large,.5))

    def test_invalid_or_too_small_watch_areas_are_rejected(self):
        for area in [[-1,0,80,40], [300,0,80,40], [0,170,80,40], [0,0,39,24],
                     [0,0,40,23], [0,0,40], [0,0,40.5,24], 'all', [False,0,40,24]]:
            with self.subTest(area=area):
                self.rule.search_roi = area
                with self.assertRaises(ValueError):
                    self.rule.validate()
