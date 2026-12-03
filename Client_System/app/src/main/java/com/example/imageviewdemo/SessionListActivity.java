package com.example.imageviewdemo;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AppCompatActivity;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

import com.google.android.material.appbar.MaterialToolbar;

import org.json.JSONArray;

import java.util.ArrayList;
import java.util.List;

/**
 * 인터뷰핏 F2: 내 연습 회차 목록 (GET /api_root/sessions/, 최신순).
 * 끝난 회차를 누르면 그 회차의 습관 게시물(?session=), 진행 중인 회차를 누르면 연습 화면으로 간다.
 */
public class SessionListActivity extends AppCompatActivity implements SessionAdapter.Listener {
    private SwipeRefreshLayout swipeRefresh;
    private TextView summary;
    private View emptyView;
    private SessionAdapter adapter;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_session_list);

        MaterialToolbar toolbar = findViewById(R.id.toolbar);
        toolbar.setNavigationOnClickListener(v -> finish());

        summary = findViewById(R.id.textSummary);
        emptyView = findViewById(R.id.emptyView);
        swipeRefresh = findViewById(R.id.swipeRefresh);
        swipeRefresh.setColorSchemeResources(R.color.gradient_center, R.color.gradient_start, R.color.gradient_end);
        swipeRefresh.setOnRefreshListener(this::load);

        adapter = new SessionAdapter(this);
        RecyclerView recyclerView = findViewById(R.id.recyclerView);
        recyclerView.setLayoutManager(new LinearLayoutManager(this));
        recyclerView.setAdapter(adapter);

        findViewById(R.id.fabNewPractice).setOnClickListener(
                v -> startActivity(new Intent(this, SessionActivity.class)));
    }

    @Override
    protected void onResume() {
        super.onResume();
        load(); // 연습 화면에서 돌아오면 새 회차·습관 수가 바뀌어 있으므로 매번 다시 읽는다
    }

    private void load() {
        swipeRefresh.setRefreshing(true);
        Async.run(() -> ApiClient.get(this, ApiConfig.SESSIONS_PATH), (response, error) -> {
            if (isFinishing()) {
                return;
            }
            swipeRefresh.setRefreshing(false);
            if (response != null && response.isUnauthorized()) {
                ApiConfig.logout(this);
                Toast.makeText(this, R.string.session_expired, Toast.LENGTH_LONG).show();
                startActivity(new Intent(this, LoginActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TASK
                        | Intent.FLAG_ACTIVITY_NEW_TASK));
                finish();
                return;
            }
            if (error != null || !response.isSuccessful()) {
                String reason = error != null ? error.getMessage() : ApiClient.errorMessage(response);
                summary.setText(getString(R.string.error_session, reason));
                return;
            }
            List<PracticeSession> sessions = new ArrayList<>();
            try {
                JSONArray array = new JSONArray(response.body);
                for (int i = 0; i < array.length(); i++) {
                    sessions.add(PracticeSession.fromJson(array.getJSONObject(i)));
                }
            } catch (Exception e) {
                summary.setText(getString(R.string.error_session, e.getMessage()));
                return;
            }
            adapter.submit(sessions);
            summary.setText(getString(R.string.session_list_summary, sessions.size()));
            emptyView.setVisibility(sessions.isEmpty() ? View.VISIBLE : View.GONE);
        });
    }

    @Override
    public void onOpen(PracticeSession session) {
        if (session.active) {
            startActivity(new Intent(this, SessionActivity.class)); // 진행 중이면 이어서 (종료 버튼)
        } else {
            startActivity(new Intent(this, MainActivity.class)
                    .putExtra(MainActivity.EXTRA_SESSION_ID, session.id));
        }
    }
}
