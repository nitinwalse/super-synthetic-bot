/* =====================================================================================
   📒 SUPER SYNTHETIC — LIVE TRADE JOURNAL  (Google Sheet + Apps Script)   SS1.0
   AWS EC2 वरचा Flattrade bot प्रत्येक order / trade / status इथे Web App ने पाठवतो.
   Tabs : 🏠 DASHBOARD · 📒 TRADES · 🧾 ORDERS · 📅 DAILY · 📆 MONTHLY · 📈 YEARLY ·
          🔥 HEATMAP · 📉 EQUITY · ⚙️ SETTINGS · 📋 LOG · 📖 MANUAL
   Prefix : ss   (सगळे globals ss / SS ने सुरू)
   ===================================================================================== */

var SS_VERSION = 'SS1.1';

var SS_T = {
  DASH: '🏠 DASHBOARD', TR: '📒 TRADES', OR: '🧾 ORDERS', DAY: '📅 DAILY', MON: '📆 MONTHLY',
  YR: '📈 YEARLY', HM: '🔥 HEATMAP', EQ: '📉 EQUITY', SET: '⚙️ SETTINGS', LOG: '📋 LOG', MAN: '📖 MANUAL'
};

// 🎨 Palette — "Saffron Night" (या sheet ची नवी)
var SS_C = {
  BG: '#1a1033', CARD: '#2a1b4d', CARD2: '#3a2768', ACC: '#ff9f1c', GOLD: '#ffd166', GOOD: '#2ec4b6',
  BAD: '#ff4d6d', TXT: '#f8f9fa', MUTE: '#b8b3c9', EDIT: '#fff9c4', HDR: '#2d1b69', HDR2: '#4a2c8f',
  G_LIGHT: '#c8f7e8', R_LIGHT: '#ffd6dd', GREY: '#eceff1'
};
var SS_FONT = 'Lexend', SS_MR = 'Yatra One';
var SS_RS = '₹#,##,##0';
var SS_RS2 = '₹#,##,##0.00';

var SS_TR_COLS = [
  ['trade_no', 'Trade No'], ['status', 'Status'], ['side', 'Side'], ['entry_time', 'Entry Time'], ['exit_time', 'Exit Time'],
  ['entry_reason', 'Entry कारण'], ['exit_reason', 'Exit कारण'], ['expiry', 'Expiry'], ['strike', 'Strike'],
  ['spot_entry', 'Spot Entry'], ['spot_exit', 'Spot Exit'], ['spot_points', 'Spot Points'],
  ['ce_tsym', 'CE Symbol'], ['ce_side', 'CE B/S'], ['ce_entry', 'CE Entry'], ['ce_exit', 'CE Exit'],
  ['pe_tsym', 'PE Symbol'], ['pe_side', 'PE B/S'], ['pe_entry', 'PE Entry'], ['pe_exit', 'PE Exit'],
  ['lots', 'Lots'], ['qty', 'Qty'], ['gross', 'Gross ₹'], ['charges', 'Charges ₹'], ['net', 'Net ₹'], ['mode', 'Mode']
];
var SS_OR_COLS = [['time', 'वेळ'], ['trade_no', 'Trade No'], ['action', 'Action'], ['tsym', 'Symbol'], ['bs', 'B/S'], ['qty', 'Qty'],
  ['limit', 'Limit ₹'], ['avg', 'Fill ₹'], ['order_no', 'Order No'], ['status', 'Status'], ['tries', 'Chase'], ['mode', 'Mode'], ['remark', 'Remark']];
var SS_DAY_COLS = [['date', 'तारीख'], ['realized', 'Realized ₹'], ['open_mtm', 'Open MTM ₹'], ['day_total', 'दिवस एकूण ₹'],
  ['month_real', 'महिना Realized ₹'], ['position', 'Position'], ['cap_hit', 'Cap गाठला?']];

var SS_SETTINGS = [
  ['__H', '🔐 Bot जोडणी'],
  ['SECRET_KEY', '', 'Bot च्या .env मधला SHEET_SECRET_KEY हाच असला पाहिजे (setup वेळी आपोआप बनतो)'],
  ['__H', '💰 भांडवल / Equity'],
  ['START_CAPITAL', 300000, 'Equity curve कोणत्या भांडवलापासून मोजायचा (₹)'],
  ['MONTHLY_CAP', 0, '0 = cap नाही (पिवळा रंग बंद). Cap वापरला तर bot मधल्या CAP_AMT इतकाच ठेवा'],
  ['__H', '🧹 Tabs मर्यादा'],
  ['LOG_KEEP', 1500, '📋 LOG मध्ये किती ओळी ठेवायच्या'],
  ['ORDERS_KEEP', 6000, '🧾 ORDERS मध्ये किती ओळी ठेवायच्या'],
  ['__H', '🏷️ नाव'],
  ['STRATEGY_NAME', 'SUPER SYNTHETIC 15m', 'Dashboard वरचे नाव']
];

var SS_PANEL = ['🔄 Reports पुन्हा बनवा', '🩺 पूर्ण तपासणी', '🧪 Demo data टाका', '🧹 Demo data काढा', '🏗 सर्व tabs दुरुस्त करा'];

/* ================================================================ MENU */
function onOpen() {
  SpreadsheetApp.getUi().createMenu('🛠 Super Synthetic')
    .addItem('🏗 Setup / सर्व tabs दुरुस्त करा', 'ssSetup')
    .addItem('🔄 Reports पुन्हा बनवा', 'ssRebuildReports')
    .addItem('🩺 पूर्ण तपासणी', 'ssHealth')
    .addSeparator()
    .addItem('🧪 Demo data टाका (पाहण्यासाठी)', 'ssDemoAdd')
    .addItem('🧹 Demo data काढा', 'ssDemoRemove')
    .addToUi();
  try {
    var p = PropertiesService.getDocumentProperties();
    if (p.getProperty('SS_VER') !== SS_VERSION) { ssBuildDashboard_(); p.setProperty('SS_VER', SS_VERSION); }
  } catch (e) {}
}

/* ================================================================ WEB APP */
function doGet(e) {
  return ssOut_({ ok: true, app: 'Super Synthetic Journal', version: SS_VERSION, time: ssNow_() });
}

function doPost(e) {
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(28000);
    var body = JSON.parse(e.postData.contents);
    var cfg = ssCfg_();
    if (!cfg.SECRET_KEY || String(body.key) !== String(cfg.SECRET_KEY)) return ssOut_({ ok: false, err: 'bad key' });
    var d = body.data || {};
    switch (body.type) {
      case 'order': ssInsertTop_(SS_T.OR, SS_OR_COLS, d, cfg.ORDERS_KEEP); break;
      case 'trade_open': ssUpsertTrade_(d); ssBuildDashboard_(); break;
      case 'trade_close': ssUpsertTrade_(d); ssRebuildReports(); break;
      case 'status': ssWriteStatus_(d, body.ver); break;
      case 'daily':
        d.day_total = ssNum_(d.realized) + ssNum_(d.open_mtm);
        d.cap_hit = d.cap_hit ? 'होय' : 'नाही';
        ssUpsertByKey_(SS_T.DAY, SS_DAY_COLS, d, 'date');
        ssRebuildReports();
        break;
      case 'log': ssLog_(d.level || 'INFO', d.msg || '', d.time); break;
      default: return ssOut_({ ok: false, err: 'unknown type ' + body.type });
    }
    return ssOut_({ ok: true });
  } catch (err) {
    try { ssLog_('ERROR', 'doPost: ' + err); } catch (x) {}
    return ssOut_({ ok: false, err: String(err) });
  } finally {
    try { lock.releaseLock(); } catch (x) {}
  }
}

function ssOut_(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }

/* ================================================================ HELPERS */
function ssSS_() { return SpreadsheetApp.getActive(); }
function ssNow_() { return Utilities.formatDate(new Date(), 'Asia/Kolkata', 'yyyy-MM-dd HH:mm:ss'); }
function ssNum_(v) { var n = parseFloat(v); return isNaN(n) ? 0 : n; }
function ssSheet_(name) { var s = ssSS_().getSheetByName(name); if (!s) s = ssSS_().insertSheet(name); return s; }
function ssDate_(v) {
  if (v instanceof Date) return v;
  if (!v) return null;
  var m = String(v).match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2}))?)?/);
  if (!m) return null;
  return new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
}
function ssYmd_(d) { return Utilities.formatDate(d, 'Asia/Kolkata', 'yyyy-MM-dd'); }

function ssCfg_() {
  var s = ssSS_().getSheetByName(SS_T.SET), o = {};
  SS_SETTINGS.forEach(function (r) { if (r[0] !== '__H') o[r[0]] = r[1]; });
  if (!s) return o;
  var v = s.getRange(1, 1, Math.max(1, s.getLastRow()), 2).getValues();
  v.forEach(function (r) { if (r[0] && o.hasOwnProperty(r[0])) o[r[0]] = r[1]; });
  return o;
}

function ssStyleBase_(sh, tabColor) {
  sh.setHiddenGridlines(true);
  sh.getRange(1, 1, sh.getMaxRows(), sh.getMaxColumns()).setFontFamily(SS_FONT).setFontSize(11).setVerticalAlignment('middle');
  if (tabColor) sh.setTabColor(tabColor);
}

function ssTitle_(sh, text, cols, sub) {
  var r = sh.getRange(1, 1, 1, cols);
  r.breakApart(); r.merge().setValue(text).setBackground(SS_C.HDR).setFontColor(SS_C.GOLD)
    .setFontFamily(SS_MR).setFontSize(16).setHorizontalAlignment('center');
  sh.setRowHeight(1, 40);
  if (sub) {
    var r2 = sh.getRange(2, 1, 1, cols);
    r2.breakApart(); r2.merge().setValue(sub).setBackground(SS_C.HDR2).setFontColor(SS_C.TXT).setFontSize(10).setHorizontalAlignment('center');
  }
}

function ssHeaders_(sh, row, labels, bg) {
  sh.getRange(row, 1, 1, labels.length).setValues([labels]).setBackground(bg || SS_C.HDR2).setFontColor('#ffffff')
    .setFontWeight('bold').setHorizontalAlignment('center').setWrap(true);
  sh.setRowHeight(row, 34);
}

function ssLog_(level, msg, t) {
  var sh = ssSheet_(SS_T.LOG);
  if (sh.getLastRow() < 2) ssBuildLog_();
  sh.insertRowBefore(3);
  sh.getRange(3, 1, 1, 3).setValues([[t || ssNow_(), level, String(msg).slice(0, 1000)]]).setBackground(null)
    .setFontColor(level === 'ERROR' || level === 'HALT' ? '#c62828' : '#263238');
  var keep = ssNum_(ssCfg_().LOG_KEEP) || 1500;
  if (sh.getLastRow() > keep + 2) sh.deleteRows(keep + 3, sh.getLastRow() - keep - 2);
}

/* ================================================================ DATA WRITERS */
function ssRowFromMap_(cols, d) { return cols.map(function (c) { var v = d[c[0]]; return v === undefined || v === null ? '' : v; }); }

function ssInsertTop_(name, cols, d, keep) {
  var sh = ssSheet_(name);
  if (sh.getLastRow() < 2) ssBuildDataTabs_();
  sh.insertRowBefore(3);
  sh.getRange(3, 1, 1, cols.length).setValues([ssRowFromMap_(cols, d)]).setBackground(null).setFontColor('#263238').setFontWeight('normal');
  keep = ssNum_(keep) || 6000;
  if (sh.getLastRow() > keep + 2) sh.deleteRows(keep + 3, sh.getLastRow() - keep - 2);
}

function ssUpsertByKey_(name, cols, d, keyField) {
  var sh = ssSheet_(name);
  if (sh.getLastRow() < 2) ssBuildDataTabs_();
  var kIdx = cols.map(function (c) { return c[0]; }).indexOf(keyField);
  var last = sh.getLastRow(), row = -1;
  if (last >= 3) {
    var keys = sh.getRange(3, kIdx + 1, last - 2, 1).getDisplayValues();
    for (var i = 0; i < keys.length; i++) if (String(keys[i][0]) === String(d[keyField])) { row = i + 3; break; }
  }
  var vals = ssRowFromMap_(cols, d);
  if (row < 0) { sh.insertRowBefore(3); row = 3; }
  sh.getRange(row, 1, 1, cols.length).setValues([vals]).setBackground(null).setFontColor('#263238');
  return row;
}

function ssUpsertTrade_(d) {
  ['trade_no', 'strike', 'spot_entry', 'spot_exit', 'spot_points', 'ce_entry', 'ce_exit', 'pe_entry', 'pe_exit', 'lots', 'qty', 'gross', 'charges', 'net']
    .forEach(function (k) { if (d[k] !== '' && d[k] !== undefined && d[k] !== null && !isNaN(parseFloat(d[k]))) d[k] = parseFloat(d[k]); });
  var row = ssUpsertByKey_(SS_T.TR, SS_TR_COLS, d, 'trade_no');
  var sh = ssSheet_(SS_T.TR);
  var bg = d.status === 'OPEN' ? '#fff3cd' : (ssNum_(d.net) >= 0 ? SS_C.G_LIGHT : SS_C.R_LIGHT);
  sh.getRange(row, 1, 1, SS_TR_COLS.length).setBackground(bg);
}

function ssWriteStatus_(d, ver) {
  var sh = ssSS_().getSheetByName(SS_T.DASH);
  if (!sh) { ssBuildDashboard_(); sh = ssSS_().getSheetByName(SS_T.DASH); }
  var items = [['🕒 शेवटची तपासणी', d.time], ['📍 NIFTY Spot', d.spot], ['📈 Supertrend line', d.st_line], ['🚦 Trend', d.trend],
    ['📌 Position', d.position], ['🎯 Entry Spot', d.entry_spot], ['💹 Open MTM ₹', d.mtm], ['🧾 Legs LTP', d.legs],
    ['📅 या महिन्याचा Realized ₹', d.month_real], ['🏁 Monthly cap', d.cap], ['⚙️ Mode / Version', (d.mode || '') + ' · bot ' + (ver || d.version || '')],
    ['🛑 HALT', d.halt]];
  sh.getRange(14, 2, items.length, 2).setValues(items);
  var mtm = ssNum_(d.mtm);
  sh.getRange(20, 3).setFontColor(mtm >= 0 ? SS_C.GOOD : SS_C.BAD);
  sh.getRange(17, 3).setFontColor(String(d.trend).indexOf('UP') >= 0 ? SS_C.GOOD : SS_C.BAD);
  sh.getRange(25, 3).setFontColor(d.halt === 'YES' ? SS_C.BAD : SS_C.GOOD);
  PropertiesService.getDocumentProperties().setProperty('SS_LAST_STATUS', String(d.time));
}

/* ================================================================ SETUP */
function ssSetup() {
  var ss = ssSS_();
  ss.setSpreadsheetTimeZone('Asia/Kolkata');
  var steps = [ssBuildSettings_, ssBuildDataTabs_, ssBuildLog_, ssBuildDashboard_, ssRebuildReports, ssBuildManual_];
  var errs = [];
  steps.forEach(function (f) { try { f(); } catch (e) { errs.push(f.name + ': ' + e); } });
  var order = [SS_T.DASH, SS_T.TR, SS_T.MON, SS_T.YR, SS_T.HM, SS_T.EQ, SS_T.DAY, SS_T.OR, SS_T.SET, SS_T.LOG, SS_T.MAN];
  order.forEach(function (n, i) { var s = ss.getSheetByName(n); if (s) { ss.setActiveSheet(s); ss.moveActiveSheet(i + 1); } });
  ss.getSheets().forEach(function (s) { if (/^Sheet\d*$|^पत्रक\d*$/.test(s.getName()) && s.getLastRow() === 0) ss.deleteSheet(s); });
  ss.setActiveSheet(ss.getSheetByName(SS_T.DASH));
  var key = ssCfg_().SECRET_KEY;
  SpreadsheetApp.getUi().alert('✅ Setup पूर्ण ' + SS_VERSION + (errs.length ? '\n\n⚠️ ' + errs.join('\n') : '') +
    '\n\n🔐 SECRET_KEY = ' + key + '\n(हा bot च्या .env मध्ये SHEET_SECRET_KEY= मध्ये टाका)\n\n' +
    'पुढे : Deploy → New deployment → Web app → Execute as: Me, Who has access: Anyone → Deploy → /exec URL copy करा.');
}

function ssBuildSettings_() {
  var sh = ssSheet_(SS_T.SET);
  var old = {};
  if (sh.getLastRow() > 0) sh.getRange(1, 1, sh.getLastRow(), 2).getValues().forEach(function (r) { if (r[0]) old[r[0]] = r[1]; });
  sh.clear(); sh.getRange(1, 1, sh.getMaxRows(), 3).breakApart();
  ssStyleBase_(sh, SS_C.ACC);
  ssTitle_(sh, '⚙️ SETTINGS — KEY आधारित (VALUE फक्त पिवळ्या cell मध्ये बदला)', 3);
  ssHeaders_(sh, 2, ['KEY', 'VALUE', 'अर्थ']);
  var r = 3, colors = ['#1a237e', '#1b5e20', '#bf360c', '#4a148c'], ci = 0;
  SS_SETTINGS.forEach(function (row) {
    if (row[0] === '__H') {
      sh.getRange(r, 1, 1, 3).merge().setValue(row[1]).setBackground(colors[ci++ % colors.length]).setFontColor('#fff').setFontFamily(SS_MR);
    } else {
      var v = old.hasOwnProperty(row[0]) && old[row[0]] !== '' ? old[row[0]] : row[1];
      if (row[0] === 'SECRET_KEY' && !v) v = 'SS-' + Utilities.getUuid().replace(/-/g, '').slice(0, 16);
      sh.getRange(r, 1, 1, 3).setValues([[row[0], v, row[2]]]);
      sh.getRange(r, 2).setBackground(SS_C.EDIT).setFontWeight('bold');
      sh.getRange(r, 3).setFontFamily(SS_MR).setFontColor('#455a64');
    }
    sh.setRowHeight(r, 26); r++;
  });
  sh.setColumnWidth(1, 190); sh.setColumnWidth(2, 260); sh.setColumnWidth(3, 520);
  sh.setFrozenRows(2);
}

function ssBuildDataTabs_() {
  [[SS_T.TR, SS_TR_COLS, '📒 TRADES — प्रत्येक synthetic trade (नवीन वर) · हिरवा = नफा · लाल = तोटा · पिवळा = चालू', SS_C.GOOD],
   [SS_T.OR, SS_OR_COLS, '🧾 ORDERS — प्रत्येक leg चा order (Limit, fill, chase) · नवीन वर', '#118ab2'],
   [SS_T.DAY, SS_DAY_COLS, '📅 DAILY — रोजचा Realized + EOD Open MTM', '#7b2cbf']].forEach(function (t) {
    var sh = ssSheet_(t[0]);
    if (sh.getLastRow() >= 2 && sh.getRange(2, 1).getValue() === t[1][0][1]) { ssStyleBase_(sh, t[3]); return; }
    var keepData = sh.getLastRow() >= 3 ? sh.getRange(3, 1, sh.getLastRow() - 2, sh.getLastColumn()).getValues() : null;
    sh.clear();
    ssStyleBase_(sh, t[3]);
    ssTitle_(sh, t[2], t[1].length);
    ssHeaders_(sh, 2, t[1].map(function (c) { return c[1]; }));
    if (keepData && keepData[0].length === t[1].length) sh.getRange(3, 1, keepData.length, keepData[0].length).setValues(keepData);
    sh.setFrozenRows(2);
  });
  var tr = ssSheet_(SS_T.TR);
  [4, 5, 8].forEach(function (c) { tr.getRange(3, c, tr.getMaxRows() - 2, 1).setNumberFormat('@'); });      // वेळ text च राहू दे
  [[10, 12], [15, 16], [19, 20]].forEach(function (p) { tr.getRange(3, p[0], tr.getMaxRows() - 2, p[1] - p[0] + 1).setNumberFormat('#,##0.00'); });
  tr.getRange(3, 23, tr.getMaxRows() - 2, 3).setNumberFormat(SS_RS);
  tr.setColumnWidth(6, 150); tr.setColumnWidth(7, 150); tr.setColumnWidth(13, 190); tr.setColumnWidth(17, 190);
  tr.setColumnWidths(4, 2, 150);
  var dy = ssSheet_(SS_T.DAY);
  dy.getRange(3, 1, dy.getMaxRows() - 2, 1).setNumberFormat('@');
  dy.getRange(3, 2, dy.getMaxRows() - 2, 4).setNumberFormat(SS_RS);
  var od = ssSheet_(SS_T.OR);
  od.getRange(3, 1, od.getMaxRows() - 2, 1).setNumberFormat('@');
  od.setColumnWidth(1, 150); od.setColumnWidth(4, 190); od.setColumnWidth(13, 260);
}

function ssBuildLog_() {
  var sh = ssSheet_(SS_T.LOG);
  if (sh.getLastRow() >= 2) return;
  ssStyleBase_(sh, '#546e7a');
  ssTitle_(sh, '📋 LOG — bot चे संदेश / errors (नवीन वर)', 3);
  ssHeaders_(sh, 2, ['वेळ', 'Level', 'संदेश']);
  sh.setColumnWidth(1, 160); sh.setColumnWidth(2, 80); sh.setColumnWidth(3, 800);
  sh.setFrozenRows(2);
}

/* ================================================================ TRADES READ */
function ssClosedTrades_() {
  var sh = ssSS_().getSheetByName(SS_T.TR);
  if (!sh || sh.getLastRow() < 3) return [];
  var v = sh.getRange(3, 1, sh.getLastRow() - 2, SS_TR_COLS.length).getValues();
  var keys = SS_TR_COLS.map(function (c) { return c[0]; });
  var out = [];
  v.forEach(function (r) {
    var o = {}; keys.forEach(function (k, i) { o[k] = r[i]; });
    if (String(o.status) !== 'CLOSED') return;
    o.xd = ssDate_(o.exit_time); if (!o.xd) return;
    o.net = ssNum_(o.net); o.gross = ssNum_(o.gross); o.charges = ssNum_(o.charges);
    out.push(o);
  });
  out.sort(function (a, b) { return a.xd - b.xd || ssNum_(a.trade_no) - ssNum_(b.trade_no); });
  return out;
}

/* ================================================================ REPORTS */
function ssRebuildReports() {
  var tr = ssClosedTrades_();
  var cfg = ssCfg_();
  var fns = [function () { ssBuildMonthly_(tr, cfg); }, function () { ssBuildYearly_(tr, cfg); },
             function () { ssBuildHeatmap_(tr, cfg); }, function () { ssBuildEquity_(tr, cfg); },
             function () { ssBuildDashboard_(tr, cfg); }];
  fns.forEach(function (f) { try { f(); } catch (e) { ssLog_('ERROR', 'report: ' + e); } });
}

var SS_MN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function ssMonthAgg_(tr) {
  var m = {};
  tr.forEach(function (t) {
    var k = t.xd.getFullYear() + '-' + t.xd.getMonth();
    if (!m[k]) m[k] = { y: t.xd.getFullYear(), m: t.xd.getMonth(), net: 0, n: 0, w: 0, gross: 0, chg: 0 };
    m[k].net += t.net; m[k].n++; if (t.net > 0) m[k].w++; m[k].gross += t.gross; m[k].chg += t.charges;
  });
  return m;
}

function ssYears_(tr) {
  var ys = {}; tr.forEach(function (t) { ys[t.xd.getFullYear()] = 1; });
  return Object.keys(ys).map(Number).sort();
}

function ssResetSheet_(name, color) {
  var sh = ssSheet_(name);
  sh.getCharts().forEach(function (c) { sh.removeChart(c); });
  sh.clearConditionalFormatRules();
  sh.getRange(1, 1, sh.getMaxRows(), sh.getMaxColumns()).breakApart().clearNote();
  sh.clear();
  ssStyleBase_(sh, color);
  return sh;
}

function ssBuildMonthly_(tr, cfg) {
  var sh = ssResetSheet_(SS_T.MON, '#ef476f');
  ssTitle_(sh, '📆 MONTHLY PROFIT — Net (charges वजा) · प्रत्यक्ष trades', 15, (ssNum_(cfg.MONTHLY_CAP) > 0 ? 'Cap ' + cfg.MONTHLY_CAP + ' · पिवळा = cap पेक्षा जास्त · ' : 'Cap OFF · ') + 'cell वर note = trades / wins');
  ssHeaders_(sh, 3, ['Year'].concat(SS_MN).concat(['Total', 'हिरवे महिने']));
  var agg = ssMonthAgg_(tr), years = ssYears_(tr);
  if (!years.length) { sh.getRange(4, 1).setValue('अजून एकही closed trade नाही.').setFontFamily(SS_MR); return; }
  var r = 4, colSum = new Array(12).fill(0), colN = new Array(12).fill(0), grand = 0, gG = 0, gA = 0;
  var cap = ssNum_(cfg.MONTHLY_CAP);
  years.forEach(function (y) {
    var row = [y], tot = 0, green = 0, act = 0, bgs = ['#ffffff'], notes = [''];
    for (var m = 0; m < 12; m++) {
      var a = agg[y + '-' + m];
      if (a) {
        row.push(Math.round(a.net)); tot += a.net; act++; if (a.net > 0) green++;
        colSum[m] += a.net; colN[m]++;
        bgs.push(cap > 0 && a.net >= cap ? '#ffe066' : a.net > 0 ? SS_C.G_LIGHT : a.net < 0 ? SS_C.R_LIGHT : SS_C.GREY);
        notes.push(SS_MN[m] + ' ' + y + ' : Trades ' + a.n + ' | Wins ' + a.w + ' | Gross ' + Math.round(a.gross) + ' | Charges ' + Math.round(a.chg));
      } else { row.push('-'); bgs.push(SS_C.GREY); notes.push(''); }
    }
    row.push(Math.round(tot)); row.push(green + ' / ' + act); bgs.push('#fff8e1'); bgs.push('#fff8e1'); notes.push(''); notes.push('');
    sh.getRange(r, 1, 1, 15).setValues([row]).setBackgrounds([bgs]).setNotes([notes]);
    sh.getRange(r, 14).setFontColor(tot >= 0 ? '#1b5e20' : '#b71c1c').setFontWeight('bold');
    grand += tot; gG += green; gA += act; r++;
  });
  var tRow = ['Total'];
  for (var m = 0; m < 12; m++) tRow.push(colN[m] ? Math.round(colSum[m]) : '-');
  tRow.push(Math.round(grand)); tRow.push(gG + ' / ' + gA);
  sh.getRange(r, 1, 1, 15).setValues([tRow]).setBackground(SS_C.HDR).setFontColor(SS_C.GOLD).setFontWeight('bold');
  sh.getRange(4, 2, r - 3, 13).setNumberFormat(SS_RS).setHorizontalAlignment('center');
  sh.setColumnWidth(1, 70); sh.setColumnWidths(2, 12, 88); sh.setColumnWidth(14, 110); sh.setColumnWidth(15, 100);
  sh.setFrozenRows(3);

  // महिनावार chart साठी छोटा table + column chart
  var cr = r + 3;
  sh.getRange(cr - 1, 1, 1, 3).merge().setValue('📊 महिनावार Net (chart data)').setFontFamily(SS_MR).setBackground(SS_C.HDR2).setFontColor('#fff');
  var list = Object.keys(agg).map(function (k) { return agg[k]; }).sort(function (a, b) { return a.y - b.y || a.m - b.m; });
  var data = [['महिना', 'Net ₹', 'Trades']].concat(list.map(function (a) { return [SS_MN[a.m] + '-' + String(a.y).slice(2), Math.round(a.net), a.n]; }));
  sh.getRange(cr, 1, data.length, 3).setValues(data);
  sh.getRange(cr + 1, 2, data.length - 1, 1).setNumberFormat(SS_RS);
  var ch = sh.newChart().setChartType(Charts.ChartType.COLUMN).addRange(sh.getRange(cr, 1, data.length, 2))
    .setPosition(cr - 1, 5, 0, 0).setOption('title', 'महिनावार Net P&L').setOption('legend', { position: 'none' })
    .setOption('colors', [SS_C.GOOD]).setOption('width', 900).setOption('height', 340).build();
  sh.insertChart(ch);
}

function ssEquitySeries_(tr, cfg) {
  var cap0 = ssNum_(cfg.START_CAPITAL), cum = 0, peak = cap0, rows = [];
  tr.forEach(function (t, i) {
    cum += t.net; var eq = cap0 + cum; if (eq > peak) peak = eq;
    var dd = eq - peak;
    rows.push([i + 1, t.xd, t.trade_no, t.side, Math.round(t.net), Math.round(cum), Math.round(eq), Math.round(peak), Math.round(dd), peak ? dd / peak : 0]);
  });
  return rows;
}

function ssBuildYearly_(tr, cfg) {
  var sh = ssResetSheet_(SS_T.YR, '#06d6a0');
  var hdr = ['Year', 'Trades', 'Wins', 'Win %', 'Gross ₹', 'Charges ₹', 'Net ₹', 'Avg / trade ₹', 'Avg Win ₹', 'Avg Loss ₹', 'Profit Factor', 'Best महिना ₹', 'Worst महिना ₹', 'Max DD ₹', 'Return % (भांडवलावर)'];
  ssTitle_(sh, '📈 YEARLY PROFIT — वर्षवार निकाल', hdr.length, 'भांडवल ' + cfg.START_CAPITAL + ' · Max DD = त्या वर्षातील equity peak पासून सर्वात मोठी घसरण');
  ssHeaders_(sh, 3, hdr);
  var years = ssYears_(tr), agg = ssMonthAgg_(tr), r = 4, cap0 = ssNum_(cfg.START_CAPITAL);
  if (!years.length) { sh.getRange(4, 1).setValue('अजून एकही closed trade नाही.').setFontFamily(SS_MR); return; }
  var all = [];
  years.concat(['एकूण']).forEach(function (y) {
    var t = y === 'एकूण' ? tr : tr.filter(function (x) { return x.xd.getFullYear() === y; });
    var n = t.length, w = 0, ws = 0, ls = 0, g = 0, c = 0, net = 0, lc = 0, cum = 0, pk = 0, dd = 0;
    t.forEach(function (x) {
      g += x.gross; c += x.charges; net += x.net;
      if (x.net > 0) { w++; ws += x.net; } else if (x.net < 0) { lc++; ls += x.net; }
      cum += x.net; if (cum > pk) pk = cum; if (cum - pk < dd) dd = cum - pk;
    });
    var ms = Object.keys(agg).map(function (k) { return agg[k]; }).filter(function (a) { return y === 'एकूण' || a.y === y; }).map(function (a) { return a.net; });
    all.push([y, n, w, n ? w / n : 0, g, c, net, n ? net / n : 0, w ? ws / w : 0, lc ? ls / lc : 0, ls < 0 ? ws / Math.abs(ls) : '-',
      ms.length ? Math.max.apply(null, ms) : 0, ms.length ? Math.min.apply(null, ms) : 0, dd, cap0 ? net / cap0 : 0]);
  });
  sh.getRange(r, 1, all.length, hdr.length).setValues(all);
  sh.getRange(r, 4, all.length, 1).setNumberFormat('0.0%');
  sh.getRange(r, 5, all.length, 6).setNumberFormat(SS_RS);
  sh.getRange(r, 11, all.length, 1).setNumberFormat('0.00');
  sh.getRange(r, 12, all.length, 3).setNumberFormat(SS_RS);
  sh.getRange(r, 15, all.length, 1).setNumberFormat('0.0%');
  for (var i = 0; i < all.length; i++) {
    sh.getRange(r + i, 7).setFontColor(all[i][6] >= 0 ? '#1b5e20' : '#b71c1c').setFontWeight('bold');
    sh.getRange(r + i, 1, 1, hdr.length).setBackground(i === all.length - 1 ? '#fff3cd' : (i % 2 ? '#f3f0ff' : '#ffffff'));
  }
  sh.getRange(r, 1, all.length, hdr.length).setHorizontalAlignment('center');
  sh.setColumnWidths(1, hdr.length, 105);
  sh.setFrozenRows(3);
}

function ssBuildHeatmap_(tr, cfg) {
  var sh = ssResetSheet_(SS_T.HM, '#f3722c');
  ssTitle_(sh, '🔥 P&L HEATMAP — गडद हिरवा = मोठा नफा · गडद लाल = मोठा तोटा · पांढरा = 0', 33);
  var rules = [];
  function grad(rng) {
    rules.push(SpreadsheetApp.newConditionalFormatRule().setRanges([rng])
      .setGradientMinpoint('#e63946').setGradientMidpointWithValue('#ffffff', SpreadsheetApp.InterpolationType.NUMBER, '0')
      .setGradientMaxpoint('#2a9d8f').build());
  }
  if (!tr.length) { sh.getRange(3, 1).setValue('अजून एकही closed trade नाही.').setFontFamily(SS_MR); return; }
  // ---- A : वर्ष × महिना ----
  var r = 3;
  sh.getRange(r, 1, 1, 14).merge().setValue('A) वर्ष × महिना (Net ₹)').setFontFamily(SS_MR).setBackground(SS_C.HDR2).setFontColor('#fff'); r++;
  sh.getRange(r, 1, 1, 14).setValues([['Year'].concat(SS_MN).concat(['Total'])]).setFontWeight('bold').setBackground('#ede7f6'); r++;
  var agg = ssMonthAgg_(tr), years = ssYears_(tr), r0 = r;
  years.forEach(function (y) {
    var row = [y], tot = 0;
    for (var m = 0; m < 12; m++) { var a = agg[y + '-' + m]; row.push(a ? Math.round(a.net) : ''); if (a) tot += a.net; }
    row.push(Math.round(tot));
    sh.getRange(r, 1, 1, 14).setValues([row]); r++;
  });
  sh.getRange(r0, 2, years.length, 12).setNumberFormat(SS_RS);
  sh.getRange(r0, 14, years.length, 1).setNumberFormat(SS_RS).setFontWeight('bold');
  grad(sh.getRange(r0, 2, years.length, 12));

  // ---- B : रोजचा calendar (महिना × तारीख) ----
  r += 2;
  sh.getRange(r, 1, 1, 33).merge().setValue('B) रोजचा P&L calendar — ओळ = महिना, column = तारीख (1–31), exit दिवसानुसार Net ₹').setFontFamily(SS_MR).setBackground(SS_C.HDR2).setFontColor('#fff'); r++;
  var hdrB = ['महिना']; for (var dd = 1; dd <= 31; dd++) hdrB.push(dd); hdrB.push('Total');
  sh.getRange(r, 1, 1, 33).setValues([hdrB]).setFontWeight('bold').setBackground('#ede7f6'); r++;
  var day = {}, notes = {};
  tr.forEach(function (t) {
    var k = t.xd.getFullYear() + '-' + t.xd.getMonth() + '-' + t.xd.getDate();
    day[k] = (day[k] || 0) + t.net; notes[k] = (notes[k] || 0) + 1;
  });
  var first = tr[0].xd, last = tr[tr.length - 1].xd, cur = new Date(first.getFullYear(), first.getMonth(), 1), rb = r, rows = [], nts = [];
  while (cur <= last) {
    var y = cur.getFullYear(), m = cur.getMonth(), row = [SS_MN[m] + '-' + y], nrow = [''], tot = 0;
    for (var d2 = 1; d2 <= 31; d2++) {
      var k2 = y + '-' + m + '-' + d2;
      if (day[k2] !== undefined) { row.push(Math.round(day[k2])); tot += day[k2]; nrow.push(d2 + ' ' + SS_MN[m] + ' : ' + notes[k2] + ' trade(s)'); }
      else { row.push(''); nrow.push(''); }
    }
    row.push(Math.round(tot)); nrow.push('');
    rows.push(row); nts.push(nrow);
    cur = new Date(y, m + 1, 1);
  }
  if (rows.length) {
    sh.getRange(rb, 1, rows.length, 33).setValues(rows).setNotes(nts);
    sh.getRange(rb, 2, rows.length, 31).setNumberFormat('#,##0').setFontSize(9).setHorizontalAlignment('center');
    sh.getRange(rb, 33, rows.length, 1).setNumberFormat(SS_RS).setFontWeight('bold');
    grad(sh.getRange(rb, 2, rows.length, 31));
    r = rb + rows.length;
  }

  // ---- C : वर्ष × वार (Mon–Fri) ----
  r += 2;
  var wd = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
  sh.getRange(r, 1, 1, 7).merge().setValue('C) कोणत्या वारी नफा / तोटा (exit दिवसानुसार, Net ₹)').setFontFamily(SS_MR).setBackground(SS_C.HDR2).setFontColor('#fff'); r++;
  sh.getRange(r, 1, 1, 7).setValues([['Year'].concat(wd).concat(['Total'])]).setFontWeight('bold').setBackground('#ede7f6'); r++;
  var rc = r;
  years.forEach(function (y) {
    var row = [y], s = [0, 0, 0, 0, 0];
    tr.forEach(function (t) { if (t.xd.getFullYear() === y) { var w = t.xd.getDay(); if (w >= 1 && w <= 5) s[w - 1] += t.net; } });
    sh.getRange(r, 1, 1, 7).setValues([row.concat(s.map(Math.round)).concat([Math.round(s.reduce(function (a, b) { return a + b; }, 0))])]); r++;
  });
  sh.getRange(rc, 2, years.length, 6).setNumberFormat(SS_RS);
  grad(sh.getRange(rc, 2, years.length, 5));

  sh.setConditionalFormatRules(rules);
  sh.setColumnWidth(1, 90); sh.setColumnWidths(2, 31, 52); sh.setColumnWidth(33, 95);
  for (var c = 2; c <= 14; c++) sh.setColumnWidth(c, 70);
}

function ssBuildEquity_(tr, cfg) {
  var sh = ssResetSheet_(SS_T.EQ, '#118ab2');
  var hdr = ['#', 'Exit वेळ', 'Trade No', 'Side', 'Net ₹', 'Cum P&L ₹', 'Equity ₹', 'Peak ₹', 'Drawdown ₹', 'DD %'];
  ssTitle_(sh, '📉 EQUITY CURVE + DRAWDOWN — भांडवल ' + cfg.START_CAPITAL + ' पासून', hdr.length);
  ssHeaders_(sh, 3, hdr);
  var rows = ssEquitySeries_(tr, cfg);
  if (!rows.length) { sh.getRange(4, 1).setValue('अजून एकही closed trade नाही.').setFontFamily(SS_MR); return; }
  sh.getRange(4, 1, rows.length, hdr.length).setValues(rows);
  sh.getRange(4, 2, rows.length, 1).setNumberFormat('dd-MMM-yy HH:mm');
  sh.getRange(4, 5, rows.length, 5).setNumberFormat(SS_RS);
  sh.getRange(4, 10, rows.length, 1).setNumberFormat('0.0%');
  sh.setColumnWidth(2, 140); sh.setColumnWidth(4, 130);
  sh.setFrozenRows(3);
  var eq = sh.newChart().setChartType(Charts.ChartType.LINE)
    .addRange(sh.getRange(3, 2, rows.length + 1, 1)).addRange(sh.getRange(3, 7, rows.length + 1, 1))
    .setPosition(3, 12, 0, 0).setOption('title', 'Equity Curve (₹)').setOption('legend', { position: 'none' })
    .setOption('colors', ['#2a9d8f']).setOption('lineWidth', 3).setOption('width', 900).setOption('height', 360).build();
  sh.insertChart(eq);
  var dd = sh.newChart().setChartType(Charts.ChartType.AREA)
    .addRange(sh.getRange(3, 2, rows.length + 1, 1)).addRange(sh.getRange(3, 9, rows.length + 1, 1))
    .setPosition(22, 12, 0, 0).setOption('title', 'Drawdown (₹)').setOption('legend', { position: 'none' })
    .setOption('colors', ['#e63946']).setOption('width', 900).setOption('height', 260).build();
  sh.insertChart(dd);
}

/* ================================================================ DASHBOARD */
function ssBuildDashboard_(tr, cfg) {
  tr = tr || ssClosedTrades_(); cfg = cfg || ssCfg_();
  var sh = ssSheet_(SS_T.DASH);
  var keepStatus = sh.getLastRow() >= 25 ? sh.getRange(14, 2, 12, 2).getValues() : null;
  sh.getRange(1, 1, sh.getMaxRows(), sh.getMaxColumns()).breakApart();
  sh.clear(); sh.clearConditionalFormatRules();
  ssStyleBase_(sh, SS_C.ACC);
  sh.getRange(1, 1, 40, 16).setBackground(SS_C.BG).setFontColor(SS_C.TXT);
  sh.getRange(1, 1, 1, 12).merge().setValue('◆  ' + String(cfg.STRATEGY_NAME).split('').join(' ') + '  ◆')
    .setFontSize(20).setFontColor(SS_C.GOLD).setHorizontalAlignment('center').setFontWeight('bold');
  sh.setRowHeight(1, 46);
  sh.getRange(2, 1, 1, 12).merge().setValue('Flattrade · AWS EC2 · 15m Supertrend Synthetic (Stop & Reverse) · Journal ' + SS_VERSION + ' · अद्ययावत ' + ssNow_())
    .setFontSize(10).setFontColor(SS_C.MUTE).setHorizontalAlignment('center');

  // KPI
  var now = new Date(), net = 0, w = 0, ws = 0, ls = 0, mNet = 0, tNet = 0, cum = 0, pk = 0, dd = 0;
  var today = ssYmd_(now);
  tr.forEach(function (t) {
    net += t.net; if (t.net > 0) { w++; ws += t.net; } else if (t.net < 0) ls += t.net;
    if (t.xd.getFullYear() === now.getFullYear() && t.xd.getMonth() === now.getMonth()) mNet += t.net;
    if (ssYmd_(t.xd) === today) tNet += t.net;
    cum += t.net; if (cum > pk) pk = cum; if (cum - pk < dd) dd = cum - pk;
  });
  var kpis = [['एकूण Net ₹', net, SS_RS], ['या महिन्याचा Net ₹', mNet, SS_RS], ['आजचा Net ₹', tNet, SS_RS],
    ['Closed Trades', tr.length, '0'], ['Win %', tr.length ? w / tr.length : 0, '0.0%'],
    ['Profit Factor', ls < 0 ? ws / Math.abs(ls) : 0, '0.00'], ['Max Drawdown ₹', dd, SS_RS],
    ['Equity ₹', ssNum_(cfg.START_CAPITAL) + net, SS_RS]];
  for (var i = 0; i < kpis.length; i++) {
    var row = 4 + Math.floor(i / 4) * 4, col = 1 + (i % 4) * 3;
    sh.getRange(row, col, 1, 3).merge().setValue(kpis[i][0]).setBackground(SS_C.CARD).setFontColor(SS_C.MUTE).setFontFamily(SS_MR).setHorizontalAlignment('center');
    var v = sh.getRange(row + 1, col, 2, 3).merge().setValue(kpis[i][1]).setNumberFormat(kpis[i][2]).setBackground(SS_C.CARD)
      .setFontSize(18).setFontWeight('bold').setHorizontalAlignment('center');
    var good = !(typeof kpis[i][1] === 'number' && kpis[i][1] < 0);
    v.setFontColor(i >= 3 && i <= 5 ? SS_C.GOLD : (good ? SS_C.GOOD : SS_C.BAD));
  }
  // LIVE status
  sh.getRange(13, 2, 1, 2).merge().setValue('🟢 LIVE BOT STATUS (दर 15 मिनिटांनी)').setFontFamily(SS_MR).setBackground(SS_C.HDR2).setFontColor(SS_C.GOLD);
  var blank = [['🕒 शेवटची तपासणी', '-'], ['📍 NIFTY Spot', '-'], ['📈 Supertrend line', '-'], ['🚦 Trend', '-'], ['📌 Position', '-'],
    ['🎯 Entry Spot', '-'], ['💹 Open MTM ₹', '-'], ['🧾 Legs LTP', '-'], ['📅 या महिन्याचा Realized ₹', '-'], ['🏁 Monthly cap', '-'],
    ['⚙️ Mode / Version', '-'], ['🛑 HALT', '-']];
  sh.getRange(14, 2, 12, 2).setValues(keepStatus || blank).setBackground(SS_C.CARD);
  sh.getRange(14, 2, 12, 1).setFontColor(SS_C.MUTE);
  sh.getRange(14, 3, 12, 1).setFontColor(SS_C.TXT).setFontWeight('bold').setHorizontalAlignment('left');
  sh.getRange(16, 3).setNumberFormat('#,##0.00'); sh.getRange(20, 3).setNumberFormat(SS_RS); sh.getRange(22, 3).setNumberFormat(SS_RS);
  // शेवटचे 8 trades
  sh.getRange(13, 5, 1, 8).merge().setValue('🧾 शेवटचे trades').setFontFamily(SS_MR).setBackground(SS_C.HDR2).setFontColor(SS_C.GOLD);
  sh.getRange(14, 5, 1, 8).setValues([['#', 'Side', 'Entry', 'Exit', 'Spot pts', 'Exit कारण', 'Net ₹', 'Mode']]).setFontColor(SS_C.MUTE).setBackground(SS_C.CARD2);
  var lastT = tr.slice(-10).reverse().map(function (t) {
    return [t.trade_no, t.side, String(t.entry_time).slice(5, 16), String(t.exit_time).slice(5, 16), t.spot_points, t.exit_reason, Math.round(t.net), t.mode];
  });
  if (lastT.length) {
    sh.getRange(15, 5, lastT.length, 8).setValues(lastT).setBackground(SS_C.CARD);
    sh.getRange(15, 11, lastT.length, 1).setNumberFormat(SS_RS);
    lastT.forEach(function (x, j) { sh.getRange(15 + j, 11).setFontColor(x[6] >= 0 ? SS_C.GOOD : SS_C.BAD).setFontWeight('bold'); });
  }
  // 📱 Mobile panel (N:P)
  sh.getRange(3, 14, 1, 3).merge().setValue('📱 PANEL — ✓ करा').setFontFamily(SS_MR).setBackground(SS_C.ACC).setFontColor('#1a1033').setHorizontalAlignment('center');
  sh.getRange(4, 14, 1, 3).setValues([['✓', 'काम', 'निकाल']]).setFontColor(SS_C.MUTE).setBackground(SS_C.CARD2);
  SS_PANEL.forEach(function (p, j) {
    sh.getRange(5 + j, 14).insertCheckboxes().setValue(false).setBackground(SS_C.CARD).setHorizontalAlignment('center');
    sh.getRange(5 + j, 15).setValue(p).setBackground(SS_C.CARD);
    sh.getRange(5 + j, 16).setValue('').setBackground(SS_C.CARD).setFontColor(SS_C.MUTE).setFontSize(9);
  });
  sh.setColumnWidths(1, 12, 92); sh.setColumnWidth(2, 190); sh.setColumnWidth(3, 260); sh.setColumnWidth(10, 150);
  sh.setColumnWidth(13, 20); sh.setColumnWidth(14, 36); sh.setColumnWidth(15, 210); sh.setColumnWidth(16, 230);
  for (var rr = 3; rr <= 40; rr++) sh.setRowHeight(rr, 26);
}

/* ================================================================ PANEL (onEdit) */
function onEdit(e) {
  try {
    var sh = e.range.getSheet();
    if (sh.getName() !== SS_T.DASH || e.range.getColumn() !== 14 || e.range.getRow() < 5) return;
    if (e.range.getValue() !== true) return;
    var label = String(sh.getRange(e.range.getRow(), 15).getValue());      // label वरून काम ओळखा
    var res = sh.getRange(e.range.getRow(), 16);
    res.setValue('⏳ चालू…');
    var msg = '';
    if (label === SS_PANEL[0]) { ssRebuildReports(); msg = '✅ Reports तयार'; }
    else if (label === SS_PANEL[1]) { msg = ssHealthText_(); }
    else if (label === SS_PANEL[2]) { ssDemoAdd(); msg = '✅ Demo trades टाकले'; }
    else if (label === SS_PANEL[3]) { ssDemoRemove(); msg = '✅ Demo काढले'; }
    else if (label === SS_PANEL[4]) { ssBuildSettings_(); ssBuildDataTabs_(); ssBuildLog_(); ssRebuildReports(); ssBuildManual_(); msg = '✅ Tabs दुरुस्त'; }
    var sh2 = ssSS_().getSheetByName(SS_T.DASH);
    var row = 5 + SS_PANEL.indexOf(label);
    if (row >= 5) { sh2.getRange(row, 14).setValue(false); sh2.getRange(row, 16).setValue(msg + ' · ' + ssNow_().slice(11, 16)); }
  } catch (err) {
    try { e.range.setValue(false); e.range.offset(0, 2).setValue('❌ ' + err); } catch (x) {}
  }
}

/* ================================================================ HEALTH */
function ssHealthText_() {
  var cfg = ssCfg_(), tr = ssClosedTrades_(), last = PropertiesService.getDocumentProperties().getProperty('SS_LAST_STATUS') || 'कधीच नाही';
  var url = ''; try { url = ScriptApp.getService().getUrl() || ''; } catch (e) {}
  return 'Key ' + (cfg.SECRET_KEY ? '✓' : '✗') + ' · Web App ' + (url ? '✓' : '✗ (Deploy करा)') + ' · Closed trades ' + tr.length + ' · शेवटचा status ' + last;
}
function ssHealth() { SpreadsheetApp.getUi().alert('🩺 तपासणी ' + SS_VERSION + '\n\n' + ssHealthText_().split(' · ').join('\n')); }

/* ================================================================ DEMO DATA */
function ssDemoAdd() {
  var sh = ssSheet_(SS_T.TR);
  if (sh.getLastRow() < 2) ssBuildDataTabs_();
  var d = new Date(); d.setMonth(d.getMonth() - 14); d.setDate(1);
  var tn = 90000, spot = 24000, rows = [], keys = SS_TR_COLS.map(function (c) { return c[0]; });
  while (true) {
    d = new Date(d.getTime() + (1 + Math.floor(Math.random() * 4)) * 86400000);
    if (d > new Date()) break;
    if (d.getDay() === 0 || d.getDay() === 6) continue;
    var side = Math.random() < 0.5 ? 'BUY (Long Syn)' : 'SELL (Short Syn)';
    var pts = Math.round((Math.random() < 0.42 ? (60 + Math.random() * 260) : -(20 + Math.random() * 90)) * 100) / 100;
    var gross = Math.round(pts * 65), chg = Math.round(95 + Math.random() * 40);
    var o = { trade_no: ++tn, status: 'CLOSED', side: side,
      entry_time: Utilities.formatDate(new Date(d.getTime() - 86400000), 'Asia/Kolkata', 'yyyy-MM-dd') + ' 10:15:12',
      exit_time: Utilities.formatDate(d, 'Asia/Kolkata', 'yyyy-MM-dd') + ' 13:45:12', entry_reason: 'DEMO', exit_reason: 'DEMO',
      strike: Math.round(spot / 50) * 50, spot_entry: spot, spot_exit: Math.round((spot + pts) * 100) / 100, spot_points: pts,
      lots: 1, qty: 65, gross: gross, charges: chg, net: gross - chg, mode: 'TEST' };
    rows.unshift(keys.map(function (k) { return o[k] === undefined ? '' : o[k]; }));
    spot += pts;
  }
  sh.insertRowsBefore(3, rows.length);
  sh.getRange(3, 1, rows.length, keys.length).setValues(rows).setBackground('#f1f3f4').setFontColor('#607d8b');
  ssRebuildReports();
}

function ssDemoRemove() {
  var sh = ssSS_().getSheetByName(SS_T.TR);
  if (!sh || sh.getLastRow() < 3) return;
  var modeCol = SS_TR_COLS.length;
  var v = sh.getRange(3, modeCol, sh.getLastRow() - 2, 1).getValues();
  var i = v.length - 1;
  while (i >= 0) {                                   // लागोपाठच्या TEST ओळी एकदम delete (जलद)
    if (v[i][0] !== 'TEST') { i--; continue; }
    var j = i; while (j - 1 >= 0 && v[j - 1][0] === 'TEST') j--;
    sh.deleteRows(j + 3, i - j + 1); i = j - 1;
  }
  ssRebuildReports();
}

/* ================================================================ MANUAL */
function ssBuildManual_() {
  var sh = ssSheet_(SS_T.MAN);
  sh.clear(); sh.getRange(1, 1, sh.getMaxRows(), sh.getMaxColumns()).breakApart();
  ssStyleBase_(sh, '#8338ec');
  ssTitle_(sh, '📖 MANUAL — Super Synthetic Journal (मराठी)', 3);
  ssHeaders_(sh, 2, ['Tab / गोष्ट', 'कुठे', 'काय आहे / काय करायचे']);
  var rows = [
    ['🏠 DASHBOARD', 'A4:L10', '8 KPI cards : एकूण Net, या महिन्याचा, आजचा, Trades, Win %, Profit Factor, Max DD, Equity'],
    ['🏠 DASHBOARD', 'B13:C25', 'LIVE status — bot दर 15 मिनिटांनी लिहितो (Spot, Supertrend, Position, MTM, cap, HALT)'],
    ['🏠 DASHBOARD', 'E13:L24', 'शेवटचे 10 trades'],
    ['🏠 DASHBOARD', 'N3:P9', '📱 Panel — ✓ केल्यावर ते काम होते, निकाल P column मध्ये'],
    ['📒 TRADES', 'A3↓', 'प्रत्येक synthetic trade एक ओळ (नवीन वर). OPEN = पिवळा, नफा = हिरवा, तोटा = लाल. CE/PE दोन्ही legs चे entry/exit, Gross, Charges, Net'],
    ['🧾 ORDERS', 'A3↓', 'प्रत्येक leg चा प्रत्येक order — Limit, Fill price, Order No, Status, chase किती वेळा'],
    ['📅 DAILY', 'A3↓', 'रोज 15:35 ला : आजचा Realized, Open MTM, महिन्याचा Realized'],
    ['📆 MONTHLY', 'A3↓', 'वर्ष × महिना Net table (Pine च्या Monthly table सारखा) + महिनावार column chart. पिवळा = cap पेक्षा जास्त'],
    ['📈 YEARLY', 'A3↓', 'वर्षवार Trades, Win %, Gross, Charges, Net, Profit Factor, Best/Worst महिना, Max DD, Return %'],
    ['🔥 HEATMAP', 'A / B / C', 'A = वर्ष×महिना, B = रोजचा calendar (1–31), C = वारानुसार — रंग: हिरवा नफा / लाल तोटा'],
    ['📉 EQUITY', 'A3↓ + charts', 'प्रत्येक trade नंतर Equity, Peak, Drawdown + Equity curve chart + Drawdown chart'],
    ['⚙️ SETTINGS', 'SECRET_KEY', 'bot च्या .env मधला SHEET_SECRET_KEY हाच हवा — नाहीतर sheet data स्वीकारत नाही'],
    ['⚙️ SETTINGS', 'START_CAPITAL', 'Equity curve कोणत्या रकमेपासून'],
    ['⚙️ SETTINGS', 'MONTHLY_CAP', 'Monthly table मध्ये पिवळा रंग कधी (bot मधल्या CAP_AMT इतकाच ठेवा)'],
    ['⚙️ SETTINGS', 'LOG_KEEP / ORDERS_KEEP', 'किती जुन्या ओळी ठेवायच्या'],
    ['📋 LOG', 'A3↓', 'bot चे errors / HALT / test संदेश'],
    ['Menu', '🛠 Super Synthetic', 'Setup · Reports पुन्हा · तपासणी · Demo data टाका / काढा'],
    ['Web App', 'Deploy', 'Deploy → New deployment → Web app → Me + Anyone. Code बदलला तर : Manage deployments → ✏️ → New version (URL तोच राहतो)'],
    ['Demo', '🧪 / 🧹', 'Demo data = Mode TEST च्या ओळी — फक्त heatmap/charts कसे दिसतात ते पाहण्यासाठी. Live सुरू करण्याआधी काढा']
  ];
  sh.getRange(3, 1, rows.length, 3).setValues(rows).setWrap(true);
  var pal = ['#ede7f6', '#e3f2fd', '#e8f5e9', '#fff3e0', '#fce4ec', '#e0f7fa'];
  for (var i = 0; i < rows.length; i++) sh.getRange(3 + i, 1, 1, 3).setBackground(pal[i % pal.length]);
  sh.getRange(3, 3, rows.length, 1).setFontFamily(SS_MR);
  sh.setColumnWidth(1, 160); sh.setColumnWidth(2, 170); sh.setColumnWidth(3, 720);
  sh.setFrozenRows(2);
}
