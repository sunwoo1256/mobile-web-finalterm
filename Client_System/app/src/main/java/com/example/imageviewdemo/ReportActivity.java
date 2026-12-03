package com.example.imageviewdemo;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.TextView;
import android.widget.Toast;

import androidx.annotation.ColorInt;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import com.google.android.material.appbar.MaterialToolbar;
import com.google.android.material.color.MaterialColors;
import com.google.android.material.snackbar.Snackbar;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;

/**
 * 인터뷰핏 F3: 연습 회차 리포트.
 * - 요약: 질문, 시작 시각·연습 시간, 총 습관 횟수, 분당 습관 횟수, 직전 회차 대비 증감 (GET sessions/{id}/report/)
 * - 습관별 횟수 카드 4개와 직전 대비 차이
 * - 회차 비교 막대그래프: 최근 끝난 회차들의 분당 습관 횟수 (GET sessions/trend/)
 * - 습관 순간 사진: 그 회차의 게시물 (GET Post/?session=, 기존 PostAdapter 재사용)
 */
public class ReportActivity extends AppCompatActivity implements PostAdapter.Listener {
    public static final String EXTRA_SESSION_ID = "session_id";
    private static final int TREND_LIMIT = 10;
    private static final int[] STAT_IDS = {R.id.statGazeAway, R.id.statHeadDown, R.id.statFaceTouch, R.id.statPhone};

    private int sessionId;
    private SwipeRefreshLayout swipeRefresh;
    private TrendChartView chart;
    private PostAdapter adapter;
    private int pending; // 아직 끝나지 않은 요청 수 (새로고침 표시용)

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_report);
        sessionId = getIntent().getIntExtra(EXTRA_SESSION_ID, -1);

        MaterialToolbar toolbar = findViewById(R.id.toolbar);
        toolbar.setTitle(getString(R.string.report_title, sessionId));
        toolbar.setNavigationOnClickListener(v -> finish());

        swipeRefresh = findViewById(R.id.swipeRefresh);
        swipeRefresh.setColorSchemeResources(R.color.gradient_center, R.color.gradient_start, R.color.gradient_end);
        swipeRefresh.setOnRefreshListener(this::load);
        chart = findViewById(R.id.trendChart);

        adapter = new PostAdapter(this, getResources().getDisplayMetrics().widthPixels);
        RecyclerView recyclerView = findViewById(R.id.recyclerView);
        recyclerView.setLayoutManager(new LinearLayoutManager(this));
        recyclerView.setAdapter(adapter);

        load();
    }

    /** 리포트·추이·사진을 동시에 요청한다 */
    private void load() {
        pending = 3;
        swipeRefresh.setRefreshing(true);
        String base = ApiConfig.SESSIONS_PATH;
        Async.run(() -> ApiClient.get(this, base + sessionId + "/report/"), (response, error) -> {
            if (ok(response, error)) {
                try {
                    showReport(SessionReport.fromJson(new JSONObject(response.body)));
                } catch (Exception e) {
                    fail(e.getMessage());
                }
            }
        });
        Async.run(() -> ApiClient.get(this, base + "trend/?limit=" + TREND_LIMIT), (response, error) -> {
            if (ok(response, error)) {
                try {
                    showTrend(SessionReport.trendFromJson(new JSONArray(response.body)));
                } catch (Exception e) {
                    fail(e.getMessage());
                }
            }
        });
        Async.run(() -> ApiClient.get(this, ApiConfig.POSTS_PATH + "?session=" + sessionId), (response, error) -> {
            if (ok(response, error)) {
                try {
                    JSONArray array = new JSONArray(response.body);
                    List<Post> posts = new ArrayList<>();
                    for (int i = 0; i < array.length(); i++) {
                        posts.add(Post.fromJson(array.getJSONObject(i)));
                    }
                    showMoments(posts);
                } catch (Exception e) {
                    fail(e.getMessage());
                }
            }
        });
    }

    // ------------------------------------------------------------ 화면 채우기

    private void showReport(SessionReport report) {
        SessionReport.Summary now = report.current;
        PracticeSession s = report.session;
        this.<TextView>findViewById(R.id.textQuestion).setText(
                s.question.isEmpty() ? getString(R.string.session_no_question) : s.question);
        this.<TextView>findViewById(R.id.textMeta).setText(getString(R.string.session_meta,
                TimeUtils.dateTime(s.startedAt, TimeZone.getDefault()),
                PracticeSession.formatDuration(s.durationMillis(System.currentTimeMillis()))));
        this.<TextView>findViewById(R.id.textTotal).setText(getString(R.string.report_count, now.total));
        this.<TextView>findViewById(R.id.textPerMinute).setText(ReportFormat.perMinute(now.perMinute));

        TextView compare = findViewById(R.id.textCompare);
        if (report.previous == null) {
            compare.setText(R.string.report_first_session);
            compare.setTextColor(color(0));
        } else {
            compare.setText(getString(R.string.report_compare, report.previous.id,
                    ReportFormat.perMinute(report.previous.perMinute), ReportFormat.perMinute(now.perMinute),
                    ReportFormat.rate(report.changePerMinute)));
            compare.setTextColor(color(ReportFormat.direction(report.changePerMinute)));
        }

        for (int i = 0; i < ReportFormat.HABITS.length; i++) {
            String habit = ReportFormat.HABITS[i];
            View card = findViewById(STAT_IDS[i]);
            card.<TextView>findViewById(R.id.textHabitLabel).setText(ReportFormat.label(habit));
            card.<TextView>findViewById(R.id.textHabitCount).setText(getString(R.string.report_count, now.counts.get(habit)));
            TextView diff = card.findViewById(R.id.textHabitDiff);
            if (report.previous == null) {
                diff.setText(R.string.report_no_previous_short);
                diff.setTextColor(color(0));
            } else {
                int d = report.countDiff.get(habit);
                diff.setText(getString(R.string.report_diff, ReportFormat.diff(d)));
                diff.setTextColor(color(Integer.signum(d)));
            }
        }
    }

    private void showTrend(List<SessionReport.TrendPoint> points) {
        List<TrendChartView.Bar> bars = new ArrayList<>();
        for (SessionReport.TrendPoint p : points) {
            double value = p.perMinute == null ? 0 : p.perMinute;
            bars.add(new TrendChartView.Bar("#" + p.id, value, p.id == sessionId));
        }
        chart.setBars(bars, getString(R.string.report_trend_empty));
    }

    private void showMoments(List<Post> posts) {
        adapter.submit(posts);
        this.<TextView>findViewById(R.id.textMomentsTitle).setText(getString(R.string.report_moments_count, posts.size()));
        findViewById(R.id.textMomentsEmpty).setVisibility(posts.isEmpty() ? View.VISIBLE : View.GONE);
    }

    /** 좋아짐(-1) 초록, 나빠짐(1) 빨강, 그 외 기본 글자색 */
    @ColorInt
    private int color(int direction) {
        if (direction < 0) {
            return ContextCompat.getColor(this, R.color.report_better);
        }
        if (direction > 0) {
            return ContextCompat.getColor(this, R.color.report_worse);
        }
        return MaterialColors.getColor(findViewById(R.id.reportRoot),
                com.google.android.material.R.attr.colorOnSurfaceVariant);
    }

    // ------------------------------------------------------------ 응답 처리

    /** 요청 하나가 끝났다. 성공이면 true, 실패면 안내하고 false */
    private boolean ok(ApiClient.Response response, Exception error) {
        if (isFinishing()) {
            return false;
        }
        if (--pending <= 0) {
            swipeRefresh.setRefreshing(false);
        }
        if (error == null && response.isSuccessful()) {
            return true;
        }
        if (response != null && response.isUnauthorized()) {
            ApiConfig.logout(this);
            Toast.makeText(this, R.string.session_expired, Toast.LENGTH_LONG).show();
            startActivity(new Intent(this, LoginActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TASK
                    | Intent.FLAG_ACTIVITY_NEW_TASK));
            finish();
            return false;
        }
        fail(error != null ? error.getMessage() : ApiClient.errorMessage(response));
        return false;
    }

    private void fail(String reason) {
        Snackbar.make(findViewById(R.id.reportRoot), getString(R.string.error_report, reason),
                Snackbar.LENGTH_LONG).show();
    }

    // ------------------------------------------------------------ 사진 카드 (PostAdapter)

    @Override
    public void onOpen(Post post, boolean focusComment) {
        startActivity(new Intent(this, DetailActivity.class)
                .putExtra(DetailActivity.EXTRA_POST_ID, post.id)
                .putExtra(DetailActivity.EXTRA_FOCUS_COMMENT, focusComment));
    }

    @Override
    public void onSetLiked(Post post, boolean liked) {
        String path = ApiConfig.POSTS_PATH + post.id + "/like/";
        Async.run(() -> ApiClient.request(this, liked ? "POST" : "DELETE", path, null, null), (response, error) -> {
            if (isFinishing() || error != null || !response.isSuccessful()) {
                return;
            }
            try {
                JSONObject json = new JSONObject(response.body);
                post.liked = json.getBoolean("is_liked");
                post.likeCount = json.getInt("like_count");
                adapter.refreshStats(post);
            } catch (Exception ignored) {
                // 화면 값 유지
            }
        });
    }

    @Override
    public void onMore(Post post, View anchor) {
        onOpen(post, false); // 리포트에서는 삭제 대신 상세 화면으로 (삭제는 피드에서)
    }
}
