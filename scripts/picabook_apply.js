// Deterministic Picabook Web 4.0 Editor Builder + Checkpoint/Resume + Diff-Aware Push.
// Targets https://editor.picabook.co.il/?open=<GUID> (Sunpics Angular 12 + Fabric.js).
//
// Exposes `window.claudePicabook`:
//   - loader(), loadLayout(obj), loadPushed(obj), loadProgress(obj), setLocalBridgeUrl(url)
//   - inspect(), goTo(labelOrIndex), disableSmartBook(), dismissDialogs(), cmToScreen(), planFor()
//   - applySpread(editorIndex, opts): exact cm photo frames, native Heebo Unicode text boxes,
//     native vector QR codes + captions, bounds/URL verification, manual-edit skip guard
//   - save(opts): triggers save, waits for SaveProjectComplete HTTP 200, auto-dismisses popups
//   - applyAll({ only, skip, saveEvery: 3, resume: true, force: false }): checkpoint/resume runner
//   - readSpreadObjects(), diffSpread(editorIndex, opts), diffAll(opts): live Fabric.js diff vs
//     ready/picabook_pushed.json (default 0.15 cm tolerance) protecting manual user edits
//   - patchQRs({ sizeCm, yCm, xCm, only }), patchMargins({ topCm, bottomCm, leftCm, rightCm, insetCm, only }):
//     surgical property-only updates that preserve manually edited photos and layouts
//   - exportProgress(), exportPushed(), check()

window.claudePicabook = (() => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const round2 = v => Math.round(Number(v || 0) * 100) / 100;
  const openGuid = () => {
    try {
      return new URLSearchParams(location.search).get('open') || 'default';
    } catch (e) {
      return 'default';
    }
  };
  const PROGRESS_LS_KEY = () => `claude_pb_progress_${openGuid()}`;
  const PUSHED_LS_KEY = () => `claude_pb_pushed_${openGuid()}`;

  // Capture Sunpics API traffic metadata passively (never logs or exposes auth tokens)
  if (!window.__claudePicabookHooked) {
    window.__picabookTraffic = {
      lastSaveOk: null,
      lastSaveAt: 0,
      lastSaveStatus: null,
      lastParseAt: null,
      imageCatalog: null,
    };
    if (typeof XMLHttpRequest !== 'undefined' && XMLHttpRequest.prototype) {
      const origOpen = XMLHttpRequest.prototype.open;
      const origSend = XMLHttpRequest.prototype.send;
      XMLHttpRequest.prototype.open = function (method, url) {
        this.__pbUrl = String(url || '');
        return origOpen.apply(this, arguments);
      };
      XMLHttpRequest.prototype.send = function () {
        this.addEventListener('load', function () {
          try {
            if (/RefreshProjectsImages/i.test(this.__pbUrl) && this.status === 200) {
              window.__picabookTraffic.imageCatalog = JSON.parse(this.responseText);
            } else if (/SaveComplete|SaveProjectComplete/i.test(this.__pbUrl)) {
              window.__picabookTraffic.lastSaveOk = this.status === 200;
              window.__picabookTraffic.lastSaveStatus = this.status;
              window.__picabookTraffic.lastSaveAt = Date.now();
            } else if (/ParseProject/i.test(this.__pbUrl) && this.status === 200) {
              window.__picabookTraffic.lastParseAt = Date.now();
            }
          } catch (e) {}
        });
        return origSend.apply(this, arguments);
      };
    }
    if (typeof window.fetch === 'function') {
      const origFetch = window.fetch.bind(window);
      window.fetch = async function (input, init) {
        const url = typeof input === 'string' ? input : (input && input.url) || '';
        const resp = await origFetch(input, init);
        try {
          if (/RefreshProjectsImages/i.test(url) && resp.ok) {
            window.__picabookTraffic.imageCatalog = await resp.clone().json();
          } else if (/SaveComplete|SaveProjectComplete/i.test(url)) {
            window.__picabookTraffic.lastSaveOk = resp.ok;
            window.__picabookTraffic.lastSaveStatus = resp.status;
            window.__picabookTraffic.lastSaveAt = Date.now();
          } else if (/ParseProject/i.test(url) && resp.ok) {
            window.__picabookTraffic.lastParseAt = Date.now();
          }
        } catch (e) {}
        return resp;
      };
    }
    window.__claudePicabookHooked = true;
  }

  let _localBridgeUrl = '';
  let _progressState = (() => {
    try {
      const raw = typeof localStorage !== 'undefined' && localStorage.getItem(PROGRESS_LS_KEY());
      if (raw) return JSON.parse(raw);
    } catch (e) {}
    return { project_id: openGuid(), updated_at: null, spreads: {} };
  })();
  let _pushedState = (() => {
    try {
      const raw = typeof localStorage !== 'undefined' && localStorage.getItem(PUSHED_LS_KEY());
      if (raw) return JSON.parse(raw);
    } catch (e) {}
    return { project_id: openGuid(), updated_at: null, spreads: {} };
  })();

  const persistProgress = async () => {
    _progressState.project_id = openGuid();
    _progressState.updated_at = new Date().toISOString();
    window.__picabookProgress = _progressState;
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.setItem(PROGRESS_LS_KEY(), JSON.stringify(_progressState));
      }
    } catch (e) {}
    if (_localBridgeUrl && typeof fetch === 'function') {
      try {
        await fetch(_localBridgeUrl.replace(/\/$/, '') + '/api/picabook/progress', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(_progressState),
        });
      } catch (e) {}
    }
  };

  const persistPushed = async () => {
    _pushedState.project_id = openGuid();
    _pushedState.updated_at = new Date().toISOString();
    window.__picabookPushed = _pushedState;
    try {
      if (typeof localStorage !== 'undefined') {
        localStorage.setItem(PUSHED_LS_KEY(), JSON.stringify(_pushedState));
      }
    } catch (e) {}
    if (_localBridgeUrl && typeof fetch === 'function') {
      try {
        await fetch(_localBridgeUrl.replace(/\/$/, '') + '/api/picabook/pushed', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(_pushedState),
        });
      } catch (e) {}
    }
  };

  const getThumbs = () =>
    [...document.querySelectorAll('#page-thumbnails page-thumbnail')].map((el, idx) => ({
      index: idx,
      label: (el.querySelector('h3')?.textContent || '').trim(),
      el,
    }));

  const isFabricCanvas = obj =>
    !!(obj && typeof obj.getObjects === 'function' && typeof obj.add === 'function' && typeof obj.renderAll === 'function');

  const findFabricCanvas = (areaEl, lower) => {
    const upper = areaEl.querySelector('canvas.upper-canvas');
    for (const node of [lower, upper, areaEl]) {
      if (!node) continue;
      if (isFabricCanvas(node.__canvas)) return node.__canvas;
      if (isFabricCanvas(node.fabric)) return node.fabric;
    }
    if (window.ng && typeof window.ng.getComponent === 'function') {
      try {
        const comp = window.ng.getComponent(areaEl);
        for (const k of ['canvas', '_canvas', 'fabricCanvas', 'fCanvas', 'stageCanvas']) {
          if (comp && isFabricCanvas(comp[k])) return comp[k];
        }
      } catch (e) {}
    }
    // Check Angular Ivy __ngContext__ entries for a Fabric canvas reference
    const ctx = areaEl.__ngContext__;
    if (Array.isArray(ctx)) {
      for (const item of ctx) {
        if (isFabricCanvas(item)) return item;
        if (item && typeof item === 'object') {
          for (const k of ['canvas', '_canvas', 'fabricCanvas']) {
            if (isFabricCanvas(item[k])) return item[k];
          }
        }
      }
    }
    return null;
  };

  const findAngularComponent = areaEl => {
    if (!areaEl) return null;
    if (window.ng && typeof window.ng.getComponent === 'function') {
      try { return window.ng.getComponent(areaEl); } catch (e) {}
    }
    return areaEl.__ngComponent || null;
  };

  const activeCanvasInfo = () => {
    const areas = [...document.querySelectorAll('pages-component')];
    for (let i = 0; i < areas.length; i++) {
      const lower = areas[i].querySelector('canvas.lower-canvas');
      if (!lower) continue;
      const rect = lower.getBoundingClientRect();
      if (rect.width > 20 && rect.height > 20) {
        const fabricCanvas = findFabricCanvas(areas[i], lower);
        const attrW = fabricCanvas && typeof fabricCanvas.getWidth === 'function'
          ? Number(fabricCanvas.getWidth())
          : Number(lower.getAttribute('width') || rect.width);
        const attrH = fabricCanvas && typeof fabricCanvas.getHeight === 'function'
          ? Number(fabricCanvas.getHeight())
          : Number(lower.getAttribute('height') || rect.height);
        return {
          editorIndex: i,
          domRect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height },
          canvasAttrW: attrW || rect.width,
          canvasAttrH: attrH || rect.height,
          exceededMargins: !!areas[i].querySelector('.exceededMarginsH, .exceededMarginsV'),
          smartToggleChecked: !!areas[i].querySelector('smartbook-component mat-slide-toggle.mat-checked'),
          fabricCanvas,
          ngComponent: findAngularComponent(areas[i]),
          areaEl: areas[i],
        };
      }
    }
    return null;
  };

  const spreadDimsCm = (sp, active) => {
    const L = window.__picabookLayout || {};
    if (sp && sp.w_cm && sp.h_cm) {
      return { wCm: Number(sp.w_cm), hCm: Number(sp.h_cm) };
    }
    const thumbs = getThumbs();
    const lbl = active ? (thumbs[active.editorIndex]?.label || '') : '';
    const single = /^עמוד\s+\d+$/.test(lbl);
    const pw = Number(L.page_w_cm || 29.0);
    const ph = Number(L.page_h_cm || 22.0);
    return { wCm: single ? pw : Number(L.spread_w_cm || pw * 2), hCm: ph };
  };

  const cmToCanvasPx = (xCm, yCm, wCm, hCm, sp, active) => {
    const { wCm: cw, hCm: ch } = spreadDimsCm(sp, active);
    const sx = active.canvasAttrW / cw;
    const sy = active.canvasAttrH / ch;
    return {
      left: Number(xCm) * sx,
      top: Number(yCm) * sy,
      width: Number(wCm) * sx,
      height: Number(hCm) * sy,
      sx,
      sy,
    };
  };

  const canvasObjToCm = (obj, sp, active) => {
    const { wCm: cw, hCm: ch } = spreadDimsCm(sp, active);
    const sx = active.canvasAttrW / cw;
    const sy = active.canvasAttrH / ch;
    const wPx = typeof obj.getScaledWidth === 'function'
      ? obj.getScaledWidth()
      : Number(obj.width || 0) * Number(obj.scaleX || 1);
    const hPx = typeof obj.getScaledHeight === 'function'
      ? obj.getScaledHeight()
      : Number(obj.height || 0) * Number(obj.scaleY || 1);
    return {
      x: round2(Number(obj.left || 0) / sx),
      y: round2(Number(obj.top || 0) / sy),
      w: round2(wPx / sx),
      h: round2(hPx / sy),
      angle: round2(Number(obj.angle || 0)),
    };
  };

  // Auto-dismiss Picabook save confirmation & 25-second auto-save countdown modals
  const dismissDialogs = () => {
    const dismissed = [];
    const dialogs = [
      ...document.querySelectorAll('mat-dialog-container, .cdk-overlay-pane, .modal, [role="dialog"]'),
    ];
    for (const dlg of dialogs) {
      const txt = (dlg.textContent || '').trim();
      if (!txt) continue;
      const isSaveSuccess = /הפרוייקט נשמר בהצלחה|saved successfully/i.test(txt);
      const isAutoSavePrompt = /ישמר בעוד\s*\d+\s*שניות|auto.?save/i.test(txt);
      if (!isSaveSuccess && !isAutoSavePrompt) continue;
      const btns = [...dlg.querySelectorAll('button, [role="button"]')];
      const okBtn = btns.find(b => /אישור|ok|סגור|המשך|close|dismiss/i.test((b.textContent || '').trim())) || btns[0];
      if (okBtn) {
        okBtn.click();
        dismissed.push(isSaveSuccess ? 'save_success' : 'autosave_25s');
      }
    }
    return dismissed;
  };

  const getImageCatalog = () => {
    const items = [];
    const raw = window.__picabookTraffic && window.__picabookTraffic.imageCatalog;
    const walk = node => {
      if (!node) return;
      if (Array.isArray(node)) {
        node.forEach(walk);
        return;
      }
      if (typeof node === 'object') {
        const fname = node.fileName || node.FileName || node.originalFileName || node.name || node.Name || '';
        const url = node.url || node.Url || node.src || node.imageUrl || node.fullUrl || node.thumbUrl || '';
        const id = node.id || node.Id || node.imageId || node.ImageId || '';
        if (fname || url) {
          items.push({ filename: String(fname), url: String(url), id: String(id), raw: node });
        }
        for (const k of ['images', 'Images', 'items', 'Items', 'data', 'Data', 'result', 'Result']) {
          if (node[k]) walk(node[k]);
        }
      }
    };
    walk(raw);
    // Also scan DOM photo gallery thumbnails as fallback
    document.querySelectorAll('[data-filename], img[data-name], .photo-thumb img, .images-list img').forEach(el => {
      const fn = el.getAttribute('data-filename') || el.getAttribute('data-name') || el.getAttribute('title') || el.getAttribute('alt') || '';
      const url = el.getAttribute('src') || el.getAttribute('data-src') || '';
      if (fn) items.push({ filename: fn, url, id: el.getAttribute('data-id') || '', el });
    });
    return items;
  };

  const matchPhotoInCatalog = (frameSpec, catalog) => {
    const target = String(frameSpec.filename || '').trim();
    if (!target) return null;
    const lower = target.toLowerCase();
    const stem = lower.replace(/\.[^.]+$/, '');
    const nMatch = lower.match(/_n(\d{3})/);
    return (
      catalog.find(c => c.filename.toLowerCase() === lower) ||
      catalog.find(c => c.filename.toLowerCase().endsWith('/' + lower) || c.filename.toLowerCase().endsWith('\\' + lower)) ||
      catalog.find(c => c.filename.toLowerCase().replace(/\.[^.]+$/, '') === stem) ||
      (nMatch && catalog.find(c => c.filename.toLowerCase().includes(nMatch[0]))) ||
      null
    );
  };

  const classifyFabricObject = obj => {
    if (!obj) return 'other';
    const meta = obj.__pbMeta || {};
    const type = String(obj.type || '').toLowerCase();
    if (meta.kind === 'qr' || obj.qrCodeText || type === 'qrcode' || type === 'qr') return 'qr';
    if (meta.kind === 'text' || type === 'textbox' || type === 'i-text' || type === 'itext' || type === 'text' || typeof obj.text === 'string') return 'text';
    if (meta.kind === 'frame' || type === 'image' || obj.imageId || obj.fileName) return 'frame';
    return 'other';
  };

  const readCanvasObjectsAsSnapshot = (sp, active) => {
    const canvas = active && active.fabricCanvas;
    const dims = spreadDimsCm(sp, active);
    const snap = {
      editor_index: sp ? sp.editor_index : (active ? active.editorIndex : -1),
      label: sp ? sp.label : '',
      w_cm: dims.wCm,
      h_cm: dims.hCm,
      bg_color: (canvas && typeof canvas.backgroundColor === 'string' && canvas.backgroundColor) ? canvas.backgroundColor : '#FFFFFF',
      frames: [],
      texts: [],
      qrs: [],
    };
    if (!canvas) return snap;
    const objs = canvas.getObjects() || [];
    objs.forEach((obj, zIndex) => {
      const kind = classifyFabricObject(obj);
      const box = canvasObjToCm(obj, sp, active);
      const meta = obj.__pbMeta || {};
      if (kind === 'frame') {
        snap.frames.push({
          n: Number(meta.n ?? obj.__pbPhotoN ?? 0),
          role: String(meta.role || 'photo'),
          filename: String(meta.filename || obj.fileName || obj.name || ''),
          bleed: !!meta.bleed,
          x: box.x,
          y: box.y,
          w: box.w,
          h: box.h,
          angle: box.angle,
          z: zIndex,
        });
      } else if (kind === 'text') {
        const ptScale = active.canvasAttrH / dims.hCm / (72 / 2.54);
        const sizePt = meta.size_pt && Math.abs((Number(obj.fontSize || 0) / Math.max(0.01, ptScale)) - meta.size_pt) < 0.4
          ? Number(meta.size_pt)
          : round2(Number(obj.fontSize || 0) / Math.max(0.01, ptScale));
        snap.texts.push({
          role: String(meta.role || 'text'),
          text: String(obj.text || '').trim(),
          font: String(obj.fontFamily || ''),
          size_pt: sizePt,
          color: String(obj.fill || ''),
          align: String(obj.textAlign || ''),
          dir: String(obj.direction || meta.dir || ''),
          x: box.x,
          y: box.y,
          w: box.w,
          h: box.h,
          angle: box.angle,
          z: zIndex,
        });
      } else if (kind === 'qr') {
        snap.qrs.push({
          video_n: meta.video_n ?? null,
          url: String(obj.qrCodeText || meta.url || ''),
          title_he: String(meta.title_he || ''),
          x: box.x,
          y: box.y,
          w: box.w,
          h: box.h,
          angle: box.angle,
          z: zIndex,
        });
      }
    });
    return snap;
  };

  const diffSnapshots = (pushed, live, tolCm = 0.15) => {
    const changes = [];
    if (!pushed) return { hasSnapshot: false, manually_edited: false, changes };

    const checkList = (kind, pList, lList, matchFn, extraFn) => {
      const usedLive = new Set();
      pList.forEach((pItem, idx) => {
        let li = lList.findIndex((cand, j) => !usedLive.has(j) && matchFn(pItem, cand));
        if (li < 0 && idx < lList.length && !usedLive.has(idx)) li = idx;
        if (li < 0) {
          changes.push({ kind, action: 'removed', item: pItem.filename || pItem.text || pItem.url || `#${idx}` });
          return;
        }
        usedLive.add(li);
        const lItem = lList[li];
        for (const f of ['x', 'y', 'w', 'h']) {
          const delta = round2(Math.abs(Number(pItem[f] || 0) - Number(lItem[f] || 0)));
          if (delta > tolCm) {
            changes.push({
              kind,
              action: (f === 'w' || f === 'h') ? 'resized' : 'moved',
              item: pItem.filename || pItem.text || pItem.url || `#${idx}`,
              field: f,
              pushed: pItem[f],
              live: lItem[f],
              deltaCm: delta,
            });
          }
        }
        const dAng = round2(Math.abs(Number(pItem.angle || 0) - Number(lItem.angle || 0)));
        if (dAng > 1.5) {
          changes.push({ kind, action: 'rotated', item: pItem.filename || pItem.text || `#${idx}`, field: 'angle', pushed: pItem.angle, live: lItem.angle });
        }
        if (extraFn) extraFn(pItem, lItem, idx);
      });
      lList.forEach((lItem, j) => {
        if (!usedLive.has(j)) {
          changes.push({ kind, action: 'added', item: lItem.filename || lItem.text || lItem.url || `#${j}` });
        }
      });
    };

    checkList(
      'frame',
      pushed.frames || [],
      live.frames || [],
      (a, b) => (a.filename && b.filename && a.filename === b.filename) || (a.n && b.n && a.n === b.n),
      (a, b) => {
        if (a.filename && b.filename && a.filename !== b.filename) {
          changes.push({ kind: 'frame', action: 'replaced', item: a.filename, pushed: a.filename, live: b.filename });
        }
      }
    );

    checkList(
      'text',
      pushed.texts || [],
      live.texts || [],
      (a, b) => (a.role && b.role && a.role === b.role && a.text === b.text) || (a.text && a.text === b.text),
      (a, b) => {
        if (String(a.text || '').trim() !== String(b.text || '').trim()) {
          changes.push({ kind: 'text', action: 'text_changed', item: a.role || 'text', pushed: a.text, live: b.text });
        }
        if (a.color && b.color && a.color.toLowerCase() !== b.color.toLowerCase()) {
          changes.push({ kind: 'text', action: 'color_changed', item: a.text, pushed: a.color, live: b.color });
        }
        if (a.size_pt && b.size_pt && Math.abs(Number(a.size_pt) - Number(b.size_pt)) > 0.8) {
          changes.push({ kind: 'text', action: 'size_changed', item: a.text, pushed: a.size_pt, live: b.size_pt });
        }
      }
    );

    checkList(
      'qr',
      pushed.qrs || [],
      live.qrs || [],
      (a, b) => (a.url && b.url && a.url === b.url) || (a.video_n && b.video_n && a.video_n === b.video_n),
      (a, b) => {
        if (String(a.url || '') !== String(b.url || '')) {
          changes.push({ kind: 'qr', action: 'qr_url_changed', item: a.title_he || 'QR', pushed: a.url, live: b.url });
        }
      }
    );

    return {
      hasSnapshot: true,
      manually_edited: changes.length > 0,
      changes,
    };
  };

  const createFabricFrame = async (f, px, matched, canvas, ngComp) => {
    const F = window.fabric;
    const imgUrl = (matched && matched.url) || f.file || '';
    const borderW = f.bleed ? 0 : Number(f.border_px ?? 2);
    const borderCol = f.border_color || '#FFFFFF';
    const meta = { kind: 'frame', n: f.n, role: f.role, filename: f.filename, bleed: !!f.bleed };

    if (F && F.Image) {
      let imgObj = null;
      if (typeof F.Image.fromURL === 'function' && imgUrl) {
        imgObj = await new Promise(resolve => {
          let done = false;
          const finish = o => { if (!done) { done = true; resolve(o || null); } };
          try {
            const ret = F.Image.fromURL(imgUrl, finish, { crossOrigin: 'anonymous' });
            if (ret && typeof ret.then === 'function') ret.then(finish, () => finish(null));
          } catch (e) {
            finish(null);
          }
          setTimeout(() => finish(null), 4000);
        });
      }
      if (!imgObj && typeof F.Image === 'function') {
        imgObj = new F.Image(null, { width: f.img_w || px.width, height: f.img_h || px.height });
      }
      if (imgObj) {
        const natW = Number(imgObj.width || f.img_w || px.width || 1);
        const natH = Number(imgObj.height || f.img_h || px.height || 1);
        imgObj.set({
          left: px.left,
          top: px.top,
          scaleX: px.width / natW,
          scaleY: px.height / natH,
          strokeWidth: borderW,
          stroke: borderW ? borderCol : null,
          originX: 'left',
          originY: 'top',
          name: f.filename,
          fileName: f.filename,
          imageId: matched ? matched.id : '',
          __pbMeta: meta,
          __pbPhotoN: f.n,
        });
        canvas.add(imgObj);
        return imgObj;
      }
    }
    if (ngComp && typeof ngComp.addImage === 'function') {
      const obj = await ngComp.addImage({
        filename: f.filename,
        url: imgUrl,
        imageId: matched ? matched.id : '',
        left: px.left,
        top: px.top,
        width: px.width,
        height: px.height,
        borderWidth: borderW,
        borderColor: borderCol,
      });
      if (obj) obj.__pbMeta = meta;
      return obj;
    }
    return null;
  };

  const createFabricText = (t, px, sp, active, canvas, ngComp) => {
    const F = window.fabric;
    const { hCm } = spreadDimsCm(sp, active);
    const ptToPx = (active.canvasAttrH / hCm) * (2.54 / 72);
    const fontSizePx = Math.max(8, round2(Number(t.size_pt || 14) * ptToPx));
    const shadow = t.shadow
      ? (F && F.Shadow
        ? new F.Shadow({ color: 'rgba(0,0,0,0.55)', blur: 6, offsetX: 1, offsetY: 2 })
        : { color: 'rgba(0,0,0,0.55)', blur: 6, offsetX: 1, offsetY: 2 })
      : null;
    const meta = {
      kind: 'text',
      role: t.role || 'page_title',
      size_pt: Number(t.size_pt || 14),
      dir: t.dir || 'rtl',
    };
    const opts = {
      left: px.left,
      top: px.top,
      width: px.width,
      height: px.height,
      fontFamily: t.font || 'Heebo Unicode',
      fontSize: fontSizePx,
      fontWeight: t.bold ? 'bold' : 'normal',
      fontStyle: t.italic ? 'italic' : 'normal',
      textAlign: t.align || (t.dir === 'ltr' ? 'left' : 'right'),
      direction: t.dir || 'rtl',
      fill: t.color || '#1F2328',
      backgroundColor: '',
      angle: Number(t.angle || 0),
      shadow,
      originX: 'left',
      originY: 'top',
      __pbMeta: meta,
    };

    if (F && (F.Textbox || F.IText || F.Text)) {
      const Ctor = F.Textbox || F.IText || F.Text;
      const tb = new Ctor(String(t.text || ''), opts);
      tb.__pbMeta = meta;
      canvas.add(tb);
      return tb;
    }
    if (ngComp && typeof ngComp.addText === 'function') {
      const obj = ngComp.addText(String(t.text || ''), opts);
      if (obj) obj.__pbMeta = meta;
      return obj;
    }
    return null;
  };

  const createFabricQR = (q, px, canvas, ngComp) => {
    const F = window.fabric;
    const meta = {
      kind: 'qr',
      video_n: q.video_n ?? null,
      url: String(q.url || ''),
      title_he: String(q.title_he || ''),
      z_layer: 'top',
    };
    const opts = {
      left: px.left,
      top: px.top,
      width: px.width,
      height: px.height,
      scaleX: 1,
      scaleY: 1,
      originX: 'left',
      originY: 'top',
      fill: '#FFFFFF',
      strokeWidth: 0,
      qrCodeText: String(q.url || ''),
      type: 'qrcode',
      __pbMeta: meta,
    };

    let qrObj = null;
    if (ngComp && typeof ngComp.addQRCode === 'function') {
      qrObj = ngComp.addQRCode(String(q.url || ''), opts);
    } else if (F && F.QRCode) {
      qrObj = new F.QRCode(opts);
      canvas.add(qrObj);
    } else if (F && F.Rect) {
      qrObj = new F.Rect(opts);
      qrObj.type = 'qrcode';
      qrObj.qrCodeText = String(q.url || '');
      canvas.add(qrObj);
    }
    if (qrObj) {
      qrObj.qrCodeText = String(q.url || '');
      qrObj.__pbMeta = meta;
      if (typeof qrObj.bringToFront === 'function') qrObj.bringToFront();
      else if (typeof canvas.bringToFront === 'function') canvas.bringToFront(qrObj);
    }
    return qrObj;
  };

  const verifySpreadPlacement = (sp, snap) => {
    const errors = [];
    const tol = 0.25;
    if (snap.frames.length !== (sp.frames || []).length) {
      errors.push(`frame count ${snap.frames.length} != expected ${(sp.frames || []).length}`);
    }
    if (snap.texts.length !== (sp.texts || []).length) {
      errors.push(`text count ${snap.texts.length} != expected ${(sp.texts || []).length}`);
    }
    if (snap.qrs.length !== (sp.qrs || []).length) {
      errors.push(`QR count ${snap.qrs.length} != expected ${(sp.qrs || []).length}`);
    }
    const maxFrameZ = snap.frames.reduce((mx, f) => Math.max(mx, f.z ?? -1), -1);
    (sp.qrs || []).forEach((eq, i) => {
      const lq = snap.qrs[i];
      if (!lq) return;
      if (String(lq.url || '') !== String(eq.url || '')) {
        errors.push(`QR[${i}] qrCodeText '${lq.url}' != '${eq.url}'`);
      }
      if ((lq.z ?? 0) < maxFrameZ) {
        errors.push(`QR[${i}] z-layer ${lq.z} is below top photo frame z=${maxFrameZ}`);
      }
      if (lq.x < -tol || lq.y < -tol || lq.x + lq.w > sp.w_cm + tol || lq.y + lq.h > sp.h_cm + tol) {
        errors.push(`QR[${i}] out of bounds (${lq.x},${lq.y} ${lq.w}x${lq.h})`);
      }
    });
    snap.frames.forEach((f, i) => {
      const bTol = f.bleed ? 0.6 : tol;
      if (f.x < -bTol || f.y < -bTol || f.x + f.w > sp.w_cm + bTol || f.y + f.h > sp.h_cm + bTol) {
        errors.push(`frame[${i}] (#${f.n}) out of bounds`);
      }
    });
    return { ok: errors.length === 0, errors };
  };

  const api = {
    setLocalBridgeUrl(url) {
      _localBridgeUrl = String(url || '').trim();
      return { ok: true, url: _localBridgeUrl };
    },

    loadLayout(layoutObj) {
      window.__picabookLayout = layoutObj;
      return { ok: true, spreads: (layoutObj && layoutObj.spreads && layoutObj.spreads.length) || 0 };
    },

    loadProgress(progressObj) {
      if (progressObj && typeof progressObj === 'object') {
        _progressState = {
          project_id: progressObj.project_id || openGuid(),
          updated_at: progressObj.updated_at || null,
          spreads: { ...(progressObj.spreads || {}) },
        };
        window.__picabookProgress = _progressState;
      }
      return { ok: true, entries: Object.keys(_progressState.spreads || {}).length };
    },

    exportProgress() {
      return JSON.parse(JSON.stringify(_progressState));
    },

    loadPushed(pushedObj) {
      if (pushedObj && typeof pushedObj === 'object') {
        _pushedState = {
          project_id: pushedObj.project_id || openGuid(),
          updated_at: pushedObj.updated_at || null,
          spreads: { ...(pushedObj.spreads || {}) },
        };
        window.__picabookPushed = _pushedState;
      }
      return { ok: true, spreads: Object.keys(_pushedState.spreads || {}).length };
    },

    exportPushed() {
      return JSON.parse(JSON.stringify(_pushedState));
    },

    async loader() {
      let inp = document.getElementById('__claude_pb_in');
      if (!inp) {
        inp = document.createElement('input');
        inp.type = 'file';
        inp.id = '__claude_pb_in';
        inp.setAttribute('aria-label', 'claude picabook layout loader');
        inp.style.cssText = 'position:fixed;left:280px;top:52px;width:220px;height:30px;z-index:2147483647';
        inp.addEventListener('change', async () => {
          window.__picabookLayout = JSON.parse(await inp.files[0].text());
          inp.remove();
        });
        document.body.appendChild(inp);
      }
      return 'Feed ready/picabook_layout.json to input[aria-label="claude picabook layout loader"]';
    },

    dismissDialogs,

    inspect() {
      const thumbs = getThumbs();
      const active = activeCanvasInfo();
      const projectOpenId = openGuid();
      const lowResWarnings = document.querySelectorAll('img[src*="warning_final_lr"], img[src*="warning_final_vr"]').length;
      return {
        projectSelected: projectOpenId !== 'default',
        projectId: projectOpenId,
        spreadCount: thumbs.length,
        labels: thumbs.map(t => `${t.index}: ${t.label}`),
        active: active
          ? {
              editorIndex: active.editorIndex,
              label: thumbs[active.editorIndex]?.label || '',
              domRect: active.domRect,
              exceededMargins: active.exceededMargins,
              smartToggleChecked: active.smartToggleChecked,
              hasFabricRef: !!active.fabricCanvas,
              objectCount: active.fabricCanvas ? (active.fabricCanvas.getObjects() || []).length : null,
            }
          : null,
        lowResWarnings,
        layoutLoaded: !!(window.__picabookLayout && window.__picabookLayout.spreads),
        pushedSnapshotCount: Object.keys(_pushedState.spreads || {}).length,
        progressCount: Object.keys(_progressState.spreads || {}).length,
        traffic: {
          lastSaveOk: window.__picabookTraffic.lastSaveOk,
          lastSaveAt: window.__picabookTraffic.lastSaveAt,
          hasImageCatalog: !!window.__picabookTraffic.imageCatalog,
        },
      };
    },

    async waitForCanvasReady(editorIndex, timeoutMs = 4000) {
      const deadline = Date.now() + timeoutMs;
      while (Date.now() < deadline) {
        dismissDialogs();
        const active = activeCanvasInfo();
        if (active && (editorIndex === undefined || editorIndex === null || active.editorIndex === editorIndex)) {
          return active;
        }
        await sleep(80);
      }
      return activeCanvasInfo();
    },

    async goTo(labelOrIndex, { waitMs = 350 } = {}) {
      dismissDialogs();
      const thumbs = getThumbs();
      const target =
        typeof labelOrIndex === 'number'
          ? thumbs[labelOrIndex]
          : thumbs.find(t => t.label === String(labelOrIndex).trim());
      if (!target) return { ok: false, error: `Spread not found: ${labelOrIndex}` };
      const clickEl = target.el.querySelector('.pageThumb') || target.el;
      if (typeof clickEl.scrollIntoView === 'function') {
        clickEl.scrollIntoView({ block: 'nearest', inline: 'center' });
      }
      clickEl.click();
      if (waitMs > 0) await sleep(waitMs);
      await this.waitForCanvasReady(target.index, 2500);
      return { ok: true, index: target.index, label: target.label, active: this.inspect().active };
    },

    disableSmartBook() {
      const active = activeCanvasInfo();
      if (!active) return { ok: false, error: 'No active spread canvas' };
      const toggle = active.areaEl.querySelector('smartbook-component mat-slide-toggle.mat-checked label')
        || active.areaEl.querySelector('smartbook-component mat-slide-toggle.mat-checked input');
      if (toggle) toggle.click();
      return { ok: true, wasChecked: !!toggle };
    },

    cmToScreen(xCm, yCm, wCm = 0, hCm = 0) {
      const active = activeCanvasInfo();
      if (!active) return null;
      const { wCm: canvasWcm, hCm: canvasHcm } = spreadDimsCm(null, active);
      const sx = active.domRect.width / canvasWcm;
      const sy = active.domRect.height / canvasHcm;
      return {
        screenX: Math.round(active.domRect.x + xCm * sx),
        screenY: Math.round(active.domRect.y + yCm * sy),
        screenW: Math.round(wCm * sx),
        screenH: Math.round(hCm * sy),
        centerX: Math.round(active.domRect.x + (xCm + wCm / 2) * sx),
        centerY: Math.round(active.domRect.y + (yCm + hCm / 2) * sy),
      };
    },

    planFor(labelOrIndex) {
      const L = window.__picabookLayout;
      if (!L || !L.spreads) return { error: 'Load ready/picabook_layout.json first' };
      const sp =
        typeof labelOrIndex === 'number'
          ? L.spreads.find(s => s.editor_index === labelOrIndex)
          : L.spreads.find(s => s.label === String(labelOrIndex).trim());
      if (!sp) return { error: `Spread ${labelOrIndex} not in picabook_layout.json` };
      return sp;
    },

    async readSpreadObjects(editorIndex, { navigate = false } = {}) {
      if (navigate && editorIndex !== undefined && editorIndex !== null) {
        const nav = await this.goTo(editorIndex);
        if (!nav.ok) return { ok: false, error: nav.error };
      }
      const active = activeCanvasInfo();
      if (!active) return { ok: false, error: 'No active spread canvas' };
      const idx = editorIndex !== undefined && editorIndex !== null ? editorIndex : active.editorIndex;
      const sp = this.planFor(idx);
      const snap = readCanvasObjectsAsSnapshot(sp && !sp.error ? sp : null, active);
      return { ok: true, editorIndex: idx, snapshot: snap };
    },

    async diffSpread(editorIndex, { tolCm = 0.15, navigate = true } = {}) {
      const sp = this.planFor(editorIndex);
      const key = String(editorIndex);
      const pushed = (_pushedState.spreads && _pushedState.spreads[key]) || null;
      if (navigate) {
        const nav = await this.goTo(editorIndex);
        if (!nav.ok) return { ok: false, editorIndex, error: nav.error, manually_edited: false };
      }
      const active = activeCanvasInfo();
      if (!active || !active.fabricCanvas) {
        return {
          ok: false,
          editorIndex,
          label: sp && !sp.error ? sp.label : '',
          hasSnapshot: !!pushed,
          manually_edited: false,
          error: 'No live Fabric.js canvas available on active spread',
          changes: [],
        };
      }
      const live = readCanvasObjectsAsSnapshot(sp && !sp.error ? sp : null, active);
      const diff = diffSnapshots(pushed, live, tolCm);
      return {
        ok: true,
        editorIndex,
        label: (sp && !sp.error ? sp.label : '') || live.label || '',
        hasSnapshot: diff.hasSnapshot,
        manually_edited: diff.manually_edited,
        changes: diff.changes,
        pushedCounts: pushed
          ? { frames: (pushed.frames || []).length, texts: (pushed.texts || []).length, qrs: (pushed.qrs || []).length }
          : null,
        liveCounts: { frames: live.frames.length, texts: live.texts.length, qrs: live.qrs.length },
      };
    },

    async diffAll({ only = null, tolCm = 0.15 } = {}) {
      const L = window.__picabookLayout;
      const allIndices = only
        ? only.map(x => (typeof x === 'number' ? x : this.planFor(x).editor_index)).filter(x => typeof x === 'number')
        : (L && L.spreads
          ? L.spreads.map(s => s.editor_index)
          : Object.keys(_pushedState.spreads || {}).map(Number));
      const manuallyEdited = [];
      const clean = [];
      const noSnapshot = [];
      const details = [];
      for (const idx of allIndices) {
        const res = await this.diffSpread(idx, { tolCm, navigate: true });
        details.push(res);
        if (!res.hasSnapshot) noSnapshot.push(idx);
        else if (res.manually_edited) manuallyEdited.push(idx);
        else clean.push(idx);
      }
      return {
        ok: true,
        spreadsChecked: allIndices.length,
        manuallyEdited,
        clean,
        noSnapshot,
        details,
      };
    },

    async applySpread(editorIndex, opts = {}) {
      const {
        force = false,
        clearExisting = true,
        verify = true,
        dryRun = false,
        tolCm = 0.15,
      } = opts || {};

      const sp = this.planFor(editorIndex);
      if (!sp || sp.error) {
        return { ok: false, editorIndex, error: (sp && sp.error) || `Spread ${editorIndex} not found` };
      }

      const nav = await this.goTo(sp.editor_index);
      if (!nav.ok) return { ok: false, editorIndex: sp.editor_index, label: sp.label, error: nav.error };

      const active = await this.waitForCanvasReady(sp.editor_index, 3000);
      if (!active || !active.fabricCanvas) {
        return { ok: false, editorIndex: sp.editor_index, label: sp.label, error: 'Fabric canvas not ready' };
      }

      // Section 6: Preserve manual edits made directly in Picabook unless force=true
      if (!force && _pushedState.spreads && _pushedState.spreads[String(sp.editor_index)]) {
        const diff = await this.diffSpread(sp.editor_index, { tolCm, navigate: false });
        if (diff.manually_edited) {
          return {
            ok: true,
            skipped: true,
            reason: 'manually_edited',
            editorIndex: sp.editor_index,
            label: sp.label,
            diff,
          };
        }
      }

      this.disableSmartBook();
      const canvas = active.fabricCanvas;
      const ngComp = active.ngComponent;
      const catalog = getImageCatalog();
      const missingPhotos = [];

      if (dryRun) {
        (sp.frames || []).forEach(f => {
          if (f.filename && !matchPhotoInCatalog(f, catalog)) missingPhotos.push(f.filename);
        });
        return { ok: true, dryRun: true, editorIndex: sp.editor_index, label: sp.label, missingPhotos };
      }

      if (clearExisting) {
        if (typeof canvas.clear === 'function') {
          canvas.clear();
        } else {
          const existing = [...(canvas.getObjects() || [])];
          existing.forEach(o => { if (typeof canvas.remove === 'function') canvas.remove(o); });
        }
      }

      if (sp.bg_color) {
        if (typeof canvas.setBackgroundColor === 'function') {
          canvas.setBackgroundColor(sp.bg_color, () => {});
        } else {
          canvas.backgroundColor = sp.bg_color;
        }
      }

      // 1. Place photo frames in order (bleed/background frames first)
      const placedFrames = [];
      for (const f of (sp.frames || [])) {
        const matched = matchPhotoInCatalog(f, catalog);
        if (f.filename && !matched && !f.file) {
          missingPhotos.push(f.filename);
        }
        const px = cmToCanvasPx(f.x, f.y, f.w, f.h, sp, active);
        const obj = await createFabricFrame(f, px, matched, canvas, ngComp);
        if (obj) placedFrames.push(obj);
      }

      // 2. Create native editable Heebo Unicode text boxes (non-qr captions first, then qr_captions on top)
      const placedTexts = [];
      const nonQrTexts = (sp.texts || []).filter(t => t.role !== 'qr_caption');
      const qrCapTexts = (sp.texts || []).filter(t => t.role === 'qr_caption');
      for (const t of nonQrTexts) {
        const px = cmToCanvasPx(t.x, t.y, t.w, t.h, sp, active);
        const obj = createFabricText(t, px, sp, active, canvas, ngComp);
        if (obj) placedTexts.push(obj);
      }

      // 3. Create native vector QR Code elements on top z-layer + paired qr_caption text boxes
      const placedQrs = [];
      for (const q of (sp.qrs || [])) {
        const px = cmToCanvasPx(q.x, q.y, q.w, q.h, sp, active);
        const obj = createFabricQR(q, px, canvas, ngComp);
        if (obj) placedQrs.push(obj);
      }
      for (const t of qrCapTexts) {
        const px = cmToCanvasPx(t.x, t.y, t.w, t.h, sp, active);
        const obj = createFabricText(t, px, sp, active, canvas, ngComp);
        if (obj) {
          if (typeof obj.bringToFront === 'function') obj.bringToFront();
          placedTexts.push(obj);
        }
      }
      // Ensure QRs stay strictly on top z-layer
      placedQrs.forEach(qObj => {
        if (typeof qObj.bringToFront === 'function') qObj.bringToFront();
        else if (typeof canvas.bringToFront === 'function') canvas.bringToFront(qObj);
      });

      if (typeof canvas.requestRenderAll === 'function') canvas.requestRenderAll();
      else canvas.renderAll();

      const snapshot = readCanvasObjectsAsSnapshot(sp, active);
      snapshot.pushed_at = new Date().toISOString();
      const verification = verify ? verifySpreadPlacement(sp, snapshot) : { ok: true, errors: [] };

      if (verification.ok) {
        _pushedState.spreads[String(sp.editor_index)] = snapshot;
        await persistPushed();
      }

      return {
        ok: verification.ok,
        skipped: false,
        editorIndex: sp.editor_index,
        label: sp.label,
        placed: {
          frames: placedFrames.length,
          texts: placedTexts.length,
          qrs: placedQrs.length,
        },
        missingPhotos,
        verification,
        snapshot,
      };
    },

    async save({ timeoutMs = 25000 } = {}) {
      const startAt = Date.now();
      const dismissedDialogs = dismissDialogs();
      const prevSaveAt = window.__picabookTraffic.lastSaveAt || 0;
      window.__picabookTraffic.lastSaveOk = null;

      // Trigger save via Angular handler, Save button click, or Ctrl+S shortcut
      let triggered = false;
      const active = activeCanvasInfo();
      if (active && active.ngComponent && typeof active.ngComponent.saveProject === 'function') {
        active.ngComponent.saveProject();
        triggered = true;
      }
      if (!triggered) {
        const saveBtn = [...document.querySelectorAll('button, [role="button"], .icon_save, [mattooltip]')].find(el =>
          /שמירה|save/i.test((el.textContent || '') + ' ' + (el.getAttribute('mattooltip') || '') + ' ' + (el.getAttribute('title') || ''))
        );
        if (saveBtn) {
          saveBtn.click();
          triggered = true;
        }
      }
      if (!triggered) {
        const ev = new KeyboardEvent('keydown', { key: 's', code: 'KeyS', ctrlKey: true, bubbles: true, cancelable: true });
        document.dispatchEvent(ev);
      }

      const deadline = Date.now() + timeoutMs;
      let ok = false;
      while (Date.now() < deadline) {
        const d = dismissDialogs();
        if (d.length) {
          dismissedDialogs.push(...d);
          if (d.includes('save_success')) {
            ok = true;
            break;
          }
        }
        if ((window.__picabookTraffic.lastSaveAt || 0) > prevSaveAt) {
          ok = window.__picabookTraffic.lastSaveOk === true;
          await sleep(120);
          dismissedDialogs.push(...dismissDialogs());
          break;
        }
        await sleep(100);
      }

      return {
        ok,
        status: window.__picabookTraffic.lastSaveStatus,
        elapsedMs: Date.now() - startAt,
        dismissedDialogs,
      };
    },

    async applyAll(opts = {}) {
      const {
        only = null,
        skip = null,
        saveEvery = 3,
        resume = true,
        force = false,
        tolCm = 0.15,
        onProgress = null,
      } = opts || {};

      const L = window.__picabookLayout;
      if (!L || !Array.isArray(L.spreads)) {
        return { ok: false, error: 'Load ready/picabook_layout.json first' };
      }

      const onlySet = only ? new Set(only.map(x => String(x))) : null;
      const skipSet = skip ? new Set(skip.map(x => String(x))) : new Set();

      const targets = L.spreads.filter(sp => {
        const idStr = String(sp.editor_index);
        if (onlySet && !onlySet.has(idStr) && !onlySet.has(sp.label)) return false;
        if (skipSet.has(idStr) || skipSet.has(sp.label)) return false;
        return true;
      });

      const completed = [];
      const skippedManual = [];
      const alreadyDone = [];
      const failed = [];
      const results = [];
      let sinceLastSave = 0;
      let saves = 0;

      for (const sp of targets) {
        const key = String(sp.editor_index);
        const prev = _progressState.spreads && _progressState.spreads[key];
        if (resume && !force && prev && prev.status === 'done') {
          alreadyDone.push(sp.editor_index);
          continue;
        }

        const res = await this.applySpread(sp.editor_index, { force, tolCm });
        results.push(res);

        if (res.skipped && res.reason === 'manually_edited') {
          skippedManual.push(sp.editor_index);
          _progressState.spreads[key] = {
            editor_index: sp.editor_index,
            label: sp.label,
            status: 'skipped_manual',
            updated_at: new Date().toISOString(),
            changes: (res.diff && res.diff.changes) || [],
          };
        } else if (res.ok) {
          completed.push(sp.editor_index);
          sinceLastSave += 1;
          _progressState.spreads[key] = {
            editor_index: sp.editor_index,
            label: sp.label,
            status: 'done',
            updated_at: new Date().toISOString(),
            placed: res.placed,
          };
        } else {
          failed.push({ editorIndex: sp.editor_index, label: sp.label, error: res.error || (res.verification && res.verification.errors) });
          _progressState.spreads[key] = {
            editor_index: sp.editor_index,
            label: sp.label,
            status: 'error',
            updated_at: new Date().toISOString(),
            error: res.error || (res.verification && res.verification.errors),
          };
        }

        await persistProgress();
        if (typeof onProgress === 'function') {
          try { onProgress({ spread: sp, result: res, completed: completed.length, total: targets.length }); } catch (e) {}
        }

        if (saveEvery > 0 && sinceLastSave >= saveEvery) {
          const sRes = await this.save();
          if (sRes.ok) saves += 1;
          sinceLastSave = 0;
        }
      }

      if (sinceLastSave > 0) {
        const sRes = await this.save();
        if (sRes.ok) saves += 1;
      }

      return {
        ok: failed.length === 0,
        total: targets.length,
        completed,
        skippedManual,
        alreadyDone,
        failed,
        saves,
        results,
        progress: this.exportProgress(),
        pushed: this.exportPushed(),
      };
    },

    // Section 6: Surgical QR-only patch helper (never touches photos or manual layouts!)
    async patchQRs({ sizeCm = null, yCm = null, xCm = null, only = null, skip = null, saveEvery = 5, updateSnapshot = true } = {}) {
      const L = window.__picabookLayout || {};
      const spreadsList = L.spreads || [];
      const onlySet = only ? new Set(only.map(x => String(x))) : null;
      const skipSet = skip ? new Set(skip.map(x => String(x))) : new Set();
      const candidateIndices = (only
        ? spreadsList.filter(s => onlySet.has(String(s.editor_index)) || onlySet.has(s.label))
        : spreadsList.filter(s => (s.qrs && s.qrs.length) || (_pushedState.spreads[String(s.editor_index)]?.qrs?.length)))
        .filter(s => !skipSet.has(String(s.editor_index)) && !skipSet.has(s.label))
        .map(s => s.editor_index);

      const patchedSpreads = [];
      const details = [];
      let qrCount = 0;
      let sinceSave = 0;

      for (const idx of candidateIndices) {
        const sp = this.planFor(idx);
        const nav = await this.goTo(idx);
        if (!nav.ok) continue;
        const active = await this.waitForCanvasReady(idx, 2000);
        if (!active || !active.fabricCanvas) continue;
        const canvas = active.fabricCanvas;
        const dims = spreadDimsCm(sp && !sp.error ? sp : null, active);
        const sx = active.canvasAttrW / dims.wCm;
        const sy = active.canvasAttrH / dims.hCm;
        const objs = canvas.getObjects() || [];
        const qrObjs = objs.filter(o => classifyFabricObject(o) === 'qr');
        const capObjs = objs.filter(o => classifyFabricObject(o) === 'text' && ((o.__pbMeta && o.__pbMeta.role === 'qr_caption') || false));
        if (!qrObjs.length) continue;

        let spreadChanged = 0;
        for (const qObj of qrObjs) {
          const oldBox = canvasObjToCm(qObj, sp && !sp.error ? sp : null, active);
          const newW = sizeCm !== null ? Number(sizeCm) : oldBox.w;
          const newH = sizeCm !== null ? Number(sizeCm) : oldBox.h;
          const newY = yCm !== null ? Number(yCm) : oldBox.y;
          const newX = xCm !== null ? Number(xCm) : oldBox.x;
          const dy = newY - oldBox.y;
          const dw = newW - oldBox.w;

          const baseW = Number(qObj.width || (oldBox.w * sx) || 1);
          const baseH = Number(qObj.height || (oldBox.h * sy) || 1);
          qObj.set({
            left: newX * sx,
            top: newY * sy,
            scaleX: (newW * sx) / baseW,
            scaleY: (newH * sy) / baseH,
          });
          if (typeof qObj.setCoords === 'function') qObj.setCoords();
          if (typeof qObj.bringToFront === 'function') qObj.bringToFront();

          // Shift paired qr_caption vertically with the QR (and nudge horizontally if QR grew rightwards)
          const pairedCap = capObjs.find(c => {
            const cb = canvasObjToCm(c, sp && !sp.error ? sp : null, active);
            return Math.abs((cb.y + cb.h / 2) - (oldBox.y + oldBox.h / 2)) < 2.2 && Math.abs(cb.x - oldBox.x) < 9.0;
          });
          if (pairedCap) {
            const cb = canvasObjToCm(pairedCap, sp && !sp.error ? sp : null, active);
            const capNewY = round2(cb.y + dy + (newH - oldBox.h) / 2);
            const capNewX = (cb.x >= oldBox.x + oldBox.w - 0.2) ? round2(cb.x + dw + (newX - oldBox.x)) : round2(cb.x + (newX - oldBox.x));
            pairedCap.set({ left: capNewX * sx, top: capNewY * sy });
            if (typeof pairedCap.setCoords === 'function') pairedCap.setCoords();
          }

          spreadChanged += 1;
          qrCount += 1;
        }

        if (spreadChanged > 0) {
          if (typeof canvas.requestRenderAll === 'function') canvas.requestRenderAll();
          else canvas.renderAll();
          patchedSpreads.push(idx);
          details.push({ editorIndex: idx, label: sp && !sp.error ? sp.label : '', qrsPatched: spreadChanged });
          if (updateSnapshot && _pushedState.spreads && _pushedState.spreads[String(idx)]) {
            const fresh = readCanvasObjectsAsSnapshot(sp && !sp.error ? sp : null, active);
            _pushedState.spreads[String(idx)].qrs = fresh.qrs;
            // Update only qr_caption entries in snapshot so any manual photo/title diffs stay intact
            const nonCap = (_pushedState.spreads[String(idx)].texts || []).filter(t => t.role !== 'qr_caption');
            const newCaps = fresh.texts.filter(t => t.role === 'qr_caption');
            _pushedState.spreads[String(idx)].texts = [...nonCap, ...newCaps];
            await persistPushed();
          }
          sinceSave += 1;
          if (saveEvery > 0 && sinceSave >= saveEvery) {
            await this.save();
            sinceSave = 0;
          }
        }
      }

      if (sinceSave > 0) await this.save();
      return { ok: true, patchedSpreads, qrCount, details };
    },

    // Section 6: Surgical margin-only patch helper (adjusts photo frames into target safe margins without wiping layouts!)
    async patchMargins({ topCm = null, bottomCm = null, leftCm = null, rightCm = null, insetCm = null, only = null, skip = null, saveEvery = 5, updateSnapshot = true } = {}) {
      const L = window.__picabookLayout || {};
      const spreadsList = L.spreads || [];
      const onlySet = only ? new Set(only.map(x => String(x))) : null;
      const skipSet = skip ? new Set(skip.map(x => String(x))) : new Set();
      const targets = spreadsList
        .filter(s => s.kind !== 'cover')
        .filter(s => !onlySet || onlySet.has(String(s.editor_index)) || onlySet.has(s.label))
        .filter(s => !skipSet.has(String(s.editor_index)) && !skipSet.has(s.label));

      const patchedSpreads = [];
      const details = [];
      let adjustedFrames = 0;
      let sinceSave = 0;

      for (const sp of targets) {
        const nav = await this.goTo(sp.editor_index);
        if (!nav.ok) continue;
        const active = await this.waitForCanvasReady(sp.editor_index, 2000);
        if (!active || !active.fabricCanvas) continue;
        const canvas = active.fabricCanvas;
        const dims = spreadDimsCm(sp, active);
        const sx = active.canvasAttrW / dims.wCm;
        const sy = active.canvasAttrH / dims.hCm;

        const minL = leftCm !== null ? Number(leftCm) : (insetCm !== null ? Number(insetCm) : 0);
        const minR = rightCm !== null ? Number(rightCm) : (insetCm !== null ? Number(insetCm) : 0);
        const minT = topCm !== null ? Number(topCm) : (insetCm !== null ? Number(insetCm) : 0);
        const minB = bottomCm !== null ? Number(bottomCm) : (insetCm !== null ? Number(insetCm) : 0);
        const maxRight = dims.wCm - minR;
        const maxBottom = dims.hCm - minB;

        const objs = (canvas.getObjects() || []).filter(o => classifyFabricObject(o) === 'frame' && !(o.__pbMeta && o.__pbMeta.bleed));
        if (!objs.length) continue;

        let touched = 0;
        const touchedKeys = new Set();
        for (const fObj of objs) {
          const b = canvasObjToCm(fObj, sp, active);
          let nx = b.x, ny = b.y, nw = b.w, nh = b.h;
          if (minL > 0 && nx < minL) {
            const shift = minL - nx;
            nx = minL;
            nw = Math.max(2.0, nw - shift);
          }
          if (minR > 0 && nx + nw > maxRight) {
            nw = Math.max(2.0, maxRight - nx);
          }
          if (minT > 0 && ny < minT) {
            const shift = minT - ny;
            ny = minT;
            nh = Math.max(2.0, nh - shift);
          }
          if (minB > 0 && ny + nh > maxBottom) {
            nh = Math.max(2.0, maxBottom - ny);
          }
          // Preserve aspect ratio cleanly while keeping inside adjusted box
          const origAr = b.w / Math.max(0.01, b.h);
          if (nw / Math.max(0.01, nh) > origAr) {
            const fitW = nh * origAr;
            nx += (nw - fitW) / 2;
            nw = fitW;
          } else {
            const fitH = nw / origAr;
            ny += (nh - fitH) / 2;
            nh = fitH;
          }
          if (Math.abs(nx - b.x) > 0.02 || Math.abs(ny - b.y) > 0.02 || Math.abs(nw - b.w) > 0.02 || Math.abs(nh - b.h) > 0.02) {
            const baseW = Number(fObj.width || (b.w * sx) || 1);
            const baseH = Number(fObj.height || (b.h * sy) || 1);
            fObj.set({
              left: nx * sx,
              top: ny * sy,
              scaleX: (nw * sx) / baseW,
              scaleY: (nh * sy) / baseH,
            });
            if (typeof fObj.setCoords === 'function') fObj.setCoords();
            touched += 1;
            adjustedFrames += 1;
            const mk = (fObj.__pbMeta && fObj.__pbMeta.filename) || fObj.fileName || fObj.name || '';
            if (mk) touchedKeys.add(mk);
          }
        }

        if (touched > 0) {
          if (typeof canvas.requestRenderAll === 'function') canvas.requestRenderAll();
          else canvas.renderAll();
          patchedSpreads.push(sp.editor_index);
          details.push({ editorIndex: sp.editor_index, label: sp.label, framesAdjusted: touched });
          if (updateSnapshot && _pushedState.spreads && _pushedState.spreads[String(sp.editor_index)]) {
            const fresh = readCanvasObjectsAsSnapshot(sp, active);
            const prevFrames = _pushedState.spreads[String(sp.editor_index)].frames || [];
            _pushedState.spreads[String(sp.editor_index)].frames = prevFrames.map(pf => {
              if (!touchedKeys.has(pf.filename)) return pf;
              const match = fresh.frames.find(ff => ff.filename === pf.filename);
              return match || pf;
            });
            await persistPushed();
          }
          sinceSave += 1;
          if (saveEvery > 0 && sinceSave >= saveEvery) {
            await this.save();
            sinceSave = 0;
          }
        }
      }

      if (sinceSave > 0) await this.save();
      return { ok: true, patchedSpreads, adjustedFrames, details };
    },

    async check() {
      const thumbs = getThumbs();
      const issues = {
        spreadCountMismatch: null,
        exceededMargins: [],
        lowResIcons: [],
        smartBookStillOn: [],
        manuallyEditedSpreads: [],
      };
      const L = window.__picabookLayout;
      if (L && L.total_editor_spreads && thumbs.length !== L.total_editor_spreads) {
        issues.spreadCountMismatch = { editor: thumbs.length, plan: L.total_editor_spreads };
      }
      for (const t of thumbs) {
        (t.el.querySelector('.pageThumb') || t.el).click();
        await sleep(220);
        dismissDialogs();
        const active = activeCanvasInfo();
        if (!active) continue;
        if (active.exceededMargins) issues.exceededMargins.push(t.label);
        if (active.smartToggleChecked) issues.smartBookStillOn.push(t.label);
        const warns = active.areaEl.querySelectorAll('img[src*="warning_final_lr"], img[src*="warning_final_vr"]').length;
        if (warns > 0) issues.lowResIcons.push([t.label, warns]);
        if (_pushedState.spreads && _pushedState.spreads[String(t.index)] && active.fabricCanvas) {
          const sp = this.planFor(t.index);
          const live = readCanvasObjectsAsSnapshot(sp && !sp.error ? sp : null, active);
          const diff = diffSnapshots(_pushedState.spreads[String(t.index)], live, 0.15);
          if (diff.manually_edited) issues.manuallyEditedSpreads.push([t.index, t.label, diff.changes.length]);
        }
      }
      return { spreadsChecked: thumbs.length, issues };
    },
  };

  return api;
})();
'claudePicabook ready';
