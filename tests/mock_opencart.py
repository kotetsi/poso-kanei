"""Ψεύτικο admin OpenCart 2.x για δοκιμές του sportarena_inbox.py."""
import json, re, threading, html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from email.parser import BytesParser
from email.policy import default as email_default

TOKEN = "Ab12Cd34Ef56Gh78Ij90Kl12Mn34Op56"
STATE = {"products": [], "uploads": [], "folders": [], "posts": []}
CATS = [{"category_id": "101", "name": "Σύλλογοι &gt; Ιταλική Σέριε Α &gt; Ρόμα"},
        {"category_id": "102", "name": "Σύλλογοι &gt; Ιταλική Σέριε Α"},
        {"category_id": "201", "name": "Σύλλογοι &gt; Αγγλική Πρέμιερ Λιγκ &gt; Λίβερπουλ"},
        {"category_id": "202", "name": "Champions League &gt; Λίβερπουλ"}]
MFRS = [{"manufacturer_id": "7", "name": "SPORTARENA"}, {"manufacturer_id": "8", "name": "ADIDAS"}]
OPT = {"option_id": "11", "name": "Μέγεθος", "type": "select", "category": "Επιλογή",
       "option_value": [{"option_value_id": str(40 + i), "name": n, "image": ""} for i, n in enumerate(["S", "M", "L", "XL", "XXL"])]}

FORM = """<html><body>
<form action="http://127.0.0.1:8799/admin/index.php?route=catalog/product/add&amp;token=%s" method="post" enctype="multipart/form-data" id="form-product">
<ul class="nav nav-tabs" id="language">
 <li><a href="#language2" data-toggle="tab"><img src="view/image/flags/gr.png" title="Ελληνικά" /> Ελληνικά</a></li>
 <li><a href="#language1" data-toggle="tab"><img src="language/en-gb/en-gb.png" title="English" /> English</a></li>
</ul>
<input type="text" name="product_description[2][name]" value="" />
<textarea name="product_description[2][description]"></textarea>
<input type="text" name="product_description[2][meta_title]" value="" />
<textarea name="product_description[2][meta_description]"></textarea>
<textarea name="product_description[2][meta_keyword]"></textarea>
<input type="text" name="product_description[2][tag]" value="" />
<input type="text" name="product_description[1][name]" value="" />
<textarea name="product_description[1][description]"></textarea>
<input type="text" name="product_description[1][meta_title]" value="" />
<textarea name="product_description[1][meta_description]"></textarea>
<textarea name="product_description[1][meta_keyword]"></textarea>
<input type="text" name="product_description[1][tag]" value="" />
<input type="text" name="model" value="" /><input type="text" name="sku" value="" />
<input type="text" name="price" value="" />
<select name="tax_class_id"><option value="0">--- Κανένα ---</option><option value="9" selected="selected">ΦΠΑ 24%%</option></select>
<input type="text" name="quantity" value="1" /><input type="text" name="minimum" value="1" />
<select name="subtract"><option value="1" selected="selected">Ναι</option><option value="0">Όχι</option></select>
<select name="stock_status_id"><option value="7" selected="selected">Άμεσα διαθέσιμο</option><option value="8">Παράδοση σε 3-4 εργάσιμες</option><option value="9">10-12 ημέρες</option></select>
<input type="radio" name="shipping" value="1" checked="checked" />
<input type="text" name="keyword" value="" />
<input type="text" name="date_available" value="2026-12-12" />
<select name="status"><option value="1" selected="selected">Ενεργό</option><option value="0">Ανενεργό</option></select>
<input type="text" name="manufacturer" value="" /><input type="hidden" name="manufacturer_id" value="0" />
<input type="checkbox" name="product_store[]" value="0" checked="checked" />
<input type="checkbox" name="product_store[]" value="7" />
<input type="hidden" name="image" value="" id="input-image" />
<input type="text" name="custom_required_field" value="keep-me" />
<input type="submit" value="Αποθήκευση" />
</form>
<script>
function addSpecial() {
  html += '  <td class="text-left"><select name="product_special[' + special_row + '][customer_group_id]" class="form-control">';
  html += '      <option value="1">Πελάτης Λιανικής</option>';
  html += '      <option value="3">Πελάτης Χονδρικής</option>';
  html += '  </select></td>';
}
</script></body></html>""" % TOKEN


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, body, ctype="text/html; charset=utf-8", code=200, headers=None):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def q(self):
        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

    def authed(self):
        return self.q().get("token") == TOKEN

    def do_GET(self):
        q = self.q(); route = q.get("route", "")
        if route == "" or route == "common/login":
            return self._send('<form><input name="username"><input name="password" type="password"></form>')
        if not self.authed():
            return self._send("login", code=200)
        if route == "common/dashboard":
            return self._send("dashboard")
        if route == "catalog/product/add":
            return self._send(FORM)
        if route == "catalog/option/autocomplete":
            return self._send(json.dumps([OPT] if q.get("filter_name", "").lower().startswith("μέγ") else []), "application/json")
        if route == "catalog/manufacturer/autocomplete":
            f = q.get("filter_name", "").lower()
            return self._send(json.dumps([m for m in MFRS if m["name"].lower().startswith(f)]), "application/json")
        if route == "catalog/category/autocomplete":
            f = q.get("filter_name", "")
            return self._send(json.dumps([c for c in CATS if f in html.unescape(c["name"])]), "application/json")
        if route == "catalog/product":
            fm = q.get("filter_model", "")
            rows = "".join(f'<tr><td>{p["model"]}</td><td><a href="index.php?route=catalog/product/edit&amp;token={TOKEN}&amp;product_id={p["id"]}">edit</a></td></tr>'
                           for p in STATE["products"] if not fm or p["model"].startswith(fm))
            return self._send(f"<table>{rows}</table>")
        return self._send("?", code=404)

    def do_POST(self):
        q = self.q(); route = q.get("route", "")
        n = int(self.headers.get("Content-Length", 0))
        if route == "common/login":
            body = parse_qs(self.rfile.read(n).decode())
            if body.get("username", [""])[0] == "admin" and body.get("password", [""])[0] == "secret":
                return self._send("", code=302, headers={"Location": f"/admin/index.php?route=common/dashboard&token={TOKEN}"})
            return self._send("Λάθος στοιχεία")
        if not self.authed():
            return self._send("login")
        if route == "common/filemanager/folder":
            STATE["folders"].append(parse_qs(self.rfile.read(n).decode()).get("folder", [""])[0])
            return self._send(json.dumps({"success": "ok"}), "application/json")
        if route == "common/filemanager/upload":
            raw = self.rfile.read(n)
            msg = BytesParser(policy=email_default).parsebytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + raw)
            part = [pt for pt in msg.iter_parts() if pt.get_param("name", header="content-disposition") == "file[]"][0]
            STATE["uploads"].append((q.get("directory"), part.get_filename(), len(part.get_payload(decode=True))))
            return self._send(json.dumps({"success": "Ανέβηκε"}), "application/json")
        if route == "catalog/product/add":
            raw = self.rfile.read(n).decode()
            pairs = [(k, v) for k, vs in parse_qs(raw, keep_blank_values=True).items() for v in vs]
            STATE["posts"].append(pairs)
            d = dict(pairs)
            if not d.get("product_description[2][name]"):
                return self._send('<div class="text-danger">Το όνομα είναι υποχρεωτικό</div>' + FORM)
            pid = 500 + len(STATE["products"])
            STATE["products"].append({"id": pid, "model": d.get("model")})
            return self._send("", code=302, headers={"Location": f"/admin/index.php?route=catalog/product&token={TOKEN}"})
        return self._send("?", code=404)


def start(port=8799):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
