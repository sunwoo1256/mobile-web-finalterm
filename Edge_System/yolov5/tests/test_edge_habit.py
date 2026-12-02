"""F1 습관 판정 함수 테스트 (habit.py): 가짜 관절 좌표로 모델 없이 실행한다

실행 (Edge_System/yolov5 폴더에서): python -m unittest discover -s tests -p "test_edge_habit.py" -v

기준 자세 (픽셀 좌표, y는 아래로 증가)
  어깨: (200, 300) ~ (400, 300)  → 어깨 너비 200, 어깨 중간점 (300, 300)
  코:   (300, 200)               → pitch_ratio = (300 - 200) / 200 = 0.5
  눈:   (280, 190), (320, 190)   → 눈 중간점 x = 300, 두 눈 사이 40 → yaw = (300 - 300) / 40 = 0
  손목: (220, 500), (380, 500)   → 코와의 거리가 멀다
"""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

import habit
from changedetection import ChangeDetection
from habit import (
    FACE_TOUCH,
    GAZE_AWAY,
    HEAD_DOWN,
    PHONE,
    DebugPrinter,
    HabitConfig,
    HabitJudge,
    HabitTracker,
    PitchCalibrator,
    PoseEstimator,
    debug_lines,
    draw_debug,
    face_touch,
    head_pitch,
    head_yaw,
    largest_person,
    phone_seen,
    pitch_ratio,
    shoulder_width,
)


def make_kp(**overrides):
    """기준 자세 관절 좌표. overrides로 관절을 바꾼다: nose=(x, y) 또는 nose=None(신뢰도 0)"""
    kp = np.zeros((17, 3), dtype=float)
    base = {
        "nose": (300, 200),
        "l_eye": (280, 190),
        "r_eye": (320, 190),
        "l_ear": (260, 190),
        "r_ear": (340, 190),
        "l_shoulder": (200, 300),
        "r_shoulder": (400, 300),
        "l_wrist": (220, 500),
        "r_wrist": (380, 500),
    }
    index = {
        "nose": habit.NOSE,
        "l_eye": habit.L_EYE,
        "r_eye": habit.R_EYE,
        "l_ear": habit.L_EAR,
        "r_ear": habit.R_EAR,
        "l_shoulder": habit.L_SHOULDER,
        "r_shoulder": habit.R_SHOULDER,
        "l_wrist": habit.L_WRIST,
        "r_wrist": habit.R_WRIST,
    }
    base.update(overrides)
    for name, xy in base.items():
        if xy is not None:
            kp[index[name]] = [xy[0], xy[1], 0.9]
    return kp


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class ShoulderWidthTest(unittest.TestCase):
    def test_width(self):
        self.assertAlmostEqual(shoulder_width(make_kp()), 200)

    def test_missing_shoulder_returns_none(self):
        self.assertIsNone(shoulder_width(make_kp(l_shoulder=None)))

    def test_low_confidence_shoulder_is_ignored(self):
        kp = make_kp()
        kp[habit.R_SHOULDER][2] = 0.49
        self.assertIsNone(shoulder_width(kp, min_conf=0.5))
        self.assertAlmostEqual(shoulder_width(kp, min_conf=0.4), 200)

    def test_zero_width_returns_none(self):
        self.assertIsNone(shoulder_width(make_kp(l_shoulder=(300, 300), r_shoulder=(300, 300))))

    def test_no_person_returns_none(self):
        self.assertIsNone(shoulder_width(None))


class HeadYawTest(unittest.TestCase):
    def test_facing_front_is_zero(self):
        self.assertAlmostEqual(head_yaw(make_kp()), 0.0)

    def test_turning_head_moves_nose_sideways(self):
        # 코가 눈 중간점에서 오른쪽으로 12px → 12 / 40 = 0.3
        self.assertAlmostEqual(head_yaw(make_kp(nose=(312, 200))), 0.3)
        self.assertAlmostEqual(head_yaw(make_kp(nose=(288, 200))), -0.3)

    def test_turning_narrows_eye_distance(self):
        # 고개를 돌리면 두 눈 사이가 좁아진다: 눈 (290, 310) → 중간점 300, 거리 20, 코 312 → 12 / 20 = 0.6
        self.assertAlmostEqual(head_yaw(make_kp(nose=(312, 200), l_eye=(290, 190), r_eye=(310, 190))), 0.6)

    def test_ears_are_not_needed(self):
        # 고개를 돌리면 반대쪽 귀가 가려진다 (측정에서 신뢰도 0.00) → 귀 없이도 판정
        self.assertAlmostEqual(head_yaw(make_kp(nose=(312, 200), l_ear=None, r_ear=None)), 0.3)

    def test_shoulders_are_not_needed(self):
        # 휴대폰을 든 팔이 어깨를 가려도 판정 (측정에서 어깨 신뢰도 0.40)
        self.assertAlmostEqual(head_yaw(make_kp(r_shoulder=None)), 0.0)

    def test_one_eye_hidden_is_profile(self):
        # 크게 돌리면 코가 움직이는 쪽의 눈이 가려진다 (측정에서 신뢰도 0.15 ~ 0.37) → 옆얼굴로 보고 ±1.0
        # 이 좌표에서 화면 오른쪽(x=320) 눈은 r_eye. 코가 오른쪽(+)으로 가면 r_eye가 가려진다
        self.assertEqual(head_yaw(make_kp(r_eye=None, nose=(312, 200))), habit.PROFILE_YAW)
        self.assertEqual(head_yaw(make_kp(l_eye=None, nose=(288, 200))), -habit.PROFILE_YAW)

    def test_profile_sign_matches_turn_direction(self):
        # 오른쪽으로 돌리는 중 (+0.3) → 더 돌려서 오른쪽 눈이 가려져도 + 유지
        self.assertGreater(head_yaw(make_kp(nose=(312, 200))), 0)
        self.assertGreater(head_yaw(make_kp(nose=(318, 200), r_eye=None)), 0)
        # 왼쪽도 같은 방식
        self.assertLess(head_yaw(make_kp(nose=(288, 200))), 0)
        self.assertLess(head_yaw(make_kp(nose=(282, 200), l_eye=None)), 0)

    def test_both_eyes_missing_is_undecidable(self):
        self.assertIsNone(head_yaw(make_kp(l_eye=None, r_eye=None)))

    def test_nose_missing_is_undecidable(self):
        self.assertIsNone(head_yaw(make_kp(nose=None)))

    def test_zero_eye_distance_is_undecidable(self):
        self.assertIsNone(head_yaw(make_kp(l_eye=(300, 190), r_eye=(300, 190))))


class HeadPitchTest(unittest.TestCase):
    def test_pitch_ratio_upright(self):
        self.assertAlmostEqual(pitch_ratio(make_kp()), 0.5)

    def test_head_down_lowers_ratio(self):
        # 코가 40px 내려옴 → (300 - 240) / 200 = 0.3
        self.assertAlmostEqual(pitch_ratio(make_kp(nose=(300, 240))), 0.3)

    def test_drop_relative_to_baseline(self):
        # 기준 0.5 → 현재 0.3 : 40% 감소
        self.assertAlmostEqual(head_pitch(make_kp(nose=(300, 240)), baseline=0.5), 0.4)
        self.assertAlmostEqual(head_pitch(make_kp(), baseline=0.5), 0.0)

    def test_head_up_gives_negative_drop(self):
        self.assertLess(head_pitch(make_kp(nose=(300, 180)), baseline=0.5), 0)

    def test_no_baseline_is_undecidable(self):
        self.assertIsNone(head_pitch(make_kp(), baseline=None))
        self.assertIsNone(head_pitch(make_kp(), baseline=0))

    def test_nose_missing_is_undecidable(self):
        self.assertIsNone(pitch_ratio(make_kp(nose=None)))
        self.assertIsNone(head_pitch(make_kp(nose=None), baseline=0.5))


class FaceTouchTest(unittest.TestCase):
    def test_hands_down_is_far(self):
        # 가까운 손목 (220, 500): 거리 sqrt(80² + 300²) ≈ 310.5 → / 200
        self.assertAlmostEqual(face_touch(make_kp()), (80**2 + 300**2) ** 0.5 / 200)

    def test_hand_on_chin(self):
        # 오른손이 코 40px 아래 → 40 / 200 = 0.2
        self.assertAlmostEqual(face_touch(make_kp(r_wrist=(300, 240))), 0.2)

    def test_uses_nearest_visible_wrist(self):
        self.assertAlmostEqual(face_touch(make_kp(l_wrist=None, r_wrist=(300, 260))), 0.3)

    def test_both_wrists_missing_is_undecidable(self):
        self.assertIsNone(face_touch(make_kp(l_wrist=None, r_wrist=None)))

    def test_nose_missing_is_undecidable(self):
        self.assertIsNone(face_touch(make_kp(nose=None)))

    def test_wrist_uses_its_own_confidence(self):
        # 얼굴을 만지면 손목이 가려져 신뢰도가 낮다 (측정에서 0.16 ~ 0.45)
        kp = make_kp(l_wrist=None, r_wrist=(300, 240))
        kp[habit.R_WRIST][2] = 0.2
        self.assertIsNone(face_touch(kp, min_conf=0.5))
        self.assertAlmostEqual(face_touch(kp, min_conf=0.5, wrist_conf=0.15), 0.2)
        self.assertIsNone(face_touch(kp, min_conf=0.5, wrist_conf=0.25))

    def test_wrist_conf_does_not_lower_other_joints(self):
        kp = make_kp()
        kp[habit.NOSE][2] = 0.3
        self.assertIsNone(face_touch(kp, min_conf=0.5, wrist_conf=0.15))


class PhoneSeenTest(unittest.TestCase):
    NAMES = ["person", "cell phone", "cup"]

    def test_phone_detected(self):
        self.assertTrue(phone_seen([1, 1, 0], self.NAMES))

    def test_phone_not_detected(self):
        self.assertFalse(phone_seen([1, 0, 1], self.NAMES))

    def test_no_phone_class(self):
        self.assertFalse(phone_seen([1, 1], ["person", "cup"]))


class HabitConfigTest(unittest.TestCase):
    def test_defaults(self):
        c = HabitConfig.from_env({})
        self.assertEqual(
            (c.yaw_threshold, c.pitch_drop, c.touch_ratio, c.kp_conf, c.wrist_conf, c.calib_sec, c.pose_every_n),
            (0.2, 0.3, 0.7, 0.5, 0.15, 3.0, 2),
        )

    def test_reads_env(self):
        env = {"YAW_THRESHOLD": "0.4", "PITCH_DROP": "0.2", "TOUCH_RATIO": "0.5",
               "KP_CONF": "0.3", "WRIST_CONF": "0.1", "CALIB_SEC": "5", "POSE_EVERY_N": "3"}
        c = HabitConfig.from_env(env)
        self.assertEqual(
            (c.yaw_threshold, c.pitch_drop, c.touch_ratio, c.kp_conf, c.wrist_conf, c.calib_sec, c.pose_every_n),
            (0.4, 0.2, 0.5, 0.3, 0.1, 5.0, 3),
        )

    def test_pose_every_n_is_at_least_one(self):
        self.assertEqual(HabitConfig.from_env({"POSE_EVERY_N": "0"}).pose_every_n, 1)


class PitchCalibratorTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.cal = PitchCalibrator(calib_sec=3, clock=self.clock)

    def feed(self, ratios, step=0.5):
        for r in ratios:
            self.cal.add(r)
            self.clock.t += step

    def test_no_baseline_before_calib_time(self):
        self.feed([0.5, 0.5, 0.5])  # 0.0, 0.5, 1.0초
        self.assertIsNone(self.cal.baseline)
        self.assertAlmostEqual(self.cal.remaining(), 3 - 1.5)

    def test_baseline_is_median(self):
        # 0초~3초 동안 7개, 중간에 튀는 값(0.1)이 있어도 중앙값은 0.5
        self.feed([0.5, 0.52, 0.1, 0.5, 0.48, 0.5, 0.51])
        self.assertAlmostEqual(self.cal.baseline, 0.5)
        self.assertEqual(self.cal.remaining(), 0)

    def test_timer_starts_at_first_visible_frame(self):
        self.feed([None] * 10)  # 5초 동안 사람이 안 보임
        self.assertIsNone(self.cal.started)
        self.assertEqual(self.cal.remaining(), 3)

    def test_baseline_is_fixed_after_calibration(self):
        self.feed([0.5] * 7)
        self.feed([0.2] * 10)
        self.assertAlmostEqual(self.cal.baseline, 0.5)

    def test_reset(self):
        self.feed([0.5] * 7)
        self.cal.reset()
        self.assertIsNone(self.cal.baseline)
        self.feed([0.4] * 7)
        self.assertAlmostEqual(self.cal.baseline, 0.4)


class HabitJudgeTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.judge = HabitJudge(HabitConfig(calib_sec=1), clock=self.clock)

    def calibrate(self):
        for _ in range(3):
            self.judge.update(make_kp())
            self.clock.t += 0.5

    def test_good_posture_is_all_normal(self):
        self.calibrate()
        r = self.judge.update(make_kp())
        self.assertEqual(r.states, {GAZE_AWAY: False, HEAD_DOWN: False, FACE_TOUCH: False, PHONE: False})
        self.assertEqual(r.active(), [])

    def test_head_down_is_undecidable_while_calibrating(self):
        r = self.judge.update(make_kp(nose=(300, 260)))
        self.assertIsNone(r.states[HEAD_DOWN])
        self.assertFalse(r.states[GAZE_AWAY])

    def test_profile_face_is_gaze_away(self):
        self.calibrate()
        self.assertEqual(self.judge.update(make_kp(r_eye=None, nose=(312, 200))).active(), [GAZE_AWAY])

    def test_each_habit(self):
        self.calibrate()
        self.assertEqual(self.judge.update(make_kp(nose=(360, 200))).active(), [GAZE_AWAY])
        self.assertEqual(self.judge.update(make_kp(nose=(300, 240))).active(), [HEAD_DOWN])
        self.assertEqual(self.judge.update(make_kp(r_wrist=(300, 240))).active(), [FACE_TOUCH])
        self.assertEqual(self.judge.update(make_kp(), phone=True).active(), [PHONE])

    def test_yaw_boundary(self):
        # 임계값 0.2 '초과'일 때만 습관: 코 308 → 8 / 40 = 0.2는 정상, 308.2 → 0.205는 습관
        self.calibrate()
        self.assertFalse(self.judge.update(make_kp(nose=(308, 200))).states[GAZE_AWAY])
        self.assertTrue(self.judge.update(make_kp(nose=(308.2, 200))).states[GAZE_AWAY])

    def test_pitch_boundary(self):
        # 기준 0.5, PITCH_DROP 0.3 '이상'이면 습관: 0.35(감소 0.3)는 습관, 0.36(감소 0.28)은 정상
        self.calibrate()
        self.assertTrue(self.judge.update(make_kp(nose=(300, 230))).states[HEAD_DOWN])
        self.assertFalse(self.judge.update(make_kp(nose=(300, 228))).states[HEAD_DOWN])

    def test_touch_boundary(self):
        # TOUCH_RATIO 0.7 '이하'면 습관: 거리 140(0.7)은 습관, 144(0.72)는 정상
        self.calibrate()
        self.assertTrue(self.judge.update(make_kp(r_wrist=(300, 340))).states[FACE_TOUCH])
        self.assertFalse(self.judge.update(make_kp(r_wrist=(300, 344))).states[FACE_TOUCH])

    def test_low_confidence_joints_are_undecidable(self):
        self.calibrate()
        kp = make_kp(nose=(360, 200))
        kp[habit.NOSE][2] = 0.3  # 코 신뢰도 부족 → 시선·고개·얼굴 모두 판정 불가
        r = self.judge.update(kp)
        self.assertEqual(r.states, {GAZE_AWAY: None, HEAD_DOWN: None, FACE_TOUCH: None, PHONE: False})
        self.assertEqual(r.active(), [])

    def test_no_person_is_undecidable(self):
        self.calibrate()
        r = self.judge.update(None, phone=True)
        self.assertIsNone(r.states[GAZE_AWAY])
        self.assertTrue(r.states[PHONE])  # 휴대폰은 포즈와 상관없이 판정

    def test_custom_threshold(self):
        judge = HabitJudge(HabitConfig(yaw_threshold=0.4, calib_sec=0), clock=self.clock)
        self.assertFalse(judge.update(make_kp(nose=(312, 200))).states[GAZE_AWAY])  # 0.3 < 0.4

    def test_reset_recalibrates(self):
        self.calibrate()
        self.judge.reset()
        self.assertIsNone(self.judge.update(make_kp()).states[HEAD_DOWN])


class FakeResult:
    def __init__(self, kps, boxes):
        self.keypoints = None if kps is None else mock.Mock(data=FakeTensor(kps))
        self.boxes = mock.Mock(xyxy=FakeTensor(boxes))


class FakeTensor:
    def __init__(self, array):
        self.array = np.array(array, dtype=float)

    def __len__(self):
        return len(self.array)

    def cpu(self):
        return self

    def numpy(self):
        return self.array


class FakePoseModel:
    """ultralytics YOLO 대신 쓰는 가짜 모델: 호출 횟수를 세고 정해 둔 결과를 돌려준다"""

    def __init__(self, results):
        self.results = results
        self.calls = 0

    def __call__(self, frame, verbose=False):
        result = self.results[min(self.calls, len(self.results) - 1)]
        self.calls += 1
        return [result]


class PoseEstimatorTest(unittest.TestCase):
    def test_largest_person(self):
        small, big = make_kp(nose=(1, 1)), make_kp(nose=(2, 2))
        chosen = largest_person([small, big], [[0, 0, 50, 50], [0, 0, 200, 300]])
        self.assertEqual(chosen[habit.NOSE][0], 2)

    def test_largest_person_empty(self):
        self.assertIsNone(largest_person([], []))

    def test_picks_largest_person_from_model(self):
        model = FakePoseModel([FakeResult([make_kp(nose=(1, 1)), make_kp(nose=(2, 2))],
                                          [[0, 0, 10, 10], [0, 0, 100, 100]])])
        kp = PoseEstimator(every_n=1, model=model)(np.zeros((10, 10, 3)))
        self.assertEqual(kp[habit.NOSE][0], 2)

    def test_runs_model_every_n_frames_and_reuses_result(self):
        model = FakePoseModel([FakeResult([make_kp()], [[0, 0, 10, 10]])])
        pose = PoseEstimator(every_n=2, model=model)
        outputs = [pose(np.zeros((10, 10, 3))) for _ in range(5)]
        self.assertEqual(model.calls, 3)  # 0, 2, 4번째 프레임만 추론
        self.assertTrue(all(o is not None for o in outputs))

    def test_no_person_returns_none(self):
        model = FakePoseModel([FakeResult([], []), FakeResult(None, [])])
        pose = PoseEstimator(every_n=1, model=model)
        self.assertIsNone(pose(np.zeros((10, 10, 3))))
        self.assertIsNone(pose(np.zeros((10, 10, 3))))


class DebugOutputTest(unittest.TestCase):
    def setUp(self):
        self.config = HabitConfig()
        self.clock = FakeClock()
        judge = HabitJudge(self.config, clock=self.clock)
        self.reading = judge.update(make_kp(nose=(312, 200)))

    def test_lines_show_values_and_states(self):
        lines = debug_lines(self.reading, self.config, calib_left=2.5)
        self.assertIn("+0.30", lines[0])
        self.assertIn("gaze_away:  HABIT", lines[0])
        self.assertIn("calibrating 2.5s", lines[1])
        self.assertIn("n/a", lines[1])

    def test_conf_line_shows_each_joint(self):
        kp = make_kp()
        kp[habit.L_WRIST][2] = 0.12
        line = debug_lines(self.reading, self.config, 0, kp)[-1]
        self.assertIn("nose 0.90", line)
        self.assertIn("wrist 0.12/0.90", line)

    def test_conf_line_without_person(self):
        self.assertIn("no person", debug_lines(self.reading, self.config, 0, None)[-1])

    def test_draw_debug_changes_image(self):
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        draw_debug(image, self.reading, self.config, 0, make_kp())
        self.assertGreater(image.sum(), 0)

    def test_printer_prints_once_per_second(self):
        out = []
        printer = DebugPrinter(clock=self.clock, out=out.append)
        for _ in range(10):  # 0.0 ~ 0.9초
            printer(self.reading, self.config, 0)
            self.clock.t += 0.1
        self.assertEqual(len(out), 1)
        self.clock.t = 1.0
        printer(self.reading, self.config, 0)
        self.assertEqual(len(out), 2)
        self.assertRegex(out[0], r"^\[Habit \d\d:\d\d:\d\d\] yaw")


class FakeQueue:
    def __init__(self):
        self.items = []  # 제목
        self.extras = []
        self.images = []
        self.created = []

    def put(self, title, text, created, image_bytes, extra=None):
        self.items.append(title)
        self.extras.append(extra)
        self.images.append(image_bytes)
        self.created.append(created)

    def __len__(self):
        return len(self.items)


class HabitDebugModeTest(unittest.TestCase):
    """ChangeDetection 연결: HABIT_DEBUG=1이면 측정값만 표시하고 게시하지 않는다"""

    NAMES = {0: "person", 67: "cell phone"}

    def make_cd(self, env):
        patcher = mock.patch.dict(os.environ, {"PHOTOBLOG_USERNAME": "", "PHOTOBLOG_PASSWORD": "",
                                               "ZONE": "", "HABIT_DEBUG": "", **env})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.queue = FakeQueue()
        self.model = FakePoseModel([FakeResult([make_kp()], [[0, 0, 100, 100]])])
        with redirect_stdout(io.StringIO()):
            return ChangeDetection(self.NAMES, queue=self.queue, clock=FakeClock(),
                                   pose=PoseEstimator(every_n=1, model=self.model))

    def run_frames(self, cd, detected, n=3):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        image = np.zeros((480, 640, 3), dtype=np.uint8)
        with redirect_stdout(io.StringIO()) as out:
            for _ in range(n):
                cd.add(self.NAMES, detected, Path(tmp.name), image)
        return image, out.getvalue()

    def test_debug_mode_draws_and_prints_without_posting(self):
        cd = self.make_cd({"HABIT_DEBUG": "1"})
        image, printed = self.run_frames(cd, [1, 1])  # 사람 + 휴대폰 등장
        self.assertEqual(self.queue.items, [])  # 기본 모드라면 게시됐을 상황
        self.assertEqual(self.model.calls, 3)
        self.assertGreater(image.sum(), 0)
        self.assertIn("[Habit ", printed)
        self.assertIn("phone yes", printed)
        self.assertIn("conf  nose 0.90", printed)

    def test_debug_mode_reads_thresholds_from_env(self):
        cd = self.make_cd({"HABIT_DEBUG": "1", "YAW_THRESHOLD": "0.4", "POSE_EVERY_N": "3"})
        self.assertEqual(cd.habit_config.yaw_threshold, 0.4)
        self.assertEqual(cd.habit_config.pose_every_n, 3)

    def test_without_debug_base_mode_is_unchanged(self):
        cd = self.make_cd({})
        self.assertFalse(cd.habit_debug)
        image, printed = self.run_frames(cd, [1, 0], n=1)
        self.assertEqual(self.queue.items, ["person"])  # 기본 모드 그대로 게시
        self.assertEqual(self.model.calls, 0)  # 포즈 추정을 하지 않음
        self.assertNotIn("[Habit ", printed)


def kinds(events):
    return [(e.kind, e.habit) for e in events]


class HabitTrackerTest(unittest.TestCase):
    """F1 상태 머신: 정상 → 의심 → 확정. HABIT_MIN_SEC 3초, HABIT_RESET_SEC 1초"""

    STEP = 0.2  # 초당 5프레임 (CPU 실측 속도와 비슷)

    def setUp(self):
        self.clock = FakeClock()
        self.tracker = HabitTracker(min_sec=3.0, reset_sec=1.0, clock=self.clock)

    def run_states(self, seconds, **states):
        """seconds 동안 같은 판정을 넣고, 생긴 이벤트를 모두 돌려준다"""
        events = []
        for _ in range(round(seconds / self.STEP)):
            events += self.tracker.update(states, frame="frame")
            self.clock.t = round(self.clock.t + self.STEP, 6)
        return events

    def confirms(self, events):
        return [e for e in events if e.kind == "confirm"]

    def test_short_habit_is_not_posted(self):
        # 예외 사례: 1초만 고개를 돌렸다 돌아옴 → 의심 시작, 정상 복귀만 있고 게시(confirm) 없음
        events = self.run_states(1.0, gaze_away=True) + self.run_states(2.0, gaze_away=False)
        self.assertEqual(kinds(events), [("start", GAZE_AWAY), ("cancel", GAZE_AWAY)])
        self.assertAlmostEqual(events[1].duration, 1.0)

    def test_just_under_min_sec_is_not_posted(self):
        events = self.run_states(2.8, gaze_away=True) + self.run_states(2.0, gaze_away=False)
        self.assertEqual(self.confirms(events), [])

    def ends(self, events):
        return [e for e in events if e.kind == "end"]

    def test_long_habit_is_confirmed_once(self):
        # 10초 동안 계속 → 3초 시점에 한 번만 확정, 아직 끝나지 않아 게시용(end) 이벤트 없음
        events = self.run_states(10.0, gaze_away=True)
        confirms = self.confirms(events)
        self.assertEqual(len(confirms), 1)
        self.assertEqual(confirms[0].habit, GAZE_AWAY)
        self.assertAlmostEqual(confirms[0].duration, 3.0)
        self.assertEqual(self.ends(events), [])

    def test_end_has_total_duration(self):
        # 정상 사례: 7초 이어진 뒤 정상 복귀 → end 1건, 지속 시간은 3초가 아니라 실제 7초
        events = self.run_states(7.0, head_down=True) + self.run_states(1.2, head_down=False)
        ends = self.ends(events)
        self.assertEqual(len(ends), 1)
        self.assertAlmostEqual(ends[0].duration, 7.0)

    def test_end_carries_frame_from_confirm_moment(self):
        for i in range(25):  # 5초 동안 프레임마다 다른 영상
            self.tracker.update({GAZE_AWAY: True}, frame=f"frame-{i}")
            self.clock.t = round(self.clock.t + self.STEP, 6)
        events = self.run_states(1.2, gaze_away=False)
        self.assertEqual(self.ends(events)[0].frame, "frame-15")  # 3.0초 = 15번째 프레임

    def test_saved_frame_is_a_copy(self):
        frame = np.zeros((2, 2, 3), dtype=np.uint8)
        for _ in range(16):
            self.tracker.update({GAZE_AWAY: True}, frame=frame)
            self.clock.t = round(self.clock.t + self.STEP, 6)
        frame[:] = 255  # 확정 뒤 화면에 덧그림
        end = self.ends(self.run_states(1.2, gaze_away=False))[0]
        self.assertEqual(end.frame.sum(), 0)

    def test_finish_ends_ongoing_confirmed_habit(self):
        # 프로그램 종료 때 이어지던 확정 습관 → 지금까지의 시간으로 end
        self.run_states(5.0, phone=True)
        self.run_states(1.0, phone=True, gaze_away=True)  # 의심 중인 시선 이탈은 게시하지 않음
        ends = self.tracker.finish()
        self.assertEqual([(e.kind, e.habit) for e in ends], [("end", PHONE)])
        self.assertAlmostEqual(ends[0].duration, 6.0)
        self.assertEqual(self.tracker.state[PHONE], habit.NORMAL)
        self.assertEqual(self.tracker.finish(), [])

    def test_confirm_happens_at_min_sec(self):
        self.assertEqual(self.confirms(self.run_states(3.0, head_down=True)), [])  # 0.0 ~ 2.8초
        self.assertEqual(len(self.confirms(self.run_states(0.2, head_down=True))), 1)  # 3.0초

    def test_recurrence_after_reset_is_counted_again(self):
        events = self.run_states(4.0, phone=True)
        events += self.run_states(1.2, phone=False)  # 프레임 기준 1초 이상 정상 → 끝남
        events += self.run_states(4.0, phone=True)
        events += self.run_states(1.2, phone=False)
        self.assertEqual(len(self.confirms(events)), 2)
        self.assertEqual(len(self.ends(events)), 2)

    def test_short_normal_gap_does_not_count_twice(self):
        # 휴대폰 검출이 0.6초 끊겼다 이어져도 같은 습관 1건
        events = self.run_states(4.0, phone=True) + self.run_states(0.6, phone=False) + self.run_states(4.0, phone=True)
        events += self.run_states(1.2, phone=False)
        self.assertEqual(len(self.confirms(events)), 1)
        self.assertEqual(len(self.ends(events)), 1)
        self.assertAlmostEqual(self.ends(events)[0].duration, 8.6)  # 끊긴 0.6초 포함

    def test_flicker_does_not_break_suspect(self):
        # 의심 중 한 프레임씩 판정이 꺼져도(검출 깜빡임) 3초가 이어지면 확정
        events = []
        for i in range(20):  # 4초
            events += self.tracker.update({PHONE: i % 3 != 2})
            self.clock.t = round(self.clock.t + self.STEP, 6)
        self.assertEqual(len(self.confirms(events)), 1)

    def test_undecidable_counts_as_not_habit(self):
        # 관절이 오래 안 보이면(None) 습관이 끝난 것으로 본다
        events = self.run_states(2.0, gaze_away=True) + self.run_states(1.2, gaze_away=None)
        self.assertEqual(kinds(events), [("start", GAZE_AWAY), ("cancel", GAZE_AWAY)])

    def test_habits_are_tracked_separately(self):
        events = self.run_states(3.2, gaze_away=True, phone=True)
        self.assertEqual(sorted(e.habit for e in self.confirms(events)), sorted([GAZE_AWAY, PHONE]))

    def test_elapsed_and_state(self):
        self.run_states(1.0, face_touch=True)
        self.assertEqual(self.tracker.state[FACE_TOUCH], habit.SUSPECT)
        self.assertAlmostEqual(self.tracker.elapsed(FACE_TOUCH), 1.0)
        self.assertEqual(self.tracker.elapsed(GAZE_AWAY), 0.0)

    def test_reset_clears_states(self):
        self.run_states(2.0, gaze_away=True)
        self.tracker.reset()
        self.assertEqual(self.tracker.state[GAZE_AWAY], habit.NORMAL)
        self.assertEqual(self.confirms(self.run_states(2.0, gaze_away=True)), [])

    def test_min_sec_from_env(self):
        c = HabitConfig.from_env({"HABIT_MIN_SEC": "5", "HABIT_RESET_SEC": "2"})
        self.assertEqual((c.min_sec, c.reset_sec), (5.0, 2.0))
        self.assertEqual((HabitConfig.from_env({}).min_sec, HabitConfig.from_env({}).reset_sec), (3.0, 1.0))


class FakePose:
    """테스트가 정한 관절 좌표를 그대로 돌려주는 가짜 포즈 추정기"""

    def __init__(self, kp=None):
        self.kp = kp
        self.calls = 0

    def __call__(self, frame):
        self.calls += 1
        return self.kp


def gaze_kp():
    return make_kp(nose=(312, 200))  # yaw 0.3 > 0.2


class HabitModeTest(unittest.TestCase):
    """ChangeDetection 연결: HABIT_MODE=1이면 확정된 습관만 게시하고 기본 모드 게시는 하지 않는다"""

    NAMES = {0: "person", 67: "cell phone"}
    PERSON = [1, 0]

    def make_cd(self, **env):
        base = {"PHOTOBLOG_USERNAME": "", "PHOTOBLOG_PASSWORD": "", "ZONE": "", "HABIT_DEBUG": "",
                "HABIT_MODE": "1", "STUDENT_TAG": "1234"}
        patcher = mock.patch.dict(os.environ, {**base, **env})
        patcher.start()
        self.addCleanup(patcher.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.save_dir = Path(tmp.name)
        self.queue = FakeQueue()
        self.clock = FakeClock()
        self.pose = FakePose(make_kp())
        with redirect_stdout(io.StringIO()) as out:
            cd = ChangeDetection(self.NAMES, queue=self.queue, clock=self.clock, pose=self.pose)
        self.init_log = out.getvalue()
        return cd

    def feed(self, cd, seconds, kp=None, detected=None, step=0.2):
        """seconds 동안 프레임을 넣는다. 콘솔 출력과 마지막 프레임을 돌려준다"""
        self.pose.kp = make_kp() if kp is None else kp
        image = None
        with redirect_stdout(io.StringIO()) as out:
            for _ in range(round(seconds / step)):
                image = np.zeros((480, 640, 3), dtype=np.uint8)
                cd.add(self.NAMES, detected or self.PERSON, self.save_dir, image)
                self.clock.t = round(self.clock.t + step, 6)
        return out.getvalue(), image

    def test_base_mode_post_is_not_made_in_habit_mode(self):
        cd = self.make_cd()
        self.feed(cd, 2.0)  # 사람이 나타남 → 기본 모드라면 'person' 게시
        self.assertEqual(self.queue.items, [])

    def test_short_gaze_is_not_posted(self):
        # 예외 사례: 1초만 돌렸다 복귀
        cd = self.make_cd()
        out1, _ = self.feed(cd, 1.0, kp=gaze_kp())
        out2, _ = self.feed(cd, 2.0)
        self.assertEqual(self.queue.items, [])
        self.assertIn("시선 이탈: 의심 시작", out1)
        self.assertIn("게시 안 함", out2)

    def test_long_gaze_is_posted_when_it_ends(self):
        # 정상 사례: 5초 동안 시선 이탈 → 이어지는 동안은 게시하지 않고, 끝나면 총 5.0초로 1건
        cd = self.make_cd()
        out1, _ = self.feed(cd, 5.0, kp=gaze_kp())
        self.assertEqual(self.queue.items, [])
        self.assertRegex(out1, r"\[Habit \d\d:\d\d:\d\d\] 시선 이탈: 확정 3\.0s \(끝나면 게시\)")
        out2, _ = self.feed(cd, 1.2)
        self.assertEqual(self.queue.items, ["[시선 이탈] 5.0s · 1234"])
        self.assertEqual(self.queue.extras, [{"habit_type": "gaze_away", "duration_sec": 5.0}])
        self.assertIn("시선 이탈: 종료 총 5.0s → 게시", out2)

    def test_recurrence_posts_again(self):
        cd = self.make_cd()
        self.feed(cd, 4.0, kp=gaze_kp())
        self.feed(cd, 2.0)
        self.feed(cd, 4.0, kp=gaze_kp())
        self.feed(cd, 2.0)
        self.assertEqual(len(self.queue.items), 2)

    def test_phone_habit_from_yolov5_detection(self):
        cd = self.make_cd()
        self.feed(cd, 4.0, detected=[1, 1])
        self.feed(cd, 1.2)
        self.assertEqual(self.queue.extras, [{"habit_type": "phone", "duration_sec": 4.0}])

    def test_title_without_student_tag(self):
        cd = self.make_cd(STUDENT_TAG="")
        self.feed(cd, 4.0, kp=gaze_kp())
        self.feed(cd, 1.2)
        self.assertEqual(self.queue.items, ["[시선 이탈] 4.0s"])

    def test_min_sec_env(self):
        cd = self.make_cd(HABIT_MIN_SEC="5")
        self.feed(cd, 4.0, kp=gaze_kp())
        self.feed(cd, 1.2)
        self.assertEqual(self.queue.items, [])  # 4초 < 5초
        self.feed(cd, 6.0, kp=gaze_kp())
        self.feed(cd, 1.2)
        self.assertEqual(self.queue.items, ["[시선 이탈] 6.0s · 1234"])

    def test_uploaded_image_is_resized_jpeg(self):
        cd = self.make_cd()
        self.feed(cd, 4.0, kp=gaze_kp())
        self.feed(cd, 1.2)
        img = cv2.imdecode(np.frombuffer(self.queue.images[0], np.uint8), cv2.IMREAD_COLOR)
        self.assertEqual(img.shape, (240, 320, 3))
        self.assertGreater(img.sum(), 0)  # 습관 이름·관절 점이 그려져 있음

    def test_exit_posts_ongoing_habit(self):
        # 습관이 이어지는 중에 프로그램을 끝내도(Ctrl+C) 그때까지의 시간으로 게시
        cd = self.make_cd()
        self.feed(cd, 4.0, kp=gaze_kp())
        with redirect_stdout(io.StringIO()):
            cd.finish_habits()
        self.assertEqual(self.queue.items, ["[시선 이탈] 4.0s · 1234"])

    def test_exit_without_frames_does_nothing(self):
        cd = self.make_cd()
        cd.finish_habits()
        self.assertEqual(self.queue.items, [])

    def test_status_overlay_is_drawn(self):
        cd = self.make_cd()
        _, image = self.feed(cd, 0.2)
        self.assertGreater(image.sum(), 0)

    def test_zone_is_ignored_in_habit_mode(self):
        cd = self.make_cd(ZONE="0.5,0;1,0;1,1;0.5,1")
        self.assertIsNone(cd.zone)
        self.assertIn("ZONE", self.init_log)

    def test_without_habit_mode_nothing_changes(self):
        cd = self.make_cd(HABIT_MODE="")
        self.feed(cd, 4.0, kp=gaze_kp())
        self.assertEqual(self.queue.items, ["person"])  # 기본 모드 그대로
        self.assertEqual(self.pose.calls, 0)
        self.assertEqual(self.queue.extras, [None])


if __name__ == "__main__":
    unittest.main()
