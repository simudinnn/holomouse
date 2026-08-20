"""HoloMouse - upravljanje pokazivacem misa gestama jedne ruke."""

from __future__ import annotations

import argparse
import math
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Sequence, Tuple
from urllib.error import URLError
from urllib.request import urlretrieve


Point = Tuple[float, float]
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)
HAND_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
)


@dataclass(frozen=True)
class Settings:
    camera: int = 0
    detection_confidence: float = 0.65
    tracking_confidence: float = 0.65
    active_margin: float = 0.12
    active_top: float = 0.30
    active_bottom: float = 0.08
    smoothing: float = 0.28
    cursor_dead_zone: float = 9.0
    max_cursor_speed: float = 2400.0
    pinch_threshold: float = 0.72
    release_threshold: float = 0.84
    drag_release_threshold: float = 0.95
    open_hand_threshold: float = 0.82
    click_hold_time: float = 0.06
    drag_hold_time: float = 0.55
    click_cooldown: float = 0.10
    scroll_gain: float = 900.0
    scroll_dead_zone: float = 0.004
    scroll_interval: float = 0.035


def distance(a: Any, b: Any) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def normalized_pinch(landmarks: Sequence[Any], tip: int) -> float:
    """Udaljenost palca i prsta relativno sirini dlana."""
    palm_width = max(distance(landmarks[5], landmarks[17]), 1e-6)
    return distance(landmarks[4], landmarks[tip]) / palm_width


def finger_up(landmarks: Sequence[Any], tip: int, pip: int) -> bool:
    """Za uspravnu kameru: vrh prsta je iznad srednjeg zgloba."""
    return landmarks[tip].y < landmarks[pip].y


def palm_center(landmarks: Sequence[Any]) -> Point:
    """Stabilna sredina dlana iz zapesca i cetiri korijena prstiju."""
    indices = (0, 5, 9, 13, 17)
    return (
        sum(landmarks[index].x for index in indices) / len(indices),
        sum(landmarks[index].y for index in indices) / len(indices),
    )


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class GestureState:
    """Pretvara landmarkove u akcije i pamti rubove gesti."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.left_dragging = False
        self.right_dragging = False
        self.left_contact = False
        self.right_contact = False
        self.last_left_click = 0.0
        self.last_right_click = 0.0
        self.candidate = "NONE"
        self.candidate_since = 0.0
        self.previous_scroll_y: Optional[float] = None
        self.last_scroll = 0.0

    def evaluate(self, landmarks: Sequence[Any], now: float) -> dict[str, Any]:
        index_up = finger_up(landmarks, 8, 6)
        middle_up = finger_up(landmarks, 12, 10)
        ring_up = finger_up(landmarks, 16, 14)
        pinky_up = finger_up(landmarks, 20, 18)
        left_distance = normalized_pinch(landmarks, 8)
        right_distance = normalized_pinch(landmarks, 12)

        left_click = False
        right_click = False
        left_down = False
        right_down = False
        left_up = False
        right_up = False

        # Histereza: kontakt pocinje na pinch pragu, ali se prekida tek
        # na vecem release pragu. Time sitan sum landmarkova ne prekida drag.
        left_release = (
            self.settings.drag_release_threshold
            if self.left_dragging else self.settings.release_threshold
        )
        right_release = (
            self.settings.drag_release_threshold
            if self.right_dragging else self.settings.release_threshold
        )
        if left_distance < self.settings.pinch_threshold:
            self.left_contact = True
        elif left_distance > left_release:
            self.left_contact = False
        if right_distance < self.settings.pinch_threshold:
            self.right_contact = True
        elif right_distance > right_release:
            self.right_contact = False

        left_pinched = self.left_contact
        right_pinched = self.right_contact
        # Aktivni drag ima prednost nad ostalim gestama sve do jasnog
        # otpustanja njegovog para prstiju.
        if self.left_dragging and left_pinched:
            candidate = "LEFT"
        elif self.right_dragging and right_pinched:
            candidate = "RIGHT"
        elif left_pinched and right_pinched:
            candidate = "SCROLL"
        elif left_pinched:
            candidate = "LEFT"
        elif right_pinched:
            candidate = "RIGHT"
        else:
            candidate = "NONE"

        if candidate != self.candidate:
            previous = self.candidate
            held_for = now - self.candidate_since
            if previous == "LEFT":
                if self.left_dragging:
                    left_up = True
                    self.left_dragging = False
                elif candidate == "NONE" and held_for >= self.settings.click_hold_time:
                    if now - self.last_left_click >= self.settings.click_cooldown:
                        left_click = True
                        self.last_left_click = now
            elif previous == "RIGHT":
                if self.right_dragging:
                    right_up = True
                    self.right_dragging = False
                elif candidate == "NONE" and held_for >= self.settings.click_hold_time:
                    if now - self.last_right_click >= self.settings.click_cooldown:
                        right_click = True
                        self.last_right_click = now
            self.candidate = candidate
            self.candidate_since = now

        held_for = now - self.candidate_since
        if candidate == "LEFT" and held_for >= self.settings.drag_hold_time and not self.left_dragging:
            left_down = True
            self.left_dragging = True
        if candidate == "RIGHT" and held_for >= self.settings.drag_hold_time and not self.right_dragging:
            right_down = True
            self.right_dragging = True

        scroll_mode = candidate == "SCROLL"
        scroll = 0
        scroll_y = palm_center(landmarks)[1]
        if scroll_mode:
            if self.previous_scroll_y is not None and now - self.last_scroll >= self.settings.scroll_interval:
                delta = self.previous_scroll_y - scroll_y
                if abs(delta) >= self.settings.scroll_dead_zone:
                    scroll = round(delta * self.settings.scroll_gain)
                    if scroll == 0:
                        scroll = 1 if delta > 0 else -1
                    self.last_scroll = now
            self.previous_scroll_y = scroll_y
        else:
            self.previous_scroll_y = None

        open_hand = (
            index_up and middle_up and ring_up and pinky_up
            and left_distance > self.settings.open_hand_threshold
            and right_distance > self.settings.open_hand_threshold
            and not left_pinched and not right_pinched
        )
        return {
            "move": open_hand,
            "left_click": left_click,
            "right_click": right_click,
            "left_down": left_down,
            "right_down": right_down,
            "left_up": left_up,
            "right_up": right_up,
            "dragging": self.left_dragging or self.right_dragging,
            "scroll": scroll,
            "mode": (
                "SCROLL" if scroll_mode else
                "DRAG L" if self.left_dragging else
                "DRAG R" if self.right_dragging else
                "LEFT HOLD" if candidate == "LEFT" else
                "RIGHT HOLD" if candidate == "RIGHT" else
                "MOVE (PALM)" if open_hand else "IDLE"
            ),
        }


class HoloMouse:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.gestures = GestureState(settings)
        self.cursor_x: Optional[float] = None
        self.cursor_y: Optional[float] = None
        self.last_cursor_time: Optional[float] = None

    def camera_to_screen(self, point: Point, screen: Point) -> Point:
        margin = self.settings.active_margin
        x = clamp((point[0] - margin) / (1 - 2 * margin), 0.0, 1.0)
        usable_height = 1 - self.settings.active_top - self.settings.active_bottom
        y = clamp((point[1] - self.settings.active_top) / usable_height, 0.0, 1.0)
        return x * (screen[0] - 1), y * (screen[1] - 1)

    def seed_cursor(self, point: Point, now: Optional[float] = None) -> None:
        self.cursor_x, self.cursor_y = point
        self.last_cursor_time = time.monotonic() if now is None else now

    def smooth(self, target: Point, now: Optional[float] = None) -> Point:
        """FPS-neovisan filter s mrtvom zonom i ogranicenjem brzine."""
        now = time.monotonic() if now is None else now
        if self.cursor_x is None or self.cursor_y is None:
            self.cursor_x, self.cursor_y = target
            self.last_cursor_time = now
        else:
            elapsed = clamp(now - (self.last_cursor_time or now), 1 / 240, 0.1)
            self.last_cursor_time = now
            dx = target[0] - self.cursor_x
            dy = target[1] - self.cursor_y
            remaining = math.hypot(dx, dy)

            # Sitno podrhtavanje dlana ne smije micati pokazivac.
            if remaining <= self.settings.cursor_dead_zone:
                return self.cursor_x, self.cursor_y

            usable_distance = remaining - self.settings.cursor_dead_zone
            response_time = 0.04 + (1.0 - self.settings.smoothing) * 0.24
            alpha = 1.0 - math.exp(-elapsed / response_time)
            step = usable_distance * alpha
            step = min(step, self.settings.max_cursor_speed * elapsed)
            self.cursor_x += dx / remaining * step
            self.cursor_y += dy / remaining * step
        return self.cursor_x, self.cursor_y


class CursorMotor:
    """Interpolira cilj kamere na 120 Hz, neovisno o FPS-u kamere."""

    def __init__(self, controller: HoloMouse, pyautogui: Any, rate: float = 120.0) -> None:
        self.controller = controller
        self.pyautogui = pyautogui
        self.interval = 1.0 / rate
        self.target: Optional[Point] = None
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        current = pyautogui.position()
        controller.seed_cursor((float(current.x), float(current.y)))
        self.thread = threading.Thread(target=self._run, name="cursor-motor", daemon=True)
        self.thread.start()

    def set_target(self, target: Point) -> None:
        with self.lock:
            self.target = target

    def pause(self) -> None:
        with self.lock:
            self.target = None

    def close(self) -> None:
        self.stopped.set()
        self.thread.join(timeout=1.0)

    def _run(self) -> None:
        next_tick = time.perf_counter()
        while not self.stopped.is_set():
            with self.lock:
                target = self.target
            if target is not None:
                x, y = self.controller.smooth(target, time.monotonic())
                self.pyautogui.moveTo(round(x), round(y), _pause=False)
            next_tick += self.interval
            delay = next_tick - time.perf_counter()
            if delay > 0:
                self.stopped.wait(delay)
            else:
                next_tick = time.perf_counter()


def draw_help(cv2: Any, frame: Any, mode: str, fps: float) -> None:
    lines = [
        f"HoloMouse | {mode} | {fps:.0f} FPS",
        "Otvorena saka: pomicanje dlanom",
        "Palac + kaziprst: lijevi klik",
        "Palac + srednji: desni klik",
        "Palac + kaziprst + srednji: scroll",
        "Brzi dodir/otpust: klik (2x = double-click)",
        "Drzi 0.55 s: click & drag",
        "Q ili ESC: izlaz",
    ]
    for index, line in enumerate(lines):
        y = 28 + index * 25
        cv2.putText(frame, line, (14, y), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (20, 20, 20), 4, cv2.LINE_AA)
        cv2.putText(frame, line, (14, y), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (80, 255, 120), 1, cv2.LINE_AA)


def draw_hand(cv2: Any, frame: Any, landmarks: Sequence[Any]) -> None:
    height, width = frame.shape[:2]
    points = [(round(item.x * width), round(item.y * height)) for item in landmarks]
    for start, end in HAND_CONNECTIONS:
        cv2.line(frame, points[start], points[end], (255, 180, 40), 2, cv2.LINE_AA)
    for point in points:
        cv2.circle(frame, point, 4, (80, 255, 120), -1, cv2.LINE_AA)


def ensure_model() -> Path:
    model_path = Path(__file__).resolve().parent / "models" / "hand_landmarker.task"
    if model_path.exists() and model_path.stat().st_size > 1_000_000:
        return model_path
    model_path.parent.mkdir(exist_ok=True)
    print("Prvo pokretanje: preuzimam MediaPipe model ruke...")
    try:
        urlretrieve(MODEL_URL, model_path)
    except (OSError, URLError) as exc:
        model_path.unlink(missing_ok=True)
        raise SystemExit(
            "Ne mogu preuzeti model. Provjerite internetsku vezu i ponovno pokrenite program."
        ) from exc
    return model_path


def run(settings: Settings) -> None:
    try:
        import cv2
        import mediapipe as mp
        import pyautogui
    except ImportError as exc:
        raise SystemExit(
            f"Nedostaje paket '{exc.name}'. Pokrenite: pip install -r requirements.txt"
        ) from exc

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.01
    screen = pyautogui.size()
    model_path = ensure_model()
    camera = cv2.VideoCapture(settings.camera, cv2.CAP_DSHOW)
    if not camera.isOpened():
        camera.release()
        camera = cv2.VideoCapture(settings.camera)
    if not camera.isOpened():
        raise SystemExit(f"Ne mogu otvoriti kameru broj {settings.camera}.")

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    controller = HoloMouse(settings)
    cursor_motor = CursorMotor(controller, pyautogui)
    options = mp.tasks.vision.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=settings.detection_confidence,
        min_hand_presence_confidence=settings.detection_confidence,
        min_tracking_confidence=settings.tracking_confidence,
    )
    last_frame = time.monotonic()
    fps = 0.0

    try:
        with mp.tasks.vision.HandLandmarker.create_from_options(options) as landmarker:
            started_at = time.monotonic()
            previous_timestamp_ms = -1
            while True:
                ok, frame = camera.read()
                if not ok:
                    break
                frame = cv2.flip(frame, 1)
                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
                timestamp_ms = max(round((time.monotonic() - started_at) * 1000), previous_timestamp_ms + 1)
                previous_timestamp_ms = timestamp_ms
                result = landmarker.detect_for_video(mp_image, timestamp_ms)
                now = time.monotonic()
                elapsed = max(now - last_frame, 1e-6)
                fps = fps * 0.9 + (1 / elapsed) * 0.1
                last_frame = now
                mode = "NO HAND"

                if result.hand_landmarks:
                    landmarks = result.hand_landmarks[0]
                    action = controller.gestures.evaluate(landmarks, now)
                    mode = action["mode"]
                    if action["left_click"]:
                        pyautogui.click(button="left", _pause=False)
                        mode = "LEFT CLICK"
                    if action["right_click"]:
                        pyautogui.click(button="right", _pause=False)
                        mode = "RIGHT CLICK"
                    if action["left_down"]:
                        pyautogui.mouseDown(button="left", _pause=False)
                        mode = "DRAG L"
                    if action["right_down"]:
                        pyautogui.mouseDown(button="right", _pause=False)
                        mode = "DRAG R"
                    if action["left_up"]:
                        pyautogui.mouseUp(button="left", _pause=False)
                    if action["right_up"]:
                        pyautogui.mouseUp(button="right", _pause=False)
                    if action["move"] or action["dragging"]:
                        target = controller.camera_to_screen(
                            palm_center(landmarks), (screen.width, screen.height)
                        )
                        cursor_motor.set_target(target)
                    else:
                        cursor_motor.pause()
                    if action["scroll"]:
                        pyautogui.scroll(action["scroll"], _pause=False)

                    draw_hand(cv2, frame, landmarks)
                else:
                    cursor_motor.pause()

                height, width = frame.shape[:2]
                margin = settings.active_margin
                cv2.rectangle(
                    frame,
                    (round(width * margin), round(height * settings.active_top)),
                    (round(width * (1 - margin)), round(height * (1 - settings.active_bottom))),
                    (255, 180, 40),
                    2,
                )
                draw_help(cv2, frame, mode, fps)
                cv2.imshow("HoloMouse", frame)
                key = cv2.waitKey(1) & 0xFF
                if key in (27, ord("q"), ord("Q")):
                    break
    except pyautogui.FailSafeException:
        print("Sigurnosno zaustavljanje: pokazivac je pomaknut u kut zaslona.")
    finally:
        cursor_motor.close()
        if controller.gestures.left_dragging:
            pyautogui.mouseUp(button="left", _pause=False)
        if controller.gestures.right_dragging:
            pyautogui.mouseUp(button="right", _pause=False)
        camera.release()
        cv2.destroyAllWindows()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Upravljanje misem gestama ruke preko kamere")
    parser.add_argument("--camera", type=int, default=0, help="indeks kamere (zadano: 0)")
    parser.add_argument("--smoothing", type=float, default=0.28, help="0-1; vise je brze, manje je mirnije")
    parser.add_argument("--dead-zone", type=float, default=9.0, help="ignorirani sitni pomaci u pikselima")
    parser.add_argument("--max-speed", type=float, default=2400.0, help="najveca brzina misa u pikselima/sekundi")
    parser.add_argument("--margin", type=float, default=0.12, help="margina aktivnog podrucja kamere")
    parser.add_argument("--top-margin", type=float, default=0.30, help="gornji rub aktivnog podrucja")
    parser.add_argument("--bottom-margin", type=float, default=0.08, help="donji rub aktivnog podrucja")
    parser.add_argument("--scroll-speed", type=float, default=900.0, help="brzina scrolla (zadano: 900)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not 0 < args.smoothing <= 1:
        raise SystemExit("--smoothing mora biti veci od 0 i najvise 1")
    if not 0 <= args.margin < 0.45:
        raise SystemExit("--margin mora biti izmedu 0 i 0.45")
    if args.top_margin < 0 or args.bottom_margin < 0 or args.top_margin + args.bottom_margin >= 0.8:
        raise SystemExit("okomite margine nisu valjane")
    if args.scroll_speed <= 0:
        raise SystemExit("--scroll-speed mora biti veci od 0")
    if args.dead_zone < 0:
        raise SystemExit("--dead-zone ne smije biti negativan")
    if args.max_speed <= 0:
        raise SystemExit("--max-speed mora biti veci od 0")
    run(Settings(
        camera=args.camera,
        smoothing=args.smoothing,
        active_margin=args.margin,
        active_top=args.top_margin,
        active_bottom=args.bottom_margin,
        scroll_gain=args.scroll_speed,
        cursor_dead_zone=args.dead_zone,
        max_cursor_speed=args.max_speed,
    ))


if __name__ == "__main__":
    main()
