package com.example.imageviewdemo;

import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.View;
import android.widget.Chronometer;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AppCompatActivity;

import com.google.android.material.appbar.MaterialToolbar;
import com.google.android.material.button.MaterialButton;
import com.google.android.material.snackbar.Snackbar;

import org.json.JSONObject;

/**
 * 인터뷰핏 F2: 모의면접 연습 화면.
 * 질문 카드(무작위, "다음 질문"), 경과 시간, 연습 시작·종료.
 * 시작하면 서버에 연습 회차가 생기고, 같은 계정으로 실행 중인 Edge가 그 회차에 습관을 기록한다.
 * 종료하면 그 회차의 습관 기록 화면으로 이동한다.
 */
public class SessionActivity extends AppCompatActivity {
    private final Questions questions = new Questions();

    private TextView questionText;
    private TextView statusText;
    private Chronometer timer;
    private MaterialButton nextButton;
    private MaterialButton startStopButton;

    private PracticeSession current; // 진행 중인 회차 (없으면 null)

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_session);

        MaterialToolbar toolbar = findViewById(R.id.toolbar);
        toolbar.setNavigationOnClickListener(v -> finish());

        questionText = findViewById(R.id.questionText);
        statusText = findViewById(R.id.statusText);
        timer = findViewById(R.id.timer);
        nextButton = findViewById(R.id.nextQuestionButton);
        startStopButton = findViewById(R.id.startStopButton);

        questionText.setText(questions.next());
        nextButton.setOnClickListener(v -> questionText.setText(questions.next()));
        startStopButton.setOnClickListener(v -> {
            if (current == null) {
                start();
            } else {
                stop();
            }
        });

        loadActive();
    }

    /** 앱을 다시 열었을 때 진행 중인 회차가 있으면 이어서 보여준다 */
    private void loadActive() {
        setBusy(true);
        Async.run(() -> ApiClient.get(this, ApiConfig.SESSIONS_PATH + "active/"), (response, error) -> {
            setBusy(false);
            if (handleFailure(response, error)) {
                showIdle();
                return;
            }
            if (response.code == 204) {
                showIdle();
            } else {
                showActive(parse(response));
            }
        });
    }

    private void start() {
        String question = questionText.getText().toString();
        setBusy(true);
        Async.run(() -> ApiClient.postForm(this, ApiConfig.SESSIONS_PATH, "question", question),
                (response, error) -> {
                    setBusy(false);
                    if (!handleFailure(response, error)) {
                        showActive(parse(response));
                    }
                });
    }

    private void stop() {
        PracticeSession session = current;
        setBusy(true);
        String path = ApiConfig.SESSIONS_PATH + session.id + "/end/";
        Async.run(() -> ApiClient.request(this, "POST", path, null, null), (response, error) -> {
            setBusy(false);
            if (handleFailure(response, error)) {
                return;
            }
            timer.stop();
            // 단계 7 리포트 화면 전까지는 그 회차의 습관 게시물 목록으로 이동한다
            startActivity(new Intent(this, MainActivity.class)
                    .putExtra(MainActivity.EXTRA_SESSION_ID, session.id));
            finish();
        });
    }

    // ------------------------------------------------------------ 화면 상태

    private void showIdle() {
        current = null;
        timer.stop();
        timer.setBase(SystemClock.elapsedRealtime());
        statusText.setText(R.string.session_status_idle);
        startStopButton.setText(R.string.session_start);
        startStopButton.setIconResource(R.drawable.ic_play);
        nextButton.setEnabled(true);
    }

    private void showActive(PracticeSession session) {
        current = session;
        if (!session.question.isEmpty()) {
            questionText.setText(session.question);
        }
        timer.setBase(SystemClock.elapsedRealtime() - session.elapsedMillis(System.currentTimeMillis()));
        timer.start();
        statusText.setText(getString(R.string.session_status_active, session.id));
        startStopButton.setText(R.string.session_stop);
        startStopButton.setIconResource(R.drawable.ic_stop);
        nextButton.setEnabled(false); // 한 회차 = 한 질문 (리포트에서 질문별로 비교하기 위함)
    }

    private void setBusy(boolean value) {
        startStopButton.setEnabled(!value);
    }

    // ------------------------------------------------------------ 응답 처리

    private PracticeSession parse(ApiClient.Response response) {
        try {
            return PracticeSession.fromJson(new JSONObject(response.body));
        } catch (Exception e) {
            throw new IllegalStateException("연습 회차 응답 형식 오류", e);
        }
    }

    /** 실패했으면 안내하고 true. 토큰이 만료됐으면 로그인 화면으로 보낸다 */
    private boolean handleFailure(ApiClient.Response response, Exception error) {
        if (isFinishing()) {
            return true;
        }
        if (error == null && response.isSuccessful()) {
            return false;
        }
        if (response != null && response.isUnauthorized()) {
            ApiConfig.logout(this);
            Toast.makeText(this, R.string.session_expired, Toast.LENGTH_LONG).show();
            startActivity(new Intent(this, LoginActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TASK
                    | Intent.FLAG_ACTIVITY_NEW_TASK));
            finish();
            return true;
        }
        String reason = error != null ? error.getMessage() : ApiClient.errorMessage(response);
        View root = findViewById(R.id.sessionRoot);
        Snackbar.make(root, getString(R.string.error_session, reason), Snackbar.LENGTH_LONG).show();
        return true;
    }
}
