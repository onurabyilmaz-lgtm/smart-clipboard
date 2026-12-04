# Smart Clipboard Manager
Python dersi final projesi. Tkinter masaüstü uygulaması: panoyu dinler, kopyalanan her şeyi geçmişe kaydeder, regex ile türünü (URL, e-posta, hex renk, IBAN, kod, telefon, metin) algılar.

## Kurallar
- Kod orta seviye bir öğrencinin sunumda açıklayabileceği kadar sade olmalı. Gereksiz soyutlama, decorator, metaclass, karmaşık design pattern yok.
- Thread kullanma; pano kontrolü Tkinter'in after() metoduyla yapılacak.
- Her fonksiyonun üstünde ne yaptığını anlatan kısa bir İngilizce docstring olsun.
- Sadece şu kütüphaneler: tkinter, pyperclip, re, json, pandas, openpyxl, matplotlib, requests, beautifulsoup4 (bs4) (ve standart kütüphane).
- Dosya yapısı: main.py (başlatıcı), detector.py (regex), storage.py (JSON kaydet/yükle), scraper.py (URL'den sayfa başlığı), gui.py (arayüz).
- Yeni bir kütüphane eklenirse requirements.txt'yi güncelle.
- Bir değişiklik yaptıktan sonra bana ne yaptığını 2-3 cümleyle özetle.
