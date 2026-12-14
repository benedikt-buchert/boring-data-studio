// PROTOTYPE #28 A-9 spike (from Code.gs) — throwaway. Thin Data Studio community connector for the BSL prototype API.
// Auth: PATH_KEY (O-02, E-43). Path = API base URL, key = API key; stored per user.
// Paste into an Apps Script project (script.google.com), set the manifest from appsscript.json, deploy.
var cc = DataStudioApp.createCommunityConnector();

var props = PropertiesService.getUserProperties();

function getAuthType() {
  // Spike: HELP link in the credentials dialog carries the pending device code (getAuthType runs on every load).
  var dev = JSON.parse(props.getProperty('bsl.device') || 'null');
  // Before SUBMIT: setup guide (real: gallery landing page, AD-199). After SUBMIT: our sign-in page with the code.
  var help = dev ? dev.verification_uri_complete : SPIKE_GUIDE;
  console.log('getAuthType help=' + help);
  return cc.newAuthTypeResponse().setAuthType(cc.AuthType.PATH_KEY).setHelpUrl(help).build();
}

// PROTOTYPE #28 A-9 spike: PATH_KEY stores only the URL; the personal token arrives later via the device flow.
function setCredentials(request) {
  var path = (request.pathKey.path || '').replace(/\/+$/, '');
  if (!/^https:\/\//.test(path)) return {errorCode: 'INVALID_CREDENTIALS'};
  if (path !== props.getProperty('bsl.path')) { props.setProperty('bsl.path', path); props.deleteProperty('bsl.device'); props.deleteProperty('bsl.token'); }
  console.log('setCredentials key=' + JSON.stringify(request.pathKey.key));
  try { a9Token(); } catch (e) { console.log('setCredentials: device flow pending'); }  // second submit after approval finishes the exchange
  return {errorCode: 'NONE'};
}

// Q3/Q8 variant: AUTH_NEEDS_TOKEN = true makes a missing token look like invalid credentials.
var AUTH_NEEDS_TOKEN = true;
var SPIKE_HOST = 'HOST'; var SPIKE_GUIDE = 'GUIDE';  // spike only: a stale tunnel URL counts as no credentials
function isAuthValid() {
  if ((props.getProperty('bsl.path') || '').indexOf(SPIKE_HOST) < 0) return false;
  if (props.getProperty('bsl.token')) return true;
  if (props.getProperty('bsl.device')) { try { a9Token(true); } catch (e) {} }  // approved meanwhile? then a reload is enough
  return !!props.getProperty('bsl.token');
}

function resetAuth() {
  var tok = props.getProperty('bsl.token');
  if (tok) UrlFetchApp.fetch(props.getProperty('bsl.path') + '/v1/token', {method: 'delete', headers: {'X-A9-Token': tok}, muteHttpExceptions: true});
  ['bsl.path', 'bsl.token', 'bsl.device'].forEach(function (k) { props.deleteProperty(k); });
}

// Device flow (RFC 8628): no token -> exchange a pending code, else start a new one; the link goes into the error text.
function a9Token(exchangeOnly) {
  var tok = props.getProperty('bsl.token'); if (tok) return tok;
  var base = props.getProperty('bsl.path'), dev = JSON.parse(props.getProperty('bsl.device') || 'null');
  if (dev) {
    var r = UrlFetchApp.fetch(base + '/v1/device/token', {method: 'post', contentType: 'application/json', payload: JSON.stringify({device_code: dev.device_code}), muteHttpExceptions: true});
    if (r.getResponseCode() === 200) { tok = JSON.parse(r.getContentText()).access_token; props.setProperty('bsl.token', tok); props.deleteProperty('bsl.device'); return tok; }
    if (JSON.parse(r.getContentText()).error !== 'authorization_pending') dev = null;
  }
  if (exchangeOnly) return null;
  if (!dev) {
    dev = JSON.parse(UrlFetchApp.fetch(base + '/v1/device', {method: 'post', headers: {'Authorization': 'Bearer ' + ScriptApp.getIdentityToken()}, muteHttpExceptions: true}).getContentText());
    props.setProperty('bsl.device', JSON.stringify(dev));
  }
  cc.newUserError().setText('Sign in to the BSL API: open ' + dev.verification_uri_complete + ' and approve code ' + dev.user_code + '. Then reload this report.').throwException();
}

function isAdminUser() { return true; }

function getConfig() {
  var config = cc.getConfig();
  config.newInfo().setId('info').setText('API URL and key come from the connector credentials (PATH_KEY).');
  config.setDateRangeRequired(true);
  return config.build();
}

function fetchJson(url, body) {
  // A-3 / T-1: Google-signed identity token of the effective user, next to the PATH_KEY key.
  var t0 = Date.now(), idToken = ScriptApp.getIdentityToken();
  console.log('identity token ms=' + (Date.now() - t0) + ' present=' + !!idToken);
  var tok = a9Token(), fn = body ? 'getData' : 'getSchema';
  var headers = {'X-A9-Token': tok, 'X-Fn': fn};
  if (idToken) headers['Authorization'] = 'Bearer ' + idToken;
  var opts = {muteHttpExceptions: true, contentType: 'application/json', headers: headers};
  if (body) { opts.method = 'post'; opts.payload = JSON.stringify(body); }
  var res;
  try { res = UrlFetchApp.fetch(url, opts); }
  catch (e) { cc.newUserError().setText('BSL API unreachable at ' + url.split('/').slice(0, 3).join('/') + ' — check the API or update the connector credentials.').throwException(); }
  if (res.getResponseCode() === 401 && /invalid_token|token_reuse/.test(res.getContentText())) props.deleteProperty('bsl.token');
  if (res.getResponseCode() === 401) cc.newUserError().setText('BSL API refused access: ' + res.getContentText().slice(0, 200)).throwException();
  if (res.getResponseCode() !== 200) {
    cc.newUserError().setText('API error ' + res.getResponseCode() + ': ' + res.getContentText().slice(0, 200)).throwException();
  }
  var nt = res.getAllHeaders()['X-A9-New-Token'] || res.getAllHeaders()['x-a9-new-token'];
  if (nt) { props.setProperty('bsl.token', nt); console.log(fn + ' wrote rotated token, read back same=' + (props.getProperty('bsl.token') === nt)); }
  return JSON.parse(res.getContentText());
}

// Builds fields with the documented builder (D-22): formulas use $ references.
function buildFields(schema) {
  var fields = cc.getFields();
  schema.forEach(function (f) {
    var fld = f.type === 'DIMENSION' ? fields.newDimension() : fields.newMetric();
    fld.setId(f.id).setName(f.name).setDescription(f.description || '');
    fld.setType(cc.FieldType[f.semanticType || (f.dataType === 'NUMBER' ? 'NUMBER' : 'TEXT')]);
    if (f.aggregation) fld.setAggregation(cc.AggregationType[f.aggregation]);
    if (f.formula) fld.setFormula(f.formula);
    if (f.isHidden) fld.setIsHidden(true);
    if (f.isReaggregatable === false) fld.setIsReaggregatable(false);
  });
  return fields;
}

function getSchema(request) {
  var schema = fetchJson(props.getProperty('bsl.path') + '/schema').schema;
  return {schema: buildFields(schema).build()};
}

function getData(request) {
  // PROTOTYPE fog tests (no API, no tunnel). B: PAR_SLEEP_MS > 0 sleeps every getData to expose parallelism.
  var PAR_SLEEP_MS = 0;
  if (PAR_SLEEP_MS) Utilities.sleep(PAR_SLEEP_MS);
  // A: a chart with exactly airports.country x min_delay gets SYN_ROWS synthetic rows built like an API response.
  var SYN_ROWS = 0;  // set >0 to re-run the row-limit test (1,000,000 ok; 1,500,000 rejected)
  var names = request.fields.map(function (f) { return f.name; });
  if (SYN_ROWS && names.length === 2 && names.indexOf('airports__country') >= 0 && names.indexOf('min_delay') >= 0) {
    var rows = [], ci = names.indexOf('airports__country');
    for (var i = 0; i < SYN_ROWS; i++) { var vals = [null, null]; vals[ci] = 'c' + ('000000' + i).slice(-7); vals[1 - ci] = i % 997; rows.push({values: vals}); }
    var parsed = JSON.parse(JSON.stringify({rows: rows}));
    var f = cc.getFields();
    request.fields.forEach(function (rf) {
      if (rf.name === 'airports__country') f.newDimension().setId('airports__country').setName('airports.country').setType(cc.FieldType.TEXT);
      else f.newMetric().setId('min_delay').setName('min_delay').setType(cc.FieldType.NUMBER).setAggregation(cc.AggregationType.MIN);
    });
    return {schema: f.build(), rows: parsed.rows, filtersApplied: false};
  }
  // PROTOTYPE U-16: how long does Data Studio wait for getData? Only for a chart that requests exactly max_delay.
  var U16_DELAY_MS = 0;  // set to e.g. 330000 to re-run the U-16 timeout test
  if (U16_DELAY_MS && request.fields.length === 1 && request.fields[0].name === 'max_delay') {
    var t0 = Date.now();
    while (Date.now() - t0 < U16_DELAY_MS) Utilities.sleep(Math.min(60000, U16_DELAY_MS - (Date.now() - t0)));
    var f = cc.getFields();
    f.newMetric().setId('max_delay').setName('max_delay').setType(cc.FieldType.NUMBER).setAggregation(cc.AggregationType.MAX);
    return {schema: f.build(), rows: [{values: [119]}], filtersApplied: false};
  }
  var apiUrl = props.getProperty('bsl.path');
  var res = fetchJson(apiUrl + '/data', request); // /data returns the schema for the requested ids
  return {schema: buildFields(res.schema).build(), rows: res.rows, filtersApplied: res.filtersApplied};
}
