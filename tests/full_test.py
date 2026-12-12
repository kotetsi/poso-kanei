"""Πλήρεις δοκιμές για το «Πόσο κάνει;» σε Chrome με προσομοίωση iPhone 13.
Τρέχει την εφαρμογή από τοπικό server, με ψεύτικες απαντήσεις της Google."""
import json, asyncio, base64, io, sys, subprocess, time
from PIL import Image
from playwright.async_api import async_playwright

ROOT = "/home/claude/repo-poso"
URL = "http://localhost:8766/index.html"
results = []

def check(name, cond, extra=""):
    results.append((name, bool(cond), extra))
    print(("✅ " if cond else "❌ ") + name + (f"  [{extra}]" if extra else ""))

GOOD = {"item_name": "Καρφίτσα UEFA Conference League", "brand": "UEFA", "category": "Συλλεκτικά (κάρτες, χαρτάκια, νομίσματα κ.λπ.)",
        "vinted_category_hint": "Ψυχαγωγία > Συλλεκτικά", "size": "", "condition": "Καινούργιο με ετικέτα",
        "search_gr": "καρφίτσα conference league", "search_en": "UEFA Conference League pin badge",
        "title": "Καρφίτσα UEFA Conference League, καινούργια", "description": "Επίσημη καρφίτσα.\nΣτη συσκευασία της.",
        "price_quick": 6, "price_normal": 9, "price_high": 13, "new_price_gr": 12, "why": "Λίγες αγγελίες στην Ελλάδα.",
        "confidence": "υψηλή", "warnings": ""}

def gem_ok(obj=GOOD):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps(obj, ensure_ascii=False)}]}}]}

async def fresh(p, routes, clean=False, share=True, items=None):
    dev = p.devices["iPhone 13"]
    b = await p.chromium.launch()
    ctx = await b.new_context(**dev)
    pg = await ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    init = "window.__shared=null;window.__clip=null;"
    init += "try{Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.__clip=t}}})}catch(e){};"
    if share:
        init += "navigator.canShare=()=>true;navigator.share=async d=>{window.__shared={n:d.files.length,types:d.files.map(f=>f.type),text:d.text||null}};"
    else:
        init += "navigator.canShare=undefined;navigator.share=undefined;"
    init += "window.open=(u)=>{window.__opened=u};"
    await pg.add_init_script(init)
    await pg.route("https://generativelanguage.googleapis.com/**", routes)
    await pg.goto(URL)
    setup = f"localStorage.setItem('key','\"AIzaTEST\"');localStorage.setItem('clean','{str(clean).lower()}');"
    if items is not None:
        setup += f"localStorage.setItem('items',{json.dumps(json.dumps(items, ensure_ascii=False))});"
    await pg.evaluate(setup)
    await pg.reload()
    return b, pg, errs

async def add_photo(pg, path="/tmp/shirt2.jpg"):
    await pg.set_input_files("#photos", path)
    await pg.wait_for_timeout(250)

async def main():
    srv = subprocess.Popen([sys.executable, "-m", "http.server", "8766"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    async with async_playwright() as p:
        # ---------- 1. βασική ροή χωρίς καθάρισμα ----------
        calls = []
        async def r1(route):
            calls.append(route.request.url)
            if "/models?" in route.request.url:
                await route.fulfill(json={"models": [{"name": "models/gemini-flash-latest", "supportedGenerationMethods": ["generateContent"]}]})
            else:
                await route.fulfill(json=gem_ok())
        b, pg, errs = await fresh(p, r1)
        check("Χωρίς κλειδί δεν φαίνεται προειδοποίηση (κλειδί υπάρχει)", not await pg.is_visible("#keyWarn"))
        check("Κουμπί «Πόσο κάνει;» κλειστό χωρίς φωτογραφία", await pg.is_disabled("#go"))
        await add_photo(pg); check("1η φωτογραφία", "(2/3)" in await pg.inner_text("#pick"))
        await add_photo(pg); await add_photo(pg)
        check("3 φωτογραφίες → κουμπί κλειστό", await pg.is_disabled("#pick") and "3 φωτογραφίες" in await pg.inner_text("#pick"))
        await pg.click('[data-rm="0"]')
        check("Σβήσιμο φωτογραφίας με ×", await pg.locator("#thumbs img").count() == 2 and not await pg.is_disabled("#pick"))
        await pg.fill("#hint", "καινούργια στη συσκευασία")
        await pg.click("#go"); await pg.wait_for_selector("#result:not(.hidden)")
        check("Αποτέλεσμα εμφανίζεται", await pg.is_visible("#result"))
        check("Τίτλος σωστός", await pg.input_value("#rTitle") == GOOD["title"])
        check("Τιμές 6/9/13", (await pg.inner_text(".prices")).replace("\n", " ").count("€") == 3 and "9 €" in await pg.inner_text("#pNormal"))
        check("Τελική τιμή = κανονική", await pg.input_value("#finalPrice") == "9")
        await pg.click('.price[data-k="high"]'); check("Επιλογή φιλόδοξης τιμής", await pg.input_value("#finalPrice") == "13")
        vh = await pg.get_attribute("#lVinted", "href")
        check("Σύνδεσμος Vinted με αναζήτηση", vh.startswith("https://www.vinted.gr/catalog?search_text=") and "conference" in vh, vh[:80])
        check("Σύνδεσμος eBay πωλημένα", "LH_Sold=1" in await pg.get_attribute("#lEbay", "href"))
        check("Δεν φαίνεται κουτί καθαρισμού όταν είναι κλειστό", not await pg.is_visible("#cleanBox"))
        # αποθήκευση: οδηγία → κοινοποίηση
        await pg.click("#openVinted"); await pg.wait_for_timeout(150)
        check("Οδηγία πριν το μενού", await pg.is_visible("#saveModal"))
        check("Κείμενο αντιγράφηκε", (await pg.evaluate("window.__clip") or "").startswith(GOOD["title"]))
        await pg.click("#smGo"); await pg.wait_for_timeout(200)
        sh = await pg.evaluate("window.__shared")
        check("Κοινοποίηση μόνο φωτογραφιών (2)", sh and sh["n"] == 2 and sh["text"] is None, str(sh))
        check("Μήνυμα επιτυχίας", await pg.is_visible("#afterShare"))
        items = await pg.evaluate("JSON.parse(localStorage.items)")
        check("Αποθηκεύτηκε στη λίστα με τιμή 13", len(items) == 1 and items[0]["listPrice"] == 13)
        # 2η αποθήκευση δεν διπλασιάζει
        await pg.click("#openVinted"); await pg.wait_for_timeout(100)
        if await pg.is_visible("#saveModal"): await pg.click("#smGo")
        await pg.wait_for_timeout(150)
        check("Δεύτερο πάτημα δεν διπλασιάζει εγγραφή", len(await pg.evaluate("JSON.parse(localStorage.items)")) == 1)
        # Νέο
        await pg.click("nav button[data-tab=new]"); await pg.wait_for_timeout(150)
        check("«Νέο» καθαρίζει σελίδα", not await pg.is_visible("#result") and await pg.locator("#thumbs img").count() == 0 and await pg.input_value("#hint") == "")
        check("Καμία σφάλμα JS (ροή 1)", not errs, "; ".join(errs))
        await b.close()

        # ---------- 2. σφάλματα Google ----------
        for status, msg, expect in [(429, "quota", "δωρεάν όριο"), (404, "not found", "Ρυθμίσεις"), (403, "API key not valid", "API key not valid")]:
            def mk(st, m):
                async def r2(route):
                    await route.fulfill(status=st, json={"error": {"message": m}})
                return r2
            r2 = mk(status, msg)
            b, pg, errs = await fresh(p, r2)
            await add_photo(pg); await pg.click("#go")
            await pg.wait_for_selector("#err:not(.hidden)", timeout=20000)
            t = await pg.inner_text("#err")
            check(f"Σφάλμα {status} → καθαρό μήνυμα", expect in t, t[:70])
            check(f"Κουμπί ξανανοίγει μετά από {status}", not await pg.is_disabled("#go") and await pg.inner_text("#go") == "Πόσο κάνει;")
            await b.close()

        # 503 → εφεδρικό
        seen = []
        async def r3(route):
            m = route.request.url.split("/models/")[1].split(":")[0]; seen.append(m)
            if m == "gemini-flash-latest": await route.fulfill(status=503, json={"error": {"message": "high demand"}})
            else: await route.fulfill(json=gem_ok())
        b, pg, errs = await fresh(p, r3)
        await add_photo(pg); await pg.click("#go"); await pg.wait_for_selector("#result:not(.hidden)", timeout=20000)
        check("503 → ξαναδοκιμάζει και πάει σε εφεδρικό", seen[:3] == ["gemini-flash-latest", "gemini-flash-latest", "gemini-flash-lite-latest"], str(seen))
        check("Γράφει ότι χρησιμοποίησε εφεδρικό", "εφεδρικό" in await pg.inner_text("#rSecs"))
        await b.close()

        # όλα 503 → ελληνικό μήνυμα
        async def r4(route): await route.fulfill(status=503, json={"error": {"message": "high demand"}})
        b, pg, errs = await fresh(p, r4)
        await add_photo(pg); await pg.click("#go"); await pg.wait_for_selector("#err:not(.hidden)", timeout=30000)
        check("Όλα φορτωμένα → ελληνικό μήνυμα", "φορτωμένη" in await pg.inner_text("#err"))
        await b.close()

        # thinking δεν υποστηρίζεται
        tc = []
        async def r5(route):
            body = json.loads(route.request.post_data); tc.append("thinkingConfig" in body["generationConfig"])
            if tc[-1]: await route.fulfill(status=400, json={"error": {"message": "Thinking is not supported for this model"}})
            else: await route.fulfill(json=gem_ok())
        b, pg, errs = await fresh(p, r5)
        await add_photo(pg); await pg.click("#go"); await pg.wait_for_selector("#result:not(.hidden)", timeout=20000)
        check("Χωρίς thinking → γυρνάει μόνο του", tc == [True, False], str(tc))
        await b.close()

        # χαλασμένη/ελλιπής απάντηση
        async def r6(route): await route.fulfill(json={"candidates": [{"content": {"parts": [{"text": "συγγνώμη δεν ξέρω"}]}}]})
        b, pg, errs = await fresh(p, r6)
        await add_photo(pg); await pg.click("#go"); await pg.wait_for_selector("#err:not(.hidden)", timeout=20000)
        check("Απάντηση χωρίς JSON → μήνυμα, όχι κόλλημα", "Ξαναδοκίμασε" in await pg.inner_text("#err"))
        await b.close()

        partial = {"item_name": "Κάτι", "category": "Ανύπαρκτη", "price_normal": "12"}
        async def r7(route): await route.fulfill(json={"candidates": [{"content": {"parts": [{"text": "```json\n" + json.dumps(partial) + "\n```"}]}}]})
        b, pg, errs = await fresh(p, r7)
        await add_photo(pg); await pg.click("#go"); await pg.wait_for_selector("#result:not(.hidden)", timeout=20000)
        check("Ελλιπής απάντηση σε ```json``` → συμπληρώνει τιμές", "12 €" in await pg.inner_text("#pNormal") and "9 €" in await pg.inner_text("#pQuick"))
        check("Άγνωστη κατηγορία → «Άλλο»", "Άλλο" in await pg.inner_text("#rChips"))
        check("Καμία σφάλμα JS (ελλιπής)", not errs, "; ".join(errs))
        await b.close()

        # επικίνδυνο κείμενο (XSS)
        evil = dict(GOOD, item_name='<img src=x onerror="window.__xss=1">', title='<b>x</b>', brand='<script>window.__xss=2</script>')
        async def r8(route): await route.fulfill(json=gem_ok(evil))
        b, pg, errs = await fresh(p, r8)
        await add_photo(pg); await pg.click("#go"); await pg.wait_for_selector("#result:not(.hidden)", timeout=20000)
        await pg.click("#openVinted"); await pg.wait_for_timeout(100)
        if await pg.is_visible("#saveModal"): await pg.click("#smGo")
        await pg.click("nav button[data-tab=hist]"); await pg.wait_for_timeout(200)
        check("Κακόβουλο κείμενο δεν εκτελείται", await pg.evaluate("window.__xss") is None)
        await b.close()

        # ---------- 3. χωρίς κοινοποίηση (παλιό κινητό) ----------
        b, pg, errs = await fresh(p, r1, share=False)
        await add_photo(pg); await pg.click("#go"); await pg.wait_for_selector("#result:not(.hidden)")
        await pg.click("#openVinted"); await pg.wait_for_timeout(200)
        check("Χωρίς κοινοποίηση: δεν κολλάει, δείχνει οδηγία", await pg.is_visible("#afterShare") and not errs, "; ".join(errs))
        await b.close()

        # ---------- 4. λίστα, πωλήσεις, βαθμονόμηση ----------
        cat = "Αθλητικά & φανέλες"
        seed = [{"id": i, "category": cat, "status": "sold", "soldPrice": 16, "est": {"normal": 20}, "estRaw": {"normal": 20}, "listPrice": 20, "title": f"φανέλα {i}"} for i in range(1, 4)]
        shirt = dict(GOOD, category=cat, price_quick=15, price_normal=20, price_high=30)
        async def r9(route): await route.fulfill(json=gem_ok(shirt))
        b, pg, errs = await fresh(p, r9, items=seed)
        await add_photo(pg); await pg.click("#go"); await pg.wait_for_selector("#result:not(.hidden)")
        check("Βαθμονόμηση: 3 πωλήσεις στο 80% → 20€ γίνεται 16€", "16 €" in await pg.inner_text("#pNormal"), await pg.inner_text("#pNormal"))
        check("Εξηγεί τη διόρθωση", "80%" in await pg.inner_text("#rCalib"))
        await pg.click("#openVinted"); await pg.wait_for_timeout(100)
        if await pg.is_visible("#saveModal"): await pg.click("#smGo")
        it = (await pg.evaluate("JSON.parse(localStorage.items)"))[0]
        check("Κρατάει και την αρχική εκτίμηση (για να μη «φουσκώνει» η διόρθωση)", it.get("estRaw", {}).get("normal") == 20 and it["est"]["normal"] == 16)
        await pg.click("nav button[data-tab=hist]"); await pg.wait_for_timeout(150)
        check("Λίστα: 1 προς πώληση, 3 πουλημένα", "Προς πώληση: 1" in await pg.inner_text("#hStats") and "Πουλήθηκαν: 3" in await pg.inner_text("#hStats"))
        pg.once("dialog", lambda d: asyncio.ensure_future(d.accept("12,5")))
        await pg.click("[data-sold]"); await pg.wait_for_timeout(200)
        sold = [x for x in await pg.evaluate("JSON.parse(localStorage.items)") if x["status"] == "sold"]
        check("Σημείωση «Πουλήθηκε» με κόμμα (12,5)", any(x.get("soldPrice") == 12.5 for x in sold))
        check("Πίνακας ακρίβειας δείχνει κατηγορία", cat in await pg.inner_text("#calTable"))
        pg.once("dialog", lambda d: asyncio.ensure_future(d.accept("")))
        n0 = len(await pg.evaluate("JSON.parse(localStorage.items)"))
        await pg.locator("[data-del]").first.click(); await pg.wait_for_timeout(200)
        check("Σβήσιμο από λίστα", len(await pg.evaluate("JSON.parse(localStorage.items)")) == n0 - 1)
        # εξαγωγή
        async with pg.expect_download() as dl:
            await pg.click("nav button[data-tab=set]"); await pg.click("#exp")
        path = await (await dl.value).path()
        data = json.load(open(path))
        check("Εξαγωγή λίστας σε αρχείο", isinstance(data, list) and len(data) == n0 - 1)
        # εισαγωγή
        await pg.evaluate("localStorage.setItem('items','[]')")
        await pg.set_input_files("#imp", path); await pg.wait_for_timeout(300)
        check("Εισαγωγή λίστας από αρχείο", len(await pg.evaluate("JSON.parse(localStorage.items)")) == n0 - 1)
        check("Καμία σφάλμα JS (λίστα)", not errs, "; ".join(errs))
        await b.close()

        # ---------- 5. ρυθμίσεις ----------
        async def r10(route):
            await route.fulfill(json={"models": [{"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]}]})
        b, pg, errs = await fresh(p, r10)
        await pg.click("nav button[data-tab=set]")
        check("Το πεδίο κλειδιού δεν είναι password (δεν βγαίνει «Αποθήκευση συνθηματικού»)", await pg.get_attribute("#sKey", "type") == "text")
        await pg.click("#sTest"); await pg.wait_for_timeout(300)
        check("Έλεγχος κλειδιού: λέει ότι λείπει το μοντέλο και προτείνει άλλα", "gemini-2.5-flash" in await pg.inner_text("#sMsg"))
        await pg.fill("#sModel", "gemini-2.5-flash"); await pg.click("#sTest"); await pg.wait_for_timeout(300)
        check("Έλεγχος κλειδιού: OK με σωστό μοντέλο", "δουλεύει" in await pg.inner_text("#sMsg"))
        await pg.fill("#sKey", ""); await pg.click("#sSave"); await pg.click("nav button[data-tab=new]")
        check("Χωρίς κλειδί → προειδοποίηση", await pg.is_visible("#keyWarn"))
        await b.close()

        # ---------- 6. πραγματικό καθάρισμα φόντου + μεγάλη φωτογραφία iPhone ----------
        Image.open("/tmp/shirt2.jpg").resize((4032, 3024)).save("/tmp/big.jpg", quality=90)
        sent = []
        async def r11(route):
            body = json.loads(route.request.post_data)
            sent.append(body["contents"][0]["parts"][1]["inline_data"]["data"])
            await route.fulfill(json=gem_ok())
        b, pg, errs = await fresh(p, r11, clean=True)
        t0 = time.time()
        await add_photo(pg, "/tmp/big.jpg")
        await pg.click("#go"); await pg.wait_for_timeout(300)
        check("Κουμπί δείχνει «1/2 Καθαρίζω»", "1/2" in await pg.inner_text("#go"))
        await pg.wait_for_selector("#result:not(.hidden)", timeout=240000)
        im = Image.open(io.BytesIO(base64.b64decode(sent[0]))).convert("RGB")
        check("Στη Google πάει η καθαρή φωτογραφία (λευκό φόντο, ≤800px)", im.getpixel((2, 2)) == (255, 255, 255) and max(im.size) <= 800, f"{im.size} {round(time.time()-t0,1)}s")
        check("Φαίνεται η καθαρή φωτογραφία στο βήμα 3", await pg.locator("#cleanThumbs img").count() == 1)
        await pg.click("[data-orig]")
        await pg.click("#openVinted"); await pg.wait_for_timeout(100)
        if await pg.is_visible("#saveModal"): await pg.click("#smGo")
        await pg.wait_for_timeout(200)
        check("«αρχική» → ανεβαίνει η αρχική", (await pg.evaluate("window.__shared"))["n"] == 1)
        check("Καμία σφάλμα JS (καθάρισμα)", not errs, "; ".join(errs))
        await b.close()

        # καθάρισμα αποτυγχάνει (λείπει το μοντέλο) → συνεχίζει με αρχική
        b, pg, errs = await fresh(p, r11, clean=True)
        await pg.context.route("**/bg/resources.json", lambda r: r.fulfill(status=404, body="no"))
        await add_photo(pg); await pg.click("#go")
        await pg.wait_for_selector("#result:not(.hidden)", timeout=120000)
        check("Αν αποτύχει το καθάρισμα, συνεχίζει με την αρχική", "αρχικές" in await pg.inner_text("#cleanMsg"))
        await b.close()

        # ---------- 7. εκτός σύνδεσης / service worker ----------
        b, pg, errs = await fresh(p, r1)
        await pg.wait_for_timeout(1500)
        await pg.reload(); await pg.wait_for_timeout(1500)
        await pg.context.set_offline(True)
        try:
            await pg.reload(); ok = await pg.is_visible("#go")
        except Exception as e:
            ok = False
        check("Ανοίγει και χωρίς ίντερνετ (από τη μνήμη)", ok)
        await b.close()

    srv.terminate()
    bad = [r for r in results if not r[1]]
    print(f"\n{len(results)-len(bad)}/{len(results)} πέρασαν")
    sys.exit(1 if bad else 0)

asyncio.run(main())
