#!/usr/bin/env python3
"""Build: _data/*.json + src/*.html (Jinja2) + img/ + static/ -> dist/

  python3 build.py            # sestaví dist/
  python3 build.py --serve    # + lokální server na http://localhost:8765/<base>

Co dělá sám: WebP + srcset 640/1280/1920, lazy u všech fotek kromě první na stránce, ?v=<hash obsahu> u CSS/JS,
noindex a robots.txt podle site.navrh, JSON-LD LocalBusiness ze site.json, og:image 1200x630, sitemap.xml, 404.html,
.nojekyll (+ CNAME u ostrého webu s doménou). Design si nedědí: styl a šablony píšeš ty.
"""
import datetime
import hashlib
import html
import json
import os
import re
import shutil
import sys

from markupsafe import Markup
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC, DATA, IMG, STATIC, DIST, CACHE = (os.path.join(ROOT, p) for p in ("src", "_data", "img", "static", "dist", ".cache/img"))
SIRKY = (640, 1280, 1920)
RASTER = (".jpg", ".jpeg", ".png", ".webp")


class BuildError(Exception):
    pass


def nacti_data():
    d = {}
    for f in sorted(os.listdir(DATA)):
        if f.endswith(".json"):
            with open(os.path.join(DATA, f), encoding="utf-8") as fh:
                d[f[:-5]] = json.load(fh)
    if "site" not in d:
        raise BuildError("chybí _data/site.json")
    return d


class Obrazky:
    """Převod do WebP + generování <img srcset>. Počítá fotky na stránce: první je eager."""

    def __init__(self, base, vymena=None):
        self.base = base
        self.pocet = 0
        self.info = {}
        # fotky vyměněné v administraci (_data/fotky.json): "stránka|původní soubor" -> {"img": nový soubor, "pozice": "50% 50%"}
        self.vymena = vymena or {}
        self.stranka = ""
        self.sloty = []
        os.makedirs(CACHE, exist_ok=True)

    def reset(self):
        self.pocet = 0

    def _zpracuj(self, nazev):
        if nazev in self.info:
            return self.info[nazev]
        zdroj = os.path.join(IMG, nazev)
        if not os.path.exists(zdroj):
            raise BuildError(f"obrázek img/{nazev} neexistuje")
        stem, ext = os.path.splitext(nazev)
        stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem)
        cil_dir = os.path.join(DIST, "img")
        os.makedirs(cil_dir, exist_ok=True)
        if ext.lower() not in RASTER:   # svg a ostatní se kopírují beze změny
            shutil.copy(zdroj, os.path.join(cil_dir, os.path.basename(nazev)))
            self.info[nazev] = {"raster": False, "src": f"img/{os.path.basename(nazev)}"}
            return self.info[nazev]
        h = hashlib.sha1(open(zdroj, "rb").read()).hexdigest()[:12]
        im = ImageOps.exif_transpose(Image.open(zdroj))
        im.load()
        w0, h0 = im.size
        sirky = sorted({w for w in SIRKY if w < w0} | {min(w0, SIRKY[-1])})
        varianty = []
        for w in sirky:
            vyska = round(h0 * w / w0)
            cache = os.path.join(CACHE, f"{h}-{w}.webp")
            if not os.path.exists(cache):
                r = im.resize((w, vyska), Image.LANCZOS) if w != w0 else im
                if r.mode not in ("RGB", "RGBA"):
                    r = r.convert("RGBA" if "A" in r.getbands() else "RGB")
                r.save(cache, "WEBP", quality=62, method=6)
            out = f"{stem}-{w}.webp"
            shutil.copy(cache, os.path.join(cil_dir, out))
            varianty.append((w, vyska, f"img/{out}"))
        self.info[nazev] = {"raster": True, "varianty": varianty}
        return self.info[nazev]

    def img(self, nazev, alt=None, sizes="100vw", cls="", eager=None, styl="", slot=True):
        if alt is None:
            raise BuildError(f"img('{nazev}'): chybí alt (pro dekorativní fotku alt='')")
        if slot and self.stranka:   # fotka napevno v šabloně = jde vyměnit v administraci (záložka Fotky na webu)
            klic = f"{self.stranka}|{nazev}"
            if not any(x["k"] == klic for x in self.sloty):
                self.sloty.append({"k": klic, "stranka": self.stranka, "img": nazev, "alt": alt.lstrip("~")})
            v = self.vymena.get(klic)
            if isinstance(v, dict) and v.get("img") and os.path.exists(os.path.join(IMG, v["img"])):
                nazev = v["img"]
                styl = re.sub(r"object-position:[^;]*;?", "", styl).strip()
                styl = f"object-position:{v.get('pozice') or '50% 50%'}" + (";" + styl if styl else "")
        skryta = ""
        if alt == "" or alt.startswith("~"):
            alt = alt.lstrip("~"); skryta = ' aria-hidden="true"'
        self.pocet += 1
        prvni = (self.pocet == 1) if eager is None else eager
        i = self._zpracuj(nazev)
        a = f' alt="{html.escape(alt, quote=True)}"'
        c = f' class="{cls}"' if cls else ""
        s = f' style="{styl}"' if styl else ""
        if not i["raster"]:
            return Markup(f'<img src="{self.base}{i["src"]}"{a}{c}{s} loading="{"eager" if prvni else "lazy"}" decoding="async">')
        w, h, nejv = i["varianty"][-1][0], i["varianty"][-1][1], i["varianty"][-1][2]
        srcset = ", ".join(f"{self.base}{p} {w_}w" for w_, _, p in i["varianty"])
        nacitani = 'loading="eager" fetchpriority="high"' if prvni else 'loading="lazy"'
        return Markup(f'<img src="{self.base}{nejv}" srcset="{srcset}" sizes="{sizes}" width="{w}" height="{h}"{a}{skryta}{c}{s} '
                      f'{nacitani} decoding="async">')

    def img_url(self, nazev, w=1280):
        i = self._zpracuj(nazev)
        if not i["raster"]:
            return self.base + i["src"]
        best = min(i["varianty"], key=lambda v: abs(v[0] - w))
        return self.base + best[2]

    def og(self, nazev):
        zdroj = os.path.join(IMG, nazev)
        if not os.path.exists(zdroj):
            return None
        im = ImageOps.fit(ImageOps.exif_transpose(Image.open(zdroj)).convert("RGB"), (1200, 630), Image.LANCZOS)
        im.save(os.path.join(DIST, "og.jpg"), quality=84, optimize=True)
        return "og.jpg"


def hash_souboru(cesta):
    return hashlib.sha1(open(cesta, "rb").read()).hexdigest()[:10]


def jsonld(site):
    k = site.get("kontakt", {})
    a = k.get("adresa", {})
    j = {"@context": "https://schema.org", "@type": site.get("typ") or "LocalBusiness", "name": site["nazev"],
         "url": site["url"], "description": site.get("popis", "")}
    if k.get("telefon"): j["telephone"] = k["telefon"]
    if k.get("email"): j["email"] = k["email"]
    if any(a.get(x) for x in ("ulice", "psc", "mesto")):
        adr = {"@type": "PostalAddress", "streetAddress": a.get("ulice"), "postalCode": a.get("psc"),
               "addressLocality": a.get("mesto"), "addressCountry": a.get("zeme") or "CZ"}
        j["address"] = {k: v for k, v in adr.items() if v}
    if site.get("oteviraci_doba"): j["openingHours"] = site["oteviraci_doba"]
    if site.get("sameas"): j["sameAs"] = site["sameas"]
    if site.get("cenove_rozpeti"): j["priceRange"] = site["cenove_rozpeti"]
    if site.get("ico"): j["taxID"] = site["ico"]
    if site.get("logo"): j["logo"] = site["url"] + site["logo"]
    j["image"] = site["url"] + "og.jpg"
    return json.dumps(j, ensure_ascii=False).replace("</", "<\\/")


def main():
    data = nacti_data()
    site = data["site"]
    base = site.get("base", "/")
    if not base.startswith("/") or not base.endswith("/"):
        raise BuildError("site.base musí začínat a končit lomítkem (např. /slug/ nebo /)")
    if not site["url"].endswith("/"):
        site["url"] += "/"
    if os.path.exists(DIST):
        shutil.rmtree(DIST)
    os.makedirs(DIST)
    obr = Obrazky(base, (data.get("fotky") or {}).get("vymena"))

    # statické soubory + hash obsahu pro cache busting
    shutil.copytree(STATIC, DIST, dirs_exist_ok=True)
    hashe = {}

    def asset(p):
        cil = os.path.join(DIST, p)
        if not os.path.exists(cil):
            raise BuildError(f"asset {p} neexistuje (static/{p})")
        if p not in hashe:
            hashe[p] = hash_souboru(cil)
        return f"{base}{p}?v={hashe[p]}"

    og = obr.og(site["og_image"]) if site.get("og_image") else None
    if not og:
        print("VAROVÁNÍ: chybí og_image (site.og_image -> soubor v img/)")
    og_url = site["url"] + og if og else None

    def url(cesta):
        cesta = cesta.strip("/")
        return base + (cesta + "/" if cesta else "")

    env = Environment(loader=FileSystemLoader(SRC), autoescape=select_autoescape(["html"]), undefined=StrictUndefined)
    def yt_id(u):
        m = re.search(r"(?:shorts/|youtu\.be/|v=|embed/)([A-Za-z0-9_-]{11})", u or "")
        return m.group(1) if m else ""

    env.globals.update(yt_id=yt_id, site=site, data=data, base=base, asset=asset, url=url, img=obr.img, img_url=obr.img_url,
                       og_url=og_url, jsonld=jsonld(site), titulek="", popis="", cesta="", noindex=False)
    # texty z administrace (_data/texty.json): T('k') text, TS('k') prostý text (titulek/popis), tab('k') tabulka, zapnuto('popup')
    tx, sk = {}, {}
    for st in data.get("texty", {}).get("stranky", []):
        for g in st["skupiny"]:
            if g.get("id"):
                sk[g["id"]] = g.get("zapnuto", True)
            for pole in g["pole"]:
                tx[pole["k"]] = pole
    def _pole(k):
        if k not in tx:
            raise BuildError(f"_data/texty.json: chybí text {k}")
        return tx[k]
    def _txt(k):
        return "\n".join(r.strip() for r in str(_pole(k).get("t", "")).strip().split("\n"))
    def T(k):
        return Markup.escape(_txt(k)).replace("\n", Markup("<br>"))
    def dokument(k):
        """Dlouhý dokument z jednoho pole: '## ' nadpis, '- ' odrážka, '| ' řádek bez mezery, jinak odstavec."""
        esc = lambda x: re.sub(r"(?<![\w])([kvszouaiKVSZOUAI]) ", "\\1\u00a0", html.escape(x, quote=False))
        dom = (site.get("domena") or "").strip()
        web = f'<a href="{base}">{esc("www." + dom if dom else "tyto stránky")}</a>'
        gdpr = f'<a href="{base}ochrana-osobnich-udaju/">{esc("www." + dom + "/ochrana-osobnich-udaju" if dom else "Ochrana osobních údajů")}</a>'
        def radek(x):
            x = esc(x).replace("{web}", web).replace("{gdpr}", gdpr)
            x = re.sub(r"[\w.]+@[\w.]+\.cz", lambda m: f'<a href="mailto:{m[0]}">{m[0]}</a>', x)
            return re.sub(r"\bwww\.(uoou|coi)\.cz", lambda m: f'<a href="https://{m[0]}" rel="noopener" target="_blank">{m[0]}</a>', x)
        out, stav = [], ""
        def konec():
            if stav == "-": out.append("</ul>")
            if stav == "|": out.append("</p>")
        for l in _txt(k).split("\n"):
            l = l.strip()
            if not l: continue
            typ = l[0] if l[:2] in ("- ", "| ") else ""
            if typ != stav:
                konec(); stav = typ
                if typ == "-": out.append("<ul>")
                if typ == "|": out.append('<p class="radky">')
            if typ == "-": out.append("<li>" + radek(l[2:]) + "</li>")
            elif typ == "|": out.append("<span>" + radek(l[2:]) + "</span>")
            elif l.startswith("## "): out.append("<h2>" + radek(l[3:]) + "</h2>")
            else: out.append("<p>" + radek(l) + "</p>")
        konec()
        return Markup("".join(out))
    def TS(k):
        return " ".join(_txt(k).split())
    def tab(k):
        t = _pole(k)
        esc = lambda x: html.escape(str(x).strip(), quote=False)
        bunky = lambda r, z: "".join(f"<{z}>{esc(c)}</{z}>" if j == 0 else f'<{z} class="c">{esc(c)}</{z}>' for j, c in enumerate(r))
        out = ""
        if t.get("hlavicka"):
            out += "<thead><tr>" + bunky(t["hlavicka"], "th") + "</tr></thead>"
        out += "<tbody>" + "".join("<tr>" + bunky(r, "td") + "</tr>" for r in t.get("radky", []) if any(str(c).strip() for c in r)) + "</tbody>"
        return Markup(out)
    def odkaz(u):
        u = str(u or '').strip()
        if re.match(r'^(https?:|mailto:|tel:|#)', u):
            return u
        return base + u.lstrip('/')
    env.globals.update(T=T, TS=TS, dokument=dokument, tab=tab, zapnuto=lambda i: sk.get(i, True), odkaz=odkaz)
    stranky = []
    for f in sorted(os.listdir(SRC)):
        if not f.endswith(".html") or f.startswith("_"):
            continue
        jmeno = f[:-5]
        obr.reset()
        obr.stranka = "" if jmeno == "404" else jmeno
        tpl = env.get_template(f)
        kod = tpl.render()
        if jmeno == "404":
            vystup = os.path.join(DIST, "404.html")
        elif jmeno == "index":
            vystup = os.path.join(DIST, "index.html")
            stranky.append("")
        else:
            os.makedirs(os.path.join(DIST, jmeno), exist_ok=True)
            vystup = os.path.join(DIST, jmeno, "index.html")
            if 'content="noindex' not in kod:  # např. prázdné Akční balíčky do sitemapy nepatří
                stranky.append(jmeno + "/")
        with open(vystup, "w", encoding="utf-8") as fh:
            fh.write(kod)

    # robots, sitemap, CNAME
    navrh = bool(site.get("navrh"))
    with open(os.path.join(DIST, "robots.txt"), "w") as fh:
        if navrh:
            fh.write("User-agent: *\nDisallow: /\n")
        else:
            fh.write(f"User-agent: *\nAllow: /\n\nSitemap: {site['url']}sitemap.xml\n")
    dnes = datetime.date.today().isoformat()
    with open(os.path.join(DIST, "sitemap.xml"), "w", encoding="utf-8") as fh:
        fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
        for s in stranky:
            fh.write(f"  <url><loc>{site['url']}{s}</loc><lastmod>{dnes}</lastmod></url>\n")
        fh.write("</urlset>\n")
    open(os.path.join(DIST, ".nojekyll"), "w").close()
    # administrace (webhunter-admin): kopie admin/, version.json pro hlášení „web je aktuální", images.json = knihovna fotek
    adm = os.path.join(ROOT, "admin")
    if os.path.isdir(adm):
        shutil.copytree(adm, os.path.join(DIST, "admin"))
        ai = os.path.join(DIST, "admin", "index.html")
        s = open(ai, encoding="utf-8").read()
        for k, f in (("__V_ACSS__", "admin/admin.css"), ("__V_AJS__", "admin/admin.js")):
            s = s.replace(k, hash_souboru(os.path.join(DIST, f)))
        open(ai, "w", encoding="utf-8").write(s)
    json.dump({"sha": os.environ.get("GITHUB_SHA", "local")}, open(os.path.join(DIST, "version.json"), "w"))
    knih = sorted(os.path.relpath(os.path.join(d, f), IMG) for d, _, fs in os.walk(IMG) for f in fs if f.lower().endswith(RASTER))
    json.dump(knih, open(os.path.join(DIST, "images.json"), "w"), ensure_ascii=False)
    # náhled 640 px pro každou fotku knihovny (i nepoužitou), aby ji administrace ukázala ve výběru „Vybrat z webu"
    for rel in knih:
        cil = os.path.join(DIST, "img", re.sub(r"[^A-Za-z0-9._-]+", "-", os.path.splitext(rel)[0]) + "-640.webp")
        if os.path.exists(cil):
            continue
        try:
            im = ImageOps.exif_transpose(Image.open(os.path.join(IMG, rel))).convert("RGB")
            if im.width > 640:
                im = im.resize((640, round(im.height * 640 / im.width)), Image.LANCZOS)
            os.makedirs(os.path.dirname(cil), exist_ok=True)
            im.save(cil, "WEBP", quality=72)
        except Exception as e:
            print("náhled se nepovedl:", rel, e)
    json.dump(obr.sloty, open(os.path.join(DIST, "fotky-sloty.json"), "w"), ensure_ascii=False)
    if site.get("domena") and not navrh:
        open(os.path.join(DIST, "CNAME"), "w").write(site["domena"] + "\n")

    print(f"OK: {len(stranky)} stránek, {len(obr.info)} obrázků -> dist/ ({'NÁVRH, noindex' if navrh else 'OSTRÝ WEB, indexovatelný'})")


if __name__ == "__main__":
    try:
        main()
    except BuildError as e:
        sys.exit(f"CHYBA buildu: {e}")
    if "--serve" in sys.argv:
        import functools, http.server, socketserver
        os.chdir(DIST)
        print("http://localhost:8765" + json.load(open(os.path.join(DATA, "site.json")))["base"] + "  (Ctrl+C = konec; base řeš prefixem)")
        socketserver.TCPServer.allow_reuse_address = True
        socketserver.TCPServer(("", 8765), http.server.SimpleHTTPRequestHandler).serve_forever()
