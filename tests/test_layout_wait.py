"""DEF-38: a layout is rendered or exported only when its items that draw themselves in the background have finished. Offline: fake items, an injected clock and event loop."""
import unittest

from cartogen_ai.core.agent.tools import layout_wait as lw


class FakeItem:
    def __init__(self, polls_until_done):
        self.left = polls_until_done

    def isRefreshing(self):
        self.left -= 1
        return self.left > 0


class FakeLayout:
    def __init__(self, items):
        self._items = items

    def items(self):
        return self._items


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TestWaitForItems(unittest.TestCase):
    def test_it_waits_until_the_item_has_finished(self):
        clock, pumped = FakeClock(), []
        layout = FakeLayout([FakeItem(5), object()])           # the second item has no isRefreshing: not waited for
        left = lw.wait_for_items(layout, 15, clock=clock, pump=lambda: pumped.append(1), sleep=clock.sleep)
        self.assertEqual(left, 0)
        self.assertGreaterEqual(len(pumped), 3)

    def test_it_gives_up_at_the_timeout_and_says_how_many_were_still_drawing(self):
        clock = FakeClock()
        layout = FakeLayout([FakeItem(10 ** 9)])
        left = lw.wait_for_items(layout, 1.0, clock=clock, pump=lambda: None, sleep=clock.sleep)
        self.assertEqual(left, 1)
        self.assertGreaterEqual(clock.now, 1.0)

    def test_nothing_refreshing_returns_at_once_and_a_broken_layout_never_raises(self):
        clock = FakeClock()
        self.assertEqual(lw.wait_for_items(FakeLayout([]), 15, clock=clock, pump=lambda: None, sleep=clock.sleep), 0)
        self.assertEqual(clock.now, 0.0)
        self.assertEqual(lw.wait_for_items(object(), 15), 0)


if __name__ == "__main__":
    unittest.main()
