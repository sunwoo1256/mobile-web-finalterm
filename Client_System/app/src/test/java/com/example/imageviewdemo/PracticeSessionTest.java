package com.example.imageviewdemo;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class PracticeSessionTest {
    @Test
    public void formatsDurationUnderAMinuteAsSeconds() {
        assertEquals("0초", PracticeSession.formatDuration(0));
        assertEquals("9초", PracticeSession.formatDuration(9_900));
        assertEquals("0초", PracticeSession.formatDuration(-5_000));
    }

    @Test
    public void formatsDurationWithMinutesAndPaddedSeconds() {
        assertEquals("1분 00초", PracticeSession.formatDuration(60_000));
        assertEquals("2분 03초", PracticeSession.formatDuration(123_000));
    }
}
