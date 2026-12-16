"use strict";
// This renderer accepts a small projection, never a profile, natal chart or reading text.
window.HarujidoShareCard = Object.freeze({
  drawBrandMark(ctx, x, y, radius, lineWidth) {
    const colors = ["#3f9a6c", "#d6513c", "#b4841f", "#7d8794", "#2e4b7c"];
    const start = -Math.PI / 2;
    const step = 2 * Math.PI / colors.length;
    ctx.lineWidth = lineWidth;
    // Paint the continuous water ring first so antialiasing cannot expose the background at a seam.
    ctx.strokeStyle = colors[4];
    ctx.beginPath(); ctx.arc(x, y, radius, 0, 2 * Math.PI); ctx.stroke();
    colors.slice(0, 4).forEach((color, index) => {
      const overlap = index < 3 ? Math.PI / 180 : 0;
      ctx.strokeStyle = color;
      ctx.beginPath(); ctx.arc(x, y, radius, start + index * step, start + (index + 1) * step + overlap);
      ctx.stroke();
    });
  },
  async render(canvas, {date, keywords, score, home}) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(score) || score < 0 || score > 100
        || !Array.isArray(keywords) || keywords.length !== 3
        || keywords.some(word => typeof word !== "string" || word.length > 20 || !word.trim())) {
      throw new Error("공유할 계산 결과를 확인하지 못했습니다.");
    }
    // A short same-origin home hint for whoever receives the image. Never the reading.
    const homeLabel = typeof home === "string" && home.length <= 80
      ? home.replace(/^https?:\/\//, "").replace(/\/$/, "") : "";
    // Static labels are in core. Load any additional faces before measuring the words.
    await document.fonts.load("40px Pretendard", "하루지도" + keywords.join("") + homeLabel);
    canvas.width = 1080; canvas.height = 1350;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("이 브라우저에서 이미지 카드를 만들 수 없습니다.");
    // The page's almanac palette: warm paper, forest ink, a forest focal panel, sage accents.
    const colors = {paper:"#f6f2ea", ink:"#192f29", muted:"#53675c", green:"#174d3d",
      light:"#faf7f1", sage:"#a3d5b8", line:"#2f4237", panel:"#17241d", rule:"#ddd5c5"};
    ctx.fillStyle = colors.paper; ctx.fillRect(0, 0, 1080, 1350);
    // Same -3% tracking as the page where the canvas supports it.
    const setTracking = (size, em = -0.03) => { if ("letterSpacing" in ctx) ctx.letterSpacing = `${(em * size).toFixed(2)}px`; };
    const text = (value, x, y, size, color = colors.ink, align = "left", weight = 400, tracking = -0.03) => {
      ctx.fillStyle = color; ctx.font = `${weight} ${size}px Pretendard, sans-serif`; setTracking(size, tracking);
      ctx.textAlign = align; ctx.fillText(value, x, y);
    };
    const line = (x1, y, x2, color) => {
      ctx.strokeStyle = color; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(x1, y); ctx.lineTo(x2, y); ctx.stroke();
    };
    // One shared alignment for identity/date, the keyword group and supporting facts.
    window.HarujidoShareCard.drawBrandMark(ctx, 98, 85, 21, 10);
    text("하루지도", 144, 94, 26, colors.ink, "left", 740, 0.085);
    text(date.replaceAll("-", "."), 1008, 94, 44, colors.ink, "right");
    line(72, 132, 1008, colors.rule);
    text("나의 하루를 읽는", 72, 233, 64, colors.ink, "left", 700);
    text("세 단어.", 72, 313, 64, colors.green, "left", 700);

    // Common region + similarity: the three words have equal weight, spacing and color.
    ctx.fillStyle = colors.panel; ctx.beginPath(); ctx.roundRect(64, 366, 952, 648, 20); ctx.fill();
    let wordSize = 124;
    ctx.font = `${wordSize}px Pretendard`; setTracking(wordSize);
    while (keywords.some(word => ctx.measureText(word).width > 750) && wordSize > 32) {
      ctx.font = `${--wordSize}px Pretendard`; setTracking(wordSize);
    }
    const metrics = ctx.measureText(keywords.join(""));
    const wordOffset = (metrics.actualBoundingBoxAscent - metrics.actualBoundingBoxDescent) / 2;
    keywords.forEach((word, index) => {
      const center = 474 + index * 216;
      text(String(index + 1).padStart(2, "0"), 112, center + 11, 28, colors.sage);
      text(word, 188, center + wordOffset, wordSize, colors.light);
      if (index < 2) line(112, 582 + index * 216, 968, colors.line);
    });

    // Keep the index and its limitation adjacent, subordinate to the words.
    text("경험적 해석 지수", 72, 1090, 30, colors.muted, "left", 600);
    text("예측 확률이 아닙니다.", 72, 1141, 40, colors.ink);
    text(String(Math.round(score)), 920, 1138, 76, colors.green, "right", 700);
    text("/ 100", 1008, 1138, 28, colors.muted, "right");
    line(72, 1198, 1008, colors.rule);
    text("내 하루에 비춰 보고, 선택은 내 방식으로.", 72, 1242, 30, colors.muted);
    text(homeLabel ? `내 사주로 시작하기 · ${homeLabel}` : "내 사주로 시작하기", 72, 1280, 26, colors.ink);
    text("오락과 자기성찰을 위한 참고 · 결과 예측 아님", 72, 1330, 42, colors.ink);
    return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob)
      : reject(new Error("이미지를 만들지 못했습니다. 다시 시도해 주세요.")), "image/png"));
  },
});
