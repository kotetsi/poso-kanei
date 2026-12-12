"""Δοκιμές του sportarena_inbox.py απέναντι σε ψεύτικο OpenCart και ψεύτικο GitHub."""
import sys, json, base64, importlib.util, io, contextlib
sys.path.insert(0, "/home/claude/tests")
import mock_opencart as M

spec = importlib.util.spec_from_file_location("sai", "/home/claude/repo-poso/laptop/sportarena_inbox.py")
sai = importlib.util.module_from_spec(spec); spec.loader.exec_module(sai)
res = []
def check(n, c, x=""):
    res.append(bool(c)); print(("✅ " if c else "❌ ") + n + (f"  [{x}]" if x else ""))

class FakeInbox:
    def __init__(self, items): self.files = items; self.written = {}
    def get_bytes(self, path): return self.files[path]
    def put_text(self, path, text, message): self.written[path] = json.loads(text)
    def pending(self):
        dirs = sorted({p.rsplit("/", 1)[0] for p in self.files if p.endswith("product.json")})
        return [d for d in dirs if d + "/result.json" not in self.files and d + "/result.json" not in self.written]

def product(**kw):
    p = {"version": 1, "status": 0, "title_gr": "Ρόμα φούτερ με κουκούλα Heritage, κόκκινο", "title_en": "AS Roma Heritage hoodie, red",
         "desc_gr": "Φούτερ Ρόμα.\nΜε κουκούλα.", "desc_en": "AS Roma hoodie.", "category_path": "Ιταλική Σέριε Α > Ρόμα",
         "team_gr": "Ρόμα", "league_gr": "Ιταλική Σέριε Α", "manufacturer": "SPORTARENA", "model": "ROMA-HOOD-RED",
         "price": 34.9, "special": 29.9, "availability": "Παράδοση σε 3-4 εργάσιμες",
         "sizes": {"S": 0, "M": 2, "L": 3, "XL": 0, "XXL": 0}, "quantity": 5, "images": ["foto1.jpg", "foto2.jpg"]}
    p.update(kw); return p

srv = M.start(8799)
BASE = "http://127.0.0.1:8799/admin/"
cfg = dict(sai.DEFAULTS)

# login
a = sai.Admin(BASE, "admin", "wrong")
try:
    a.login(); check("Λάθος κωδικός → σταματάει", False)
except SystemExit as e:
    check("Λάθος κωδικός → σταματάει με μήνυμα", "κωδικός" in str(e))
a = sai.Admin(BASE, "admin", "secret"); a.login()
check("Σύνδεση και token", a.token == M.TOKEN and a.token_key == "token")
form = a.product_form()
check("Βρίσκει γλώσσες ελ=2, en=1", form["langs"] == {"el": 2, "en": 1}, str(form["langs"]))
check("Βρίσκει διαθεσιμότητες", "Παράδοση σε 3-4 εργάσιμες" in form["stock"])
check("Βρίσκει ομάδες πελατών από το JavaScript", form["groups"] == {"1": "Πελάτης Λιανικής", "3": "Πελάτης Χονδρικής"}, str(form["groups"]))
check("SEO τύπος keyword (2.x)", form["seo_style"] == "keyword")
cat, alts = a.find_category("Ιταλική Σέριε Α > Ρόμα")
check("Κατηγορία με διαδρομή", cat and cat["category_id"] == "101")
cat, alts = a.find_category("Λίβερπουλ")
check("Διπλή κατηγορία χωρίς πρωτάθλημα → δεν μαντεύει", cat is None and len(alts) == 2, str(alts))
cat, alts = a.find_category("Αγγλική Πρέμιερ Λιγκ > Λίβερπουλ")
check("Διπλή κατηγορία με πρωτάθλημα → σωστή", cat and cat["category_id"] == "201")
check("Κατασκευαστής χωρίς διάκριση πεζών", a.find_manufacturer("sportarena")["manufacturer_id"] == "7")

img = b"\xff\xd8\xff" + b"0" * 1000
items = {"queue/A/product.json": json.dumps(product()).encode(), "queue/A/foto1.jpg": img, "queue/A/foto2.jpg": img,
         "queue/B/product.json": json.dumps(product(model="LIV-X", category_path="Λίβερπουλ", images=[])).encode(),
         "queue/C/product.json": json.dumps(product(model="BAD-MFR", manufacturer="ΑΓΝΩΣΤΗ", images=[])).encode(),
         "queue/D/product.json": json.dumps(product(model="BAD-SIZE", sizes={"M": 1, "XXXL": 2}, images=[])).encode(),
         "queue/E/product.json": json.dumps(product(model="SCARF-1", sizes=None, quantity=4, special=None, images=[])).encode(),
         "queue/F/product.json": json.dumps(product(model="DONE-1")).encode(), "queue/F/result.json": b"{}"}
inbox = FakeInbox(items)
check("Αγνοεί όσα έχουν ήδη αποτέλεσμα", inbox.pending() == ["queue/A", "queue/B", "queue/C", "queue/D", "queue/E"])

# δοκιμή (dry) δεν γράφει
out = io.StringIO()
with contextlib.redirect_stdout(out):
    r = sai.process(a, inbox, form, cfg, "queue/A", dry=True)
check("--dokimi δεν δημιουργεί προϊόν", r["ok"] and not M.STATE["products"] and not M.STATE["uploads"])

with contextlib.redirect_stdout(out):
    rA = sai.process(a, inbox, form, cfg, "queue/A", dry=False)
check("Δημιουργία προϊόντος", rA.get("ok") and rA.get("product_id") == 500, str(rA))
post = M.STATE["posts"][-1]; d = {}
for k, v in post: d.setdefault(k, []).append(v)
g = lambda k: d.get(k, [None])[0]
check("ΑΝΕΝΕΡΓΟ (status=0) παρότι η φόρμα είχε «Ενεργό»", g("status") == "0")
check("Ελληνικός τίτλος στη σωστή γλώσσα", g("product_description[2][name]") == "Ρόμα φούτερ με κουκούλα Heritage, κόκκινο")
check("Αγγλικός τίτλος στην αγγλική", g("product_description[1][name]") == "AS Roma Heritage hoodie, red")
check("Περιγραφή σε παραγράφους HTML", g("product_description[2][description]") == "<p>Φούτερ Ρόμα.</p><p>Με κουκούλα.</p>")
check("Τιμή, κωδικός, ποσότητα", g("price") == "34.9000" and g("model") == "ROMA-HOOD-RED" and g("quantity") == "5")
check("Κατασκευαστής", g("manufacturer_id") == "7")
check("Διαθεσιμότητα 3-4 εργάσιμες", g("stock_status_id") == "8")
check("Κατηγορία μόνο Ρόμα", d.get("product_category[]") == ["101"])
check("Μόνο στο sportarena.gr (όχι Greenstore)", d.get("product_store[]") == ["0"])
check("Κρατάει άγνωστα πεδία της φόρμας", g("custom_required_field") == "keep-me" and g("tax_class_id") == "9")
check("Κύρια εικόνα + 2η εικόνα", g("image", ).startswith("catalog/inbox/roma-hood-red-") and g("product_image[0][image]").endswith("-2.jpg"))
check("Ανέβηκαν 2 εικόνες στον φάκελο inbox", len(M.STATE["uploads"]) == 2 and M.STATE["uploads"][0][0] == "inbox")
sizes = {g(f"product_option[0][product_option_value][{i}][option_value_id]"): g(f"product_option[0][product_option_value][{i}][quantity]") for i in range(5) if g(f"product_option[0][product_option_value][{i}][option_value_id]")}
check("Μεγέθη: S/XL/XXL=0, M=2, L=3", sizes == {"40": "0", "41": "2", "42": "3", "43": "0", "44": "0"}, str(sizes))
check("Ειδική τιμή για Λιανική και Χονδρική", d.get("product_special[0][price]") == ["29.9000"] and g("product_special[1][customer_group_id]") == "3")
check("SEO λέξη από τον αγγλικό τίτλο", g("keyword") == "as-roma-heritage-hoodie-red-roma-hood-red")

with contextlib.redirect_stdout(out):
    rA2 = sai.process(a, inbox, form, cfg, "queue/A", dry=False)
check("Δεν δημιουργεί διπλό με ίδιο κωδικό", not rA2["ok"] and "υπάρχει ήδη" in rA2["error"])
with contextlib.redirect_stdout(out):
    rB = sai.process(a, inbox, form, cfg, "queue/B", dry=False)
check("Ασαφής κατηγορία → λέει τις επιλογές", not rB["ok"] and "Champions League" in rB["error"], rB.get("error", "")[:90])
with contextlib.redirect_stdout(out):
    rC = sai.process(a, inbox, form, cfg, "queue/C", dry=False)
check("Άγνωστος κατασκευαστής → δεν ανεβαίνει", not rC["ok"] and "κατασκευαστή" in rC["error"])
with contextlib.redirect_stdout(out):
    rD = sai.process(a, inbox, form, cfg, "queue/D", dry=False)
check("Μέγεθος που δεν υπάρχει → δεν ανεβαίνει", not rD["ok"] and "XXXL" in rD["error"])
n0 = len(M.STATE["posts"])
with contextlib.redirect_stdout(out):
    rE = sai.process(a, inbox, form, cfg, "queue/E", dry=False)
dE = dict(M.STATE["posts"][-1])
check("Προϊόν χωρίς μεγέθη (κασκόλ): ποσότητα 4, χωρίς επιλογή, χωρίς ειδική", rE["ok"] and dE.get("quantity") == "4" and not any(k.startswith("product_option") for k in dE) and not any(k.startswith("product_special") for k in dE))
check("Συνολικά δημιουργήθηκαν μόνο 2 προϊόντα", len(M.STATE["products"]) == 2)
srv.shutdown()
print(f"\n{sum(res)}/{len(res)} πέρασαν")
sys.exit(0 if all(res) else 1)
