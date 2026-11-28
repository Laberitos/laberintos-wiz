import itertools
import unittest

from tablero.rehearsal_clock import RehearsalClock


class FakeTk:
    def __init__(self):
        self.ms = 0
        self.jobs = {}
        self.ids = itertools.count()

    def monotonic(self):
        return self.ms / 1000

    def after(self, delay, callback, *args):
        handle = next(self.ids)
        self.jobs[handle] = (self.ms + delay, callback, args)
        return handle

    def after_cancel(self, handle):
        self.jobs.pop(handle)

    def advance(self, milliseconds):
        end = self.ms + milliseconds
        while self.jobs:
            handle = min(self.jobs, key=lambda key: self.jobs[key][0])
            due, callback, args = self.jobs[handle]
            if due > end:
                break
            del self.jobs[handle]
            self.ms = due
            callback(*args)
        self.ms = end


class RehearsalClockTests(unittest.TestCase):
    def setUp(self):
        self.tk = FakeTk()
        self.clock = RehearsalClock(self.tk, self.tk.monotonic)

    def test_pause_freezes_time_and_preserves_remaining_wait(self):
        played = []
        self.clock.after(700, played.append, "scene cue")
        self.tk.advance(250)
        self.clock.pause()
        self.tk.advance(12_000)
        self.assertEqual(self.clock.now(), 0.25)
        self.assertEqual(played, [])
        self.clock.resume()
        self.tk.advance(449)
        self.assertEqual(played, [])
        self.tk.advance(1)
        self.assertEqual(played, ["scene cue"])
        self.assertAlmostEqual(self.clock.now(), 0.7)

    def test_jobs_added_during_pause_wait_and_follow_the_original_cue_order(self):
        played = []
        self.clock.after(500, played.append, "old cue")
        self.tk.advance(200)
        self.clock.pause()
        self.clock.after(100, played.append, "new cue")
        self.tk.advance(1000)
        self.assertEqual(self.tk.jobs, {})
        self.clock.resume()
        self.tk.advance(300)
        self.assertEqual(played, ["new cue", "old cue"])

    def test_a_second_pause_and_close_do_not_replay_a_cancelled_scene(self):
        played = []
        self.clock.after(600, played.append, "old scene")
        self.tk.advance(75)
        self.clock.pause()
        self.tk.advance(1000)
        self.clock.resume()
        self.tk.advance(25)
        self.clock.pause()
        self.tk.advance(4000)
        self.assertAlmostEqual(self.clock.now(), 0.1)
        self.clock.close()
        self.clock.resume()
        self.tk.advance(1000)
        self.assertEqual(played, [])
        self.assertEqual(self.tk.jobs, {})
