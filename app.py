from http.server import HTTPServer, BaseHTTPRequestHandler
import json
import urllib.request
import ssl
import threading
from urllib.parse import urlparse, parse_qs

# ── Google Sheets config ──────────────────────────────────────────────────────
SHEET_ID = "18TX_yfTgNrheG-LV2aZn49q1YIiWM52MXue4Mmz_3hc"
SHEET_CSV_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid=0"

def fetch_ssps_from_sheet():
    """Fetch SSP name + URL pairs from Google Sheet (columns A and B)."""
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(SHEET_CSV_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15, context=ctx) as response:
            raw = response.read().decode("utf-8")
        ssps = []
        for line in raw.strip().splitlines():
            # simple CSV parse (handles quoted fields)
            parts = []
            current = ""
            in_quotes = False
            for ch in line:
                if ch == '"':
                    in_quotes = not in_quotes
                elif ch == ',' and not in_quotes:
                    parts.append(current.strip())
                    current = ""
                else:
                    current += ch
            parts.append(current.strip())

            if len(parts) >= 2:
                name = parts[0].strip().strip('"')
                url  = parts[1].strip().strip('"')
                # skip header row
                if name.lower() in ("ssp name", "ssp", "name", "") or url.lower() in ("url", "sellers.json url", ""):
                    continue
                if url.startswith("http"):
                    ssps.append({"name": name, "url": url})
        return ssps
    except Exception as e:
        print(f"  WARNING: Could not load sheet: {e}")
        return []

# ── Search logic ──────────────────────────────────────────────────────────────
def fetch_and_search(ssp, search_domain, results, idx):
    name = ssp["name"]
    url  = ssp["url"]
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15, context=ctx) as response:
            data = json.loads(response.read().decode("utf-8"))
        sellers = data.get("sellers", [])
        matches = [s for s in sellers if str(s.get("domain", "")).strip().lower() == search_domain.lower()]
        results[idx] = {
            "ssp": name, "url": url,
            "status": "found" if matches else "not_found",
            "matches": matches,
        }
    except Exception as e:
        results[idx] = {"ssp": name, "url": url, "status": "error", "error": str(e), "matches": []}

def search_all(ssps, domain):
    results = [None] * len(ssps)
    threads = [threading.Thread(target=fetch_and_search, args=(ssp, domain, results, i))
               for i, ssp in enumerate(ssps)]
    for t in threads: t.start()
    for t in threads: t.join()
    return results

# ── HTML ──────────────────────────────────────────────────────────────────────
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<title>Sellers.json Lookup</title>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@300;400;600&display=swap" rel="stylesheet"/>
<style>
  :root {
    --bg:#0d0f14; --surface:#151820; --border:#232733;
    --accent:#00e5ff; --found:#00c896; --error:#f59e0b;
    --text:#e2e8f0; --muted:#64748b;
  }
  * { box-sizing:border-box; margin:0; padding:0; }
  body { background:var(--bg); color:var(--text); font-family:'IBM Plex Sans',sans-serif; min-height:100vh; padding:40px 24px 80px; }

  header { max-width:860px; margin:0 auto 48px; }
  .logo { font-family:'IBM Plex Mono',monospace; font-size:11px; letter-spacing:.2em; color:var(--accent); text-transform:uppercase; margin-bottom:12px; }
  h1 { font-size:32px; font-weight:300; }
  h1 span { color:var(--accent); font-weight:600; }
  .subtitle { margin-top:8px; color:var(--muted); font-size:14px; }

  .search-area { max-width:860px; margin:0 auto 40px; }
  .search-box { display:flex; gap:12px; background:var(--surface); border:1px solid var(--border); border-radius:8px; padding:6px 6px 6px 20px; align-items:center; transition:border-color .2s; }
  .search-box:focus-within { border-color:var(--accent); }
  .search-box input { flex:1; background:none; border:none; outline:none; color:var(--text); font-family:'IBM Plex Mono',monospace; font-size:16px; }
  .search-box input::placeholder { color:var(--muted); }
  .search-box button { background:var(--accent); color:#000; border:none; border-radius:6px; padding:10px 24px; font-family:'IBM Plex Mono',monospace; font-size:13px; font-weight:600; cursor:pointer; transition:opacity .2s; white-space:nowrap; }
  .search-box button:hover { opacity:.85; }
  .search-box button:disabled { opacity:.4; cursor:not-allowed; }

  .ssp-count { max-width:860px; margin:-28px auto 36px; font-family:'IBM Plex Mono',monospace; font-size:11px; color:var(--muted); }
  .ssp-count span { color:var(--accent); }

  .status-bar { max-width:860px; margin:0 auto 24px; font-family:'IBM Plex Mono',monospace; font-size:12px; color:var(--muted); min-height:20px; }
  .scanning { color:var(--accent); animation:pulse 1.2s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.4} }

  .pills { max-width:860px; margin:0 auto 32px; display:flex; gap:12px; flex-wrap:wrap; }
  .pill { padding:6px 16px; border-radius:100px; font-family:'IBM Plex Mono',monospace; font-size:12px; font-weight:600; letter-spacing:.05em; }
  .pill-found  { background:rgba(0,200,150,.12); color:var(--found); border:1px solid rgba(0,200,150,.3); }
  .pill-notfound { background:rgba(100,116,139,.1); color:var(--muted); border:1px solid rgba(100,116,139,.2); }
  .pill-error  { background:rgba(245,158,11,.1); color:var(--error); border:1px solid rgba(245,158,11,.25); }

  .results { max-width:860px; margin:0 auto; display:flex; flex-direction:column; gap:8px; }
  .card { background:var(--surface); border:1px solid var(--border); border-radius:8px; overflow:hidden; }
  .card.found    { border-left:3px solid var(--found); }
  .card.not_found{ border-left:3px solid var(--border); }
  .card.error    { border-left:3px solid var(--error); }

  .card-header { display:flex; align-items:center; justify-content:space-between; padding:14px 20px; cursor:pointer; user-select:none; }
  .card-header:hover { background:rgba(255,255,255,.02); }
  .card-left  { display:flex; align-items:center; gap:12px; flex-wrap:wrap; }
  .card-right { display:flex; align-items:center; gap:14px; flex-shrink:0; }
  .ssp-name { font-weight:600; font-size:15px; }
  .badge { font-family:'IBM Plex Mono',monospace; font-size:10px; font-weight:600; padding:3px 10px; border-radius:100px; letter-spacing:.08em; text-transform:uppercase; }
  .badge-found    { background:rgba(0,200,150,.15);  color:var(--found); }
  .badge-notfound { background:rgba(100,116,139,.15); color:var(--muted); }
  .badge-error    { background:rgba(245,158,11,.15);  color:var(--error); }
  .match-count { font-family:'IBM Plex Mono',monospace; font-size:11px; color:var(--muted); }
  .url-link { font-family:'IBM Plex Mono',monospace; font-size:10px; color:var(--muted); text-decoration:none; }
  .url-link:hover { color:var(--accent); }
  .chevron { color:var(--muted); font-size:16px; transition:transform .2s; display:inline-block; line-height:1; }
  .chevron.open { transform:rotate(180deg); }

  .card-body { display:none; padding:4px 20px 16px; border-top:1px solid var(--border); }
  .card-body.open { display:block; }
  .entry { margin-top:10px; background:#0d0f14; border:1px solid var(--border); border-radius:6px; padding:12px 16px; }
  .entry-grid { display:grid; grid-template-columns:140px 1fr; gap:5px 12px; font-size:13px; }
  .ekey { font-family:'IBM Plex Mono',monospace; color:var(--muted); font-size:11px; padding-top:2px; }
  .eval { color:var(--text); word-break:break-all; }
  .eval.hi { color:var(--accent); font-weight:600; }
  .err-msg { margin-top:10px; font-family:'IBM Plex Mono',monospace; font-size:12px; color:var(--muted); }

  /* ── COPY TABLE ── */
  .table-section { display:none; max-width:860px; margin:48px auto 0; }
  .copy-banner {
    display:flex; align-items:center; justify-content:space-between;
    background:linear-gradient(135deg,#061a1e 0%,#0a1828 100%);
    border:2px solid var(--accent); border-radius:12px;
    padding:22px 28px; margin-bottom:16px;
    box-shadow:0 0 40px rgba(0,229,255,.2);
  }
  .copy-banner-left { display:flex; flex-direction:column; gap:5px; }
  .copy-banner-title { font-family:'IBM Plex Mono',monospace; font-size:13px; font-weight:600; color:var(--accent); letter-spacing:.12em; text-transform:uppercase; }
  .copy-banner-sub   { font-size:13px; color:var(--muted); }
  .copy-btn {
    background:var(--accent); color:#000; border:none; border-radius:8px;
    padding:16px 32px; font-family:'IBM Plex Mono',monospace; font-size:15px; font-weight:700;
    cursor:pointer; letter-spacing:.04em; display:flex; align-items:center; gap:10px;
    transition:all .2s; box-shadow:0 4px 24px rgba(0,229,255,.45); white-space:nowrap;
  }
  .copy-btn:hover  { transform:translateY(-2px); box-shadow:0 8px 32px rgba(0,229,255,.6); }
  .copy-btn:active { transform:translateY(0); }
  .copy-btn.copied { background:var(--found); box-shadow:0 4px 24px rgba(0,200,150,.45); }

  .summary-table { width:100%; border-collapse:collapse; font-size:13px; background:var(--surface); border:1px solid var(--border); border-radius:8px; overflow:hidden; }
  .summary-table th { font-family:'IBM Plex Mono',monospace; font-size:10px; letter-spacing:.1em; text-transform:uppercase; color:var(--muted); padding:12px 16px; text-align:left; border-bottom:1px solid var(--border); background:rgba(255,255,255,.02); }
  .summary-table td { padding:10px 16px; border-bottom:1px solid rgba(35,39,51,.6); }
  .summary-table tr:last-child td { border-bottom:none; }
  .summary-table tr:hover td { background:rgba(255,255,255,.02); }
  .td-ssp  { font-weight:600; }
  .td-id   { font-family:'IBM Plex Mono',monospace; font-size:12px; color:var(--accent); }
  .td-type { font-family:'IBM Plex Mono',monospace; font-size:10px; font-weight:600; text-transform:uppercase; letter-spacing:.08em; }
  .type-publisher   { color:var(--found); }
  .type-intermediary{ color:#a78bfa; }
  .type-both        { color:var(--accent); }

  .empty-state { max-width:860px; margin:60px auto; text-align:center; color:var(--muted); font-size:14px; }
  .empty-icon  { font-size:40px; margin-bottom:16px; opacity:.3; }

  .sheet-error { max-width:860px; margin:0 auto 24px; background:rgba(245,158,11,.08); border:1px solid rgba(245,158,11,.3); border-radius:8px; padding:12px 18px; font-family:'IBM Plex Mono',monospace; font-size:12px; color:var(--error); display:none; }
</style>
</head>
<body>

<header>
  <div class="logo">&#x25A0; Sellers.json Inspector</div>
  <h1>Domain <span>Lookup</span> Tool</h1>
  <p class="subtitle">SSP list loaded live from Google Sheets</p>
</header>

<div class="search-area">
  <div class="search-box">
    <input type="text" id="domainInput" placeholder="e.g. example.com" autocomplete="off" spellcheck="false"/>
    <button id="searchBtn" onclick="runSearch()">Search</button>
  </div>
</div>

<div class="ssp-count" id="sspCount"></div>
<div class="sheet-error" id="sheetError"></div>
<div class="status-bar" id="statusBar"></div>
<div class="pills" id="pills"></div>
<div class="results" id="results"></div>

<div class="empty-state" id="emptyState">
  <div class="empty-icon">&#x2B21;</div>
  <div>Enter a domain above to begin scanning</div>
</div>

<div class="table-section" id="tableSection">
  <div class="copy-banner">
    <div class="copy-banner-left">
      <span class="copy-banner-title">&#x25A0; Summary Table</span>
      <span class="copy-banner-sub">Ready to paste into Excel or Google Sheets</span>
    </div>
    <button class="copy-btn" id="copyBtn" onclick="copyTable()">
      &#x1F4CB;&nbsp;&nbsp;Copy to Clipboard
    </button>
  </div>
  <table class="summary-table" id="summaryTable">
    <thead><tr><th>SSP Name</th><th>Seller ID</th><th>Seller Type</th></tr></thead>
    <tbody id="tableBody"></tbody>
  </table>
</div>

<script>
var input       = document.getElementById('domainInput');
var statusBar   = document.getElementById('statusBar');
var pillsEl     = document.getElementById('pills');
var resultsEl   = document.getElementById('results');
var emptyState  = document.getElementById('emptyState');
var searchBtn   = document.getElementById('searchBtn');
var tableSection= document.getElementById('tableSection');
var sspCountEl  = document.getElementById('sspCount');
var sheetErrorEl= document.getElementById('sheetError');

// Load SSP count on page load
fetch('/ssps')
  .then(function(r){ return r.json(); })
  .then(function(data){
    if(data.error){
      sheetErrorEl.style.display='block';
      sheetErrorEl.textContent='Could not load SSP list from Google Sheets: ' + data.error;
    } else {
      sspCountEl.innerHTML = 'Scanning <span>' + data.count + ' SSPs</span> loaded from Google Sheets';
    }
  })
  .catch(function(){ });

input.addEventListener('keydown', function(e){ if(e.key==='Enter') runSearch(); });

function runSearch(){
  var domain = input.value.trim();
  if(!domain) return;
  searchBtn.disabled = true;
  statusBar.innerHTML = '<span class="scanning">Scanning sellers.json files for ' + domain + '...</span>';
  pillsEl.innerHTML = '';
  resultsEl.innerHTML = '';
  emptyState.style.display = 'none';
  tableSection.style.display = 'none';

  fetch('/search?domain=' + encodeURIComponent(domain))
    .then(function(r){ return r.json(); })
    .then(function(data){ renderResults(data, domain); })
    .catch(function(err){ statusBar.textContent='Error: '+err.message; searchBtn.disabled=false; });
}

function renderResults(data, domain){
  searchBtn.disabled = false;
  if(data.error){
    statusBar.textContent = 'Error: ' + data.error;
    return;
  }
  var found    = data.filter(function(r){ return r.status==='found'; });
  var notFound = data.filter(function(r){ return r.status==='not_found'; });
  var errors   = data.filter(function(r){ return r.status==='error'; });

  statusBar.textContent = 'Scan complete for "' + domain + '" \u2014 ' + data.length + ' SSPs checked';
  pillsEl.innerHTML =
    '<span class="pill pill-found">&#x2713; ' + found.length + ' Found</span>' +
    '<span class="pill pill-notfound">&#x2014; ' + notFound.length + ' Not found</span>' +
    (errors.length ? '<span class="pill pill-error">&#x26A0; ' + errors.length + ' Errors</span>' : '');

  var sorted = found.concat(notFound).concat(errors);
  resultsEl.innerHTML = sorted.map(function(r,i){ return buildCard(r,i); }).join('');
  buildTable(data);
}

function buildCard(r, i){
  var badge = r.status==='found'
    ? '<span class="badge badge-found">&#x2713; Found</span>'
    : r.status==='error'
    ? '<span class="badge badge-error">&#x26A0; Error</span>'
    : '<span class="badge badge-notfound">&#x2014; Not found</span>';

  var matchCount = r.status==='found'
    ? '<span class="match-count">' + r.matches.length + ' match' + (r.matches.length!==1?'es':'') + ' \u2014 click to expand</span>'
    : '';

  var bodyContent = r.status==='found'
    ? r.matches.map(function(m){ return buildEntry(m); }).join('')
    : r.status==='error'
    ? '<div class="err-msg">Error: ' + r.error + '</div>'
    : '<div class="err-msg">Domain not listed in this sellers.json</div>';

  return '<div class="card ' + r.status + '">' +
    '<div class="card-header" onclick="toggleCard('+i+')">' +
      '<div class="card-left"><span class="ssp-name">' + r.ssp + '</span>' + badge + matchCount + '</div>' +
      '<div class="card-right">' +
        '<a class="url-link" href="' + r.url + '" target="_blank" onclick="event.stopPropagation()">' + r.url + '</a>' +
        '<span class="chevron" id="chev-'+i+'">&#x25BE;</span>' +
      '</div>' +
    '</div>' +
    '<div class="card-body" id="body-'+i+'">' + bodyContent + '</div>' +
  '</div>';
}

function buildEntry(m){
  return '<div class="entry"><div class="entry-grid">' +
    Object.entries(m).map(function(pair){
      var k=pair[0], v=pair[1];
      return '<div class="ekey">'+k+'</div><div class="eval'+(k==='domain'?' hi':'')+'">'+
        (v!==null&&v!==undefined ? v : '<span style="opacity:.4">\u2014</span>')+
      '</div>';
    }).join('') +
  '</div></div>';
}

function toggleCard(i){
  document.getElementById('body-'+i).classList.toggle('open');
  document.getElementById('chev-'+i).classList.toggle('open');
}

function buildTable(data){
  var seen={}, rows=[];
  data.filter(function(r){ return r.status==='found'; }).forEach(function(r){
    r.matches.forEach(function(m){
      var key = r.ssp+'|'+m.seller_id+'|'+(m.seller_type||'').toLowerCase();
      if(seen[key]) return;
      seen[key]=true;
      rows.push({ssp:r.ssp, seller_id:m.seller_id, seller_type:m.seller_type||''});
    });
  });
  if(rows.length===0){ tableSection.style.display='none'; return; }
  tableSection.style.display='block';
  document.getElementById('tableBody').innerHTML = rows.map(function(r){
    var tc = r.seller_type.toLowerCase()==='publisher'    ? 'type-publisher'
           : r.seller_type.toLowerCase()==='intermediary' ? 'type-intermediary'
           : r.seller_type.toLowerCase()==='both'         ? 'type-both' : '';
    return '<tr><td class="td-ssp">'+r.ssp+'</td><td class="td-id">'+r.seller_id+'</td><td class="td-type '+tc+'">'+r.seller_type+'</td></tr>';
  }).join('');
}

function copyTable(){
  var rows = document.querySelectorAll('#summaryTable tr');
  var lines = [];
  rows.forEach(function(row){
    var cols=[];
    row.querySelectorAll('th,td').forEach(function(c){ cols.push(c.textContent.trim()); });
    lines.push(cols.join('\\t'));
  });
  navigator.clipboard.writeText(lines.join('\\n')).then(function(){
    var btn=document.getElementById('copyBtn');
    btn.innerHTML='&#x2713;&nbsp;&nbsp;Copied!';
    btn.classList.add('copied');
    setTimeout(function(){ btn.innerHTML='&#x1F4CB;&nbsp;&nbsp;Copy to Clipboard'; btn.classList.remove('copied'); },2500);
  });
}
</script>
</body>
</html>"""


# ── HTTP Handler ──────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode())

        elif parsed.path == "/ssps":
            ssps = fetch_ssps_from_sheet()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            if ssps:
                self.wfile.write(json.dumps({"count": len(ssps)}).encode())
            else:
                self.wfile.write(json.dumps({"error": "Could not load sheet"}).encode())

        elif parsed.path == "/search":
            params = parse_qs(parsed.query)
            domain = params.get("domain", [""])[0].strip()
            if not domain:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps([]).encode())
                return
            ssps = fetch_ssps_from_sheet()
            if not ssps:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": "Could not load SSP list from Google Sheets"}).encode())
                return
            results = search_all(ssps, domain)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(results).encode())

        else:
            self.send_response(404)
            self.end_headers()


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import os
    PORT = int(os.environ.get("PORT", 8765))
    print("")
    print("  SUCCESS - Sellers.json Lookup Tool is running!")
    print("")
    print(f"  Open your browser: http://localhost:{PORT}")
    print("")
    print("  Press Ctrl+C to stop.")
    print("")
    server = HTTPServer(("0.0.0.0", PORT), Handler)
    server.serve_forever()
