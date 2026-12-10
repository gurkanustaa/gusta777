# GitHub Pages kurulumu

GitHub Pages, `main` dalının kök dizinini yayınlar. Kök ve `docs/` rotaları aynı üretilen tahminleri kullanır.

## 1. Pages'i aç

GitHub repository > **Settings** > **Pages** bölümüne git.

- Source: **Deploy from a branch**
- Branch: **main**
- Folder: **/ (root)**
- Save

Yayın adresi: `https://gurkanustaa.github.io/gusta777/`

## 2. Actions kaynaklarını yapılandır

`API_FOOTBALL_TOKEN` fikstür, sonuçlar ve baskı verileri için kullanılır. `SUPABASE_SECRET_KEY` baskı önbelleği ve PostgreSQL bülten aktarımı içindir. İsteğe bağlı kaynaklar `FOOTBALL_DATA_API_TOKEN` ve `SPORTMONKS_API_TOKEN` ile yapılandırılır. Anahtarlar GitHub Actions Secrets alanında saklanır.

## 3. İlk veri güncellemesini çalıştır

Repository > **Actions** > **Refresh iddaa bulletin** > **Run workflow** menüsünden `main` dalını seç. İş akışı iki saatte bir UTC 23. dakikada ve ayrıca 05:15 UTC'de çalışır. Her başarılı bülten üretimi `data/site.json` ve `docs/data/site.json` dosyalarını yeniler, V6 doğrulama raporunu kaydeder ve PostgreSQL eşitlemesini çalıştırır.

Yayın adresi [Futbol Predictor](https://gurkanustaa.github.io/gusta777/).
