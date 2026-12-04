# 인터뷰핏 (InterviewFit) — 모의면접 비언어 습관 코치

모바일/웹서비스 프로젝트 기말 프로젝트. 공통평가 02(Django와 YOLO를 이용한 침입자 감시 시스템)를 바탕으로 확장했다.

웹캠으로 모의면접을 연습하는 동안 비언어 습관(시선 이탈, 고개 숙임, 얼굴 만지기, 휴대폰 보기)을 감지한다. 습관이 일정 시간 이상 이어진 순간만 사진으로 게시하고, 앱에서 연습 회차별 리포트와 개선 추이를 본다.

- **Edge (`Edge_System/yolov5`)**: 웹캠 영상에서 YOLOv5로 객체를, YOLOv8n-pose로 자세를 추정해 습관을 판정하고 서버에 게시
- **Service (`Service_System`, Django + DRF)**: 토큰 인증 REST API. 게시물, 연습 회차, 회차 리포트와 추이
- **Client (`Client_System`, Android 앱 "인터뷰핏")**: 연습 시작·종료, 연습 기록, 회차 리포트, 게시물 피드
- **배포**: https://sunwoo.pythonanywhere.com
- **레포**: https://github.com/sunwoo1256/mobile-web-finalterm

## 기능 목록

### 기존 기능 (공통평가 01·02, 새 기능으로 세지 않음)

| 시스템 | 기능 |
|---|---|
| Edge | 기본 변화 감지 (이전 프레임에 없던 클래스가 나타나면 게시), 침입 구역 추적·배회 감지 (`tracking.py`), 오프라인 업로드 큐 (`upload_queue.py`) |
| Service | 토큰 로그인, 이미지 블로그 웹 화면과 관리자, 게시물 REST API, 좋아요·댓글·조회수 |
| Client | 로그인·서버 선택, 피드 목록, 상세, 좋아요·댓글·삭제, 업로드 |

기말에서 보완한 기본 요구조건: 목록 API 선택적 페이지네이션 (`?page=`), 서비스·앱 이름 변경.

### 새 기능 (자유 기능 F1~F3)

| 번호 | 기능 | 해결하는 문제 | 시스템 |
|---|---|---|---|
| F1 | 습관 변화 감지 | 기본 변화 감지는 사람이 보이기만 해도 의미 없는 게시물을 계속 만든다 (75초에 43건, 습관 구분 0건) | Edge (+ `Post` 필드) |
| F2 | 연습 세션 관리 | 게시물이 어느 연습 회차 것인지 구분되지 않는다 | Service + Edge + Client |
| F3 | 세션 리포트와 회차 비교 | 연습을 반복해도 나아지는지 알 수 없다 | Service + Client |

## 시스템 구성

```
[웹캠]
   │ 프레임
   ▼
[Edge: detect.py + changedetection.py]  (PC, Python)
   │  YOLOv5s (COCO 80) ─┬─ 기본 모드: 새 클래스 → 게시            (HABIT_MODE 없음)
   │  YOLOv8n-pose      └─ 습관 모드: habit.py 판정 → 3초 이상 이어진 습관만 게시  (F1)
   │
   │ ① POST /api-token-auth/                    토큰 발급 (HTTP/HTTPS)
   │ ② GET  /api_root/sessions/active/          5초마다 진행 중 연습 회차 조회 (F2, SESSION_POLL_SEC)
   │ ③ POST /api_root/Post/                     업로드 큐 → 게시 (multipart: 이미지, 제목, habit_type, duration_sec, session)
   ▼
[Service: Django + DRF]  로컬 http://127.0.0.1:8000  /  클라우드 https://sunwoo.pythonanywhere.com (443)
   │  SQLite (Post, PracticeSession, Comment, Like), media/ 이미지
   ▲
   │ ④ POST /api-token-auth/                    로그인
   │ ⑤ POST /api_root/sessions/ · POST /api_root/sessions/{id}/end/   연습 시작·종료 (F2)
   │ ⑥ GET  /api_root/sessions/                 연습 기록 목록 (F2)
   │ ⑦ GET  /api_root/sessions/{id}/report/ · GET /api_root/sessions/trend/?limit=10   리포트·추이 (F3)
   │ ⑧ GET  /api_root/Post/ (?session=)         피드 · 회차별 습관 사진
   │
[Client: Android 앱]  에뮬레이터 → http://10.0.2.2:8000, 실기기 → http://<PC IP>:8000, 클라우드 → https
```

모든 요청은 `Authorization: Token <토큰>` 헤더를 쓴다 (①④ 제외). Edge와 앱은 서로 직접 통신하지 않고 서버를 거친다.

**사용 흐름**

1. 앱에서 로그인 → 홈 하단 **연습 시작** → 질문을 고르고 **연습 시작**을 누르면 서버에 연습 회차가 생긴다.
2. 같은 계정으로 실행 중인 Edge가 5초 안에 회차를 알아내고 습관 판정을 시작한다.
3. 습관이 3초 이상 이어졌다가 끝나면, 확정 순간의 사진과 총 지속 시간을 그 회차의 게시물로 올린다. 제목 예: `[연습 #3] [시선 이탈] 7.4s · 1234`
4. 앱에서 **연습 종료** → 회차 리포트(습관별 횟수, 분당 습관 횟수, 직전 회차 대비 증감, 회차별 막대그래프, 습관 순간 사진)가 열린다.
5. 홈 하단 **연습 기록**에서 지난 회차를 골라 리포트를 다시 본다.

## 폴더 구조

```
ROOT/
├── Edge_System/
│   └── yolov5/                  # ultralytics/yolov5 원본 + 아래 파일 추가
│       ├── detect.py            #   검출 루프 — `# added` 주석 줄만 수정
│       ├── changedetection.py   #   변화 감지, 습관 모드 분기, 게시
│       ├── habit.py             #   F1: 포즈 기반 습관 판정, 지속 시간 상태 머신, 화면 표시
│       ├── session_poller.py    #   F2: 진행 중 연습 회차 폴링
│       ├── tracking.py          #   (공통평가 02) 객체 추적 + 침입 구역
│       ├── upload_queue.py      #   (공통평가 02) 오프라인 업로드 큐
│       ├── tools/count_posts.py #   기간 내 게시물 수 측정 (적용 전·후 비교용)
│       └── tests/test_edge_*.py #   Edge 테스트
├── Service_System/              # Django 서버 (manage.py 위치)
│   ├── mysite/                  #   settings, urls, wsgi
│   ├── blog/                    #   모델, REST API, report.py(F3), 웹 템플릿, 테스트
│   ├── api_test_engine/         #   API 검증 엔진 (공통평가 01)
│   └── requirements.txt
├── Client_System/               # Android 앱 (package: com.example.imageviewdemo)
├── .gitignore
└── README.md
```

## 실행 방법 (로컬)

Python **3.12 이상**이 필요하다 (Django 6.1). 아래 명령은 Windows PowerShell 기준이다. `activate`가 막히면 먼저 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`를 실행한다.

### 1. 서버

```powershell
cd Service_System
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser          # 관리자 겸 앱·Edge 공용 계정
python manage.py runserver 0.0.0.0:8000
```

| 주소 | 설명 |
|---|---|
| http://127.0.0.1:8000/ | 웹 블로그 목록 |
| http://127.0.0.1:8000/api_root/ | REST API 목록 (우상단 **Log in** 후 확인) |
| http://127.0.0.1:8000/api-token-auth/ | 아이디/비밀번호 → 토큰 발급 (POST) |
| http://127.0.0.1:8000/admin/ | 관리자 (게시물, 연습 회차) |

로컬에서는 `DJANGO_SECRET_KEY`가 없어도 실행된다 (실행할 때마다 임시 키를 만들어서, 서버를 다시 켜면 브라우저 로그인만 풀린다. 앱·Edge의 API 토큰은 그대로). `DJANGO_DEBUG=False`일 때는 반드시 지정해야 한다.

### 2. Edge (YOLOv5 + 습관 감지)

```powershell
cd Edge_System/yolov5
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

$env:PHOTOBLOG_HOST = "http://127.0.0.1:8000"
$env:PHOTOBLOG_USERNAME = "<앱과 같은 계정>"
$env:PHOTOBLOG_PASSWORD = "<비밀번호>"
$env:HABIT_MODE = "1"                     # 빼면 공통평가 02와 같은 기본 모드
$env:STUDENT_TAG = "<학번 뒤 4자리>"
python detect.py --source 0               # 0 = 기본 웹캠
```

- 가중치(`yolov5s.pt`, `yolov8n-pose.pt`)는 첫 실행 때 자동으로 내려받는다.
- 시작 로그: `토큰 발급 성공` → `습관 모드(HABIT_MODE)` → 앱에서 연습을 시작하기 전까지 `진행 중인 연습이 없습니다 → 대기`.
- 앱에서 연습을 시작하면 `연습 #N 진행 중` → 처음 3초 동안 바른 자세 기준을 잡고 판정을 시작한다. 습관마다 `의심 시작 → 확정 3.0s (끝나면 게시) → 종료 총 N.Ns → 게시` 순서로 콘솔에 시각과 함께 출력된다.
- **Edge 계정과 앱 로그인 계정은 같아야 한다.** Edge는 `PHOTOBLOG_USERNAME` 계정의 진행 중 회차만 본다.
- 환경변수는 터미널 창마다 다시 지정해야 한다.
- YOLOv5가 프레임마다 출력하는 검출 로그를 끄려면 `$env:YOLO_VERBOSE = "False"` (ultralytics 설정, 습관 로그만 남음).
- 임계값을 정할 때는 `HABIT_DEBUG=1`만 켜고 실행한다 (측정 모드: 게시하지 않고 `yaw`, `drop`, `touch`, 관절 신뢰도를 1초마다 출력).
- 로컬·클라우드를 번갈아 쓸 때는 `UPLOAD_QUEUE_DIR`를 서버별로 다르게 지정한다 (큐 항목에 대상 서버가 저장되지 않음).

### 3. Android 앱

1. `Client_System/`를 Android Studio로 열고 실행한다 (compileSdk 34, minSdk 24, 외부 라이브러리는 AndroidX·Material만 사용).
2. 로그인 화면에서 서버를 고르고 서버 계정으로 로그인한다.
   - 에뮬레이터 → 로컬: **로컬** (`http://10.0.2.2:8000`)
   - 실기기 → 로컬: **직접 입력**에 `http://<PC IP>:8000` (서버는 `0.0.0.0:8000`, `DJANGO_ALLOWED_HOSTS`에 PC IP)
   - 클라우드: **클라우드** (`https://sunwoo.pythonanywhere.com`)
3. 홈(피드) 하단 바: **연습 기록** / **연습 시작** / **새 게시물**.

서버 주소 상수는 [`ApiConfig.java`](Client_System/app/src/main/java/com/example/imageviewdemo/ApiConfig.java)의 `LOCAL_URL`, `CLOUD_URL`에 있다. 로컬 HTTP는 [`network_security_config.xml`](Client_System/app/src/main/res/xml/network_security_config.xml)에서 허용한다.

## 환경변수

값은 저장소에 넣지 않는다. 비밀번호·키는 실행하는 터미널이나 PythonAnywhere WSGI 파일에서만 지정한다.

### Edge (`Edge_System/yolov5`)

| 이름 | 기본값 | 설명 |
|---|---|---|
| `PHOTOBLOG_HOST` | `http://127.0.0.1:8000` | 게시할 서버 주소 |
| `PHOTOBLOG_USERNAME` | 없음 | 서버 계정 (없으면 게시하지 않음). 앱 로그인 계정과 같아야 한다 |
| `PHOTOBLOG_PASSWORD` | 없음 | 서버 계정 비밀번호 |
| `HABIT_MODE` | 없음 | `1`이면 습관 모드 (F1·F2). 없으면 공통평가 02 기본 모드 |
| `HABIT_DEBUG` | 없음 | `1`이면 판정 값을 화면·콘솔에 표시. `HABIT_MODE` 없이 켜면 측정 모드(게시 안 함) |
| `STUDENT_TAG` | 없음 | 게시물 제목 끝에 붙일 식별 문자열 (학번 뒤 4자리) |
| `HABIT_MIN_SEC` | `3` | 습관으로 확정할 최소 지속 시간(초) |
| `HABIT_RESET_SEC` | `1` | 정상이 이만큼 이어져야 습관이 끝난 것으로 본다(초). 짧은 끊김 흡수 |
| `YAW_THRESHOLD` | `0.2` | 시선 이탈: `|코 x − 눈 중간 x| / 눈 사이 거리`가 이 값 초과 |
| `PITCH_DROP` | `0.3` | 고개 숙임: 기준 자세 대비 (어깨–코 높이 / 어깨 너비) 감소율이 이 값 이상 |
| `TOUCH_RATIO` | `0.7` | 얼굴 만지기: 손목–코 거리 / 어깨 너비가 이 값 이하 |
| `KP_CONF` | `0.5` | 관절을 쓰기 위한 최소 신뢰도 (미만이면 판정 불가) |
| `WRIST_CONF` | `0.15` | 손목만 따로 쓰는 최소 신뢰도 (손이 얼굴을 가리면 신뢰도가 낮아짐) |
| `CALIB_SEC` | `3` | 고개 숙임 기준 자세를 잡는 시간(초, 중앙값) |
| `POSE_EVERY_N` | `2` | 포즈 추정 주기(프레임). 사이 프레임은 직전 결과 재사용 |
| `SESSION_POLL_SEC` | `5` | 진행 중 연습 회차 조회 주기(초) |
| `UPLOAD_QUEUE_DIR` | `upload_queue` | 업로드 큐 폴더 |
| `ZONE` | 없음 | (공통평가 02) 침입 구역 `x,y;x,y;...` (0~1 비율). 습관 모드에서는 쓰지 않음 |
| `TRACK_CLASSES` | `person` | (공통평가 02) 추적 대상 클래스 |
| `LOITER_SEC` | `5` | (공통평가 02) 배회 판단 시간(초) |
| `TRACK_MIN_HITS` | `3` | (공통평가 02) 객체 확정 연속 검출 프레임 |
| `TRACK_MAX_AGE` | `15` | (공통평가 02) 객체 유지 최대 미검출 프레임 |

임계값 기본값은 본인 웹캠으로 측정한 값(바른 자세·습관 동작별 `yaw`, `drop`, `touch` 범위)의 사이로 정했다. 환경변수로 덮어쓸 수 있다.

### Service (`Service_System`)

| 이름 | 기본값 | 설명 |
|---|---|---|
| `DJANGO_SECRET_KEY` | 없음 | Django 비밀 키. `DJANGO_DEBUG=False`면 필수 (로컬은 없으면 실행마다 임시 키) |
| `DJANGO_DEBUG` | `True` | 배포에서는 `False` |
| `DJANGO_ALLOWED_HOSTS` | 없음 | 추가로 허용할 호스트 (쉼표 구분, 예: 실기기 접속용 PC IP). `127.0.0.1`, `localhost`, `10.0.2.2`, `.pythonanywhere.com`은 기본 허용 |

## 새 기능 상세

### F1. 습관 변화 감지 — [`habit.py`](Edge_System/yolov5/habit.py), [`changedetection.py`](Edge_System/yolov5/changedetection.py)

- **판정** (`HabitJudge.update()`): YOLOv8n-pose의 관절 좌표로 프레임마다 습관 4종을 `True / False / None(판정 불가)`으로 판정한다. 거리는 어깨 너비나 눈 사이 거리로 나눠 카메라와의 거리에 상관없이 같은 임계값을 쓴다.
  - 시선 이탈 `head_yaw()`: 코가 두 눈의 중간에서 벗어난 정도. 한쪽 눈만 보이면(옆얼굴) 시선 이탈로 본다
  - 고개 숙임 `head_pitch()`: 처음 `CALIB_SEC`초의 중앙값을 기준으로 어깨–코 높이가 줄어든 비율
  - 얼굴 만지기 `face_touch()`: 코와 가장 가까운 손목까지의 거리
  - 휴대폰 보기 `phone_seen()`: YOLOv5의 COCO `cell phone` 검출
- **지속 시간** (`HabitTracker.update()`): 습관마다 정상 → 의심 → 확정. `HABIT_MIN_SEC` 이상 이어지면 확정하고 그 순간 영상을 보관한다. 정상이 `HABIT_RESET_SEC` 이어지면 끝난 것으로 보고, 총 지속 시간과 함께 **한 번만** 게시한다. 3초 미만은 게시하지 않는다.
- **게시** (`ChangeDetection.send_habit()`): 기존 업로드 큐로 보내고 `habit_type`, `duration_sec`, `session`을 함께 보낸다. 서버 `Post`에 `habit_type`, `duration_sec` 필드를 추가했다.
- `HABIT_MODE`가 없으면 기존 코드 경로를 그대로 탄다 (적용 전 상태).

### F2. 연습 세션 관리 — [`models.py`](Service_System/blog/models.py) `PracticeSession`, [`session_poller.py`](Edge_System/yolov5/session_poller.py), [`SessionActivity.java`](Client_System/app/src/main/java/com/example/imageviewdemo/SessionActivity.java)

- 연습 1회 = `PracticeSession` 1개 (질문, 시작·종료 시각). 새 회차를 시작하면 같은 사용자의 진행 중 회차는 자동 종료된다.
- Edge는 `SessionPoller`로 진행 중 회차를 조회해, 회차가 있을 때만 판정·게시한다. 회차가 바뀌면 이어지던 습관을 이전 회차로 먼저 게시하고 기준 자세를 다시 잡는다.
- 서버는 본인 회차만 보여 주고(남의 회차 404), 게시물의 `session`은 본인 회차이면서 검출 시각이 회차 기간 안일 때만 받는다.
- 앱: 연습 화면(질문, 경과 시간, 시작·종료), 연습 기록 목록(회차 번호, 진행 중 표시, 연습 시간, 습관 수).

### F3. 세션 리포트와 회차 비교 — [`report.py`](Service_System/blog/report.py), [`ReportActivity.java`](Client_System/app/src/main/java/com/example/imageviewdemo/ReportActivity.java), [`TrendChartView.java`](Client_System/app/src/main/java/com/example/imageviewdemo/TrendChartView.java)

- 습관 횟수 = 회차의 습관 게시물 수. 분당 습관 횟수 = 총 횟수 / 연습 시간(분). 답변 길이가 회차마다 달라 분당 값으로 비교한다.
- 직전 회차(같은 사용자의 바로 앞 회차) 대비 증감률 = (이번 − 직전) / 직전 × 100. 직전이 없거나 0이면 `null`. 습관별로는 횟수 차이를 보여 준다.
- 추이: 끝난 회차 최근 N개의 분당 습관 횟수를 막대그래프로 (외부 라이브러리 없이 Canvas로 그림).
- 앱 리포트: 요약, 직전 대비 문구(줄면 초록·늘면 빨강), 습관별 카드 4개, 회차별 그래프, 습관 순간 사진 목록.

## 서버 API 요약

모든 API는 인증이 필요하다 (`Authorization: Token <TOKEN>` 또는 브라우저 세션 로그인). 인증 없이 요청하면 `401`.

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api-token-auth/` | `username`, `password` → `{"token", "user_id", "username"}` |
| GET | `/api_root/Post/` | 게시물 목록 (최신순, `image`는 절대 URL). 기본은 배열, `?page=N`을 붙이면 `{"count", "next", "previous", "results"}` 형태로 10개씩 (`&page_size=`로 변경, 최대 100) |
| GET | `/api_root/Post/?session=<id>&habit=<종류>` | F2: 연습 회차·습관 종류로 목록 필터 (`?page=`와 함께 사용 가능) |
| POST | `/api_root/Post/` | 게시물 작성 (multipart: `title`, `text`, `image`, 선택 `created_date`·`published_date`·`habit_type`·`duration_sec`·`session`). `author`는 로그인한 사용자 |
| GET | `/api_root/Post/<id>/` | 상세 (조회수 +1) |
| PUT / PATCH / DELETE | `/api_root/Post/<id>/` | 수정·삭제 — 작성자만 |
| POST / DELETE | `/api_root/Post/<id>/like/` | 좋아요 / 취소 |
| GET / POST | `/api_root/Post/<id>/comments/` | 댓글 목록 / 작성 |
| DELETE | `/api_root/Comment/<id>/` | 댓글 삭제 — 작성자만 |
| POST | `/api_root/sessions/` | F2: 연습 시작 (`question`). 진행 중 회차가 있으면 먼저 종료 |
| PATCH | `/api_root/sessions/<id>/` | F2: 연습 종료 (앱은 같은 동작의 `POST /api_root/sessions/<id>/end/` 사용) |
| GET | `/api_root/sessions/active/` | F2: 진행 중 회차 1개, 없으면 `204` (Edge가 주기적으로 조회) |
| GET | `/api_root/sessions/` | F2: 본인 연습 회차 목록 (최신순, 회차별 `post_count`). 남의 회차는 404 |
| GET | `/api_root/sessions/<id>/report/` | F3: 회차 리포트 (습관별 횟수, 총 횟수, 연습 시간(분), 분당 습관 횟수, 직전 회차 값과 증감률. 첫 회차면 비교 값 `null`) |
| GET | `/api_root/sessions/trend/?limit=10` | F3: 끝난 회차 최근 N개(1~50)의 회차 번호와 분당 습관 횟수 (오래된 순) |

`habit_type` 값: `gaze_away`(시선 이탈), `head_down`(고개 숙임), `face_touch`(얼굴 만지기), `phone`(휴대폰 보기).

## 테스트

| 대상 | 개수 | 실행 |
|---|---|---|
| Edge 전체 (`tests/test_edge_*.py`) | 220 | `Edge_System/yolov5`에서 `python -m unittest discover -s tests -p "test_edge_*.py"` |
| ├ F1 습관 판정·상태 머신·습관 모드 (`test_edge_habit.py`) | 92 | ↑ |
| ├ F2 회차 폴링·회차별 게시 (`test_edge_session.py`) | 18 | ↑ |
| ├ 게시물 수 측정 도구 (`test_edge_count_posts.py`) | 5 | ↑ |
| ├ (공통평가 02) 추적·구역 (`test_edge_tracking.py`) | 44 | ↑ |
| ├ (공통평가 02) 업로드 큐 (`test_edge_upload_queue.py`) | 37 | ↑ |
| └ `ChangeDetection` 통합 (`test_edge_changedetection.py`) | 24 | ↑ |
| 서버 `blog` 앱 (F1 필드, F2 회차, F3 리포트 포함) | 121 | `Service_System`에서 `python manage.py test blog` |
| API 검증 엔진 (공통평가 01) | 46 | `Service_System/api_test_engine`에서 `python test_photoblog_api.py` (서버 venv) |
| 앱 단위 테스트 | 22 | `Client_System`에서 `gradlew testDebugUnitTest` |

Edge 테스트는 표준 `unittest`만 쓰고, 가짜 시계·가짜 HTTP 세션·가짜 포즈 모델을 넣어 웹캠·네트워크·실제 시간 없이 결정적으로 실행된다.

## 검출기 코드 수정 (강의자료 p.8~11)

[`detect.py`](Edge_System/yolov5/detect.py)는 줄 번호가 아니라 위치를 기준으로 아래 줄만 추가했다 (강의자료의 줄 번호는 2022년 버전 기준). 습관 모드(F1·F2)도 이미 매 프레임 호출되는 `cd.add()` 안에서 처리해 `detect.py`를 더 고치지 않았다.

| 위치 | 추가한 줄 |
|---|---|
| import 영역 | `from changedetection import ChangeDetection  # added` |
| 모델 로드 후 `names` 정의 직후 | `cd = ChangeDetection(names)  # added` |
| `for i, det in enumerate(pred):` 안, `if len(det):` 앞 | `detected = [0 for _ in range(len(names))]  # added` |
| `for *xyxy, conf, cls in reversed(det):` 안 | `detected[int(cls)] = 1  # added` |
| `if view_img:` 바로 앞 | `cd.add(names, detected, save_dir, im0)  # added` |

공통평가 02 편의 기능용 `# added (편의기능)` 3줄(`boxes = []`, `boxes.append(...)`, `cd.track(boxes, im0)`)이 더 있다.

[`changedetection.py`](Edge_System/yolov5/changedetection.py) `ChangeDetection`의 강의자료 로직:

- `__init__`: 클래스 수만큼 `result_prev = [0, ...]`, `/api-token-auth/`로 토큰 발급
- `add()`: 이전 프레임 0 → 현재 1로 바뀐 클래스가 있으면 `title = 클래스명`, `text += 클래스명 + ", "` 후 전송 (`HABIT_MODE=1`이면 `process_habits()`로 분기)
- `send()`: `runs/detect/expN/detected/YYYY/M/D/H-M-S-us.jpg`로 320×240 저장 후 업로드 큐 → `POST /api_root/Post/`

강의자료 대비 바꾼 점: 접속 정보를 환경변수로 받음, `Authorization: Token` 헤더(DRF authtoken), 경로를 `pathlib`·`str()`로 처리, 시각은 `isoformat()` 문자열, 요청 실패가 검출 루프를 멈추지 않도록 업로드 큐로 분리, 최신 YOLOv5의 `names`(dict)를 리스트로 변환.

## 공통평가 02 편의 기능

인터뷰핏의 새 기능이 아니라 공통평가 02에서 만든 기능이다. 동작은 그대로 유지한다.

### 침입 구역 기반 객체 추적 및 배회 감지 — [`tracking.py`](Edge_System/yolov5/tracking.py)

`ZONE`(0~1 비율 다각형)을 지정하면 객체마다 ID를 붙여 추적하고(IoU + 중심점 거리 매칭, `TRACK_MIN_HITS` 확정, `TRACK_MAX_AGE` 유지), 박스 하단 중앙이 구역에 **진입**하거나 `LOITER_SEC`초 이상 **머물 때** 한 번씩 게시한다. `ZONE`이 없거나 `HABIT_MODE=1`이면 쓰지 않는다.

```powershell
$env:ZONE = "0.5,0;1,0;1,1;0.5,1"         # 화면 오른쪽 절반
python detect.py --source 0
```

### 오프라인 업로드 큐 및 비동기 전송 — [`upload_queue.py`](Edge_System/yolov5/upload_queue.py)

게시할 이미지와 메타데이터를 `upload_queue/`에 원자적으로 저장하고 백그라운드 스레드가 오래된 순서로 보낸다. 연결 실패·5xx·429는 1 → 2 → 4 → … 최대 60초 간격으로 재시도, 401은 토큰 재발급, 그 밖의 4xx는 `failed/`로 옮긴다. `created_date`에 검출 시각을 넣어 늦게 올라가도 순서가 맞고, 종료 때 남은 항목은 다음 실행에서 이어서 보낸다. 서버를 끈 채(클라우드면 Wi-Fi를 잠시 끈 채) 실행하면 확인할 수 있다.

## PythonAnywhere 배포

`<id>` = PythonAnywhere 사용자명 (`sunwoo`). Django 6.1은 Python 3.12 이상이 필요하다.

**1. Bash 콘솔 — 코드·가상환경**

```bash
git clone https://github.com/sunwoo1256/mobile-web-finalterm.git ~/mobile-web-finalterm
mkvirtualenv --python=python3.13 interviewfit     # 없으면 python3.12
pip install -r ~/mobile-web-finalterm/Service_System/requirements.txt
```

**2. DB·계정·정적 파일**

```bash
cd ~/mobile-web-finalterm/Service_System
python manage.py migrate
python manage.py createsuperuser                   # 관리자 겸 앱·Edge 계정, 조회용 계정
python manage.py collectstatic --noinput
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

**3. Web 탭** — Manual configuration (이미 웹앱이 있으면 경로만 변경)

- Source code / Working directory: `/home/<id>/mobile-web-finalterm/Service_System`
- Virtualenv: `/home/<id>/.virtualenvs/interviewfit`

**4. WSGI 파일** — 전체를 아래로 교체

```python
import os
import sys

path = '/home/<id>/mobile-web-finalterm/Service_System'
if path not in sys.path:
    sys.path.insert(0, path)

os.environ['DJANGO_SETTINGS_MODULE'] = 'mysite.settings'
os.environ['DJANGO_DEBUG'] = 'False'
os.environ['DJANGO_SECRET_KEY'] = '<2단계에서 출력된 문자열>'

from django.core.wsgi import get_wsgi_application
application = get_wsgi_application()
```

**5. Static files 매핑** — `/media/`가 빠지면 이미지가 표시되지 않는다 (`DEBUG=False`에서는 Django가 media를 제공하지 않음)

| URL | Directory |
|---|---|
| `/static/` | `/home/<id>/mobile-web-finalterm/Service_System/staticfiles` |
| `/media/` | `/home/<id>/mobile-web-finalterm/Service_System/media` |

**6. Reload** 후 `https://<id>.pythonanywhere.com/`, `/api_root/` 확인. `ALLOWED_HOSTS`에는 `.pythonanywhere.com`이 이미 들어 있다. 웹앱 만료 기간은 Web 탭에서 연장한다.

**코드 수정 후 재배포**

```bash
cd ~/mobile-web-finalterm && git pull
workon interviewfit
cd Service_System && pip install -r requirements.txt && python manage.py migrate && python manage.py collectstatic --noinput
```

→ Web 탭 **Reload**.

### Edge → 클라우드 서버로 게시

로컬 PC(웹캠)에서 실행하고 대상 서버만 바꾼다. 로컬 서버는 켤 필요 없다. 앱도 로그인 화면에서 **클라우드**를 골라 같은 계정으로 로그인한다.

```powershell
cd Edge_System/yolov5
venv\Scripts\activate
$env:PHOTOBLOG_HOST = "https://sunwoo.pythonanywhere.com"
$env:PHOTOBLOG_USERNAME = "<클라우드 계정>"
$env:PHOTOBLOG_PASSWORD = "<클라우드 계정 비밀번호>"
$env:HABIT_MODE = "1"
$env:STUDENT_TAG = "<학번 뒤 4자리>"
$env:UPLOAD_QUEUE_DIR = "upload_queue_cloud"      # 로컬용 큐와 분리
python detect.py --source 0
```

시작 로그 `토큰 발급 성공 (https://sunwoo.pythonanywhere.com, <계정>)`으로 대상 서버를 확인할 수 있다.

## 문제 해결

| 증상 | 확인할 것 |
|---|---|
| `토큰 발급 실패: 서버 연결 불가` | 서버 실행 여부, `PHOTOBLOG_HOST` |
| `토큰 발급 실패: 400 (계정/비밀번호 확인)` | 해당 서버에 계정이 있는지 (로컬·클라우드 DB는 별개) |
| `PHOTOBLOG_USERNAME / PHOTOBLOG_PASSWORD 환경변수가 없어...` | 새 터미널에서 환경변수를 다시 지정했는지 |
| Edge가 계속 `진행 중인 연습이 없습니다 → 대기` | 앱과 Edge가 **같은 서버·같은 계정**인지, 앱에서 연습을 시작했는지 |
| 습관이 `n/a`(판정 불가)로만 나옴 | `HABIT_DEBUG=1`로 관절 신뢰도 확인, 얼굴·어깨가 화면에 들어오게 카메라 위치 조정 |
| `DisallowedHost` / 400 | `ALLOWED_HOSTS` — 실기기는 `DJANGO_ALLOWED_HOSTS`에 PC IP 추가 |
| `ImproperlyConfigured: ... DJANGO_SECRET_KEY` | `DJANGO_DEBUG=False`인데 비밀 키를 지정하지 않음 (WSGI 파일 확인) |
| 웹은 되는데 이미지가 안 뜸 | PythonAnywhere Static files의 `/media/` 매핑 |
| 500 Internal Server Error | Web 탭의 Error log |
