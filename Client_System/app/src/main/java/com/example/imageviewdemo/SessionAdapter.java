package com.example.imageviewdemo;

import android.annotation.SuppressLint;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.RecyclerView;

import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;

/** 인터뷰핏 F2: 연습 회차 카드 목록 (회차 번호 · 질문 · 시작 시각 · 연습 시간 · 습관 수) */
public class SessionAdapter extends RecyclerView.Adapter<SessionAdapter.Holder> {
    public interface Listener {
        void onOpen(PracticeSession session);
    }

    private final List<PracticeSession> sessions = new ArrayList<>();
    private final Listener listener;

    public SessionAdapter(Listener listener) {
        this.listener = listener;
    }

    @SuppressLint("NotifyDataSetChanged")
    public void submit(List<PracticeSession> items) {
        sessions.clear();
        sessions.addAll(items);
        notifyDataSetChanged();
    }

    @Override
    public int getItemCount() {
        return sessions.size();
    }

    @NonNull
    @Override
    public Holder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        View view = LayoutInflater.from(parent.getContext()).inflate(R.layout.item_session, parent, false);
        return new Holder(view);
    }

    @Override
    public void onBindViewHolder(@NonNull Holder holder, int position) {
        holder.bind(sessions.get(position));
    }

    class Holder extends RecyclerView.ViewHolder {
        private final TextView number;
        private final TextView status;
        private final TextView question;
        private final TextView meta;
        private final TextView habits;

        Holder(View view) {
            super(view);
            number = view.findViewById(R.id.textSessionNumber);
            status = view.findViewById(R.id.textSessionStatus);
            question = view.findViewById(R.id.textSessionQuestion);
            meta = view.findViewById(R.id.textSessionMeta);
            habits = view.findViewById(R.id.textSessionHabits);
        }

        void bind(PracticeSession s) {
            View v = itemView;
            number.setText(v.getContext().getString(R.string.session_number, s.id));
            status.setVisibility(s.active ? View.VISIBLE : View.GONE);
            question.setText(s.question.isEmpty() ? v.getContext().getString(R.string.session_no_question) : s.question);
            meta.setText(v.getContext().getString(R.string.session_meta,
                    TimeUtils.dateTime(s.startedAt, TimeZone.getDefault()),
                    PracticeSession.formatDuration(s.durationMillis(System.currentTimeMillis()))));
            habits.setText(s.postCount == 0 ? v.getContext().getString(R.string.session_habits_none)
                    : v.getContext().getString(R.string.session_habits, s.postCount));
            v.setOnClickListener(x -> listener.onOpen(s));
        }
    }
}
