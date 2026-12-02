// =============================================================================
// ROLL-PRINT CAD — Approval Sheet (Бланк погодження замовлення)
// =============================================================================

let approvalLabelImage = null;
let _cachedContourKey = '';
let _cachedContourPoints = null;
let _lastRenderedContourPoints = null;

// =============================================================================
// Automatic Shaped Die-Cut Contour Tracer (with Shaped Bleed Inset)
// =============================================================================
function _rdpSimplify(pts, eps) {
  if (pts.length <= 3) return pts;
  let maxDist = 0;
  let index = 0;
  const end = pts.length - 1;
  const [x1, y1] = pts[0];
  const [x2, y2] = pts[end];
  const dx = x2 - x1;
  const dy = y2 - y1;
  const denom = Math.hypot(dx, dy) || 1;
  for (let i = 1; i < end; i++) {
    const d = Math.abs(dy * pts[i][0] - dx * pts[i][1] + x2 * y1 - y2 * x1) / denom;
    if (d > maxDist) {
      maxDist = d;
      index = i;
    }
  }
  if (maxDist > eps) {
    const left = _rdpSimplify(pts.slice(0, index + 1), eps);
    const right = _rdpSimplify(pts.slice(index), eps);
    return left.slice(0, -1).concat(right);
  }
  return [pts[0], pts[end]];
}

function traceShapeContourFromImage(img, bleedXRatio, bleedYRatio) {
  if (!img || !img.complete || !img.naturalWidth || !img.naturalHeight) return null;
  try {
    const maxDim = 360;
    const scale = Math.min(maxDim / img.naturalWidth, maxDim / img.naturalHeight, 1.0);
    const mw = Math.max(16, Math.round(img.naturalWidth * scale));
    const mh = Math.max(16, Math.round(img.naturalHeight * scale));

    const off = document.createElement('canvas');
    off.width = mw;
    off.height = mh;
    const octx = off.getContext('2d', { willReadFrequently: true });
    octx.drawImage(img, 0, 0, mw, mh);
    const data = octx.getImageData(0, 0, mw, mh).data;

    // 1. Flood-fill background from all 4 image edges (transparent or near-white)
    const isBg = new Uint8Array(mw * mh);
    const queue = new Int32Array(mw * mh);
    let qHead = 0, qTail = 0;

    function isBgPixel(idx) {
      const p = idx * 4;
      const a = data[p + 3];
      if (a < 200) return true;
      return data[p] > 244 && data[p + 1] > 244 && data[p + 2] > 244;
    }

    function trySeed(x, y) {
      const idx = y * mw + x;
      if (!isBg[idx] && isBgPixel(idx)) {
        isBg[idx] = 1;
        queue[qTail++] = idx;
      }
    }

    for (let x = 0; x < mw; x++) {
      trySeed(x, 0);
      trySeed(x, mh - 1);
    }
    for (let y = 1; y < mh - 1; y++) {
      trySeed(0, y);
      trySeed(mw - 1, y);
    }

    while (qHead < qTail) {
      const idx = queue[qHead++];
      const x = idx % mw;
      const y = (idx - x) / mw;
      if (x > 0) trySeed(x - 1, y);
      if (x + 1 < mw) trySeed(x + 1, y);
      if (y > 0) trySeed(x, y - 1);
      if (y + 1 < mh) trySeed(x, y + 1);
    }

    let bgCount = 0;
    for (let i = 0; i < isBg.length; i++) if (isBg[i]) bgCount++;
    // If < 0.5% background, artwork fills the full rectangle — let standard rect handle it
    if (bgCount < mw * mh * 0.005) return null;

    // 2. Padded binary foreground mask + Chamfer Distance Transform for shaped bleed inset
    const pw = mw + 2;
    const ph = mh + 2;
    const INF = 1e6;
    const dist = new Float32Array(pw * ph);
    const hasBleed = (bleedXRatio > 0.001 || bleedYRatio > 0.001);

    for (let y = 0; y < ph; y++) {
      for (let x = 0; x < pw; x++) {
        const pi = y * pw + x;
        if (x === 0 || y === 0 || x === pw - 1 || y === ph - 1) {
          dist[pi] = 0;
        } else {
          const origIdx = (y - 1) * mw + (x - 1);
          dist[pi] = isBg[origIdx] ? 0 : INF;
        }
      }
    }

    // Forward pass
    for (let y = 1; y < ph - 1; y++) {
      for (let x = 1; x < pw - 1; x++) {
        const pi = y * pw + x;
        let d = dist[pi];
        if (d === 0) continue;
        const d1 = dist[pi - 1] + 1.0;
        const d2 = dist[pi - pw] + 1.0;
        const d3 = dist[pi - pw - 1] + 1.4142;
        const d4 = dist[pi - pw + 1] + 1.4142;
        if (d1 < d) d = d1;
        if (d2 < d) d = d2;
        if (d3 < d) d = d3;
        if (d4 < d) d = d4;
        dist[pi] = d;
      }
    }
    // Backward pass
    for (let y = ph - 2; y >= 1; y--) {
      for (let x = pw - 2; x >= 1; x--) {
        const pi = y * pw + x;
        let d = dist[pi];
        if (d === 0) continue;
        const d1 = dist[pi + 1] + 1.0;
        const d2 = dist[pi + pw] + 1.0;
        const d3 = dist[pi + pw + 1] + 1.4142;
        const d4 = dist[pi + pw - 1] + 1.4142;
        if (d1 < d) d = d1;
        if (d2 < d) d = d2;
        if (d3 < d) d = d3;
        if (d4 < d) d = d4;
        dist[pi] = d;
      }
    }

    // Shaped erosion radius in mask pixels
    const erodeR = hasBleed ? Math.max(1.0, ((bleedXRatio * mw) + (bleedYRatio * mh)) / 2.0) : 0.5;
    const fg = new Uint8Array(pw * ph);
    let startX = -1, startY = -1;
    for (let y = 1; y < ph - 1; y++) {
      for (let x = 1; x < pw - 1; x++) {
        const pi = y * pw + x;
        if (dist[pi] >= erodeR) {
          fg[pi] = 1;
          if (startX === -1) {
            startX = x;
            startY = y;
          }
        }
      }
    }
    if (startX === -1) return null;

    // 3. Moore-Neighbor contour tracing (clockwise)
    const dirs = [
      [-1, 0], [-1, -1], [0, -1], [1, -1],
      [1, 0], [1, 1], [0, 1], [-1, 1]
    ];
    const contour = [];
    let cx = startX, cy = startY;
    let backDir = 0; // entered from left (-1, 0)
    const maxSteps = pw * ph;
    let steps = 0;

    do {
      contour.push([cx - 1, cy - 1]);
      let found = false;
      for (let k = 1; k <= 8; k++) {
        const dIdx = (backDir + k) % 8;
        const nx = cx + dirs[dIdx][0];
        const ny = cy + dirs[dIdx][1];
        if (fg[ny * pw + nx]) {
          cx = nx;
          cy = ny;
          backDir = (dIdx + 4) % 8;
          found = true;
          break;
        }
      }
      if (!found) break;
      steps++;
    } while ((cx !== startX || cy !== startY) && steps < maxSteps);

    if (contour.length < 8) return null;

    // 4. Simplify polygon with RDP (split closed loop at farthest point)
    let farIdx = 0, maxD2 = -1;
    for (let i = 1; i < contour.length; i++) {
      const dx = contour[i][0] - contour[0][0];
      const dy = contour[i][1] - contour[0][1];
      const d2 = dx * dx + dy * dy;
      if (d2 > maxD2) { maxD2 = d2; farIdx = i; }
    }
    const part1 = _rdpSimplify(contour.slice(0, farIdx + 1), 0.75);
    const part2 = _rdpSimplify(contour.slice(farIdx).concat([contour[0]]), 0.75);
    const simplified = part1.slice(0, -1).concat(part2.slice(0, -1));

    if (simplified.length < 4) return null;

    // Normalize to [0..1]
    return simplified.map(([x, y]) => [
      Math.round((x / (mw - 1)) * 10000) / 10000,
      Math.round((y / (mh - 1)) * 10000) / 10000
    ]);
  } catch (e) {
    console.warn('Auto contour trace error:', e);
    return null;
  }
}

function getActiveApprovalContourPoints(img, labelW, labelH, fileW, fileH, contourMode, isCircle) {
  if (contourMode !== 'auto' || isCircle) return null;

  const bleedXRatio = (fileW > labelW + 0.1) ? Math.max(0, (fileW - labelW) / (2.0 * fileW)) : 0;
  const bleedYRatio = (fileH > labelH + 0.1) ? Math.max(0, (fileH - labelH) / (2.0 * fileH)) : 0;

  // Priority 1: Use exact vector cut contour from PDF if dimensions match closely
  if (currentFile?.cut_contour_points && currentFile.cut_contour_points.length >= 3) {
    const origCutW = currentFile.cut_width_mm || labelW;
    const origCutH = currentFile.cut_height_mm || labelH;
    if (Math.abs(labelW - origCutW) <= 0.5 && Math.abs(labelH - origCutH) <= 0.5) {
      return currentFile.cut_contour_points;
    }
  }

  // Priority 2: Trace silhouette from image and inset smoothly by shaped bleed
  const key = `${img?.src?.slice(0, 64) || ''}|${bleedXRatio.toFixed(4)}|${bleedYRatio.toFixed(4)}`;
  if (key === _cachedContourKey) return _cachedContourPoints;
  _cachedContourKey = key;
  _cachedContourPoints = traceShapeContourFromImage(img, bleedXRatio, bleedYRatio);
  return _cachedContourPoints;
}

function drawNormalizedContour(ctx, pts, x, y, w, h, rotDeg, color, lineWidth, dashArr) {
  if (!pts || pts.length < 3) return;
  ctx.strokeStyle = color;
  ctx.lineWidth = lineWidth;
  ctx.setLineDash(dashArr);
  ctx.beginPath();
  for (let i = 0; i < pts.length; i++) {
    const nx = pts[i][0];
    const ny = pts[i][1];
    let u = nx, v = ny;
    if (rotDeg === 90) {
      u = 1.0 - ny; v = nx;
    } else if (rotDeg === 180) {
      u = 1.0 - nx; v = 1.0 - ny;
    } else if (rotDeg === 270) {
      u = ny; v = 1.0 - nx;
    }
    const px = x + u * w;
    const py = y + v * h;
    if (i === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.stroke();
  ctx.setLineDash([]);
}

function initApprovalSheet() {
  document.getElementById('btnApprovalSheet')?.addEventListener('click', openApprovalModal);
  document.getElementById('btnCloseApprovalModal')?.addEventListener('click', closeApprovalModal);
  document.getElementById('btnApprovalModalBackdrop')?.addEventListener('click', closeApprovalModal);
  document.getElementById('btnExportApprovalPdf')?.addEventListener('click', exportApprovalPdf);
  document.getElementById('btnExportApprovalPng')?.addEventListener('click', exportApprovalPng);

  // Re-render canvas on any input change
  const modal = document.getElementById('approvalModal');
  if (modal) {
    modal.querySelectorAll('input, select, textarea').forEach(el => {
      el.addEventListener('input', () => {
        if (el.id === 'approvalManager') localStorage.setItem('approval_manager', el.value);
        if (el.id === 'approvalDesigner') localStorage.setItem('approval_designer', el.value);
        renderApprovalCanvas();
      });
      el.addEventListener('change', renderApprovalCanvas);
    });
  }

  // Material combobox (select preset OR type custom value)
  const matBtn = document.getElementById('btnMaterialDropdown');
  const matMenu = document.getElementById('approvalMaterialMenu');
  const matInput = document.getElementById('approvalMaterial');
  if (matBtn && matMenu && matInput) {
    matBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      matMenu.classList.toggle('hidden');
    });
    matMenu.querySelectorAll('.approval-mat-opt').forEach(opt => {
      opt.addEventListener('click', () => {
        matInput.value = opt.dataset.val || opt.textContent.trim();
        matMenu.classList.add('hidden');
        renderApprovalCanvas();
      });
    });
    document.addEventListener('click', (e) => {
      if (!matMenu.classList.contains('hidden') && !matMenu.contains(e.target) && e.target !== matBtn) {
        matMenu.classList.add('hidden');
      }
    });
  }

  // ESC key to close menu or modal
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (matMenu && !matMenu.classList.contains('hidden')) {
        matMenu.classList.add('hidden');
        return;
      }
      const m = document.getElementById('approvalModal');
      if (m && !m.classList.contains('hidden')) closeApprovalModal();
    }
  });
}

function openApprovalModal() {
  const modal = document.getElementById('approvalModal');
  if (!modal) return;

  const p = currentLayout ? currentLayout.params : { label_width: 72, label_height: 36, roll_width: 330, gap_x: 2 };
  const a = currentLayout ? currentLayout.active : { winding_scheme: 1 };

  const rawName = currentFile?.original_filename || document.getElementById('currentFileName')?.innerText || 'макет_етикетки';
  const cleanName = rawName.replace(/\.[^/.]+$/, "");

  const today = new Date();
  const dateStr = String(today.getDate()).padStart(2, '0') + '.' + 
                  String(today.getMonth() + 1).padStart(2, '0') + '.' + 
                  today.getFullYear();

  const circInput = document.getElementById('calcCirculationInput');
  const circVal = circInput?.value ? parseInt(circInput.value) : 10000;

  // Pre-fill inputs
  setVal('approvalFileName', cleanName);
  setVal('approvalDate', dateStr);
  setVal('approvalCirculation', circVal);
  setVal('approvalLabelW', p.label_width);
  setVal('approvalLabelH', p.label_height);
  setVal('approvalRollWidth', p.roll_width);
  setVal('approvalExitWidth', '');
  setVal('approvalKnife', '');
  
  if (!document.getElementById('approvalMaterial').value) {
    setVal('approvalMaterial', 'білий глянцевий поліпропілен');
  }

  // Glue radio
  setRadio('approvalGlue', 'acrylic');

  // Application radio synced with current app mode
  const currentAppMode = document.querySelector('input[name="appType"]:checked')?.value || 'auto';
  setRadio('approvalApplicator', currentAppMode === 'manual' ? 'manual' : 'auto');

  setVal('approvalLabelsPerRoll', '');
  setVal('approvalGap', '4 мм (стандарт)');
  setVal('approvalLanes', '1 шт');
  setVal('approvalCore', '76');
  setVal('approvalPantone', 'відсутні');
  
  const noBrandCheck = document.getElementById('approvalNoBranding');
  if (noBrandCheck) noBrandCheck.checked = false;

  setVal('approvalManager', localStorage.getItem('approval_manager') || '');
  setVal('approvalDesigner', localStorage.getItem('approval_designer') || '');
  setVal('approvalApprovedBy', '');
  setVal('approvalApprovalDate', '');

  // Sync unwinding orientation from active layout (manual or auto FINAT)
  const rawRot = currentLayout?.active?.rotation ?? currentLayout?.params?.chosen_rotation ?? 0;
  const normRot = ((parseInt(rawRot, 10) || 0) % 360 + 360) % 360;
  setVal('approvalRollRotation', String(normRot));
  document.getElementById('approvalMaterialMenu')?.classList.add('hidden');

  // Pre-load image for canvas
  const imgUrl = currentPreviewUrl || (currentFile ? currentFile.preview_data_url : null);
  if (imgUrl) {
    approvalLabelImage = new Image();
    approvalLabelImage.onload = () => renderApprovalCanvas();
    approvalLabelImage.src = imgUrl;
  } else {
    approvalLabelImage = null;
  }

  modal.classList.remove('hidden');
  renderApprovalCanvas();
}

function closeApprovalModal() {
  const modal = document.getElementById('approvalModal');
  if (modal) modal.classList.add('hidden');
}

function setVal(id, val) {
  const el = document.getElementById(id);
  if (el) el.value = val;
}

function getVal(id, defaultVal = '') {
  const el = document.getElementById(id);
  return el ? (el.value || defaultVal) : defaultVal;
}

function setRadio(name, val) {
  const r = document.querySelector(`input[name="${name}"][value="${val}"]`);
  if (r) r.checked = true;
}

function getRadio(name, defaultVal = '') {
  const r = document.querySelector(`input[name="${name}"]:checked`);
  return r ? r.value : defaultVal;
}

// =============================================================================
// Canvas Renderer (A4 Landscape at 200 DPI: 2338 x 1654 px)
// =============================================================================
function renderApprovalCanvas() {
  const canvas = document.getElementById('approvalCanvas');
  if (!canvas) return;

  const ctx = canvas.getContext('2d');
  const W = 2338;
  const H = 1654;
  canvas.width = W;
  canvas.height = H;

  // Scale factor from PDF points (841.89 x 595.28) to canvas pixels
  const s = W / 841.89;

  // Clean White Background
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, W, H);

  // Data
  const dateStr = getVal('approvalDate', '09.11.2026');
  const fileName = getVal('approvalFileName', 'макет_етикетки');
  const labelW = parseFloat(getVal('approvalLabelW', '72'));
  const labelH = parseFloat(getVal('approvalLabelH', '36'));
  const circStr = `${getVal('approvalCirculation', '10000')} шт`;
  const rollWStr = `${getVal('approvalRollWidth', '330')} мм`;
  const exitWStr = getVal('approvalExitWidth', '');
  const knifeStr = getVal('approvalKnife', '');
  const matStr = getVal('approvalMaterial', 'білий глянцевий поліпропілен');
  const glueType = getRadio('approvalGlue', 'acrylic');
  const appType = getRadio('approvalApplicator', 'auto');
  const rawLpr = getVal('approvalLabelsPerRoll', '').trim();
  const labelsPerRoll = rawLpr ? (rawLpr.includes('шт') || rawLpr.includes('мм') ? rawLpr : `${rawLpr} шт`) : '';
  const gapStr = getVal('approvalGap', '4 мм (стандарт)');
  const lanesStr = getVal('approvalLanes', '1 шт');
  const coreStr = `${getVal('approvalCore', '76')} мм`;
  const managerStr = getVal('approvalManager', '');
  const designerStr = getVal('approvalDesigner', '');
  const approvedStr = getVal('approvalApprovedBy', '');
  const approvalDateStr = getVal('approvalApprovalDate', '');
  const pantoneStr = getVal('approvalPantone', 'відсутні');
  const noBrand = document.getElementById('approvalNoBranding')?.checked || false;
  const showCutContour = document.getElementById('approvalShowCutContour') ? document.getElementById('approvalShowCutContour').checked : true;
  const contourMode = getVal('approvalContourMode', 'auto');
  _lastRenderedContourPoints = null;

  const rotEl = document.getElementById('approvalRollRotation');
  const rawRot = rotEl ? rotEl.value : (currentLayout?.active?.rotation ?? currentLayout?.params?.chosen_rotation ?? 0);
  const layoutRot = ((parseInt(rawRot, 10) || 0) % 360 + 360) % 360;

  // Update bleed badge in modal UI
  const totalW = currentFile?.total_width_mm || 0;
  const totalH = currentFile?.total_height_mm || 0;
  const totalFileEl = document.getElementById('approvalTotalFileSize');
  const bleedBadgeEl = document.getElementById('approvalBleedBadge');
  if (totalFileEl) {
    totalFileEl.innerText = (totalW > 0 && totalH > 0) ? `${totalW} × ${totalH} мм` : 'Збігається з висічкою';
  }
  if (bleedBadgeEl) {
    if (totalW > (labelW + 0.1) || totalH > (labelH + 0.1)) {
      const calcBleed = Math.max(0, Math.round(((totalW - labelW) / 2.0) * 10) / 10);
      bleedBadgeEl.innerText = `${calcBleed} мм з кожного боку`;
      bleedBadgeEl.className = 'font-mono text-[#00e5ff] font-semibold';
    } else {
      bleedBadgeEl.innerText = '0.0 мм (без вильотів)';
      bleedBadgeEl.className = 'font-mono text-[#888888] font-semibold';
    }
  }

  // Colors
  const cHeaderCyan = '#00aeef';
  const cLightCyan = '#8dd8f8';
  const cYellow = '#fff200';
  const cMagenta = '#ec008c';
  const cRedText = '#d2232a';
  const cRedBorder = '#ed1c24';
  const cDark = '#231f20';

  function drawFittedText(text, x, y, maxW, startPt, minPt = 4.5, isBold = true) {
    let sz = startPt;
    while (sz > minPt) {
      ctx.font = `${isBold ? 'bold ' : ''}${sz * s}px sans-serif`;
      if (ctx.measureText(String(text)).width <= maxW) break;
      sz -= 0.25;
    }
    ctx.font = `${isBold ? 'bold ' : ''}${Math.max(sz, minPt) * s}px sans-serif`;
    ctx.fillText(String(text), x, y);
  }

  function drawCenteredText(text, cx, y, maxW, startPt, minPt = 4.5, isBold = true) {
    let sz = startPt;
    while (sz > minPt) {
      ctx.font = `${isBold ? 'bold ' : ''}${sz * s}px sans-serif`;
      if (ctx.measureText(String(text)).width <= maxW) break;
      sz -= 0.25;
    }
    ctx.font = `${isBold ? 'bold ' : ''}${Math.max(sz, minPt) * s}px sans-serif`;
    const tw = ctx.measureText(String(text)).width;
    ctx.fillText(String(text), cx - tw / 2, y);
  }

  // 1. TOP HEADER BANNER
  ctx.fillStyle = cHeaderCyan;
  ctx.fillRect(0, 0, W, 44.8 * s);

  ctx.fillStyle = '#ffffff';
  ctx.textBaseline = 'middle';
  drawFittedText('ТЕХНІЧНЕ ЗАВДАННЯ НА ВИГОТОВЛЕННЯ ЕТИКЕТКИ ЦИФРОВИЙ РУЛОННИЙ ДРУК', 14 * s, 22.4 * s, 654 * s, 16.0, 11.0, true);

  ctx.font = `bold ${13.0 * s}px sans-serif`;
  ctx.fillText('ДАТА:', 676 * s, 22.4 * s);

  // Date Box
  ctx.fillStyle = '#ffffff';
  ctx.strokeStyle = cDark;
  ctx.lineWidth = 1.0 * s;
  ctx.fillRect(728 * s, 11 * s, 102 * s, 23 * s);
  ctx.strokeRect(728 * s, 11 * s, 102 * s, 23 * s);

  ctx.fillStyle = cDark;
  ctx.font = `bold ${11.5 * s}px sans-serif`;
  ctx.fillText(dateStr, 739 * s, 23 * s);

  // 2. SUBHEADER (Filename + Cut Contour)
  const sbX0 = 524 * s;
  ctx.fillStyle = cLightCyan;
  ctx.fillRect(0, 44.8 * s, sbX0, 23.2 * s);

  ctx.fillStyle = cDark;
  ctx.font = `bold ${11.5 * s}px sans-serif`;
  ctx.fillText('Назва файлу', 14 * s, 56.4 * s);

  // Filename box
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(108 * s, 48 * s, 234 * s, 17 * s);
  ctx.strokeRect(108 * s, 48 * s, 234 * s, 17 * s);

  ctx.fillStyle = cDark;
  drawFittedText(fileName, 114 * s, 57 * s, 224 * s, 9.5, 5.0, true);

  // Cut contour yellow box
  ctx.fillStyle = cYellow;
  ctx.fillRect(350 * s, 48 * s, 166 * s, 17 * s);
  ctx.strokeStyle = cMagenta;
  ctx.lineWidth = 1.0 * s;
  ctx.strokeRect(350 * s, 48 * s, 166 * s, 17 * s);

  ctx.fillStyle = cDark;
  ctx.font = `bold ${10.5 * s}px sans-serif`;
  ctx.fillText('Контур різу', 358 * s, 57 * s);

  // Magenta dashed line
  ctx.strokeStyle = cMagenta;
  ctx.lineWidth = 2.0 * s;
  ctx.setLineDash([4 * s, 3 * s]);
  ctx.beginPath();
  ctx.moveTo(432 * s, 56.5 * s);
  ctx.lineTo(508 * s, 56.5 * s);
  ctx.stroke();
  ctx.setLineDash([]);

  // 3. RIGHT SIDEBAR
  ctx.fillStyle = cLightCyan;
  ctx.fillRect(sbX0, 44.8 * s, W - sbX0, H - 44.8 * s);

  function drawParamRow(labelLines, yCenter, boxX0 = 638, boxW = 192, boxH = 17, val = '', valColor = cRedText, fontSz = 10.5) {
    const lines = Array.isArray(labelLines) ? labelLines : [labelLines];
    const lblMaxW = (boxX0 * s) - (sbX0 + 12 * s);
    ctx.fillStyle = cDark;
    if (lines.length === 1) {
      drawFittedText(lines[0], sbX0 + 6 * s, yCenter * s, lblMaxW, 11.5, 8.5, true);
    } else {
      let sz = 10.5;
      while (sz > 8.0) {
        ctx.font = `bold ${sz * s}px sans-serif`;
        if (ctx.measureText(String(lines[0])).width <= lblMaxW && ctx.measureText(String(lines[1])).width <= lblMaxW) break;
        sz -= 0.25;
      }
      ctx.font = `bold ${Math.max(sz, 8.0) * s}px sans-serif`;
      ctx.fillText(String(lines[0]), sbX0 + 6 * s, (yCenter - 6.2) * s);
      ctx.fillText(String(lines[1]), sbX0 + 6 * s, (yCenter + 6.2) * s);
    }

    const bx = boxX0 * s;
    const by = (yCenter - boxH / 2) * s;
    const bw = boxW * s;
    const bh = boxH * s;

    ctx.fillStyle = '#ffffff';
    ctx.strokeStyle = cDark;
    ctx.lineWidth = 1.0 * s;
    ctx.fillRect(bx, by, bw, bh);
    ctx.strokeRect(bx, by, bw, bh);

    if (val) {
      ctx.fillStyle = valColor;
      drawFittedText(val, bx + 5 * s, yCenter * s, bw - 10 * s, fontSz, 4.5, true);
    }
  }

  // Block 1: Print run, roll dimensions, material
  drawParamRow('Тираж, шт', 84, 638, 192, 17, circStr);
  drawParamRow(['Вихід з рулону', '(ширина, мм)'], 111, 638, 84, 17, exitWStr);
  
  ctx.fillStyle = cDark;
  ctx.font = `bold ${11.0 * s}px sans-serif`;
  ctx.fillText('НІЖ', 732 * s, 111 * s);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(764 * s, 102.5 * s, 66 * s, 17 * s);
  ctx.strokeRect(764 * s, 102.5 * s, 66 * s, 17 * s);
  if (knifeStr) {
    ctx.fillStyle = cRedText;
    drawFittedText(knifeStr, 769 * s, 111 * s, 56 * s, 10.0, 5.5, true);
  }

  drawParamRow('Ширина, мм', 138, 638, 84, 17, rollWStr);
  drawParamRow('Матеріал', 163, 638, 192, 17, matStr, cRedText, 9.8);

  // Block 2: Glue & Applicator
  // Клей: Акрил + / Каучук
  const singleLblMaxW = (638 * s) - (sbX0 + 12 * s);
  ctx.fillStyle = cDark;
  drawFittedText('Клей', sbX0 + 6 * s, 192 * s, singleLblMaxW, 11.5, 8.5, true);
  ctx.font = `bold ${10.0 * s}px sans-serif`;
  ctx.fillText('Акрил', 638 * s, 192 * s);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(682 * s, 184 * s, 18 * s, 16 * s);
  ctx.strokeRect(682 * s, 184 * s, 18 * s, 16 * s);
  if (glueType === 'acrylic') {
    ctx.fillStyle = cRedText;
    ctx.font = `bold ${12.0 * s}px sans-serif`;
    ctx.fillText('+', 686.5 * s, 192 * s);
  }

  ctx.fillStyle = cDark;
  ctx.font = `bold ${10.0 * s}px sans-serif`;
  ctx.fillText('Каучук', 722 * s, 192 * s);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(776 * s, 184 * s, 18 * s, 16 * s);
  ctx.strokeRect(776 * s, 184 * s, 18 * s, 16 * s);
  if (glueType === 'rubber') {
    ctx.fillStyle = cRedText;
    ctx.font = `bold ${12.0 * s}px sans-serif`;
    ctx.fillText('+', 780.5 * s, 192 * s);
  }

  // Поклейщик: Автм. + / Ручний
  ctx.fillStyle = cDark;
  drawFittedText('Поклейщик', sbX0 + 6 * s, 218 * s, singleLblMaxW, 11.5, 8.5, true);
  ctx.font = `bold ${10.0 * s}px sans-serif`;
  ctx.fillText('Автм.', 638 * s, 218 * s);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(682 * s, 210 * s, 18 * s, 16 * s);
  ctx.strokeRect(682 * s, 210 * s, 18 * s, 16 * s);
  if (appType === 'auto') {
    ctx.fillStyle = cRedText;
    ctx.font = `bold ${12.0 * s}px sans-serif`;
    ctx.fillText('+', 686.5 * s, 218 * s);
  }

  ctx.fillStyle = cDark;
  ctx.font = `bold ${10.0 * s}px sans-serif`;
  ctx.fillText('Ручний', 722 * s, 218 * s);
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(776 * s, 210 * s, 18 * s, 16 * s);
  ctx.strokeRect(776 * s, 210 * s, 18 * s, 16 * s);
  if (appType === 'manual') {
    ctx.fillStyle = cRedText;
    ctx.font = `bold ${12.0 * s}px sans-serif`;
    ctx.fillText('+', 780.5 * s, 218 * s);
  }

  // Block 3: Winding & Roll Specs
  drawParamRow(['К-сть. етикеток', 'в рулоні, шт'], 249, 638, 192, 17, labelsPerRoll);
  drawParamRow(['Відстань між', 'етикетками,мм'], 279, 638, 192, 17, gapStr, cRedText, 10.0);
  drawParamRow(['Кількість рядів', 'в рулоні, шт'], 309, 638, 192, 17, lanesStr);
  drawParamRow('Втулка, мм', 336, 638, 192, 17, coreStr);

  // Block 4: Signatures
  const sigs = [
    ['Менеджер:', managerStr, 366],
    ['Дизайнер:', designerStr, 391],
    ['Затвердив:', approvedStr, 416],
    ['Дата:', approvalDateStr, 441]
  ];
  sigs.forEach(([lbl, val, y]) => {
    ctx.fillStyle = cDark;
    drawFittedText(lbl, sbX0 + 6 * s, y * s, singleLblMaxW, 11.5, 8.5, true);

    ctx.fillStyle = '#ffffff';
    ctx.fillRect(638 * s, (y - 9) * s, 192 * s, 18 * s);
    ctx.strokeRect(638 * s, (y - 9) * s, 192 * s, 18 * s);

    if (val) {
      ctx.fillStyle = cDark;
      drawFittedText(val, 644 * s, y * s, 182 * s, 9.5, 5.5, false);
    }
  });

  // Block 5: Warning Box
  const wx = sbX0 + 10 * s;
  const wy = 466 * s;
  const ww = 296 * s;
  const wh = 118 * s;

  ctx.fillStyle = cYellow;
  ctx.fillRect(wx, wy, ww, wh);
  ctx.strokeStyle = cRedBorder;
  ctx.lineWidth = 1.5 * s;
  ctx.strokeRect(wx, wy, ww, wh);

  ctx.fillStyle = cDark;
  ctx.font = `bold ${12.5 * s}px sans-serif`;
  ctx.fillText('Будь ласка, будьте уважні!', wx + 12 * s, wy + 18 * s);

  const warnLines = [
    'Після затвердження макета Замовник несе',
    'відповідальність за правильність всієї вказаної',
    'інформації, а саме: дані по матеріалу, розміри',
    'та конфігурація етикетки, намотка, текстова',
    'інформація, штрих-код, наявність та',
    'розташування знаків та елементів дизайну.'
  ];
  ctx.font = `${10.0 * s}px sans-serif`;
  let lY = wy + 36 * s;
  warnLines.forEach(wl => {
    ctx.fillText(wl, wx + 12 * s, lY);
    lY += 14.0 * s;
  });

  // 4. MIDDLE STRIP: CMYK, PANTONE, BRANDING
  const midY0 = 368 * s;
  const midH = 34 * s;
  ctx.fillStyle = cLightCyan;
  ctx.fillRect(0, midY0, sbX0, midH);

  // CMYK Swatches
  const swatches = [
    ['C', '#00aeef', '#ffffff'],
    ['M', '#ec008c', '#ffffff'],
    ['Y', '#fff200', cDark],
    ['K', '#231f20', '#ffffff']
  ];
  let curCx = 16 * s;
  swatches.forEach(([letter, bg, fg]) => {
    ctx.fillStyle = bg;
    ctx.fillRect(curCx, midY0 + 4 * s, 23 * s, midH - 8 * s);
    ctx.strokeStyle = cDark;
    ctx.lineWidth = 0.8 * s;
    ctx.strokeRect(curCx, midY0 + 4 * s, 23 * s, midH - 8 * s);

    ctx.fillStyle = fg;
    ctx.font = `bold ${15.0 * s}px sans-serif`;
    ctx.fillText(letter, curCx + 6 * s, midY0 + 17 * s);
    curCx += 26 * s;
  });

  ctx.fillStyle = cDark;
  ctx.font = `bold ${9.5 * s}px sans-serif`;
  ctx.fillText('Додаткові кольори (Pantone)', 124 * s, midY0 + 17 * s);

  // Pantone box
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(294 * s, midY0 + 7 * s, 72 * s, midH - 14 * s);
  ctx.strokeRect(294 * s, midY0 + 7 * s, 72 * s, midH - 14 * s);
  ctx.fillStyle = cDark;
  drawFittedText(pantoneStr, 300 * s, midY0 + 17 * s, 62 * s, 9.0, 5.5, true);

  // Без брендування
  ctx.fillStyle = cDark;
  ctx.font = `bold ${9.5 * s}px sans-serif`;
  ctx.fillText('Без брендування', 376 * s, midY0 + 17 * s);

  ctx.fillStyle = '#ffffff';
  ctx.fillRect(482 * s, midY0 + 7 * s, 20 * s, midH - 14 * s);
  ctx.strokeRect(482 * s, midY0 + 7 * s, 20 * s, midH - 14 * s);
  if (noBrand) {
    ctx.fillStyle = cRedText;
    ctx.font = `bold ${13.0 * s}px sans-serif`;
    ctx.fillText('+', 486 * s, midY0 + 17 * s);
  }

  // 5. CENTRAL ARTWORK AREA
  ctx.fillStyle = cDark;
  const isApprCircle = (currentLayout?.params?.shape === 'circle');
  const apprDimsStr = `${labelW}x${labelH}мм`;

    // Draw Artwork (Spanning generous area across the left half up to right sidebar)
    // Starts at y=130 to give ample space above for dimensions text (86px..118px)
    const artTargetBox = {
      x: 28 * s,
      y: 130 * s,
      w: 480 * s,
      h: 215 * s
    };

    if (approvalLabelImage && approvalLabelImage.complete && approvalLabelImage.naturalWidth > 0) {
      // Determine file's raw total dimensions
      // Prioritize natural image aspect ratio; if currentFile has mm dimensions use them
      let fileW = currentFile?.total_width_mm || 0;
      let fileH = currentFile?.total_height_mm || 0;
      const imgAspect = approvalLabelImage.naturalWidth / approvalLabelImage.naturalHeight;
      if (fileW <= 0 || fileH <= 0) {
        fileW = labelW;
        fileH = labelW / imgAspect;
      }

      let pw = artTargetBox.w;
      let ph = artTargetBox.w / imgAspect;
      if (ph > artTargetBox.h) {
        ph = artTargetBox.h;
        pw = artTargetBox.h * imgAspect;
      }
      const px = artTargetBox.x + (artTargetBox.w - pw) / 2;
      const py = artTargetBox.y + (artTargetBox.h - ph) / 2;

      ctx.drawImage(approvalLabelImage, px, py, pw, ph);

      // Calculate cut contour position (inset if cut dimensions are smaller than file)
      let cutX = px, cutY = py, cutW = pw, cutH = ph;
      if (fileW > (labelW + 0.1) || fileH > (labelH + 0.1)) {
        const bleedXRatio = Math.max(0, (fileW - labelW) / (2.0 * fileW));
        const bleedYRatio = Math.max(0, (fileH - labelH) / (2.0 * fileH));
        cutX = px + pw * bleedXRatio;
        cutY = py + ph * bleedYRatio;
        cutW = pw * (1.0 - 2.0 * bleedXRatio);
        cutH = ph * (1.0 - 2.0 * bleedYRatio);
      }

      // Centered dimension text strictly above the artwork (does not overlap artwork)
      const cx = cutX + cutW / 2;
      const ty = Math.min(py - 12 * s, Math.max(84 * s, cutY - 14 * s));
      drawCenteredText(apprDimsStr, cx, ty, 280 * s, 19.0, 13.0, true);

      // Cut contour (optional — auto-shaped or standard rect/circle)
      const shapedPts = showCutContour
        ? getActiveApprovalContourPoints(approvalLabelImage, labelW, labelH, fileW, fileH, contourMode, isApprCircle)
        : null;
      _lastRenderedContourPoints = shapedPts;

      if (showCutContour) {
        if (shapedPts) {
          drawNormalizedContour(ctx, shapedPts, px, py, pw, ph, 0, cMagenta, 1.2 * s, [5 * s, 3 * s]);
        } else if (isApprCircle) {
          // Thin dashed bounding box
          ctx.strokeStyle = '#888888';
          ctx.lineWidth = 0.6 * s;
          ctx.setLineDash([3 * s, 2 * s]);
          ctx.strokeRect(cutX, cutY, cutW, cutH);

          // Circular cut contour
          ctx.strokeStyle = cMagenta;
          ctx.lineWidth = 1.2 * s;
          ctx.setLineDash([5 * s, 3 * s]);
          ctx.beginPath();
          ctx.ellipse(cutX + cutW / 2, cutY + cutH / 2, cutW / 2, cutH / 2, 0, 0, Math.PI * 2);
          ctx.stroke();
          ctx.setLineDash([]);
        } else {
          ctx.strokeStyle = cMagenta;
          ctx.lineWidth = 1.2 * s;
          ctx.setLineDash([5 * s, 3 * s]);
          ctx.strokeRect(cutX, cutY, cutW, cutH);
          ctx.setLineDash([]);
        }
      }
    } else {
    // Placeholder
    const phBox = {
      x: (artTargetBox.x + artTargetBox.w / 2) - 140 * s,
      y: 140 * s,
      w: 280 * s,
      h: 180 * s
    };
    if (isApprCircle) {
      ctx.fillStyle = '#fafafa';
      ctx.beginPath();
      ctx.ellipse(phBox.x + phBox.w / 2, phBox.y + phBox.h / 2, phBox.h / 2, phBox.h / 2, 0, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = '#888888';
      ctx.lineWidth = 0.6 * s;
      ctx.setLineDash([3 * s, 2 * s]);
      ctx.strokeRect(phBox.x + phBox.w / 2 - phBox.h / 2, phBox.y, phBox.h, phBox.h);

      ctx.strokeStyle = cMagenta;
      ctx.lineWidth = 1.5 * s;
      ctx.setLineDash([5 * s, 3 * s]);
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      ctx.fillStyle = '#fafafa';
      ctx.fillRect(phBox.x, phBox.y, phBox.w, phBox.h);
      ctx.strokeStyle = cMagenta;
      ctx.lineWidth = 1.5 * s;
      ctx.setLineDash([5 * s, 3 * s]);
      ctx.strokeRect(phBox.x, phBox.y, phBox.w, phBox.h);
      ctx.setLineDash([]);
    }

    ctx.fillStyle = '#888899';
    ctx.textAlign = 'center';
    ctx.font = `bold ${14.0 * s}px sans-serif`;
    ctx.fillText('МАКЕТ ЕТИКЕТКИ', phBox.x + phBox.w / 2, phBox.y + phBox.h / 2);

    ctx.fillStyle = cDark;
    drawCenteredText(apprDimsStr, phBox.x + phBox.w / 2, phBox.y - 10 * s, 240 * s, 18.0, 12.0, true);
    ctx.textAlign = 'start';
  }

  // 6. BOTTOM UNWINDING SCHEME (Clean roll + web + undistorted labels)
  // Roll Cylinder on left
  const rxC = 130 * s;
  const ryC = 445 * s;
  const rMaj = 54 * s;
  const rMin = 16 * s;
  const cylBottom = 560 * s;

  // Cylinder Top Ellipse
  ctx.fillStyle = '#ffffff';
  ctx.strokeStyle = cDark;
  ctx.lineWidth = 1.2 * s;
  ctx.beginPath();
  ctx.ellipse(rxC, ryC, rMaj, rMin, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Core Hole
  const coreW = 20 * s;
  const coreH = 6 * s;
  ctx.fillStyle = '#dadada';
  ctx.beginPath();
  ctx.ellipse(rxC, ryC, coreW, coreH, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Core Callout lines
  ctx.strokeStyle = cRedBorder;
  ctx.lineWidth = 0.8 * s;
  ctx.beginPath();
  ctx.moveTo(rxC - coreW, ryC - 16 * s);
  ctx.lineTo(rxC - coreW, ryC + 6 * s);
  ctx.moveTo(rxC + coreW, ryC - 16 * s);
  ctx.lineTo(rxC + coreW, ryC + 6 * s);
  ctx.moveTo(rxC - coreW - 4 * s, ryC - 16 * s);
  ctx.lineTo(rxC + coreW + 4 * s, ryC - 16 * s);
  ctx.stroke();

  ctx.fillStyle = cDark;
  ctx.font = `bold ${8.0 * s}px sans-serif`;
  ctx.fillText(coreStr, rxC - 10 * s, ryC - 22 * s);

  // Cylinder Side Lines
  ctx.strokeStyle = cDark;
  ctx.lineWidth = 1.2 * s;
  ctx.beginPath();
  ctx.moveTo(rxC - rMaj, ryC);
  ctx.lineTo(rxC - rMaj, cylBottom);
  ctx.stroke();

  // Cylinder Bottom Curve
  ctx.beginPath();
  ctx.ellipse(rxC, cylBottom, rMaj, rMin, 0, 0, Math.PI);
  ctx.stroke();

  // Paper Web extending right
  // Match roll cylinder height: web should neatly match the roll bounds
  const webX0 = rxC;
  const webX1 = 506 * s;
  const webY0 = ryC + 20 * s;
  const webY1 = cylBottom;
  const webH = webY1 - webY0;

  ctx.fillStyle = '#ffffff';
  ctx.fillRect(webX0, webY0, webX1 - webX0, webY1 - webY0);
  ctx.strokeRect(webX0, webY0, webX1 - webX0, webY1 - webY0);

  // Clean Red Arrow along web top (unwinding direction)
  const arrY = webY0 - 9 * s;
  ctx.strokeStyle = cRedBorder;
  ctx.fillStyle = cRedBorder;
  ctx.lineWidth = 1.5 * s;
  ctx.beginPath();
  ctx.moveTo(webX0 + 40 * s, arrY);
  ctx.lineTo(webX1, arrY);
  ctx.stroke();

  // Arrow head
  ctx.beginPath();
  ctx.moveTo(webX1, arrY);
  ctx.lineTo(webX1 - 8 * s, arrY - 4 * s);
  ctx.lineTo(webX1 - 8 * s, arrY + 4 * s);
  ctx.closePath();
  ctx.fill();

  // Repeated Labels along horizontal unwinding web (undistorted aspect ratio, rotation-aware)
  // Matches roll imposition convention: (layoutRot + 270) % 360 in PDF => (90 - layoutRot) % 360 CW on Canvas
  const rotDeg = ((90 - layoutRot) % 360 + 360) % 360;
  const rotRad = (rotDeg * Math.PI) / 180;
  const isRot = rotDeg === 90 || rotDeg === 270;

  const hasLoadedImg = approvalLabelImage && approvalLabelImage.complete && approvalLabelImage.naturalWidth > 0;
  const artAspect = hasLoadedImg
    ? (approvalLabelImage.naturalWidth / approvalLabelImage.naturalHeight)
    : (labelH > 0 ? labelW / labelH : 1.0);
  const visAspect = (isRot && artAspect > 0) ? (1.0 / artAspect) : artAspect;

  const padY = 1.5 * s; // ~2mm minimal bleed margin
  const maxLblH = webH - 2 * padY;
  const gapBetween = 6 * s;
  const availWebW = (webX1 - webX0) - 16 * s;

  let visH = maxLblH;
  let visW = visH * visAspect;
  const maxTwoW = (availWebW - gapBetween) / 2.0;
  if (visW > maxTwoW) {
    visW = maxTwoW;
    visH = visAspect > 0 ? (visW / visAspect) : maxLblH;
  }

  let repeats = Math.floor((availWebW + gapBetween) / (visW + gapBetween));
  repeats = Math.max(2, Math.min(6, repeats));

  const ly0 = webY0 + (webH - visH) / 2.0;
  const startLx = webX0 + 8 * s;

  // Determine file-to-cut bleed ratios for repeated labels on web
  let fileW_web = currentFile?.total_width_mm || 0;
  let fileH_web = currentFile?.total_height_mm || 0;
  if ((fileW_web <= 0 || fileH_web <= 0) && hasLoadedImg) {
    fileW_web = labelW;
    fileH_web = labelW / artAspect;
  }
  const hasBleedsWeb = (fileW_web > (labelW + 0.1) || fileH_web > (labelH + 0.1));
  const rawBleedXRatio = hasBleedsWeb ? Math.max(0, (fileW_web - labelW) / (2.0 * fileW_web)) : 0;
  const rawBleedYRatio = hasBleedsWeb ? Math.max(0, (fileH_web - labelH) / (2.0 * fileH_web)) : 0;

  for (let i = 0; i < repeats; i++) {
    const lx0 = startLx + i * (visW + gapBetween);

    if (hasLoadedImg) {
      ctx.save();
      ctx.translate(lx0 + visW / 2, ly0 + visH / 2);
      ctx.rotate(rotRad);

      const targetW = isRot ? visH : visW;
      const targetH = isRot ? visW : visH;

      ctx.drawImage(approvalLabelImage, -targetW / 2, -targetH / 2, targetW, targetH);
      ctx.restore();
    } else {
      ctx.fillStyle = '#fcfcff';
      ctx.fillRect(lx0, ly0, visW, visH);
      ctx.fillStyle = '#888888';
      ctx.font = `bold ${8.0 * s}px sans-serif`;
      ctx.fillText(`ЕТИКЕТКА ${i + 1}`, lx0 + 8 * s, ly0 + visH / 2);
    }

    // Cut contour inset calculation on web
    let cLx = lx0, cLy = ly0, cLw = visW, cLh = visH;
    if (hasBleedsWeb) {
      const bX = isRot ? rawBleedYRatio : rawBleedXRatio;
      const bY = isRot ? rawBleedXRatio : rawBleedYRatio;
      cLx = lx0 + visW * bX;
      cLy = ly0 + visH * bY;
      cLw = visW * (1.0 - 2.0 * bX);
      cLh = visH * (1.0 - 2.0 * bY);
    }

    if (showCutContour) {
      if (_lastRenderedContourPoints) {
        drawNormalizedContour(ctx, _lastRenderedContourPoints, lx0, ly0, visW, visH, rotDeg, cMagenta, 0.8 * s, [3 * s, 2 * s]);
      } else if (isApprCircle) {
        // Thin dashed bounding box
        ctx.strokeStyle = '#888888';
        ctx.lineWidth = 0.6 * s;
        ctx.setLineDash([2.5 * s, 2 * s]);
        ctx.strokeRect(cLx, cLy, cLw, cLh);

        // Circular cut contour
        ctx.strokeStyle = cMagenta;
        ctx.lineWidth = 0.8 * s;
        ctx.setLineDash([3 * s, 2 * s]);
        ctx.beginPath();
        ctx.ellipse(cLx + cLw / 2, cLy + cLh / 2, cLw / 2, cLh / 2, 0, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
      } else {
        ctx.strokeStyle = cMagenta;
        ctx.lineWidth = 0.8 * s;
        ctx.setLineDash([3 * s, 2 * s]);
        ctx.strokeRect(cLx, cLy, cLw, cLh);
        ctx.setLineDash([]);
      }
    }
  }

  // Dimension lines and red ticks across web edges (callout showing roll edge margin)
  const dimCalloutX = webX1 + 14 * s;
  ctx.strokeStyle = cRedBorder;
  ctx.lineWidth = 0.8 * s;
  ctx.beginPath();
  // Horizontal guides
  ctx.moveTo(webX1, webY0);
  ctx.lineTo(dimCalloutX + 16 * s, webY0);
  ctx.moveTo(webX1, webY1);
  ctx.lineTo(dimCalloutX + 16 * s, webY1);
  // Vertical dimension line
  ctx.moveTo(dimCalloutX, webY0 - 4 * s);
  ctx.lineTo(dimCalloutX, webY1 + 4 * s);
  // Arrows
  ctx.moveTo(dimCalloutX - 3 * s, webY0 + 6 * s);
  ctx.lineTo(dimCalloutX, webY0);
  ctx.lineTo(dimCalloutX + 3 * s, webY0 + 6 * s);
  ctx.moveTo(dimCalloutX - 3 * s, webY1 - 6 * s);
  ctx.lineTo(dimCalloutX, webY1);
  ctx.lineTo(dimCalloutX + 3 * s, webY1 - 6 * s);
  ctx.stroke();
}

// =============================================================================
// Export Approval Sheet as PDF
// =============================================================================
async function exportApprovalPdf() {
  const btn = document.getElementById('btnExportApprovalPdf');
  const origHtml = btn.innerHTML;
  btn.innerHTML = `<span class="inline-block w-2.5 h-2.5 border-2 border-white border-t-transparent rounded-full animate-spin mr-1"></span> Генерація...`;
  btn.disabled = true;

  const approvalData = {
    filename: getVal('approvalFileName', 'макет_етикетки'),
    date: getVal('approvalDate', ''),
    label_width: parseFloat(getVal('approvalLabelW', '72')),
    label_height: parseFloat(getVal('approvalLabelH', '36')),
    total_width_mm: currentFile?.total_width_mm || 0,
    total_height_mm: currentFile?.total_height_mm || 0,
    bleed: (currentFile?.total_width_mm && currentFile.total_width_mm > parseFloat(getVal('approvalLabelW', '72'))) ? ((currentFile.total_width_mm - parseFloat(getVal('approvalLabelW', '72'))) / 2) : 0,
    shape: currentLayout?.params?.shape || 'rect',
    circulation: getVal('approvalCirculation', '10000'),
    roll_width: getVal('approvalRollWidth', '330'),
    exit_width: getVal('approvalExitWidth', ''),
    knife: getVal('approvalKnife', ''),
    material: getVal('approvalMaterial', 'білий глянцевий поліпропілен'),
    glue: getRadio('approvalGlue', 'acrylic'),
    application_type: getRadio('approvalApplicator', 'auto'),
    labels_per_roll: getVal('approvalLabelsPerRoll', ''),
    gap: getVal('approvalGap', '4 мм (стандарт)'),
    lanes: getVal('approvalLanes', '1 шт'),
    core: getVal('approvalCore', '76'),
    pantone: getVal('approvalPantone', 'відсутні'),
    no_branding: document.getElementById('approvalNoBranding')?.checked || false,
    show_cut_contour: document.getElementById('approvalShowCutContour') ? document.getElementById('approvalShowCutContour').checked : true,
    cut_contour_points: (document.getElementById('approvalShowCutContour')?.checked !== false && getVal('approvalContourMode', 'auto') === 'auto') ? _lastRenderedContourPoints : null,
    manager: getVal('approvalManager', ''),
    designer: getVal('approvalDesigner', ''),
    approved_by: getVal('approvalApprovedBy', ''),
    approval_date: getVal('approvalApprovalDate', ''),
    winding_scheme: currentLayout?.params?.winding_scheme ? parseInt(currentLayout.params.winding_scheme, 10) : 1,
    roll_rotation: (() => {
      const rotEl = document.getElementById('approvalRollRotation');
      const raw = rotEl ? rotEl.value : (currentLayout?.active?.rotation ?? currentLayout?.params?.chosen_rotation ?? 0);
      return ((parseInt(raw, 10) || 0) % 360 + 360) % 360;
    })()
  };

  try {
    let fetchOptions;
    if (currentFile && currentFile.type === 'upload' && currentUploadedFile) {
      const formData = new FormData();
      formData.append('file', currentUploadedFile);
      formData.append('filename', currentFile.filename || currentUploadedFile.name);
      formData.append('original_filename', approvalData.filename);
      formData.append('type', 'upload');
      formData.append('approval_data', JSON.stringify(approvalData));
      fetchOptions = { method: 'POST', body: formData };
    } else {
      fetchOptions = {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          filename: currentFile ? currentFile.filename : null,
          original_filename: approvalData.filename,
          type: currentFile ? currentFile.type : 'sample',
          approval_data: approvalData
        })
      };
    }

    const res = await fetch('/api/export_approval_sheet', { ...fetchOptions });
    if (!res.ok) {
      const errJson = await res.json().catch(() => ({}));
      throw new Error(errJson.error || `Помилка сервера: ${res.status}`);
    }

    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `бланк_погодження_${approvalData.filename}.pdf`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  } catch (err) {
    console.error('Approval sheet export error:', err);
    alert(`Помилка формування бланку погодження: ${err.message}`);
  } finally {
    btn.innerHTML = origHtml;
    btn.disabled = false;
  }
}

// =============================================================================
// Export Approval Sheet as High-Res PNG
// =============================================================================
function exportApprovalPng() {
  const canvas = document.getElementById('approvalCanvas');
  if (!canvas) return;

  const fileName = getVal('approvalFileName', 'макет_етикетки');
  canvas.toBlob((blob) => {
    if (!blob) return;
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `бланк_погодження_${fileName}.png`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, 'image/png');
}

// Expose to window for inline onclick or external callers
window.openApprovalModal = openApprovalModal;
window.closeApprovalModal = closeApprovalModal;
window.exportApprovalPdf = exportApprovalPdf;
window.exportApprovalPng = exportApprovalPng;

// Initialize on DOM ready
document.addEventListener('DOMContentLoaded', () => {
  initApprovalSheet();
});
