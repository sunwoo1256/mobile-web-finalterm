package com.example.imageviewdemo;

import java.util.Locale;

/**
 * 인터뷰핏 F3: 리포트 화면의 글자·숫자 만들기 (안드로이드 없이 단위 테스트할 수 있게 분리).
 * 습관 횟수는 줄어드는 것이 좋아진 것이다.
 */
public final class ReportFormat {
    /** 서버 Post.HABIT_CHOICES와 같은 순서 */
    public static final String[] HABITS = {"gaze_away", "head_down", "face_touch", "phone"};

    private ReportFormat() {
    }

    public static String label(String habit) {
        switch (habit) {
            case "gaze_away":
                return "시선 이탈";
            case "head_down":
                return "고개 숙임";
            case "face_touch":
                return "얼굴 만지기";
            case "phone":
                return "휴대폰 보기";
            default:
                return habit;
        }
    }

    /** 증감률: null → "비교 불가", 0 → "변화 없음", -50.0 → "-50%", 12.5 → "+12.5%" */
    public static String rate(Double percent) {
        if (percent == null) {
            return "비교 불가";
        }
        if (percent == 0) {
            return "변화 없음";
        }
        return (percent > 0 ? "+" : "-") + number(Math.abs(percent)) + "%";
    }

    /** 횟수 차이: 2 → "+2", -1 → "-1", 0 → "±0" */
    public static String diff(int value) {
        if (value == 0) {
            return "±0";
        }
        return (value > 0 ? "+" : "") + value;
    }

    /** 분당 횟수: null → "-", 1.5 → "1.50" */
    public static String perMinute(Double value) {
        return value == null ? "-" : String.format(Locale.US, "%.2f", value);
    }

    /** 좋아졌으면 -1, 나빠졌으면 1, 같거나 알 수 없으면 0 (색을 고르는 데 쓴다) */
    public static int direction(Double change) {
        if (change == null || change == 0) {
            return 0;
        }
        return change < 0 ? -1 : 1;
    }

    /** 막대 높이: 가장 큰 값이 available을 가득 채운다. 값이 모두 0이면 0 */
    public static float barHeight(double value, double max, float available) {
        if (max <= 0 || value <= 0) {
            return 0f;
        }
        return (float) (Math.min(value, max) / max * available);
    }

    /** 12.0 → "12", 12.5 → "12.5" */
    static String number(double value) {
        return value == Math.rint(value) ? String.valueOf((long) value) : String.format(Locale.US, "%.1f", value);
    }
}
