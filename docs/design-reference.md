# Arcanum Renaissance

[Interface Design Reference · Illustrated PDF](../output/pdf/Arcanum-Renaissance-Interface-Design-Reference.pdf)

Think of an Arcanum menu as an object on a desk. Wood carries the lettering, metal holds the parts together, and light draws the eye to the next action. Review each design in the full scene, then check it at the smallest supported size.

## Materials and lighting

The lamp on the left casts a warm glow across the desk. On the right, the globe reflects blue light. Pick up the warmth along the frame’s edges and leave the reading surface in shadow.

### Walnut | Surface

Draw irregular, low-contrast grain. Darken the wood where it meets the metal. Check the grain under each line of text. A strong horizontal streak can look like an underline or obscure the bottom of a letter.

### Brass | Structure

Bevel the edges. Light each screw from the upper left and give it a short shadow underneath. Keep the brightest highlight on a narrow edge. A broad patch of polished gold competes with the lettering.

### Steel and glass | Accents

Set a dark steel groove between two brass strips. Place a domed gem on the central axis or at either end of a control. A small highlight and a dark rim give the glass depth.

## Color and contrast

The engine uses the following sRGB values. Wood and metal vary with the lighting. Choose text colors by the role of the label and the surface beneath it.

### Palette

| Hex | Color | Use |
| --- | --- | --- |
| #D2B269 | Antique gold | Headings and standard labels on dark surfaces. |
| #ECD8B1 | Ivory | Labels on plaques, values, and the question in a dialog. |
| #FFF0CE | Light ivory | The label on a lit plaque. |
| #A3916F | Muted bronze | Secondary information and quiet visual cues. |
| #2F2319 | Ink | Body text on Log Book pages. |
| #F03728 | Vermilion | Active controls in selected menus. |
| #B4281D | Deep red | Active outlines in classic menus. |
| #681812 | Mahogany | Selection overlay with an alpha of 170 out of 255. |

### Contrast check

View the screen in grayscale. The shape, background brightness, or pointer should still identify the selection. If the lettering disappears, try darkening the surface beneath it first.

## HUD layout

Leave the center of the screen open for the game world. The top bar holds the menus. Party portraits sit along the left edge, and the bottom bar groups the controls used during play.

### Logical units

Divide the screen height in pixels by 900 and use at least 0.5 as the scale factor. Divide both pixel dimensions by that factor. At 1600 × 900, one unit equals one pixel. At 800 × 600, the canvas measures 1200 × 900 units.

### Anchors

The top bar is 930 units wide. Center the bottom bar 10 units above the lower edge. Its width is capped at 980 units, with at least 8 units of clearance on each side.

### Live content

The artwork provides the sockets. The engine draws the liquid levels, portraits, numbers, and actions. Changing the text size must leave all ten quick slots aligned with their click targets.

## Typography and reading

The game uses Noto Serif Regular from Book.ttf for interface text. The figures below are the logical font sizes the engine requests at 100% scale.

### Type hierarchy

| Size | Role | Use |
| --- | --- | --- |
| 36 | Menu title | One line above the divider. |
| 34 | Painted menus | The buttons of the main menu, the pause, and short questions. |
| 30 | Panel heading | Identify the screen in one short line. |
| 24 | Question or selection | Call attention to the decision at hand. |
| 20 | Body text and controls | Log Book entries, help text, and button labels. |

### Independent scales

Reading text and button labels scale independently from 75% to 150% in 25-point steps. At 100%, Log Book lines are 27 units apart. Recalculate how many lines fit whenever the scale changes.

### Localization

Use the installed game’s MES strings where available. Convert text for display at the rendering boundary. Wrap at word breaks, then at whole characters if needed. Provide a way to read a list entry in full when its label is shortened.

## Menu windows

Every window of the menu is a board on the same table: the pause, the options, saves, the character screens, questions, the credits and the dialogs that the Renaissance adds. The windows of the game itself have a look of their own, described below. modern_menu_windows.inc draws the shared parts. A new window of the menu uses them and adds no frame, color or button of its own. The character sheet can open the portrait windows during the game. Then they keep the places of their controls but use the frame and the buttons of the game.

### Boards

There are three widths, and a window takes the narrowest one that holds it.

| Board | Column | Windows |
| --- | --- | --- |
| Short | 390 units | The main menu, the pause, and questions of a few lines. |
| Middle | 632 units | Dialogs with a longer text, and those that ask about files. |
| Wide | 896 units | Options, saves, characters, portraits, backgrounds, and the credits. |

Credits use the same wide live board and well, preserving the native text pages, localization labels, contributor pages, page-specific link and existing navigation controls. The footer keeps the previous/pause/next/back order with the page counter in the center.

The short and the middle board stand on the round stand, with the gun in front of them. The wide board stands in front of everything on the table. The lamp warms the left edge of a frame that it can reach, and the orb leaves a weak blue gleam on the right. Each board throws a shadow on the table. The lamp, the clockwork and the orb stay alive beside every window.

### Title

A title has 36 units, one line and the painted divider under it. It gets smaller before it is cut. A question carries the painted logo of the main menu instead.

### Rows

A setting takes a row of 40 units: the label in gold on the left, its control 448 units from the edge, and a thin line below. A section begins with a heading and a stronger line. A setting that needs an explanation has it under its control, in muted bronze. When a tab becomes crowded, give it a second page instead of narrower rows.

### Buttons and wells

All buttons are the painted plaque of the main menu. Its corners keep their shape at every size, and only the straight middle gets longer. The lit plaque marks an open tab or a chosen row. A list, a text, a picture or a field lies in a well, a dark place cut into the board. A value and a progress are the same brass rod in a groove.

### Footer

Back stands on the left, page arrows in the middle, and the action that finishes the window on the right, 44 units high above the lower edge of the board. The answers of a dialog stand one below the other with the affirmative one on top. The entire plaque accepts input.

### Enlarged letters

When letters of more than 100% do not fit, they give way down to 100% before anything is cut. tests/menu_windows draws every window at several sizes of screen and letters, in English, French and a language of long words. It fails when something leaves its board, overlaps, is cut, or cannot be clicked where it is seen.

### Missing pictures

A missing picture must never leave a window empty. Without a board the same places lie in a plain frame, and without the logo the name is written.

## Game windows

The windows that open over the world are one case of dark walnut with everything let into it. The inventory, the trade and the containers have this look, and so have the panels over the world; the Log Book and the character sheet still have their former frames. modern_game_windows.inc draws the shared parts, and modern_inventory_window.inc the parts of these windows. The look has no setting.

A window that changes its look must cost the player nothing. Every control stays, in the same order and place, no smaller and with no smaller letters than before. What the new look has no drawing for keeps its place in it.

### Materials

Wood, brass and steel are old and have no gloss. Light comes from the upper left, and every part throws its own shade to the lower right. Edges that hands touch are worn. Items keep their own pictures and only get a shade.

| Part | Use |
| --- | --- |
| Case | The window. Its steel corners measure 37 units and nothing stands on them. |
| Tray | A field of cells or a list, on dark wool, with a brass rim of 4 units outside the field. |
| Well | Who the window shows: name, load, money and speed. A picture is a cell of the well and shares its rim. |
| Steel plate and cards | What is known about an item. One tall card when there is nothing to compare. |
| Counter | Figures that change, such as money and ammunition, with their signs on the wood beside them. |
| Strip | The filters. The search beside them is a dark counter to write in. An even red marks the chosen filter and ends at the brass. |
| Line | Between rows or columns, drawn by game_seam: a dark cut of one pixel and the brass at its bottom, one pixel at 1920x1080 or two between the rows of a list, each on whole pixels of the screen. A line scaled like a picture is bright in one row and gone in the next. The line under the head of a card, game_rule, stands out from it instead: its upper edge takes the light, and its brass is even, because on black every spot would show. |
| Button | Every command with a word. Red marks what is switched on. |
| Cast plate | The hand, the dice, the arrow and the sign for sorting, each with its picture alone. |
| Sign of a container | A walnut chest with iron straps and a brass lock, a picture of its own (PIECE_CHEST), for any container that the game shows with its general sign. Safes, bodies and other containers with a sign of their own keep it. |
| Plate on pins | A member of the party. The pins go down behind the case and never cross its edge. |
| Marks | Small castings on an item: a barred red disc for what cannot be used, an iron weight for a penalty, a gold coin with an exclamation mark for what the merchant cannot afford. Their shapes differ, not only their colors. All three are alike in size: 22 units, and 18 where the item is one cell wide or high, so that two stand side by side in one cell. |

Places for things that are not worn show a cast shape of what belongs there.

### Letters

| Color | Meaning |
| --- | --- |
| Ivory 240, 230, 204 | Figures and names. |
| Bronze 183, 162, 121 | What a figure means. |
| Yellow 255, 217, 104 | Whom or what the window shows. |
| Gold 230, 196, 118 | Money and speed. |
| Green 155, 212, 138 and red 255, 154, 124 | Better and worse than what is worn, and a reason why an item does not suit. |

Enlarged letters shrink where a label would be cut, but never below their size at 100 %.

Translated names are longer than the English ones. On a card a name with a word too long to stand beside the picture goes under it, over the full width. A name of two lines spreads them as far as its place allows. A figure that finds no room beside its name goes under it. In narrow windows and with large letters the cards reach further down, so that a card with arrows still shows at least three lines. Letters keep 4 units from the brass. Check a new window in every published language at 1280×800 and 800×600.

### Tips and messages

Controller tips stand in the middle of the free wood, half way from the fields to the quick slots, and every sign of a button in them has the same height, which grows with the letters. On a button and inside a tip the sign of a button keeps its size when the words beside it give way; the sign before a tip may come down to 28 units. A message appears to the left of the quick slots and does not move them. When enlarged letters or a long message do not leave room, the message takes the free wood and the tips stand above the window. They stand there as well while a lesson lies on that wood, and a menu of an item opens above them. The cards then end above the lesson, which may ask for a button that stands there, and what stands over the player's field closes up, so that no less of its last row is in sight than in the former window. The lesson takes a wider box only over the worn figure and only where that saves a line. In a row of companions above the window the names then give way to the portraits. In a trade the tips name Y as Buy or Sell, depending on whose item has the focus.

### The world behind

The world stays in view behind the window and does not answer to the pointer. The bars of the game are not drawn under a window. Where the window of 2001 would show beside the case, the plain backdrop is drawn instead.

### Missing pictures

Without game-board.png or game-pieces.png the window has its former look. tests/game_windows draws both looks at several sizes of screen and letters and compares them. It fails when the painted window lacks a control, a mark, a portrait or a word, has a smaller one or smaller letters, cuts a text that could be read before, touches its brass, leaves its case, or cannot be clicked where it is seen.

## Slips

What pops up or only tells something lies on a slip: thin dark wood, one thread of brass 1.5 pixels wide at 1920 × 1080, a small shade. What holds buttons and gauges keeps the brass rail and the steel corners. hud_slip in modern_slip.inc draws it at any size: the corners keep their shape, the straight parts repeat. hud_slip_line draws the line between two rows of a menu. Without game-slip.png the former box is drawn.

A hint is as high as its lines, whatever letters they have, with 14 units beside the text. Its letters and the length at which it takes a second line are those of the former hint. The tracked quest never lies on a hint, and no hint covers its words. The hint of the clock or of the rest key comes closer to its control, and with large letters it may cover the empty margin of the quest. That of a plate takes one more line, that of a spell moves to the left. hud_tip draws one of several lines in the same way: what a plate says about a member of the party, the name of a quick slot, and the whole text of a label that was cut. A long message of the game and the card of a thing under the pointer that is too long for the window of the bottom panel lie on slips as well, each as large and at the same place as before. They keep the margins of their former boxes, because several lines need more air than one. The strip of a lesson has the margins of a short hint and stands where it did. It is as high as its lines, but never lower than the key that skips it needs, which is a button of the game windows.

Whoever lies under the pointer is shown in the window of the bottom panel with the frame of the fighter whose turn it is, at the same place, and with gauges in troughs of the same brass: red for health, blue for fatigue, green for poison. A trough is cut to its length. Where large letters leave a bar less than 13 units, the former bar is drawn, because the brass has no room.

The orders of a companion are a menu on a slip. A row is 33.6 units high and reaches from line to line, so that no place between two of them is without an answer; under the pointer it turns red. An order that cannot be given stays in its place and is dim.

A question over the world has the rail and the steel corners, because it holds buttons. draw_world_question draws it: 583 units wide, its title, its words, two buttons of 50 units, and with a controller the tips for both below them, over a veil of 150 of 255. The world and everything that moves on the panels stand still, and nothing below the veil answers. The harmless answer is the first one and has the glow of the focus, so Enter gives it; Escape, the back button of a controller and closing the game give it always. Only the arrows, Tab and the controller move the glow, and all of them move the same one: whoever takes over finds it where it is seen. Under the pointer an answer turns red, but that does not change what Enter does.

## Panels over the world

The top panel, the bottom panel, the plates of the party and the order of a fight are of the same walnut, steel and brass as the game windows, and use their colors and letters. modern_world_panels.inc draws the parts, and modern_world_fight.inc those of a fight; modern_top_bar.inc, modern_bottom_bar.inc, modern_party.inc and modern_combat.inc put them together. The tracked quest, the maintained spells of a fight and the price of an order only tell something and lie on slips. The look has no setting.

A conversation on "Wood" has two boards of the same wood, drawn by modern_talk.inc: what the other one says, and the answers, strapped to the bottom panel: each of the two straps of steel is bent over its rounded edge, held by one large screw above and two small ones below, and clear of the collars, the brass and the gears by 3 units. They lie where the former boxes lay and are as large. Words stand on dark glass, the face in the frame of the bottom panel, and the chosen answer has the red light of a list. The plates of the arrows stand on the wood, clear of the steel corners, with signs no smaller than on any other button; an arrow with nothing to show is dim and does not answer. On "Transparent" none of this is drawn.

The rule of the game windows holds here too: every control keeps its order and answers where it did, no smaller and with no smaller letters. Some controls moved by up to 15 units or grew on purpose. In a fight of up to five the seats are twice as wide, so each stands further to the right, and after a fight the log lies 32 units higher. tests/world_panels lists them all. The panels cover no more of the world than the former ones.

### Parts

| Part | Use |
| --- | --- |
| Panel | One picture with all its recesses, seams and shades, so that a frame of play costs few draws. |
| Round key | A brass sign on a dark steel face. A new page, item or level lights the sign. |
| Flask | Health and fatigue behind one glass. The liquid is as bright below as above, so that what is left of it is seen as well as a full flask. The surface shows only when the flask is not full. |
| Window for figures | Money and, below it, ammunition when the weapon needs some. The coins are painted. The game's own signs of the ammunition bring a black field, so only their light is added to the window. |
| Tube | Experience in ten divisions. |
| Time of day | Twenty-four hours painted on plaster, with a gilded sun at noon and a silver moon at midnight. The middle of the window is now, and 3.65 hours lie on each side, as on the strip of the original game. The shade over the moon has the eight phases of the game's own month. |
| Plate | A member of the party. Its red wood glows in the middle and dies away to the sides and below: whom the player commands. The portrait is as large as the keys beside it allow. The groove holds health above and fatigue below; poison turns health green. |
| Small key | The arrows for pages, the plus for unspent points, and the sign for staying together or apart. |

### In a fight

| Part | Use |
| --- | --- |
| Order of turns | A board with pointed ends of steel. Each fighter has a seat with a high portrait, a name and a groove for health: green for the party, red for all others. A face fills its frame. Of the square sign of a creature no more than an eighth is cut off, so that it can be told. Up to five fighters get seats of 150 units, wide enough for most names. With six or more the seats have 74 units, and ten of them stand side by side. |
| Who and whom | Red wood for the fighter whose turn it is, gold around those who may act now, two red lines around the target. |
| Points of action | One cell for each point behind one glass. Green stays, amber is what the order under the pointer would take, dark is spent. |
| Keys | They lie on one rail of brass, as long as their words, with a post between two of them. Red marks what is switched on. The key that ends the turn waits in a thread of light. |
| Log | Dark wool in a case with steel corners. The last entry is brighter than the others. After a fight the log lies 32 units higher, so that the key that opened it also closes it. |
| Price of an order | A slip with a green or red thread: it can be paid or not. |

The name of a fighter hangs below its seat. Where the maintained spells are in the way it hangs below them, and with a controller beside them, in two lines if need be, and is shortened where there is no room. It never covers the party or the spells. The price of an attack by portrait leaves room for it and does not move while the pointer goes along the seats.

### Stretching

No wood, paper or brass is drawn out by more than 1.5 times, and no piece has fewer than 1.2 pixels to a unit, as many as the case of the game windows. A long part is cut to its length, or baked in several lengths; only what is light or liquid may have any length. tests/world_panels measures every piece of world-panels.png with a grain. A slip repeats its wood instead, and is not measured.

### Edges

The two boards of the bottom panel are cut out in a quarter of a circle around the gears, and the brass let into them follows that edge at one distance. A line that runs along an edge always does.

### Light

Hover adds light to a face and leaves its size and place alone. The light falls on the face, while the hit area is the whole recess. A pressed face gets darker, an unavailable one is dim. While the focus of the controller shows, the pointer lights no key.

What the buttons of a controller do stands in one row below the top panel, drawn by modern_pad_tips.inc: the sign, then its word, without colons, dots or brackets between the two. The shade behind it has no edges, only a faint thread of brass above and below. Between the party and the tracked quest the row takes as few lines as fit, and a sign never parts from its word. Over a window it is one line, 4 units clear of the brass of its frame; over a menu it lies on the lower wood of the board. Signs are 28 units high and grow with the letters. Any other row of tips over the world or over a window uses pad_tips_shade for its ground. A hint, a lesson and a name over the world never lie on the row: hud_tip_clear puts them right below it, unless there is just room between it and their control. A lesson wide enough to meet the tracked quest stands 4 units below it. The name of what the controller is about to use stands on a slip with the same sign.

### What people say

A line over a head lies on a flat plate of its own, drawn by modern_speech.inc: dark enough to read on any ground, with one thin thread and a small tail that points at the speaker. It has no wood and no corners of steel, for it belongs to the person and not to the panels. The plate is as long as its longest row, at most 358 units of words at the usual size of letters, and keeps the four colors of the engine. Plates never lie on each other, on a panel, on the party or on the tracked quest while another place is near: the shortest is placed first, a longer one stands aside or up to 125 units higher, and only then below the speaker with its tail turned up. A plate keeps its place beside its speaker and looks for another only when it comes to cover something or to leave the screen; it glides there, also while a conversation stops the world. Its tail stays at its speaker, in a tight crowd within 30 units of the head; only beside a panel may it stand further off.

### Motion

A lit sign breathes slowly between 86% and 100% of its brightness. The sand glass has a picture for every four minutes of the hour, and two grains fall by the clock of the game. Five small bubbles rise through each flask in about half a minute. All of them stand still while a window is open. No motion delays a command.

### Magick and technology

The finish of the bottom panel, the top panel and the plates follows what the hero has learned, from −100, all technology, to 100, all magick: 50 points for every point of magick less 55 for every point of technology, divided by ten. The ground, the hour and spells do not count, or the panels would flicker on the road. From −10 to 10 the panels are as above. Beyond that wood and metal change with every point, and at 15, 30, 45, 60 and 75 something is added.

| From | Technology | Magick |
| --- | --- | --- |
| 11 | Copper and lighter brass, warm walnut | Old silver, dark violet wood |
| 15 | Lamps in the holders | Floating stones, held by thorns |
| 30 | A slot with turning wheels; copper rivets along the top panel | Three signs of the colleges, cut into the wood; vines with a little light, cut into the steel of the top panel |
| 45 | Two gauges: health at the left, fatigue at the right. The needle stands at the right when the flask is full and trembles in the red when it is nearly empty | Two balls: bright over a full flask, nearly black over an empty one |
| 60 | Copper pipes along the boards, to the lamp and the gauge; nuts at the corners of the top panel | Roots, and light that runs along them; six small balls in the top panel |
| 75 | Copper rivets around the window in the middle | Nothing new: what glows only goes on growing brighter up to 100 |

Whatever belongs to the panels only changes its wood and metal with them: the plates of the party, the small keys, and in a fight the order, the keys on their rail, the points of action, the log, the board of the maintained spells, the two boards of a conversation with their straps, and the frame and troughs of whoever lies under the pointer. What tells a state keeps its colour: the red of what is chosen, the gold around those who may act and around the key that ends the turn, the points themselves. Hints and menus that pop up keep their brass. The lower roots and pipes stay clear of the frame that a fight brings for its two keys.

Only the look changes. Keys, figures, letters, flasks and icons stay as they are. Light falls on the panel and softly on the round faces with their signs, never on a letter or an item. A lamp lights only what is there at the step the hero has reached. What stands still is laid on the sheet once, when the points change, and again when the graphics card has lost it; only what moves is drawn in each frame. The signs are taken from the icons of the installed game. Without one of the pictures of a side its panels stay plain. tests/aptitude_look compares everything that can be pressed or read.

### Missing pictures

Without world-panels.png, or without the pictures of the game windows, the former panels are drawn. Without game-slip.png alone the hints, the tracked quest, the maintained spells of a fight, the price of an order, the orders of a companion and the lessons are the former ones, only that the hint of the clock is drawn over the quest. tests/world_panels compares both looks in twenty-seven situations, at several sizes of screen and letters and in three languages. It fails when a control or a figure is missing or smaller, when a control answers in another place than before and is not on the short list of those that moved on purpose, when a hint lacks a word, when its words leave the slip, when it stands apart from its control or touches the words of the quest, when two panels overlap, when something is not drawn where it is clicked, when anything moves under the pointer, and when the painted hour is not that of the clock.

## Control states

Players need to distinguish the control they are pointing at, the one they are pressing, and an alert from the game. With a controller, show the new focus as soon as it moves.

### Idle

Each button is a walnut plaque in a brass rim with an ivory label. When the mouse is outside a dialog, all of its choices carry equal visual weight.

### Hover and focus

Under the mouse the wood reddens and the label turns vermilion. The controller’s focus lights the whole plaque and leaves a soft glow around it. An item, a row or a cell in a window of the game gets a bright line with round corners and a glow on both sides of it (game_focus). The number of a pile is drawn once more over that line. Keep the beveled edge clear of any extra rectangular outline.

### Press and release

Darken the face and lower the label by 1 unit while the mouse button is down. Keep the hit area fixed. Releasing outside it cancels the click. Disabled controls stay visually inactive.

### Game alerts

The Character Editor icon mirrors the top bar’s alert for unspent points. It returns to gold when the game clears the alert. The highlighted sector and pointer independently show the direction selected on the wheel.

## Icon directory

Start with a silhouette that reads at small sizes, then add bevels and recesses. Keep the visual cues from the top and bottom bars. The menu wheel starts at twelve o’clock and runs clockwise.

### Nine directions

| Menu | Recognition cues |
| --- | --- |
| Character Editor | A lightning bolt through a gear. Keep the zigzag distinct. |
| Log Book | An open book at an angle. Extend the ribbon past the pages. |
| Maps | An unfurled scroll for the local map and a blue globe for the world. |
| Inventory | An upright pack with a flap, top handle, and front buckle. |
| Skills | A horizontal key. Keep the bow open and the teeth pointing down. |
| Spells | Two opposing blue curls. Preserve the open space between them. |
| Schematics | A copper gear with a clear, circular opening in the center. |
| Sleep | An hourglass with two crossbars and a narrow waist. |
| Fate Points | A radiant eye. Separate the pupil from the outer contour. |

## Controller wheels

The menu and quick slot wheels share a dial. Keep each choice in the same direction every time the wheel opens so players can select it from memory.

### Geometry

The dial measures 768 units across. The nine menu sectors each span 40°. The ten quick slots each span 36°. Place their centers 244 units from the hub. Align the pointer with the middle of the selected sector.

### Reading order

The Character Editor sits at the top. The hub repeats the selected name and tells the player how to confirm. If space is tight, shorten the outer label and use the hub for the longer name.

### Interaction

Hold RB or R1 for menus, or LB or L1 for quick slots. Move the stick to select a sector and release the shoulder button to confirm. Hold LT for the alternate bar. Test cancellation and the stick’s return to center.

## Panels and lists

On a dense screen, the heading tells players where they are. Columns separate tasks. Keep the bottom row of actions stable as the contents change.

### Inventory

Place equipment around the character, items in the grid, and properties in the reading pane. When the filter changes, keep the headings and quick slots in place.

### Map

Give the map the largest uninterrupted area. Group view and zoom controls at the top and route actions at the bottom. Check markers against stone, grass, and dark interiors.

### Pagination

Keep arrows and the page counter together. Dim the unavailable direction on the first and last pages. Each settings row takes one controller navigation step, even when it contains two arrows.

## Asset production

Separate the artwork from the information that changes during play. Paint sockets, bevels, and shadows into the background. Let the engine draw names, numbers, messages, and game states.

### Files

| File | Pixels | Contents |
| --- | --- | --- |
| confirmation.png | 1472 × 864 | The frame of earlier dialogs. No window uses it now. |
| gamepad-wheel.png | 1536 × 2048 | Dial, sectors, dividers, and raised icons. |
| top-bar.png | 1370 × 92 | The former top panel, for when world-panels.png is missing. |
| bottom-bar.png | 2171 × 436 | The former bottom panel, for when world-panels.png is missing. The assembled bar is 2080 pixels wide. |
| hud-atlas.png | 1536 × 1024 | Panel and control components. |
| play-panel.png | 1536 × 1024 | Frame for in-game windows. |
| game-slip.png | 1272 × 604 | The slip: wood that can follow itself, its edge with the thread, 2 pixels to a unit. At the right its shade and the thread alone. |
| menu-scene.png | 3346 × 941 | The table behind every menu, as wide as a 32:9 screen. |
| menu-board.png, menu-board-plain.png | 720 × 941 | The wooden board with and without the logo and buttons, and what lies in front of it. |
| menu-board-shade.png | 1673 × 181 | How much light the board takes off the table, multiplied over rows 579 to 941 of menu-scene.png at half size. |
| menu-clockwork.png | 1000 × 932 | The wheels of the menu's clockwork, evenly lit, the light on them, the case, the clean dial, the gleam on its glass and a speck of dust. |
| menu-lamp.png, menu-orb.png | 1673 × 471 | What the lamp and the orb add to the table when they glow. |
| death-background.png | 1672 × 941 | The grave as a still picture, for when a picture of the moving one is missing. |
| death-sky.png | 2196 × 340 | The sky of the death screen without a leaf, as bright as between the clouds. |
| death-leaves.png | 2210 × 300 | Leaves and twigs, cut out. The branches bend them. |
| death-scene.png | 2196 × 941 | Everything that stands, cut out against the sky. |
| death-front.png | 2196 × 793 | What the mist passes behind, the seed stalks, dry leaves, and small maps that tell the engine where grass grows, how freely leaves move and what light a cloud leaves. |
| menu-board-middle.png | 880 × 941 | The middle board on its stand, behind the gun. |
| menu-board-wide.png | 1156 × 928 | The wide board. Its lower edge lies below the screen. |
| menu-board-middle-shade.png, menu-board-wide-shade.png | 1673 × 181 | Their shadows on the table, as in menu-board-shade.png. |
| menu-plaques.png | 348 × 336 | The dark and the lit plaque, and both mirrored. |
| menu-divider.png | 222 × 32 | The ornament under a title. |
| menu-logo.png | 440 × 172 | The name of the game, lifted off the main menu. |
| game-board.png | 1856 × 996 | The case of a game window, 1.2 pixels to a unit. |
| game-pieces.png | 2048 × 2152 | Everything that lies on it, 1.5 pixels to a unit, each piece with its shade. |
| world-panels.png | 2048 × 1932 | The panels over the world and everything on them, 2 pixels to a unit; only the case of the log has 1.2. |
| aptitude-technology-still.png, aptitude-magick-still.png | 2048 × 2136, 2048 × 2068 | The panels in the wood and metal of a side, and the fittings of its steps. |
| aptitude-technology-live.png, aptitude-magick-live.png | 2048 × 1012, 2048 × 1368 | What moves on them, and the light of each step. |

The menu pictures are calculated by tools/menu-scene from menu-background.png, main-menu.png and single-player.png. tools/menu-windows builds the wide boards, the plaques, the divider and the logo from the same paintings. A replacement may have any resolution with the same proportions, except menu-plaques.png and menu-divider.png, which are measured in pixels.

tools/game-windows models the case and its pieces and lights them. It also writes modern_game_pieces.inc, the places on the sheet, so the two always change together. The pictures take 25 MB of texture memory.

tools/world-panels models the panels over the world with the same materials and light, and writes modern_world_pieces.inc. The picture takes 16 MB of texture memory and replaces top-bar.png and bottom-bar.png, which take 4 MB and are then not loaded.

tools/aptitude-look draws the panels of tools/world-panels once more in the materials of magick and of technology, adds the fittings, and writes modern_aptitude_pieces.inc. It has to run again after every change of a panel. The sheet of what moves takes 8 to 11 MB of texture memory while the hero leans to its side.

The pictures of the moving death screen are calculated by tools/death-scene from death-background.png. A replacement must keep their sizes; the engine shows death-background.png if one of them is missing or does not fit, and with the software renderer. A replaced death-background.png is therefore seen only without the four, or after calculating them again, which works only for a retouched version of the same painting.

### Slicing and rotation

For a resizable frame, fix the corners and stretch the straight edges. For a wheel, rotate the sector around the hub. At fractional scales, check every seam against a light background.

### Integration

Place artwork in game/modern-ui/. Check loading, fallback rendering, and texture cleanup. Include the asset in the package manifest and the launcher’s list of allowed paths.

## Design review checklist

Inspect the full screen, then examine details at their intended size. Record the resolution, language, text scales, and input device for each test.

### Scale and text

- [ ] Review the frame at 800 × 600, 1280 × 800, and 2560 × 1440.
- [ ] Test both text settings at 75%, 100%, and 150%, then mix the sizes.
- [ ] Check accents, long names, a multiline question, and the last button.

### Input

- [ ] Hover, hold, and release on the target. Repeat and release outside it.
- [ ] Navigate both ways with a controller and back out without triggering an action.
- [ ] Compare an active alert with its cleared state. Check both in grayscale.

### Full screen

- [ ] Check corners, wood seams, numbers, and text near the frame edges.
- [ ] Visit the first and last pages. Inspect the counter and footer actions.
- [ ] Test confirmations on an isolated copy. Leave the player’s saves untouched.
