"""Export the tutorial's actual bilingual strings for voice recording (UTF-8)."""
from pathlib import Path
import csv
import json
import re
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'tutorial' / 'doublage'
PAIR = re.compile(r'tr\(\s*("(?:\\.|[^"\\])*")\s*,\s*("(?:\\.|[^"\\])*")\s*\)')


# Expand visual controls to the wording used by the recorded English lessons.
# The opening caption follows the selected confirm/back layout.
def spoken_controls(voice, english):
    if voice == 'TUTORIAL_PAD_HELLO':
        return ('Welcome to Arcanum Renaissance. Move with the left stick and point with the right. '
                'Use the bottom button to confirm and the right button to go back. '
                'Use the View button to skip optional lessons.')
    spoken = re.sub(r' \[[ABXY]\]', '', english)
    controls = {
        '[Steam] + [DeckX]': 'Steam and X', '[LT] / [RT]': 'the triggers',
        '[LB] / [RB]': 'the bumpers', '[LS]': 'the left stick', '[RS]': 'the right stick',
        '[L3]': 'the left stick', '[R3]': 'the right stick', '[D-pad]': 'the directional pad',
        '[LB]': 'the left bumper', '[RB]': 'the right bumper',
        '[LT]': 'the left trigger', '[RT]': 'the right trigger',
    }
    for direction in ('Down', 'Up', 'Left', 'Right'):
        controls[f'[{direction}]'] = f'{direction.lower()} on the directional pad'
    if voice == 'TUTORIAL_PAD_CAMERA':
        controls['[LT]'] = 'the left'
    if voice == 'TUTORIAL_PAD_ZOOM':
        controls['[RS]'] = 'the right'
    for symbol, description in controls.items():
        spoken = spoken.replace(symbol, description)
    return spoken


def gamepad_script():
    source = (ROOT/'source/src/ui/modern_tutorial_gamepad.inc').read_text(encoding='utf-8')
    entries = []
    for voice, line in re.findall(r'\*voice="(TUTORIAL_PAD_\w+)";\s*return (tr\(.*?\));', source, re.S):
        english = json.loads(PAIR.fullmatch(line).group(2))
        spoken = spoken_controls(voice, english)
        entries.append(f'[{voice}]\n{spoken}')
    if not entries:
        raise ValueError('No gamepad voice overrides found')
    return '\n\n'.join(entries) + '\n'


def export():
    source = (ROOT/'source/src/ui/modern_tutorial_lessons.inc').read_text(encoding='utf-8')
    blocks = re.findall(r'case (TUTORIAL_\w+):(.*?)(?=\n    case |\n    default:)', source, re.S)
    rows=[]
    for key, block in blocks:
        pairs=PAIR.findall(block)
        for i,(fr,en) in enumerate(pairs):
            rows.append((key + (f'_{i+1}' if len(pairs)>1 else ''),json.loads(fr),json.loads(en)))
    # Returning control to the hero can interrupt several lessons.
    for key, line in re.findall(r'voice="(TUTORIAL_RETURN\w*)";\s*line=(tr\(.*?\));', source, re.S):
        fr, en = PAIR.fullmatch(line).groups()
        rows.append((key, json.loads(fr), json.loads(en)))
    # The route lesson is played after the menu lesson, not in enum order.
    route=next(row for row in rows if row[0]=='TUTORIAL_ROUTE')
    rows.remove(route)
    rows.insert(next(i for i,row in enumerate(rows) if row[0]=='TUTORIAL_FIGHT'),route)
    invite=(ROOT/'source/src/ui/modern_tutorial.inc').read_text(encoding='utf-8')
    invite=invite[invite.index('static void tutorial_draw_invite'):invite.index('// Preserve the module')]
    pairs=PAIR.findall(invite)
    pairs.sort(key=lambda pair: 0 if json.loads(pair[0])=='Bienvenue sur l’île' else 1)
    extras=[(f'INVITATION_{i:02d}',json.loads(fr),json.loads(en)) for i,(fr,en) in enumerate(pairs,1)]
    extras.append(('BUTTON_SKIP','Passer','Skip'))
    ui = (ROOT/'source/src/ui/modern_ui.c').read_text(encoding='utf-8')
    choice = ui[ui.index('draw_choice(tr('):]
    labels = PAIR.findall(choice[:choice.index('return;')])
    labels += PAIR.findall(next(line for line in source.splitlines() if 'const char* skip_label=' in line))[:1]
    names = ('CONTROLS_QUESTION','BUTTON_KEYBOARD','BUTTON_GAMEPAD','BUTTON_SKIP_GAMEPAD')
    assert len(labels) == len(names)
    extras.extend((key,json.loads(fr),json.loads(en)) for key,(fr,en) in zip(names,labels))
    OUT.mkdir(parents=True,exist_ok=True)
    with (OUT/'tutoriel-fr-en.tsv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,delimiter='\t');w.writerow(['ID','FR','EN']);w.writerows(rows+extras)
    for lang,col in [('fr',1),('en',2)]:
        text='\n\n'.join(f'[{row[0]}]\n{row[col]}' for row in rows)
        text+='\n\n'+('INVITATION ET BOUTONS (facultatif)' if lang=='fr' else 'INVITATION AND BUTTONS (optional)')+'\n\n'
        text+='\n\n'.join(f'[{row[0]}]\n{row[col]}' for row in extras)+'\n'
        (OUT/f'tutoriel-{lang}.txt').write_bytes(text.replace('\n','\r\n').encode('utf-8-sig'))
    (OUT/'gamepad-en.txt').write_bytes(gamepad_script().encode('utf-8'))
    assert len(rows)==38, len(rows)
    print(f'Exported {len(rows)} lesson lines (including comparison variants), {len(extras)} invitation/button lines.')
if __name__=='__main__': export()
