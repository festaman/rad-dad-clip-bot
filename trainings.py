"""Durable, thread-safe captured training drafts and editable active triggers."""
import copy
import json
import os
import threading
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from core import Detector, Rule, save_json


class TrainingStore:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.path = self.directory / 'trainings.json'
        self.lock = threading.RLock()

    def _read(self):
        if not self.path.exists():
            return []
        data = json.loads(self.path.read_text(encoding='utf-8'))
        if data.get('version') != 1 or not isinstance(data.get('entries'), list):
            raise ValueError('Training library format is not supported. Your saved file was preserved.')
        return data['entries']

    def _write(self, entries):
        self.directory.mkdir(parents=True, exist_ok=True)
        save_json(self.path, {'version': 1, 'entries': entries})

    def initialize(self, legacy_rules=()):
        with self.lock:
            if self.path.exists():
                self._read()  # Never replace an unreadable library with an empty one.
                return
            entries = [self._legacy(rule) for rule in legacy_rules]
            self._write(entries)

    @staticmethod
    def _legacy(rule):
        return {'id': uuid.uuid4().hex, 'state': 'active', 'revision': 0,
                'name': rule['name'], 'source': rule['source'], 'frame': None,
                'captured_at': None, 'rule': copy.deepcopy(rule), 'options': {}}

    def entries(self):
        with self.lock:
            return copy.deepcopy(self._read())

    def get(self, identity):
        with self.lock:
            for entry in self._read():
                if entry['id'] == identity:
                    return copy.deepcopy(entry)
        raise ValueError('This training was removed. Close the editor and choose another training.')

    def active_rules(self):
        return [entry['rule'] for entry in self.entries() if entry['state'] == 'active' and entry.get('rule')]

    def capture(self, frame, source):
        """Write the full frame before publishing its draft; roll back on index failure."""
        with self.lock:
            identity = uuid.uuid4().hex
            stamp = datetime.now(timezone.utc)
            relative = f'training_frames/{identity}.png'
            destination = self.directory / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            ok, image = cv2.imencode('.png', frame)
            if not ok:
                raise OSError('Could not encode the captured training frame.')
            temporary = destination.with_suffix('.tmp')
            try:
                with temporary.open('wb') as file:
                    file.write(image.tobytes()); file.flush(); os.fsync(file.fileno())
                temporary.replace(destination)
                entry = {'id': identity, 'state': 'draft', 'revision': 0,
                         'name': 'Capture ' + stamp.astimezone().strftime('%Y-%m-%d %H:%M:%S'),
                         'source': source, 'frame': relative, 'captured_at': stamp.isoformat(),
                         'rule': None, 'options': {}}
                entries = self._read(); entries.append(entry); self._write(entries)
                return copy.deepcopy(entry)
            except Exception:
                temporary.unlink(missing_ok=True); destination.unlink(missing_ok=True)
                raise

    def image(self, entry):
        if entry.get('frame'):
            frame = cv2.imread(str(self.directory / entry['frame']))
            if frame is None:
                raise ValueError('The saved full frame is missing. Capture a new draft to select a new graphic.')
            return frame, None
        # Older versions stored only the crop. Keep it editable, without inventing a full game screenshot.
        rule = Rule(**entry['rule']); rule.validate()
        template = cv2.imread(str(self.directory / rule.template))
        if template is None:
            raise ValueError('The saved trigger image is missing. Capture a new draft.')
        x, y, w, h = rule.roi
        fw, fh = rule.frame_size
        frame = np.full((fh, fw, 3), 48, dtype=np.uint8)
        if template.shape[:2] != (h, w):
            raise ValueError('The saved trigger image does not match its rectangle.')
        frame[y:y+h, x:x+w] = template
        return frame, list(rule.roi)

    def save(self, identity, revision, rule, active, options=None):
        with self.lock:
            entries = self._read()
            entry = next((e for e in entries if e['id'] == identity), None)
            if entry is None or entry['revision'] != revision:
                raise ValueError('This training changed or was removed. Close and reopen the editor before saving.')
            if active and rule is None:
                raise ValueError('Edit this draft and select its notification graphic before activating it.')
            if rule is not None:
                rule.validate()
                if rule.source != entry['source']:
                    raise ValueError('The training source cannot change. Capture a new draft from the other source.')
                if active:
                    Detector(rule, self.directory)
            options = dict(options or {})
            name = rule.name if rule else str(options.get('name', entry['name'])).strip()
            if not name:
                raise ValueError('Enter a training name.')
            if rule is None:
                Rule(name, entry['source'], 'pending.png', [0,0,8,8], [8,8],
                     **{key: value for key,value in options.items() if key in ('threshold','delay','hits','cooldown')}).validate()
            if active and any(e['id'] != identity and e['state'] == 'active' and
                              e['name'].casefold() == name.casefold() for e in entries):
                raise ValueError('Another active trigger has that name. Choose a different name.')
            entry.update(name=name, state='active' if active else 'draft', revision=revision+1,
                         rule=asdict(rule) if rule else None, options=options)
            self._write(entries)
            return copy.deepcopy(entry)

    def set_active(self, identity, revision, active):
        entry = self.get(identity)
        rule = Rule(**entry['rule']) if entry.get('rule') else None
        return self.save(identity, revision, rule, active, entry.get('options'))

    def remove(self, identity, revision):
        with self.lock:
            entries = self._read()
            entry = next((e for e in entries if e['id'] == identity), None)
            if entry is None or entry['revision'] != revision:
                raise ValueError('This training changed. Select it again before removing it.')
            # Retain images and a recoverable record; activation never uses the archive.
            archive = self.directory / 'training_archive'
            archive.mkdir(exist_ok=True)
            save_json(archive / f'{identity}-{revision}.json', entry)
            self._write([e for e in entries if e['id'] != identity])

    def import_active(self, rules):
        with self.lock:
            names = [rule['name'].casefold() for rule in rules]
            if len(names) != len(set(names)):
                raise ValueError('Imported active trigger names must be unique.')
            for rule in rules:
                Detector(Rule(**rule), self.directory)
            entries = self._read()
            save_json(self.directory / f'trainings-before-import-{uuid.uuid4().hex}.json',
                      {'version': 1, 'entries': entries})
            for entry in entries:
                if entry['state'] == 'active':
                    entry.update(state='draft', revision=entry['revision']+1)
            entries.extend(self._legacy(rule) for rule in rules)
            self._write(entries)
