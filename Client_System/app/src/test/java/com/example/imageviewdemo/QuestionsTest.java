package com.example.imageviewdemo;

import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Random;
import java.util.Set;

/** 인터뷰핏 F2: 내장 질문을 무작위로 고르되 같은 질문이 연달아 나오지 않는다 */
public class QuestionsTest {
    @Test
    public void nextNeverRepeatsPreviousQuestion() {
        Questions questions = new Questions(new Random(42));
        String previous = questions.next();
        for (int i = 0; i < 1000; i++) {
            String current = questions.next();
            assertNotEquals(previous, current);
            previous = current;
        }
    }

    @Test
    public void everyQuestionCanAppear() {
        Questions questions = new Questions(new Random(7));
        List<String> all = Arrays.asList(Questions.ALL);
        Set<String> seen = new HashSet<>();
        for (int i = 0; i < 1000; i++) {
            String q = questions.next();
            assertTrue(all.contains(q));
            seen.add(q);
        }
        assertTrue(seen.size() == Questions.ALL.length);
    }
}
