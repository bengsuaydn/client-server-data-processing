# Proje 3 Gereksinimlerine Göre Yol Haritası

Bu yol haritası `project-requirements.md` dosyasındaki geliştirme sırasını izler. Her aşamayı tamamlayıp kabul ölçütünü karşıladıktan sonra sonraki aşamaya geç.

## Genel iş akışı

```text
Client → REST API → Job Registry
   │          │          │
   │ TCP      └─ RPC → Worker → Processor
   └─ girdi yükleme / rapor indirme

WebSocket Monitor, iş olaylarını panele gönderir.
```

## Aşamalar

1. **Yapılandırma — `server/config.py`**
   - Host ve portları, `DATA_DIR`, dosya boyutu sınırını ve zaman aşımını tanımla.
   - **Kabul ölçütü:** Adresler, portlar ve veri klasörü tek yerden değiştirilebiliyor.

2. **TCP protokolü — `common/tcp_framing.py`**
   - 4 bayt unsigned big-endian uzunluk başlığı ve UTF-8 JSON çerçevesini kur.
   - Tam bayt okuma, çerçeve alma/gönderme yardımcılarını yaz; kontrol mesajı sınırını uygula.
   - **Kabul ölçütü:** Mesajlar eksiksiz alınıp gönderilebiliyor; parçalı TCP okumaları doğru ele alınıyor.

3. **İş modeli ve Job Registry — `server/job_registry.py`**
   - İş kaydı alanlarını, benzersiz `job_id` üretimini ve kilitle korunan durum geçişlerini yaz.
   - Durumlar: `WAITING_FOR_UPLOAD → READY → PROCESSING → COMPLETED` veya `FAILED`.
   - **Kabul ölçütü:** Geçersiz/geçişi tekrarlanan durum değişiklikleri reddediliyor; eşzamanlı güncellemeler kayıtları bozmuyor.

4. **REST API — `server/api_server.py` (Flask)**
   - `GET /api/operations`, `POST /api/jobs`, `POST /api/jobs/{job_id}/run`, `GET /api/jobs/{job_id}` ve `GET /api/jobs/{job_id}/result` uç noktalarını yaz.
   - JSON doğrulaması ve yapılandırılmış hata yanıtlarını ekle.
   - **Kabul ölçütü:** Uç noktalar beklenen HTTP kodları ve JSON alanlarını döndürüyor.

5. **TCP dosya aktarımı — `server/file_transfer.py`**
   - UPLOAD/DOWNLOAD mesajlarını, dosya adı/uzantı/boyut/hash kontrollerini ve kısmi yükleme temizliğini kur.
   - **Kabul ölçütü:** Geçerli dosya `READY` oluyor; hatalı, büyük veya kesintiye uğramış yükleme güvenli biçimde reddediliyor.

6. **Processor’lar — `server/processors/`**
   - `text_report.py` ve `csv_summary.py` hesaplamalarını ağ katmanından bağımsız yaz.
   - `operation_catalog.py` ile izin verilen işlem adlarını ilgili fonksiyonlara eşle.
   - **Kabul ölçütü:** Her iki işlem tanımlı girdi ve hata koşullarında doğru sonuç/rapor üretiyor.

7. **RPC Client ve Worker — `server/rpc_client.py`, `server/rpc_worker.py`**
   - API ile ayrı süreçteki Worker arasında çerçeveli TCP/JSON mesajlaşmasını kur.
   - `request_id`, işlem izin listesi ve güvenli girdi yolu kontrollerini ekle; Worker eşzamanlı istekleri karşılasın.
   - **Kabul ölçütü:** API Worker’ı RPC ile çağırıyor; Worker işlem yapıp rapor ve yapılandırılmış yanıt döndürüyor.

8. **Uçtan uca akış**
   - İş oluşturma → TCP yükleme → REST ile çalıştırma → RPC/Worker işleme → REST sonucu → TCP rapor indirme adımlarını birleştir.
   - **Kabul ölçütü:** Bir iş baştan sona tamamlanıyor ve indirilen rapor sonuçla eşleşiyor.

9. **Eşzamanlılık, log ve hata dayanıklılığı**
   - İki istemciyi aynı anda çalıştır; iş verilerinin karışmadığını kontrol et.
   - Bağlantı kesilmesi ve sunucu hatalarını ele al; gerekli olayları logla.
   - **Kabul ölçütü:** Bir işteki hata diğer işi veya servisleri durdurmuyor; olaylar izlenebilir biçimde loglanıyor.

10. **WebSocket Monitor — bonus**
    - İş olaylarını ve başlangıç görüntüsünü canlı gönder; aktif/tamamlanan/başarısız iş sayılarını göster ve paneli salt okunur tut.
    - **Kabul ölçütü:** İzleme bağlantısı kapanınca ana servisler çalışmaya devam ediyor.

11. **Test, dokümantasyon ve teslim**
    - Zorunlu T01–T07 testlerini ve kanıtlarını tamamla. WebSocket uygulanmışsa bonus T08’i de doğrula.
    - README’de kurulum, başlatma, portlar, örnekler, protokoller, veri ve log konumlarını açıkla.
    - Tek arşiv teslim et; öğrenci bilgilerini README’ye ve istenen biçimde arşiv adına ekle.
    - **Kabul ölçütü:** Temiz ortamda kurulum ve uçtan uca çalışma adımları takip edilebiliyor; test kanıtları mevcut.

## Uygulama kuralı

Bir aşamanın kabul ölçütü karşılanmadan sonraki aşamaya geçme. Önce tek istemciyle temel akışı tamamla; ardından eşzamanlılık, hata durumları ve bonus izlemeyi ekle.
