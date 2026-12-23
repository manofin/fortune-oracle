(() => {
  for (const board of document.querySelectorAll('[data-ziwei-board]')) {
    const cells = [...board.querySelectorAll('button[data-branch]')];
    if (!cells.length) continue;
    const svg = board.querySelector('svg');
    const overlays = JSON.parse(board.dataset.overlays);
    const tabs = board.querySelectorAll('[data-period]');
    // The server draws the four points relative to ming. Read grid positions
    // from CSS to keep the same geometry when the board is resized.
    for (const cell of cells) cell.addEventListener('click', () => {
      const points = {};
      for (const other of cells) {
        const offset = (other.dataset.branch - cell.dataset.branch + 12) % 12;
        other.setAttribute('aria-pressed', String(other === cell));
        other.toggleAttribute('data-selected', other === cell);
        other.toggleAttribute('data-sanfang', [4, 6, 8].includes(offset));
        const style = getComputedStyle(other);
        points[offset] = [style.gridColumnStart * 100 - 50, style.gridRowStart * 100 - 50];
      }
      const point = (node, x, y, offset) => {
        node.setAttribute(x, points[offset][0]);
        node.setAttribute(y, points[offset][1]);
      };
      const edges = [[0, 4], [4, 8], [8, 0], [0, 6]];
      svg.querySelectorAll('line').forEach((line, i) => {
        point(line, 'x1', 'y1', edges[i][0]);
        point(line, 'x2', 'y2', edges[i][1]);
      });
      svg.querySelectorAll('circle').forEach((dot, i) => point(dot, 'cx', 'cy', [0, 4, 8, 6][i]));
      board.querySelector('[aria-live]').textContent = cell.dataset.summary;
    });
    for (const tab of tabs) tab.addEventListener('click', () => {
      for (const item of tabs) item.setAttribute('aria-pressed', String(item === tab));
      board.querySelectorAll('[data-period-badge]').forEach(node => node.remove());
      const period = tab.dataset.period;
      if (period === 'natal') return;
      for (const star of board.querySelectorAll('[data-star]')) {
        const label = overlays[period]?.[star.dataset.star];
        if (typeof label !== 'string') continue;
        const badge = document.createElement('i');
        badge.dataset.periodBadge = period;
        badge.textContent = (period === 'daxian' ? '한·' : '년·') + label;
        star.append(badge);
      }
    });
  }
})();
