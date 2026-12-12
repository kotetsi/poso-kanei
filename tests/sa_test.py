"""Δοκιμές καρτέλας Sport Arena (ψεύτικη Google + ψεύτικο GitHub)."""
import json, asyncio, base64, sys, subprocess, time
from playwright.async_api import async_playwright
ROOT="/home/claude/repo-poso"; URL="http://localhost:8767/index.html"
res=[]
def check(n,c,x=""): res.append(c); print(("✅ " if c else "❌ ")+n+(f"  [{x}]" if x else ""))
SA={"team_gr":"Ρόμα","team_en":"AS Roma","league_gr":"Ιταλική Σέριε Α","product_type_gr":"φούτερ","sized":True,"color_gr":"κόκκινο",
    "title_gr":"Ρόμα φούτερ με κουκούλα Heritage, κόκκινο","title_en":"AS Roma Heritage hoodie, red","desc_gr":"Φούτερ.","desc_en":"Hoodie.",
    "model_suggest":"ROMA-HOOD-RED","price_suggest":45,"confidence":"υψηλή","warnings":""}
async def main():
  srv=subprocess.Popen([sys.executable,"-m","http.server","8767"],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); time.sleep(1)
  async with async_playwright() as p:
    b=await p.chromium.launch(); ctx=await b.new_context(**p.devices["iPhone 13"]); pg=await ctx.new_page()
    errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    prompts=[]; puts=[]
    async def gem(r):
      prompts.append(json.loads(r.request.post_data)["contents"][0]["parts"][0]["text"])
      await r.fulfill(json={"candidates":[{"content":{"parts":[{"text":json.dumps(SA,ensure_ascii=False)}]}}]})
    async def gh(r):
      u=r.request.url
      if r.request.method=="PUT":
        body=json.loads(r.request.post_data); puts.append((u.split("/contents/")[1],body)); await r.fulfill(status=201,json={"content":{}})
      elif "/repos/" in u: await r.fulfill(json={"full_name":"kotetsi/sportarena-inbox","permissions":{"push":True}})
    await ctx.route("https://generativelanguage.googleapis.com/**",gem)
    await ctx.route("https://api.github.com/**",gh)
    await pg.goto(URL); await pg.evaluate("localStorage.setItem('key','\"x\"');localStorage.setItem('clean','false')"); await pg.reload()
    await pg.click('#modeSeg button[data-mode=sa]')
    check("Λειτουργία Sport Arena: φαίνεται κατασκευαστής, κρύβεται κατάσταση", await pg.is_visible("#saMfr") and not await pg.is_visible("#cond"))
    await pg.select_option("#saMfr","SPORTARENA")
    await pg.set_input_files("#photos","/tmp/shirt2.jpg"); await pg.wait_for_timeout(300)
    await pg.click("#go"); await pg.wait_for_selector("#resultSA:not(.hidden)")
    check("Το prompt έχει κανόνες Sport Arena + σύνθεση SPORTARENA", "sportarena.gr" in prompts[0] and "οργανικό βαμβάκι" in prompts[0])
    check("Vinted αποτέλεσμα κρυφό", not await pg.is_visible("#result"))
    check("Τίτλος GR", await pg.input_value("#saTitleGr")==SA["title_gr"])
    check("Κατηγορία προτάθηκε", await pg.input_value("#saCat")=="Ιταλική Σέριε Α > Ρόμα")
    check("Κωδικός προτάθηκε", await pg.input_value("#saModel")=="ROMA-HOOD-RED")
    check("Τιμή κενή, με ένδειξη", await pg.input_value("#saPrice")=="" and "45" in await pg.inner_text("#saPriceHint"))
    # χωρίς token
    await pg.click("#saSend"); check("Χωρίς token → μήνυμα", "token" in await pg.inner_text("#saMsg"))
    # ρυθμίσεις token
    await pg.click("nav button[data-tab=set]"); await pg.fill("#ghToken","github_pat_TEST"); await pg.click("#ghTest"); await pg.wait_for_timeout(300)
    check("Έλεγχος GitHub OK", "Συνδέθηκε" in await pg.inner_text("#ghMsg"))
    await pg.click("nav button[data-tab=new]")
    await pg.click("#saSend"); check("Χωρίς τιμή → μήνυμα", "τιμή" in await pg.inner_text("#saMsg"))
    await pg.fill("#saPrice","29,90") if False else await pg.fill("#saPrice","29.9")
    await pg.fill("#saSpecial","35"); await pg.click("#saSend"); check("Ειδική ≥ κανονική → μήνυμα", "μικρότερη" in await pg.inner_text("#saMsg"))
    await pg.fill("#saSpecial","24.9")
    await pg.fill('[data-size="M"]',"2"); await pg.fill('[data-size="L"]',"3"); await pg.fill("#saQty","5")
    await pg.click("#saSend"); check("Μεγέθη και ποσότητα μαζί → μήνυμα", "όχι και τα δύο" in await pg.inner_text("#saMsg"))
    await pg.fill("#saQty","")
    await pg.evaluate("document.getElementById('saMsg').textContent=''")
    await pg.click("#saSend"); await pg.wait_for_function("document.getElementById('saMsg').textContent!==''",timeout=10000)
    check("Αποστολή OK", "Στάλθηκε" in await pg.inner_text("#saMsg"), await pg.inner_text("#saMsg"))
    paths=[x[0] for x in puts]
    check("Ανέβηκε φωτογραφία πριν το product.json", len(puts)==2 and paths[0].endswith("foto1.jpg") and paths[1].endswith("product.json"), str(paths))
    prod=json.loads(base64.b64decode(puts[-1][1]["content"]).decode())
    check("product.json σωστό", prod["price"]==29.9 and prod["special"]==24.9 and prod["sizes"]["M"]==2 and prod["sizes"]["L"]==3 and prod["sizes"]["S"]==0 and prod["quantity"]==5 and prod["manufacturer"]=="SPORTARENA" and prod["status"]==0, json.dumps(prod,ensure_ascii=False)[:200])
    check("Ελληνικά σωστά στο JSON", prod["title_gr"]==SA["title_gr"])
    await pg.click("#saNewTop"); check("Νέο καθαρίζει Sport Arena", not await pg.is_visible("#resultSA") and await pg.locator("#thumbs img").count()==0)
    await pg.click('#modeSeg button[data-mode=vinted]'); await pg.reload()
    check("Θυμάται τη λειτουργία Vinted", await pg.is_visible("#cond"))
    check("Χωρίς σφάλματα JS", not errs, "; ".join(errs))
    await b.close()
  srv.terminate(); print(f"{sum(res)}/{len(res)}"); sys.exit(0 if all(res) else 1)
asyncio.run(main())
