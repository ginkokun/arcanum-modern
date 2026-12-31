# Arcanum Renaissance — Polski poradnik

[English · Pełny poradnik](../README.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Italiano](README.it.md) · **Polski** · [Русский](README.ru.md) · [Українська](README.uk.md) · [日本語](README.ja.md)

W **Arcanum Renaissance** możesz sterować towarzyszami w walce turowej, porównywać wyposażenie i wyznaczać trasę na mapie. Przed rozpoczęciem kampanii możesz wypróbować sterowanie w samouczku na wyspie.

## Przygotowanie gry

Potrzebujesz **angielskiego wydania Arcanum 1.0.7.4** oraz **Arcanum Renaissance w wersji 2.7.3 lub nowszej**. Jeśli masz już inne spolszczenie, zainstaluj czystą angielską wersję gry w osobnym folderze. Zamknij grę, zrób kopię zapisów i sprawdź, czy możesz zapisywać pliki w folderze gry.

| System | Instalacja i uruchamianie |
| --- | --- |
| Windows x64 | Uruchom [instalator](https://github.com/adraenor/arcanum-modern/releases/latest/download/ArcanumModern-windows-x64-setup.exe) i wskaż folder z plikiem `Arcanum.exe`. Uruchom grę za pomocą skrótu **Arcanum Renaissance**. |
| Linux x64 | Rozpakuj [archiwum dla Linuksa](https://github.com/adraenor/arcanum-modern/releases/latest/download/ArcanumModern-linux-x64.zip) w folderze gry. Otwórz w nim terminal i wykonaj polecenie `./"Play Arcanum Renaissance.sh"`. |
| macOS | Pobierz archiwum ZIP dla komputerów z procesorem [Apple Silicon](https://github.com/adraenor/arcanum-modern/releases/latest/download/ArcanumModern-macos-arm64.zip) lub [Intel](https://github.com/adraenor/arcanum-modern/releases/latest/download/ArcanumModern-macos-x86_64.zip). Rozpakuj je w folderze gry i otwórz **Arcanum Modern.app**. Na komputerach z Apple Silicon gra wymaga co najmniej macOS 11. Na komputerach z procesorem Intel oraz do automatycznej instalacji UAP potrzebujesz macOS 13 lub nowszego. |

## Jak włączyć język polski

1. W programie startowym zainstaluj **Unofficial Arcanum Patch 2.0.2** z komponentami **Base** i **Race Mod** oraz **Hotfixes 1.2.0** autorstwa Dergasha. UAP może zmienić przebieg rozpoczętych zadań. Przed jego włączeniem Renaissance tworzy kopię zapasową zapisów gry.
2. Otwórz **Game language** i wybierz **Polski** z oznaczeniem **Download**. Jeśli na liście brakuje polskiego, odśwież ją za pomocą **Manage languages… → Refresh**.
3. Kliknij **Graj**. [Polski pakiet językowy](https://github.com/ginkokun/arcanum-renaissance-polish-pack) tłumaczy interfejs, dialogi i teksty kampanii. Głosy i filmy pozostają w języku angielskim. Pakiet nie zawiera polskich napisów do filmów.

Aby wrócić do języka angielskiego, otwórz **Język gry** i wybierz **English** z oznaczeniem **Oryginalne wydanie**. Polski pakiet pozostanie na dysku. Możesz go ponownie włączyć bez połączenia z internetem.

Pakiet przygotował ginkokun na podstawie polskiego wydania gry firmy Play-It oraz [Spolszczenia Arcanum 1.7](https://www.moddb.com/mods/spolszczenie-arcanum) autorstwa Eseltera.

## Polskie znaki w starszych zapisach

Jeżeli w wersji 2.7.3 imiona postaci lub notatki ze starszego spolszczenia wyświetlają się niepoprawnie, sprawdź, czy używało ono kodowania Windows-1250. Jeśli tak, zamknij grę i ustaw `LegacyGameEncoding=windows-1250` w pliku `modern-ui/settings.ini`. Uruchom grę ponownie. To ustawienie dotyczy całej instalacji i nie zmienia plików zapisów.

## Pierwsze kroki

| Czynność | Domyślne klawisze |
| --- | --- |
| Poruszanie postacią lub przesuwanie kamery | W A S D |
| Ekwipunek, dziennik, karta postaci | I, L, C |
| Otwarcie mapy i zmiana powiększenia | G, następnie kółko myszy |
| Zaklęcia, umiejętności, schematy | M, K, T |
| Przełączanie między walką w czasie rzeczywistym a walką turową | Spacja |
| Zakończenie tury | E |
| Menu pauzy | Esc |

W menu **Opcje → Grafika** możesz osobno ustawić **Rozmiar tekstu** i **Rozmiar tekstu na przyciskach** w zakresie od 75 do 150%. Mapy w wysokiej rozdzielczości zajmują około 8 GB. Możesz zacząć grę z oryginalnymi mapami, a dokładniejsze wygenerować później.

W opcjach gry możesz ustawić **Limit poziomu** na 50 lub 100 albo wybrać **Bez limitu**. Dostępne wartości ustawienia **Przyrost PD** to 25, 50, 75 i 100%. Domyślnie w nowej kampanii limit wynosi 50 poziomów, a postać otrzymuje 100% punktów doświadczenia.
