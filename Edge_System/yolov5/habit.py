"""
인터뷰핏 F1: 포즈 추정과 비언어 습관 판정.

구성
  1) 판정 함수 (순수 함수, 모델 없이 테스트 가능)
       head_yaw()     코가 눈 중간점에서 가로로 얼마나 벗어났는지 (눈 사이 거리로 나눔) → 시선 이탈
       pitch_ratio()  코가 어깨 중간점보다 얼마나 위에 있는지
       head_pitch()   기준 자세 대비 pitch_ratio가 줄어든 비율 → 고개 숙임
       face_touch()   손목과 코 사이 거리 → 얼굴 만지기
       phone_seen()   YOLOv5 검출 결과에 cell phone이 있는지 → 휴대폰 보기
     yaw는 두 눈 사이 거리로, 나머지는 어깨 너비로 나눠 정규화한다 (카메라와의 거리가 달라도 같은 기준을 쓰기 위함)
  2) PitchCalibrator  시작 후 CALIB_SEC초 동안의 pitch_ratio 중앙값을 기준 자세로 잡는다
  3) HabitJudge       매 프레임 관절 좌표 → HabitReading (값 + 습관별 판정)
  4) HabitTracker     습관별 정상 → 의심 → 확정 상태 머신. HABIT_MIN_SEC 이상 이어진 습관이 끝나면 한 번만 이벤트
  5) PoseEstimator    ultralytics YOLOv8-pose로 관절 좌표를 얻는다 (가장 큰 사람 1명)
  6) draw_debug / DebugPrinter  HABIT_DEBUG=1일 때 화면·콘솔에 측정값을 표시한다
     draw_status / draw_upload_label  HABIT_MODE=1일 때 화면에 상태를, 업로드 이미지에 습관 이름을 그린다

관절 좌표 kp는 (17, 3) 배열이다. 각 행은 [x, y, 신뢰도], 좌표는 픽셀, y는 아래로 갈수록 커진다.
판정 결과는 True(습관), False(정상), None(필요한 관절이 안 보여 판정 불가) 중 하나다.

환경변수 (모두 기본값 있음. 기본값은 HABIT_DEBUG=1 웹캠 측정으로 정함, 자세한 근거는 작업 기록 참고)
  YAW_THRESHOLD  |yaw|가 이 값보다 크면 시선 이탈 (기본 0.2)
  PITCH_DROP     기준 대비 pitch 감소율이 이 값 이상이면 고개 숙임 (기본 0.3)
  TOUCH_RATIO    손목–코 거리가 어깨 너비의 이 비율 이하면 얼굴 만지기 (기본 0.7)
  KP_CONF        이 신뢰도 미만인 관절은 쓰지 않음 (기본 0.5)
  WRIST_CONF     손목에만 쓰는 신뢰도 기준. 얼굴을 만지면 손목이 가려져 낮게 나온다 (기본 0.15)
  CALIB_SEC      기준 자세를 잡는 시간(초) (기본 3)
  POSE_EVERY_N   N 프레임마다 한 번 포즈 추론, 그 사이는 직전 결과 재사용 (기본 2)
  HABIT_MIN_SEC  습관이 이 시간(초) 이상 이어지면 확정. 습관이 끝날 때 총 지속 시간으로 게시 (기본 3)
  HABIT_RESET_SEC 정상이 이 시간(초) 이상 이어져야 습관이 끝난 것으로 본다 (기본 1)
"""

import os
import statistics
import time
from dataclasses import dataclass, field
from datetime import datetime

import cv2

# COCO 17 관절 번호 중 사용하는 것
NOSE, L_EYE, R_EYE, L_EAR, R_EAR = 0, 1, 2, 3, 4
L_SHOULDER, R_SHOULDER = 5, 6
L_WRIST, R_WRIST = 9, 10

# 습관 종류 (서버 Post.habit_type choices와 같은 값을 쓴다)
GAZE_AWAY, HEAD_DOWN, FACE_TOUCH, PHONE = "gaze_away", "head_down", "face_touch", "phone"
HABITS = (GAZE_AWAY, HEAD_DOWN, FACE_TOUCH, PHONE)
PROFILE_YAW = 1.0  # 한쪽 눈만 보일 때(옆얼굴) 쓰는 yaw 크기. YAW_THRESHOLD는 이보다 작아야 한다
HABIT_LABELS = {GAZE_AWAY: "시선 이탈", HEAD_DOWN: "고개 숙임", FACE_TOUCH: "얼굴 만지기", PHONE: "휴대폰 보기"}
# cv2.putText는 한글을 그리지 못해 영상 위에는 영문 이름을 쓴다
HABIT_CODES = {GAZE_AWAY: "GAZE AWAY", HEAD_DOWN: "HEAD DOWN", FACE_TOUCH: "FACE TOUCH", PHONE: "PHONE"}


@dataclass
class HabitConfig:
    yaw_threshold: float = 0.2
    pitch_drop: float = 0.3
    touch_ratio: float = 0.7
    kp_conf: float = 0.5
    wrist_conf: float = 0.15
    calib_sec: float = 3.0
    pose_every_n: int = 2
    min_sec: float = 3.0
    reset_sec: float = 1.0

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        return cls(
            yaw_threshold=float(env.get("YAW_THRESHOLD", "0.2")),
            pitch_drop=float(env.get("PITCH_DROP", "0.3")),
            touch_ratio=float(env.get("TOUCH_RATIO", "0.7")),
            kp_conf=float(env.get("KP_CONF", "0.5")),
            wrist_conf=float(env.get("WRIST_CONF", "0.15")),
            calib_sec=float(env.get("CALIB_SEC", "3")),
            pose_every_n=max(1, int(env.get("POSE_EVERY_N", "2"))),
            min_sec=float(env.get("HABIT_MIN_SEC", "3")),
            reset_sec=float(env.get("HABIT_RESET_SEC", "1")),
        )


# ---------------------------------------------------------------- 판정 함수 (순수 함수)


def point(kp, idx, min_conf):
    """관절 idx의 (x, y). 좌표가 없거나 신뢰도가 min_conf 미만이면 None"""
    if kp is None:
        return None
    x, y, conf = kp[idx]
    if conf < min_conf:
        return None
    return float(x), float(y)


def midpoint(kp, a, b, min_conf):
    """두 관절이 모두 보일 때만 중간점, 아니면 None"""
    pa, pb = point(kp, a, min_conf), point(kp, b, min_conf)
    if pa is None or pb is None:
        return None
    return (pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2


def shoulder_width(kp, min_conf=0.5):
    """양쪽 어깨 사이 거리 (정규화 기준). 어깨가 안 보이거나 너비가 0이면 None"""
    ls, rs = point(kp, L_SHOULDER, min_conf), point(kp, R_SHOULDER, min_conf)
    if ls is None or rs is None:
        return None
    width = ((ls[0] - rs[0]) ** 2 + (ls[1] - rs[1]) ** 2) ** 0.5
    return width if width > 0 else None


def head_yaw(kp, min_conf=0.5):
    """(코 x − 눈 중간점 x) / 두 눈 사이 가로 거리.

    정면이면 0 근처, 고개를 좌우로 돌리면 절댓값이 커진다 (부호는 방향).
    고개를 돌리면 코가 눈 중간점에서 옆으로 나오고(분자 증가) 두 눈 사이 거리는 좁아져서(분모 감소)
    작은 회전에도 값이 크게 변한다. 귀는 고개를 돌리면 반대쪽이 가려져 쓰지 않는다 (측정 기록 참고).

    고개를 크게 돌리면 먼 쪽 눈까지 가려진다. 코와 한쪽 눈만 보이면 옆얼굴로 보고 ±PROFILE_YAW를 돌려준다.
    부호는 코가 보이는 눈의 어느 쪽에 있는지로 정한다 (위 식과 같은 방향).
    """
    nose = point(kp, NOSE, min_conf)
    le, re = point(kp, L_EYE, min_conf), point(kp, R_EYE, min_conf)
    if nose is None or (le is None and re is None):
        return None
    if le is None or re is None:
        eye = le or re
        return PROFILE_YAW if nose[0] > eye[0] else -PROFILE_YAW
    eye_dist = abs(le[0] - re[0])
    if eye_dist == 0:
        return None
    return (nose[0] - (le[0] + re[0]) / 2) / eye_dist


def pitch_ratio(kp, min_conf=0.5):
    """(어깨 중간점 y − 코 y) / 어깨 너비. 코가 어깨보다 위에 있을수록 크고, 고개를 숙이면 작아진다"""
    nose = point(kp, NOSE, min_conf)
    mid = midpoint(kp, L_SHOULDER, R_SHOULDER, min_conf)
    width = shoulder_width(kp, min_conf)
    if nose is None or mid is None or width is None:
        return None
    return (mid[1] - nose[1]) / width


def head_pitch(kp, baseline, min_conf=0.5):
    """기준 자세 대비 pitch_ratio가 줄어든 비율. 0.3이면 기준보다 30% 줄었다는 뜻.

    기준값이 아직 없거나(보정 중) 관절이 안 보이면 None.
    """
    ratio = pitch_ratio(kp, min_conf)
    if ratio is None or baseline is None or baseline <= 0:
        return None
    return (baseline - ratio) / baseline


def face_touch(kp, min_conf=0.5, wrist_conf=None):
    """보이는 손목 중 코와 가장 가까운 거리 / 어깨 너비. 손이 얼굴에 가까울수록 작다.

    손이 얼굴에 닿으면 손목이 가려져 신뢰도가 낮게 나오므로 손목에는 따로 낮은 기준(wrist_conf)을 쓴다.
    """
    wrist_conf = min_conf if wrist_conf is None else wrist_conf
    nose = point(kp, NOSE, min_conf)
    width = shoulder_width(kp, min_conf)
    wrists = [w for w in (point(kp, L_WRIST, wrist_conf), point(kp, R_WRIST, wrist_conf)) if w is not None]
    if nose is None or width is None or not wrists:
        return None
    return min(((w[0] - nose[0]) ** 2 + (w[1] - nose[1]) ** 2) ** 0.5 for w in wrists) / width


def phone_seen(detected, names):
    """YOLOv5 검출 결과(클래스별 0/1 리스트)에 cell phone이 있는지"""
    return "cell phone" in names and bool(detected[names.index("cell phone")])


# ---------------------------------------------------------------- 상태가 있는 판정


class PitchCalibrator:
    """첫 관절이 보인 뒤 calib_sec초 동안의 pitch_ratio를 모아 중앙값을 기준 자세로 정한다.

    중앙값을 쓰는 이유: 보정 중 잠깐 고개를 움직이거나 관절이 튀어도 기준이 크게 흔들리지 않는다.
    """

    def __init__(self, calib_sec=3.0, clock=time.monotonic):
        self.calib_sec = calib_sec
        self.clock = clock
        self.reset()

    def reset(self):
        self.started = None
        self.samples = []
        self.baseline = None

    def add(self, ratio):
        if self.baseline is not None or ratio is None:
            return
        now = self.clock()
        if self.started is None:
            self.started = now
        self.samples.append(ratio)
        if now - self.started >= self.calib_sec:
            self.baseline = statistics.median(self.samples)

    def remaining(self):
        """보정 남은 시간(초). 보정이 끝났으면 0"""
        if self.baseline is not None:
            return 0.0
        if self.started is None:
            return self.calib_sec
        return max(0.0, self.calib_sec - (self.clock() - self.started))


@dataclass
class HabitReading:
    """한 프레임의 측정값과 습관별 판정 (True 습관 / False 정상 / None 판정 불가)"""

    yaw: float = None
    pitch: float = None  # 현재 pitch_ratio
    pitch_drop: float = None  # 기준 대비 감소율
    touch: float = None
    baseline: float = None
    states: dict = field(default_factory=dict)

    def active(self):
        """지금 습관으로 판정된 종류 목록"""
        return [h for h in HABITS if self.states.get(h)]


class HabitJudge:
    """관절 좌표 + 휴대폰 검출 여부 → HabitReading"""

    def __init__(self, config=None, clock=time.monotonic):
        self.config = config or HabitConfig()
        self.calibrator = PitchCalibrator(self.config.calib_sec, clock)

    def reset(self):
        """자세 기준값을 다시 잡는다 (연습 세션이 바뀔 때 사용)"""
        self.calibrator.reset()

    def update(self, kp, phone=False):
        c = self.config
        ratio = pitch_ratio(kp, c.kp_conf)
        self.calibrator.add(ratio)

        r = HabitReading(
            yaw=head_yaw(kp, c.kp_conf),
            pitch=ratio,
            pitch_drop=head_pitch(kp, self.calibrator.baseline, c.kp_conf),
            touch=face_touch(kp, c.kp_conf, c.wrist_conf),
            baseline=self.calibrator.baseline,
        )
        r.states = {
            GAZE_AWAY: None if r.yaw is None else abs(r.yaw) > c.yaw_threshold,
            HEAD_DOWN: None if r.pitch_drop is None else r.pitch_drop >= c.pitch_drop,
            FACE_TOUCH: None if r.touch is None else r.touch <= c.touch_ratio,
            PHONE: bool(phone),
        }
        return r


# ---------------------------------------------------------------- 지속 시간 상태 머신

NORMAL, SUSPECT, CONFIRMED = "normal", "suspect", "confirmed"


@dataclass
class HabitEvent:
    """상태 변화 하나. 게시하는 것은 kind == "end"뿐이고 나머지는 콘솔 기록용이다

    start   정상 → 의심 (습관이 보이기 시작)
    confirm 의심 → 확정 (min_sec 이상 이어짐. 이 순간의 영상을 보관)
    cancel  의심 → 정상 (min_sec 전에 끝남, 게시 안 함 = 예외 사례)
    end     확정 → 정상 (확정된 습관이 끝남. 총 지속 시간과 확정 순간의 영상으로 게시)
    """

    kind: str
    habit: str
    duration: float  # 습관이 보이기 시작한 뒤 지난 시간(초). end에서는 습관이 이어진 총 시간
    frame: object = None  # confirm·end일 때 확정 순간의 영상


class HabitTracker:
    """습관별로 정상 → 의심 → 확정 상태를 관리한다.

    - 습관이 보이면 의심 상태가 되고, min_sec 이상 이어지면 확정한다
    - 확정된 습관이 끝나면(end) **한 번만** 게시용 이벤트를 만든다. 지속 시간은 실제로 이어진 총 시간이고,
      사진은 확정 순간의 영상이다 (끝나는 순간에는 이미 바른 자세라 습관 장면이 아니기 때문)
    - 정상(또는 판정 불가)이 reset_sec 이상 이어져야 습관이 끝난 것으로 보고 다시 셀 수 있다.
      판정이 한두 프레임 깜빡여도(예: 휴대폰 검출이 프레임마다 켜졌다 꺼짐) 같은 습관을 여러 번 세지 않는다
    - 시간은 clock으로 받아 테스트에서 가짜 시간을 쓸 수 있다 (tracking.ZoneMonitor와 같은 방식)
    """

    def __init__(self, min_sec=3.0, reset_sec=1.0, clock=time.monotonic):
        self.min_sec = min_sec
        self.reset_sec = reset_sec
        self.clock = clock
        self.reset()

    def reset(self):
        """모든 습관을 정상으로 되돌린다 (연습 세션이 바뀔 때 사용)"""
        self.state = {h: NORMAL for h in HABITS}
        self.started = {h: None for h in HABITS}  # 습관이 보이기 시작한 시각
        self.normal_since = {h: None for h in HABITS}  # 의심·확정 중 정상이 시작된 시각
        self.frames = {h: None for h in HABITS}  # 확정 순간의 영상

    def elapsed(self, habit):
        """의심·확정 중인 습관이 이어진 시간(초). 정상이면 0"""
        if self.started[habit] is None:
            return 0.0
        return self.clock() - self.started[habit]

    def update(self, states, frame=None):
        """states: {습관: True/False/None}. 이번 프레임에서 생긴 HabitEvent 목록을 돌려준다"""
        now = self.clock()
        events = []
        for h in HABITS:
            if states.get(h) is True:
                self.normal_since[h] = None
                if self.state[h] == NORMAL:
                    self.state[h], self.started[h] = SUSPECT, now
                    events.append(HabitEvent("start", h, 0.0))
                elif self.state[h] == SUSPECT and now - self.started[h] >= self.min_sec:
                    self.state[h] = CONFIRMED
                    # 이후 화면에 상태 표시를 덧그려도 보관한 사진은 바뀌지 않게 복사한다
                    self.frames[h] = frame.copy() if hasattr(frame, "copy") else frame
                    events.append(HabitEvent("confirm", h, now - self.started[h], self.frames[h]))
            elif self.state[h] != NORMAL:
                # 정상 또는 판정 불가: reset_sec 이상 이어지면 습관이 끝난 것으로 본다
                if self.normal_since[h] is None:
                    self.normal_since[h] = now
                if now - self.normal_since[h] >= self.reset_sec:
                    events.append(self._finish(h, self.normal_since[h]))
        return events

    def finish(self):
        """프로그램을 끝낼 때: 아직 이어지는 확정 습관을 지금까지의 시간으로 끝낸다 (end 이벤트 목록)"""
        now = self.clock()
        return [
            self._finish(h, self.normal_since[h] or now) for h in HABITS if self.state[h] == CONFIRMED
        ]

    def _finish(self, h, ended_at):
        """습관 하나를 정상으로 되돌리고 end / cancel 이벤트를 만든다"""
        kind = "end" if self.state[h] == CONFIRMED else "cancel"
        event = HabitEvent(kind, h, ended_at - self.started[h], self.frames[h] if kind == "end" else None)
        self.state[h], self.started[h], self.normal_since[h], self.frames[h] = NORMAL, None, None, None
        return event


# ---------------------------------------------------------------- 포즈 추정


def largest_person(keypoints, boxes):
    """여러 사람 중 박스 넓이가 가장 큰 사람(카메라에 가장 가까운 면접자)의 관절 좌표"""
    if keypoints is None or len(keypoints) == 0:
        return None
    areas = [(b[2] - b[0]) * (b[3] - b[1]) for b in boxes]
    return keypoints[max(range(len(areas)), key=areas.__getitem__)]


class PoseEstimator:
    """YOLOv8-pose로 프레임의 관절 좌표 (17, 3)을 얻는다. 사람이 없으면 None.

    포즈 추론은 YOLOv5 검출과 별도로 한 번 더 돌기 때문에 느리다.
    every_n 프레임마다 한 번만 추론하고 그 사이 프레임은 직전 결과를 그대로 쓴다.
    """

    def __init__(self, every_n=2, weights="yolov8n-pose.pt", model=None):
        if model is None:
            from ultralytics import YOLO  # 테스트에서는 가짜 model을 넣으므로 실제 실행 때만 불러온다

            model = YOLO(weights)  # 가중치가 없으면 첫 실행 때 자동으로 내려받는다
        self.model = model
        self.every_n = max(1, int(every_n))
        self.frame_count = 0
        self.last = None

    def __call__(self, frame):
        if self.frame_count % self.every_n == 0:
            result = self.model(frame, verbose=False)[0]
            if result.keypoints is None or len(result.keypoints.data) == 0:
                self.last = None
            else:
                kps = result.keypoints.data.cpu().numpy()
                boxes = result.boxes.xyxy.cpu().numpy()
                self.last = largest_person(kps, boxes)
        self.frame_count += 1
        return self.last


# ---------------------------------------------------------------- 디버그 표시 (HABIT_DEBUG=1)


def fmt(value, sign=False):
    if value is None:
        return "  -  "
    return f"{value:+.2f}" if sign else f"{value:.2f}"


def state_text(state):
    return {True: "HABIT", False: "ok", None: "n/a"}[state]


def conf_line(kp):
    """판정에 쓰는 관절의 신뢰도. 어떤 관절 때문에 n/a(판정 불가)가 되는지 확인하는 데 쓴다"""
    if kp is None:
        return "conf  no person (pose)"

    def c(idx):
        return f"{float(kp[idx][2]):.2f}"

    return (f"conf  nose {c(NOSE)}  eye {c(L_EYE)}/{c(R_EYE)}  ear {c(L_EAR)}/{c(R_EAR)}"
            f"  shoulder {c(L_SHOULDER)}/{c(R_SHOULDER)}  wrist {c(L_WRIST)}/{c(R_WRIST)}")


def debug_lines(reading, config, calib_left, kp=None):
    """화면·콘솔에 공통으로 쓰는 측정값 문자열 (cv2.putText는 한글을 못 그려서 영문으로 쓴다)"""
    s = reading.states
    pitch_tail = f"calibrating {calib_left:.1f}s" if reading.baseline is None else f"base {reading.baseline:.2f}"
    return [
        f"yaw   {fmt(reading.yaw, True)}  |thr| {config.yaw_threshold:.2f}  gaze_away:  {state_text(s.get(GAZE_AWAY))}",
        f"pitch {fmt(reading.pitch)}  drop {fmt(reading.pitch_drop, True)} >= {config.pitch_drop:.2f}"
        f"  head_down: {state_text(s.get(HEAD_DOWN))}  ({pitch_tail})",
        f"touch {fmt(reading.touch)}  <= {config.touch_ratio:.2f}  face_touch: {state_text(s.get(FACE_TOUCH))}",
        f"phone {'yes' if s.get(PHONE) else 'no'}",
        conf_line(kp),
    ]


def draw_keypoints(image, kp, min_conf, wrist_conf=None):
    """판정에 쓰는 관절만 점으로 그린다 (초록: 사용, 회색: 신뢰도 부족)"""
    if kp is None:
        return
    wrist_conf = min_conf if wrist_conf is None else wrist_conf
    for idx in (NOSE, L_EYE, R_EYE, L_SHOULDER, R_SHOULDER, L_WRIST, R_WRIST):
        x, y, conf = kp[idx]
        need = wrist_conf if idx in (L_WRIST, R_WRIST) else min_conf
        color = (0, 220, 0) if conf >= need else (150, 150, 150)
        cv2.circle(image, (int(x), int(y)), 4, color, -1)


def draw_debug(image, reading, config, calib_left, kp=None):
    """화면 왼쪽 위에 시각과 측정값을 그린다. 습관으로 판정된 줄은 빨간색"""
    draw_keypoints(image, kp, config.kp_conf, config.wrist_conf)
    lines = [datetime.now().strftime("%H:%M:%S")] + debug_lines(reading, config, calib_left, kp)
    flags = [False] + [reading.states.get(h) for h in HABITS] + [False]
    y = 20
    for text, is_habit in zip(lines, flags):
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
        cv2.rectangle(image, (5, y - th - 4), (10 + tw, y + 4), (0, 0, 0), -1)
        color = (0, 0, 255) if is_habit else (255, 255, 255)
        cv2.putText(image, text, (8, y), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)
        y += th + 10


def draw_status(image, tracker, note=None):
    """습관 모드 화면 오른쪽 위: 시각, 연습 회차(note), 습관별 상태(ok / ? 경과 / HABIT 경과)"""
    lines = [datetime.now().strftime("HABIT MODE %H:%M:%S")]
    if note:
        lines.append(note)
    for h in HABITS:
        state = tracker.state[h]
        if state == NORMAL:
            lines.append(f"{HABIT_CODES[h]:<10} ok")
        else:
            mark = "?" if state == SUSPECT else "HABIT"
            lines.append(f"{HABIT_CODES[h]:<10} {mark} {tracker.elapsed(h):.1f}s")
    w = image.shape[1]
    y = 20
    for text in lines:
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        x = w - tw - 10
        cv2.rectangle(image, (x - 4, y - th - 4), (x + tw + 4, y + 5), (0, 0, 0), -1)
        color = (0, 0, 255) if "HABIT " in text and "MODE" not in text else (255, 255, 255)
        cv2.putText(image, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
        y += th + 10


def draw_upload_label(image, habit, duration, kp=None, min_conf=0.5, wrist_conf=None):
    """업로드 이미지에 관절 점과 습관 이름·지속 시간을 크게 그린다 (원본은 바꾸지 않고 복사본을 돌려준다)"""
    out = image.copy()
    draw_keypoints(out, kp, min_conf, wrist_conf)
    text = f"{HABIT_CODES[habit]} {duration:.1f}s"
    scale = max(0.8, out.shape[1] / 640)
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
    y = out.shape[0] - 15
    cv2.rectangle(out, (5, y - th - 10), (15 + tw, y + 8), (0, 0, 200), -1)
    cv2.putText(out, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2, cv2.LINE_AA)
    return out


class DebugPrinter:
    """콘솔에 측정값을 1초에 한 번만 출력한다 (매 프레임 출력하면 읽을 수 없음)"""

    def __init__(self, interval=1.0, clock=time.monotonic, out=print):
        self.interval = interval
        self.clock = clock
        self.out = out
        self.last = None

    def __call__(self, reading, config, calib_left, kp=None):
        now = self.clock()
        if self.last is not None and now - self.last < self.interval:
            return False
        self.last = now
        stamp = datetime.now().strftime("%H:%M:%S")
        self.out(f"[Habit {stamp}] " + " | ".join(debug_lines(reading, config, calib_left, kp)))
        return True
