export function markedMoments(marks = [], segments = [], maxGapSeconds = 8) {
  return marks.map(mark => {
    const second = Number(mark.second);
    let index = -1;
    let distance = Infinity;
    if (Number.isFinite(second)) {
      segments.forEach((segment, candidate) => {
        const start = Number(segment.inicio);
        const end = Number(segment.fin);
        if (!Number.isFinite(start) || !Number.isFinite(end)) return;
        const gap = second < start ? start - second : second > end ? second - end : 0;
        if (gap < distance) { distance = gap; index = candidate; }
      });
    }
    return { ...mark, segmentIndex: distance <= maxGapSeconds ? index : -1 };
  });
}
