"""Honest status transitions plus a real native UI smoke test where a display exists."""
import os
import unittest

from ui import DashboardState, smoke_test


class StatusCards(unittest.TestCase):
    def test_connection_does_not_claim_voice_vertical_or_saved_clips(self):
        state = DashboardState()
        state.event('connected', True)
        self.assertEqual(state.obs, 'Connected')
        self.assertEqual(state.vertical, 'Not connected')
        self.assertEqual(state.voice, 'Not listening')
        self.assertEqual(state.last, 'No clips yet')

    def test_real_readiness_and_errors_change_the_corresponding_card(self):
        state = DashboardState()
        state.event('log', 'VERTICAL READY: Aitum')
        state.event('log', 'Listening to Focusrite')
        self.assertEqual((state.vertical, state.voice), ('Ready', 'Listening'))
        state.event('log', 'VOICE OFF: synthetic error')
        self.assertEqual(state.vertical, 'Ready')
        self.assertEqual(state.voice, 'Unavailable')
        state.event('log', 'VERTICAL OFF: synthetic error')
        self.assertEqual(state.vertical, 'Unavailable')

    def test_separate_output_confirmations_do_not_claim_both_saved(self):
        state = DashboardState()
        state.event('saved', '/synthetic/replay.mp4')
        self.assertEqual(state.last, 'Horizontal saved')
        state.event('vertical_saved', '1080x1920')
        self.assertEqual(state.last, 'Vertical saved')
        state.event('connected', False)
        self.assertEqual((state.vertical, state.voice), ('Not connected', 'Not listening'))
        self.assertEqual(state.last, 'Vertical saved')

    @unittest.skipUnless(os.name == 'nt' or os.environ.get('DISPLAY'), 'Requires native Tk display')
    def test_all_pages_status_hotkeys_teaching_and_clipboard_in_real_tk(self):
        self.assertTrue(smoke_test())
