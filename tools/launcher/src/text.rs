use crate::{PackUpdate, Phase, View};
use std::collections::HashMap;
use std::sync::RwLock;

#[derive(Default)]
struct Labels {
    locale: String,
    base: String,
    entries: HashMap<String, String>,
}

// The pack worker publishes a complete catalogue in a single operation.
static LABELS: RwLock<Option<Labels>> = RwLock::new(None);

pub fn set_labels(locale: &str, base: &str, entries: HashMap<String, String>) {
    *LABELS.write().unwrap() = Some(Labels {
        locale: locale.into(),
        base: base.into(),
        entries,
    });
}

pub(crate) fn pack_labels<const N: usize>(language: &str, keys: [&str; N]) -> [Option<String>; N] {
    let labels = LABELS.read().unwrap();
    let pack = labels.as_ref().filter(|l| l.locale == language);
    keys.map(|key| pack.and_then(|l| l.entries.get(key).cloned()))
}

pub fn localized(language: &str, fr: &str, en: &str) -> String {
    let labels = LABELS.read().unwrap();
    let mut lang = language;
    if let Some(labels) = labels.as_ref().filter(|l| l.locale == lang) {
        if let Some(translated) = labels.entries.get(en) {
            return translated.clone();
        }
        // A previously released pack need not contain the new picker keys.
        // Its own translations still win once those keys are present.
        if let Some(label) = picker_fallback(lang, en) {
            return label.into();
        }
        if !matches!(lang, "es" | "fr") && !labels.base.is_empty() {
            lang = &labels.base;
        }
    }
    if let Some(label) = picker_fallback(lang, en) {
        return label.into();
    }
    match lang {
        "fr" => fr,
        "es" => spanish(en),
        _ => en,
    }
    .to_owned()
}

fn picker_fallback(language: &str, en: &str) -> Option<&'static str> {
    let labels = match en {
        "Selected" => ["Выбран", "Вибрано"],
        "Original edition" => ["Язык оригинала", "Мова оригіналу"],
        "Spanish (existing installation)" => ["Испанский (прежняя установка)", "Іспанська (попередня інсталяція)"],
        "Download" => ["Скачать", "Завантажити"],
        "Installed" => ["Установлен", "Встановлено"],
        "Unavailable" => ["Недоступен", "Недоступно"],
        "Refresh" => ["Обновить список", "Оновити список"],
        "Remove" => ["Удалить", "Видалити"],
        "Cancel" => ["Отмена", "Скасувати"],
        "Install" => ["Установить", "Встановити"],
        "Checking languages…" => ["Проверяем языки…", "Перевіряємо мови…"],
        "Invalid pack" => ["Пакет повреждён", "Пакет пошкоджено"],
        "Failed" => ["Не получилось", "Не вдалося"],
        "Done" => ["Готово", "Готово"],
        "Imported. Select the language to activate it." => ["Добавлен. Выберите его в списке.", "Додано. Виберіть його у списку."],
        _ => return window_fallback(language, en),
    };
    match language {
        "ru" => Some(labels[0]),
        "uk" => Some(labels[1]),
        _ => None,
    }
}

/// Words that are newer than the released packs, for the locales that have one.
fn window_fallback(language: &str, en: &str) -> Option<&'static str> {
    let column = ["ru", "uk", "it", "de", "pl", "ja"].iter().position(|l| *l == language)?;
    let labels = match en {
        "An unsent message is kept only on this computer, without the address, until you send or clear it." => [
            "Неотправленное сообщение хранится только на этом компьютере, без адреса, пока вы его не отправите или не сотрёте.",
            "Ненадіслане повідомлення зберігається лише на цьому комп’ютері, без адреси, доки ви його не надішлете або не зітрете.",
            "Un messaggio non inviato resta solo su questo computer, senza l’indirizzo, finché non lo invii o lo cancelli.",
            "Eine nicht gesendete Nachricht bleibt nur auf diesem Computer, ohne die Adresse, bis du sie sendest oder löschst.",
            "Niewysłana wiadomość pozostaje tylko na tym komputerze, bez adresu, dopóki jej nie wyślesz lub nie usuniesz.",
            "未送信のメッセージは、送信または消去するまで、アドレスを含めずにこのコンピューターにのみ保存されます。",
        ],
        "Improvements" => [
            "Улучшения", "Покращення", "Miglioramenti",
            "Verbesserungen", "Ulepszenia", "改良",
        ],
        "Release notes" => [
            "Что нового", "Що нового", "Note di rilascio",
            "Versionshinweise", "Informacje o wersji", "リリースノート",
        ],
        "HD movies and pictures" => [
            "Ролики и картинки в HD", "Ролики й картинки в HD", "Filmati e immagini HD",
            "HD-Filme und -Bilder", "Filmy i obrazy HD", "HDのムービーと画像",
        ],
        "Movie size, %s suits this screen:" => [
            "Размер роликов, экрану подходит %s:", "Розмір роликів, екрану підходить %s:", "Dimensione filmati, qui va bene %s:",
            "Filmgröße, %s passt zum Bildschirm:", "Rozmiar filmów, do ekranu pasuje %s:", "ムービーのサイズ（この画面には%s）：",
        ],
        "None" => [
            "Без них", "Без них", "Nessuno",
            "Keine", "Bez", "なし",
        ],
        "%s free" => [
            "Свободно %s", "Вільно %s", "%s liberi",
            "%s frei", "Wolne: %s", "空き %s",
        ],
        "Install or change them in the game: Options > Graphics." => [
            "Установить или изменить их можно в игре: «Настройки > Графика».", "Встановити чи змінити їх можна в грі: «Налаштування > Графіка».", "Si installano o si cambiano nel gioco: Opzioni > Grafica.",
            "Im Spiel installieren oder ändern: Optionen > Grafik.", "Zainstalujesz je lub zmienisz w grze: Opcje > Grafika.", "ゲーム内の「設定」→「グラフィック」で導入や変更ができます。",
        ],
        "No patch is offered now." => [
            "Сейчас патч не предлагается.", "Зараз патч не пропонується.", "Ora non è proposta alcuna patch.",
            "Zurzeit wird kein Patch angeboten.", "Obecnie nie ma patcha do instalacji.", "現在、導入できるパッチはありません。",
        ],
        "If you play now, a new version waits for the next start." => [
            "Если начать сейчас, новая версия подождёт до следующего запуска.", "Якщо почати зараз, нова версія зачекає до наступного запуску.", "Se giochi ora, la nuova versione aspetta il prossimo avvio.",
            "Wenn du jetzt spielst, wartet eine neue Version bis zum nächsten Start.", "Jeśli zagrasz teraz, nowa wersja zaczeka do następnego uruchomienia.", "今すぐ始めると、新しいバージョンは次回の起動時に適用されます。",
        ],
        "Try again" => ["Повторить", "Повторити", "Riprova", "Erneut versuchen", "Spróbuj ponownie", "再試行"],
        "The game is open." => [
            "Игра уже открыта.", "Гра вже відкрита.", "Il gioco è aperto.",
            "Das Spiel läuft bereits.", "Gra jest już uruchomiona.", "ゲームは起動中です。",
        ],
        "Close it to update it or to start it again." => [
            "Закройте её, чтобы обновить или запустить заново.", "Закрийте її, щоб оновити або запустити знову.",
            "Chiudilo per aggiornarlo o riavviarlo.", "Schließe es, um es zu aktualisieren oder neu zu starten.",
            "Zamknij ją, aby zaktualizować lub uruchomić ponownie.", "更新または再起動するには、ゲームを終了してください。",
        ],
        "The launcher is already open." => [
            "Лаунчер уже открыт.", "Лаунчер уже відкрито.", "Il launcher è già aperto.",
            "Der Launcher ist bereits geöffnet.", "Launcher jest już otwarty.", "ランチャーは既に起動しています。",
        ],
        "You can play as soon as it is done." => [
            "Играть можно сразу, как закончится.", "Грати можна, щойно завершиться.", "Potrai giocare appena finisce.",
            "Du kannst spielen, sobald es fertig ist.", "Zagrasz, gdy tylko się zakończy.", "完了するとプレイできます。",
        ],
        "Updating %s. You can play, it will wait." => [
            "Обновляется %s. Можно играть, загрузка подождёт.", "Оновлюється %s. Можна грати, завантаження зачекає.", "Aggiornamento: %s. Puoi giocare, aspetterà.",
            "Aktualisierung: %s. Du kannst spielen, sie wartet.", "Aktualizacja: %s. Możesz grać, zaczeka.", "%sを更新中。プレイしても、更新はあとで続きます。",
        ],
        "You can play without them: nothing will ask again, they stay in Improvements." => [
            "Можно играть без них: больше не спросим, они останутся в «Улучшениях».", "Можна грати без них: більше не питатимемо, вони в «Покращеннях».", "Puoi giocare senza: nessuna nuova domanda, restano in Miglioramenti.",
            "Du kannst ohne sie spielen: keine weitere Frage, sie bleiben in Verbesserungen.", "Możesz grać bez nich: nie zapytamy ponownie, zostaną w zakładce Ulepszenia.", "改良なしでもプレイできます。今後は確認せず、改良のタブに残ります。",
        ],
        "It's best to install the patch before a new campaign." => [
            "Патч лучше установить до начала новой игры.", "Патч краще встановити до початку нової гри.", "È meglio installare la patch prima di una nuova partita.",
            "Installiere den Patch am besten vor einem neuen Spiel.", "Patch najlepiej zainstalować przed rozpoczęciem nowej gry.", "パッチは新しいゲームを始める前に導入するのがおすすめです。",
        ],
        "You can play without the improvements, they stay in Improvements." => [
            "Можно играть без улучшений, они останутся на своей вкладке.", "Можна грати без покращень, вони лишаться на своїй вкладці.", "Puoi giocare senza i miglioramenti, restano nella loro scheda.",
            "Du kannst ohne Verbesserungen spielen, sie bleiben im eigenen Reiter.", "Możesz grać bez ulepszeń, zostaną w swojej zakładce.", "改良なしでもプレイできます。改良のタブに残ります。",
        ],
        "Later: here or in Options > Graphics." => [
            "Позже: здесь или в «Настройки > Графика».", "Пізніше: тут або в «Налаштування > Графіка».", "Più tardi: qui o in Opzioni > Grafica.",
            "Später: hier oder unter Optionen > Grafik.", "Później: tutaj lub w Opcje > Grafika.", "あとで導入：ここ、または「設定」→「グラフィック」。",
        ],
        "Downloading HD files" => [
            "Загружаем HD", "Завантажуємо HD", "Scaricamento dei file HD",
            "HD-Dateien werden geladen", "Pobieranie plików HD", "HDファイルをダウンロード中",
        ],
        "Checking the HD files…" => [
            "Проверяем файлы HD…", "Перевіряємо файли HD…", "Controllo dei file HD…",
            "HD-Dateien werden geprüft…", "Sprawdzanie plików HD…", "HDファイルを確認中…",
        ],
        "Its turn comes next. It starts by itself." => [
            "Сейчас идёт другая установка. Эта начнётся сама.", "Зараз триває інше встановлення. Це почнеться саме.", "È in corso un’altra installazione. Poi parte da sola.",
            "Zuerst läuft etwas anderes. Danach startet es von selbst.", "Trwa inna instalacja. Potem ruszy samo.", "別の導入が進行中です。終わると自動で始まります。",
        ],
        "Paused for now. It goes on by itself." => [
            "Пока на паузе. Продолжится само.", "Поки на паузі. Продовжиться саме.", "In pausa per ora. Riprende da solo.",
            "Kurz angehalten. Es geht von selbst weiter.", "Chwilowo wstrzymane. Ruszy dalej samo.", "一時停止中です。自動で再開します。",
        ],
        "The list of HD files could not be loaded. Open this page again to retry." => [
            "Не удалось загрузить список файлов HD. Откройте эту вкладку ещё раз, чтобы повторить.", "Не вдалося завантажити список файлів HD. Відкрийте цю вкладку ще раз, щоб повторити.", "Impossibile caricare l’elenco dei file HD. Riapri questa scheda per riprovare.",
            "Die Liste der HD-Dateien konnte nicht geladen werden. Öffne diese Seite erneut, um es noch einmal zu versuchen.", "Nie udało się pobrać listy plików HD. Otwórz tę zakładkę ponownie, aby spróbować jeszcze raz.", "HDファイルの一覧を読み込めませんでした。このタブをもう一度開くと再試行します。",
        ],
        "This edition of the game is not one that the patch knows, so it is not offered." => [
            "Патч не знает это издание игры, поэтому не предлагается.", "Патч не знає цього видання гри, тому не пропонується.", "La patch non conosce questa edizione del gioco, perciò non è proposta.",
            "Der Patch kennt diese Ausgabe des Spiels nicht und wird daher nicht angeboten.", "Patch nie zna tego wydania gry, więc nie jest proponowany.", "このゲームの版にはパッチが対応していないため、導入できません。",
        ],
        "The patch in the game folder is not UAP 2.0.2, or its files were changed. Nothing is offered for it." => [
            "В папке игры другой патч, не UAP 2.0.2, или его файлы изменены. Для него ничего не предлагается.", "У теці гри інший патч, не UAP 2.0.2, або його файли змінено. Для нього нічого не пропонується.", "La patch nella cartella del gioco non è UAP 2.0.2 oppure i suoi file sono stati modificati. Non c’è nulla da proporre.",
            "Der Patch im Spielordner ist nicht UAP 2.0.2, oder seine Dateien wurden geändert. Dafür wird nichts angeboten.", "Patch w folderze gry to nie UAP 2.0.2 albo jego pliki zmieniono. Nic się do niego nie proponuje.", "ゲームフォルダーのパッチはUAP 2.0.2ではないか、ファイルが変更されています。導入できるものはありません。",
        ],
        "The patch needs macOS 13 or newer." => [
            "Для патча нужна macOS 13 или новее.", "Для патча потрібна macOS 13 або новіша.", "La patch richiede macOS 13 o successivo.",
            "Der Patch benötigt macOS 13 oder neuer.", "Patch wymaga systemu macOS 13 lub nowszego.", "パッチにはmacOS 13以降が必要です。",
        ],
        "If you continue without installing, you will not be asked again." => [
            "Если продолжить без установки, вопрос больше не появится.", "Якщо продовжити без встановлення, запитання більше не з’явиться.", "Se continui senza installare, la domanda non tornerà.",
            "Wenn du ohne Installation fortfährst, wirst du nicht noch einmal gefragt.", "Jeśli przejdziesz dalej bez instalacji, pytanie już się nie pojawi.", "導入せずに続けると、次回からは確認しません。",
        ],
        "The patch could not be installed." => [
            "Патч не удалось установить.", "Патч не вдалося встановити.", "La patch non è stata installata.",
            "Patch nicht installiert.", "Nie udało się zainstalować patcha.", "パッチを導入できませんでした。",
        ],
        "Patch only" => [
            "Только патч", "Лише патч", "Solo la patch",
            "Nur Patch", "Tylko patch", "パッチのみ",
        ],
        "Needs UAP 2.0.2" => [
            "Нужен UAP 2.0.2", "Потрібен UAP 2.0.2", "Richiede UAP 2.0.2",
            "Benötigt UAP 2.0.2", "Wymaga UAP 2.0.2", "UAP 2.0.2が必要",
        ],
        "Needs Hotfixes 1.2.0" => [
            "Нужны Hotfixes 1.2.0", "Потрібні Hotfixes 1.2.0", "Richiede Hotfixes 1.2.0",
            "Benötigt Hotfixes 1.2.0", "Wymaga Hotfixes 1.2.0", "Hotfixes 1.2.0が必要",
        ],
        "Not for this edition" => [
            "Не для этого издания", "Не для цього видання", "Non per questa edizione",
            "Nicht für diese Ausgabe", "Nie do tego wydania", "この版には非対応",
        ],
        "%s needs %s. Both are installed together: %s" => [
            "%s: нужно установить %s. Установятся вместе: %s", "%s: треба встановити %s. Встановляться разом: %s", "%s richiede %s. Si installano insieme: %s",
            "%s benötigt %s. Beides wird zusammen installiert: %s", "%s wymaga %s. Zainstalują się razem: %s", "%sには%sが必要です。まとめて導入します：%s",
        ],
        "Update to %s" => [
            "Обновить до %s", "Оновити до %s", "Aggiorna a %s",
            "Auf %s aktualisieren", "Zaktualizuj do %s", "%sに更新",
        ],
        "From a ZIP…" => [
            "Из ZIP…", "Із ZIP…", "Da uno ZIP…",
            "Aus einer ZIP…", "Z pliku ZIP…", "ZIPから…",
        ],
        "Put the file in the opened folder: it appears here." => [
            "Положите ZIP в открытую папку.", "Покладіть ZIP у відкриту папку.", "Metti il file nella cartella aperta: apparirà qui.",
            "Lege die Datei in den geöffneten Ordner.", "Umieść plik w otwartym folderze.", "開いたフォルダーにファイルを置いてください。",
        ],
        "Not a language pack" => [
            "Это не языковой пакет", "Це не мовний пакет", "Non è un pacchetto lingua",
            "Kein Sprachpaket", "To nie pakiet językowy", "言語パックではありません",
        ],
        "Needs Renaissance %s" => [
            "Нужен Renaissance %s", "Потрібен Renaissance %s", "Richiede Renaissance %s",
            "Benötigt Renaissance %s", "Wymaga Renaissance %s", "Renaissance %sが必要",
        ],
        "Too old for this version" => [
            "Устарел для этой версии", "Застарів для цієї версії", "Troppo vecchio",
            "Zu alt für diese Version", "Za stary dla tej wersji", "このバージョンには古すぎます",
        ],
        "Not the published pack" => [
            "Отличается от изданного", "Відрізняється від виданого", "Diverso dal pubblicato",
            "Weicht vom Original ab", "Inny niż opublikowany", "公開版と異なります",
        ],
        "Older than installed" => [
            "Старее установленного", "Старіший за встановлений", "Più vecchio di quello attuale",
            "Älter als installiert", "Starszy od zainstalowanego", "導入済みより古い版です",
        ],
        "The installed pack is invalid or incompatible." => [
            "Установленный пакет повреждён или не подходит.", "Встановлений пакет пошкоджено або він не підходить.", "Il pacchetto installato non è valido o non è compatibile.",
            "Das installierte Paket ist ungültig oder nicht kompatibel.", "Zainstalowany pakiet jest nieprawidłowy lub niezgodny.", "導入済みのパックが無効か、対応していません。",
        ],
        "%s could not be installed." => [
            "Не удалось установить: %s.", "Не вдалося встановити: %s.", "Impossibile installare: %s.",
            "%s konnte nicht installiert werden.", "Nie udało się zainstalować: %s.", "%sを導入できませんでした。",
        ],
        "The patch is installed. Choose the language again to retry." => [
            "Патч установлен. Чтобы повторить, выберите язык ещё раз.", "Патч встановлено. Щоб повторити, виберіть мову ще раз.", "La patch è installata. Scegli di nuovo la lingua per riprovare.",
            "Der Patch ist installiert. Wähle die Sprache noch einmal.", "Patch jest zainstalowany. Wybierz język jeszcze raz.", "パッチは導入済みです。もう一度言語を選ぶと再試行します。",
        ],
        "You can play: no partial patch is active." => [
            "Играть можно: недоустановленный патч не включён.", "Грати можна: недовстановлений патч не ввімкнено.", "Puoi giocare: nessuna patch parziale è attiva.",
            "Du kannst spielen: Kein halb installierter Patch ist aktiv.", "Możesz grać: żadna niepełna łatka nie jest aktywna.", "プレイできます。途中までのパッチは使われません。",
        ],
        "You can play with the data already installed." => [
            "Играть можно с тем, что уже установлено.", "Грати можна з тим, що вже встановлено.", "Puoi giocare con i dati già installati.",
            "Du kannst mit den bereits installierten Daten spielen.", "Możesz grać z już zainstalowanymi danymi.", "すでに導入済みのデータでプレイできます。",
        ],
        "Needs 2 GB" => [
            "Нужно 2 ГБ", "Потрібно 2 ГБ", "Servono 2 GB",
            "Benötigt 2 GB", "Wymaga 2 GB", "2 GBが必要",
        ],
        "and room for saves" => [
            "плюс сохранения", "плюс збереження", "più i salvataggi",
            "plus Spielstände", "i miejsca na zapisy", "セーブの控えは別",
        ],
        "Unofficial patch with the Race Mod, in %s. Changes quests, scripts, statistics, items and races; a campaign in progress may hit blocked quests or incompatibilities. Saves are copied and checked first, original files stay. HD maps must be prepared again." => [
            "Неофициальный патч с Race Mod, язык: %s. Меняет задания, скрипты, параметры, предметы, расы; начатая игра может застрять или стать несовместимой. Сперва копия и проверка сохранений, оригиналы целы. HD-карты готовить заново.", "Неофіційний патч із Race Mod, мова: %s. Змінює завдання, скрипти, параметри, предмети, раси; розпочата гра може застрягти чи стати несумісною. Спершу копія й перевірка збережень, оригінали цілі. HD-мапи готувати знову.", "Patch non ufficiale con Race Mod, lingua: %s. Cambia missioni, script, statistiche, oggetti e razze; una partita in corso può bloccarsi o essere incompatibile. Salvataggi prima copiati e verificati, originali conservati. Le mappe HD vanno rifatte.",
            "Inoffizieller Patch mit Race Mod, Sprache: %s. Ändert Quests, Skripte, Werte, Gegenstände und Völker; im laufenden Spiel können Quests hängen oder Fehler auftreten. Spielstände werden erst kopiert und geprüft, Originale bleiben. HD-Karten müssen neu erstellt werden.", "Nieoficjalny patch z Race Mod, język: %s. Zmienia zadania, skrypty, statystyki, przedmioty i rasy; w rozpoczętej grze możliwe są błędy i blokady zadań. Zapisy są najpierw kopiowane i sprawdzane, oryginały zostają. Mapy HD trzeba przygotować ponownie.", "Race Mod入りの非公式パッチ（%s）。クエスト、スクリプト、能力値、アイテム、種族を変更します。進行中のゲームではクエストが止まるなどの不具合が出ることがあります。セーブは先にコピーして検証し、元のファイルは残ります。HDマップは作り直しが必要です。",
        ],
        "Fix dialogues, items and areas, in %s. Your UAP stays. Saves are copied and checked first. HD maps must be prepared again. Some fixes may not reach a game in progress." => [
            "Исправляют диалоги, предметы и места, язык: %s. Ваш UAP остаётся. Сохранения сначала копируются и проверяются. HD-карты нужно готовить заново. В начатой игре сработает не всё.", "Виправляють діалоги, предмети й місця, мова: %s. Ваш UAP лишається. Збереження спершу копіюються й перевіряються. HD-мапи треба готувати знову. У розпочатій грі спрацює не все.", "Correggono dialoghi, oggetti e zone, lingua: %s. Il tuo UAP resta. I salvataggi sono prima copiati e verificati. Le mappe HD vanno rifatte. Alcune correzioni possono non agire su una partita in corso.",
            "Korrigieren Dialoge, Gegenstände und Gebiete, Sprache: %s. Dein UAP bleibt. Spielstände werden erst kopiert und geprüft. HD-Karten müssen neu erstellt werden. Manches wirkt im laufenden Spiel nicht.", "Poprawiają dialogi, przedmioty i obszary, język: %s. Twój UAP zostaje. Zapisy są najpierw kopiowane i sprawdzane. Mapy HD trzeba przygotować ponownie. W rozpoczętej grze część poprawek może nie działać.", "会話、アイテム、エリアを修正します（%s）。導入済みのUAPは残ります。セーブは先にコピーして検証します。HDマップは作り直しが必要です。進行中のゲームには効かない修正もあります。",
        ],
        "What happened is written in ArcanumModern/launcher.log, modern-ui/uap-probe.log and preparation.log in modern-ui/uap-en, uap-fr or uap-hotfix." => [
            "Подробности записаны в ArcanumModern/launcher.log, modern-ui/uap-probe.log и preparation.log в modern-ui/uap-en, uap-fr или uap-hotfix.", "Подробиці записано в ArcanumModern/launcher.log, modern-ui/uap-probe.log та preparation.log у modern-ui/uap-en, uap-fr або uap-hotfix.", "I dettagli sono in ArcanumModern/launcher.log, modern-ui/uap-probe.log e preparation.log in modern-ui/uap-en, uap-fr o uap-hotfix.",
            "Einzelheiten stehen in ArcanumModern/launcher.log, modern-ui/uap-probe.log und preparation.log in modern-ui/uap-en, uap-fr oder uap-hotfix.", "Szczegóły są w ArcanumModern/launcher.log, modern-ui/uap-probe.log i preparation.log w modern-ui/uap-en, uap-fr lub uap-hotfix.", "詳細はArcanumModern/launcher.log、modern-ui/uap-probe.log、modern-ui/uap-en、uap-fr、uap-hotfixのpreparation.logにあります。",
        ],
        _ => return None,
    };
    Some(labels[column])
}

#[cfg(any(not(windows), test))]
pub fn ui_language(locale: &str) -> String {
    match locale
        .to_ascii_lowercase()
        .split(['_', '-', '.', '@', ':'])
        .find(|s| !s.is_empty())
    {
        Some(lang @ ("es" | "fr" | "ru" | "uk" | "it" | "de" | "pl" | "ja")) => lang.into(),
        _ => "en".into(),
    }
}

/// Three digits at most: "3.1 MB", "488 MB".
fn amount(bytes: u64, comma: bool) -> String {
    let tenths = (bytes + 50_000) / 100_000;
    if tenths >= 1000 || tenths % 10 == 0 {
        return ((bytes + 500_000) / 1_000_000).to_string();
    }
    format!("{}{}{}", tenths / 10, if comma { ',' } else { '.' }, tenths % 10)
}

pub fn megabytes(language: &str, bytes: u64) -> String {
    let comma = localized(language, "%u,%u Go", "%u.%u GB").contains(',');
    localized(language, "%u Mo", "%u MB").replacen("%u", &amount(bytes, comma), 1)
}

/// Before its pack is there, a language can only speak for itself. `bytes`: with the patch,
/// `exact` if the size of the pack is known.
pub fn in_own_words(language: &str, hotfix: bool, bytes: u64, exact: bool) -> Option<String> {
    let text = match language {
        "fr" => "En français, textes et voix, avec le patch %p : %s Mo. Retour à l’anglais par la liste.",
        "es" => "El juego está disponible en español, con el parche %p: %s MB.",
        "ru" => "Игра есть на русском, вместе с патчем %p: %s МБ.",
        "uk" => "Гра є українською, разом із патчем %p: %s МБ.",
        "it" => "Il gioco è disponibile in italiano, insieme alla patch %p: %s MB.",
        "de" => "Das Spiel gibt es auf Deutsch, zusammen mit dem Patch %p: %s MB.",
        "pl" => "Gra jest dostępna po polsku, razem z patchem %p: %s MB.",
        "ja" => "日本語でも遊べます。パッチ%pと一緒に導入します：%s MB。",
        _ => return None,
    };
    let size = format!("{}{}", if exact { "" } else { "> " }, amount(bytes, language != "ja"));
    Some(text.replacen("%p", if hotfix { "UAP Hotfixes" } else { "UAP" }, 1).replacen("%s", &size, 1))
}

fn spanish(en: &str) -> &str {
    match en {
        "Languages" => "Idiomas",
        "Game language" => "Idioma del juego",
        "fallback" => "alternativo",
        "Saved language unavailable" => "El idioma guardado no está disponible",
        "Environment override" => "Configurado por el entorno",
        "ARCANUM_UI_LANGUAGE controls the language." => "ARCANUM_UI_LANGUAGE controla el idioma.",
        "Download & select" => "Descargar y elegir",
        "Download" => "Descargar",
        "Selected" => "Seleccionado",
        "Original edition" => "Edición original",
        "Spanish (existing installation)" => "Español (instalación existente)",
        "Already installed" => "Ya está instalado",
        "Manage languages…" => "Gestionar idiomas…",
        "Downloading language…" => "Descargando el idioma…",
        "Cancelling language change…" => "Cancelando el cambio de idioma…",
        "Language selected" => "Idioma seleccionado",
        "Language change cancelled" => "Cambio de idioma cancelado",
        "Language change failed" => "Error al cambiar el idioma",
        "Cancel" => "Cancelar",
        "Select" => "Elegir",
        "Automatic" => "Automático",
        "Disabled" => "Desactivado",
        "Available" => "Disponible",
        "Unavailable" => "No disponible",
        "Changes unavailable" => "Cambios no disponibles",
        "List changed. Please select again." => "La lista ha cambiado. Vuelve a elegir.",
        "Active" => "Activo",
        "Installed" => "Instalado",
        "Update" => "Actualizar",
        "Import" => "Importar",
        "Refresh" => "Actualizar lista",
        "Remove" => "Quitar",
        "Done" => "Listo",
        "Failed" => "Error",
        "ZIP import: place the file in modern-ui/language-packs/" => {
            "Para importar, coloca el ZIP en modern-ui/language-packs/"
        }
        "Follow the installed game language." => "Usar el idioma del juego instalado.",
        "Keep the packs on disk." => "Conservar los paquetes en el disco.",
        "Checking languages…" => "Comprobando idiomas…",
        "Local archive" => "Archivo local",
        "Invalid pack" => "Paquete no válido",
        "Click Remove again to confirm." => "Pulsa Quitar de nuevo para confirmar.",
        "No installed pack" => "No hay ningún paquete instalado",
        "Imported. Select the language to activate it." => {
            "Importado. Elige el idioma para activarlo."
        }
        "English" => "inglés",
        "French" => "francés",
        "Continue without installing" => "Continuar sin instalar",
        "Play without updating" => "Jugar sin actualizar",
        "Play" => "Jugar",
        "Install" => "Instalar",
        "Launch the game automatically" => "Iniciar el juego automáticamente",
        "RELEASE NOTES" => "NOTAS DE LA VERSIÓN",
        "The latest release notes will appear here." => {
            "Aquí aparecerán las notas de la última versión."
        }
        "Checking UAP and Hotfixes…" => "Comprobando el UAP y sus correcciones…",
        "Optional installation: choose an option." => "Instalación opcional. Elige una opción.",
        "Preparation incomplete. Please check the log." => {
            "Preparación incompleta. Consulta el registro."
        }
        "Checking game files" => "Comprobando los archivos del juego",
        "Downloading UAP" => "Descargando el UAP",
        "Verifying download" => "Verificando la descarga",
        "Extracting UAP" => "Extrayendo el UAP",
        "Installing UAP data" => "Instalando los datos del UAP",
        "Preparing French text" => "Preparando los textos en francés",
        "Backing up and verifying saved games" => "Copiando y verificando las partidas",
        "Preparation complete" => "Preparación completada",
        "Downloading UAP Hotfixes" => "Descargando las correcciones del UAP",
        "Checking for updates…" => "Buscando actualizaciones…",
        "Downloading %s · %d%%" => "Descargando %s · %d%%",
        "Verifying downloaded files…" => "Verificando los archivos descargados…",
        "Installing the update…" => "Instalando la actualización…",
        "Your game is up to date." => "El juego está actualizado.",
        "Update installed. Enjoy your journey!" => "Actualización instalada. ¡Buen viaje!",
        "Ready to play the installed version." => "Ya puedes jugar con la versión instalada.",
        "Update check unavailable. You can still play." => {
            "No se pudo buscar actualizaciones. Puedes jugar."
        }
        "Update unavailable. Your previous version is preserved." => {
            "Actualización no disponible. Se conserva la versión anterior."
        }
        "Close the game before updating." => "Cierra el juego antes de actualizar.",
        "Recovery incomplete. Please check launcher.log." => {
            "Recuperación incompleta. Consulta launcher.log."
        }
        "Installed version: %s" => "Versión instalada %s",
        "Installed version: " => "Versión instalada ",
        "Starting in %d s" => "Inicio en %d s",
        "News" => "Noticias",
        "Feedbacks" => "Opiniones",
        "Send" => "Enviar",
        "Email for replies (optional)" => {
            "Correo para respuestas (opcional)"
        }
        "Enter a valid email address or leave it blank." => {
            "Escribe un correo válido o deja el campo vacío."
        }
        "Clicking Send emails your message and launcher version to the Arcanum Renaissance developer through Amazon Web Services. If you enter an email address, the developer can reply to it. Your message and any address you provide are kept only in the developer’s mailbox." => {
            "Al pulsar Enviar, se envían tu mensaje y la versión del lanzador al desarrollador de Arcanum Renaissance a través de Amazon Web Services. Si indicas tu correo, el desarrollador podrá responderte. El mensaje y la dirección que facilites se conservan solo en su buzón."
        }
        "Keep personal information out of the message. No logs, saves or computer identifiers are attached. The connection requires your IP address, but the feedback service does not record it in application logs." => {
            "No incluyas datos personales en el mensaje. No se adjuntan registros, partidas ni identificadores del equipo. La conexión requiere tu dirección IP, pero el servicio no la guarda en sus registros de aplicación."
        }
        "An unsent message is kept only on this computer, without the address, until you send or clear it." => {
            "Un mensaje sin enviar se guarda solo en este equipo, sin la dirección, hasta que lo envíes o lo borres."
        }
        "Privacy" => "Privacidad",
        "You like it? Star it on GitHub!" => "¿Te gusta? ¡Dale una estrella en GitHub!",
        "Older releases on GitHub" => "Versiones anteriores en GitHub",
        "Older releases" => "Versiones anteriores",
        "Visit project" => "Ver el proyecto",
        "10–2000 characters. Message and version sent to the developer." => {
            "De 10 a 2000 caracteres. Se enviarán el mensaje y la versión al desarrollador."
        }
        "Service not configured: no sending or collection." => {
            "Servicio sin configurar. No se envían ni recogen datos."
        }
        "Service not configured: sending unavailable." => {
            "Servicio sin configurar. No se puede enviar."
        }
        "Sending…" => "Enviando…",
        "Thank you, your feedback was sent." => "Gracias, se ha enviado tu opinión.",
        "Could not send. Check connection and text (10–2000 characters)." => {
            "Error al enviar. Comprueba la conexión y el texto (10–2000 caracteres)."
        }
        "Improve graphics?" => "¿Mejorar los gráficos?",
        "Advanced" => "Avanzado",
        "In HD: %s." => "En HD: %s.",
        "movies" => "vídeos",
        "portraits" => "retratos",
        "story slides" => "ilustraciones",
        "The places you walk through keep their original graphics." => {
            "Los lugares que recorres conservan sus gráficos originales."
        }
        "Movies %s" => "Vídeos %s",
        "Without movies" => "Sin vídeos",
        "Download. %s suits this screen" => "Descarga. %s va bien aquí",
        "Total %s  ·  Free %s" => "Total: %s  ·  Libre: %s",
        "The movies need %s more space. The pictures will be installed now." => {
            "Faltan %s para los vídeos. Las imágenes se instalarán ahora."
        }
        "If you continue without installing, you will not be asked again. You can download later in Options > Graphics." => {
            "Si continúas sin instalar, no se te volverá a preguntar. Podrás descargarlo más tarde en Opciones > Gráficos."
        }
        "You can play. To continue the download, open Options > Graphics." => {
            "Puedes jugar. Para continuar la descarga, abre Opciones > Gráficos."
        }
        "You can play now: the download continues in the background." => {
            "Ya puedes jugar: la descarga continúa en segundo plano."
        }
        "Downloading" => "Descarga",
        "%s of %s" => "%s de %s",
        "%u.%u GB" => "%u,%u GB",
        "Not enough disk space." => "No hay espacio suficiente en el disco.",
        "No connection. The downloaded part is kept." => {
            "Sin conexión. Se conserva la parte descargada."
        }
        "High demand, try again later" => "Mucha demanda, inténtalo más tarde",
        "The downloaded file is damaged." => "El archivo descargado está dañado.",
        "HD files cannot be installed safely on this type of drive." => {
            "En este tipo de unidad no se pueden instalar los archivos HD de forma segura."
        }
        "Preparation could not be completed." => "No se pudo completar la preparación.",
        "Improvements" => "Mejoras",
        "Release notes" => "Notas de la versión",
        "HD movies and pictures" => "Vídeos e imágenes HD",
        "Movie size, %s suits this screen:" => "Tamaño de vídeo, aquí va bien %s:",
        "None" => "Sin vídeos",
        "%s free" => "%s libres",
        "Install or change them in the game: Options > Graphics." => {
            "Se instalan o se cambian en el juego: Opciones > Gráficos."
        }
        "No patch is offered now." => "Ahora no se ofrece ningún parche.",
        "If you play now, a new version waits for the next start." => {
            "Si juegas ahora, la nueva versión esperará al próximo inicio."
        }
        "Try again" => "Reintentar",
        "The game is open." => "El juego está abierto.",
        "Close it to update it or to start it again." => "Ciérralo para actualizarlo o volver a iniciarlo.",
        "The launcher is already open." => "El lanzador ya está abierto.",
        "You can play as soon as it is done." => "Podrás jugar en cuanto termine.",
        "Updating %s. You can play, it will wait." => "Actualizando %s. Puedes jugar, esperará.",
        "If you continue without installing, you will not be asked again." => {
            "Si continúas sin instalar, no se te volverá a preguntar."
        }
        "You can play without them: nothing will ask again, they stay in Improvements." => {
            "Puedes jugar sin ellas: no se volverá a preguntar, quedan en Mejoras."
        }
        "It's best to install the patch before a new campaign." => "Es mejor instalar el parche antes de una nueva partida.",
        "You can play without the improvements, they stay in Improvements." => {
            "Puedes jugar sin las mejoras, quedan en su pestaña."
        }
        "Later: here or in Options > Graphics." => "Más tarde: aquí o en Opciones > Gráficos.",
        "Downloading HD files" => "Descargando los archivos HD",
        "Checking the HD files…" => "Comprobando los archivos HD…",
        "Its turn comes next. It starts by itself." => "Hay otra instalación en curso. Después empezará sola.",
        "Paused for now. It goes on by itself." => "En pausa por ahora. Seguirá sola.",
        "The list of HD files could not be loaded. Open this page again to retry." => {
            "No se pudo cargar la lista de archivos HD. Vuelve a abrir esta página para reintentarlo."
        }
        "This edition of the game is not one that the patch knows, so it is not offered." => {
            "El parche no conoce esta edición del juego y por eso no se ofrece."
        }
        "The patch in the game folder is not UAP 2.0.2, or its files were changed. Nothing is offered for it." => {
            "El parche de la carpeta del juego no es el UAP 2.0.2 o sus archivos han cambiado. No se ofrece nada para él."
        }
        "The patch needs macOS 13 or newer." => "El parche necesita macOS 13 o posterior.",
        "The patch could not be installed." => "No se pudo instalar el parche.",
        "You can play: no partial patch is active." => {
            "Puedes jugar: no hay ningún parche a medias."
        }
        "You can play with the data already installed." => {
            "Puedes jugar con los archivos ya instalados."
        }
        "What happened is written in ArcanumModern/launcher.log, modern-ui/uap-probe.log and preparation.log in modern-ui/uap-en, uap-fr or uap-hotfix." => {
            "Consulta ArcanumModern/launcher.log, modern-ui/uap-probe.log y preparation.log en modern-ui/uap-en, uap-fr o uap-hotfix."
        }
        "Update to %s" => "Actualizar a %s",
        "From a ZIP…" => "Desde un ZIP…",
        "Put the file in the opened folder: it appears here." => "Pon el archivo en la carpeta abierta: aparecerá aquí.",
        "Not a language pack" => "No es un paquete de idioma",
        "Needs Renaissance %s" => "Requiere Renaissance %s",
        "Too old for this version" => "Demasiado antiguo",
        "Not the published pack" => "Distinto del publicado",
        "Older than installed" => "Más antiguo que el actual",
        "The installed pack is invalid or incompatible." => {
            "El paquete instalado no es válido o es incompatible."
        }
        "Patch only" => "Solo el parche",
        "Needs UAP 2.0.2" => "Requiere UAP 2.0.2",
        "Needs Hotfixes 1.2.0" => "Requiere Hotfixes 1.2.0",
        "Not for this edition" => "No es para esta edición",
        "%s needs %s. Both are installed together: %s" => "%s requiere %s. Se instalan juntos: %s",
        "%s could not be installed." => "No se pudo instalar: %s.",
        "The patch is installed. Choose the language again to retry." => {
            "El parche está instalado. Vuelve a elegir el idioma para reintentarlo."
        }
        "Needs 2 GB" => "Requiere 2 GB",
        "and room for saves" => "y para las copias",
        "Unofficial patch with the Race Mod, in %s. Changes quests, scripts, statistics, items and races; a campaign in progress may hit blocked quests or incompatibilities. Saves are copied and checked first, original files stay. HD maps must be prepared again." => {
            "Parche no oficial con Race Mod, en %s. Cambia misiones, scripts, características, objetos y razas; una partida en curso puede bloquearse o ser incompatible. Antes se copian y verifican las partidas, los originales se conservan. Habrá que regenerar los mapas HD."
        }
        "Fix dialogues, items and areas, in %s. Your UAP stays. Saves are copied and checked first. HD maps must be prepared again. Some fixes may not reach a game in progress." => {
            "Corrigen diálogos, objetos y zonas, en %s. Tu UAP se conserva. Antes se copian y verifican las partidas. Habrá que regenerar los mapas HD. Algunas correcciones no afectan a partidas en curso."
        }
        _ => en,
    }
}

pub fn status_text(v: &View, language: &str) -> String {
    let tr = |fr: &str, en: &str| localized(language, fr, en);
    if v.tells_of_the_game() {
        let (first, second) = crate::window::game_open(language);
        return format!("{first} {second}");
    }
    if let Some(update) = &v.pack_update {
        return match update {
            PackUpdate::Checking => tr("Vérification des langues…", "Checking languages…"),
            PackUpdate::Downloading(pack) => format!(
                "{pack} · {}",
                tr("Téléchargement de la langue…", "Downloading language…")
            ),
            PackUpdate::Installing(pack) => format!(
                "{} · {pack} · {}",
                tr("Langue du jeu", "Game language"),
                tr("Installation de la mise à jour…", "Installing the update…")
            ),
            PackUpdate::Failed(pack) => format!(
                "{} · {pack} · {}",
                tr("Langue du jeu", "Game language"),
                tr("Échec", "Failed")
            ),
            PackUpdate::NotInstalled(name) => {
                tr("Installation impossible : %s.", "%s could not be installed.").replacen("%s", name, 1)
            }
        };
    }
    match v.phase {
        Phase::Updated | Phase::Current if !v.ready => {
            tr("Vérification du jeu", "Checking game files")
        }
        Phase::Probing => tr(
            "Vérification de l'UAP et des Hotfixes…",
            "Checking UAP and Hotfixes…",
        ),
        Phase::FrenchPackChoice(true) => "Installation du pack français…".into(),
        Phase::FrenchPackChoice(false) => "Enregistrement du choix…".into(),
        Phase::FrenchPackFailed => "Le jeu reste en anglais.".into(),
        Phase::HdDownload | Phase::HdFailed(_) => crate::hd_offer::status(v, language),
        Phase::OfferFrenchPack | Phase::OfferHd | Phase::Awaiting(_) => tr(
            "Installation facultative : choisissez une option.",
            "Optional installation: choose an option.",
        ),
        Phase::PreparationFailed => tr(
            "Préparation incomplète. Consultez le journal.",
            "Preparation incomplete. Please check the log.",
        ),
        Phase::Checking => tr("Recherche de mises à jour…", "Checking for updates…"),
        Phase::Verifying => tr("Vérification des fichiers…", "Verifying downloaded files…"),
        Phase::Installing | Phase::RestartPending => {
            tr("Installation de la mise à jour…", "Installing the update…")
        }
        Phase::Current => tr("Votre jeu est à jour.", "Your game is up to date."),
        Phase::Updated => tr(
            "Mise à jour installée. Bon voyage !",
            "Update installed. Enjoy your journey!",
        ),
        Phase::Skipped => tr(
            "Prêt à jouer avec la version installée.",
            "Ready to play the installed version.",
        ),
        Phase::Offline => tr(
            "Vérification indisponible. Vous pouvez jouer.",
            "Update check unavailable. You can still play.",
        ),
        Phase::UpdateFailed => tr(
            "Mise à jour impossible. Version précédente conservée.",
            "Update unavailable. Your previous version is preserved.",
        ),
        Phase::GameRunning => tr(
            "Fermez le jeu avant de le mettre à jour.",
            "Close the game before updating.",
        ),
        Phase::RecoveryFailed => tr(
            "Restauration incomplète. Consultez launcher.log.",
            "Recovery incomplete. Please check launcher.log.",
        ),
        Phase::Downloading => tr("Téléchargement de %s · %d %%", "Downloading %s · %d%%")
            .replace("%s", &v.tag)
            .replace("%d", &v.percent.to_string())
            .replace("%%", "%"),
        Phase::Preparing(_) => {
            let label = match v.stage.as_str() {
                "download" => tr("Téléchargement de l'UAP", "Downloading UAP"),
                "verify" => tr("Vérification du téléchargement", "Verifying download"),
                "extract" => tr("Extraction de l'UAP", "Extracting UAP"),
                "files" => tr("Installation des données UAP", "Installing UAP data"),
                "translate" => tr("Adaptation française", "Preparing French text"),
                "backup" => tr(
                    "Sauvegarde et vérification de vos parties",
                    "Backing up and verifying saved games",
                ),
                "ready" => tr("Préparation terminée", "Preparation complete"),
                "hotfix" => tr(
                    "Téléchargement des Hotfixes UAP",
                    "Downloading UAP Hotfixes",
                ),
                _ => tr("Vérification du jeu", "Checking game files"),
            };
            format!("{label} · {} %", v.percent)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spanish_pack_menu_fallbacks() {
        let _labels = crate::TEST_LABELS.lock().unwrap();
        let lang = "es";
        set_labels(lang, "en", HashMap::from([("Play".into(), "Jugar".into())]));
        for (en, expected) in [
            ("Unavailable", "No disponible"),
            ("Changes unavailable", "Cambios no disponibles"),
            (
                "List changed. Please select again.",
                "La lista ha cambiado. Vuelve a elegir.",
            ),
        ] {
            assert_eq!(localized(lang, "", en), expected);
        }
        set_labels(
            lang,
            "en",
            HashMap::from([("Unavailable".into(), "Sin acceso".into())]),
        );
        assert_eq!(localized(lang, "", "Unavailable"), "Sin acceso");
        set_labels("", "", HashMap::new());
    }

    #[test]
    fn spanish_locales() {
        for (locale, want) in [
            ("es-ES", "es"),
            ("es-MX", "es"),
            ("es_AR.UTF-8", "es"),
            ("es-419", "es"),
            ("es-US", "es"),
            ("ES", "es"),
            ("es_CO:en", "es"),
            ("en_ES", "en"),
            ("et", "en"),
            ("fr_CA", "fr"),
            ("fr-BE", "fr"),
            ("fr_CH.UTF-8", "fr"),
            ("fr-FR", "fr"),
            ("fr-SN", "fr"),
            ("en-FR", "en"),
            ("ru_RU.UTF-8", "ru"),
            ("uk-UA", "uk"),
            ("it", "it"),
            ("de_AT.UTF-8", "de"),
            ("pl_PL", "pl"),
            ("ja-JP", "ja"),
            ("cs_CZ", "en"),
            ("C", "en"),
        ] {
            assert_eq!(ui_language(locale), want, "{locale}");
        }
        let root = tempfile::tempdir().unwrap();
        let dir = root.path().join("modern-ui");
        std::fs::create_dir(&dir).unwrap();
        std::fs::write(dir.join("launcher.json"), r#"{"language":"es"}"#).unwrap();
        assert_eq!(crate::load_preferences(root.path()).language, "es");
    }
}
