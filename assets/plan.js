const src = n => 'data:image/jpeg;base64,' + I[n];
const cropSrc = n => (typeof CROP_IMGS !== 'undefined' && CROP_IMGS[n]) ? ('data:image/jpeg;base64,' + CROP_IMGS[n]) : src(n);
const vStripSrc = n => (typeof V_STRIPS !== 'undefined' && V_STRIPS[n]) ? ('data:image/jpeg;base64,' + V_STRIPS[n]) : '';
const filt = t => `brightness(${1 + t.bright / 100}) contrast(${1 + t.contrast / 100}) saturate(${1 + t.sat / 100})`;
const escAttr = s => String(s || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const hasOwn = (obj, k) => !!obj && Object.prototype.hasOwnProperty.call(obj, k);
const KEY = STORE_KEY;
let M = {};
try { M = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch (e) { M = {}; }
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(M)); } catch (e) {} refreshMarks(); };
const isHebrew = (document.documentElement.lang === 'he') || (typeof LANG !== 'undefined' && LANG === 'he') || document.dir === 'rtl';

function cleanupMark(n) {
  n = String(n);
  const m = M[n];
  if (!m) return;
  if (!m.kind && !m.note && !hasOwn(m, 'qr_title') && !m.crop && !m.crop_note) {
    delete M[n];
  }
}

function gpStarSym(gsb) {
  return (Array.isArray(gsb) && gsb.length >= 2) ? '★★' : '★';
}

function gpStarTooltip(gsb) {
  const who = Array.isArray(gsb) && gsb.length ? ` (${gsb.join(', ')})` : '';
  return isHebrew ? `מועדף ב-Google Photos${who}` : `Google Photos Starred${who}`;
}

function getBurstAnchor(n) {
  n = String(n);
  const p = D[n];
  if (!p || !Array.isArray(p.bm) || p.bm.length < 2) return null;
  // Prefer the kept photo in the burst as the anchor for 1-click replacement
  const keptMember = p.bm.find(id => D[String(id)] && D[String(id)].k);
  return keptMember !== undefined ? String(keptMember) : n;
}

function getBurstPicked(anchorN) {
  anchorN = String(anchorN);
  const p = D[anchorN];
  const m = M[anchorN];
  if (p && m && m.kind === 'replace' && m.with && Array.isArray(p.bm) && p.bm.some(x => String(x) === String(m.with))) {
    return String(m.with);
  }
  return anchorN;
}

function burstChipLabel(n) {
  const p = D[String(n)];
  if (!p || !Array.isArray(p.bm) || p.bm.length < 2) return '';
  const anchor = getBurstAnchor(n);
  const picked = getBurstPicked(anchor);
  if (p.k && picked !== String(n)) {
    return `⧉ → #${picked}`;
  }
  return `⧉ +${p.bm.length - 1}`;
}

function pickBurstAlt(anchorN, altN) {
  anchorN = String(anchorN);
  altN = String(altN);
  const p = D[anchorN];
  if (!p) return;
  if (!p.k) {
    // Burst has no kept photo yet: toggle "add" on the selected shot
    toggle(altN, 'add');
    return;
  }
  if (altN === anchorN) {
    if (M[anchorN] && M[anchorN].kind === 'replace') {
      M[anchorN].kind = '';
      M[anchorN].with = '';
      delete M[anchorN].burst_id;
      cleanupMark(anchorN);
    }
  } else {
    M[anchorN] = {
      ...(M[anchorN] || {}),
      kind: 'replace',
      with: altN,
      burst_id: p.bid || '',
      note: (M[anchorN] && M[anchorN].note) || '',
    };
  }
  save();
}

function liveTierIcon(tier) {
  if (tier === 'top') return '🔥';
  if (tier === 'lively') return '✨';
  if (tier === 'calm') return '🌿';
  return '🔇';
}


function getCropDecision(n) {
  n = String(n);
  return (M[n] && M[n].crop) || '';
}

function cropChipLabel(dec) {
  if (dec === 'approve') return isHebrew ? '✓ חיתוך אושר' : '✓ Crop approved';
  if (dec === 'decline') return isHebrew ? '✕ נשמר מקורי' : '✕ Keep original';
  return isHebrew ? '✂ הצעת חיתוך' : '✂ Suggested crop';
}

function setCropDecision(n, decision) {
  n = String(n);
  if (!decision) {
    if (M[n]) {
      delete M[n].crop;
      cleanupMark(n);
    }
  } else {
    M[n] = { ...(M[n] || {}), kind: (M[n] && M[n].kind) || '', crop: decision };
  }
  save();
}

function setCropNote(n, rawNote) {
  n = String(n);
  const trimmed = String(rawNote || '').trim();
  if (!trimmed) {
    if (M[n]) {
      delete M[n].crop_note;
      cleanupMark(n);
    }
  } else {
    M[n] = { ...(M[n] || {}), kind: (M[n] && M[n].kind) || '', crop_note: trimmed };
  }
  save();
}

function findVideo(n) {
  return (typeof V !== 'undefined' && Array.isArray(V)) ? V.find(x => String(x.n) === String(n)) : null;
}

function getVideoTitle(n) {
  n = String(n);
  if (M[n] && hasOwn(M[n], 'qr_title')) return M[n].qr_title || '';
  const v = findVideo(n);
  return (v && v.qr_title) || '';
}

function setVideoTitle(n, rawVal) {
  n = String(n);
  const v = findVideo(n);
  const initial = ((v && v.qr_title) || '').trim();
  const trimmed = String(rawVal || '').trim();
  if (trimmed === initial) {
    if (M[n]) {
      delete M[n].qr_title;
      if (!M[n].kind && !M[n].note) delete M[n];
    }
  } else {
    if (!M[n]) M[n] = { kind: '', note: '', is_video: true };
    M[n].qr_title = trimmed;
    M[n].is_video = true;
  }
  save();
}

function setStandaloneQrTitle(qrIdx, rawVal, pageNo, origNote, initTitle) {
  const key = 'qr_' + qrIdx;
  const initial = String(initTitle || '').trim();
  const trimmed = String(rawVal || '').trim();
  if (trimmed === initial) {
    delete M[key];
  } else {
    M[key] = {
      kind: '',
      qr_title: trimmed,
      qr_page: pageNo || '',
      qr_note: origNote || '',
      is_qr: true,
    };
  }
  save();
}

function syncQrLabels() {
  document.querySelectorAll('.qr-wrap').forEach(wrap => {
    const vn = wrap.dataset.videoN;
    const qidx = wrap.dataset.qrIdx;
    const initTitle = wrap.dataset.initTitle || '';
    let title = initTitle;
    if (vn && M[vn] && hasOwn(M[vn], 'qr_title')) {
      title = M[vn].qr_title || '';
    } else if (qidx !== undefined && qidx !== '' && M['qr_' + qidx] && hasOwn(M['qr_' + qidx], 'qr_title')) {
      title = M['qr_' + qidx].qr_title || '';
    }
    let lbl = wrap.querySelector('.qr-label');
    if (title) {
      if (!lbl) {
        lbl = document.createElement('span');
        lbl.className = 'qr-label he';
        lbl.setAttribute('dir', 'auto');
        wrap.appendChild(lbl);
      }
      lbl.textContent = title;
      lbl.style.display = '';
    } else if (lbl) {
      lbl.textContent = '';
      lbl.style.display = 'none';
    }
    wrap.dataset.curTitle = title;
  });
}

// Set up album photo tiles
document.querySelectorAll('.ph').forEach(el => {
  const n = el.dataset.n;
  el.style.backgroundImage = `url(${src(n)})`;
  el.style.setProperty('--f', filt(D[n].t));
  el.onclick = e => {
    if (e.target.closest('.burst-chip')) {
      e.stopPropagation();
      openBurstModal(n);
    } else if (e.target.closest('.crop-chip')) {
      e.stopPropagation();
      openCropModal(n);
    } else if (e.target.closest('.mk')) {
      e.stopPropagation();
      if (M[n] && M[n].kind === 'replace') {
        toggle(n, 'replace');
      } else {
        show(n, { focusReplace: true });
      }
    } else if (e.target.closest('.mk-q')) {
      e.stopPropagation();
      toggle(n, 'question');
    } else if (e.target.closest('.mk-z')) {
      e.stopPropagation();
      zoomPhoto(n);
    } else {
      show(n);
    }
  };
});
document.querySelectorAll('.blur, .texbg').forEach(el => { el.style.backgroundImage = `url(${src(el.dataset.bg)})`; });

// Photo Index grid
const grid = document.getElementById('grid');
Object.values(D).sort((a, b) => a.o - b.o).forEach(p => {
  const c = document.createElement('div');
  c.className = 'pc' + (p.k ? '' : ' out');
  c.dataset.n = p.n;
  const st = p.k
    ? `<span class="st k">KEEP · page ${p.pg}${p.h ? ' · FULL PAGE' : ''}</span>`
    : (p.sc ? '<span class="st c">CUT FOR SPACE</span>' : '<span class="st o">OUT</span>');

  const starBtn = !p.k ? `<button type="button" class="pc-btn star" title="${isHebrew ? 'סמן בכוכב (★)' : 'Star photo (★)'}">★</button>` : '';
  const zoomBtn = `<button type="button" class="pc-btn zoom" title="${isHebrew ? 'הגדל תמונה (איכות גבוהה) 🔍' : 'Enlarge photo (high-res) 🔍'}">🔍</button>`;
  const gpBadge = p.gs
    ? `<span class="gp-star-badge" title="${escAttr(gpStarTooltip(p.gsb))}">${gpStarSym(p.gsb)}</span>`
    : '';
  const gpTextBadge = p.gs
    ? ` <span class="st gpstar" title="${escAttr(gpStarTooltip(p.gsb))}">${gpStarSym(p.gsb)} GP</span>`
    : '';
  const burstChip = (Array.isArray(p.bm) && p.bm.length >= 2)
    ? `<button type="button" class="burst-chip" data-n="${p.n}" title="${escAttr(isHebrew ? `רצף של ${p.bm.length} צילומים — לחץ להחלפה בקליק` : `Burst of ${p.bm.length} shots — click to switch in 1 click`)}">${burstChipLabel(p.n)}</button>`
    : '';
  const cropChip = p.scrop
    ? `<button type="button" class="crop-chip" data-n="${p.n}" title="${escAttr(p.scrop.reason || (isHebrew ? 'לחץ להשוואת לפני/אחרי ולאישור חיתוך' : 'Click to compare Before/After and approve crop'))}">${cropChipLabel(getCropDecision(p.n))}</button>`
    : '';

  c.innerHTML = `
    <div class="img" style="background-image:url(${src(p.n)})">
      <i>${p.n}</i>
      ${gpBadge}
      ${cropChip}
      ${burstChip}
      <div class="pc-acts">${starBtn}${zoomBtn}</div>
    </div>
    <div class="body">
      ${st}${gpTextBadge} <span class="st m mkl"></span>
      <div><b>${p.pl}</b></div>
      <div>${p.s}</div>
      ${p.k ? '' : `<div class="muted">Why: ${p.r}</div>`}
      <div class="muted">${p.d}${p.ac ? ' · ' + escAttr(p.ac) : ''}</div>
    </div>`;

  c.querySelector('.img').style.setProperty('--f', filt(p.t));
  c.querySelector('.img').onclick = e => {
    if (e.target.closest('.burst-chip')) {
      e.stopPropagation();
      openBurstModal(p.n);
    } else if (e.target.closest('.crop-chip')) {
      e.stopPropagation();
      openCropModal(p.n);
    } else if (e.target.closest('.pc-btn.star')) {
      e.stopPropagation();
      toggle(p.n, 'star');
    } else if (e.target.closest('.pc-btn.zoom')) {
      e.stopPropagation();
      zoomPhoto(p.n);
    } else {
      show(p.n);
    }
  };
  grid.appendChild(c);
});

function toggle(n, kind) {
  n = String(n);
  if (M[n] && M[n].kind === kind) {
    M[n].kind = '';
    M[n].with = '';
    delete M[n].burst_id;
    cleanupMark(n);
  } else {
    M[n] = { ...(M[n] || {}), kind, note: (M[n] && M[n].note) || '', with: (M[n] && M[n].with) || '' };
  }
  save();
}

function refreshMarks() {
  document.querySelectorAll('.ph').forEach(el => {
    const n = el.dataset.n;
    const p = D[n];
    const m = M[n];
    const isRep = !!(m && m.kind === 'replace');
    const isSwap = !!(m && m.kind === 'swap');
    const isQ = !!(m && m.kind === 'question');
    const cdec = getCropDecision(n);
    el.classList.toggle('marked', isRep || isSwap);
    el.classList.toggle('marked-q', isQ);
    const qb = el.querySelector('.q-badge');
    if (qb) qb.style.display = isQ ? 'flex' : 'none';
    el.dataset.with = m && m.with ? (m.kind === 'swap' ? ` ↔ #${m.with}` : ` ← #${m.with}`) : '';

    // Live-preview 1-click burst alternative right on the album spread tile
    const hasBurst = !!(p && Array.isArray(p.bm) && p.bm.length >= 2);
    const burstPicked = hasBurst ? getBurstPicked(n) : String(n);
    const burstSwitched = hasBurst && burstPicked !== String(n) && !!D[burstPicked];
    if (burstSwitched) {
      el.classList.remove('crop-approved');
      el.style.backgroundImage = `url(${src(burstPicked)})`;
      el.style.setProperty('--f', filt(D[burstPicked].t));
    } else if (p && p.scrop) {
      const approved = cdec === 'approve';
      el.classList.toggle('crop-approved', approved);
      el.style.backgroundImage = `url(${approved ? cropSrc(n) : src(n)})`;
      el.style.setProperty('--f', filt(p.t));
    } else if (p) {
      el.style.backgroundImage = `url(${src(n)})`;
      el.style.setProperty('--f', filt(p.t));
    }

    if (p && p.scrop) {
      const approved = cdec === 'approve';
      const chip = el.querySelector('.crop-chip');
      if (chip) {
        chip.classList.toggle('approved', approved);
        chip.classList.toggle('declined', cdec === 'decline');
        chip.textContent = cropChipLabel(cdec);
      }
    }
    if (hasBurst) {
      const bchip = el.querySelector('.burst-chip');
      if (bchip) {
        bchip.classList.toggle('switched', burstSwitched);
        bchip.textContent = burstChipLabel(n);
      }
    }
  });

  grid.querySelectorAll('.pc').forEach(c => {
    const n = c.dataset.n;
    const p = D[n];
    const m = M[n];
    const isRep = !!(m && m.kind === 'replace');
    const isSwap = !!(m && m.kind === 'swap');
    const isAdd = !!(m && m.kind === 'add');
    const isStar = !!(m && m.kind === 'star');
    const isQ = !!(m && m.kind === 'question');
    const cdec = getCropDecision(n);

    c.classList.toggle('marked', isRep || isSwap || isAdd);
    c.classList.toggle('starred', isStar);
    c.classList.toggle('marked-q', isQ);

    if (p && p.scrop) {
      const approved = cdec === 'approve';
      const imgEl = c.querySelector('.img');
      if (imgEl) imgEl.style.backgroundImage = `url(${approved ? cropSrc(n) : src(n)})`;
      const chip = c.querySelector('.crop-chip');
      if (chip) {
        chip.classList.toggle('approved', approved);
        chip.classList.toggle('declined', cdec === 'decline');
        chip.textContent = cropChipLabel(cdec);
      }
    }
    if (p && Array.isArray(p.bm) && p.bm.length >= 2) {
      const bchip = c.querySelector('.burst-chip');
      if (bchip) {
        const anchor = getBurstAnchor(n);
        const picked = getBurstPicked(anchor);
        bchip.classList.toggle('switched', !!(p.k && picked !== String(n)));
        bchip.textContent = burstChipLabel(n);
      }
    }

    const mkl = c.querySelector('.mkl');
    if (mkl) {
      const badges = [];
      if (isRep) badges.push(`<span class="st m">REPLACE${m.with ? ' WITH #' + m.with : ''}</span>`);
      else if (isSwap) badges.push(`<span class="st m">SWAP WITH #${m.with}</span>`);
      else if (isAdd) badges.push('<span class="st m">MARKED: ADD BACK</span>');
      else if (isStar) badges.push('<span class="st star">★ STARRED</span>');
      else if (isQ) badges.push('<span class="st qmark">? QUESTION</span>');
      if (cdec === 'approve') badges.push(`<span class="st crop-ok">${isHebrew ? '✂ חיתוך אושר' : '✂ CROP APPROVED'}</span>`);
      else if (cdec === 'decline') badges.push(`<span class="st crop-no">${isHebrew ? '✂ ללא חיתוך' : '✂ KEEP ORIGINAL'}</span>`);
      mkl.innerHTML = badges.length ? '· ' + badges.join(' · ') : '';
    }
  });

  const vgrid = document.getElementById('vgrid');
  if (vgrid) {
    vgrid.querySelectorAll('.vc').forEach(c => {
      const n = c.dataset.n;
      const m = M[n];
      const v = findVideo(n);
      const isStar = !!(m && m.kind === 'star');
      const isQ = !!(m && m.kind === 'question');
      const hasCustomTitle = !!(m && hasOwn(m, 'qr_title'));
      const curTitle = getVideoTitle(n);

      c.classList.toggle('starred', isStar);
      c.classList.toggle('marked-q', isQ);
      c.classList.toggle('has-title', !!curTitle);
      c.classList.toggle('title-edited', hasCustomTitle);

      const inp = c.querySelector('.vc-qr-title');
      if (inp && document.activeElement !== inp && inp.value !== curTitle) {
        inp.value = curTitle;
      }

      const sugChip = c.querySelector('.vc-sug-chip');
      if (sugChip && v && v.sug_title) {
        sugChip.style.display = (curTitle.trim() === v.sug_title.trim()) ? 'none' : 'inline-flex';
      }

      const stTitle = c.querySelector('.vc-status-title');
      if (stTitle && v && v.in_album) {
        stTitle.textContent = curTitle ? ` (${curTitle})` : '';
      }

      const mkl = c.querySelector('.v-mkl');
      if (mkl) {
        const badges = [];
        if (isStar) badges.push(`<span class="st star">★ ${isHebrew ? 'מועדף' : 'STARRED'}</span>`);
        else if (isQ) badges.push(`<span class="st qmark">? ${isHebrew ? 'שאלה' : 'QUESTION'}${m.note ? ': ' + escAttr(m.note) : ''}</span>`);
        if (hasCustomTitle) badges.push(`<span class="st vtitle">🏷️ ${isHebrew ? 'כותרת עודכנה' : 'TITLE SET'}</span>`);
        mkl.innerHTML = badges.length ? '· ' + badges.join(' · ') : '';
      }
    });
  }

  syncQrLabels();

  const r = Object.values(M).filter(m => m.kind === 'replace').length;
  const a = Object.values(M).filter(m => m.kind === 'add').length;
  const w = Object.values(M).filter(m => m.kind === 'swap').length;
  const q = Object.values(M).filter(m => m.kind === 'question').length;
  const s = Object.values(M).filter(m => m.kind === 'star').length;
  const t = Object.values(M).filter(m => hasOwn(m, 'qr_title')).length;
  const ca = Object.values(M).filter(m => m.crop === 'approve').length;
  const cd = Object.values(M).filter(m => m.crop === 'decline').length;

  const parts = [];
  if (r) parts.push(`Replace: ${r}`);
  if (w) parts.push(`Swap: ${w}`);
  if (a) parts.push(`Add back: ${a}`);
  if (q) parts.push(`Questions (?): ${q}`);
  if (s) parts.push(`Starred (★): ${s}`);
  if (ca) parts.push(`Crops approved: ${ca}`);
  if (cd) parts.push(`Crops declined: ${cd}`);
  if (t) parts.push(`QR titles: ${t}`);

  document.getElementById('markcount').textContent = parts.length ? parts.join(' · ') : 'No marks yet';
  const jumpCropBtn = document.getElementById('jump-crop');
  if (jumpCropBtn) {
    const allScrops = Object.values(D).filter(p => p.scrop);
    const pending = allScrops.filter(p => !getCropDecision(p.n)).length;
    jumpCropBtn.textContent = pending
      ? (isHebrew ? `✂ ${pending} הצעות חיתוך ממתינות` : `✂ ${pending} pending crop${pending === 1 ? '' : 's'}`)
      : (isHebrew ? `✂ כל ${allScrops.length} הצעות החיתוך נבדקו ✓` : `✂ All ${allScrops.length} crops reviewed ✓`);
  }
  apply();
  if (typeof applyVideoFilters === 'function') applyVideoFilters();
  if (currentZoomN) updateZoomActions(currentZoomN);
  if (typeof updateCropModalState === 'function' && currentCropN) updateCropModalState(currentCropN);
  if (typeof renderBurstModal === 'function' && currentBurstAnchor) renderBurstModal(currentBurstAnchor);
  if (typeof updateVideoModalMarks === 'function' && currentVidN) updateVideoModalMarks(currentVidN);
}

function marksText() {
  const photoEntries = [];
  const cropEntries = [];
  const videoEntries = [];
  const qrEntries = [];

  Object.entries(M).forEach(([n, m]) => {
    if (!m) return;
    if (m.is_qr) {
      qrEntries.push([n, m]);
      return;
    }
    if (m.crop || m.crop_note) {
      cropEntries.push([n, m]);
    }
    const isVid = m.is_video || (typeof V !== 'undefined' && V.some(v => String(v.n) === String(n)));
    if (isVid) {
      if (m.kind || m.note || hasOwn(m, 'qr_title')) videoEntries.push([n, m]);
    } else if (m.kind || m.note) {
      photoEntries.push([n, m]);
    }
  });

  const lines = [];

  if (photoEntries.length) {
    photoEntries.sort((a, b) => ((D[a[0]] && D[a[0]].o) || 0) - ((D[b[0]] && D[b[0]].o) || 0)).forEach(([n, m]) => {
      const p = D[n] || {};
      if (m.kind === 'replace') {
        const bTag = m.burst_id ? ` [burst ${m.burst_id}]` : '';
        lines.push((m.with ? `Replace #${n} (page ${p.pg || '–'}) with #${m.with}${bTag}` : `Remove #${n} (page ${p.pg || '–'}), no replacement yet`) + (m.note ? ` — ${m.note}` : ''));
      } else if (m.kind === 'swap') {
        lines.push(`Swap #${n} and #${m.with} (page ${p.pg || '–'})${m.note ? ` — ${m.note}` : ''}`);
      } else if (m.kind === 'add') {
        lines.push(`Add back #${n}${m.note ? ` — ${m.note}` : ''}`);
      } else if (m.kind === 'question') {
        lines.push(`Question on #${n} (page ${p.pg || 'out'})${m.note ? `: ${m.note}` : ''}`);
      } else if (m.kind === 'star') {
        lines.push(`Star #${n} (candidate)${m.note ? ` — ${m.note}` : ''}`);
      } else {
        lines.push(`Mark #${n}${m.note ? ` — ${m.note}` : ''}`);
      }
    });
  }

  if (cropEntries.length) {
    if (lines.length) lines.push('');
    lines.push(isHebrew ? '=== הצעות חיתוך (Crops) ===' : '=== Suggested crops ===');
    cropEntries.sort((a, b) => ((D[a[0]] && D[a[0]].o) || 0) - ((D[b[0]] && D[b[0]].o) || 0)).forEach(([n, m]) => {
      const p = D[n] || {};
      const pgTxt = p.pg ? (isHebrew ? `עמוד ${p.pg}` : `page ${p.pg}`) : (isHebrew ? 'מחוץ לאלבום' : 'out');
      const boxStr = p.scrop && p.scrop.box ? ` box [${p.scrop.box.join(', ')}]` : '';
      const noteStr = m.crop_note ? ` — ${m.crop_note}` : '';
      if (m.crop === 'approve') {
        lines.push(isHebrew
          ? `✂ אשר חיתוך לתמונה #${n} (${pgTxt})${boxStr}${noteStr}`
          : `✂ Approve crop on #${n} (${pgTxt})${boxStr}${noteStr}`);
      } else if (m.crop === 'decline') {
        lines.push(isHebrew
          ? `✂ שמור מקורי (ללא חיתוך) לתמונה #${n} (${pgTxt})${noteStr}`
          : `✂ Keep original (decline crop) on #${n} (${pgTxt})${noteStr}`);
      } else if (m.crop_note) {
        lines.push(isHebrew
          ? `✂ הערה להצעת חיתוך לתמונה #${n} (${pgTxt})${boxStr}${noteStr}`
          : `✂ Note on suggested crop for #${n} (${pgTxt})${boxStr}${noteStr}`);
      }
    });
  }

  if (videoEntries.length || qrEntries.length) {
    if (lines.length) lines.push('');
    lines.push(isHebrew ? '=== סימונים וכותרות סרטונים / QR ===' : '=== Video & QR marks / titles ===');
    videoEntries.sort((a, b) => Number(a[0]) - Number(b[0])).forEach(([n, m]) => {
      const v = findVideo(n) || {};
      const albStatus = v.in_album ? (isHebrew ? `באלבום, עמוד ${v.page || '–'}` : `in album, p. ${v.page || '–'}`) : (isHebrew ? 'מחוץ לאלבום' : 'outside album');
      const hasTitle = hasOwn(m, 'qr_title');
      const titleSuffix = hasTitle
        ? (m.qr_title
          ? (isHebrew ? ` | כותרת ליד ה-QR: "${m.qr_title}"` : ` | QR title: "${m.qr_title}"`)
          : (isHebrew ? ' | הסר כותרת QR' : ' | remove QR title'))
        : '';
      if (m.kind === 'star') {
        lines.push((isHebrew
          ? `★ סרטון מועדף #${n} (${albStatus}${v.dur_str ? ', ' + v.dur_str : ''})${v.pl ? ' · ' + v.pl : ''}${m.note ? ` — ${m.note}` : ''}`
          : `★ Starred video #${n} (${albStatus}${v.dur_str ? ', ' + v.dur_str : ''})${v.pl ? ' · ' + v.pl : ''}${m.note ? ` — ${m.note}` : ''}`) + titleSuffix);
      } else if (m.kind === 'question') {
        lines.push((isHebrew
          ? `? שאלה על סרטון #${n} (${albStatus}${v.dur_str ? ', ' + v.dur_str : ''})${m.note ? `: ${m.note}` : ''}`
          : `? Question on video #${n} (${albStatus}${v.dur_str ? ', ' + v.dur_str : ''})${m.note ? `: ${m.note}` : ''}`) + titleSuffix);
      } else if (hasTitle) {
        const titleAction = m.qr_title
          ? (isHebrew ? `כותרת ליד ה-QR: "${m.qr_title}"` : `QR title: "${m.qr_title}"`)
          : (isHebrew ? 'הסר כותרת QR' : 'remove QR title');
        lines.push(isHebrew
          ? `🏷️ כותרת לסרטון #${n} (${albStatus}${v.dur_str ? ', ' + v.dur_str : ''})${v.pl ? ' · ' + v.pl : ''} — ${titleAction}`
          : `🏷️ Video title #${n} (${albStatus}${v.dur_str ? ', ' + v.dur_str : ''})${v.pl ? ' · ' + v.pl : ''} — ${titleAction}`);
      } else if (m.kind) {
        lines.push(`Video #${n} (${m.kind})${m.note ? ` — ${m.note}` : ''}`);
      }
    });
    qrEntries.forEach(([, m]) => {
      if (!hasOwn(m, 'qr_title')) return;
      const action = m.qr_title ? `"${m.qr_title}"` : (isHebrew ? 'הסר כותרת' : 'remove title');
      lines.push(isHebrew
        ? `🏷️ כותרת לקוד QR (עמוד ${m.qr_page || '–'})${m.qr_note ? ' · ' + m.qr_note : ''} — ${action}`
        : `🏷️ QR code title (page ${m.qr_page || '–'})${m.qr_note ? ' · ' + m.qr_note : ''} — ${action}`);
    });
  }

  return lines.length ? (isHebrew ? 'סימונים לאלבום ולסרטונים:\n' : 'Album & video marks:\n') + lines.join('\n') : '';
}

document.getElementById('copy').onclick = async () => {
  const t = marksText(); if (!t) return;
  try { await navigator.clipboard.writeText(t); } catch (e) { const b = document.getElementById('copybox'); b.value = t; b.select(); document.execCommand('copy'); }
  const btn = document.getElementById('copy'); btn.textContent = 'Copied ✓ — paste to Claude'; setTimeout(() => btn.textContent = 'Copy my marks', 2500);
};
document.getElementById('clear').onclick = () => { if (confirm('Clear all marks?')) { M = {}; save(); } };

const lb = document.getElementById('lb');

function placeStem(pl) {
  return String(pl || '').split(/[–—(·,]/)[0].trim().toLowerCase().slice(0, 16);
}

function isSamePlace(p, x) {
  if (!p || !x) return false;
  if (p.sec && x.sec && p.sec === x.sec) return true;
  const sp = placeStem(p.pl);
  const sx = placeStem(x.pl);
  return sp.length >= 4 && sp === sx;
}

function isSameDay(p, x) {
  if (!p || !x) return false;
  if (p.day && x.day) return p.day === x.day;
  return !!(p.d && x.d && p.d === x.d);
}

function timeDeltaLabel(p, x) {
  if (p.cts && x.cts) {
    const mins = Math.round(Math.abs(x.cts - p.cts) / 60000);
    if (mins <= 1) return isHebrew ? 'אותו רגע' : 'same moment';
    if (mins < 60) return isHebrew ? `±${mins} דק׳` : `±${mins}m`;
    if (isSameDay(p, x)) {
      const hrs = Math.max(1, Math.round(mins / 60));
      return isHebrew ? `±${hrs} שע׳` : `±${hrs}h`;
    }
  }
  return x.d || '';
}

function show(n, opts = {}) {
  n = String(n); const p = D[n]; const m = M[n];
  if (!p) return;
  const status = p.k ? `<b style="color:var(--keep)">Kept</b> · page ${p.pg}${p.h ? ' (full page / spread)' : ''}` : (p.sc ? `<b style="color:var(--cut)">Cut for space</b>` : `<b style="color:var(--out)">Left out</b>`);
  const gpLine = p.gs ? ` · <span class="st gpstar">${gpStarSym(p.gsb)} ${escAttr(gpStarTooltip(p.gsb))}</span>` : '';
  const hasBurst = Array.isArray(p.bm) && p.bm.length >= 2;
  const burstAnchor = hasBurst ? getBurstAnchor(n) : null;
  const burstPicked = burstAnchor ? getBurstPicked(burstAnchor) : null;
  const burstSet = hasBurst ? new Set(p.bm.map(String)) : new Set();
  const focusReplace = !!opts.focusReplace;

  let actHtml = '';
  if (p.k) {
    const isRep = m && m.kind === 'replace';
    const isQ = m && m.kind === 'question';
    actHtml = `
      <button class="${isRep ? 'btn-mark' : ''}" id="bm">${isRep ? (m.with ? (isHebrew ? `✓ יוחלף ב-#${m.with} (בטל)` : `✓ Replace with #${m.with} (undo)`) : (isHebrew ? '✓ מסומן להסרה (בטל)' : '✓ Marked to remove (undo)')) : (isHebrew ? '✕ הסר ללא החלפה' : '✕ Remove (no replacement)')}</button>
      <button class="${isQ ? 'btn-mark' : ''}" id="bm-q" style="background:${isQ ? '#d97706' : '#f59e0b'};color:#fff">${isQ ? (isHebrew ? '✓ מסומן עם ?' : '✓ Marked with ?') : (isHebrew ? '? סמן בסימן שאלה' : '? Mark with question mark')}</button>
    `;
  } else {
    const isAdd = m && m.kind === 'add';
    const isStar = m && m.kind === 'star';
    actHtml = `
      <button class="${isAdd ? 'btn-mark' : ''}" id="bm">${isAdd ? '✓ Marked: add back' : 'Add back to album'}</button>
      <button class="${isStar ? 'btn-mark' : ''}" id="bm-star" style="background:${isStar ? '#d97706' : '#f59e0b'};color:#fff">${isStar ? (isHebrew ? '★ מסומן בכוכב' : '★ Starred') : (isHebrew ? '★ סמן בכוכב' : '★ Star photo')}</button>
    `;
  }

  const burstBtnHtml = hasBurst
    ? `<button type="button" id="bburst" style="background:#0f766e;color:#fff">⧉ ${isHebrew ? `חלופות רצף (${p.bm.length})` : `Burst alternatives (${p.bm.length})`}</button>`
    : '';
  const burstPickHtml = hasBurst
    ? `<div class="pick burst-pick"><b>⧉ ${isHebrew ? `אותו רצף צילומים (${p.bm.length} תמונות${p.bxc ? ' · מצלמות שונות' : ''}) — החלפה בקליק:` : `Same burst / other takes (${p.bm.length} shots${p.bxc ? ' · cross-camera' : ''}) — 1-click switch:`}</b>
        <div class="cands" id="burst-cands"></div></div>`
    : '';
  const timeMeta = [p.pl, p.d, p.tm].filter(Boolean).join(' · ');
  const repBanner = (p.k && m && m.kind === 'replace' && m.with)
    ? `<div class="rep-banner">✓ ${isHebrew ? `נבחרה החלפה: תמונה #${p.n} ← #${m.with}` : `Replacement selected: #${p.n} ← #${m.with}`} <button type="button" id="rep-done">${isHebrew ? 'סיום וסגירה' : 'Done'}</button></div>`
    : '';

  document.getElementById('lbin').innerHTML = `
    <div class="cmp"><img src="${src(n)}" alt="before"><img src="${src(n)}" alt="after" style="filter:${filt(p.t)}"></div>
    <div class="meta" dir="${isHebrew ? 'rtl' : 'ltr'}">
      <h3>${isHebrew ? `תמונה #${p.n}` : `Photo #${p.n}`}${p.ac ? ` <small class="muted">(${escAttr(p.ac)})</small>` : ''}</h3>
      <p>${status}${gpLine}</p>
      <p><b>${escAttr(timeMeta)}</b></p>
      <p>${escAttr(p.s)}</p>
      ${p.k ? '' : `<p><b>Why out:</b> ${escAttr(p.r)}</p>`}${p.note ? `<p><b>Note:</b> ${escAttr(p.note)}</p>` : ''}
      ${p.fr ? `<p><b>Frame:</b> ${escAttr(p.fr)}</p>` : ''}
      <p><b>Tuning:</b> ${escAttr(p.tt)}</p>
      ${p.acrop ? `<p><b>Crop:</b> ${isHebrew ? 'חיתוך מאושר' : 'Approved crop'} [${p.acrop.box.join(', ')}]${p.acrop.reason ? ' — ' + escAttr(p.acrop.reason) : ''}</p>` : ''}
      ${p.scrop ? `<p><b>${isHebrew ? 'הצעת חיתוך אופציונלית:' : 'Optional suggested crop:'}</b> ${escAttr(p.scrop.reason || '')} <button type="button" id="bcrop" style="background:${getCropDecision(n) === 'approve' ? '#15803d' : '#4f46e5'};color:#fff;margin-inline-start:6px">${cropChipLabel(getCropDecision(n))} · ${isHebrew ? 'לפני / אחרי' : 'Before / After'}</button></p>` : ''}
      <p class="muted">Reviewer hint: ${escAttr(p.fx || 'none')} · quality ${p.q}/5 · ratio ${p.ar}${p.mp ? ` · ${p.mp} MP` : ''}</p>
      <p class="he muted">${S[p.sec] ? escAttr(S[p.sec].he) : ''}</p>
      <div class="actions">
        ${actHtml}
        ${burstBtnHtml}
        <button id="bzoom" style="background:#2563eb;color:#fff">${isHebrew ? '🔍 הגדל תמונה (איכות מקסימלית)' : '🔍 Enlarge high-res'}</button>
        <button id="bc">${isHebrew ? 'סגור' : 'Close'}</button>
      </div>
      ${repBanner}
      ${burstPickHtml}
      ${p.k ? `<div class="pick rep-pick ${focusReplace ? 'rep-focus' : ''}" id="rep-pick">
        <div class="rep-head">
          <b>${isHebrew ? 'החלף בתמונה חלופית:' : 'Replace with:'}</b>
          <span class="muted">${isHebrew ? 'מוצע אוטומטית מאותו יום ומקום (רצף, כוכבים ★ וקרבה בזמן ראשונים)' : 'suggested from the same day & place (same burst, ★ starred & closest in time first)'}</span>
        </div>
        <div class="rep-tabs" id="rep-tabs"></div>
        <div class="rep-bar">
          <input type="search" id="bw" placeholder="${isHebrew ? 'מספר # או חיפוש...' : 'Photo # or search...'}" value="${m && m.kind === 'replace' && m.with ? m.with : ''}">
          <label class="rep-chk"><input type="checkbox" id="rep-inalb"> ${isHebrew ? 'כולל תמונות שכבר באלבום' : 'Include in-album'}</label>
          ${m && m.kind === 'replace' && m.with ? `<button type="button" id="nowith">${isHebrew ? 'הסר ללא החלפה' : 'No replacement'}</button>` : ''}
        </div>
        <div class="cands" id="cands"></div>
      </div>
      <div class="pick"><b>${isHebrew ? 'החלפת מיקום (Swap)' : 'Swap with'}</b> <span class="muted">${isHebrew ? 'עם תמונה אחרת באותו עמוד / כפולה' : 'another photo on this page / spread (they trade places)'}</span>
        <div class="cands" id="mates"></div></div>` : ''}
      <input type="text" id="bn" placeholder="${isHebrew ? 'הערה אופציונלית (למשל: להבהיר, לחתוך פחות, פרטי שאלה)' : 'Optional note (e.g. crop less, brighter, question details)'}" value="${m ? (m.note || '').replace(/"/g, '&quot;') : ''}">
      <p class="muted">${isHebrew ? 'שמאל: לפני · ימין: אחרי שיפור (תצוגה מקדימה)' : 'Left: before · Right: after tuning (preview)'}</p>
    </div>`;

  document.getElementById('bm').onclick = () => {
    if (p.k) {
      if (M[n] && M[n].kind === 'replace') {
        toggle(n, 'replace');
        show(n);
      } else {
        M[n] = { ...(M[n] || {}), kind: 'replace', with: '', note: (M[n] && M[n].note) || '' };
        save();
        if (focusReplace) lb.classList.remove('show');
        else show(n);
      }
    } else {
      toggle(n, 'add');
      show(n);
    }
  };
  if (document.getElementById('bm-q')) {
    document.getElementById('bm-q').onclick = () => { toggle(n, 'question'); show(n); };
  }
  if (document.getElementById('bm-star')) {
    document.getElementById('bm-star').onclick = () => { toggle(n, 'star'); show(n); };
  }
  document.getElementById('bzoom').onclick = () => { zoomPhoto(n); };
  if (document.getElementById('bcrop')) {
    document.getElementById('bcrop').onclick = () => { lb.classList.remove('show'); openCropModal(n); };
  }
  if (document.getElementById('bburst')) {
    document.getElementById('bburst').onclick = () => { lb.classList.remove('show'); openBurstModal(n); };
  }
  if (document.getElementById('rep-done')) {
    document.getElementById('rep-done').onclick = () => lb.classList.remove('show');
  }
  if (hasBurst && document.getElementById('burst-cands')) {
    document.getElementById('burst-cands').innerHTML = p.bm.map(id => {
      const bp = D[String(id)];
      if (!bp) return '';
      const isPicked = String(id) === String(burstPicked);
      return `<div class="cand ${isPicked ? 'sel' : ''}" data-b="${id}" title="${escAttr(bp.s || '')}">
        <div class="cand-imgwrap">
          <img src="${src(id)}" alt="#${id}" style="--f:${filt(bp.t)}">
          <i>${id}</i>
          ${bp.gs ? `<span class="cand-star">${gpStarSym(bp.gsb)}</span>` : ''}
        </div>
        <div class="cand-cap">${isPicked ? (isHebrew ? 'נבחר ✓' : 'active ✓') : escAttr(bp.ac || (bp.mp ? bp.mp + 'MP' : ''))}</div>
      </div>`;
    }).join('');
    document.querySelectorAll('#burst-cands .cand').forEach(c => {
      c.onclick = () => {
        pickBurstAlt(burstAnchor, c.dataset.b);
        show(n, { focusReplace });
      };
    });
  }

  if (p.k) {
    const setWith = w => {
      const wStr = w ? String(w) : '';
      const extra = (wStr && hasBurst && burstSet.has(wStr) && p.bid) ? { burst_id: p.bid } : {};
      M[n] = { ...(M[n] || {}), kind: 'replace', with: wStr, note: (M[n] && M[n].note) || '', ...extra };
      if (!extra.burst_id) delete M[n].burst_id;
      save();
      show(n, { focusReplace });
    };

    const allOtherPhotos = Object.values(D).filter(x => String(x.n) !== n && !x.vid);
    const sameBoth = allOtherPhotos.filter(x => isSameDay(p, x) && isSamePlace(p, x));
    const sameDay = allOtherPhotos.filter(x => isSameDay(p, x));
    const samePlace = allOtherPhotos.filter(x => isSamePlace(p, x));
    const unkeptCount = arr => arr.filter(x => !x.k).length;

    const tabDefs = [
      { id: 'both', label: isHebrew ? 'אותו יום ומקום' : 'Same day & place', pool: sameBoth },
      { id: 'day', label: (isHebrew ? 'אותו יום' : 'Same day') + (p.d ? ` (${p.d})` : ''), pool: sameDay },
      { id: 'place', label: isHebrew ? 'אותו מקום' : 'Same place', pool: samePlace },
      { id: 'all', label: isHebrew ? 'כל התמונות' : 'All candidates', pool: allOtherPhotos },
    ];

    let activeTab = (opts.repTab)
      || (unkeptCount(sameBoth) > 0 ? 'both'
        : unkeptCount(sameDay) > 0 ? 'day'
        : unkeptCount(samePlace) > 0 ? 'place' : 'all');
    let includeInAlb = !!opts.includeInAlb;

    const scoreCandidate = x => {
      const sameBurst = burstSet.has(String(x.n)) ? 0 : 1;
      const userStar = (M[String(x.n)] && M[String(x.n)].kind === 'star') ? 0 : 1;
      const gpStar = x.gs ? 0 : 1;
      const inAlb = x.k ? 1 : 0;
      const dtMin = (p.cts && x.cts) ? Math.abs(x.cts - p.cts) / 60000 : 999999;
      const nearMoment = dtMin <= 15 ? 0 : 1;
      const bothMatch = (isSameDay(p, x) && isSamePlace(p, x)) ? 0 : (isSameDay(p, x) || isSamePlace(p, x)) ? 1 : 2;
      const spaceCut = x.sc ? 0 : 1;
      const qual = -(x.q || 0);
      return [inAlb, sameBurst, userStar, gpStar, nearMoment, bothMatch, Math.round(dtMin / 5), spaceCut, qual, x.o || 0];
    };

    const cmpScore = (a, b) => {
      const sa = scoreCandidate(a), sb = scoreCandidate(b);
      for (let i = 0; i < sa.length; i++) {
        if (sa[i] !== sb[i]) return sa[i] - sb[i];
      }
      return 0;
    };

    const renderTabs = () => {
      const tabsEl = document.getElementById('rep-tabs');
      if (!tabsEl) return;
      tabsEl.innerHTML = tabDefs.map(t => {
        const cnt = includeInAlb ? t.pool.length : unkeptCount(t.pool);
        return `<button type="button" class="rep-tab ${activeTab === t.id ? 'on' : ''}" data-tab="${t.id}">${escAttr(t.label)} <span class="rep-cnt">${cnt}</span></button>`;
      }).join('');
      tabsEl.querySelectorAll('.rep-tab').forEach(btn => {
        btn.onclick = () => { activeTab = btn.dataset.tab; renderTabs(); renderCands(); };
      });
    };

    const renderCands = () => {
      const qRaw = (document.getElementById('bw')?.value || '').trim();
      const qClean = qRaw.replace(/^#/, '').toLowerCase();
      const def = tabDefs.find(t => t.id === activeTab) || tabDefs[0];
      let pool = def.pool;
      // If user typed a specific photo number, search across all photos so typing any # works immediately
      if (qClean && /^\d+$/.test(qClean) && D[qClean] && !D[qClean].vid && qClean !== n) {
        pool = [D[qClean], ...pool.filter(x => String(x.n) !== qClean)];
      } else {
        pool = pool.filter(x => includeInAlb || !x.k || (m && String(m.with) === String(x.n)));
        if (qClean) {
          pool = pool.filter(x => String(x.n) === qClean || (`${x.pl} ${x.s} ${x.r} ${x.d}`).toLowerCase().includes(qClean));
        }
        pool = [...pool].sort(cmpScore);
      }

      const candsEl = document.getElementById('cands');
      if (!candsEl) return;
      candsEl.innerHTML = pool.slice(0, 80).map(x => {
        const isSel = m && m.kind === 'replace' && String(m.with) === String(x.n);
        const isStar = M[String(x.n)] && M[String(x.n)].kind === 'star';
        const isSameBurst = burstSet.has(String(x.n));
        const dtLbl = timeDeltaLabel(p, x);
        const badges = [];
        if (isSameBurst) badges.push(`<span class="cand-b burst">⧉ ${isHebrew ? 'רצף' : 'burst'}</span>`);
        if (x.gs) badges.push(`<span class="cand-b star">${gpStarSym(x.gsb)} GP</span>`);
        if (isStar) badges.push('<span class="cand-b star">★</span>');
        if (dtLbl) badges.push(`<span class="cand-b dt">${escAttr(dtLbl)}</span>`);
        if (x.k) badges.push(`<span class="cand-b alb">${isHebrew ? `עמ׳ ${x.pg}` : `p.${x.pg}`}</span>`);
        else if (x.sc) badges.push(`<span class="cand-b cut">${isHebrew ? 'נחתך' : 'cut'}</span>`);
        const tip = `${x.pl || ''} · ${x.d || ''} ${x.tm || ''} · ${x.s || ''}${!x.k && x.r ? ' — ' + x.r : ''}`;
        return `<div class="cand ${isSel ? 'sel' : ''} ${x.k ? 'inalb' : ''}" data-w="${x.n}" title="${escAttr(tip)}">
          <div class="cand-imgwrap">
            <img src="${src(x.n)}" alt="#${x.n}" style="--f:${filt(x.t)}">
            <i>${x.n}</i>
            <button type="button" class="cand-zoom" data-z="${x.n}" title="${isHebrew ? 'הגדל תמונה 🔍' : 'Enlarge 🔍'}">🔍</button>
            <div class="cand-badges">${badges.join('')}</div>
          </div>
          <div class="cand-cap">${escAttr(x.s || x.pl || '')}</div>
        </div>`;
      }).join('') || `<span class="muted">${isHebrew ? 'אין תמונות חלופיות בסינון הזה — נסו את הטאב "אותו יום" או "כל התמונות".' : 'No candidate photos in this tab — try "Same day" or "All candidates".'}</span>`;

      candsEl.querySelectorAll('.cand').forEach(c => {
        c.onclick = e => {
          const zbtn = e.target.closest('.cand-zoom');
          if (zbtn) {
            e.stopPropagation();
            zoomPhoto(zbtn.dataset.z);
            return;
          }
          setWith(c.dataset.w);
        };
      });
    };

    renderTabs();
    renderCands();

    const chkInAlb = document.getElementById('rep-inalb');
    if (chkInAlb) {
      chkInAlb.checked = includeInAlb;
      chkInAlb.onchange = () => { includeInAlb = chkInAlb.checked; renderTabs(); renderCands(); };
    }

    const bwEl = document.getElementById('bw');
    if (bwEl) {
      bwEl.oninput = () => renderCands();
      bwEl.onkeydown = e => {
        if (e.key === 'Enter') {
          const w = bwEl.value.trim().replace(/^#/, '');
          if (D[w] && !D[w].vid && w !== n) setWith(w);
        }
      };
    }

    document.getElementById('mates').innerHTML = (p.mt || []).map(x => `<div class="cand ${m && m.kind === 'swap' && m.with == x ? 'sel' : ''}" data-s="${x}" title="${escAttr(D[x].s)}"><div class="cand-imgwrap"><img src="${src(x)}" alt="#${x}" style="--f:${filt(D[x].t)}"><i>${x}</i></div></div>`).join('') || `<span class="muted">${isHebrew ? 'תמונה יחידה בעמוד זה.' : 'This photo is alone on its page.'}</span>`;
    document.querySelectorAll('#mates .cand').forEach(c => c.onclick = () => { const w = c.dataset.s;
      if (M[n] && M[n].kind === 'swap' && M[n].with === w) { M[n].kind = ''; M[n].with = ''; cleanupMark(n); }
      else M[n] = { ...(M[n] || {}), kind: 'swap', with: w, note: (M[n] && M[n].note) || '' };
      save(); show(n); });
    const nw = document.getElementById('nowith'); if (nw) nw.onclick = () => setWith('');
  }
  document.getElementById('bc').onclick = () => lb.classList.remove('show');
  document.getElementById('bn').oninput = e => { M[n] = { ...(M[n] || {}), kind: (M[n] && M[n].kind) || (p.k ? 'replace' : 'add'), note: e.target.value }; save(); };
  lb.classList.add('show');
  if (focusReplace) {
    const rp = document.getElementById('rep-pick');
    if (rp) rp.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
}
lb.onclick = e => { if (e.target === lb) lb.classList.remove('show'); };

// Fullscreen Photo Lightbox Implementation
let currentZoomN = null;
const allPhotoKeys = Object.keys(D).sort((a, b) => D[a].o - D[b].o);
const photolb = document.getElementById('photolb');
const photolbImg = document.getElementById('photolb-img');
const photolbSpinner = document.getElementById('photolb-spinner');

function zoomPhoto(n) {
  n = String(n);
  if (!D[n]) return;
  currentZoomN = n;
  const p = D[n];

  document.getElementById('photolb-n').textContent = '#' + p.n + (p.gs ? ' ' + gpStarSym(p.gsb) : '');
  document.getElementById('photolb-date').textContent = p.d + ' · ' + p.pl + (S[p.sec] ? ' (' + (isHebrew ? S[p.sec].he : (S[p.sec].en || S[p.sec].he)) + ')' : '') + (p.ac ? ' · ' + p.ac : '');

  const tag = document.getElementById('photolb-tag');
  tag.className = 'photolb-tag ' + (p.k ? 'k' : 'o');
  tag.textContent = p.k
    ? (isHebrew ? `בעמוד ${p.pg}${p.h ? ' · עמוד שלם' : ''}` : `Page ${p.pg}${p.h ? ' · full page' : ''}`)
    : (p.sc ? (isHebrew ? 'נחתך מחוסר מקום' : 'Cut for space') : (isHebrew ? 'מחוץ לאלבום' : 'Out of album'));

  let desc = p.s || '';
  if (p.gs) desc += isHebrew ? ` · ★ מועדף בגוגל` : ` · ★ GP Starred`;
  if (!p.k && p.r) desc += isHebrew ? ` — סיבה: ${p.r}` : ` — Why: ${p.r}`;
  if (p.note) desc += isHebrew ? ` | הערה: ${p.note}` : ` | Note: ${p.note}`;
  document.getElementById('photolb-desc').textContent = desc;

  const gpl = document.getElementById('photolb-gp');
  if (p.su) {
    gpl.href = p.su;
    gpl.textContent = isHebrew ? 'פתח ב-Google Photos ↗' : 'Open in Google Photos ↗';
    gpl.style.display = 'inline-flex';
  } else {
    gpl.style.display = 'none';
  }

  // Load preview immediately from base64
  photolbImg.src = src(n);
  photolbImg.style.filter = document.body.classList.contains('after') ? filt(p.t) : 'none';

  // Asynchronously load high-res from CDN
  if (p.u) {
    photolbSpinner.style.display = 'block';
    photolbSpinner.textContent = isHebrew ? 'טוען איכות גבוהה...' : 'Loading high-res...';
    const hiRes = new Image();
    const hiResUrl = p.u + '=w2048-h1600';
    hiRes.onload = () => {
      if (currentZoomN === n) {
        photolbImg.src = hiResUrl;
        photolbSpinner.style.display = 'none';
      }
    };
    hiRes.onerror = () => {
      photolbSpinner.style.display = 'none';
    };
    hiRes.src = hiResUrl;
  } else {
    photolbSpinner.style.display = 'none';
  }

  updateZoomActions(n);
  photolb.classList.add('show');
}

function updateZoomActions(n) {
  const p = D[n];
  const m = M[n];
  const actDiv = document.getElementById('photolb-actions');
  if (!actDiv) return;

  const cropBtnHtml = p.scrop
    ? `<button type="button" class="photolb-btn btn-crop ${getCropDecision(n) === 'approve' ? 'approved btn-active' : ''}" id="z-crop">${cropChipLabel(getCropDecision(n))}</button>`
    : '';
  const burstBtnHtml = (Array.isArray(p.bm) && p.bm.length >= 2)
    ? `<button type="button" class="photolb-btn" id="z-burst" style="background:#0f766e;color:#fff">⧉ ${isHebrew ? `חלופות רצף (${p.bm.length})` : `Burst (${p.bm.length})`}</button>`
    : '';

  if (p.k) {
    const isRep = m && m.kind === 'replace';
    const isQ = m && m.kind === 'question';
    actDiv.innerHTML = `
      <button type="button" class="photolb-btn btn-replace ${isRep ? 'btn-active' : ''}" id="z-rep">
        ${isRep ? (m.with ? (isHebrew ? `✓ יוחלף ב-#${m.with}` : `✓ Replace with #${m.with}`) : (isHebrew ? '✓ מסומן להסרה' : '✓ Marked to remove')) : (isHebrew ? '✕ החלף (מאותו יום/מקום)' : '✕ Replace (same day/place)')}
      </button>
      <button type="button" class="photolb-btn btn-question ${isQ ? 'btn-active' : ''}" id="z-q">
        ${isQ ? (isHebrew ? '✓ מסומן בסימן שאלה (?)' : '✓ Marked with ?') : (isHebrew ? '? סמן בסימן שאלה' : '? Mark with question mark')}
      </button>
      ${burstBtnHtml}
      ${cropBtnHtml}
    `;
    document.getElementById('z-rep').onclick = () => { closeZoom(); show(n, { focusReplace: true }); };
    document.getElementById('z-q').onclick = () => toggle(n, 'question');
  } else {
    const isAdd = m && m.kind === 'add';
    const isStar = m && m.kind === 'star';
    actDiv.innerHTML = `
      <button type="button" class="photolb-btn btn-add ${isAdd ? 'btn-active' : ''}" id="z-add">
        ${isAdd ? (isHebrew ? '✓ סומן להוספה לאלבום' : '✓ Marked to add') : (isHebrew ? '+ הוסף לאלבום' : '+ Add to album')}
      </button>
      <button type="button" class="photolb-btn btn-star ${isStar ? 'btn-active' : ''}" id="z-star">
        ${isStar ? (isHebrew ? '★ מסומן בכוכב' : '★ Starred') : (isHebrew ? '★ סמן בכוכב' : '★ Star photo')}
      </button>
      ${burstBtnHtml}
      ${cropBtnHtml}
    `;
    document.getElementById('z-add').onclick = () => toggle(n, 'add');
    document.getElementById('z-star').onclick = () => toggle(n, 'star');
  }
  if (document.getElementById('z-crop')) {
    document.getElementById('z-crop').onclick = () => { closeZoom(); openCropModal(n); };
  }
  if (document.getElementById('z-burst')) {
    document.getElementById('z-burst').onclick = () => { closeZoom(); openBurstModal(n); };
  }
}

function closeZoom() {
  photolb.classList.remove('show');
  currentZoomN = null;
}

function prevZoom() {
  if (!currentZoomN) return;
  const idx = allPhotoKeys.indexOf(currentZoomN);
  if (idx > 0) zoomPhoto(allPhotoKeys[idx - 1]);
}

function nextZoom() {
  if (!currentZoomN) return;
  const idx = allPhotoKeys.indexOf(currentZoomN);
  if (idx < allPhotoKeys.length - 1) zoomPhoto(allPhotoKeys[idx + 1]);
}

document.getElementById('photolb-close').onclick = closeZoom;
document.getElementById('photolb-prev').onclick = prevZoom;
document.getElementById('photolb-next').onclick = nextZoom;
photolb.onclick = e => { if (e.target === photolb) closeZoom(); };

// 1-Click Burst Alternatives Switcher Modal (#burstlb)
const burstlb = document.getElementById('burstlb');
let currentBurstAnchor = null;

function openBurstModal(n) {
  const anchor = getBurstAnchor(n);
  if (!anchor || !burstlb) return;
  currentBurstAnchor = anchor;
  renderBurstModal(anchor);
  burstlb.classList.add('show');
}

function renderBurstModal(anchorN) {
  if (!burstlb) return;
  anchorN = String(anchorN);
  const p = D[anchorN];
  if (!p || !Array.isArray(p.bm) || p.bm.length < 2) return;
  const picked = getBurstPicked(anchorN);
  const isAfter = document.body.classList.contains('after');
  const pgTxt = p.pg ? (isHebrew ? `עמוד ${p.pg}` : `Page ${p.pg}`) : (isHebrew ? 'מחוץ לאלבום' : 'Outside album');
  const xcTxt = p.bxc ? (isHebrew ? ' · מצלמות / טלפונים שונים' : ' · cross-camera burst') : '';

  document.getElementById('burstlb-title').textContent = isHebrew
    ? `⧉ חלופות מרצף צילומים · #${p.n} (${pgTxt})`
    : `⧉ Burst alternatives · #${p.n} (${pgTxt})`;
  document.getElementById('burstlb-sub').textContent = isHebrew
    ? `${p.pl} · ${p.bm.length} צילומים דומים${xcTxt} · קליק אחד מחליף את התמונה באלבום`
    : `${p.pl} · ${p.bm.length} similar shots${xcTxt} · click any shot to switch immediately`;

  const revBtn = document.getElementById('burstlb-revert');
  if (revBtn) {
    revBtn.style.display = (p.k && picked !== anchorN) ? '' : 'none';
    revBtn.onclick = () => pickBurstAlt(anchorN, anchorN);
  }

  const gridEl = document.getElementById('burstlb-grid');
  gridEl.innerHTML = p.bm.map(id => {
    const bp = D[String(id)];
    if (!bp) return '';
    const isCurrent = p.k ? (String(id) === String(picked)) : !!(M[String(id)] && M[String(id)].kind === 'add');
    const isOrig = String(id) === anchorN;
    const metaPills = [
      bp.ac ? `<span class="burst-card-pill">👤 ${escAttr(bp.ac)}</span>` : '',
      bp.mp ? `<span class="burst-card-pill">${bp.mp} MP</span>` : '',
      bp.sh ? `<span class="burst-card-pill">${isHebrew ? 'חדות' : 'sharp'} ${Math.round(bp.sh)}</span>` : '',
      bp.tm ? `<span class="burst-card-pill">${bp.tm}</span>` : '',
      isOrig && p.k ? `<span class="burst-card-pill">${isHebrew ? 'מקורי בדף' : 'current default'}</span>` : '',
    ].filter(Boolean).join('');
    const btnLabel = isCurrent
      ? (isHebrew ? '✓ נבחר לאלבום' : '✓ Selected for album')
      : (p.k
        ? (isHebrew ? `בחר את #${id} במקום #${anchorN}` : `Use #${id} instead`)
        : (isHebrew ? `+ הוסף את #${id} לאלבום` : `+ Add #${id} to album`));

    return `
      <div class="burst-card ${isCurrent ? 'active' : ''}" data-alt="${id}">
        <div class="burst-card-img" data-zoom="${id}">
          <img src="${src(id)}" alt="#${id}" style="filter:${isAfter ? filt(bp.t) : 'none'}">
          <span class="burst-card-num">#${id}</span>
          ${bp.gs ? `<span class="burst-card-star" title="${escAttr(gpStarTooltip(bp.gsb))}">${gpStarSym(bp.gsb)} GP</span>` : ''}
          <button type="button" class="burst-card-zoom" data-zoom="${id}" title="${isHebrew ? 'הגדל לבדיקת פנים ועיניים 🔍' : 'Zoom to check faces/eyes 🔍'}">🔍</button>
        </div>
        <div class="burst-card-body">
          <div class="burst-card-meta">${metaPills}</div>
          <button type="button" class="burst-card-pick" data-pick="${id}">${btnLabel}</button>
        </div>
      </div>`;
  }).join('');

  gridEl.querySelectorAll('.burst-card-pick').forEach(btn => {
    btn.onclick = () => pickBurstAlt(anchorN, btn.dataset.pick);
  });
  gridEl.querySelectorAll('.burst-card-img, .burst-card-zoom').forEach(el => {
    el.onclick = e => {
      e.stopPropagation();
      const targetId = el.dataset.zoom;
      if (targetId) zoomPhoto(targetId);
    };
  });
}

function closeBurstModal() {
  if (burstlb) burstlb.classList.remove('show');
  currentBurstAnchor = null;
}

if (burstlb) {
  const bClose = document.getElementById('burstlb-close');
  if (bClose) bClose.onclick = closeBurstModal;
  const bDone = document.getElementById('burstlb-done');
  if (bDone) bDone.onclick = closeBurstModal;
  burstlb.addEventListener('click', e => { if (e.target === burstlb) closeBurstModal(); });
}

// Optional Suggested Crop Before / After Modal
const croplb = document.getElementById('croplb');
let currentCropN = null;

function openCropModal(n) {
  n = String(n);
  const p = D[n];
  if (!p || !p.scrop || !croplb) return;
  currentCropN = n;
  const sc = p.scrop;
  const [x0, y0, x1, y1] = sc.box;
  const pgTxt = p.pg ? (isHebrew ? `עמוד ${p.pg}` : `Page ${p.pg}`) : (isHebrew ? 'מחוץ לאלבום' : 'Out of album');

  document.getElementById('croplb-title').textContent = isHebrew
    ? `✂ הצעת חיתוך · תמונה #${p.n} (${pgTxt})`
    : `✂ Suggested crop · Photo #${p.n} (${pgTxt})`;
  document.getElementById('croplb-reason').textContent = sc.reason
    ? sc.reason
    : (isHebrew ? 'חיתוך ממוקד יותר לשיפור הקומפוזיציה' : 'Tighter framing to improve composition');

  const keepW = Math.round((x1 - x0) * 100);
  const keepH = Math.round((y1 - y0) * 100);
  document.getElementById('croplb-meta').textContent = isHebrew
    ? `${p.pl} · שומר ${keepW}% רוחב × ${keepH}% גובה (${sc.w}×${sc.h} px · יחס ${p.ar} → ${sc.ar}) · החיתוך אופציונלי ואינו מופעל ללא אישור`
    : `${p.pl} · keeps ${keepW}% W × ${keepH}% H (${sc.w}×${sc.h} px · aspect ${p.ar} → ${sc.ar}) · optional — never applied unless approved`;

  const beforeImg = document.getElementById('croplb-before');
  const afterImg = document.getElementById('croplb-after');
  const stage = document.getElementById('croplb-stage');
  const guide = document.getElementById('croplb-guide');

  const sameFilter = document.body.classList.contains('after') ? filt(p.t) : 'none';
  beforeImg.src = src(n);
  beforeImg.style.filter = sameFilter;
  afterImg.src = cropSrc(n);
  afterImg.style.filter = sameFilter;

  guide.style.left = (x0 * 100) + '%';
  guide.style.top = (y0 * 100) + '%';
  guide.style.width = ((x1 - x0) * 100) + '%';
  guide.style.height = ((y1 - y0) * 100) + '%';
  stage.classList.remove('no-guide');
  const gbtn = document.getElementById('croplb-guide-toggle');
  if (gbtn) gbtn.textContent = isHebrew ? 'הסתר מסגרת' : 'Hide crop frame';

  const noteIn = document.getElementById('croplb-note');
  if (noteIn) {
    noteIn.value = (M[n] && M[n].crop_note) || '';
    noteIn.oninput = e => { setCropNote(n, e.target.value); };
  }

  updateCropModalState(n);
  croplb.classList.add('show');
}

function updateCropModalState(n) {
  if (!croplb) return;
  n = String(n);
  const dec = getCropDecision(n);
  const appBtn = document.getElementById('croplb-approve');
  const decBtn = document.getElementById('croplb-decline');
  const rstBtn = document.getElementById('croplb-reset');
  if (appBtn) {
    appBtn.classList.toggle('active', dec === 'approve');
    appBtn.textContent = dec === 'approve'
      ? (isHebrew ? '✓ חיתוך מאושר' : '✓ Crop approved')
      : (isHebrew ? '✓ אשר חיתוך' : '✓ Approve crop');
    appBtn.onclick = () => { setCropDecision(n, dec === 'approve' ? '' : 'approve'); };
  }
  if (decBtn) {
    decBtn.classList.toggle('active', dec === 'decline');
    decBtn.textContent = dec === 'decline'
      ? (isHebrew ? '✕ נשמר מקורי (נבחר)' : '✕ Keep original (selected)')
      : (isHebrew ? '✕ שמור מקורי (ללא חיתוך)' : '✕ Keep original (no crop)');
    decBtn.onclick = () => { setCropDecision(n, dec === 'decline' ? '' : 'decline'); };
  }
  if (rstBtn) {
    rstBtn.style.visibility = (dec || (M[n] && M[n].crop_note)) ? 'visible' : 'hidden';
    rstBtn.onclick = () => {
      setCropNote(n, '');
      setCropDecision(n, '');
      const noteIn = document.getElementById('croplb-note');
      if (noteIn) noteIn.value = '';
    };
  }
}

function closeCropModal() {
  if (croplb) croplb.classList.remove('show');
  currentCropN = null;
}

if (croplb) {
  const cClose = document.getElementById('croplb-close');
  if (cClose) cClose.onclick = closeCropModal;
  const gToggle = document.getElementById('croplb-guide-toggle');
  if (gToggle) {
    gToggle.onclick = () => {
      const stage = document.getElementById('croplb-stage');
      const hidden = stage.classList.toggle('no-guide');
      gToggle.textContent = hidden
        ? (isHebrew ? 'הצג מסגרת' : 'Show crop frame')
        : (isHebrew ? 'הסתר מסגרת' : 'Hide crop frame');
    };
  }
  croplb.addEventListener('click', e => { if (e.target === croplb) closeCropModal(); });
}

document.addEventListener('keydown', e => {
  if (croplb && croplb.classList.contains('show')) {
    if (e.key === 'Escape') closeCropModal();
  } else if (photolb.classList.contains('show')) {
    if (e.key === 'Escape') closeZoom();
    else if (e.key === 'ArrowLeft') prevZoom();
    else if (e.key === 'ArrowRight') nextZoom();
  } else if (burstlb && burstlb.classList.contains('show')) {
    if (e.key === 'Escape') closeBurstModal();
  } else if (lb.classList.contains('show')) {
    if (e.key === 'Escape') lb.classList.remove('show');
  }
});

const ba = document.getElementById('ba');
const syncBa = () => {
  const isAfter = document.body.classList.contains('after');
  if (ba) {
    ba.textContent = isAfter ? 'Show: After tuning' : 'Show: Before';
    ba.classList.toggle('on', isAfter);
  }
};
// Show tuned ("after effects") photos by default (never auto-applies suggested crops)
document.body.classList.add('after');
syncBa();
if (ba) {
  ba.onclick = () => {
    document.body.classList.toggle('after');
    syncBa();
    if (currentZoomN) {
      const p = D[currentZoomN];
      photolbImg.style.filter = document.body.classList.contains('after') ? filt(p.t) : 'none';
    }
    if (currentCropN) {
      const p = D[currentCropN];
      const f = document.body.classList.contains('after') ? filt(p.t) : 'none';
      const bImg = document.getElementById('croplb-before');
      const aImg = document.getElementById('croplb-after');
      if (bImg) bImg.style.filter = f;
      if (aImg) aImg.style.filter = f;
    }
    if (currentBurstAnchor) {
      renderBurstModal(currentBurstAnchor);
    }
  };
}

let jumpCropIdx = 0;
const jumpCropBtnEl = document.getElementById('jump-crop');
if (jumpCropBtnEl) {
  jumpCropBtnEl.onclick = () => {
    const spreadChips = [...document.querySelectorAll('#spreads .crop-chip')];
    const pendingChips = spreadChips.filter(el => !getCropDecision(el.dataset.n));
    const pool = pendingChips.length ? pendingChips : spreadChips;
    if (pool.length) {
      const target = pool[jumpCropIdx % pool.length];
      jumpCropIdx += 1;
      target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } else {
      const idxBtn = document.querySelector('button.f[data-f="crop"]');
      if (idxBtn) {
        idxBtn.click();
        document.getElementById('index').scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    }
  };
}

let mode = 'all';
function apply() {
  const q = document.getElementById('q').value.trim().toLowerCase();
  grid.querySelectorAll('.pc').forEach(c => {
    const p = D[c.dataset.n];
    const m = M[c.dataset.n];
    const okm = mode === 'all'
      || (mode === 'keep' && p.k)
      || (mode === 'gp_star' && !!p.gs)
      || (mode === 'burst' && Array.isArray(p.bm) && p.bm.length >= 2)
      || (mode === 'out' && !p.k && !p.sc)
      || (mode === 'cut' && p.sc)
      || (mode === 'hero' && p.h)
      || (mode === 'crop' && !!p.scrop)
      || (mode === 'star' && m && m.kind === 'star')
      || (mode === 'question' && m && m.kind === 'question')
      || (mode === 'marked' && !!(m && (m.kind || m.note || m.crop || m.crop_note)));
    const okq = !q || String(p.n) === q || (p.pl + ' ' + p.s + ' ' + p.r + ' ' + (p.ac || '') + ' ' + (p.bid || '') + ' ' + ((p.scrop && p.scrop.reason) || '')).toLowerCase().includes(q);
    c.style.display = okm && okq ? '' : 'none';
  });
}
document.querySelectorAll('button.f').forEach(b => b.onclick = () => {
  document.querySelectorAll('button.f').forEach(x => x.classList.remove('on'));
  b.classList.add('on');
  mode = b.dataset.f;
  apply();
});
document.getElementById('q').oninput = apply;
document.getElementById('jump').onchange = e => {
  const el = document.querySelector(`.page[data-page="${e.target.value.trim()}"]`);
  if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
};
// --- Video Gallery Logic ---
let vmode = 'all';
const hasAnalyzedVids = (typeof V !== 'undefined' && Array.isArray(V)) && V.some(v => v.live !== undefined && v.live !== null);
let vsortMode = hasAnalyzedVids ? 'liveliness' : 'order';
const vgrid = document.getElementById('vgrid');
const videolb = document.getElementById('videolb');
let currentVidN = null;

function renderVideoGrid() {
  if (!vgrid || typeof V === 'undefined' || !Array.isArray(V)) return;
  vgrid.innerHTML = '';
  const ordered = [...V].sort((a, b) => {
    if (vsortMode === 'liveliness') {
      const la = (a.live !== undefined && a.live !== null) ? Number(a.live) : -1;
      const lbv = (b.live !== undefined && b.live !== null) ? Number(b.live) : -1;
      if (lbv !== la) return lbv - la;
    }
    return Number(a.n) - Number(b.n);
  });

  ordered.forEach(v => {
    const card = document.createElement('div');
    card.className = 'vc' + (v.in_album ? ' in-album' : ' out-album');
    card.dataset.n = v.n;

    const starBtn = `<button type="button" class="vc-btn star" title="${isHebrew ? 'סמן סרטון כמועדף (★)' : 'Star video (★)'}">★</button>`;
    const qBtn = `<button type="button" class="vc-btn question" title="${isHebrew ? 'הוסף שאלה / הערה (?)' : 'Flag question (?/note)'}">?</button>`;
    const playBtn = `<button type="button" class="vc-btn play" title="${isHebrew ? 'צפה בסרטון ↗' : 'Watch video ↗'}">▶</button>`;

    const durBadge = v.dur_str ? `<span class="vc-dur">${v.dur_str}</span>` : '';
    const gpBadge = v.gs ? `<span class="gp-star-badge" title="${escAttr(gpStarTooltip(v.gsb))}">${gpStarSym(v.gsb)} GP</span>` : '';
    const liveBadge = (v.live !== undefined && v.live !== null)
      ? `<span class="vc-live-badge ${escAttr(v.tier || 'calm')}" title="${escAttr(v.tier_lbl || '')}">${liveTierIcon(v.tier)} ${Math.round(v.live)}/100</span>`
      : '';
    const audioTagsHtml = (Array.isArray(v.atags) && v.atags.length)
      ? `<div class="vc-tags">${v.atags.map(t => `<span class="vc-tag">${escAttr(t)}</span>`).join('')}</div>`
      : '';
    const curTitle = getVideoTitle(v.n);
    const sugChipHtml = v.sug_title
      ? `<button type="button" class="vc-sug-chip" data-n="${v.n}" style="display:${curTitle.trim() === v.sug_title.trim() ? 'none' : 'inline-flex'}" title="${isHebrew ? 'לחץ כדי להשתמש בכותרת המוצעת' : 'Click to apply suggested QR title'}">💡 ${isHebrew ? 'הצעה:' : 'Suggest:'} "${escAttr(v.sug_title)}"</button>`
      : '';
    const statusBadge = v.in_album
      ? `<span class="st k">${isHebrew ? 'באלבום' : 'In album'}${v.page ? ' · ' + (isHebrew ? `עמוד ${v.page}` : `p. ${v.page}`) : ''}<span class="vc-status-title">${curTitle ? ' (' + escAttr(curTitle) + ')' : ''}</span></span>`
      : `<span class="st o">${isHebrew ? 'מחוץ לאלבום' : 'Outside album'}</span>`;

    card.innerHTML = `
      <div class="vc-thumb" style="background-image:url(${src(v.n)})">
        ${gpBadge}
        <span class="vc-play-icon">▶</span>
        ${durBadge}
        <i class="vc-num">${v.n}</i>
        <div class="vc-acts">${starBtn}${qBtn}${playBtn}</div>
      </div>
      <div class="vc-body">
        <div class="vc-status">${statusBadge} ${liveBadge} <span class="st m v-mkl"></span></div>
        <div class="vc-title"><b>#${v.n} · ${v.pl || ''}</b></div>
        <div class="vc-desc">${v.s || ''}</div>
        ${audioTagsHtml}
        <div class="vc-date muted">${v.d || ''}${v.strip ? (isHebrew ? ' · 🎞️ 6 פריימים' : ' · 🎞️ 6-frame strip') : ''}</div>
        <div class="vc-qr-title-wrap">
          <label class="vc-qr-title-lbl" for="vt-${v.n}">${isHebrew ? 'כותרת ליד ה-QR:' : 'Title next to QR:'}</label>
          <input type="text" class="vc-qr-title" id="vt-${v.n}" data-n="${v.n}" dir="auto"
                 placeholder="${isHebrew ? 'הקלד כותרת שתופיע ליד ה-QR...' : 'Title to print next to QR...'}"
                 value="${escAttr(curTitle)}">
          ${sugChipHtml}
        </div>
        <div class="vc-foot">
          <a class="vc-watch-link" href="${v.su || v.qr_url || v.u || '#'}" target="_blank" rel="noopener noreferrer">
            <span>▶ ${isHebrew ? 'צפה בסרטון ↗' : 'Watch video ↗'}</span>
          </a>
          ${v.page ? `<button type="button" class="vc-page-btn" data-page="${v.page}">${isHebrew ? `עמוד ${v.page} ↲` : `Page ${v.page} ↲`}</button>` : ''}
        </div>
      </div>
    `;

    const titleInp = card.querySelector('.vc-qr-title');
    if (titleInp) {
      titleInp.addEventListener('input', e => {
        setVideoTitle(v.n, e.target.value);
      });
    }
    const sugBtn = card.querySelector('.vc-sug-chip');
    if (sugBtn) {
      sugBtn.addEventListener('click', e => {
        e.stopPropagation();
        setVideoTitle(v.n, v.sug_title);
      });
    }

    card.addEventListener('click', e => {
      if (e.target.closest('.vc-qr-title-wrap')) {
        e.stopPropagation();
      } else if (e.target.closest('.vc-btn.star')) {
        e.stopPropagation();
        toggleVideoMark(v.n, 'star');
      } else if (e.target.closest('.vc-btn.question')) {
        e.stopPropagation();
        promptVideoQuestion(v.n);
      } else if (e.target.closest('.vc-page-btn')) {
        e.stopPropagation();
        const pNum = e.target.closest('.vc-page-btn').dataset.page;
        const pageEl = document.querySelector(`.page[data-page="${pNum}"]`);
        if (pageEl) pageEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      } else if (e.target.closest('.vc-watch-link')) {
        e.stopPropagation();
      } else {
        openVideoModal(v.n);
      }
    });

    vgrid.appendChild(card);
  });
}

function toggleVideoMark(n, kind) {
  n = String(n);
  if (M[n] && M[n].kind === kind) {
    M[n].kind = '';
    if (!M[n].note && !hasOwn(M[n], 'qr_title')) delete M[n];
  } else {
    M[n] = { ...(M[n] || {}), kind, note: (M[n] && M[n].note) || '', is_video: true };
  }
  save();
}

function promptVideoQuestion(n) {
  n = String(n);
  const cur = (M[n] && M[n].kind === 'question') ? (M[n].note || '') : '';
  const note = prompt(isHebrew ? `הערה או שאלה לגבי סרטון #${n}:` : `Question or note on video #${n}:`, cur);
  if (note === null) return;
  if (note.trim()) {
    M[n] = { ...(M[n] || {}), kind: 'question', note: note.trim(), is_video: true };
  } else if (M[n] && M[n].kind === 'question') {
    M[n].kind = '';
    M[n].note = '';
    if (!hasOwn(M[n], 'qr_title')) delete M[n];
  }
  save();
}

function openVideoModal(n) {
  const v = findVideo(n);
  if (!v || !videolb) return;
  currentVidN = v.n;

  videolb.querySelector('#videolb-num').textContent = `#${v.n}`;
  videolb.querySelector('#videolb-dur-pill').textContent = v.dur_str || '';
  videolb.querySelector('#videolb-img').src = src(v.n);

  const stripWrap = videolb.querySelector('#videolb-strip-wrap');
  const stripImg = videolb.querySelector('#videolb-strip');
  const prevBox = videolb.querySelector('#videolb-preview');
  const stripData = vStripSrc(v.n);
  if (stripWrap && stripImg && stripData) {
    stripImg.src = stripData;
    stripWrap.style.display = '';
    if (prevBox) prevBox.style.display = 'none';
  } else {
    if (stripWrap) stripWrap.style.display = 'none';
    if (prevBox) prevBox.style.display = '';
  }

  const gpEl = videolb.querySelector('#videolb-gpstar');
  if (gpEl) {
    if (v.gs) {
      gpEl.textContent = `${gpStarSym(v.gsb)} ${isHebrew ? 'מועדף בגוגל' : 'GP Starred'}`;
      gpEl.style.display = '';
    } else {
      gpEl.style.display = 'none';
    }
  }
  const liveEl = videolb.querySelector('#videolb-live-pill');
  if (liveEl) {
    if (v.live !== undefined && v.live !== null) {
      liveEl.className = 'videolb-live-pill ' + (v.tier || 'calm');
      liveEl.textContent = `${liveTierIcon(v.tier)} ${Math.round(v.live)}/100${v.tier_lbl ? ' · ' + v.tier_lbl : ''}`;
      liveEl.style.display = '';
    } else {
      liveEl.style.display = 'none';
    }
  }

  videolb.querySelector('#videolb-place').textContent = v.pl || '';
  videolb.querySelector('#videolb-scene').textContent = v.s || '';
  videolb.querySelector('#videolb-details').textContent = [v.d, v.dur_str ? (isHebrew ? `משך: ${v.dur_str}` : `Duration: ${v.dur_str}`) : ''].filter(Boolean).join(' · ');

  const tagsEl = videolb.querySelector('#videolb-tags');
  if (tagsEl) {
    if (Array.isArray(v.atags) && v.atags.length) {
      tagsEl.innerHTML = v.atags.map(t => `<span class="vc-tag">${escAttr(t)}</span>`).join('');
      tagsEl.style.display = 'flex';
    } else {
      tagsEl.style.display = 'none';
    }
  }
  const trEl = videolb.querySelector('#videolb-transcript');
  if (trEl) {
    if (v.tr) {
      trEl.textContent = (isHebrew ? 'תמלול שמע: "' : 'Transcript: "') + v.tr + '"';
      trEl.style.display = '';
    } else {
      trEl.style.display = 'none';
    }
  }

  const openBtn = videolb.querySelector('#videolb-open-btn');
  const watchUrl = v.su || v.qr_url || v.u || '';
  if (watchUrl) {
    openBtn.href = watchUrl;
    openBtn.style.display = 'inline-flex';
  } else {
    openBtn.style.display = 'none';
  }

  const titleIn = videolb.querySelector('#videolb-qr-title');
  if (titleIn) {
    titleIn.value = getVideoTitle(v.n);
    titleIn.oninput = e => { setVideoTitle(v.n, e.target.value); };
  }

  updateVideoModalMarks(v.n);
  videolb.classList.add('show');
}

function updateVideoModalMarks(n) {
  if (!videolb) return;
  n = String(n);
  const v = findVideo(n);
  const m = M[n];
  const curTitle = getVideoTitle(n);
  const statusEl = videolb.querySelector('#videolb-status');
  if (statusEl && v) {
    statusEl.className = 'videolb-status ' + (v.in_album ? 'k' : 'o');
    statusEl.textContent = v.in_album
      ? (isHebrew ? `באלבום · עמוד ${v.page || '–'}${curTitle ? ' (' + curTitle + ')' : ''}` : `In album · Page ${v.page || '–'}${curTitle ? ' (' + curTitle + ')' : ''}`)
      : (isHebrew ? 'מחוץ לאלבום' : 'Outside album');
  }
  const titleIn = videolb.querySelector('#videolb-qr-title');
  if (titleIn && document.activeElement !== titleIn && titleIn.value !== curTitle) {
    titleIn.value = curTitle;
  }
  const sugChip = videolb.querySelector('#videolb-sug-chip');
  if (sugChip) {
    if (v && v.sug_title && curTitle.trim() !== v.sug_title.trim()) {
      sugChip.textContent = isHebrew ? `💡 החל כותרת מוצעת: "${v.sug_title}"` : `💡 Apply suggested title: "${v.sug_title}"`;
      sugChip.style.display = 'inline-flex';
      sugChip.onclick = () => { setVideoTitle(n, v.sug_title); };
    } else {
      sugChip.style.display = 'none';
    }
  }
  const starBtn = videolb.querySelector('#vlb-btn-star');
  const qBtn = videolb.querySelector('#vlb-btn-q');
  if (starBtn) {
    const isStar = m && m.kind === 'star';
    starBtn.className = 'videolb-btn star' + (isStar ? ' active-star' : '');
    starBtn.textContent = isStar ? (isHebrew ? '★ מועדף (מסומן)' : '★ Starred') : (isHebrew ? '★ סמן כמועדף' : '★ Star favorite');
    starBtn.onclick = () => { toggleVideoMark(n, 'star'); };
  }
  if (qBtn) {
    const isQ = m && m.kind === 'question';
    qBtn.className = 'videolb-btn question' + (isQ ? ' active-q' : '');
    qBtn.textContent = isQ ? (isHebrew ? `? שאלה (${m.note || 'הערה'})` : `? Question (${m.note || 'note'})`) : (isHebrew ? '? הוסף שאלה / הערה' : '? Add question / note');
    qBtn.onclick = () => { promptVideoQuestion(n); };
  }
}

function closeVideoModal() {
  if (videolb) videolb.classList.remove('show');
  currentVidN = null;
}

if (videolb) {
  const closeBtn = videolb.querySelector('#videolb-close');
  if (closeBtn) closeBtn.onclick = closeVideoModal;
  videolb.addEventListener('click', e => {
    if (e.target === videolb) closeVideoModal();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && videolb.classList.contains('show')) closeVideoModal();
  });
}

function applyVideoFilters() {
  if (!vgrid || typeof V === 'undefined') return;
  const vq = (document.getElementById('vq') ? document.getElementById('vq').value : '').trim().toLowerCase();

  vgrid.querySelectorAll('.vc').forEach(c => {
    const v = V.find(x => String(x.n) === c.dataset.n);
    if (!v) return;
    const m = M[c.dataset.n];
    const curTitle = getVideoTitle(v.n);

    const okm = vmode === 'all'
      || (vmode === 'in_album' && v.in_album)
      || (vmode === 'not_in_album' && !v.in_album)
      || (vmode === 'lively' && (v.tier === 'top' || v.tier === 'lively'))
      || (vmode === 'gp_star' && !!v.gs)
      || (vmode === 'star' && m && m.kind === 'star')
      || (vmode === 'question' && m && m.kind === 'question')
      || (vmode === 'marked' && !!(m && (m.kind || hasOwn(m, 'qr_title'))));

    const hay = [v.pl, v.s, v.qr_title, curTitle, v.sug_title, v.tr, ...(v.atags || [])].filter(Boolean).join(' ').toLowerCase();
    const okq = !vq || String(v.n) === vq || hay.includes(vq);
    c.style.display = okm && okq ? '' : 'none';
  });
}

document.querySelectorAll('button.vf').forEach(b => {
  b.onclick = () => {
    document.querySelectorAll('button.vf').forEach(x => x.classList.remove('on'));
    b.classList.add('on');
    vmode = b.dataset.vf;
    applyVideoFilters();
  };
});
const vsortBtn = document.getElementById('vsort');
if (vsortBtn) {
  vsortBtn.onclick = () => {
    vsortMode = vsortMode === 'liveliness' ? 'order' : 'liveliness';
    vsortBtn.classList.toggle('on', vsortMode === 'liveliness');
    vsortBtn.textContent = vsortMode === 'liveliness'
      ? (isHebrew ? 'מיון: הכי חיים 🔥' : 'Sort: Liveliness 🔥')
      : (isHebrew ? 'מיון: לפי סדר הטיול 🕒' : 'Sort: Trip order 🕒');
    renderVideoGrid();
    refreshMarks();
  };
}
const vqEl = document.getElementById('vq');
if (vqEl) vqEl.oninput = applyVideoFilters;

renderVideoGrid();
refreshMarks();

// Click a QR code (or its label) to see it large, edit its title, and open direct link
(() => {
  const box = document.createElement('div');
  box.className = 'qrbig';
  box.innerHTML = `
    <div class="qrbig-card" dir="${isHebrew ? 'rtl' : 'ltr'}">
      <button type="button" class="qrbig-close" title="סגור (Esc)">✕</button>
      <img alt="QR Code">
      <div class="qrbig-meta">
        <div class="qrbig-title"></div>
        <div class="qrbig-sub muted"></div>
      </div>
      <div class="qrbig-edit">
        <label for="qrbig-title-in">${isHebrew ? 'כותרת שתופיע ליד ה-QR:' : 'Title next to QR code:'}</label>
        <input type="text" id="qrbig-title-in" class="qrbig-title-input" dir="auto" placeholder="${isHebrew ? 'הקלד כותרת שתופיע ליד ה-QR...' : 'Enter title to print next to QR...'}">
      </div>
      <a class="qr-direct-link" target="_blank" rel="noopener noreferrer">
        <span class="qr-link-icon">↗</span>
        <span class="qr-link-text">${isHebrew ? 'פתח קישור ישיר בדפדפן' : 'Open direct link in browser'}</span>
      </a>
    </div>
  `;
  document.body.appendChild(box);
  const close = () => box.classList.remove('show');
  const titleInput = box.querySelector('#qrbig-title-in');
  let activeQrCtx = null;

  titleInput.addEventListener('input', e => {
    if (!activeQrCtx) return;
    const val = e.target.value;
    box.querySelector('.qrbig-title').textContent = val.trim() || activeQrCtx.fallbackTitle;
    if (activeQrCtx.videoN) {
      setVideoTitle(activeQrCtx.videoN, val);
    } else if (activeQrCtx.qrIdx !== '') {
      setStandaloneQrTitle(activeQrCtx.qrIdx, val, activeQrCtx.pageNo, activeQrCtx.fallbackTitle, activeQrCtx.initTitle);
    }
  });

  document.addEventListener('click', e => {
    const clickedQr = e.target.closest('img.qr, .qr-label');
    if (clickedQr) {
      const wrap = clickedQr.closest('.qr-wrap');
      const q = wrap ? wrap.querySelector('img.qr') : clickedQr;
      if (!q) return;
      e.preventDefault(); e.stopPropagation();
      const url = q.dataset.url || (wrap && wrap.dataset.url) || '';
      box.querySelector('img').src = q.src;
      const fallbackTitle = (q.title || '').replace(/^QR · /, '');
      const curTitle = (wrap && (wrap.dataset.curTitle !== undefined ? wrap.dataset.curTitle : wrap.dataset.initTitle)) || '';
      const initTitle = (wrap && wrap.dataset.initTitle) || '';
      const pageNo = (q.closest('[data-page]') || { dataset: {} }).dataset.page || '';
      const videoN = (wrap && wrap.dataset.videoN) || '';
      const qrIdx = (wrap && wrap.dataset.qrIdx !== undefined) ? wrap.dataset.qrIdx : '';

      activeQrCtx = { videoN, qrIdx, pageNo, fallbackTitle, initTitle };
      box.querySelector('.qrbig-title').textContent = curTitle || fallbackTitle;
      const subParts = [];
      if (pageNo) subParts.push(isHebrew ? `עמוד ${pageNo}` : `Page ${pageNo}`);
      if (videoN) subParts.push(isHebrew ? `סרטון #${videoN}` : `Video #${videoN}`);
      box.querySelector('.qrbig-sub').textContent = subParts.join(' · ');

      const editWrap = box.querySelector('.qrbig-edit');
      if (videoN || qrIdx !== '') {
        editWrap.style.display = '';
        titleInput.value = curTitle;
      } else {
        editWrap.style.display = 'none';
      }

      const link = box.querySelector('a.qr-direct-link');
      if (url) {
        link.href = url;
        link.style.display = 'inline-flex';
      } else {
        link.style.display = 'none';
      }
      box.classList.add('show');
      return;
    }
    if (e.target.closest('.qrbig-close')) {
      e.preventDefault(); e.stopPropagation();
      close();
      return;
    }
    if (e.target.closest('a.qr-direct-link') || e.target.closest('.qrbig-edit')) {
      return;
    }
    if (e.target === box) {
      close();
    }
  }, true);

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && box.classList.contains('show')) close();
  });
})();
