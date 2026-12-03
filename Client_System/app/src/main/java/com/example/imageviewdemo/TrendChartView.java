package com.example.imageviewdemo;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.AttributeSet;
import android.util.TypedValue;
import android.view.View;

import androidx.annotation.Nullable;
import androidx.core.graphics.ColorUtils;

import com.google.android.material.color.MaterialColors;

import java.util.ArrayList;
import java.util.List;

/**
 * 인터뷰핏 F3: 회차별 분당 습관 횟수 막대그래프.
 * 외부 차트 라이브러리 없이 Canvas로 직접 그린다 (의존성·빌드 문제를 줄이기 위함).
 * 막대 위에는 값, 아래에는 회차 이름을 쓰고, 지금 보고 있는 회차만 진한 색으로 칠한다.
 */
public class TrendChartView extends View {
    public static class Bar {
        final String label;
        final double value;
        final boolean highlighted;

        public Bar(String label, double value, boolean highlighted) {
            this.label = label;
            this.value = value;
            this.highlighted = highlighted;
        }
    }

    private final List<Bar> bars = new ArrayList<>();
    private final Paint barPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint textPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint linePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF rect = new RectF();
    private String emptyText = "";

    public TrendChartView(Context context, @Nullable AttributeSet attrs) {
        super(context, attrs);
        textPaint.setTextAlign(Paint.Align.CENTER);
        textPaint.setTextSize(sp(11));
        linePaint.setStrokeWidth(dp(1));
    }

    public void setBars(List<Bar> items, String whenEmpty) {
        bars.clear();
        bars.addAll(items);
        emptyText = whenEmpty;
        invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        int primary = MaterialColors.getColor(this, androidx.appcompat.R.attr.colorPrimary);
        int onSurface = MaterialColors.getColor(this, com.google.android.material.R.attr.colorOnSurfaceVariant);
        int outline = MaterialColors.getColor(this, com.google.android.material.R.attr.colorOutline);
        textPaint.setColor(onSurface);

        if (bars.isEmpty()) {
            canvas.drawText(emptyText, getWidth() / 2f, getHeight() / 2f, textPaint);
            return;
        }

        float labelArea = dp(20);
        float valueArea = dp(18);
        float left = getPaddingLeft();
        float right = getWidth() - getPaddingRight();
        float baseline = getHeight() - getPaddingBottom() - labelArea;
        float available = baseline - getPaddingTop() - valueArea;
        float slot = (right - left) / bars.size();
        float barWidth = Math.min(dp(36), slot * 0.6f);

        double max = 0;
        for (Bar bar : bars) {
            max = Math.max(max, bar.value);
        }

        linePaint.setColor(outline);
        canvas.drawLine(left, baseline, right, baseline, linePaint);

        for (int i = 0; i < bars.size(); i++) {
            Bar bar = bars.get(i);
            float cx = left + slot * (i + 0.5f);
            float h = Math.max(dp(2), ReportFormat.barHeight(bar.value, max, available));
            rect.set(cx - barWidth / 2, baseline - h, cx + barWidth / 2, baseline);
            barPaint.setColor(bar.highlighted ? primary : ColorUtils.setAlphaComponent(primary, 90));
            canvas.drawRoundRect(rect, dp(6), dp(6), barPaint);

            textPaint.setFakeBoldText(bar.highlighted);
            canvas.drawText(ReportFormat.perMinute(bar.value), cx, baseline - h - dp(5), textPaint);
            canvas.drawText(bar.label, cx, baseline + labelArea - dp(5), textPaint);
        }
        textPaint.setFakeBoldText(false);
    }

    private float dp(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
    }

    private float sp(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, value, getResources().getDisplayMetrics());
    }
}
