# Offline / tek oyunculu oyunlar için hedef bulup tıklama aracı (Windows)
# Kurulum: pip install opencv-python numpy mss pydirectinput pyautogui
import base64, ctypes, glob, json, os, queue, sys, threading, time
import tkinter as tk
from tkinter import ttk, messagebox

try:  # Windows ölçekleme (%125, %150) koordinatları bozmasın
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import cv2, mss, numpy as np, pyautogui, pydirectinput

pyautogui.PAUSE = pydirectinput.PAUSE = 0
pydirectinput.FAILSAFE = False

KLASOR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
HEDEFLER = os.path.join(KLASOR, "hedefler")
AYAR = os.path.join(KLASOR, "ayarlar.json")
os.makedirs(HEDEFLER, exist_ok=True)

MODLAR = ["1: 3D SendInput (göreli)", "2: 3D DirectInput (göreli)",
          "3: İmleç SendInput (mutlak)", "4: İmleç PyAutoGUI"]
VARSAYILAN = {"mod": MODLAR[0], "benzerlik": 0.80, "kx": 1.0, "ky": 1.0,
              "adim": 0.8, "tolerans": 8, "bekle": 0.03, "tik_suresi": 0.03,
              "sonra_bekle": 0.15, "max_adim": 200, "ofset_x": 0, "ofset_y": 0,
              "coklu_olcek": 1, "bolge": None, "kalibre": None, "yasak": [], "elle_ayar": 0, "daire": 1, "min_yaricap": 10, "max_yaricap": 80, "min_renk": 50, "daire_kesinlik": 0.8, "renk": 1, "renk_tolerans": 12, "min_alan": 80}

NOTLAR = """NOTLAR
F8: Başlat / Durdur      F9: Acil durdur
F7: Otomatik kalibrasyon (3D modda başlamadan önce ZORUNLU, 10-20 sn)
Kalibrasyon sırasında fareye dokunma; kamera kendi kendine oynayacak.

KULLANIM
1) Oyunu PENCERELİ TAM EKRAN (borderless) yap.
2) 'Alan seç' veya 'Hedef ekle' tuşuna bas, 3 saniyede oyuna geç.
   Ekran görüntüsü açılınca kutu çiz. ESC iptal eder.
3) Hedefi küçük ve sıkı kırp, arka plan az olsun. Birkaç açıdan ekleyebilirsin.
4) 3D oyunda 1. modu seç. Hedef ekrandayken F7'ye bas.
5) F8 ile başlat.

KALİBRASYON (hedef üzerinden)
Hedef ekranda ve nişana yakın, hedef SABİT ve mümkünse tek olsun. F7, fareye dokunma.
Sonuçlar kalibrasyon_log.txt dosyasına yazılır.

KALİBRASYONSUZ (ELLE AYAR)
Ayarlar: elle_ayar=1, kx=1.0, ky=1.0, adim=0.3, Kaydet. F8 ile başlat.
Yavaş yaklaşıyorsa kx/ky artır, geçip sallanıyorsa azalt, ters gidiyorsa başına eksi koy.

DAİRE MODU (daire=1, varsayılan)
Hedef eklemeye gerek yok. Önce 'Görme testi': yeşil halka sadece hedefte olmalı.
Hedefi görmüyor: daire_kesinlik 0.6, min_renk 25 yap.
Fazla şey işaretliyor: daire_kesinlik 0.9, min_renk 80 yap.
Boyut: min_yaricap / max_yaricap (piksel).

RENK MODU (renk=1, varsayılan)
Hedef ekle ile dairenin İÇİNDEN sıkı kırp. Her renk için bir örnek ekle.
Görmüyor: renk_tolerans 18. Fazla şey işaretliyor: renk_tolerans 8, min_alan artır.

SORUN ÇÖZME
Fare köşeye/aşağı kaçıyor: 3D oyunda 3 ve 4. modu kullanma. F7 yap.
Hedefi geçip sağa sola sallanıyor: 'Adım oranı'nı 0.4-0.6 yap, 'Bekleme'yi artır.
Çok yavaş gidiyor: Adım oranını artır, Bekleme'yi azalt, Alanı küçült.
Hedefe varmıyor / ters gidiyor: F7'yi tekrar yap. kx, ky eksi ise eksen ters.
Varıyor ama tıklamıyor: Tolerans'ı artır veya Tık süresi'ni 0.08 yap.
Hiç hareket yok: 2. modu dene. Programı yönetici olarak çalıştır.
Chat / skor / yazılara tıklıyor: "Yok sayılacak alan ekle" ile üstlerine kutu çiz.
Yanlış şeye tıklıyor: Benzerlik'i 0.85-0.90 yap.
Hedefi görmüyor: Benzerlik'i 0.70 yap, yeni resim ekle, çoklu ölçek = 1.
Nişan tam ortada değil: ofset_x / ofset_y (piksel).
Oyunda 'Ham giriş / Raw input' aç, fare ivmesini kapat.
Fare DPI'ını veya oyun hassasiyetini değiştirirsen F7'yi tekrar yap.
"""

U = ctypes.windll.user32

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("data", ctypes.c_ulong),
                ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("extra", ctypes.c_void_p)]

class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("mi", MOUSEINPUT)]

def gonder(flags, dx=0, dy=0):
    i = INPUT(0, MOUSEINPUT(int(dx), int(dy), 0, flags, 0, None))
    U.SendInput(1, ctypes.byref(i), ctypes.sizeof(i))

def goreli(mod, dx, dy):
    if mod[0] == "2":
        pydirectinput.moveRel(int(dx), int(dy), relative=True)
        return
    # küçük adımlarla yavaş döndür: kalibrasyon ve nişan aynı şekilde hareket eder
    n = max(1, int(np.ceil(max(abs(dx), abs(dy)) / 6)))
    ox = oy = 0
    for i in range(1, n + 1):
        x, y = round(dx * i / n), round(dy * i / n)
        gonder(0x0001, x - ox, y - oy)
        ox, oy = x, y
        time.sleep(0.003)

def imlec(mod, x, y):
    if mod[0] == "3":
        w, h = U.GetSystemMetrics(0), U.GetSystemMetrics(1)
        gonder(0x8001, round(x * 65535 / (w - 1)), round(y * 65535 / (h - 1)))
    else:
        pyautogui.moveTo(int(x), int(y))

def tikla(mod, sure):
    if mod[0] == "4":
        pyautogui.mouseDown(); time.sleep(sure); pyautogui.mouseUp()
    elif mod[0] == "2":
        pydirectinput.mouseDown(); time.sleep(sure); pydirectinput.mouseUp()
    else:
        gonder(0x0002); time.sleep(sure); gonder(0x0004)

def yakala(sct, bolge=None):
    m = sct.monitors[1]
    if bolge:
        m = dict(zip(("left", "top", "width", "height"), bolge))
    return cv2.cvtColor(np.array(sct.grab(m)), cv2.COLOR_BGRA2BGR)

def sablonlar(coklu):
    liste = []
    for yol in glob.glob(os.path.join(HEDEFLER, "*.png")):
        img = cv2.imdecode(np.fromfile(yol, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        for s in ([1, 0.85, 1.15, 0.7, 1.35] if coklu else [1]):
            liste.append(cv2.resize(img, None, fx=s, fy=s))
    return liste

def daireler(kare, a):
    """Renge bakmadan daire arar, soluk (gri) daireleri eler."""
    gri = cv2.GaussianBlur(cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY), (5, 5), 1.2)
    doygun = cv2.cvtColor(kare, cv2.COLOR_BGR2HSV)[:, :, 1]
    # doygunluk kanalı, yarı şeffaf renkli daireleri kayadan ayırmaya yardım eder
    sonuc = []
    for img in (cv2.GaussianBlur(doygun, (5, 5), 1.2), gri):
        c = cv2.HoughCircles(img, cv2.HOUGH_GRADIENT_ALT, dp=1.5, minDist=a["min_yaricap"] * 2,
                             param1=100, param2=a["daire_kesinlik"],
                             minRadius=int(a["min_yaricap"]), maxRadius=int(a["max_yaricap"]))
        for x, y, r in ([] if c is None else c[0]):
            maske = np.zeros(doygun.shape, np.uint8)
            cv2.circle(maske, (int(x), int(y)), max(2, int(r * 0.7)), 255, -1)
            if cv2.mean(doygun, maske)[0] >= a["min_renk"] and \
                    all(np.hypot(x - i, y - j) > r for i, j, _ in sonuc):
                sonuc.append((float(x), float(y), float(r)))
    return sonuc

def renk_ogren(ornekler):
    """Kırpılan hedef resimlerinin ortasındaki canlı renkleri çıkarır."""
    renkler = []
    for img in ornekler:
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).reshape(-1, 3)
        canli = hsv[(hsv[:, 1] > 50) & (hsv[:, 2] > 50)]
        if len(canli) < 10:
            continue
        h = int(np.bincount(canli[:, 0], minlength=180).argmax())
        ayni = canli[np.abs((canli[:, 0].astype(int) - h + 90) % 180 - 90) <= 10]
        renkler.append((h, float(np.median(ayni[:, 1])), float(np.median(ayni[:, 2]))))
    return renkler

def renkli_bul(kare, a):
    hsv = cv2.cvtColor(kare, cv2.COLOR_BGR2HSV)
    H, S, V = (hsv[:, :, i].astype(np.int16) for i in range(3))
    maske = np.zeros(H.shape, np.uint8)
    for h, sat, val in a["renkler"]:
        maske[(np.abs((H - h + 90) % 180 - 90) <= a["renk_tolerans"])
              & (S >= sat * 0.5) & (V >= val * 0.4)] = 255
    maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    sonuc = []
    for c in cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        alan = cv2.contourArea(c)
        # yarım / çeyrek daire dışbükeydir; dağınık doku lekeleri elenir
        if alan < a["min_alan"] or alan / max(1, cv2.contourArea(cv2.convexHull(c))) < 0.8:
            continue
        M = cv2.moments(c)
        x, y = M["m10"] / M["m00"], M["m01"] / M["m00"]
        sonuc.append((x, y, float(np.sqrt(alan / np.pi))))
    return sonuc

def bul(kare, liste, esik):
    if isinstance(liste, dict) and liste.get("renk"):
        return [(x, y) for x, y, _ in renkli_bul(kare, liste)]
    if isinstance(liste, dict):  # daire modu
        return [(x, y) for x, y, _ in daireler(kare, liste)]
    noktalar = []
    for t in liste:
        h, w = t.shape[:2]
        if h > kare.shape[0] or w > kare.shape[1]:
            continue
        r = np.nan_to_num(cv2.matchTemplate(kare, t, cv2.TM_CCOEFF_NORMED), posinf=0, neginf=0)
        for _ in range(5):
            _, skor, _, (x, y) = cv2.minMaxLoc(r)
            if skor < esik:
                break
            noktalar.append((x + w / 2, y + h / 2))
            r[max(0, y - h // 2):y + h // 2 + 1, max(0, x - w // 2):x + w // 2 + 1] = -1
    return noktalar

class Uygulama:
    def __init__(self, root):
        self.root, self.calisiyor, self.mesgul = root, False, False
        self.mesaj = queue.Queue()
        self.ayar = dict(VARSAYILAN)
        try:
            with open(AYAR, encoding="utf-8") as f:
                self.ayar.update(json.load(f))
        except (OSError, ValueError):
            pass
        root.title("Hedef Tıklayıcı (offline)")
        root.attributes("-topmost", True)
        self.durum = tk.StringVar(value="Hazır. Önce Notlar'ı oku.")
        sekme = ttk.Notebook(root); sekme.pack(fill="both", expand=True)
        ana, ayr = ttk.Frame(sekme, padding=10), ttk.Frame(sekme, padding=10)
        sekme.add(ana, text="Ana"); sekme.add(ayr, text="Ayarlar")
        for ad, is_ in [("Alan seç", lambda: self.sec(False)), ("Tüm ekranı tara", self.tum_ekran),
                        ("Görme testi (fare oynamaz)", self.gorme_testi), ("Hedef ekle", lambda: self.sec(True)), ("Hedefleri sil", self.sil),
                        ("Yok sayılacak alan ekle (yazı/chat)", lambda: self.sec("yasak")),
                        ("Yok sayılan alanları temizle", self.yasak_sil),
                        ("Otomatik kalibrasyon (F7)", self.kalibre), ("Başlat/Durdur (F8)", self.degistir),
                        ("Notlar", self.notlar)]:
            ttk.Button(ana, text=ad, command=is_, width=30).pack(pady=2)
        self.var = {}
        for i, k in enumerate([k for k in VARSAYILAN if k not in ("bolge", "kalibre", "yasak")]):
            ttk.Label(ayr, text=k).grid(row=i, column=0, sticky="w")
            v = tk.StringVar(value=str(self.ayar[k])); self.var[k] = v
            w = (ttk.Combobox(ayr, textvariable=v, values=MODLAR, state="readonly", width=28)
                 if k == "mod" else ttk.Entry(ayr, textvariable=v, width=31))
            w.grid(row=i, column=1, pady=1)
        ttk.Button(ayr, text="Kaydet / Uygula", command=self.kaydet).grid(columnspan=2, row=20, pady=6)
        ttk.Label(root, textvariable=self.durum, wraplength=320, padding=6).pack()
        self.tuslar = {0x76: False, 0x77: False, 0x78: False}
        self.dongu()

    def dongu(self):
        for kod, is_ in [(0x76, self.kalibre), (0x77, self.degistir), (0x78, self.durdur)]:
            basili = bool(U.GetAsyncKeyState(kod) & 0x8000)
            if basili and not self.tuslar[kod]:
                is_()
            self.tuslar[kod] = basili
        while not self.mesaj.empty():
            self.durum.set(self.mesaj.get())
        self.root.after(30, self.dongu)

    def kaydet(self):
        try:
            for k, v in self.var.items():
                tip = type(VARSAYILAN[k])
                self.ayar[k] = tip(v.get().replace(",", ".")) if tip is not str else v.get()
        except ValueError:
            messagebox.showerror("Hata", f"'{k}' değeri geçersiz.")
            return False
        with open(AYAR, "w", encoding="utf-8") as f:
            json.dump(self.ayar, f, indent=2)
        self.durum.set("Ayarlar kaydedildi.")
        return True

    def tum_ekran(self):
        self.ayar["bolge"] = None; self.kaydet()

    def yasak_sil(self):
        self.durdur()
        self.ayar["yasak"] = []; self.kaydet()

    def sil(self):
        if messagebox.askyesno("Sil", "Tüm hedef resimleri silinsin mi?"):
            for y in glob.glob(os.path.join(HEDEFLER, "*.png")):
                os.remove(y)

    def sec(self, hedef_mi):
        self.durdur()
        self.durum.set("3 saniye içinde oyuna geç...")
        self.root.after(3000, lambda: self.secim_ekrani(hedef_mi))

    def secim_ekrani(self, hedef_mi):
        with mss.mss() as sct:
            kare = yakala(sct)
        ust = tk.Toplevel(self.root)
        ust.attributes("-fullscreen", True); ust.attributes("-topmost", True)
        c = tk.Canvas(ust, cursor="cross", highlightthickness=0); c.pack(fill="both", expand=True)
        ust.resim = tk.PhotoImage(data=base64.b64encode(cv2.imencode(".png", kare)[1].tobytes()))
        c.create_image(0, 0, image=ust.resim, anchor="nw")
        bas = [0, 0]
        def basla(e):
            bas[:] = e.x, e.y
        def ciz(e):
            c.delete("k"); c.create_rectangle(*bas, e.x, e.y, outline="red", width=2, tags="k")
        def bitir(e):
            x, y = min(bas[0], e.x), min(bas[1], e.y)
            w, h = abs(e.x - bas[0]), abs(e.y - bas[1])
            ust.destroy()
            if w < 6 or h < 6:
                return
            if hedef_mi == "yasak":
                self.ayar["yasak"] = self.ayar["yasak"] + [[x, y, w, h]]; self.kaydet()
                self.durum.set("Bu alan artık yok sayılacak.")
            elif hedef_mi:
                yol = os.path.join(HEDEFLER, f"{int(time.time()*1000)}.png")
                cv2.imencode(".png", kare[y:y+h, x:x+w])[1].tofile(yol)
                self.durum.set("Hedef kaydedildi.")
            else:
                self.ayar["bolge"] = [x, y, w, h]; self.kaydet()
        c.bind("<Button-1>", basla); c.bind("<B1-Motion>", ciz); c.bind("<ButtonRelease-1>", bitir)
        ust.bind("<Escape>", lambda e: ust.destroy()); ust.focus_force()

    def _liste(self, a):
        if a["renk"]:
            r = renk_ogren(sablonlar(0))
            return dict(a, renkler=r) if r else None
        return dict(a) if a["daire"] else sablonlar(a["coklu_olcek"])

    def gorme_testi(self):
        self.durdur()
        if not self.kaydet():
            return
        self.durum.set("3 saniye içinde oyuna geç...")
        self.root.after(3000, self._goster)

    def _goster(self):
        with mss.mss() as sct:
            kare = yakala(sct)
        bx, by, g, u = self.ayar["bolge"] or [0, 0, kare.shape[1], kare.shape[0]]
        liste = self._liste(self.ayar)
        if not liste:
            self.durum.set("Önce Hedef ekle ile daireyi seç.")
            return
        parca = kare[by:by+u, bx:bx+g]
        bulunan = renkli_bul(parca, liste) if self.ayar["renk"] else daireler(parca, self.ayar)
        for x, y, r in bulunan:
            cv2.circle(kare, (int(x + bx), int(y + by)), int(r) + 3, (0, 255, 0), 3)
        ust = tk.Toplevel(self.root)
        ust.attributes("-fullscreen", True); ust.attributes("-topmost", True)
        ust.resim = tk.PhotoImage(data=base64.b64encode(cv2.imencode(".png", kare)[1].tobytes()))
        tk.Label(ust, image=ust.resim, borderwidth=0).pack()
        ust.bind("<Button-1>", lambda e: ust.destroy()); ust.bind("<Escape>", lambda e: ust.destroy())
        ust.focus_force()
        self.durum.set(f"{len(bulunan)} daire bulundu. Kapatmak için tıkla.")

    def kalibre(self):
        if self.calisiyor or self.mesgul or not self.kaydet():
            return
        if self.ayar["mod"][0] in "34":
            self.durum.set("İmleç modlarında kalibrasyon gerekmez.")
            return
        self.mesgul, self.iptal = True, False
        threading.Thread(target=self._kalibre, args=(dict(self.ayar),), daemon=True).start()

    def _olc(self, sct, a, liste, b, eksen, sayim):
        """Fareyi oynatır, HEDEFİN kaç piksel kaydığını ve gecikmeyi ölçer, geri alır."""
        def ara(yakin):
            p = [(x + b[0], y + b[1]) for x, y in bul(yakala(sct, b), liste, a["benzerlik"])]
            p = [q for q in p if np.hypot(q[0]-yakin[0], q[1]-yakin[1]) < b[3] * 0.25]
            return min(p, key=lambda q: np.hypot(q[0]-yakin[0], q[1]-yakin[1])) if p else None
        m = sct.monitors[1]
        once = ara((m["width"] / 2, m["height"] / 2))
        if once is None:
            return "yok", 0
        d = [0, 0]; d[eksen] = sayim
        goreli(a["mod"], *d)
        t0, iz = time.time(), []
        while time.time() - t0 < 0.7:  # sabit süre izle: gecikmeli oyunlarda erken ölçme
            q = ara(once)
            iz.append((time.time() - t0, q))
            time.sleep(0.01)
        goreli(a["mod"], -d[0], -d[1]); time.sleep(0.7)
        son = iz[-1][1]
        if son is None:
            return "kayip", 0
        gecikme = next(t for t, q in iz if q and np.hypot(q[0]-son[0], q[1]-son[1]) < 3)
        return son[eksen] - once[eksen], gecikme

    def _kalibre(self, a):
        kayit = []
        try:
            for i in (5, 4, 3, 2, 1):
                if self.iptal:
                    return
                self.mesaj.put(f"Oyuna geç, nişanı hedefin yakınına getir: {i}")
                time.sleep(1)
            liste = self._liste(a)
            if not liste:
                self.mesaj.put("Önce Hedef ekle ile daireyi seç.")
                return
            sonuc, gecikmeler = [], []
            with mss.mss() as sct:
                m = sct.monitors[1]
                b = a["bolge"] or [m["left"], m["top"], m["width"], m["height"]]
                for eksen, ad in enumerate(("yatay", "dikey")):
                    sayim, oranlar = 20, []
                    for tur in range(14):
                        if self.iptal:
                            return
                        self.mesaj.put(f"Kalibrasyon ({ad}) {tur+1}. F9 = iptal")
                        px, g = self._olc(sct, a, liste, b, eksen, sayim)
                        kayit.append(f"{ad} hareket={sayim} kayma={px} gecikme={g:.3f}")
                        if px == "yok":
                            self.mesaj.put("Hedef görünmüyor. Görme testi yap, nişanı hedefe yaklaştır.")
                            return
                        if px == "kayip" or abs(px) > b[3] * 0.2:
                            sayim = int(sayim / 2) or 2
                        elif abs(px) < 20:
                            sayim = max(-1500, min(1500, sayim * 2))
                        else:
                            oranlar.append(-sayim / px); gecikmeler.append(g)
                            sayim = -sayim
                            if len(oranlar) == 4:
                                break
                    orta = float(np.median(oranlar)) if oranlar else 0
                    tutarli = [o for o in oranlar if abs(o - orta) <= 0.15 * abs(orta)]
                    if len(tutarli) < 3:
                        self.mesaj.put(f"Kalibrasyon tutarsız ({ad}). kalibrasyon_log.txt dosyasına bak.")
                        return
                    sonuc.append(round(float(np.median(tutarli)), 4))
            bekle = round(max(gecikmeler) + 0.06, 3)
            self.root.after(0, lambda: self.uygula(*sonuc, bekle, a["mod"]))
        except Exception as e:
            kayit.append(repr(e)); self.mesaj.put(f"Hata: {e}")
        finally:
            with open(os.path.join(KLASOR, "kalibrasyon_log.txt"), "w", encoding="utf-8") as f:
                f.write("\n".join(kayit))
            self.mesgul = False

    def uygula(self, kx, ky, bekle, mod):
        for k, v in (("kx", kx), ("ky", ky), ("bekle", bekle), ("adim", 0.7), ("max_adim", 40)):
            self.var[k].set(str(v))
        with mss.mss() as sct:
            m = sct.monitors[1]
        self.ayar["kalibre"] = [mod, m["width"], m["height"], "hedef"]
        self.kaydet()
        self.durum.set(f"HAZIR! kx={kx}, ky={ky}, gecikme={bekle}s. Hedef ekle, F8 ile başlat.")

    def durdur(self):
        self.calisiyor, self.iptal = False, True
        self.durum.set("Durdu.")

    def degistir(self):
        if self.calisiyor:
            return self.durdur()
        if self.mesgul or not self.kaydet():
            return
        if self.ayar["mod"][0] in "12" and not self.ayar["elle_ayar"]:
            with mss.mss() as sct:
                m = sct.monitors[1]
            if self.ayar["kalibre"] != [self.ayar["mod"], m["width"], m["height"], "hedef"]:
                self.durum.set("Önce kalibrasyon yap (F7) veya Ayarlar'da elle_ayar = 1 yap.")
                return
        liste = self._liste(self.ayar)
        if not liste:
            self.durum.set("Önce hedef ekle.")
            return
        self.calisiyor = self.mesgul = True
        self.durum.set("Çalışıyor. F9 = durdur")
        threading.Thread(target=self._calis, args=(dict(self.ayar), liste), daemon=True).start()

    def _calis(self, a, liste):
        try:
            kamera = a["mod"][0] in "12"
            son, adim_sayisi, onceki_uzaklik, kotu = None, 0, None, 0
            with mss.mss() as sct:
                m = sct.monitors[1]
                b = a["bolge"] or [m["left"], m["top"], m["width"], m["height"]]
                cx = m["left"] + m["width"] / 2 + a["ofset_x"]
                cy = m["top"] + m["height"] / 2 + a["ofset_y"]
                while self.calisiyor:
                    p = [(x + b[0], y + b[1]) for x, y in bul(yakala(sct, b), liste, a["benzerlik"])]
                    p = [(x, y) for x, y in p if not any(
                        i <= x <= i + g and j <= y <= j + u for i, j, g, u in a["yasak"])]
                    if son:  # az önce tıklanan hedef duruyorsa tekrar tıklama
                        yakin = max(a["tolerans"] * 3, 25)
                        eski = [q for q in p if np.hypot(q[0]-son[0], q[1]-son[1]) < yakin]
                        p = [q for q in p if q not in eski]
                        if not eski:
                            son = None
                    if not p or not self.calisiyor:
                        adim_sayisi, onceki_uzaklik, kotu = 0, None, 0
                        time.sleep(0.01)
                        continue
                    x, y = min(p, key=lambda q: np.hypot(q[0]-cx, q[1]-cy))
                    if kamera:
                        dx, dy = x - cx, y - cy
                        if np.hypot(dx, dy) > a["tolerans"]:
                            adim_sayisi += 1
                            uzaklik = np.hypot(dx, dy)
                            kotu = kotu + 1 if onceki_uzaklik and uzaklik > onceki_uzaklik * 1.3 else 0
                            onceki_uzaklik = uzaklik
                            if kotu >= 3:
                                self.mesaj.put("Hedeften uzaklaşıyor, durdum. F7 ile tekrar kalibre et.")
                                break
                            sinir = b[3] * 0.15  # tek adımda en fazla kayma (piksel)
                            oran = min(1, sinir / uzaklik)
                            dx, dy = dx * oran, dy * oran
                            if adim_sayisi > a["max_adim"]:
                                self.mesaj.put("Hedefe varılamadı. Notlar'a bak, F7 yap.")
                                break
                            goreli(a["mod"], round(dx * a["kx"] * a["adim"]),
                                   round(dy * a["ky"] * a["adim"]))
                            time.sleep(a["bekle"])
                            continue
                        son = (cx, cy)
                    else:
                        imlec(a["mod"], x, y); time.sleep(a["bekle"])
                        son = (x, y)
                    tikla(a["mod"], a["tik_suresi"])
                    adim_sayisi, onceki_uzaklik, kotu = 0, None, 0
                    time.sleep(a["sonra_bekle"])
        except Exception as e:
            self.mesaj.put(f"Hata: {e}")
        finally:
            self.calisiyor = self.mesgul = False

    def notlar(self):
        p = tk.Toplevel(self.root); p.title("Notlar"); p.attributes("-topmost", True)
        t = tk.Text(p, width=80, height=32, wrap="word"); t.pack(fill="both", expand=True)
        t.insert("1.0", NOTLAR); t.config(state="disabled")

if __name__ == "__main__":
    r = tk.Tk(); Uygulama(r); r.mainloop()
