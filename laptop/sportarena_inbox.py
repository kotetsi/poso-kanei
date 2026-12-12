#!/usr/bin/env python3
"""
Sport Arena inbox → OpenCart (ανενεργά προϊόντα)
================================================
Διαβάζει τα προϊόντα που στέλνει η εφαρμογή «Πόσο κάνει;» (καρτέλα Sport Arena)
στο ιδιωτικό GitHub repository, και τα δημιουργεί ΑΝΕΝΕΡΓΑ στο admin του
sportarena.gr, μπαίνοντας με τον δικό σου χρήστη. Δεν χρησιμοποιεί AI.

Χρήση:
  python sportarena_inbox.py --elegxos   # μόνο έλεγχος: συνδέεται και διαβάζει, ΔΕΝ γράφει τίποτα
  python sportarena_inbox.py --dokimi    # δείχνει τι θα ανέβαινε για κάθε προϊόν, χωρίς να ανεβάσει
  python sportarena_inbox.py             # ανεβάζει όσα περιμένουν (ανενεργά)

Την πρώτη φορά ζητάει: GitHub token, όνομα χρήστη admin και κωδικό.
Ο κωδικός φυλάγεται στο ασφαλές αποθετήριο κωδικών του υπολογιστή (keyring),
όχι σε αρχείο.
"""
import argparse, base64, datetime, getpass, html, io, json, os, re, sys, time, unicodedata
from urllib.parse import urljoin, urlparse, parse_qs

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    print("Λείπουν βιβλιοθήκες. Τρέξε:  pip install requests beautifulsoup4 keyring")
    sys.exit(1)
try:
    import keyring
except ImportError:
    keyring = None

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
DEFAULTS = {
    "admin_url": "https://www.sportarena.gr/admin/",
    "admin_user": "",
    "github_repo": "kotetsi/sportarena-inbox",
    "image_folder": "inbox",           # φάκελος μέσα στο image/catalog/
    "size_option_names": ["Μέγεθος", "Μέγεθος ρούχων", "Size"],
    "store_ids": [0],                  # μόνο sportarena.gr (όχι Greenstore κ.λπ.)
    "special_customer_group_ids": [],  # κενό = όλες οι ομάδες πελατών που βρει η φόρμα
    "tax_class_name": "",              # κενό = ό,τι έχει η φόρμα από προεπιλογή
}
KR_SERVICE = "sportarena-inbox"


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- ρυθμίσεις
def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG):
        with open(CONFIG, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def save_config(cfg):
    safe = {k: v for k, v in cfg.items() if k not in ("admin_password", "github_token")}
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(safe, f, ensure_ascii=False, indent=2)


def secret(name, prompt):
    val = os.environ.get("SA_" + name.upper())
    if val:
        return val
    if keyring:
        val = keyring.get_password(KR_SERVICE, name)
        if val:
            return val
    val = getpass.getpass(prompt)
    if keyring and val:
        keyring.set_password(KR_SERVICE, name, val)
    elif val:
        log("  (Προσοχή: δεν υπάρχει το keyring, οπότε θα ξαναζητηθεί την επόμενη φορά. pip install keyring)")
    return val


# ---------------------------------------------------------------- GitHub
class Inbox:
    def __init__(self, repo, token):
        self.repo, self.s = repo, requests.Session()
        self.s.headers.update({"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                               "X-GitHub-Api-Version": "2022-11-28"})

    def _url(self, path):
        return f"https://api.github.com/repos/{self.repo}/contents/{path}"

    def ls(self, path):
        r = self.s.get(self._url(path))
        if r.status_code == 404:
            return []
        r.raise_for_status()
        return r.json()

    def get_bytes(self, path):
        r = self.s.get(self._url(path), headers={"Accept": "application/vnd.github.raw"})
        r.raise_for_status()
        return r.content

    def put_text(self, path, text, message):
        sha = None
        r = self.s.get(self._url(path))
        if r.ok:
            sha = r.json().get("sha")
        body = {"message": message, "content": base64.b64encode(text.encode("utf-8")).decode()}
        if sha:
            body["sha"] = sha
        r = self.s.put(self._url(path), json=body)
        r.raise_for_status()

    def check(self):
        r = self.s.get(f"https://api.github.com/repos/{self.repo}")
        if not r.ok:
            raise SystemExit(f"GitHub: δεν βλέπω το {self.repo} ({r.status_code}). Έλεγξε το token.")
        if not r.json().get("permissions", {}).get("push"):
            raise SystemExit("GitHub: το token δεν μπορεί να γράψει (χρειάζεται Contents: Read and write).")

    def pending(self):
        out = []
        for d in self.ls("queue"):
            if d.get("type") != "dir":
                continue
            names = {f["name"] for f in self.ls(d["path"])}
            if "product.json" in names and "result.json" not in names:
                out.append(d["path"])
        return sorted(out)


# ---------------------------------------------------------------- OpenCart admin
def slugify(text):
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t[:80] or "product"


def norm(s):
    s = html.unescape(s or "")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


class Admin:
    def __init__(self, base, user, password):
        self.base = base if base.endswith("/") else base + "/"
        self.user, self.password = user, password
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": "Mozilla/5.0 (SportArenaInbox)"})
        self.token_key, self.token = None, None

    def u(self, route, **params):
        q = "&".join([f"route={route}", f"{self.token_key}={self.token}"] + [f"{k}={requests.utils.quote(str(v))}" for k, v in params.items()])
        return self.base + "index.php?" + q

    def login(self):
        r = self.s.get(self.base)
        r = self.s.post(self.base + "index.php?route=common/login",
                        data={"username": self.user, "password": self.password}, allow_redirects=True)
        for key in ("user_token", "token"):
            m = re.search(r"[?&]" + key + r"=([A-Za-z0-9]+)", r.url) or re.search(key + r"=([A-Za-z0-9]{20,})", r.text)
            if m:
                self.token_key, self.token = key, m.group(1)
                return
        raise SystemExit("Admin: δεν έγινε σύνδεση. Λάθος όνομα/κωδικός; (για νέο κωδικό: --neos-kodikos)")

    def get_json(self, route, **params):
        r = self.s.get(self.u(route, **params))
        r.raise_for_status()
        try:
            return r.json()
        except ValueError:
            return []

    # ---------- τι ξέρει η φόρμα ----------
    def product_form(self):
        r = self.s.get(self.u("catalog/product/add"))
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        form = soup.find("form", id="form-product") or soup.find("form")
        if not form:
            raise SystemExit("Admin: δεν βρήκα τη φόρμα προϊόντος (μήπως ο χρήστης δεν έχει δικαίωμα σε Κατάλογος > Προϊόντα;)")
        action = html.unescape(form.get("action") or self.u("catalog/product/add"))
        fields = []  # λίστα (όνομα, τιμή) — κρατάει τις προεπιλογές της φόρμας
        for el in form.find_all(["input", "select", "textarea"]):
            name = el.get("name")
            if not name:
                continue
            if el.name == "input":
                t = (el.get("type") or "text").lower()
                if t in ("checkbox", "radio"):
                    if el.has_attr("checked"):
                        fields.append((name, el.get("value", "on")))
                elif t in ("submit", "button", "file", "image"):
                    continue
                else:
                    fields.append((name, el.get("value", "")))
            elif el.name == "select":
                opt = el.find("option", selected=True) or el.find("option")
                fields.append((name, opt.get("value", "") if opt else ""))
            else:
                fields.append((name, el.text or ""))
        # γλώσσες: product_description[ID][name]
        lang_ids = sorted({int(m.group(1)) for n, _ in fields for m in [re.match(r"product_description\[(\d+)\]\[name\]", n)] if m})
        langs = {}
        for a in soup.select('a[href^="#language"]'):
            m = re.match(r"#language(\d+)", a.get("href", ""))
            if not m:
                continue
            lid = int(m.group(1))
            img = a.find("img")
            label = (a.get_text(" ") + " " + (img.get("src", "") if img else "") + " " + (img.get("title", "") if img else "")).lower()
            if "en" in re.findall(r"[a-z]+", label) or "english" in label or "en-gb" in label or "/en" in label:
                langs.setdefault("en", lid)
            elif "el" in re.findall(r"[a-z]+", label) or "gr" in label or "ελλην" in label:
                langs.setdefault("el", lid)
        if lang_ids and "el" not in langs:
            langs["el"] = lang_ids[0]
        if len(lang_ids) > 1 and "en" not in langs:
            langs["en"] = [i for i in lang_ids if i != langs["el"]][0]
        stock = {}
        sel = form.find("select", attrs={"name": "stock_status_id"})
        if sel:
            for o in sel.find_all("option"):
                stock[o.get_text(strip=True)] = o.get("value")
        tax = {}
        sel = form.find("select", attrs={"name": "tax_class_id"})
        if sel:
            for o in sel.find_all("option"):
                tax[o.get_text(strip=True)] = o.get("value")
        # ομάδες πελατών από το πρότυπο της ειδικής τιμής (μέσα σε JavaScript)
        groups = {}
        m = re.search(r"product_special\[' \+ special_row \+ '\]\[customer_group_id\][^>]*>(.*?)</select>", r.text, re.S)
        if m:
            for gid, gname in re.findall(r'<option value="(\d+)"[^>]*>([^<]+)</option>', m.group(1).replace("\\'", "'").replace('\\"', '"')):
                groups[gid] = html.unescape(gname.strip())
        seo_style = "seo_url" if any(n.startswith("product_seo_url") for n, _ in fields) or "product_seo_url[" in r.text else "keyword"
        return {"action": action, "fields": fields, "langs": langs, "lang_ids": lang_ids, "stock": stock,
                "tax": tax, "groups": groups, "seo_style": seo_style}

    def find_option(self, names):
        for nm in names:
            for o in self.get_json("catalog/option/autocomplete", filter_name=nm):
                if norm(o.get("name")) == norm(nm):
                    return o
        return None

    def find_manufacturer(self, name):
        for m in self.get_json("catalog/manufacturer/autocomplete", filter_name=name):
            if norm(m.get("name")) == norm(name):
                return m
        return None

    def find_category(self, path):
        """path: «Ιταλική Σέριε Α > Ρόμα». Ψάχνει με το τελευταίο κομμάτι και ταιριάζει το τέλος της διαδρομής."""
        parts = [p.strip() for p in re.split(r">|›|/", path) if p.strip()]
        if not parts:
            return None, []
        want = [norm(p) for p in parts]
        found = self.get_json("catalog/category/autocomplete", filter_name=parts[-1], limit=50)
        cands = []
        for c in found:
            cpath = [norm(x) for x in re.split(r"&gt;|>", html.unescape(c.get("name", ""))) if x.strip()]
            if cpath and cpath[-1] == want[-1]:
                cands.append((c, cpath))
        exact = [c for c, cp in cands if cp[-len(want):] == want]
        if len(exact) == 1:
            return exact[0], []
        if len(exact) > 1:
            return None, [html.unescape(c["name"]) for c in exact]
        if len(cands) == 1 and len(want) == 1:
            return cands[0][0], []
        return None, [html.unescape(c["name"]) for c, _ in cands]

    def product_exists(self, model):
        r = self.s.get(self.u("catalog/product", filter_model=model))
        soup = BeautifulSoup(r.text, "html.parser")
        for td in soup.find_all("td"):
            if td.get_text(strip=True) == model:
                return True
        return False

    def ensure_folder(self, folder):
        self.s.post(self.u("common/filemanager/folder", directory=""), data={"folder": folder})

    def upload_image(self, folder, filename, data):
        r = self.s.post(self.u("common/filemanager/upload", directory=folder),
                        files={"file[]": (filename, data, "image/jpeg")})
        try:
            j = r.json()
        except ValueError:
            j = {"error": r.text[:200]}
        if j.get("error"):
            raise RuntimeError("Ανέβασμα εικόνας: " + html.unescape(str(j["error"])))
        return f"catalog/{folder}/{filename}"

    def find_product_id(self, model):
        r = self.s.get(self.u("catalog/product", filter_model=model))
        m = re.search(r"product_id=(\d+)", r.text)
        return int(m.group(1)) if m else None


# ---------------------------------------------------------------- χτίσιμο φόρμας
def build_post(form, p, opt, mfr, cat, images, cfg):
    fields = [(n, v) for n, v in form["fields"]
              if not n.startswith(("product_category", "product_store", "product_option", "product_special",
                                   "product_image", "product_discount", "product_related"))]
    d = dict()
    order = []
    for n, v in fields:
        if n not in d:
            order.append(n)
        d[n] = v

    def setf(n, v):
        if n not in d:
            order.append(n)
        d[n] = "" if v is None else str(v)

    L = form["langs"]
    texts = {"el": (p["title_gr"], p["desc_gr"]), "en": (p.get("title_en") or p["title_gr"], p.get("desc_en") or p["desc_gr"])}
    for code, lid in L.items():
        title, desc = texts.get(code, texts["el"])
        desc_html = "".join(f"<p>{html.escape(line)}</p>" for line in desc.split("\n") if line.strip())
        setf(f"product_description[{lid}][name]", title)
        setf(f"product_description[{lid}][description]", desc_html)
        setf(f"product_description[{lid}][meta_title]", title)
        setf(f"product_description[{lid}][meta_description]", desc.split("\n")[0][:155])
        setf(f"product_description[{lid}][tag]", ", ".join(x for x in [p.get("team_gr")] if x))
    setf("model", p["model"])
    setf("price", f'{p["price"]:.4f}')
    setf("quantity", int(p.get("quantity") or 0))
    setf("subtract", 1)
    setf("status", 0)                       # ΠΑΝΤΑ ανενεργό
    setf("date_available", datetime.date.today().isoformat())
    if mfr:
        setf("manufacturer_id", mfr["manufacturer_id"])
        setf("manufacturer", html.unescape(mfr["name"]))
    stock_id = None
    for name, sid in form["stock"].items():
        if norm(name) == norm(p.get("availability", "")):
            stock_id = sid
    if stock_id:
        setf("stock_status_id", stock_id)
    if cfg.get("tax_class_name"):
        for name, tid in form["tax"].items():
            if norm(name) == norm(cfg["tax_class_name"]):
                setf("tax_class_id", tid)
    slug = slugify(p.get("title_en") or p["title_gr"]) + "-" + slugify(p["model"])
    if form["seo_style"] == "keyword":
        setf("keyword", slug)
    else:
        for store in cfg["store_ids"]:
            for code, lid in L.items():
                setf(f"product_seo_url[{store}][{lid}]", slug + ("" if code == "el" else "-en"))
    if images:
        setf("image", images[0])

    post = [(n, d[n]) for n in order]
    post.append(("product_category[]", str(cat["category_id"])))
    for st in cfg["store_ids"]:
        post.append(("product_store[]", str(st)))
    for i, img in enumerate(images[1:]):
        post += [(f"product_image[{i}][image]", img), (f"product_image[{i}][sort_order]", str(i + 1))]
    if p.get("sizes") and opt:
        vals = {norm(v["name"]): v for v in opt.get("option_value", [])}
        post += [("product_option[0][product_option_id]", ""), ("product_option[0][name]", html.unescape(opt["name"])),
                 ("product_option[0][option_id]", str(opt["option_id"])), ("product_option[0][type]", opt.get("type", "select")),
                 ("product_option[0][required]", "1")]
        j = 0
        for size, qty in p["sizes"].items():
            v = vals.get(norm(size))
            if not v:
                continue
            pre = f"product_option[0][product_option_value][{j}]"
            post += [(pre + "[option_value_id]", str(v["option_value_id"])), (pre + "[product_option_value_id]", ""),
                     (pre + "[quantity]", str(int(qty))), (pre + "[subtract]", "1"),
                     (pre + "[price_prefix]", "+"), (pre + "[price]", "0"),
                     (pre + "[points_prefix]", "+"), (pre + "[points]", "0"),
                     (pre + "[weight_prefix]", "+"), (pre + "[weight]", "0")]
            j += 1
    if p.get("special"):
        gids = cfg["special_customer_group_ids"] or list(form["groups"].keys()) or ["1"]
        for k, gid in enumerate(gids):
            pre = f"product_special[{k}]"
            post += [(pre + "[customer_group_id]", str(gid)), (pre + "[priority]", "1"),
                     (pre + "[price]", f'{p["special"]:.4f}'), (pre + "[date_start]", ""), (pre + "[date_end]", "")]
    return post


def missing_sizes(p, opt):
    if not p.get("sizes"):
        return []
    have = {norm(v["name"]) for v in (opt or {}).get("option_value", [])}
    return [s for s, q in p["sizes"].items() if q and norm(s) not in have]


# ---------------------------------------------------------------- κύρια ροή
def process(admin, inbox, form, cfg, path, dry):
    p = json.loads(inbox.get_bytes(path + "/product.json").decode("utf-8"))
    tag = f'{p.get("model")} — {p.get("title_gr")}'
    log(f"\n▶ {tag}")
    problems = []
    for k in ("title_gr", "model", "price", "category_path", "manufacturer"):
        if not p.get(k):
            problems.append(f"λείπει το «{k}»")
    if problems:
        return {"ok": False, "error": "; ".join(problems)}
    if admin.product_exists(p["model"]):
        return {"ok": False, "error": f"υπάρχει ήδη προϊόν με κωδικό {p['model']} — δεν το ξαναδημιούργησα"}
    cat, alts = admin.find_category(p["category_path"])
    if not cat:
        msg = f"δεν βρήκα κατηγορία «{p['category_path']}»"
        if alts:
            msg += " — πιθανές: " + " | ".join(alts[:5])
        return {"ok": False, "error": msg + ". Διόρθωσε την κατηγορία και ξαναστείλ' το."}
    mfr = admin.find_manufacturer(p["manufacturer"])
    if not mfr:
        return {"ok": False, "error": f"δεν βρήκα κατασκευαστή «{p['manufacturer']}» στο admin"}
    opt = admin.find_option(cfg["size_option_names"]) if p.get("sizes") else None
    if p.get("sizes") and not opt:
        return {"ok": False, "error": "δεν βρήκα επιλογή μεγέθους στο admin (" + ", ".join(cfg["size_option_names"]) + ")"}
    miss = missing_sizes(p, opt)
    if miss:
        return {"ok": False, "error": "τα μεγέθη " + ", ".join(miss) + " δεν υπάρχουν στην επιλογή μεγέθους του admin"}
    log(f"  κατηγορία: {html.unescape(cat['name'])}  |  κατασκευαστής: {html.unescape(mfr['name'])}"
        f"  |  τιμή: {p['price']}" + (f" (ειδική {p['special']})" if p.get("special") else "")
        + f"  |  ποσότητα: {p.get('quantity')}" + (f"  |  μεγέθη: {p['sizes']}" if p.get("sizes") else ""))
    if dry:
        return {"ok": True, "dry": True}
    images = []
    admin.ensure_folder(cfg["image_folder"])
    base = slugify(p["model"]) + "-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    for i, name in enumerate(p.get("images") or []):
        data = inbox.get_bytes(f"{path}/{name}")
        images.append(admin.upload_image(cfg["image_folder"], f"{base}-{i + 1}.jpg", data))
        log(f"  εικόνα {i + 1}: {images[-1]}")
    post = build_post(form, p, opt, mfr, cat, images, cfg)
    r = admin.s.post(form["action"], data=post, allow_redirects=True)
    soup = BeautifulSoup(r.text, "html.parser")
    errs = [e.get_text(" ", strip=True) for e in soup.select(".text-danger, .alert-danger") if e.get_text(strip=True)]
    pid = admin.find_product_id(p["model"])
    if not pid:
        return {"ok": False, "error": "το admin δεν το αποθήκευσε" + (": " + " | ".join(errs[:5]) if errs else "")}
    log(f"  ✓ δημιουργήθηκε ΑΝΕΝΕΡΓΟ, product_id={pid}")
    return {"ok": True, "product_id": pid, "admin_link": admin.base + f"index.php?route=catalog/product/edit&product_id={pid}"}


def main():
    ap = argparse.ArgumentParser(description="Sport Arena inbox → OpenCart (ανενεργά)")
    ap.add_argument("--elegxos", action="store_true", help="μόνο έλεγχος σύνδεσης και ρυθμίσεων, δεν γράφει τίποτα")
    ap.add_argument("--dokimi", action="store_true", help="δείχνει τι θα ανέβει, χωρίς να ανεβάσει")
    ap.add_argument("--neos-kodikos", action="store_true", help="ξεχνάει τον αποθηκευμένο κωδικό admin και το token")
    a = ap.parse_args()
    cfg = load_config()
    if a.neos_kodikos and keyring:
        for k in ("admin_password", "github_token"):
            try:
                keyring.delete_password(KR_SERVICE, k)
            except Exception:
                pass
    if not cfg["admin_user"]:
        cfg["admin_user"] = input("Όνομα χρήστη admin sportarena.gr: ").strip()
        save_config(cfg)
    token = secret("github_token", "GitHub token (το ίδιο με του κινητού): ")
    pwd = secret("admin_password", f"Κωδικός admin για {cfg['admin_user']}: ")

    inbox = Inbox(cfg["github_repo"], token)
    inbox.check()
    log(f"✓ GitHub: {cfg['github_repo']}")
    admin = Admin(cfg["admin_url"], cfg["admin_user"], pwd)
    admin.login()
    log(f"✓ Admin: συνδέθηκε ({admin.token_key})")
    form = admin.product_form()
    log(f"✓ Φόρμα προϊόντος: γλώσσες {form['langs']} · διαθεσιμότητες {list(form['stock'])} · ομάδες πελατών {form['groups']} · SEO: {form['seo_style']}")
    opt = admin.find_option(cfg["size_option_names"])
    log("✓ Επιλογή μεγέθους: " + (f"«{html.unescape(opt['name'])}» με τιμές {[v['name'] for v in opt.get('option_value', [])]}" if opt else "ΔΕΝ ΒΡΕΘΗΚΕ"))
    pend = inbox.pending()
    log(f"✓ Περιμένουν: {len(pend)}")
    if a.elegxos:
        for path in pend:
            p = json.loads(inbox.get_bytes(path + "/product.json").decode("utf-8"))
            cat, alts = admin.find_category(p.get("category_path", ""))
            mf = admin.find_manufacturer(p.get("manufacturer", ""))
            log(f"  - {p.get('model')}: κατηγορία {'✓ ' + html.unescape(cat['name']) if cat else '✗ ' + ' | '.join(alts[:3])} · κατασκευαστής {'✓' if mf else '✗'}")
        log("\nΈλεγχος τελείωσε — δεν άλλαξε τίποτα.")
        return
    ok = bad = 0
    for path in pend:
        try:
            res = process(admin, inbox, form, cfg, path, a.dokimi)
        except Exception as e:
            res = {"ok": False, "error": f"απρόβλεπτο σφάλμα: {e}"}
        res["time"] = datetime.datetime.now().isoformat(timespec="seconds")
        if not res.get("ok"):
            log("  ✗ " + res["error"])
        if not a.dokimi:
            inbox.put_text(path + "/result.json", json.dumps(res, ensure_ascii=False, indent=2),
                           ("Ανέβηκε " if res.get("ok") else "Πρόβλημα ") + path.split("/")[-1])
        ok += bool(res.get("ok")); bad += not res.get("ok")
    log(f"\nΤέλος: {ok} εντάξει, {bad} με πρόβλημα." + (" (δοκιμή — δεν ανέβηκε τίποτα)" if a.dokimi else ""))
    if bad and not a.dokimi:
        log("Όσα είχαν πρόβλημα: διόρθωσέ τα και στείλ' τα ξανά από το κινητό (με άλλο κωδικό ή αφού σβήσεις το result.json).")


if __name__ == "__main__":
    main()
