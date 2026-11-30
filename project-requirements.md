# Proje 3 Gereksinimleri

## 1. Projenin amacı

İstemci bir veri işleme işi oluşturur, ilgili dosyayı sunucuya gönderir, iş ayrı bir Worker sürecinde yürütülür ve sonuç REST API üzerinden sorgulanıp JSON raporu olarak TCP üzerinden indirilebilir.

Uçtan uca akış:

```text
İş oluştur → Dosya yükle → İşi başlat → Sonucu sorgula → Raporu indir
```

## 2. Desteklenen işlemler

- **`text_report`**: UTF-8 `.txt` dosyasından `character_count`, `word_count` ve `line_count` üretir.
- **`csv_summary`**: UTF-8 `.csv` dosyasını (isteğe bağlı UTF-8 BOM ile) okuyup `data_row_count` ve sütun özetlerini üretir.
- CSV başlıkları boş olmamalı ve boşluklar temizlendikten sonra benzersiz olmalı.
- Tamamen boş CSV kayıtları yok sayılmalı. Her veri satırının alan sayısı başlık sayısıyla aynı olmalı.
- Bir sütundaki boş olmayan tüm değerler sonlu sayılarsa `value_count`, `min`, `max` ve iki ondalığa yuvarlanmış `mean` üretilmeli. Diğer sütunlarda `non_empty_count` üretilmeli.

## 3. Bileşenler ve görevleri

- **Python Client**: İşlemleri listeler; iş oluşturur, dosya yükler, işi başlatır, durum/sonuç sorgular ve raporu indirir.
- **REST API**: İş oluşturma ve yaşam döngüsünü yönetir; RPC isteğini başlatır.
- **TCP File Transfer**: Girdi dosyasını alır ve rapor dosyasını gönderir. REST API ile aynı süreçte çalışıp aynı Job Registry nesnesini kullanır.
- **RPC Worker**: Ayrı süreçte çalışır; RPC isteklerini alır, izinli processor'ı çağırır, raporu kaydeder ve sonucu API'ye döndürür.
- **Job Registry**: İş kayıtlarını API sürecinin belleğinde tutar. Veritabanı zorunlu değildir.
- **WebSocket Monitor**: İş olaylarını salt okunur biçimde canlı gösterir; bonus özelliktir.

## 4. İş durumları

İzin verilen akış:

```text
WAITING_FOR_UPLOAD → READY → PROCESSING → COMPLETED
                                      └→ FAILED
```

- İş yalnızca `READY` durumundayken ve yalnızca bir kez başlatılmalı.
- Yükleme başarısız veya yarıda kesilmişse kısmi dosya silinmeli; iş `WAITING_FOR_UPLOAD` durumunda kalmalı.
- Sunucu yeniden başladığında RAM'deki Job Registry'nin sıfırlanması kabul edilebilir.

## 5. REST API

API JSON kullanmalı ve şu uç noktaları sağlamalı:

| Metot ve yol | Görev |
|---|---|
| `GET /api/operations` | İzin verilen işlemleri listeler. |
| `POST /api/jobs` | İş oluşturur; `job_id` döndürür. |
| `POST /api/jobs/{job_id}/run` | Hazır işi başlatır; `202` döndürür. |
| `GET /api/jobs/{job_id}` | İşin durumunu gösterir. |
| `GET /api/jobs/{job_id}/result` | İş sonucunu veya uygun durum/hata yanıtını verir. |

- Hata yanıtları üst düzey `error` nesnesi ve içinde `code`, `message` alanları içermeli.
- Bilinmeyen işler için `404`, geçersiz durum için `409`, işleme hatası için `422` kullanılmalı.
- Traceback veya iç sistem ayrıntıları istemciye gönderilmemeli.

## 6. TCP dosya aktarımı

- Her kontrol mesajı şu biçimde çerçevelenmeli: **4 bayt unsigned big-endian uzunluk + UTF-8 JSON gövdesi**.
- TCP yüklemesinde JSON başlığını bildirilen sayıda ham dosya baytı izlemeli.
- İndirmede JSON yanıt başlığını raporun ham baytları izlemeli.
- Kontrol mesajı en fazla 64 KiB olmalı.
- Girdi dosyası en fazla 10 MiB olmalı; tam 10 MiB kabul edilmeli.
- Dosya adı 1–255 UTF-8 bayt olmalı; yol ayırıcıları ve `.` / `..` kabul edilmemeli.
- `text_report` için `.txt`, `csv_summary` için `.csv` kabul edilmeli; uzantı karşılaştırması büyük/küçük harfe duyarsız olmalı.
- Client ve sunucu SHA-256 özeti hesaplayıp karşılaştırmalı. Bu kontrol şifreleme veya kimlik doğrulama değildir.
- Boyut/hash uyuşmazlığı veya bağlantı kesilmesi hâlinde kısmi dosya silinmeli.
- Bir TCP bağlantısında tek yükleme veya indirme işlemi yapılmalı; hatalı bağlantı tüm servisi düşürmemeli.

## 7. RPC ve Worker

- Worker ayrı süreçte ve ayrı TCP portunda çalışmalı.
- API, Worker'ı doğrudan Python fonksiyon çağrısıyla değil TCP üzerinden JSON RPC isteğiyle çağırmalı.
- RPC mesajları da 4 bayt uzunluk önekli JSON çerçevesi kullanmalı.
- İstek; benzersiz `request_id`, `job_id`, izinli `operation` ve güvenli göreli `input_file` içermeli.
- Worker işlem adını izin listesinde doğrulamalı ve girdi yolunun ilgili iş klasörünün dışına çıkmasını engellemeli.
- Worker raporu iş klasörüne yazmalı; sonucu ve rapor adını API'ye bildirmeli.
- Worker aynı anda en az iki isteği işleyebilmeli.

## 8. Dosyalar ve çalışma verileri

- Girdi ve raporlar ortak `DATA_DIR/jobs/{job_id}/` altında tutulmalı.
- Önerilen rapor adları `text_report.json` ve `csv_summary.json`.
- API ve Worker logları çalışma verisi alanında tutulmalı.
- Varsayılan dinleme adresi `127.0.0.1` olmalı; adres ve portlar yapılandırılabilir olmalı.

## 9. Eşzamanlılık, hata yönetimi ve güvenlik

- En az iki istemcinin farklı işleri aynı anda yürütebilmesi sağlanmalı.
- API içindeki ortak Job Registry güncellemeleri kilitle korunmalı. Kilit, ağ veya uzun işlem boyunca tutulmamalı.
- Worker eşzamanlı bağlantıları sıraya dizip tek tek işlemek yerine paralel karşılamalı.
- Ağdan gelen alanlar, türler, uzunluklar ve izinli değerler doğrulanmalı.
- İşlem adı sabit izin listesinden seçilmeli; istemciden modül yolu, fonksiyon adı veya komut çalıştırılmamalı.
- Güvenilmeyen veride `pickle` veya `eval()` kullanılmamalı.
- Dosya yolları normalize edilerek iş klasörü sınırında tutulmalı.
- Kimlik doğrulama proje kapsamında zorunlu değil; servisler varsayılan olarak yalnızca yerel makinede dinlemeli.

## 10. WebSocket Monitor (bonus)

- Yeni iş ve durum değişikliklerini canlı göstermeli.
- Başlangıçta mevcut işlerin görüntüsünü göndermeli.
- Aktif, tamamlanmış ve başarısız iş sayılarını canlı güncellemeli.
- Salt okunur olmalı; WebSocket üzerinden iş oluşturma veya durum değiştirme kabul etmemeli.
- İzleme bağlantısının kapanması temel API, TCP ve Worker akışını etkilememeli.

## 11. Zorunlu testler ve kabul ölçütleri

- **T01** REST ile işlem listeleme ve iş oluşturma.
- **T02** TCP dosya yükleme, boyut/hash kontrolü ve `READY` durumu.
- **T03** İki işlem türünün RPC Worker üzerinden çalışması.
- **T04** Raporun TCP üzerinden indirilmesi ve REST sonucuyla eşleşmesi.
- **T05** Geçersiz iş/işlem, uzantı, büyük dosya, hash uyuşmazlığı, erken başlatma ve bozuk isteklerin güvenli yönetilmesi.
- **T06** İki istemcinin farklı işlerinin eşzamanlı yürütülmesi.
- **T07** Yükleme sırasında bağlantı kesilmesi, kısmi dosyanın silinmesi ve servisin çalışmaya devam etmesi.
- **T08** WebSocket canlı izleme, iş sayaçları ve salt okunur davranış; bonus.

## 12. Dokümantasyon ve teslim

- README; kurulum ve bağımlılıkları, başlatma sırasını, adres/portları, örnek komutları, işlemleri, REST uç noktalarını, TCP/RPC protokollerini, dosya sınırlarını, `DATA_DIR` ve log konumlarını açıklamalı.
- Tasarım açıklaması; modül görevlerini, iş durumlarını, JSON mesajlarını, eşzamanlılık/kilit yaklaşımını ve hata yönetimini anlatmalı.
- T01–T07 için test kanıtları sunulmalı; WebSocket uygulanırsa T08 kanıtı da eklenmeli.
- Teslimde tek bir `.zip` veya `.rar` arşivi bulunmalı. Arşiv adı öğrenci numarasını içermeli; README'de öğrenci numarası, ad ve soyad yazmalı.
