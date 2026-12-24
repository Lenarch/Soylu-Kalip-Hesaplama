"""Kilitlenmede (SQL Server 1205) isteği baştan çalıştırır.

SQL Server birbirini bekleyen iki işlemden birini iptal eder ve o işlemin TAMAMINI geri alır; baştan çalıştırmak
güvenlidir. Örnek: bir amir bekleyen işleri listelerken diğeri onaylıyor. Liste önce onay dizinini sonra kaydı,
onay önce kaydı sonra dizini kilitler; bu sırayı SQL Server seçtiği için kodda düzeltilemez.

Yalnız KilitlenmeHata tekrarlanır. Bağlantı kopması ya da commit hatasında işlemin yazılıp yazılmadığı bilinmez.
"""
import asyncio
import random

DENEME = 3


class KilitTekrari:
    """En içteki katman: gövde sınırı isteği yalnız bir kez görür."""

    def __init__(self, uygulama):
        self.uygulama = uygulama

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.uygulama(scope, receive, send)
        gelen: list[dict] = []          # okunan gövde; tekrar denemede baştan verilir
        for kalan in range(DENEME - 1, -1, -1):
            isaret = {"kilitlendi": False}
            sira, birak = iter(list(gelen)), False

            async def oku(sira=sira):
                for mesaj in sira:
                    return mesaj
                mesaj = await receive()
                if mesaj["type"] == "http.request":
                    gelen.append(mesaj)
                return mesaj

            async def gonder(mesaj, isaret=isaret, kalan=kalan):
                nonlocal birak
                if mesaj["type"] == "http.response.start" and isaret["kilitlendi"] and kalan:
                    birak = True        # 503 gönderilmez, istek baştan çalışacak
                if not birak:
                    await send(mesaj)

            await self.uygulama({**scope, "soylu_kilit": isaret}, oku, gonder)
            if not birak:
                return
            await asyncio.sleep(random.uniform(0.02, 0.1))
