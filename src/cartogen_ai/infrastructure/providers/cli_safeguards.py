"""Safeguards for running a provider's own command-line program as the model (first used for the Antigravity CLI, `agy`).

Why this exists (2026-11-30): the owner's Google account was disabled for a Terms of Service violation ('This service has been disabled in this account ...', HTTP 403) after the Antigravity
provider was tested. Google has not said what triggered it. Users in Google's own forum blame automated or third-party use and bursts of requests; the plugin started one `agy` process for EVERY step
of the agent loop with no pause, and kept calling after an error. Two protections follow, neither of which can prove the account is safe:

* a policy-block circuit breaker: once the program answers that the service is disabled for a Terms of Service violation, no further `agy` process is started (not for a model call, not for a
  connection check) until the block ends, so a flagged account is never hammered;
* pacing: a minimum pause between calls and a ceiling per five minutes, so the plugin never fires a machine-gun burst.

Pure and clock-injectable: tests/test_cli_safeguards.py runs it without QGIS or a program."""
import threading
import time

BLOCK_HOURS = 24
MIN_GAP_SECONDS = 3.0
MAX_CALLS = 30
WINDOW_SECONDS = 300.0

_POLICY_WORDS = ("terms of service", "terms-of-service")
_DISABLED_WORDS = ("disabled", "suspend", "violation", "permission_denied", "403")


def looks_like_policy_block(text):
    """True when program output says the account or service was disabled or suspended for a Terms of Service violation. Needs both the words 'terms of service' and one of 'disabled',
    'suspended', 'violation', 'permission_denied' or '403', so an ordinary error or a mention of the terms in other text is not taken for it. Pure."""
    low = str(text or "").lower()
    return any(w in low for w in _POLICY_WORDS) and any(w in low for w in _DISABLED_WORDS)


class PolicyBlock:
    """Remembers that the provider refused the account for a policy reason, until `until` (epoch seconds). `store` holds the value between sessions (a dict-like with get/set); in the
    plugin it is QgsSettings, in tests a plain dict."""
    KEY = "cartogen_ai/cli_policy_block_until"

    def __init__(self, store=None, clock=time.time):
        self.store = store if store is not None else {}
        self.clock = clock

    def _until(self):
        try:
            return float(self.store.get(self.KEY, 0) or 0)
        except (TypeError, ValueError):
            return 0.0

    def remaining_seconds(self):
        return max(0.0, self._until() - self.clock())

    def active(self):
        return self.remaining_seconds() > 0

    def set(self, hours=BLOCK_HOURS):
        self.store[self.KEY] = self.clock() + hours * 3600.0

    def clear(self):
        self.store[self.KEY] = 0

    def message(self, label):
        hours = max(1, int(self.remaining_seconds() // 3600) + 1)
        return (f"{label} was refused for a Terms of Service reason, so Cartogen AI has stopped calling it for about {hours} more hour(s) to avoid making things worse for the account. "
                "Nothing was sent. Appeal to the provider, use a different connection in the meantime, and see Help > Connections.")


class Pacer:
    """Spaces calls out: at least `min_gap` seconds between two calls and at most `max_calls` in any `window` seconds. `wait()` sleeps as long as needed in small steps and returns False when
    `cancelled()` becomes true while it waits. Time and sleeping are injectable."""

    def __init__(self, min_gap=MIN_GAP_SECONDS, max_calls=MAX_CALLS, window=WINDOW_SECONDS, clock=time.monotonic, sleeper=time.sleep):
        self.min_gap, self.max_calls, self.window = float(min_gap), int(max_calls), float(window)
        self.clock, self.sleeper = clock, sleeper
        self._stamps = []
        self._lock = threading.Lock()

    def delay_needed(self):
        """Seconds to wait before the next call may start. Pure given the clock."""
        now = self.clock()
        with self._lock:
            self._stamps = [t for t in self._stamps if now - t < self.window]
            wait = 0.0
            if self._stamps:
                wait = max(wait, self.min_gap - (now - self._stamps[-1]))
            if len(self._stamps) >= self.max_calls:
                wait = max(wait, self.window - (now - self._stamps[0]))
            return max(0.0, wait)

    def wait(self, cancelled=lambda: False):
        while True:
            need = self.delay_needed()
            if need <= 0:
                with self._lock:
                    self._stamps.append(self.clock())
                return True
            if cancelled():
                return False
            self.sleeper(min(need, 0.5))
