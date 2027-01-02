"""Exercise the real SDL launcher window without a desktop session.

The window is hidden and follows the steps after `--check`, see tools/launcher-ui/check.h."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('renderer', type=Path)
parser.add_argument('--font', type=Path, default=ROOT/'game/modern-ui/Book.ttf')
parser.add_argument('--background', type=Path, default=ROOT/'tools/launcher/assets/background.png')
args = parser.parse_args()
LANGUAGE = '1 0\nGame language: English\n\nCancel'
LANGUAGES = ('pick:local:off\tEnglish\tOriginal edition\npick:info:es\tEspañol\tUnavailable\n'
             'pick:download:ru\tРусский\tDownload\npick:local:uk\t* Українська\tSelected\n'
             'pick:info:fr\tFrançais\tUnavailable\nlanguage\tManage languages…\t')
LABELS = ['News', 'Feedbacks', 'Remove', 'Refresh',
          'Older releases on GitHub', 'Send', 'Privacy', 'You like it? Star it on GitHub!']
# An offer of the new launcher: both cards ask.
ASKED = ('page\timprovements', 'card\thd\task\tHD movies and pictures\t1.8 GB\tIn HD: movies.\t96 GB free\tInstall',
         'movies\t0\tMovie size, 1080 suits this screen:\t0', 'movie\tpick:local:movies-800\t800\t0.7 GB\t0',
         'movie\tpick:local:movies-1080\t1080\t1.6 GB\t1', 'movie\tpick:local:movies-1440\t1440\t2.7 GB\t0',
         'movie\tpick:local:movies-none\tNone\t–\t0',
         'card\tpatch\task\tUAP 2.0.2, Hotfixes 1.2.0\t485 MB\tUnofficial patch.\tNeeds 2 GB\tInstall')


class Window:
    """A folder with states, and runs of the window over them."""

    def __init__(self):
        self.folder = tempfile.TemporaryDirectory(prefix='renaissance-ui-test-')
        self.count = 0

    def write(self, name, text):
        file = Path(self.folder.name)/name
        file.write_text(text, encoding='utf-8', newline='\n')
        return file

    def state(self, notes='Notes\nEmail', tab=0, offer=0, language=0, suffix='', status='Ready', heading='News',
              play='Play', second='Launch automatically', picker=LANGUAGE, percent=100, playable='true', new=None, other=False):
        """What the launcher writes. `new` is the file that older launchers do not write."""
        self.count += 1
        text = (f'{percent} false {playable} true {offer} {tab} 1 0 {language}{suffix}\n{status}\nVersion 2.8.1\n'
                f'{heading}\n{play}\n{second}\n{notes}')
        file = self.write(f'state-{self.count}.txt', text)
        self.write(file.name + '.language', picker)
        if new is not None:
            checksum = 2166136261
            for byte in text.encode() + b'!' * other:
                checksum = (checksum ^ byte) * 16777619 % 2**32
            lines = (f'for\t{checksum:08x}', f'play\t{play}\t0', f'status\t0\t{status}\t',
                     f'language\tGame language\tEnglish\tpick:local:off\t{int(not offer)}', 'auto\tLaunch automatically',
                     'improvements\tImprovements', 'languages\tManage languages', 'release-notes\tRelease notes\t')
            self.write(file.name + '.window', '\n'.join(lines + tuple(new)) + '\n')
        return f'state={file}'

    def run(self, *steps, font=args.font, background=args.background):
        """The lines that the window answers, from a state at the first step."""
        first = steps[0].split('=', 1)[1]
        result = subprocess.run(
            [str(args.renderer.resolve()), first, str(background), str(Path(font).resolve()), '--check', *steps],
            env=dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_VIDEO_DRIVER='dummy', SDL_RENDER_DRIVER='software'),
            capture_output=True, encoding='utf-8')
        assert result.returncode == 0, (steps, result.returncode, result.stdout[-2000:], result.stderr[-2000:])
        return result.stdout.splitlines()

    def frames(self, *states):
        lines = self.run(*(step for state in states for step in (state, 'frame')))
        assert len(lines) == len(states) and all(line.startswith('frame ') for line in lines), lines
        return lines


def targets(lines):
    return {name: (float(w), float(h), on == 'on')
            for name, w, h, on in re.findall(r'^target (\S+) \S+ \S+ (\S+) (\S+) (on|off)$', '\n'.join(lines), re.M)}


def test_an_older_launcher_is_drawn(ui):
    notes = 'Portraits personnalisés, compétences et antécédents. A long release note wraps across the panel.\n' * 25
    states = [ui.state(notes, offer=offer, language=language, status=status, play=play, second=second, percent=64)
              for language, offer, status, play, second in (
                  (0, 0, '日本語の準備ができました。', '更新せずにプレイ', 'ゲームを自動起動'),
                  (1, 0, 'Téléchargement de v2.0.2 · 64 %', 'Jouer sans mise à jour', 'Lancer le jeu automatiquement'),
                  (0, 0, 'Downloading v2.0.2 · 64%', 'Play without updating', 'Launch the game automatically'),
                  (1, 20, 'Installation facultative : choisissez une option.', 'Continuer sans installer', 'Installer'),
                  (2, 21, 'Instalación opcional. Elige una opción.', 'Continuar sin instalar', 'Instalar'),
                  (0, 23, 'Optional installation: choose an option.', 'Continue without installing', 'Install'))]
    states += [ui.state('3 / 3    Español    ·    Activo: es (auto)\nInstalado 1.0.0 · Disponible 1.1.0\n'
                        'Para importar, coloca el ZIP en modern-ui/language-packs/', tab=2, language=language, heading=action)
               for language, action in enumerate(('Install', 'Installer', 'Actualizar'))]
    assert len(set(ui.frames(*states))) == len(states)
    # Its question has an Install key, and the words that the older window had.
    question = states[3]
    assert ui.run(question, 'click=auto', 'click=play') == ['auto', 'play']
    seen = targets(ui.run(question, 'targets'))
    assert seen['auto'] == (210, 42, True) and 'improvements' not in seen
    assert ui.run(states[2], 'click=auto', 'focus', question, 'focus') == ['auto', 'auto', 'play'], 'It is another key now'


def test_feedback(ui):
    message = 'feedback:' + 'Test: café\nLine two'.encode().hex()
    for language, label, status in (
        (0, 'Email for replies (optional)', '10–2000 characters. Message and version sent to the developer.'),
        (1, 'E-mail pour la réponse (facultatif)', '10–2000 caractères. Message et version envoyés au développeur.'),
        (2, 'Correo para respuestas (opcional)', 'De 10 a 2000 caracteres. Se enviarán el mensaje y la versión al desarrollador.'),
        (0, 'Пошта для відповіді (необов’язково)', 'Введіть дійсну адресу електронної пошти або залиште поле порожнім.'),
    ):
        form = ui.state(f'{status}\n{label}', tab=1, language=language)
        lines = ui.run(form, 'click=message', 'type=Test: café', 'key=return', 'type=Line two', 'key=tab', 'key=tab',
                       'key=return', 'click=email', 'type=me+test@example.orgé', 'key=backspace', 'key=return', 'key=tab',
                       'key=return', 'held=return', 'held=space')
        assert lines == [message, message + ':' + b'me+test@example.org'.hex()], lines
        drawn = ui.frames(form, ui.state(f'{status}\n', tab=1, language=language), ui.state(f'\n{label}', tab=1, language=language))
        assert len(set(drawn)) == 3, label
    # A long name of the field gets more room, and not from the letters.
    label = 'Adres e-mail do odpowiedzi (opcjonalnie)'
    lines = ui.run(ui.state(f'Status\n{label}', tab=1), 'targets', f'width={label}')
    room = targets(lines)['message'][0] - targets(lines)['email'][0] - 8
    assert float(lines[-1].split()[1]) * 13.95 / 15.2 <= room, room
    assert targets(lines)['email'][0] >= 448
    # A letter typed for a field that is gone presses nothing.
    assert ui.run(form, 'click=message', 'type=a', ui.state(), 'key=space', 'key=return', 'focus') == ['focus nothing']


def test_a_message_is_kept(ui):
    def draft(text):
        return 'draft:' + text.encode().hex()
    def form(kept):
        escaped = kept.replace('\\', '\\\\').replace('\n', '\\n').replace('\t', '\\t')
        return ui.state('Status\nEmail', tab=1, new=(f'draft\t{escaped}',))
    # It is told a moment after the last letter, once, and never the address.
    assert ui.run(form(''), 'click=message', 'type=Темно', 'type= здесь', 'wait=1', 'wait=600', 'focus', 'click=email',
                  'type=me@example.org', 'wait=1', 'wait=600', 'focus', 'message') == [draft('Темно здесь'), 'message', 'email', 'message Темно здесь']
    # The window begins with it, and tells nothing that the launcher knows.
    kept = 'A \\ b\tc\nd'
    assert ui.run(form(kept), 'wait=600', 'message', 'click=message', 'key=backspace', 'click=play') == [
        *('message ' + kept).split('\n'), draft(kept[:-1]), 'play']
    # Before it is sent and before the window closes at the latest, also when nothing is left.
    sent = 'feedback:' + 'Ten letters'.encode().hex()
    assert ui.run(form('Ten letter'), 'click=message', 'type=s', 'click=send') == [draft('Ten letters'), sent]
    assert ui.run(form('T'), 'click=message', 'key=backspace', 'key=escape') == ['draft:', 'quit']
    # What is pasted on Windows is the same text after the next start.
    assert ui.run(form(''), 'click=message', 'type=a\r\nb', 'wait=1', 'wait=600') == [draft('a\nb')]
    # What becomes of the message is seen, also when it is sent from below the privacy text.
    seen, *_, still_seen = ui.run(form('Ten letters'), 'click=send', 'frame', 'click=privacy', 'click=send', 'frame')[1:]
    assert seen == still_seen
    # A new state does not bring the old text back, and an older launcher is told nothing.
    assert ui.run(form('T'), 'click=message', 'type=o', 'wait=1', 'wait=600', form('T'), 'message') == [draft('To'), 'message To']
    assert ui.run(ui.state(tab=1), 'click=message', 'type=a', 'wait=1', 'wait=600', 'key=escape') == ['quit']


def test_the_controller(ui):
    plain = ui.state(new=())
    # The first press shows the ring. Only Play can be pressed without it, since that is where it is.
    assert ui.run(plain, 'ring', 'pad=down', 'ring', 'pad=down', 'ring') == ['ring hidden', 'ring play', 'ring feedbacks']
    assert ui.run(plain, 'pad=a') == ['play']
    assert ui.run(plain, 'click=auto', 'pad=a', 'ring', 'pad=a') == ['auto-start', 'ring auto', 'auto-start']
    # Everything that can be pressed is reached, on every page.
    asked = ui.state(new=ASKED + named('hd', 'uap'), offer=21)
    failed = ui.state(new=('again\tTry again\tagain:start',))
    for state in (plain, asked, failed, ui.state(new=(), tab=1), ui.state(new=(), playable='false'),
                  ui.state('Status\nEmail', tab=1, new=('again\tTry again\tagain:patch',))):
        reached = [line for line in ui.run(state, 'pad=down', 'reach') if line.startswith('reached')]
        assert len(reached) == 1 and 'not' not in reached[0], reached
    # The buttons with a letter.
    assert ui.run(plain, 'pad=y', 'pad=rb', 'pad=x', 'pad=b') == ['game-language', 'improvements']
    assert ui.run(failed, 'wait=600', 'pad=x', 'pad=b') == ['again:start']
    # The second of two presses does not begin what has taken the place of the first.
    loading = ui.state(new=('again\tTry again\tagain:patch',), picker='0 1\nGame language: English\nDownload\nCancel')
    patch = ui.state(new=('again\tTry again\tagain:patch',))
    assert ui.run(loading, 'wait=600', 'pad=x', patch, 'pad=x', 'wait=600', 'pad=x') == ['cancel-picker', 'again:patch']
    # After one card is answered, the ring does not go to Play while that would refuse the other.
    working = (ASKED[0], 'card\thd\twork\tHD\t\ttext\t\t')
    other = ui.state(new=(*working, ASKED[-1]) + named('uap'))
    done = ui.state(new=(*working, 'card\tpatch\tdone\tUAP\t\ttext\t\t') + named())
    again = ui.state(new=(*ASKED, *named('hd'), 'again\tTry again\tagain:patch'))
    for first, pressed in ((asked, 'install-hd'), (again, 'again')):
        lines = ui.run(first, f'click={pressed}', 'pad=down', other, 'wait=1', 'wait=1500', 'ring', done, 'wait=1', 'wait=1500', 'ring')
        assert lines[-2:] == ['ring improvements', 'ring play'], lines
    # A page is turned, and the ring does not wander to Play by itself.
    lines = ui.run(asked, 'wait=1', 'click=install-hd', 'pad=down', 'pad=lb', ui.state(new=named('hd', 'uap')), 'wait=1', 'wait=1500', 'ring')
    assert lines[-1] == 'ring news', lines
    # A grey Play is left for what can be done, and a held button is one press.
    assert ui.run(ui.state(new=('again\tTry again\tplay',), playable='false'), 'pad=down', 'ring') == ['ring again']
    assert ui.run(plain, 'hold=a', 'wait=700', 'focus') == ['play', 'play']
    # A held direction goes on, and a stick works as the cross does.
    assert ui.run(plain, 'pad=down', 'hold=down', 'wait=500', 'focus', 'let-go=down', 'wait=500', 'focus') == ['auto'] * 2
    assert ui.run(plain, 'pad=up', 'stick=30000', 'focus', 'stick=0', 'focus') == ['play', 'feedbacks']
    # Without it the letters are gone, and the mouse and the keys work on.
    before, shown, after = ui.run(plain, 'frame', 'pad=down', 'frame', 'unplug', 'frame')
    assert before == after != shown
    assert ui.run(plain, 'pad=down', 'unplug', 'ring', 'click=play', 'key=tab', 'focus') == ['ring hidden', 'play', 'language']


def test_letters(ui):
    """Nothing that the font has is drawn as a question mark."""
    words = [('Čeština', '?e?tina'), ('Łódź', '?ód?'), ('Русский', '?' * 7), ('Українська', '?' * 10)]
    letters = 'ČčĎďĚěŇňŘřŠšŤťŮůŽžĄąĆćĘęŁłŃńŚśŹźŻżſЯяЁёҐґЄєІіЇї日本'
    shown = ui.frames(*(ui.state(status=text) for text in ['?', 'א', *letters]))
    assert shown[0] == shown[1] and shown[0] not in shown[2:]
    for word, missing in words:
        for place in ({'status': word}, {'picker': f'1 0\nGame language: {word}\n\nCancel'}, {'notes': word}):
            blank = {name: value.replace(word, missing) for name, value in place.items()}
            first, second = ui.frames(ui.state(**place), ui.state(**blank))
            assert first != second, (word, place)
    widths = ui.run(ui.state(), *(f'width={text}' for pair in [('א', '🐈'), *words] for text in pair))
    assert widths.pop(0) == widths.pop(0) == ui.run(ui.state(), 'width=?')[0]
    assert all(a != b for a, b in zip(widths[::2], widths[1::2])), widths


def test_links_and_the_order_of_tab(ui):
    signs = ['website', 'discord', 'github', 'auto']
    orders = {0: ['play', 'language', 'news', 'feedbacks', 'releases'],
              1: ['play', 'language', 'news', 'feedbacks', 'message', 'email', 'send', 'privacy', 'star'],
              2: ['play', 'language', 'news', 'feedbacks', 'previous', 'next', 'apply', 'remove', 'refresh']}
    for tab, order in orders.items():
        order = order + signs[3:] + signs[:3]
        state = ui.state(tab=tab)
        walk = [step for _ in order for step in ('key=tab', 'focus')]
        assert ui.run(state, *walk) == order[1:] + order[:1], tab
        assert ui.run(state, *(step.replace('tab', 'back-tab') for step in walk)) == order[::-1], tab
        # Both keys press, and a held one does not press again.
        keys = ['key=tab', 'key=return', 'held=return', 'key=space', 'held=space'] * 3
        assert ui.run(state, 'click=auto', *keys) == ['auto'] + [name for name in signs[:3] for _ in range(2)], tab
        assert ui.run(state, *(f'click={name}' for name in signs[:3])) == signs[:3], tab
    assert ui.run(ui.state(), 'click=releases', 'click=feedbacks', 'click=news') == ['releases', 'feedback', 'news']


def test_links_of_the_news(ui):
    url = 'https://example.org/a?b=1&c=2'
    far = 'https://example.org/' + 'long/' * 30
    texts = ['é ', f'WorldED ({url})', ' is new.\n' + 'More.\n' * 5, f'here ({far})', ' http://example.org\n', 'One more line.\n' * 60]
    places = [len(''.join(texts[:i]).encode()) for i in range(5)]
    links = tuple(f'link\t{places[i]}\t{places[i + 1]}\t{to}' for i, to in ((1, url), (3, far)))
    answers = [f'link:{to.encode().hex()}' for to in (url, far)]
    text = ''.join(texts)

    def state(*more, **other):
        return ui.state(text, new=links + more, **other)

    def press(name, *between, end=None):
        return [f'press={name}', *between, f'click={end or name}']
    # Each letter of a link opens it, also on its next lines.
    for i in (1, 2):
        both = [f'link-{i}', f'link-end-{i}']
        assert ui.run(state(), *press(both[0]), *press(both[1])) == [answers[i - 1]] * 2
        steps = [step for name in both for step in (f'point={name}', 'mouse')]
        assert ui.run(state(), 'mouse', *steps, 'point=play', 'mouse') == ['arrow', 'hand', 'hand', 'arrow']
    # The whole link is lit, and nothing else.
    plain, first, end, other = ui.run(state(), 'frame', 'point=link-2', 'frame', 'point=link-end-2', 'frame', 'point=link-1', 'frame')
    assert first == end and len({plain, first, other}) == 3
    # A press that began elsewhere, scrolling and pulling open nothing, and press nothing else.
    for steps in (['click=link-1'], press('play', end='link-1'), press('link-1', end='link-2'), press('link-1', end='releases'),
                  press('link-2', 'wheel=-1', end='link-2'), press('link-2', 'wheel=-1', 'wheel=1'), press('link-2', end='link-end-2'),
                  press('link-1', 'point=link-2', 'point=link-1'), press('link-1', 'point=sky', 'point=link-1')):
        assert ui.run(state(), *steps) == [], steps
    # The same place may show something else by now.
    moved = ui.state(text, new=(links[1].replace(str(places[3]), '0', 1),))
    assert ui.run(state(), 'press=link-1', moved, 'click=link-1') == []
    # The list of languages covers the news, and the other pages have none.
    news = 'news\t\t' + text.replace('\n', '\\n')
    for other in (ui.state(LANGUAGES, tab=3, new=(news,) + links), ui.state(tab=1, new=(news,) + links),
                  state('page\timprovements', ASKED[1])):
        assert ui.run(state(), 'point=link-1', 'mouse', other, 'mouse') == ['hand', 'arrow']
    # An address in the news of an older launcher stays text. So does a range that is not there.
    for new in (None, ('link\t2',), ('link\t900000\t900001\thttps://example.org',), ('link\tx\ty\tz',)):
        old = ui.state(text, new=new, heading='')
        assert ui.run(state(), 'point=link-1', 'mouse', old, 'mouse', 'press=news') == ['hand', 'arrow'], new
    # A message above the news moves them.
    long = '1 0\nGame language\n' + 'The address could not be reached. ' * 8 + '\nCancel'
    assert ui.run(state(picker=long), *press('link-1'), *press('link-end-1')) == answers[:1] * 2


def test_try_again(ui):
    def failed(command='again:start', label='Try again', **more):
        return ui.state(new=(f'again\t{label}\t{command}',), **more)
    seen = targets(ui.run(failed(), 'targets'))
    assert seen['again'] == (160, 30, True)
    assert 'again' not in targets(ui.run(ui.state(new=()), 'targets'))
    for command in ('again:start', 'again:patch', 'again:hd'):
        assert ui.run(failed(command), 'click=again', 'key=return', 'held=return', 'key=space') == [command] * 3
    # While the game is open, Play is grey, and this key gives the same answer as Play.
    assert ui.run(failed('play', playable='false'), 'click=play', 'click=again') == ['play']
    asked = ui.state(new=ASKED + named('hd', 'uap') + ('again\tTry again\tplay',), offer=21)
    assert ui.run(asked, 'wait=1100', 'click=again')[-1] == 'play:hd,uap'
    assert ui.run(failed(), 'key=tab', 'key=tab', 'focus', 'key=tab', 'focus') == ['again', 'news']
    # A second press after it is gone must not start the game.
    assert ui.run(failed(), 'click=again', ui.state(new=()), 'focus') == ['again:start', 'focus nothing']


def test_long_errors(ui):
    error = 'Language change failed: https://example.org/' + 'language-pack/' * 12

    def status(text, tab=0, notes='Notes', styles=''):
        return ui.state(notes, tab=tab, suffix=styles, picker=f'1 0\nGame language: English\n{text}\nCancel')

    def same(*states):
        return len(set(ui.frames(*states))) == 1

    # The end of a long error is on screen on the News and Manage languages tabs.
    for tab in (0, 2):
        assert not same(status(error + 'first', tab), status(error + 'other', tab)), tab
        assert not same(status(error, tab, 'Notes'), status(error, tab, 'Other')), tab
    # Notes keep their styles below the error, and a short status leaves them alone.
    for text in (error, 'Language selected'):
        assert not same(status(text, styles='|md1:0,5,1;'), status(text))
    # Beside "Try again" there is less room. Whatever does not fit there is above the news too.
    for words in range(4, 9):
        text = 'Language change failed: ' + 'the server is away, ' * 2 + 'again and ' * words
        for more in ((), ('again\tTry again\tagain:start',)):
            def ends(end):
                return ui.state('Notes', picker=f'1 0\nGame language: English\n{text}{end}\nCancel', new=more)
            assert not same(ends('first'), ends('other')), (words, more)
    # Beyond the visible rows the text scrolls; an overlong status is cut, not dropped.
    assert not same(status('Ошибка ' * 2000), status(''))
    assert same(status(error, 1), status(error + 'other', 1))
    # The place in the notes stays, unless something new is above them.
    notes = 'Line\n' * 40
    lines = ui.run(status('Downloading', notes=notes), 'wheel=-1', 'text', status('Language selected', notes=notes), 'text',
                   status(error, notes=notes), 'text', 'wheel=-1', 'text', f'state={ui.folder.name}/missing', 'text',
                   status(error.upper(), notes=notes), 'text', 'wheel=-1', status('', notes=notes), 'text')
    assert [int(line.split()[2]) for line in lines] == [3, 3, 0, 3, 3, 0, 0], lines


def test_a_message_about_the_language_hides_nothing(ui):
    """It stands beside both sentences of the state."""
    def scene(first='Update check unavailable.', second='You can still play.', message='es: Saved language unavailable'):
        return ui.state(picker=f'1 0\nGame language: English\n{message}\nCancel', new=[f'status\t1\t{first}\t{second}'])

    drawn = ui.frames(scene(), scene(first='Update check unavailable!'), scene(second='You can still plan.'),
                      scene(message='fr: Saved language unavailable'), scene(message=''), scene(second=''))
    assert len(set(drawn)) == len(drawn)


def test_the_advice_takes_only_free_room(ui):
    advice = 'Install the patch before a new campaign.'

    def same(line, shown, warning=0, message=''):
        picker = f'1 0\nGame language: English\n{message}\nCancel'
        (a, b), (c, d) = line, shown
        frames = ui.frames(ui.state(picker=picker, new=(f'status\t{warning}\t{a}\t{b}', f'advice\t{advice}')),
                           ui.state(picker=picker, new=(f'status\t{warning}\t{c}\t{d}',)))
        return frames[0] == frames[1]
    ready, own = 'The game is ready.', 'Das Spiel gibt es auf Deutsch.'
    long = 'A line about the language which is so long that nothing else has any room beside it here.'
    assert same((ready, ''), (ready, advice))
    assert same((ready, own), (f'{ready} {advice}', own)) and same((ready, long), (f'{ready} {advice}', long))
    # A warning keeps its colour for itself.
    assert same(('No connection.', 'You can play.'), ('No connection. You can play.', advice), warning=1)
    # Without room on either line it gives way.
    assert same((long, own), (long, own)) and same((long, own), (long, own), warning=1)
    assert same((ready, long), (ready, long), warning=1)
    assert same((long, ''), (long, ''), message='es: Saved language unavailable')
    assert same((ready, ''), (f'{ready} {advice}', ''), message='es: Saved language unavailable')


def test_the_list_of_languages(ui):
    shut = ui.state()
    waiting = ui.state(picker='0 1\nGame language: English\n\nCancel')
    for languages, second in ((LANGUAGES, 'pick:download:ru'),
                              (LANGUAGES.replace('ru\tРусский', 'es\tEspañol'), 'pick:download:es')):
        opened = ui.state(languages, tab=3, heading='')
        lines = ui.run(shut, 'click=language', 'held=return', opened, 'held=return', 'held=space', 'key=down', 'key=down',
                       'key=down', 'key=return', 'click=row-3', 'key=down', 'key=return', 'click=outside', 'key=escape',
                       'held=escape', 'click=row-6', waiting, 'click=language', 'held=return')
        assert lines == ['game-language', 'pick:local:uk', second, 'pick:info:fr', 'close-picker', 'close-picker',
                         'language', 'cancel-picker'], lines
    # A list that is still empty says so and can be closed.
    empty = ui.state('', tab=3, heading='Checking languages…')
    assert ui.run(empty, 'key=return', 'key=escape') == ['close-picker']
    # What such a short list does not cover stays in view.
    assert len({line.split()[3] for line in ui.run(shut, 'frame=releases', empty, 'frame=releases')}) == 1
    long = '\n'.join(f'pick:local:{i}\tLanguage {i}\tInstalled' for i in range(30))
    assert ui.run(ui.state(long, tab=3), 'key=page-down', 'key=page-down', 'key=page-down', 'key=return', 'wheel=1',
                  'key=up', 'key=return') == ['pick:local:29', 'pick:local:25']

    def row(name, state):
        line = ui.run(ui.state(f'pick:download:ru\t{name}\t{state}', tab=3), 'frame=row-state')[0]
        return re.fullmatch(r'frame (\w+) inside (\w+) outside \w+', line).groups()

    short, long, other = row('Русский', 'Download'), row('Щ' * 49, 'Download'), row('Щ' * 49, 'Unavailable')
    assert short[0] != long[0], 'A long name is still drawn, in its own space'
    assert short[1] == long[1], 'A long name must not change any pixel of the state'
    assert long[1] != other[1], 'Different states stay visible beside a long name'


def test_the_list_changes_packs(ui):
    """What the page "Manage languages" did is in the list itself."""
    rows = ('pick:local:off\tEnglish\tOriginal edition\npick:local:de\tDeutsch\tInstalled\n'
            'pick:local:uk\tУкраїнська\tInstalled\npick:install:ru\tРусский\tDownload')
    packs = ('pack\tpick:local:de\tde\t1.0.1\tUpdate to 1.0.2\tRemove: Deutsch',
             'pack\tpick:local:uk\tuk\t1.0.11\t\tRemove: Українська')
    files = ('zip\tpack:import:6d79\tmy-pack.zip\tInstall\t1', 'zip\tpack:import:6e\tnotes.zip\tNot a language pack\t0')

    def scene(note='', busy=0, lines=packs, text=rows):
        return ui.state(text, tab=3, heading='', new=(f'list\tRefresh\tFrom a ZIP…\tCancel\t{note}\t0\t{busy}', *lines))

    opened = scene()
    assert ui.run(opened, 'click=row-1', 'click=update-2', 'click=row-3', 'click=row-4', 'click=list-refresh', 'click=list-zip') == [
        'pick:local:off', 'pack:update:de', 'pick:local:uk', 'pick:install:ru', 'pack:refresh', 'zip-folder']
    # A bin asks, and only the second press removes. Everything else is a no.
    assert ui.run(opened, 'click=bin-2', 'click=remove-2') == ['pack:remove:de']
    assert ui.run(opened, 'click=bin-2', 'click=keep-2', 'click=bin-3', 'click=bin-2', 'key=return', 'click=row-3') == ['pick:local:uk']
    assert ui.run(opened, 'click=bin-2', 'key=escape', 'key=escape') == ['close-picker']
    # The same from the keyboard, where the frame stands on Cancel.
    steps = ['key=down', 'key=right', 'key=right', 'key=return']
    assert ui.run(opened, *steps, 'key=return', 'key=escape') == ['close-picker']
    assert ui.run(opened, *steps, 'key=left', 'key=return') == ['pack:remove:de']
    assert ui.run(opened, 'key=down', 'key=right', 'key=return') == ['pack:update:de']
    assert ui.run(opened, *['key=down'] * 4, 'key=return', 'key=right', 'key=return') == ['pack:refresh', 'zip-folder']
    # A file that cannot be installed says why, and does nothing.
    assert ui.run(scene(lines=packs + files), 'click=row-5', 'click=row-6') == ['pack:import:6d79']
    # Only one job at a time.
    busy = scene(busy=1)
    assert ui.run(busy, 'click=row-1', 'click=update-2', 'click=bin-2', 'click=list-refresh', 'click=list-zip', 'key=escape') == ['close-picker']
    frames = ui.frames(opened, busy, scene('Done'), scene(lines=packs[:1]), scene(lines=packs + files))
    assert len(set(frames)) == len(frames), frames
    # An older launcher has no such line, and its list leads to its page.
    assert ui.run(ui.state(LANGUAGES, tab=3, heading='', new=()), 'click=row-6') == ['language']


def test_a_long_name_is_complete(ui):
    """The field below "Game language" has room for two lines."""
    names = ['Spanish (existing installation)', 'Spanish (existing installatiom)']
    frames = [ui.run(ui.state(new=[f'language\tGame language\t{name}\tpick:local:es\t1']), 'frame=language') for name in names]
    assert frames[0] != frames[1]


def test_translated_captions(ui):
    """The tab labels and keys arrive with the state. A malformed extension is ignored as a whole."""
    translations = {
        'ru': ['Новости', 'Отклики', 'Удалить', 'Обновить список',
               'Прежние выпуски', 'Отправить', 'Личные данные', 'Поставить звезду'],
        'uk': ['Новини', 'Відгуки', 'Видалити', 'Оновити список',
               'Попередні випуски', 'Надіслати', 'Особисті дані', 'Поставити зірку'],
    }

    def scene(tab, captions=None, language=0, styles='', version='labels-v1'):
        suffix = styles + ('' if captions is None else f'\t{version}\t' + '\t'.join(captions))
        return ui.state('An ordinary line\nAnd its continuation.', tab=tab, language=language, suffix=suffix, heading='Вибрати')

    def replaced(captions, index):
        return [LABELS[i] if i == index else caption for i, caption in enumerate(captions)]

    for tab, visible in {0: [0, 1, 4], 1: [0, 1, 5, 6, 7], 2: [0, 1, 2, 3]}.items():
        plain, english, *rest = ui.frames(
            scene(tab), scene(tab, LABELS), *(scene(tab, captions) for captions in translations.values()),
            *(scene(tab, replaced(captions, i)) for captions in translations.values() for i in visible))
        assert plain == english and len({plain, *rest}) == 1 + len(rest), tab

    uk = translations['uk']
    truncated = ui.write('truncated.txt', '100 false true true 0 2 1 0 0\tlabels-v1\tOnly one line')
    sequence = [scene(2), scene(2, translations['ru']), scene(2, uk), f'state={truncated}', scene(2),
                scene(2, uk, version='labels-v2'), scene(2, uk[:-1]), scene(2, uk + ['Extra']),
                scene(2, [''] + uk[1:]), scene(2, LABELS[:1] + uk[1:]), scene(2, language=2), scene(2, uk[:-1], language=2)]
    plain, russian, ukrainian, kept, *ignored, empty, partly, spanish, short_spanish = ui.frames(*sequence)
    assert len({plain, russian, ukrainian, empty, spanish}) == 5
    assert kept == ukrainian, 'A state that is not complete changes nothing'
    assert ignored == [plain] * 4 and empty == partly and spanish == short_spanish

    # The producer sends byte ranges over the final text. A malformed range is discarded.
    styled = ui.frames(*(scene(0, styles=f'|md1:0,11,{mask};') for mask in (1, 2, 5, 8, 16, 32, 65)),
                       scene(0), scene(0, styles='|md1:0,4,1;3,1000000000,5;'), scene(0, uk), scene(0, uk, styles='|md1:0,11,1;'))
    assert len(set(styled)) == 10 and styled[7] == styled[8]
    assert len(set(ui.frames(scene(2), scene(2, styles='|md1:0,4,1;')))) == 1

    # A caption that is longer than its key becomes smaller; nothing around it changes.
    long = replaced(LABELS, None)
    long[6] = 'Условия приватности и хранения'
    usual, fitted = (ui.run(scene(1, labels), 'frame=privacy', 'click=privacy', 'focus') for labels in (LABELS, long))
    (_, inside, outside), (_, long_inside, long_outside) = (re.findall(r'\b[0-9a-f]{8}\b', lines[0]) for lines in (usual, fitted))
    assert inside != long_inside and outside == long_outside
    assert usual[1:] == fitted[1:] == ['privacy']


def test_a_larger_window_has_more_text_not_larger_letters(ui):
    def steps(last):
        notes = 'An ordinary line\n' + 'Long ' * 950 + '\n' + last
        return [ui.state(notes, suffix='|md1:0,16,5;'), 'text', 'letters', 'size=1350x930', 'text', 'letters',
                'wheel=-2', 'text', 'size=900x620', 'size=1350x930', 'text', 'wheel=9', 'drag-to-end', 'text', 'frame', 'click=play']

    first, second = ui.run(*steps('Last line')), ui.run(*steps('Dernière ligne'))
    small, large, scrolled, back, end = (
        tuple(map(int, re.findall(r'\d+', line))) for line in first if line.startswith('text'))
    assert large[2] >= small[2] * 2 and large[3] > small[3] + 350, (small, large)
    letters = [line for line in first if line.startswith('letters')]
    assert letters[0] == letters[1], letters
    assert scrolled[0] == back[0] == 6, (scrolled, back)
    assert end[0] + end[2] == end[1], end
    assert first[-1] == 'play' and first[-2] != second[-2]


def test_the_window_follows_the_desktop_scale(ui):
    """Windows and X11 size windows in pixels: a 200% desktop needs twice as many."""
    large, full_hd = '0,0,3840,2160', '-1920,0,1920,1040' # The second one has a taskbar.
    state = ui.state('An ordinary line\n' + 'Long ' * 950)
    def moved(*desktops, before=()):
        lines = ui.run(state, *before, *(step for desktop in desktops for step in (f'desktop={desktop}', 'text')))
        sizes = [tuple(map(int, re.findall(r'\d+', line))) for line in lines if line.startswith('window')]
        return sizes, [line for line in lines if line.startswith('text')]

    # The same layout covers more pixels.
    sizes, rows = moved(f'1.5,{large}', f'2,{large}', f'1,{large}')
    assert sizes == [(1350, 930, 900, 620, 1755, 1209), (1800, 1240, 900, 620, 2340, 1612), (900, 620, 900, 620, 1170, 806)], sizes
    assert len(set(rows)) == 1, rows
    # A larger window keeps its lines on a display of another scale.
    sizes, rows = moved(f'1,{large}', f'2,{large}', f'1,{large}', before=('size=1350x930',))
    assert [size[:4] for size in sizes] == [(1350, 930, 1350, 930), (2700, 1860, 1350, 930), (1350, 930, 1350, 930)], sizes
    assert len(set(rows)) == 1, rows
    # Enlarged by hand on a 200% display it shows more, and not larger letters.
    assert ui.run(state, f'desktop=2,{large}', 'size=2700x1860', 'text')[-1] == rows[0]
    # Where there is no room it shrinks as a whole, and back on the large display it has the size from before.
    sizes, rows = moved(f'1,{large}', f'2,{full_hd}', f'1,{large}', before=('size=1350x930',))
    assert sizes[1] == (1350, 930, 900, 620, 1350, 930) and sizes[0] == sizes[2] and rows[0] == rows[2], sizes
    # Smaller than the normal minimum at 200%, and Play can still be pressed.
    lines = ui.run(state, 'desktop=2,0,0,1280,680', 'click=play')
    assert lines[0].startswith('window 855 by 589, 900 by 620 units') and lines[-1] == 'play', lines


def test_a_wide_window_has_one_lamp_and_one_orb(ui):
    folder = Path(ui.folder.name)
    for name in ('menu-board-wide.png', 'menu-plaques.png', 'Book.ttf', 'Heading.ttf'):
        shutil.copyfile(ROOT/'game/modern-ui'/name, folder/name)
    def middle():
        lines = ui.run(ui.state(), *(step for size in ('1170x806', '1974x1360', '2880x1984') for step in (f'size={size}', 'frame=sky')),
                       font=folder/'Book.ttf')
        return [line.split()[3] for line in lines]

    empty = middle()
    for name in ('menu-scene.png', 'menu-lamp.png', 'menu-orb.png'):
        shutil.copyfile(ROOT/'game/modern-ui'/name, folder/name)
    assert middle() == empty, 'Something of the table is seen between the lamp and the orb'


def test_the_board_is_painted_when_the_size_stays(ui):
    lines = ui.run(ui.state(), 'frame', 'size=1000x689', 'stage', 'wait=60', 'size=1100x758', 'stage')
    first, second = (int(line.split()[1]) for line in lines[1:])
    assert second - first >= 60, 'Each new size begins the pause again'


def test_cards_of_the_improvements(ui):
    quiet = ('page\tnews', 'card\thd\tquiet\tHD movies and pictures\t\tIn the game.\t\t', 'card\tpatch\tquiet\tUAP\t\tNone now.\t\t')
    usual, asked = ui.state(new=quiet), ui.state(new=ASKED, offer=21, play='Continue without installing')
    assert ui.run(usual, 'click=improvements', 'click=news', 'click=auto', 'click=language') == [
        'improvements', 'news', 'auto-start', 'game-language']
    # A question opens its tab, and the language has to wait for the answer.
    lines = ui.run(usual, 'targets', asked, 'targets', *(f'click={name}' for name in (
        'movie-1', 'movie-2', 'movie-3', 'movie-4', 'install-hd', 'install-patch', 'language', 'auto', 'play')))
    assert lines[-8:] == ['pick:local:movies-800', 'pick:local:movies-1080', 'pick:local:movies-1440', 'pick:local:movies-none',
                          'install', 'install', 'auto-start', 'play'], lines
    assert sum(line.startswith('target install') for line in lines) == 2
    # The launcher alone knows which page is open: the one on screen is the one that holds its countdown.
    read = ui.state(new=ASKED[:1] + quiet[1:])
    pages = {'releases': usual, 'install-hd': asked, 'message': ui.state(new=ASKED[:1] + quiet[1:], tab=1)}
    for name, state in pages.items():
        for before in (usual, read, *pages.values()):
            seen = targets(ui.run(before, 'click=improvements', 'click=news', state, 'click=improvements', 'targets'))
            assert [other for other in pages if other in seen] == [name]
    # While one of the sizes does not fit, all keys have one place for every choice, with and without the warning.
    room = [line.replace('\t96', '\t1') for line in ASKED[:-1]] + [quiet[2]]
    places = [[line for line in ui.run(ui.state(new=room[:2] + [f'movies\t{warning}\tText\t1'] + room[3:], offer=1), 'targets')
               if 'movie' in line or 'install' in line] for warning in (0, 1)]
    assert places[0] == places[1] and len(places[0]) == 5, places
    # And both texts have room in every language.
    warning = 'movies\t1\tThe movies need 3 GB more space.\\nPictures only.\t1'
    shown = [(words, sizes, patch) for text, later, patch in card_texts()
             for words, sizes in ((f'{text} {later}', room[2]), (text, warning))]
    steps = []
    for words, sizes, patch in shown:
        card = '\t'.join([*room[1].split('\t')[:5], words, *room[1].split('\t')[6:]])
        steps += [ui.state(new=[room[0], card, sizes, *room[3:-1], patch], offer=1), 'cards']
    lines = ui.run(*steps, ui.state(new=[room[0], card.replace(words, words * 3), *room[2:]], offer=1), 'cards')
    for end, texts in zip(lines, shown):
        assert end == 'below the end: 0 0', (end, texts)
    assert len(lines) == len(shown) + 1 and lines[-1] != lines[0]
    # Each answer, warning and number is drawn.
    variants = [ASKED, ASKED[:-1], ASKED[:1] + (ASKED[1].replace('96', '95'),) + ASKED[2:],
                ASKED[:2] + (ASKED[2].replace('\t0\t', '\t1\t'),) + ASKED[3:],
                ASKED[:3] + (ASKED[3][:-1] + '1', ASKED[4][:-1] + '0') + ASKED[5:], ASKED + ('later\tunknown', 'card\tnew\t')]
    drawn = ui.frames(*(ui.state(new=lines, offer=21) for lines in variants))
    assert len(set(drawn[:-1])) == len(drawn) - 1 and drawn[-1] == drawn[0]


# What the window says once, when a launcher takes its answers by name: all that it can do.
HELLO = ['window:1', 'window:2', 'window:3']


def named(*names, asked=None):
    """What a launcher adds that takes its answers by name: the open questions, and the cards that can be installed."""
    return (f'questions\t{len(names) if asked is None else asked or ""}',
            *(f'answer\t{"hd" if name == "hd" else "patch"}\t{name}' for name in names))


def test_answers_name_their_card(ui):
    both = ui.state(new=ASKED + named('hd', 'uap'), offer=21)
    # A launcher that gives no names gets the words of the window before.
    assert ui.run(ui.state(new=ASKED, offer=21), 'wait=1100', 'click=play') == ['play']
    # The window says once that it can do this, before anything else.
    assert ui.run(both, 'click=install-hd', both, 'click=install-patch', 'click=movie-1') == [
        *HELLO, 'install:hd', 'install:uap', 'pick:local:movies-800']
    other = ui.state(new=ASKED[:-1] + (ASKED[-1].replace('UAP 2.0.2', 'UAP Hotfixes'),) + named('hd', 'hotfix'), offer=13)
    assert ui.run(other, 'click=install-patch', 'wait=1100', 'click=play') == [*HELLO, 'install:hotfix', 'play:hd,hotfix']
    # Play refuses what was on the screen for a second, and nothing else.
    def play(*steps):
        return ui.run(*steps, 'click=play')[-1]
    assert play(both) == 'play:' and play(both, 'wait=700') == 'play:'
    assert play(both, 'wait=1100') == 'play:hd,uap'
    news = ui.state(new=('page\tnews', *ASKED[1:], *named('hd', 'uap')), offer=21)
    writing = ui.state(new=ASKED + named('hd', 'uap'), offer=21, tab=1)
    languages = ui.state(new=ASKED + named('hd', 'uap'), offer=21, tab=3)
    assert ui.run(both, other, news, 'click=play').count(HELLO[-1]) == 1
    assert play(languages, 'wait=1100', both, 'wait=10') == 'play:', 'The list covers the cards'
    for elsewhere in (news, writing):
        assert play(both, 'wait=1100', elsewhere, 'wait=10') == 'play:hd,uap', 'They were seen before'
        assert play(elsewhere, 'wait=1100') == 'play:', 'Nobody saw the questions behind another page'
        assert play(both, 'wait=10', elsewhere, 'wait=1100', both, 'wait=10') == 'play:', 'A moment is not enough'
    alone = ui.state(new=ASKED[:1] + ASKED[7:] + named('uap'), offer=21)
    assert play(alone, 'wait=1100', both, 'wait=10') == 'play:uap', 'The other card has just arrived'
    assert play(both, 'wait=1100', alone, 'wait=10') == 'play:uap' and play(alone, 'wait=1100', other, 'wait=10') == 'play:'
    # The red number counts questions. What was refused stays, without a number.
    frames = [ui.run(ui.state(new=ASKED + named('hd', 'uap', asked=n), offer=21), 'frame')[-1] for n in (0, 1, 2)]
    assert len(set(frames)) == 3


def test_a_language_comes_with_the_patch(ui):
    card = ASKED[-1].replace('\tNeeds 2 GB\tInstall', '\t\tInstall + Русский')
    state = ui.state(new=ASKED[:-1] + (card, 'with\tpatch\tuap+ru\tPatch only') + named('hd', 'uap'), offer=21)
    assert ui.run(state, 'click=install-patch', 'click=patch-only', 'click=install-hd', 'wait=1100', 'click=play') == [
        *HELLO, 'install:uap+ru', 'install:uap', 'install:hd', 'play:hd,uap'], 'Play refuses the patch, not the language'
    seen = targets(ui.run(state, 'targets'))
    assert seen['patch-only'][:2] == (122, 42) and seen['install-patch'][0] >= 210
    # The keys are reached one after the other, and a card that answers does not press anything else.
    busy = ui.state(new=ASKED[:-1] + (card.replace('\task\t', '\tbusy\t').replace('Install + Русский', ''),) + named('hd'))
    lines = ui.run(state, 'click=install-patch', 'key=tab', 'focus', 'key=return', busy, 'focus', 'key=return', 'focus')
    assert lines == [*HELLO, 'install:uap+ru', 'patch-only', 'install:uap', 'focus nothing', 'focus nothing'], lines
    # Without the card that asks there is no second key, whatever the file says.
    later = ui.state(new=ASKED[:-1] + (ASKED[-1].replace('\task\t', '\tdone\t').replace('\tInstall', '\t'), 'with\tpatch\tuap+ru\tPatch only') + named('hd'))
    assert 'patch-only' not in targets(ui.run(later, 'targets'))
    # A language in the list that needs the patch is chosen like every other one.
    rows = ui.state('pick:local:off\tEnglish\tSelected\npick:patch:ru\tРусский\tNeeds UAP 2.0.2', tab=3, heading='')
    lines = ui.run(ui.state(), 'click=language', rows, 'click=row-2')
    assert lines == ['game-language', 'pick:patch:ru'], lines


def test_cards_without_a_button(ui):
    title = 'UAP 2.0.2, Hotfixes 1.2.0\t485 MB\tUnofficial patch.'
    cards = {kind: f'card\tpatch\t{kind}\t{title}\t{note}\t' for kind, note in (
        ('done', 'Installed'), ('wait', 'Its turn comes next.\\nIt starts by itself.'), ('busy', ''), ('failed', ''))}
    states = {kind: ui.state(new=ASKED[:-1] + (card,) + named('hd')) for kind, card in cards.items()}
    frames = ui.run(*(step for state in states.values() for step in (state, 'frame')))[len(HELLO):]
    assert len(set(frames)) == 3, 'A tick, a reason to wait, and two without a note'
    for state in states.values():
        assert not [name for name in targets(ui.run(state, 'targets')) if name == 'install-patch']
    # A card that answers does not hand its key press on to Play.
    asked = ui.state(new=ASKED + named('hd', 'uap'), offer=21)
    lines = ui.run(asked, 'click=install-patch', states['busy'], 'focus', 'key=return', 'focus')
    assert 'focus nothing' in lines and not any(line.startswith('play') for line in lines), lines


def test_the_two_files_belong_together(ui):
    """The launcher writes them one after the other, and either program can be an older one."""
    asked, plain = ui.state(new=ASKED, offer=21), ui.state()
    for other in (ui.state('Other', new=ASKED, other=True), ui.state('Other', new=ASKED, other=True, offer=21)):
        kept, later = (targets(ui.run(asked, other, *steps, 'targets')) for steps in ((), ('wait=1100',)))
        assert 'install-hd' in kept, 'Until the rest arrives the window shows what it had'
        assert 'improvements' not in later and 'play' in later, 'Better the plain state than an old one'
        assert ui.run(asked, other, 'wait=1100', asked, 'targets') == ui.run(asked, 'targets')
    assert 'improvements' not in targets(ui.run(asked, plain, 'targets'))


def test_missing_and_broken_pictures(ui):
    names = ['menu-scene.png', 'menu-lamp.png', 'menu-orb.png', 'menu-board-wide.png', 'menu-logo.png', 'menu-plaques.png', 'Heading.ttf']
    state = ui.state(new=ASKED, offer=21)
    whole = ui.run(state, 'targets', 'frame')
    folder = Path(ui.folder.name)
    shutil.copyfile(args.font, folder/'Book.ttf')
    for content in (None, b'', b'not a picture', (ROOT/'tools/launcher/assets/signs.png').read_bytes(),
                    (ROOT/'game/modern-ui/Heading.ttf').read_bytes()[:20000]):
        for name in names:
            if content is not None:
                (folder/name).write_bytes(content)
        lines = ui.run(state, 'targets', 'frame', 'click=play', font=folder/'Book.ttf', background=folder/'no background.png')
        assert lines[:-2] == whole[:-1] and lines[-2] != whole[-1] and lines[-1] == 'play', content


def test_nothing_is_smaller_than_it_was(ui):
    """The areas of the window before the redesign, in units of a 900 by 620 window."""
    before = {'play': (256, 42), 'language': (331, 28), 'news': (130, 30), 'feedbacks': (140, 30), 'auto': (430, 32),
              'website': (34, 28), 'discord': (34, 28), 'message': (736, 78), 'email': (448, 26), 'send': (210, 26),
              'privacy': (150, 26), 'star': (350, 26), 'previous': (60, 26), 'next': (60, 26), 'apply': (202, 26),
              'remove': (162, 26), 'refresh': (218, 26), 'install-hd': (210, 42), 'install-patch': (210, 42)}
    # Two agreed exceptions: all sizes are seen at once, and the news are two lines longer.
    agreed = {'releases': (280, 30), 'movie-1': (85, 36), 'movie-2': (85, 36), 'movie-3': (85, 36), 'movie-4': (85, 36)}
    seen = targets(ui.run(ui.state(new=()), 'targets', ui.state(new=(), tab=1), 'targets', ui.state(new=(), tab=2), 'targets',
                          ui.state(new=ASKED, offer=21), 'targets'))
    for name, (w, h) in before.items():
        assert seen[name][0] * seen[name][1] >= w * h and seen[name][1] >= min(h, 30), (name, seen[name])
    for name, (w, h) in agreed.items():
        assert seen[name][0] >= w and seen[name][1] >= h, (name, seen[name])


def window_words():
    """The phrases of the window in the languages that the launcher itself brings along."""
    source = (ROOT/'tools/launcher/src/text.rs').read_text(encoding='utf-8')
    table = source.split('fn window_fallback', 1)[1].split('_ => return None', 1)[0]
    return {json.loads(name): [json.loads(text) for text in re.findall(r'"(?:[^"\\]|\\.)*"', values)]
            for name, values in re.findall(r'("(?:[^"\\]|\\.)*") => \[(.*?)\],\n', table, re.S)}


def french_and_spanish(name):
    """Spanish has its own table, and French stands beside the English words."""
    code = '\n'.join(re.split(r'#\[cfg\(test\)\]\n(?:pub(?:\(\w+\))? )?mod \w+ \{', file.read_text(encoding='utf-8'))[0]
                     for file in (ROOT/'tools/launcher/src').glob('*.rs') if not file.stem.endswith('tests'))
    literal, english = r'"(?:[^"\\]|\\.)*"', re.escape(json.dumps(name, ensure_ascii=False))
    # In the table of another language the phrase before it is a different one.
    for pattern in (rf'({literal}),\s*{english}(?!\s*=>)', rf'{english} => (?:\{{\s*)?({literal})'):
        yield from (json.loads(text) for text in re.findall(pattern, code)[:1])


def card_texts():
    """Both cards in the languages of the launcher, and the long texts of the released packs. Those run
    with UAP, so that it is installed beside them, or only its Hotfixes ask."""
    sizes = '\tUAP\t485 MB\t', 'Needs 2 GB\\nand room for saves'
    source = (ROOT/'tools/launcher/src/window.rs').read_text(encoding='utf-8')
    uap, hotfix = (re.search(rf'"({start}[^"]*)"', source)[1] for start in ('Unofficial patch', 'Fix dialogues'))
    def patch(text, note=''):
        return f'card\tpatch\task{sizes[0]}{text.replace("%s", "English")}\t{note}\tInstall'
    def both(name):
        return (name, *french_and_spanish(name))
    names = ('In HD: %s.', 'movies', 'portraits', 'story slides', 'The places you walk through keep their original graphics.',
             'Later: here or in Options > Graphics.')
    needs = [f' {first} {second}.' for first, second in zip(both('Needs 2 GB'), both('and room for saves'))]
    for (title, *parts, places, later), *patches, need in zip(zip(*map(both, names)), both(uap), both(hotfix), needs):
        # With a language, the second key stands in the place of the note.
        yield f'{title.replace("%s", ", ".join(parts))} {places}', later, patch(patches[0] + need)
        for text, note in zip(patches, (sizes[1], '')):
            yield f'{title.replace("%s", ", ".join(parts))} {places}', later, patch(text, note)
    words = window_words()
    for text, later, fixes, whole in zip((
            'В HD: ролики, портреты, сюжетные иллюстрации. Места, по которым вы ходите, остаются с оригинальной графикой.',
            'У HD: ролики, портрети, сюжетні ілюстрації. Місця, якими ви ходите, залишаються з оригінальною графікою.',
            'In HD: filmati, ritratti, illustrazioni della storia. I luoghi che attraversi mantengono la grafica originale.',
            'In HD: Filme, Porträts, Bilder zur Geschichte. Die Orte, die du durchquerst, behalten ihre Originalgrafik.',
            'W HD: filmy, portrety, ilustracje fabularne. Miejsca, które odwiedzasz, zachowają oryginalną grafikę.',
            'HD化する項目：ムービー, 肖像画, 物語のスライド 移動中の風景は元のグラフィックのままです。'), words[names[-1]], words[hotfix], words[uap]):
        installed = patch(whole, 'Installed').replace('\task\t', '\tdone\t').removesuffix('Install')
        for other in (patch(fixes), installed, 'card\tpatch\tquiet\tUAP\t\tNone now.\t\t'):
            yield text, later, other


def test_words_keep_their_size(ui):
    """No sentence of a released language becomes smaller than the letters of the older window."""
    words = window_words()
    room = {'Improvements': 260, 'Release notes': 260, 'None': 78, '%s free': 128, 'Movie size, %s suits this screen:': 340,
            'Needs 2 GB': 150, 'and room for saves': 150, 'Installed': 320,
            # Beside the name of a language in the list.
            'Needs UAP 2.0.2': 170, 'Needs Hotfixes 1.2.0': 170, 'Not for this edition': 170}
    # A message about the language leaves one line for the state and what follows from it.
    before = {'You can play: no partial patch is active.': words['The patch could not be installed.'],
              'If you play now, a new version waits for the next start.': ['Проверяются обновления… ·'] * 6}
    # The patch is there, its language is not, and the HD files still ask.
    missed, again = '%s could not be installed.', 'The patch is installed. Choose the language again to retry.'
    firsts = [text.replace('%s', 'Українська') for text in (missed, *words[missed], *french_and_spanish(missed))]
    pairs = [f'{first} {second}' for first, second in zip(firsts, (again, *words[again], *french_and_spanish(again)))]
    texts = [('', text) for text in pairs]
    texts += [(name, text) for name, all_texts in words.items() for text in all_texts]
    texts += [('', f'{first} {second}') for name, firsts in before.items() for first, second in zip(firsts, words[name])]
    texts += [(name, text) for name in words | room for text in (name, *french_and_spanish(name))]
    # Each sentence has a line of its own in the card.
    for name in ('Its turn comes next. It starts by itself.', 'Paused for now. It goes on by itself.'):
        room[name] = 320
        texts = [part for part in texts if part[0] != name] + [
            (name, line) for text in (name, *words[name], *french_and_spanish(name)) for line in re.split(r'(?<=\.) |(?<=。)', text)]
    # The privacy text and those of the cards have several lines, see card_texts().
    for name in words:
        if name.startswith(('Unofficial patch', 'Fix dialogues', 'What happened', 'An unsent message')):
            room[name] = float('inf')
    # "Try again" stands beside the two lines.
    failed, still = 'The patch could not be installed.', 'You can play: no partial patch is active.'
    room['You can play without them: nothing will ask again, they stay in Improvements.'] = 594
    room[failed + still] = 594
    texts += [(failed + still, f'{first} {second}') for first, second in zip(
        (failed, *words[failed], *french_and_spanish(failed)), (still, *words[still], *french_and_spanish(still)))]
    # What a language says of itself before its pack is there.
    source = (ROOT/'tools/launcher/src/text.rs').read_text(encoding='utf-8').split('fn in_own_words', 1)[1].split('return None', 1)[0]
    own = re.findall(r'=> "([^"]*%p[^"]*)"', source)
    assert len(own) == 8
    texts += [('', text.replace('%p', 'UAP Hotfixes').replace('%s', '> 485')) for text in own]
    assert len(texts) >= 8 * len(words) > 100, len(texts)
    examples = {'%s free': '100,5 GB', 'Movie size, %s suits this screen:': '1080'}
    widths = ui.run(ui.state(), *(f'width={text.replace("%s", examples.get(name, "Українська 1.10.10"))}' for name, text in texts))
    # The size of a pack stands before this word.
    for word in ('Download', 'Télécharger', 'Descargar', 'Скачать', 'Завантажити'):
        texts.append(('Needs UAP 2.0.2', f'256 МБ · {word}'))
        widths += ui.run(ui.state(), f'width=256 МБ · {word}')
    for (name, text), width in zip(texts, widths):
        assert float(width.split()[1]) * 13.95 / 15.2 <= room.get(name, 764), (text, width)


def test_pictures_are_cut_as_in_the_game(_):
    game = (ROOT/'source/src/ui/modern_menu_windows.inc').read_text(encoding='utf-8')
    window = (ROOT/'tools/launcher-ui/paint.h').read_text(encoding='utf-8')
    for name, text in {'BOARD_W': '1156 * scale', 'BOARD_H': '928 * scale', 'PLAQUE_H': 'scale, x, y, 83)',
                       'PLAQUE_LIT': 'lit ? 85 : 0'}.items():
        value = re.search(rf'\b{name} = (\d+)', window)[1]
        assert value in text and text in game, name


tests = {name: test for name, test in globals().items() if name.startswith('test_')}
with ThreadPoolExecutor(4) as pool:
    results = {name: pool.submit(lambda test=test: test(Window())) for name, test in tests.items()}
for name, result in results.items():
    error = result.exception()
    print('FAIL:' if error else 'PASS:', name[5:].replace('_', ' '))
    if error:
        traceback.print_exception(error)
sys.exit(any(result.exception() for result in results.values()))
