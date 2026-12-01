"""2026-11-30: a Google account was disabled for a Terms of Service violation after the Antigravity CLI was run through the plugin. cli_safeguards stops calling a refused account and spaces calls
out; the Antigravity client uses both and the first-use text warns. Offline: no agy, no clock waits (the clock and the sleeper are injected)."""
import unittest
from unittest import mock

from cartogen_ai.infrastructure.providers import cli_bridge as cb
from cartogen_ai.infrastructure.providers import cli_bridge_status as st
from cartogen_ai.infrastructure.providers import cli_safeguards as sg

OWNER_ERROR = "This service has been disabled in this account for violation of Terms of Service. Please submit an appeal to continue using this product."


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TestPolicyText(unittest.TestCase):
    def test_the_owners_error_is_recognised(self):
        self.assertTrue(sg.looks_like_policy_block(OWNER_ERROR))
        self.assertTrue(sg.looks_like_policy_block('{"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "Terms of Service violation"}}'))

    def test_ordinary_errors_and_other_mentions_are_not(self):
        for text in ("", None, "Unauthorized 401", "exit status 1: not signed in", "Read our Terms of Service at example.com", "disabled by the user setting"):
            self.assertFalse(sg.looks_like_policy_block(text), text)


class TestPolicyBlock(unittest.TestCase):
    def test_a_block_lasts_for_its_hours_and_can_be_cleared(self):
        clock = FakeClock()
        block = sg.PolicyBlock({}, clock=clock)
        self.assertFalse(block.active())
        block.set(hours=2)
        self.assertTrue(block.active())
        clock.now += 3600
        self.assertTrue(block.active())
        clock.now += 3601
        self.assertFalse(block.active())
        block.set()
        block.clear()
        self.assertFalse(block.active())

    def test_a_garbage_stored_value_is_no_block(self):
        self.assertFalse(sg.PolicyBlock({sg.PolicyBlock.KEY: "soon"}).active())


class TestPacer(unittest.TestCase):
    def test_two_calls_are_at_least_the_gap_apart(self):
        clock = FakeClock()
        pacer = sg.Pacer(min_gap=3, max_calls=100, window=300, clock=clock, sleeper=clock.sleep)
        self.assertTrue(pacer.wait())
        start = clock.now
        self.assertTrue(pacer.wait())
        self.assertGreaterEqual(clock.now - start, 3 - 1e-9)

    def test_a_burst_is_held_to_the_ceiling_per_window(self):
        clock = FakeClock()
        pacer = sg.Pacer(min_gap=0, max_calls=5, window=60, clock=clock, sleeper=clock.sleep)
        first = clock.now
        for _ in range(6):
            self.assertTrue(pacer.wait())
        self.assertGreaterEqual(clock.now - first, 60 - 1e-9)          # the sixth call had to wait for the first to leave the window

    def test_cancelling_while_waiting_gives_up(self):
        clock = FakeClock()
        pacer = sg.Pacer(min_gap=10, max_calls=100, window=300, clock=clock, sleeper=clock.sleep)
        pacer.wait()
        self.assertFalse(pacer.wait(cancelled=lambda: True))


class TestAntigravityClientUsesThem(unittest.TestCase):
    def setUp(self):
        self.block = sg.PolicyBlock({})
        self.pacer = sg.Pacer(min_gap=0)
        for patcher in (mock.patch.object(cb, "_AGY_BLOCK", self.block), mock.patch.object(cb, "_AGY_PACER", self.pacer)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _client(self):
        return cb.AgyCliClient(executable="/x/agy")

    def test_a_refusal_for_terms_of_service_blocks_the_account_and_later_calls_start_no_process(self):
        client = self._client()
        with mock.patch.object(cb._CliClient, "_run_with_flag_fallback", return_value=(1, "", OWNER_ERROR)) as run:
            with self.assertRaises(cb.CliBridgeError) as caught:
                client._invoke("/x/agy", "system", "prompt", "/tmp")
            self.assertIn("Terms of Service", str(caught.exception))
            self.assertTrue(self.block.active())
            self.assertEqual(run.call_count, 1)
            with self.assertRaises(cb.CliBridgeError):
                client._invoke("/x/agy", "system", "prompt", "/tmp")
            self.assertEqual(run.call_count, 1, "a blocked account must not be called again")

    def test_an_ordinary_error_does_not_block(self):
        with mock.patch.object(cb._CliClient, "_run_with_flag_fallback", return_value=(1, "", "not signed in")), self.assertRaises(cb.CliBridgeError):
            self._client()._invoke("/x/agy", "system", "prompt", "/tmp")
        self.assertFalse(self.block.active())

    def test_the_pacer_is_asked_before_every_call(self):
        calls = []
        pacer = mock.Mock(wait=lambda cancelled=None: calls.append(1) or True)
        with mock.patch.object(cb, "_AGY_PACER", pacer), mock.patch.object(cb._CliClient, "_run_with_flag_fallback", return_value=(1, "", "x")), \
                self.assertRaises(cb.CliBridgeError):
            self._client()._invoke("/x/agy", "system", "prompt", "/tmp")
        self.assertEqual(calls, [1])


class TestModelListIsSkippedWhenBlocked(unittest.TestCase):
    def test_a_blocked_account_is_not_asked_for_its_models(self):
        block = sg.PolicyBlock({})
        block.set()
        with mock.patch.object(cb, "_AGY_BLOCK", block), mock.patch.object(cb, "run_cli") as run:
            self.assertEqual(st.list_models("agy_cli", "/x/agy"), [])
        run.assert_not_called()


class TestWarning(unittest.TestCase):
    def test_the_antigravity_consent_text_warns_about_the_account(self):
        text = st.consent_text("agy_cli")
        self.assertIn("WARNING", text)
        self.assertIn("Terms of Service", text)

    def test_the_claude_and_codex_texts_say_the_terms_are_unclear_without_ruling(self):
        for provider in ("claude_cli", "codex_cli"):
            text = st.consent_text(provider)
            self.assertIn("CHECK YOUR PLAN'S TERMS", text, provider)
            self.assertIn("not certain", text, provider)
            self.assertIn("API key", text, provider)
            self.assertNotIn("WARNING: Google", text, provider)


if __name__ == "__main__":
    unittest.main()
