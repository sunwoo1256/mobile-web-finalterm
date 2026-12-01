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
            (0.25, 0.3, 0.35, 0.5, 0.15, 3.0, 2),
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
        # 임계값 0.25 '초과'일 때만 습관: 코 310 → 10 / 40 = 0.25는 정상, 310.2 → 0.255는 습관
        self.calibrate()
        self.assertFalse(self.judge.update(make_kp(nose=(310, 200))).states[GAZE_AWAY])
        self.assertTrue(self.judge.update(make_kp(nose=(310.2, 200))).states[GAZE_AWAY])

    def test_pitch_boundary(self):
        # 기준 0.5, PITCH_DROP 0.3 '이상'이면 습관: 0.35(감소 0.3)는 습관, 0.36(감소 0.28)은 정상
        self.calibrate()
        self.assertTrue(self.judge.update(make_kp(nose=(300, 230))).states[HEAD_DOWN])
        self.assertFalse(self.judge.update(make_kp(nose=(300, 228))).states[HEAD_DOWN])

    def test_touch_boundary(self):
        # TOUCH_RATIO 0.35 '이하'면 습관: 거리 70(0.35)은 습관, 72(0.36)는 정상
        self.calibrate()
        self.assertTrue(self.judge.update(make_kp(r_wrist=(300, 270))).states[FACE_TOUCH])
        self.assertFalse(self.judge.update(make_kp(r_wrist=(300, 272))).states[FACE_TOUCH])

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
        self.items = []

    def put(self, title, text, created, image_bytes):
        self.items.append(title)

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


if __name__ == "__main__":
    unittest.main()
