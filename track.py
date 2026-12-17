#!/usr/bin/env python3
"""Vigila el valor liquidativo de Mediolanum Activo FI (ES0165127038)
y avisa por Telegram cuando hay un precio nuevo."""
import json, os, re, sys, urllib.request, urllib.parse, csv
from pathlib import Path

ISIN = "ES0165127038"
URL = "https://www.finect.com/fondos-inversion/ES0165127038-Mediolanum_activo_sa_fi"
HERE = Path(__file__).parent
STATE, HIST, CONF = HERE/"state.json", HERE/"history.csv", HERE/"config.json"

def get(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept-Language": "es-ES,es;q=0.9"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")

def num(t):
    return float(t.replace(".", "").replace(",", "."))

def clean(html):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t))

def iso(d):
    dd, mm, yy = d.split("/")
    return f"{yy}-{mm}-{dd}"

def from_quefondos():  # 6 decimales
    text = clean(get(f"https://www.quefondos.com/es/fondos/ficha/?isin={ISIN}"))
    m = re.search(r"Valor liquidativo:\s*(\d[\d.]*,\d+)\s*EUR.{0,200}?Fecha:\s*(\d{2}/\d{2}/\d{4})", text)
    if not m: raise RuntimeError("quefondos: no encuentro el precio")
    return num(m.group(1)), iso(m.group(2))

def from_finect():  # 2 decimales
    text = clean(get(URL))
    m = re.search(r"(\d{1,3}(?:\.\d{3})*,\d{2,6})\s*€\s*Datos a\s*(\d{2}/\d{2}/\d{4})", text)
    if not m: raise RuntimeError("finect: no encuentro el precio")
    return num(m.group(1)), iso(m.group(2))

def fetch_nav():
    for name, fn in (("quefondos", from_quefondos), ("finect", from_finect)):
        try:
            price, date = fn()
            print(f"Fuente: {name}")
            return price, date
        except Exception as e:
            print(f"Falla {name}: {e}")
    raise RuntimeError("No se pudo leer el precio en ninguna fuente")

def eur(n, sign=False):
    s = f"{n:+,.2f}" if sign else f"{n:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")

def telegram(msg):
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("Faltan TELEGRAM_TOKEN / TELEGRAM_CHAT_ID; mensaje:\n" + msg); return
    data = urllib.parse.urlencode({"chat_id": chat, "text": msg}).encode()
    urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data, timeout=30).read()

def load_cfg():
    """Lee tus datos de los secretos de GitHub (o de config.json si existe)."""
    f = lambda k: float(os.environ[k].replace(",", ".")) if os.environ.get(k, "").strip() else None
    cfg = {"invertido": f("INVERTIDO"), "participaciones": f("PARTICIPACIONES"), "nav_compra": f("NAV_COMPRA")}
    if not cfg["invertido"] and CONF.exists():
        cfg.update(json.loads(CONF.read_text()))
    if not cfg["invertido"] or not (cfg["participaciones"] or cfg["nav_compra"]):
        raise RuntimeError("Faltan INVERTIDO y PARTICIPACIONES (o NAV_COMPRA) en los secretos")
    return cfg

def main():
    cfg = load_cfg()
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    price, date = fetch_nav()
    print(f"Precio leído: {price} a fecha {date}")
    if state.get("date") == date and state.get("price") == price:
        print("Sin novedades."); return

    units = cfg.get("participaciones") or cfg["invertido"] / cfg["nav_compra"]
    total = units * price
    gain = total - cfg["invertido"]
    lines = [f"📈 Mediolanum Activo FI", f"Precio: {price:.4f}".replace(".", ",") + f" € ({date[8:]}/{date[5:7]}/{date[:4]})"]
    if "price" in state:
        dp = price - state["price"]
        dv = dp * units
        lines.append(f"Variación: {eur(dp, True)} € / {dp/state['price']*100:+.2f} %  →  {eur(dv, True)} € en tu cartera")
    lines += [f"Valor total: {eur(total)} €",
              f"Beneficio: {eur(gain, True)} € ({gain/cfg['invertido']*100:+.2f} %)"]
    telegram("\n".join(lines))

    new = not HIST.exists()
    with HIST.open("a", newline="") as f:
        w = csv.writer(f)
        if new: w.writerow(["fecha", "precio"])
        w.writerow([date, price])
    STATE.write_text(json.dumps({"date": date, "price": price}))

if __name__ == "__main__":
    try: main()
    except Exception as e:
        print("ERROR:", e, file=sys.stderr); sys.exit(1)
