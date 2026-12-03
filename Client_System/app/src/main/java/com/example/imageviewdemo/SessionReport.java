package com.example.imageviewdemo;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 인터뷰핏 F3: GET /api_root/sessions/{id}/report/ 응답 */
public class SessionReport {
    /** 회차 하나의 집계 */
    public static class Summary {
        public final int id;
        public final Map<String, Integer> counts = new LinkedHashMap<>();
        public final int total;
        public final double minutes;
        public final Double perMinute; // 연습 시간이 0이면 null

        Summary(JSONObject json) {
            id = json.optInt("id");
            JSONObject c = json.optJSONObject("counts");
            for (String habit : ReportFormat.HABITS) {
                counts.put(habit, c == null ? 0 : c.optInt(habit));
            }
            total = json.optInt("total");
            minutes = json.optDouble("minutes", 0);
            perMinute = optDouble(json, "per_minute");
        }
    }

    /** GET /api_root/sessions/trend/ 의 원소 */
    public static class TrendPoint {
        public final int id;
        public final int round;
        public final Double perMinute;
        public final int total;

        TrendPoint(JSONObject json) {
            id = json.optInt("id");
            round = json.optInt("round");
            perMinute = optDouble(json, "per_minute");
            total = json.optInt("total");
        }
    }

    public final PracticeSession session;
    public final Summary current;
    public final Summary previous; // 첫 연습이면 null
    public final Double changeTotal; // 직전 대비 증감률(%), 비교할 수 없으면 null
    public final Double changePerMinute;
    public final Map<String, Integer> countDiff = new LinkedHashMap<>();

    private SessionReport(JSONObject json) {
        session = PracticeSession.fromJson(json.optJSONObject("session"));
        current = new Summary(json);
        JSONObject prev = json.optJSONObject("previous");
        previous = prev == null ? null : new Summary(prev);
        JSONObject change = json.optJSONObject("change");
        changeTotal = change == null ? null : optDouble(change, "total");
        changePerMinute = change == null ? null : optDouble(change, "per_minute");
        JSONObject diff = change == null ? null : change.optJSONObject("counts");
        for (String habit : ReportFormat.HABITS) {
            countDiff.put(habit, diff == null ? 0 : diff.optInt(habit));
        }
    }

    public static SessionReport fromJson(JSONObject json) {
        return new SessionReport(json);
    }

    public static List<TrendPoint> trendFromJson(JSONArray array) {
        List<TrendPoint> points = new ArrayList<>();
        for (int i = 0; i < array.length(); i++) {
            points.add(new TrendPoint(array.optJSONObject(i)));
        }
        return points;
    }

    static Double optDouble(JSONObject json, String key) {
        return json.isNull(key) ? null : json.optDouble(key);
    }
}
