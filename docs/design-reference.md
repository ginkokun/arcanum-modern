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

The windows that open over the world are one case of dark walnut with everything let into it. All of them have this look, and so have the panels over the world. modern_game_windows.inc draws the shared parts, and modern_inventory_window.inc the parts of these windows. The look has no setting.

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
| Things for sale | In a merchant's list a picture fits its place in the row, but is not stretched beyond its own pixels, unless the player's bag beside it has it larger. One painted anew always has at least the place it had before, 60 units by 77. |
| Marks | Small castings on an item: a barred red disc for what cannot be used, an iron weight for a penalty, a gold coin with an exclamation mark for what the merchant cannot afford. Their shapes differ, not only their colors. All three are alike in size: 22 units, and 18 where the item is one cell wide or high, so that two stand side by side in one cell. |

Places for things that are not worn show a cast shape of what belongs there.

A magical thing lies in a quiet blue light and a cursed one in a dark red light, in every field of cells and on the figure. The light is the outline of the thing itself, five units wider and soft, and fades out just outside its cells. It lies under all things, so it covers no neighbour, no number and no mark, and the light under the pointer is drawn over it. It stands still. It tells what the colour of the name of the thing tells in the message window of 2001 and no more: a curse that is not known yet looks like magic. Technical and ordinary things have none, and neither have the things in the list of a merchant. The card of a thing shows the same light in its small frame, on the same brown ground for every thing, and there it ends at the brass. item_aura in modern_item_aura.inc makes it from the picture that is shown, HD or not, once for each picture and size, and needs no file.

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

### Character sheet

modern_sheet_window.inc draws the sheet of the hero, of a companion and of a hero who is being made. modern_sheet.inc still decides what it says and what each control does. tools/game-hero makes the pieces, each of them on its own, so that one can be replaced without the others.

| Part | Look |
| --- | --- |
| Lens | A brass ring with a glass that shows the world around the hero. A new hero stands before the old carved disc. |
| Names, portrait, table | Steel panels with dark fields let into the walnut. |
| Attributes | A plate for the name, an oval window for the number, a round key on each side. Life and fatigue have one dial each, with a heart and a cross. |
| Good and evil | A dial with a steel hand. |
| Magick and technology | A paper scale with a brass pointer. |
| Skills | Four panels with a glass tube of twenty ranks and brass wheels behind it. |
| Disciplines, colleges, schemes | The game's own signs in round seats, and dark fields with rows like those of spells and schematics. |
| Description | One field in brass along the foot of the window, with the way out beside it. |

- The upper part has the scale of the former sheet and grows a little with letters over 100 %. The field and the buttons under it do not: a wider field shows the same number of rows.
- A number changes at once. The liquid and the wheels follow for a moment. After that everything stands. Only the wheels of the row under the pointer, or in the focus of a controller, turn slowly.
- A long name over the wheels darkens them. A word that had to shrink is told whole under the pointer, on its own place. The hint of a control covers neither it nor its neighbours.
- Blessings are green, curses red, requirements that are not met red, and keys that cannot be pressed dark, as before.
- The controller's signs stand over the window in the game and under it while a hero is made. The direction pad goes by the places of the former sheet, in sheet_former_place, so every press leads where it led before.
- With the note of a lesson the window goes up for the mouse. For a controller the button that closes it goes to the top of the field, clear of the note. A message then lies in the field, over the note, and for that moment takes the place of the words.

Without game-hero.png the sheet has its former look. tests/sheet_window compares both.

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
| Points of action | A thermometer on a board with two pointed ends. The scale is as long as the points of a whole turn, with a mark for every point and a figure for every five; above forty points for every five and every ten. Green stays and amber is what the order under the pointer would take; a steel index stands between them, and a red band shows what is missing. Dark is spent. The scale tells what the engine will do: an attack or a spell that cannot be paid takes nothing, a walk stops where the points end. A grenade is free for the hero and takes the last two points of a companion, so the pointer says `0 AP` or `2 AP`; whoever lies on the ground first pays five points to get up, and they are part of the price. One order is not foretold yet: who runs until exhausted stops earlier. Beside it stand the price and what is left, or the price in brackets when the order is refused for another reason. For a fighter the player does not lead, the liquid is grey. |
| Target | Cast iron from a shooting gallery in a turned rim, its old paint worn and dented. The chance stands on it. What lowers the chance sits on the rim as the signs of the game, each in a round seat; a sign answers on a place of 32 by 26 units, and where two would, the nearer one does. Beside it stand the name, what is known or what hinders the order, the two gauges and the four aims as keys on one rail, whose letters share one size. With a larger text the lines stand a little further apart, and every letter and the chance are as large as in the former panel; only "100%" among five or more signs is smaller, because they need the room. At 100 % the facts and the aims have 19.3 and 19.7 units instead of 20, as drawn. When nobody is pointed at, whoever acts stands here with a framed face. |
| Keys | They lie on one rail of brass, as long as their words, with a post between two of them. Red marks what is switched on. The key that ends the turn waits in a thread of light. During turns it lies on the board of the points, and those for companions and for real time beside it. |
| Log | Dark wool in a case with steel corners. The last entry is brighter than the others. After a fight the log lies 32 units higher, so that the key that opened it also closes it. |
| Price of an order | A slip with a green or red thread: it can be paid or not. |

The name of a fighter hangs below its seat. Where the maintained spells are in the way it hangs below them, and with a controller beside them, in two lines if need be, and is shortened where there is no room. It never covers the party or the spells. The price of an attack by portrait leaves room for it and does not move while the pointer goes along the seats.

### Stretching

No wood, paper or brass is drawn out by more than 1.5 times, and no piece has fewer than 1.2 pixels to a unit, as many as the case of the game windows. A long part is cut to its length, or baked in several lengths; only what is light or liquid may have any length. tests/world_panels measures every piece of world-panels.png with a grain. A slip repeats its wood instead, and is not measured.

### Edges

The two boards of the bottom panel are cut out in a quarter of a circle around the gears, and the brass let into them follows that edge at one distance. A line that runs along an edge always does.

### Light

Hover adds light to a face and leaves its size and place alone. The light falls on the face, while the hit area is the whole recess. A pressed face gets darker, an unavailable one is dim. While the focus of the controller shows, the pointer lights no key.

What the buttons of a controller do stands in one row below the top panel, drawn by modern_pad_tips.inc: the sign, then its word, without colons, dots or brackets between the two. The shade behind it has no edges, only a faint thread of brass above and below. Between the party and the tracked quest the row takes as few lines as fit, and a sign never parts from its word. Over a window it is one line, 4 units clear of the brass of its frame; over a menu it lies on the lower wood of the board. Signs are 28 units high and grow with the letters. The character sheet has a row of its own, in which some of the words stand in brackets; when that is longer than the screen it takes this shorter form, and the letters keep their size. Any other row of tips over the world or over a window uses pad_tips_shade for its ground. A hint, a lesson and a name over the world never lie on the row: hud_tip_clear puts them right below it, unless there is just room between it and their control. A lesson wide enough to meet the tracked quest stands 4 units below it. The name of what the controller is about to use stands on a slip with the same sign.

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

Whatever belongs to the panels only changes its wood and metal with them: the plates of the party, the small keys, and in a fight the order, the keys on their rail, the points of action, the log, the board of the maintained spells, the two boards of a conversation with their straps, and the frame and troughs of whoever lies under the pointer. What tells a state keeps its colour: the red of what is chosen, the gold around those who may act and around the key that ends the turn, the points themselves. Hints and menus that pop up go with the windows. The lower roots and pipes stay clear of the frame that a fight brings for its two keys.

Only the look changes. Keys, figures, letters, flasks and icons stay as they are. Light falls on the panel and softly on the round faces with their signs, never on a letter or an item. A lamp lights only what is there at the step the hero has reached. What stands still is laid on the sheet once, when the points change, and again when the graphics card has lost it; only what moves is drawn in each frame. The signs are taken from the icons of the installed game. Without one of the pictures of a side its panels stay plain. tests/aptitude_look compares everything that can be pressed or read.

The character sheet has the finish of the one whose sheet it is: a companion's sheet shows the companion. While a hero is made it answers every choice at once.

| From | Technology | Magick |
| --- | --- | --- |
| 11 | Copper and lighter brass, warm walnut | Old silver, dark violet wood |
| 15 | A lamp behind the lower number of the scale | Blue mist behind the upper number |
| 30 | Larger steel corners with bolts | Silver corners, each with a ball |
| 45 | Rivets on the steel panel, pipes between the columns | Stems cut into the steel, roots between the columns and behind the skills, with two small balls each |
| 60 | Couplings on the pipes of the frames and of the black field; a governor over the key that closes | Roots on the frames; a large ball over that key, with three signs of the colleges on each side |
| 75 | Nuts along the edge of the case | A twisted crest at the middle of its upper and lower edge |

The governor and the large ball stand only where one key closes the sheet: not while a hero is made, and not in a lesson that needs the place. Light falls on wood, steel and frames, never on a letter, a number or a sign. On the steel it is another picture than on the frames of the skills, because those frames lie there on one page alone. tests/aptitude_sheet compares everything that can be pressed or read.

All other windows over the world have the wood and metal of the player's own hero, whoever stands on the other side of a trade or owns the bag: the inventory, trades and containers, the log book, spells, skills, schematics, maps, sleep, fate, amounts, questions, what one reads, and the slips of hints. From 30 on a large case has the corners of the sheet, six tenths as large, so that each lies whole on the steel corner it covers. Paper, maps with their notes, items, icons, signs, fields, red keys and letters stay as they are, and nothing moves. The menu and its windows, also those opened during a game, and the launcher stay plain. tests/aptitude_windows compares every window at both ends of the scale with the plain one.

While the game is drawn, the six pictures of the windows give way to copies in the wood and metal of the side, laid when the points change. The hero's copies stay. Those of a companion whose sheet was open are kept beside them for a minute, so that going from one to the other lays nothing again. Without one of the four pictures of a side everything but the panels stays plain.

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
| game-pieces.png | 2048 × 2112 | Everything that lies on it, 1.5 pixels to a unit, each piece with its shade. |
| world-panels.png | 2048 × 2520 | The panels over the world and everything on them, 2 pixels to a unit; only the case of the log has 1.2. |
| game-fittings.png | 2048 × 1340 | What the inventory does not need: for spells, skills, schematics, sleep, fate, amounts and maps, on the same scale. |
| game-hero.png | 2048 × 1920 | The character sheet: lens, dials, plates, keys, tubes and wheels, 2.32 pixels to a unit of the sheet of 800 × 400. |
| game-book.png | 128 × 752 | The ribbon and the marks of the log book. |
| game-signs.png | 508 × 508 | The nine signs of containers, each as large as a screen of 3840 × 2160 shows it. |
| game-papers.png | 2048 × 2252 | What one reads: the book, a sheet, a plaque, the writing pad and the print, and the slip of a note, 1.2 pixels to a unit. |
| aptitude-technology-still.png, aptitude-magick-still.png | 2048 × 2168, 2048 × 2144 | The panels in the wood and metal of a side, and the fittings of its steps. |
| aptitude-technology-live.png, aptitude-magick-live.png | 2048 × 1012, 2048 × 1352 | What moves on them, and the light of each step. |
| aptitude-technology-hero.png, aptitude-magick-hero.png | 2048 × 1920 | game-hero.png in the wood and metal of a side. |
| aptitude-technology-board.png, aptitude-magick-board.png | 1856 × 996 | game-board.png in the wood and metal of a side. |
| aptitude-technology-sheet.png, aptitude-magick-sheet.png | 2048 × 872, 2048 × 1900 | The fittings of the character sheet for each step, their light and what moves. |
| aptitude-technology-windows.png, aptitude-magick-windows.png | 2048 × 2160, 2048 × 2132 | The keys, frames and other wood and metal of all windows in the materials of a side. |

The menu pictures are calculated by tools/menu-scene from menu-background.png, main-menu.png and single-player.png. tools/menu-windows builds the wide boards, the plaques, the divider and the logo from the same paintings. A replacement may have any resolution with the same proportions, except menu-plaques.png and menu-divider.png, which are measured in pixels.

The launcher draws its window with menu-scene.png, menu-lamp.png, menu-orb.png, menu-board-wide.png, menu-plaques.png and menu-logo.png, so a replacement changes it too.

tools/game-windows models the case and its pieces and lights them. It also writes modern_game_pieces.inc, the places on the sheet, so the two always change together. The pictures take 25 MB of texture memory.

tools/world-panels models the panels over the world with the same materials and light, and writes modern_world_pieces.inc. The picture takes 20 MB of texture memory and replaces top-bar.png and bottom-bar.png, which take 4 MB and are then not loaded.

tools/game-fittings makes game-fittings.png and modern_game_fittings.inc with the same materials and light. This sheet takes another 11 MB.

tools/game-papers makes game-papers.png and modern_game_papers.inc: 6.9 MB on the disk and 18.4 MB of texture memory.

tools/game-hero makes game-hero.png and modern_game_hero.inc: 3.9 MB on the disk and 15.7 MB of texture memory. The carved disc is cut from character-sheet.png.

tools/game-book makes game-book.png and modern_game_book.inc: 31 KB on the disk and 0.4 MB of texture memory.

tools/game-signs makes game-signs.png and modern_game_signs.inc: 521 KB on the disk and 1 MB of texture memory. It follows the light through a model of each container, which takes a graphics card about ten minutes.

tools/aptitude-look draws the panels of tools/world-panels once more in the materials of magick and of technology, adds the fittings, and writes modern_aptitude_pieces.inc. It has to run again after every change of a panel. The sheet of what moves takes 8 to 11 MB of texture memory while the hero leans to its side.

export_sheet.py in the same folder does this for the character sheet: it draws the pieces of tools/game-hero, tools/game-windows and tools/game-fittings again and writes modern_aptitude_sheet_pieces.inc. It has to run again after every change of one of them. export_windows.py makes the pictures of the other windows the same way and writes modern_aptitude_windows_pieces.inc.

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
