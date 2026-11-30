# Modüler İstemci–Sunucu Veri İşleme Sistemi

Bu proje istemciden bir iş alır, dosyayı TCP ile yükler, işi ayrı bir RPC Worker sürecinde çalıştırır ve sonucu REST ile sunup JSON raporunu TCP üzerinden indirmeye açar.

## Gereksinimler

- Python 3.12 veya uyumlu bir Python 3 sürümü
- `Flask` paketi (REST API için)
- `websockets` paketi (WebSocket Monitor için)

Var olan sanal ortamı kullanmak için proje kökünde:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Yeni bir ortam gerekiyorsa:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Servisleri başlatma

Komutları proje kök dizininde ve ayrı terminal pencerelerinde çalıştır. Önce RPC Worker:

```bash
python -m server.rpc_worker
```

Ardından REST API ve TCP File Transfer dinleyicileri. Bu iki dinleyici aynı API Server sürecinde başlar ve aynı Job Registry örneğini kullanır:

```bash
python -m server.api_server
```

Varsayılan olarak yalnızca yerel bilgisayarda dinler. API, TCP dosya aktarımı ve WebSocket dinleyicilerinin bağlanacağı adresi başlatırken değiştirmek için `--host` kullanabilirsin:

```bash
python -m server.api_server --host 0.0.0.0
```

`--host` portları değiştirmez. Portları değiştirmek için aşağıdaki `API_PORT`, `FILE_PORT` ve `WEBSOCKET_PORT` ayarları kullanılır.

Varsayılan adresler:

| Servis | Varsayılan adres |
|---|---|
| REST API | `127.0.0.1:5000` |
| TCP File Transfer | `127.0.0.1:5001` |
| RPC Worker | `127.0.0.1:5002` |
| WebSocket Monitor | `127.0.0.1:5003` |

Tarayıcı paneli: <http://127.0.0.1:5000/monitor>

Panel işleri ve durumlarını canlı gösterir; aktif, tamamlanmış ve başarısız iş sayılarını günceller. Tamamlanan işin sonucunu, başarısız işin hata bilgisini de gösterir. Panel salt okunurdur.

Sunucuları durdurmak için ilgili terminalde `Ctrl+C` kullan.

## İstemciyle TXT işi çalıştırma

Önce desteklenen işlemleri listele:

```bash
python -m client.client operations
```

TXT işini oluştur. `--file` ile verilen yerel dosyanın adı API’ye kaydedilir:

```bash
python -m client.client create --operation text_report --file ./input.txt
```

Yanıttaki `job_id` değerini aşağıdaki `JOB_ID` yerine kullan:

```bash
python -m client.client upload JOB_ID ./input.txt
python -m client.client run JOB_ID
python -m client.client status JOB_ID
python -m client.client result JOB_ID
python -m client.client download JOB_ID text_report.json --output ./download/text_report.json
```

`run` komutu boş HTTP POST isteği gönderir. İşleme arka planda başladığı için sonuç hemen hazır değilse `result` komutu HTTP 202 ve `PROCESSING` durumu verir; biraz sonra tekrar sorgula.

## CSV işi çalıştırma

```bash
python -m client.client create --operation csv_summary --file ./input.csv
python -m client.client upload JOB_ID ./input.csv
python -m client.client run JOB_ID
python -m client.client result JOB_ID
python -m client.client download JOB_ID csv_summary.json --output ./download/csv_summary.json
```

TXT işlemi `character_count`, `word_count` ve `line_count` üretir. CSV işlemi `data_row_count` ile sütun başına sayısal özet veya `non_empty_count` üretir.

## REST uç noktaları

| Metot ve yol | İşlev |
|---|---|
| `GET /api/operations` | İzin verilen işlemleri listeler |
| `POST /api/jobs` | `{"operation":"text_report","filename":"input.txt"}` ile iş oluşturur |
| `POST /api/jobs/{job_id}/run` | Gövdesiz POST ile READY işi bir kez başlatır; HTTP 202 döndürür |
| `GET /api/jobs/{job_id}` | İşin durumunu gösterir |
| `GET /api/jobs/{job_id}/result` | İşleme durumuna göre sonucu veya yapılandırılmış hatayı verir |

Hata yanıtları `{"error":{"code":"...","message":"..."}}` biçimindedir. Bilinmeyen iş 404, geçersiz durum 409, işleme hatası 422 döndürür.

## TCP ve RPC mesajları

Kontrol mesajları 4 bayt unsigned big-endian uzunluk başlığı ve ardından UTF-8 JSON gövdesi biçimindedir. Başlığın bildirdiği gövde boyutu en fazla 64 KiB olabilir. TCP yüklemesinde JSON başlığını, bildirilen sayıda ham dosya baytı izler. İndirmede JSON başlığını raporun ham baytları izler.

Yükleme başlığı `action="UPLOAD"`, `job_id`, `filename`, `size` ve `sha256` alanlarını taşır. İndirme isteği `action="DOWNLOAD"`, `job_id` ve `report_filename` alanlarını taşır. Worker RPC mesajları da aynı uzunluk önekli JSON çerçevesini kullanır.

## Yapılandırma ve çalışma verileri

Değerler `server/config.py` içindeki sabitlerden değiştirilir. API, TCP dosya aktarımı ve WebSocket dinleyicilerinin host adresi ayrıca API sunucusu başlatılırken `--host` ile geçersiz kılınabilir:

| Değişken | Varsayılan | Kullanım |
|---|---|---|
| `HOST` | `127.0.0.1` | Varsayılan yerel dinleme adresi; API süreci `--host` ile kendi dinleyicileri için bunu geçersiz kılabilir. |
| `API_PORT` | `5000` | REST portu |
| `FILE_PORT` | `5001` | TCP dosya aktarım portu |
| `WEBSOCKET_PORT` | `5003` | Salt okunur canlı izleme portu |
| `WEBSOCKET_ORIGINS` | localhost ve 127.0.0.1 API origin'leri | WebSocket handshake için izinli tarayıcı origin listesi |
| `RPC_HOST` | `HOST` | RPC Worker dinleme ve API bağlantı adresi |
| `RPC_PORT` | `5002` | RPC portu |
| `SERVER_HOST` | `127.0.0.1` | Python istemcisinin bağlanacağı sunucu adresi |
| `DATA_DIR` | proje içindeki `data/` | Girdi, rapor ve log çalışma klasörü |
| `SOCKET_TIMEOUT` | `10` saniye | TCP bağlantı zaman aşımı |

Girdi dosyaları en fazla 10 MiB olabilir. Dosya uzantısı işleme göre `.txt` veya `.csv` olmalıdır. Yüklemede SHA-256 özeti doğrulanır. İş kayıtları API sürecinin belleğinde tutulur; sunucu yeniden başladığında sıfırlanırlar. Girdi ve rapor dosyaları `DATA_DIR/jobs/{job_id}/` içinde tutulur. API logu `server.log`, Worker logu `worker.log` dosyasına yazılır.

## Testleri çalıştırma

Proje kök dizininde ve sanal ortam etkinken:

```bash
python -m unittest discover -s tests -v
```

Kabul testleri REST, TCP dosya aktarımı, RPC Worker, iki eşzamanlı iş ve yarıda kesilen yüklemeyi geçici veri klasörü ve yerel test portlarıyla kontrol eder. WebSocket testi canlı başlangıç görüntüsünü, iki izleyiciye olay gönderimini, salt okunur davranışı ve panel sayaçlarını kontrol eder. Testleri çalıştırırken uygulamanın normal sunucularını ayrıca başlatma.

Son doğrulama: 30 Kasım 2026 tarihinde bu komutla çalıştırılan 8 testin tamamı geçti.

## Proje sınırları

Job Registry RAM’dedir; kalıcı veritabanı yoktur. Varsayılan dinleme adresi yalnızca yerel bilgisayardır. WebSocket paneli salt okunurdur; iş oluşturma veya durum değiştirme işlemleri REST/TCP akışında kalır.
