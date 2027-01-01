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

The windows that open over the world are one case of dark walnut with everything let into it. The inventory, the trade and the containers have this look; the Log Book, the bottom bar and the character sheet still have their former frames. modern_game_windows.inc draws the shared parts, and modern_inventory_window.inc the parts of these windows. The look has no setting.

A window that changes its look must cost the player nothing. Every control stays, in the same order and place, no smaller and with no smaller letters than before. What the new look has no drawing for keeps its place in it.

### Materials

Wood, brass and steel are old and have no gloss. Light comes from the upper left, and every part throws its own shade to the lower right. Edges that hands touch are worn. Items keep their own pictures and only get a shade.

| Part | Use |
| --- | --- |
| Case | The window. Its steel corners measure 37 units, nothing stands on them, and frames and controls keep 2 units away. |
| Tray | A field of cells or a list, on dark wool, with a brass rim of 4 units outside the field. |
| Well | Who the window shows: name, load, money and speed. A picture is a cell of the well and shares its rim. |
| Steel plate and cards | What is known about an item. One tall card when there is nothing to compare. |
| Counter | Figures that change, such as money and ammunition, with their signs on the wood beside them. |
| Strip | The filters. The search beside them is a dark counter to write in. An even red marks the chosen filter and ends at the brass. |
| Line | Between rows or columns, drawn by game_seam: a dark cut of one pixel and the brass at its bottom, one pixel at 1920x1080 or two between the rows of a list, each on whole pixels of the screen. A line scaled like a picture is bright in one row and gone in the next. The line under the head of a card, game_rule, stands out from it instead: its upper edge takes the light, and its brass is even, because on black every spot would show. |
| Button | Every command with a word. Red marks what is switched on. |
| Cast plate | The hand, the dice, the arrow and the sign for sorting, each with its picture alone. |
| Sign of a container | One picture for every sign that the engine has for its kinds of containers: a walnut chest for the general one, a safe, a bin, a plant, junk, a body, and a good, a neutral and an evil altar. All are modelled and stand in one light. The table container_signs in modern_inventory_window.inc gives the number of each: a kind that is not in it, and all of them without game-signs.png, have the sign of the game. |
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

### Spells, skills and schematics

These windows stand in the same case and use the same trays, wells and buttons. modern_work_windows.inc and modern_spell_window.inc draw them, and modern_game_fittings.inc lists what the inventory does not have:

| Part | Use |
| --- | --- |
| Title plate | The name of the window, engraved in brass, at the upper left corner of the wood. |
| Sign frame and skill frame | Around the sign of a spell and the picture of a skill. |
| Field, thin bars | The eight disciplines, side by side without gaps. The chosen one is lit red up to its edges, darker towards them. |
| Wide plate, square key | The two kinds of schematics, whose explanations stand on them, and the key of the wheels. |
| Slate | The drawing of a schematic. The game's own drawing lies on it. |
| Pinned paper | What a schematic makes. Dark ink 47, 35, 25, the only field with dark letters. |
| Wheels, plus and arrows | Combining, the two parts of a schematic, and turning a page. The number of the page stands between the arrows. |

- Only the darkened world lies behind the window: no bars, as nothing there answers. This holds in tactical combat too. Where the schematics do not cover the window of 2001, the plain backdrop is drawn instead.
- A row under the pointer or in the controller's focus lights up red, the same light as in a trade. The controller's ring goes around the whole row.
- Frames stay 2 units apart or more. Letters and the ring stay 4 units clear of the brass of any frame, at every size of the letters; the ring may run along a thin line between two rows. The disciplines reach to the frame of their field, and their ring lies on it.
- Wood, paper and brass are never drawn out more than one and a half times: what needs another shape gets a piece of its own.
- A window keeps its size on every page. What is missing on a page leaves its place empty, and nothing moves under the pointer.
- While the note of a lesson lies at the bottom of the screen, the case stands higher and leaves it room. The schematics are too high for a note of several lines: it lies over the row of their buttons then, as it always did for the controller, and covers none of them.
- A quick slot's name stands on the free wood under the slots, or under the case when it is too long for the wood, and covers no other slot.
- A long explanation closes up its lines first. Its letters keep the size the player chose. If it is still too long, it ends in dots, and a slip over or under it, like that of any hint, has the whole text while the pointer or the controller's focus is on it. After a press on one of the two kinds of schematics its slip waits until one comes back to it, so what one chose lies open at once. The slip of the combining wheels lies on the two kinds of schematics, and leaves free what one looks at to decide: the drawing, its description, the skills and the parts.
- What is out of reach is told in words beside the thing: not enough fatigue, a missing skill, a missing part. The reason comes first, and what the game has just said after it. The wheels are bright when they can turn, dim when something is missing, and dark without a schematic.

### Sleep, fate and amounts

modern_small_windows.inc draws these with the same parts, and with these of its own:

| Part | Use |
| --- | --- |
| Clock | The time of the game, with roman figures on old enamel, which lies in the shade of its brass ring. One picture serves every screen: where it is drawn smaller, its face is laid four times, half a pixel apart, so that its thin lines stay whole. |
| Lamp | Red glass in a brass ring: dark, or lit while a point of fate is spent on that row. |
| Minus, plus and two arrows | One less, one more, and all. Brass marks on buttons without words. |
| Box | The board of a small question, with small steel corners. |

- The rows of sleep keep their height. Over a row, a red hand turns to the hour at which the hero gets up, and the field under the clock says it in figures. Between two rows, where a click does nothing, both keep the last row, so the hand goes straight to the next. Nothing waits for the hand: a click sleeps at once, as before. Sleep until healed has no known end, so there is neither.
- The clock has no hand for the seconds: the time of the game runs eight times faster than ours.
- A chosen row of fate has a lit lamp, reddish letters and the plus of the former window in their colour. The light of the lamp is added to what it falls on, so its ring stays brass. The row under the pointer is red all over, so the two are never mistaken for each other.
- What people say in the world can be read beside the points of fate, as before: the dark lies under their words, and the window over them.
- The amount is asked in a small box with steel corners over the darkened inventory. Both keys and the number are equally high. The controller's ring goes around both keys and the number between them: left and right change it.
- The controller's tips stand on the free wood. In the narrow column beside the hours long ones stand one under the other.

### Letters, books, newspapers, telegrams and plaques

What the hero reads lies on the case instead of hanging in the air. modern_written_windows.inc draws it with pieces of its own:

| Part | Use |
| --- | --- |
| Writing pad | Old leather in a brass frame with a seam along its edge, under everything but the book. Its middle repeats as often as the width needs. |
| Sheet | Paper with worn edges and folds. A newspaper is lighter, a telegram a little warmer. |
| Holders | Four corners of leather, under which a letter is tucked. |
| Open book | Leather covers with brass corners, wider than the pages. Each half is drawn out on its own, so that corners and back keep their shape. |
| Plaque | Cast iron, cool grey and hardly scratched, in a raised frame with four brass screws. |
| Print | A border of lozenges for the telegram, and the ornament under the title of a chapter. |

- The thing has the place of the former page, or more of it, and letters of the same size. Nobody turns a page more often than before. A letter that fits shows no arrows.
- The note of a lesson covers neither rows nor buttons: while it is there, the case is lower, and what has no room stands on the next page.
- Paper is matt: no shine, only stains, folds and a darker edge. Folds are faint and lie between two rows, never through the letters.
- Titles in a newspaper are brown and stay in one column with the first line of their article, unless that costs a page. No column of a newspaper and no page of a book begins with the empty row between two paragraphs; an empty row of the text itself stays where it is.
- The name of the newspaper takes the room between the date and the price.
- Words on a plaque are raised, stand in the middle and are as large as they fit, but never larger than font 3. A long text has the size of the other papers.
- The border of a telegram lies 20 units inside the sheet, and its words 60. When these need more than one page, they take the room: 40 beside them, and 12 above and below the border.
- Turning back, closing and turning on keep their order under the page. A letter is closed at the lower right corner, as before.
- The world stays in view behind the case. When a letter is opened in the inventory and the window of 2001 would show beside the case, the plain backdrop is drawn instead.

tests/work_windows also reads each of them from the first page to the last: every word must be there, in order.

### Maps and notes

modern_map_window.inc draws the frame around the town, the world and the continent, and the note one writes on them. The maps, their marks and the way across them are drawn as before. All three have one frame; only the way out of a town takes a little of the upper row, as before.

- The two maps are halves of one strip. The lit half names the map that is open, which leaves the room of the former heading to the map: it is 70 units higher. Under the pointer the other half is lit too, but darker.
- Every other control keeps its place in the row, and the lower buttons stay where they were. The compass that shows the ways out of town is lit while they are shown, and its needle is blue. A line under a map says where the hero and the pointer are, with places wide enough for any figures, so that nothing moves with the pointer.
- An HD map that is ready says so in words. It is a button only while there is something to do.
- With letters over 125 % the buttons are 9 units higher and hold two rows. They take that from the map.
- A note is a slip of paper that points to its mark. It keeps between the sides of the map; a long one in large letters may reach over the upper or the lower row. The explanation of the route lies on the same thin slip as all others, and hides no more of the map than before.
- A map smaller than its frame lies on the cloth of a tray, as lists do.
- The two ways to place a note lie on a slip under their button, as the menu of an item, in rows 50 units high. While the explanation of the route is shown, the controller's signs hang over the window, as it takes their place.
- One writes a note on paper and its coordinates in dark fields. What one is writing in is lighter and has the cursor, which also stands in the text of the note.
- Under the note of a lesson the case gets lower from below: the map gives the room, and every button stays free.

Without game-papers.png only the maps and what one reads have their former look.

### The log book

modern_book_window.inc lays the log book on the case. The open book is that of game-papers.png, and these are its own:

| Part | Use |
| --- | --- |
| Ribbon | Red cloth in the back of the book, between the two columns. It hides no letter. |
| Star and pin | Ink outlines beside the first line of an entry. Gold fills the star of a favourite, red the pin of the quest that is followed, and a quest that cannot be followed has a pale pin. |

- Chapters, search, filters, marks and the keys for the size of the letters are all there, in the same order and no lower than before. Filters and search are a little narrower and a third higher.
- A second key closes the log book beside the two that turn the pages. The cross at the top stays.
- Letters keep their size, and the title plate is higher for large ones, as on the other windows. Only the first line of an entry ends before the marks, the others take the whole column. With large letters, on a narrow screen and in the chapters without a pin the marks stand a little in the margin, and a heading that is still too long closes its wide gaps before it takes a second row, so a page has room for at least as much as before.
- The note of a lesson covers no control: while it is there, the window and the book are lower.
- One turn of the page lets a leaf pass over the book for a quarter of a second. It has the former page in front and the new one on its back, drawn narrower as it stands up, and the page that it will cover keeps its former words until then, so nothing flashes at its first or last moment and no words are seen twice. The controls are those of the new pages from the first moment; their hints wait for the leaf. Pages that are leafed through quickly, another chapter and a jump have none.
- In a narrow book the whole of the paper is pressed together. Other pieces lose a part of their middle when they get less than half as long; across a page that would be a seam.
- The controller's tips stand on the free wood under the chapters. Up and down go along the chapters and on to the size of the letters, or along the marks of the entries and on to the filters; left and right lead from one to the other.

Without game-book.png the log book has its former look. tests/book_window reads every chapter to its last page in both and compares them.

### Without the pictures

Without game-fittings.png, or without the case, all these windows have their former look. tests/work_windows compares both, as tests/game_windows does, measures the distances to the brass, and follows every press of the direction pad. For the schematics it has a table of where each press should lead.

## Slips

What pops up or only tells something lies on a slip: thin dark wood, one thread of brass 1.5 pixels wide at 1920 × 1080, a small shade. What holds buttons and gauges keeps the brass rail and the steel corners. hud_slip in modern_slip.inc draws it at any size: the corners keep their shape, the straight parts repeat. hud_slip_line draws the line between two rows of a menu. Without game-slip.png the former box is drawn.

A hint is as high as its lines, whatever letters they have, with 14 units beside the text. Its letters and the length at which it takes a second line are those of the former hint.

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
| top-bar.png | 1370 × 92 | Sockets for menu buttons and the clock. |
| bottom-bar.png | 2171 × 436 | The assembled bar is 2080 pixels wide. |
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
| game-fittings.png | 2048 × 1340 | What the inventory does not need: for spells, skills, schematics, sleep, fate, amounts and maps, on the same scale. |
| game-book.png | 128 × 752 | The ribbon and the marks of the log book. |
| game-signs.png | 508 × 508 | The nine signs of containers, each as large as a screen of 3840 × 2160 shows it. |
| game-papers.png | 2048 × 2252 | What one reads: the book, a sheet, a plaque, the writing pad and the print, and the slip of a note, 1.2 pixels to a unit. |

The menu pictures are calculated by tools/menu-scene from menu-background.png, main-menu.png and single-player.png. tools/menu-windows builds the wide boards, the plaques, the divider and the logo from the same paintings. A replacement may have any resolution with the same proportions, except menu-plaques.png and menu-divider.png, which are measured in pixels.

tools/game-windows models the case and its pieces and lights them. It also writes modern_game_pieces.inc, the places on the sheet, so the two always change together. The pictures take 25 MB of texture memory.

tools/game-fittings makes game-fittings.png and modern_game_fittings.inc with the same materials and light. This sheet takes another 11 MB.

tools/game-papers makes game-papers.png and modern_game_papers.inc: 6.9 MB on the disk and 18.4 MB of texture memory.

tools/game-book makes game-book.png and modern_game_book.inc: 31 KB on the disk and 0.4 MB of texture memory.

tools/game-signs makes game-signs.png and modern_game_signs.inc: 521 KB on the disk and 1 MB of texture memory. It follows the light through a model of each container, which takes a graphics card about ten minutes.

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
