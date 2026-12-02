package com.example.imageviewdemo;

import java.util.Random;

/** 인터뷰핏 F2: 앱에 내장한 모의면접 질문. 같은 질문이 연달아 나오지 않게 무작위로 고른다 */
public final class Questions {
    static final String[] ALL = {
            "1분 동안 자기소개를 해 주세요.",
            "우리 회사에 지원한 동기는 무엇인가요?",
            "본인의 가장 큰 장점과 단점은 무엇인가요?",
            "팀 프로젝트에서 갈등을 해결한 경험을 말해 주세요.",
            "가장 힘들었던 경험과 그것을 극복한 방법은 무엇인가요?",
            "최근에 새로 배운 기술이나 지식이 있다면 소개해 주세요.",
            "실패했던 경험과 그로부터 배운 점을 말해 주세요.",
            "5년 뒤 본인의 모습을 어떻게 그리고 있나요?",
            "리더십을 발휘했던 경험이 있다면 말해 주세요.",
            "마감 기한이 촉박할 때 일을 어떻게 처리하나요?",
            "본인을 한 단어로 표현한다면 무엇인가요?",
            "입사 후 가장 먼저 해 보고 싶은 일은 무엇인가요?",
            "다른 지원자와 비교해 본인만의 강점은 무엇인가요?",
            "스트레스를 어떻게 관리하나요?",
            "마지막으로 하고 싶은 말이 있다면 해 주세요.",
    };

    private final Random random;
    private int last = -1;

    public Questions() {
        this(new Random());
    }

    Questions(Random random) {
        this.random = random;
    }

    /** 직전과 다른 질문 하나 */
    public String next() {
        int index = random.nextInt(ALL.length - 1);
        if (index >= last && last >= 0) {
            index++; // 직전 질문 번호를 건너뛴다
        }
        last = index;
        return ALL[index];
    }
}
