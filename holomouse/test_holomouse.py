import unittest
from types import SimpleNamespace

from holomouse import GestureState, HoloMouse, Settings, palm_center


def hand(**positions):
    points = [SimpleNamespace(x=0.5, y=0.8) for _ in range(21)]
    defaults = {4: (0.3, 0.5), 5: (0.4, 0.6), 17: (0.7, 0.6)}
    defaults.update(positions)
    for index, (x, y) in defaults.items():
        points[index] = SimpleNamespace(x=x, y=y)
    return points


class HoloMouseTests(unittest.TestCase):
    def test_camera_mapping_uses_active_area(self):
        mouse = HoloMouse(Settings(active_margin=0.1, active_top=0.3, active_bottom=0.1))
        self.assertEqual(mouse.camera_to_screen((0.1, 0.3), (1920, 1080)), (0.0, 0.0))
        self.assertEqual(mouse.camera_to_screen((0.9, 0.9), (1920, 1080)), (1919.0, 1079.0))

    def test_smoothing(self):
        mouse = HoloMouse(Settings(smoothing=0.25, cursor_dead_zone=0))
        self.assertEqual(mouse.smooth((100, 100), now=1.0), (100, 100))
        x, y = mouse.smooth((200, 0), now=1.1)
        self.assertGreater(x, 100)
        self.assertLess(x, 200)
        self.assertGreater(y, 0)
        self.assertLess(y, 100)

    def test_cursor_ignores_small_palm_jitter(self):
        mouse = HoloMouse(Settings(cursor_dead_zone=10))
        self.assertEqual(mouse.smooth((500, 500), now=1.0), (500, 500))
        self.assertEqual(mouse.smooth((506, 504), now=1.1), (500, 500))

    def test_cursor_speed_is_limited_by_elapsed_time(self):
        mouse = HoloMouse(Settings(cursor_dead_zone=0, max_cursor_speed=1000))
        mouse.smooth((0, 0), now=1.0)
        x, y = mouse.smooth((1000, 0), now=1.05)
        self.assertLessEqual(x, 50.0001)
        self.assertEqual(y, 0)

    def test_left_click_fires_on_release(self):
        state = GestureState(Settings(click_cooldown=0))
        pinched = hand()
        pinched[8] = SimpleNamespace(x=0.31, y=0.5)
        pinched[12] = SimpleNamespace(x=0.5, y=0.8)
        self.assertFalse(state.evaluate(pinched, 1.0)["left_click"])
        self.assertFalse(state.evaluate(pinched, 1.2)["left_click"])
        released = hand()
        released[8] = SimpleNamespace(x=0.6, y=0.4)
        self.assertTrue(state.evaluate(released, 1.21)["left_click"])
        self.assertFalse(state.evaluate(pinched, 1.5)["left_click"])
        state.evaluate(pinched, 1.7)
        self.assertTrue(state.evaluate(released, 1.71)["left_click"])

    def test_fast_left_double_click_is_allowed(self):
        state = GestureState(Settings())
        pinched = hand()
        pinched[8] = SimpleNamespace(x=0.31, y=0.5)
        pinched[12] = SimpleNamespace(x=0.6, y=0.8)
        released = hand()
        state.evaluate(pinched, 1.00)
        self.assertTrue(state.evaluate(released, 1.07)["left_click"])
        state.evaluate(pinched, 1.16)
        self.assertTrue(state.evaluate(released, 1.23)["left_click"])

    def test_middle_finger_contact_selects_right_click(self):
        state = GestureState(Settings(click_cooldown=0))
        pinched = hand()
        pinched[8] = SimpleNamespace(x=0.60, y=0.8)
        pinched[12] = SimpleNamespace(x=0.31, y=0.5)
        state.evaluate(pinched, 1.0)
        state.evaluate(pinched, 1.2)
        action = state.evaluate(hand(), 1.21)
        self.assertTrue(action["right_click"])
        self.assertFalse(action["left_click"])

    def test_left_drag_holds_and_releases_button(self):
        state = GestureState(Settings(click_cooldown=0, drag_hold_time=0.5))
        pinched = hand()
        pinched[8] = SimpleNamespace(x=0.31, y=0.5)
        pinched[12] = SimpleNamespace(x=0.5, y=0.8)
        state.evaluate(pinched, 1.0)
        dragging = state.evaluate(pinched, 1.51)
        self.assertTrue(dragging["left_down"])
        self.assertTrue(dragging["dragging"])
        released = state.evaluate(hand(), 1.6)
        self.assertTrue(released["left_up"])
        self.assertFalse(released["left_click"])
        self.assertFalse(released["dragging"])

    def test_right_drag_holds_and_releases_button(self):
        state = GestureState(Settings(click_cooldown=0, drag_hold_time=0.5))
        pinched = hand()
        pinched[8] = SimpleNamespace(x=0.55, y=0.8)
        pinched[12] = SimpleNamespace(x=0.31, y=0.5)
        state.evaluate(pinched, 1.0)
        dragging = state.evaluate(pinched, 1.51)
        self.assertTrue(dragging["right_down"])
        self.assertTrue(dragging["dragging"])
        # Sum izmedu startnog i release praga ne smije prekinuti drag.
        pinched[12] = SimpleNamespace(x=0.54, y=0.5)
        noisy = state.evaluate(pinched, 1.55)
        self.assertTrue(noisy["dragging"])
        self.assertFalse(noisy["right_up"])
        # Ni kratko priblizavanje kaziprsta ne smije drag pretvoriti u scroll.
        pinched[8] = SimpleNamespace(x=0.31, y=0.5)
        noisy = state.evaluate(pinched, 1.58)
        self.assertEqual(noisy["mode"], "DRAG R")
        released = state.evaluate(hand(), 1.6)
        self.assertTrue(released["right_up"])
        self.assertFalse(released["right_click"])

    def test_three_finger_contact_selects_scroll_mode(self):
        state = GestureState(Settings(scroll_interval=0, scroll_dead_zone=0))
        gesture = hand()
        gesture[8] = SimpleNamespace(x=0.31, y=0.5)
        gesture[6] = SimpleNamespace(x=0.45, y=0.5)
        gesture[12] = SimpleNamespace(x=0.32, y=0.5)
        gesture[10] = SimpleNamespace(x=0.55, y=0.5)
        gesture[16] = SimpleNamespace(x=0.60, y=0.7)
        gesture[14] = SimpleNamespace(x=0.60, y=0.6)
        gesture[20] = SimpleNamespace(x=0.65, y=0.7)
        gesture[18] = SimpleNamespace(x=0.65, y=0.6)
        first = state.evaluate(gesture, 1.0)
        self.assertEqual(first["mode"], "SCROLL")
        self.assertEqual(first["scroll"], 0)
        for index in (0, 5, 9, 13, 17):
            gesture[index] = SimpleNamespace(
                x=gesture[index].x, y=gesture[index].y - 0.1
            )
        self.assertGreater(state.evaluate(gesture, 1.1)["scroll"], 0)

    def test_open_hand_moves_using_palm_center(self):
        state = GestureState(Settings())
        gesture = hand()
        for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)):
            gesture[tip] = SimpleNamespace(x=0.75, y=0.25)
            gesture[pip] = SimpleNamespace(x=0.65, y=0.5)
        self.assertTrue(state.evaluate(gesture, 1.0)["move"])
        x, y = palm_center(gesture)
        self.assertGreaterEqual(x, 0)
        self.assertGreaterEqual(y, 0)


if __name__ == "__main__":
    unittest.main()
