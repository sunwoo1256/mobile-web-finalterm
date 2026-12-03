package com.example.imageviewdemo;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class ReportFormatTest {
    @Test
    public void labelsMatchServerHabitCodes() {
        assertEquals("시선 이탈", ReportFormat.label("gaze_away"));
        assertEquals("고개 숙임", ReportFormat.label("head_down"));
        assertEquals("얼굴 만지기", ReportFormat.label("face_touch"));
        assertEquals("휴대폰 보기", ReportFormat.label("phone"));
        assertEquals("unknown", ReportFormat.label("unknown"));
    }

    @Test
    public void rateShowsSignAndHandlesNoComparison() {
        assertEquals("-50%", ReportFormat.rate(-50.0));
        assertEquals("+12.5%", ReportFormat.rate(12.5));
        assertEquals("변화 없음", ReportFormat.rate(0.0));
        assertEquals("비교 불가", ReportFormat.rate(null));
    }

    @Test
    public void diffShowsSign() {
        assertEquals("+2", ReportFormat.diff(2));
        assertEquals("-1", ReportFormat.diff(-1));
        assertEquals("±0", ReportFormat.diff(0));
    }

    @Test
    public void perMinuteHasTwoDecimals() {
        assertEquals("1.50", ReportFormat.perMinute(1.5));
        assertEquals("-", ReportFormat.perMinute(null));
    }

    @Test
    public void fewerHabitsIsBetter() {
        assertEquals(-1, ReportFormat.direction(-27.0));
        assertEquals(1, ReportFormat.direction(10.0));
        assertEquals(0, ReportFormat.direction(0.0));
        assertEquals(0, ReportFormat.direction(null));
    }

    @Test
    public void barHeightScalesToTallestBar() {
        assertEquals(100f, ReportFormat.barHeight(2.0, 2.0, 100f), 0.001f);
        assertEquals(25f, ReportFormat.barHeight(0.5, 2.0, 100f), 0.001f);
        assertEquals(0f, ReportFormat.barHeight(0, 0, 100f), 0.001f);
        assertEquals(0f, ReportFormat.barHeight(1, 0, 100f), 0.001f);
    }
}
