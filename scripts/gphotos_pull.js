/**
 * Google Photos signed-in date-range & Partner Sharing extractor (Phase 2).
 *
 * Run inside a signed-in https://photos.google.com tab (via Antigravity /browser,
 * Chrome DevTools MCP evaluate_script, or Chrome Console) — no Google Drive folders
 * or manual album creation needed!
 *
 * Supports:
 *   1. Single-account pull with Partner Sharing (auto-saved in library OR un-saved feed via e9T5je)
 *   2. Two signed-in library pulls (e.g. your account + your wife's account -> sources/me.json + sources/wife.json)
 *      merged & deduplicated by fetch_album.py --sources ... (keeps higher-res original + union of ★ stars)
 *   3. Favorites-only pull to attach Google Photos ★ stars to an existing shared-album fetch
 *
 * Example usage (in browser console or evaluate_script):
 *   const res = await gphotosPull.pullDateRange({
 *     startDate: '2026-07-10',
 *     endDate: '2026-07-24',
 *     accountLabel: 'me',        // e.g. 'me' or 'wife'
 *     includePartner: false,     // true if pulling un-saved Partner Sharing feed too
 *     includeFavorites: true,    // cross-check EzkLib Favorites so no ★ is ever missed
 *   });
 *   gphotosPull.downloadJson(res, 'me.json');
 */
(() => {
  'use strict';

  const DELAY_MS = 280;
  const MAX_RETRIES = 3;
  const DAY_MS = 86400 * 1000;

  const sleep = ms => new Promise(r => setTimeout(r, ms));

  function getWiz() {
    const W = window.WIZ_global_data;
    if (!W || !W.SNlM0e || !W.FdrFJe || !W.cfb2h) {
      throw new Error('WIZ_global_data not found — open https://photos.google.com while signed in.');
    }
    const m = location.pathname.match(/^\/u\/(\d+)/);
    const uPrefix = m ? `/u/${m[1]}` : '';
    return {
      at: W.SNlM0e,
      fsid: W.FdrFJe,
      bl: W.cfb2h,
      gaiaId: W.S06Grb || '',
      accountEmail: W.oPEP7c || '',
      uPrefix,
    };
  }

  async function rpc(rpcid, payload) {
    const wiz = getWiz();
    const wrapped = [[[rpcid, JSON.stringify(payload), null, 'generic']]];
    const body =
      'f.req=' + encodeURIComponent(JSON.stringify(wrapped)) +
      '&at=' + encodeURIComponent(wiz.at) + '&';
    const qs = new URLSearchParams({
      rpcids: rpcid,
      'source-path': location.pathname || '/',
      'f.sid': wiz.fsid,
      bl: wiz.bl,
      hl: 'en',
      _reqid: String(Math.floor(Math.random() * 900000 + 100000)),
      rt: 'c',
    });
    const url = `${wiz.uPrefix}/_/PhotosUi/data/batchexecute?${qs.toString()}`;

    let lastErr = null;
    for (let attempt = 1; attempt <= MAX_RETRIES; attempt++) {
      try {
        const resp = await fetch(url, {
          method: 'POST',
          credentials: 'include',
          headers: { 'content-type': 'application/x-www-form-urlencoded;charset=UTF-8' },
          body,
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status} ${resp.statusText}`);
        const text = await resp.text();
        const line = text.split('\n').find(l => l.includes('wrb.fr'));
        if (!line) throw new Error('No wrb.fr envelope in response (check sign-in)');
        const env = JSON.parse(line)?.[0];
        if (!Array.isArray(env) || env[2] == null || env[2] === '') {
          const code = Array.isArray(env?.[5]) ? env[5][0] : env?.[5];
          throw new Error(`Empty payload for ${rpcid}${code != null ? ' (code ' + code + ')' : ''}`);
        }
        return JSON.parse(env[2]);
      } catch (err) {
        lastErr = err;
        if (attempt < MAX_RETRIES) await sleep(1000 * attempt);
      }
    }
    throw new Error(`RPC ${rpcid} failed after ${MAX_RETRIES} attempts: ${lastErr?.message || lastErr}`);
  }

  function findExtDict(x) {
    if (!Array.isArray(x)) return {};
    for (let i = x.length - 1; i >= 0; i--) {
      const v = x[i];
      if (v && typeof v === 'object' && !Array.isArray(v)) return v;
    }
    return {};
  }

  function parseGeo(ext) {
    const g = ext?.['129168200']?.[1];
    if (!Array.isArray(g)) return null;
    const coords = Array.isArray(g[0]) && g[0].length >= 2 ? g[0] : null;
    let lat = null;
    let lng = null;
    if (coords && typeof coords[0] === 'number' && typeof coords[1] === 'number') {
      const scale = Math.abs(coords[0]) > 90 || Math.abs(coords[1]) > 180 ? 1e7 : 1;
      lat = +(coords[0] / scale).toFixed(5);
      lng = +(coords[1] / scale).toFixed(5);
    }
    const name = g?.[4]?.[0]?.[1]?.[0]?.[0] || '';
    if (lat == null && !name) return null;
    return { lat, lng, name };
  }

  function localDateStr(ts, tz) {
    if (!ts) return '';
    return new Date(Number(ts) + Number(tz || 0)).toISOString().slice(0, 10);
  }

  function parseItem(x, { account, source, uPrefix }) {
    if (!Array.isArray(x) || !x[0] || !Array.isArray(x[1]) || !x[1][0]) return null;
    const ext = findExtDict(x);
    const vid = ext['76647426'];
    const isVideo = Boolean(vid);
    const durMs = isVideo && Array.isArray(vid) && typeof vid[0] === 'number' ? vid[0] : 0;
    const videoUrl = isVideo && Array.isArray(vid) && Array.isArray(vid[13]) ? (vid[13][0] || '') : '';
    const isOwned = !(Array.isArray(x[7]) && x[7].some(s => Array.isArray(s) && s.includes(27)));
    const fileSize = Array.isArray(x[1]?.[9]) && typeof x[1][9][0] === 'number' ? x[1][9][0] : 0;
    const geo = parseGeo(ext);
    const ts = Number(x[2] || 0);
    const tz = Number(x[4] || 0);
    const gpStarred = Boolean(ext['163238866']?.[0]);

    return {
      id: String(x[0]),
      dedup_key: x[3] ? String(x[3]) : '',
      url: String(x[1][0]),
      w: Number(x[1][1] || 0),
      h: Number(x[1][2] || 0),
      file_size: fileSize,
      ts,
      tz,
      creation_ts: Number(x[5] || 0),
      local_date: localDateStr(ts, tz),
      is_video: isVideo,
      video_dur_s: durMs ? Math.round(durMs / 100) / 10 : 0,
      video_url: videoUrl,
      is_live_photo: Boolean(ext['146008172']),
      gp_starred: gpStarred,
      is_owned: isOwned,
      is_archived: Boolean(x[13]),
      partner_saved: source === 'library' && !isOwned,
      account: account || (source === 'partner_sharing' ? 'partner' : 'me'),
      source: source || 'library',
      description: ext['396644657']?.[0] || '',
      ...(geo ? { geo } : {}),
      share_url: `https://photos.google.com${uPrefix}/photo/${x[0]}`,
    };
  }

  function detectPartnerActorId() {
    const m = location.pathname.match(/\/sharing\/([A-Za-z0-9_-]{10,})/);
    if (m) return m[1];
    const links = [...document.querySelectorAll('a[href*="/sharing/"]')];
    for (const a of links) {
      const lm = (a.getAttribute('href') || '').match(/\/sharing\/([A-Za-z0-9_-]{10,})/);
      if (lm) return lm[1];
    }
    return '';
  }

  async function pullFavorites({ startDate = '', endDate = '', maxPages = 30 } = {}) {
    const wiz = getWiz();
    const startMs = startDate ? Date.parse(startDate + 'T00:00:00Z') - 2 * DAY_MS : 0;
    const endMs = endDate ? Date.parse(endDate + 'T23:59:59Z') + 2 * DAY_MS : Infinity;
    const starredIds = new Set();
    const starredDedupKeys = new Set();
    const matched = [];
    let pageId = null;

    for (let p = 0; p < maxPages; p++) {
      const data = await rpc('EzkLib', ['Favorites', [[5, '8', 0, 9]], pageId]);
      const raw = Array.isArray(data?.[0]) ? data[0] : [];
      if (!raw.length) break;
      let oldestTs = Infinity;
      for (const x of raw) {
        const item = parseItem(x, { account: wiz.accountEmail || 'me', source: 'favorites', uPrefix: wiz.uPrefix });
        if (!item) continue;
        item.gp_starred = true;
        if (item.ts && item.ts < oldestTs) oldestTs = item.ts;
        const inRange = (!startDate || item.local_date >= startDate) && (!endDate || item.local_date <= endDate);
        const nearRange = (!startMs || item.ts >= startMs) && (item.ts <= endMs);
        if (inRange || (!startDate && !endDate)) {
          starredIds.add(item.id);
          if (item.dedup_key) starredDedupKeys.add(item.dedup_key);
          matched.push(item);
        } else if (nearRange) {
          starredIds.add(item.id);
          if (item.dedup_key) starredDedupKeys.add(item.dedup_key);
        }
      }
      pageId = data?.[1] || null;
      if (!pageId || (startMs && oldestTs < startMs)) break;
      await sleep(DELAY_MS);
    }
    return {
      schema_version: 2,
      kind: 'gphotos_favorites',
      pulled_at: new Date().toISOString(),
      account_email: wiz.accountEmail,
      start_date: startDate,
      end_date: endDate,
      starred_ids: [...starredIds],
      starred_dedup_keys: [...starredDedupKeys],
      items: matched,
    };
  }

  async function pullPartner({
    startDate,
    endDate,
    partnerActorId = '',
    accountLabel = 'partner',
    maxPages = 80,
  } = {}) {
    if (!startDate || !endDate) throw new Error('startDate and endDate (YYYY-MM-DD) are required');
    const wiz = getWiz();
    const actorId = partnerActorId || detectPartnerActorId();
    if (!actorId) {
      throw new Error(
        'partnerActorId not found — open https://photos.google.com/sharing and click your partner feed first, or pass partnerActorId.'
      );
    }
    const stopBeforeMs = Date.parse(startDate + 'T00:00:00Z') - 2 * DAY_MS;
    const collected = [];
    let pageId = null;

    for (let p = 0; p < maxPages; p++) {
      const data = await rpc('e9T5je', [pageId, null, [null, [[[2, 1]]], [actorId], [null, wiz.gaiaId || null], 1]]);
      const nextPageId = data?.[0] || null;
      const raw = Array.isArray(data?.[1]) ? data[1] : [];
      if (!raw.length) break;
      let oldestTs = Infinity;
      for (const x of raw) {
        const item = parseItem(x, { account: accountLabel, source: 'partner_sharing', uPrefix: wiz.uPrefix });
        if (!item) continue;
        if (item.ts && item.ts < oldestTs) oldestTs = item.ts;
        if (item.local_date >= startDate && item.local_date <= endDate) {
          collected.push(item);
        }
      }
      if (!nextPageId || oldestTs < stopBeforeMs) break;
      pageId = nextPageId;
      await sleep(DELAY_MS);
    }
    return collected;
  }

  const OBVIOUS_NON_CAMERA_RE = /(?:^|[/\\])(?:(?:IMG|VID|PTT|AUD)-\d{8}-WA\d+|WhatsApp\s+(?:Image|Video|Audio)|(?:PHOTO|VIDEO)-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}|Screenshot|Screen[\s_-]?Shot|Screen[\s_-]?Recording|RPReplay_|צילום[\s_-]?מסך|FB_IMG_|FB_VID_|IG_|received_\d+|Messenger_|telegram|Snaptik|ssstik|GIPHY|tenor)/i;
  const UUID_FILENAME_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(?:jpe?g|png|webp|mp4|mov)$/i;

  function parseFdcGeo(d0) {
    const coords = (Array.isArray(d0?.[9]?.[0]) && d0[9][0].length >= 2)
      ? d0[9][0]
      : (Array.isArray(d0?.[13]?.[0]) && d0[13][0].length >= 2 ? d0[13][0] : null);
    let lat = null;
    let lng = null;
    if (coords && typeof coords[0] === 'number' && typeof coords[1] === 'number') {
      const scale = Math.abs(coords[0]) > 90 || Math.abs(coords[1]) > 180 ? 1e7 : 1;
      lat = +(coords[0] / scale).toFixed(5);
      lng = +(coords[1] / scale).toFixed(5);
    }
    const name = d0?.[13]?.[2]?.[0]?.[1]?.[0]?.[0] || '';
    if (lat == null && !name) return null;
    return { lat, lng, name };
  }

  function extractCameraModel(camInfo) {
    if (!Array.isArray(camInfo)) return '';
    const parts = [];
    const walk = node => {
      if (typeof node === 'string' && node.trim() && parts.length < 3) {
        parts.push(node.trim());
      } else if (Array.isArray(node)) {
        for (const sub of node) walk(sub);
      }
    };
    walk(camInfo);
    return [...new Set(parts)].join(' ').trim();
  }

  /**
   * Batch-fetch original filenames & file sizes via EWgK9e (up to 200 items per RPC).
   * Lets fetch_album.py instantly spot WhatsApp (IMG-YYYYMMDD-WA####, WhatsApp Image, etc.),
   * screenshots, and social-media downloads without per-item network calls.
   */
  async function enrichFilenamesBatch(items, { batchSize = 200 } = {}) {
    const byId = new Map(items.map(i => [i.id, i]));
    const keys = items.map(i => i.id);
    let enriched = 0;
    const mask = [
      null, null, null, null, null, null, null, null, null, null, null, null,
      null, null, null, null, null, null, null, null, null, null, null, null,
      [], null, null, null, null, null, null, null, null, null, null, [],
    ];
    for (let i = 0; i < keys.length; i += batchSize) {
      const slice = keys.slice(i, i + batchSize);
      const payload = [[[slice.map(id => [id])], [mask]]];
      try {
        const data = await rpc('EWgK9e', payload);
        const rows = Array.isArray(data?.[0]?.[1]) ? data[0][1] : [];
        for (const row of rows) {
          const item = byId.get(String(row?.[0] || ''));
          if (!item || !Array.isArray(row?.[1])) continue;
          const info = row[1];
          if (info[3] && typeof info[3] === 'string') {
            item.filename = info[3];
            enriched++;
          }
          if (!item.description && info[2] && typeof info[2] === 'string') {
            item.description = info[2];
          }
          if (!item.file_size && typeof info[9] === 'number' && info[9] > 0) {
            item.file_size = info[9];
          }
        }
      } catch (err) {
        console.warn('[gphotosPull] EWgK9e batch filename lookup skipped:', err?.message || err);
        break;
      }
      if (i + batchSize < keys.length) await sleep(DELAY_MS);
    }
    return enriched;
  }

  /**
   * Run targeted fDcn4b item-info lookups ONLY on borderline no-GPS items (e.g., iPhone
   * WhatsApp photos saved as generic IMG_####.JPG or UUIDs with stripped camera EXIF, or
   * no-GPS videos) so real camera photos keep camera_model/GPS while stripped downloads are flagged.
   */
  async function enrichExifForSuspects(items, { maxChecks = 120, concurrency = 3 } = {}) {
    const sourceMap = { 1: 'mobile', 2: 'web', 3: 'shared', 4: 'partner_shared', 7: 'drive', 8: 'pc', 11: 'gmail' };
    const osMap = { 1: 'android', 3: 'ios' };

    const suspects = items.filter(it => {
      if (it.source !== 'library' || it.is_owned === false) return false;
      const fn = String(it.filename || '');
      if (fn && OBVIOUS_NON_CAMERA_RE.test(fn)) return false; // already classified by filename
      const hasGeo = Boolean(it.geo && it.geo.lat != null);
      if (hasGeo) return false;
      if (it.is_live_photo) return false;
      const longEdge = Math.max(Number(it.w || 0), Number(it.h || 0));
      if (it.is_video) {
        return longEdge <= 1920; // recover GPS or verify compressed videos
      }
      const smallRes = longEdge > 0 && longEdge <= 2200;
      const smallBytes = Number(it.file_size || 0) > 0 && Number(it.file_size || 0) <= 950_000;
      const uuidName = Boolean(fn && UUID_FILENAME_RE.test(fn));
      const pngShot = /\.png$/i.test(fn);
      return smallRes || smallBytes || uuidName || pngShot || !fn;
    }).slice(0, maxChecks);

    if (!suspects.length) return 0;
    let done = 0;
    let cursor = 0;

    async function worker() {
      while (cursor < suspects.length) {
        const it = suspects[cursor++];
        try {
          const data = await rpc('fDcn4b', [it.id, 1, null, null, 1]);
          const d0 = Array.isArray(data?.[0]) ? data[0] : null;
          if (d0) {
            it.exif_checked = true;
            if (!it.filename && typeof d0[2] === 'string' && d0[2]) it.filename = d0[2];
            const camRaw = d0[23];
            const camModel = extractCameraModel(camRaw);
            const hasCam = Boolean(
              camModel || (Array.isArray(camRaw) && camRaw.some(v => v != null && v !== '' && !(Array.isArray(v) && !v.length)))
            );
            it.has_camera_exif = hasCam;
            if (camModel) it.camera_model = camModel;
            if (!it.geo || it.geo.lat == null) {
              const g = parseFdcGeo(d0);
              if (g) it.geo = g;
            }
            const srcCode = d0?.[27]?.[0];
            const osCode = d0?.[27]?.[1]?.[2];
            if (srcCode && sourceMap[srcCode]) it.upload_source = sourceMap[srcCode];
            if (osCode && osMap[osCode]) it.upload_os = osMap[osCode];
            done++;
          }
        } catch (err) {
          // Non-fatal: leave exif_checked unset for this item
          console.warn(`[gphotosPull] fDcn4b skipped for ${it.id}:`, err?.message || err);
        }
        await sleep(160);
      }
    }

    const workers = [];
    for (let k = 0; k < Math.min(concurrency, suspects.length); k++) workers.push(worker());
    await Promise.all(workers);
    return done;
  }

  async function pullDateRange({
    startDate,
    endDate,
    accountLabel = 'me',
    includeArchive = false,
    includePartner = false,
    partnerActorId = '',
    partnerLabel = 'partner',
    includeFavorites = true,
    enrichFilenames = true,
    enrichExif = true,
    maxExifChecks = 120,
    maxPages = 120,
    onProgress = null,
  } = {}) {
    if (!startDate || !endDate) {
      throw new Error('startDate and endDate (YYYY-MM-DD) are required, e.g. { startDate: "2026-07-10", endDate: "2026-07-24" }');
    }
    const wiz = getWiz();
    const endCursorMs = Date.parse(endDate + 'T23:59:59Z') + 2 * DAY_MS;
    const stopBeforeMs = Date.parse(startDate + 'T00:00:00Z') - 2 * DAY_MS;
    const sourceCode = includeArchive ? 3 : 1;

    const byId = new Map();
    let pageId = null;
    let cursorMs = endCursorMs;

    for (let p = 0; p < maxPages; p++) {
      const data = await rpc('lcxiM', [pageId, cursorMs, 500, null, 1, sourceCode]);
      const raw = Array.isArray(data?.[0]) ? data[0] : [];
      const nextPageId = data?.[1] || null;
      const lastItemTs = Number(data?.[2] || 0);
      if (!raw.length) break;

      let oldestTs = lastItemTs || Infinity;
      for (const x of raw) {
        const item = parseItem(x, { account: accountLabel, source: 'library', uPrefix: wiz.uPrefix });
        if (!item) continue;
        if (item.ts && item.ts < oldestTs) oldestTs = item.ts;
        if (item.local_date >= startDate && item.local_date <= endDate) {
          byId.set(item.id, item);
        }
      }
      if (typeof onProgress === 'function') {
        onProgress({ page: p + 1, collected: byId.size, oldestDate: oldestTs < Infinity ? new Date(oldestTs).toISOString().slice(0, 10) : '' });
      }
      if (!nextPageId || oldestTs < stopBeforeMs) break;
      pageId = nextPageId;
      cursorMs = null; // pagination uses pageId after the first timestamp-seeded page
      await sleep(DELAY_MS);
    }

    let partnerCount = 0;
    if (includePartner) {
      const partnerItems = await pullPartner({ startDate, endDate, partnerActorId, accountLabel: partnerLabel });
      for (const pi of partnerItems) {
        if (!byId.has(pi.id)) {
          byId.set(pi.id, pi);
          partnerCount++;
        }
      }
    }

    // Cross-check Google Photos Favorites so every starred item in the date range has gp_starred=true
    let favMatched = 0;
    if (includeFavorites) {
      try {
        const favs = await pullFavorites({ startDate, endDate });
        const favIds = new Set(favs.starred_ids);
        const favDedup = new Set(favs.starred_dedup_keys);
        for (const item of byId.values()) {
          if (favIds.has(item.id) || (item.dedup_key && favDedup.has(item.dedup_key))) {
            item.gp_starred = true;
            favMatched++;
          }
        }
      } catch (err) {
        console.warn('[gphotosPull] Favorites cross-check skipped:', err?.message || err);
      }
    }

    const items = [...byId.values()].sort((a, b) => a.ts - b.ts);

    // Enrich filenames (EWgK9e batch) + camera EXIF/GPS on borderline no-GPS items (fDcn4b)
    // so fetch_album.py can quarantine unrelated WhatsApp forwards, screenshots, and off-trip items.
    let filenamesEnriched = 0;
    if (enrichFilenames && items.length) {
      filenamesEnriched = await enrichFilenamesBatch(items);
    }
    let exifChecked = 0;
    if (enrichExif && items.length && maxExifChecks > 0) {
      exifChecked = await enrichExifForSuspects(items, { maxChecks: maxExifChecks });
    }

    const nVideos = items.filter(i => i.is_video).length;
    const nStarred = items.filter(i => i.gp_starred).length;
    const nGeo = items.filter(i => i.geo && i.geo.lat != null).length;

    const result = {
      schema_version: 2,
      kind: 'gphotos_date_range',
      pulled_at: new Date().toISOString(),
      account: accountLabel,
      account_email: wiz.accountEmail,
      start_date: startDate,
      end_date: endDate,
      include_archive: includeArchive,
      include_partner: includePartner,
      counts: {
        total: items.length,
        photos: items.length - nVideos,
        videos: nVideos,
        gp_starred: nStarred,
        partner_added: partnerCount,
        with_geo: nGeo,
        with_filename: filenamesEnriched,
        exif_checked: exifChecked,
        favorites_verified: favMatched,
      },
      items,
    };
    window.__gphotosLastPull = result;
    console.log(
      `[gphotosPull] ${accountLabel} (${startDate}..${endDate}): ${items.length} items (${items.length - nVideos} photos, ${nVideos} videos, ${nStarred} ★ starred, ${nGeo} with GPS, ${filenamesEnriched} filenames, ${exifChecked} EXIF checks)`
    );
    return result;
  }

  function downloadJson(data, filename = '') {
    const obj = data || window.__gphotosLastPull;
    if (!obj) throw new Error('No export data — run gphotosPull.pullDateRange(...) first.');
    const name = filename || `${obj.account || 'gphotos'}_${obj.start_date || 'export'}_${obj.end_date || ''}.json`;
    const blob = new Blob([JSON.stringify(obj, null, 1)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      URL.revokeObjectURL(a.href);
      a.remove();
    }, 1000);
    return name;
  }

  window.gphotosPull = {
    pullDateRange,
    pullPartner,
    pullFavorites,
    enrichFilenamesBatch,
    enrichExifForSuspects,
    downloadJson,
    detectPartnerActorId,
  };
  console.log('[gphotosPull] Ready. Call await gphotosPull.pullDateRange({ startDate: "YYYY-MM-DD", endDate: "YYYY-MM-DD", accountLabel: "me" })');
})();
