"""Duruş sebepleri – tek liste.

İşçi formu, kayıt düzeltme ve raporlar bu listeyi kullanır. Yeni bir sebep
için: önce migration ile TblIsciVardiyaKayit'a sütunu ve toplam_durus
formülüne ekle, sonra buraya bir satır ekle.
"""

DURUS_SEBEPLERI: list[tuple[str, str]] = [
    ("vardiya_basi_olcum", "Vardiya başı ölçüm"),
    ("ara_olcum", "Ara ölçüm"),
    ("kalipci_mudahelesi", "Kalıpçı müdahalesi"),
    ("transfer_kol_ayari", "Transfer kol ayarı"),
    ("cift_basma_onleme", "Çift basma önleme"),
    ("kalip_temizlik", "Kalıp temizlik"),
    ("pres_arizasi", "Pres arızası"),
    ("destacker_ayari", "Destacker ayarı"),
    ("kalip_degisimi", "Kalıp değişimi"),
    ("parca_kasasi_bekleme", "Parça kasası bekleme"),
    ("hurda_kasasi_bekleme", "Hurda kasası bekleme"),
    ("yanlis_basma_olcusel_ayar", "Yanlış basma / ölçüsel ayar"),
    ("diger_durus", "Diğer"),  # sebebi diger_aciklama'ya yazılır
]

DURUS_SUTUNLARI = [s for s, _ in DURUS_SEBEPLERI]

DIGER = "diger_durus"
DIGER_ACIKLAMA = "diger_aciklama"
DURUS_SINIRI_DK = 660  # tek bir duruş en fazla 11 saat
