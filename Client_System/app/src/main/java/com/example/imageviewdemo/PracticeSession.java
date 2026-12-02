package com.example.imageviewdemo;

import org.json.JSONObject;

/** 인터뷰핏 F2: 연습 회차 하나 (/api_root/sessions/ 응답의 원소) */
public class PracticeSession {
    public final int id;
    public final String question;
    public final String startedAt;
    public final String endedAt;
    public final boolean active;
    public final int postCount;

    private PracticeSession(JSONObject json) {
        id = json.optInt("id");
        question = Post.string(json, "question");
        startedAt = Post.string(json, "started_at");
        endedAt = Post.string(json, "ended_at");
        active = json.optBoolean("is_active");
        postCount = json.optInt("post_count");
    }

    public static PracticeSession fromJson(JSONObject json) {
        return new PracticeSession(json);
    }

    /** 시작 후 지난 시간(ms). 서버와 휴대폰 시계가 조금 달라도 음수가 되지 않게 한다 */
    public long elapsedMillis(long now) {
        long started = TimeUtils.parseIso(startedAt);
        return started < 0 ? 0 : Math.max(0, now - started);
    }
}
