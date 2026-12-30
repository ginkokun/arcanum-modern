/* Each controller prompt has its own English narration. Bracketed face
 * buttons are visual cues and are omitted from the recording script. */
static const char* tutorial_pad_line(enum TutorialStep step,const char** voice)
{
    switch(step){
    case TUTORIAL_HELLO:
        *voice="TUTORIAL_PAD_HELLO";
        return tr("Bienvenue dans Arcanum Renaissance. Déplacez-vous avec [LS] et pointez avec [RS]. Validez avec [A] et revenez avec [B]. Appuyez sur [View] pour passer les étapes facultatives.",
                  "Welcome to Arcanum Renaissance. Move with [LS] and point with [RS]. Confirm with [A] and go back with [B]. Press [View] to skip optional lessons.");
    case TUTORIAL_GUIDE:
        *voice="TUTORIAL_PAD_GUIDE";
        return tr("Placez-vous face au garde et parlez-lui [A]. Choisissez une réponse avec [D-pad] et validez [A] pour le recruter.",
                  "Face the guard and interact [A]. Choose a reply with [D-pad] and confirm [A] to invite him along.");
    case TUTORIAL_MOVE:
        *voice="TUTORIAL_PAD_MOVE";
        return tr("Inclinez [LS] pour marcher avec le garde, à fond pour courir. Son portrait indique sa vie et sa fatigue.",
                  "Tilt [LS] to walk with the guard. Push it all the way to run. His portrait shows his health and fatigue.");
    case TUTORIAL_CAMERA:
        *voice="TUTORIAL_PAD_CAMERA";
        return tr("Zoomez avec [RT] et dézoomez avec [LT].",
                  "Zoom in with [RT] and out with [LT].");
    case TUTORIAL_BAG:
        *voice="TUTORIAL_PAD_BAG";
        return tr("Appuyez [Down] pour ouvrir l’inventaire. Parcourez les objets avec [D-pad].",
                  "Press [Down] to open your inventory. Use [D-pad] to move between items.");
    case TUTORIAL_SEARCH:
        *voice="TUTORIAL_PAD_SEARCH";
        return tr("Sélectionnez la recherche [A]. Sur Steam Deck, appuyez sur [Steam] + [DeckX] pour écrire. Effacez ensuite la recherche.",
                  "Select the search box [A]. On Steam Deck, press [Steam] + [DeckX] together to type. Clear the search afterwards.");
    case TUTORIAL_FILTER:
        *voice="TUTORIAL_PAD_FILTER";
        return tr("Pointez sur Armes avec [RS] et validez [A] pour filtrer le sac.",
                  "Point at Weapons with [RS] and confirm [A] to filter your pack.");
    case TUTORIAL_DETAILS:
        *voice="TUTORIAL_PAD_DETAILS";
        return tr("Sélectionnez Tous [A], puis pointez sur un objet avec [RS] pour lire sa fiche.",
                  "Select All [A], then point at an item with [RS] to read its details.");
    case TUTORIAL_COMPARE:
        *voice="TUTORIAL_PAD_COMPARE";
        return tr("Une fois Comparer l’équipement activé [A], pointez sur l’épée du garde pour la comparer à votre arme.",
                  "With Compare equipment enabled [A], point at the guard’s sword to compare it with your weapon.");
    case TUTORIAL_EQUIP:
        *voice="TUTORIAL_PAD_EQUIP";
        return tr("Sélectionnez une arme ou une armure dans le sac. Équipez-la avec le bouton du haut [Y].",
                  "Select a weapon or armour in your pack. Use the top face button [Y] to equip it.");
    case TUTORIAL_TRANSFER:
        *voice="TUTORIAL_PAD_TRANSFER";
        return tr("Sélectionnez les pièces d’or et ouvrez leur menu avec le bouton de gauche [X]. Sous « Envoyer à », choisissez le garde [A]. Réglez la quantité et validez [A].",
                  "Highlight the gold coins and open the item menu with the left face button [X]. Under Send to, select the guard [A]. Set the amount and confirm [A].");
    case TUTORIAL_HOTBAR:
        *voice="TUTORIAL_PAD_HOTBAR";
        return tr("Sélectionnez la potion et ouvrez son menu [X]. Choisissez Affecter un raccourci [A], puis validez la première case [A].",
                  "Highlight the potion and open its menu [X]. Choose Assign quick slot [A], then confirm the first slot [A].");
    case TUTORIAL_BANK:
        *voice="TUTORIAL_PAD_BANK";
        return tr("Fermez le sac [B]. Maintenez [LB] puis appuyez sur [LT] pour voir la deuxième série de raccourcis.",
                  "Close your pack [B]. Hold [LB], then squeeze [LT] to see the second set of quick slots.");
    case TUTORIAL_DETACH:
        *voice="TUTORIAL_PAD_DETACH";
        return tr("Pointez sur le petit lien du portrait du garde avec [RS] et validez [A] pour le détacher.",
                  "Point at the small link on the guard’s portrait with [RS] and confirm [A] to detach him.");
    case TUTORIAL_POSITION:
        *voice="TUTORIAL_PAD_POSITION";
        return tr("Appuyez sur L3 pour contrôler le garde, puis déplacez-le vers la cheminée avec [LS].",
                  "Press L3 to switch to the guard, then move him towards the fireplace with [LS].");
    case TUTORIAL_REGROUP:
        *voice="TUTORIAL_PAD_REGROUP";
        return tr("Sélectionnez de nouveau le lien du portrait [A] pour que le garde vous suive.",
                  "Select the link on the portrait again [A] so the guard follows you.");
    case TUTORIAL_MAP:
        *voice="TUTORIAL_PAD_MAP";
        return tr("Appuyez [Right] pour ouvrir la carte de l’île.",
                  "Press [Right] to open the island map.");
    case TUTORIAL_ZOOM:
        *voice="TUTORIAL_PAD_ZOOM";
        return tr("Zoomez sur la carte avec [LT] / [RT]. Déplacez la carte avec [LS] et le pointeur avec [RS].",
                  "Use [LT] / [RT] to zoom on the map. Pan with [LS] and point with [RS].");
    case TUTORIAL_NOTE:
        *voice="TUTORIAL_PAD_NOTE";
        return tr("Choisissez Note puis Par clic. Marquez la maison [A]. Nommez la note au clavier virtuel et enregistrez-la.",
                  "Choose Note, then By click. Mark the house [A]. Use the on-screen keyboard to name the note and save it.");
    case TUTORIAL_JOURNAL:
        *voice="TUTORIAL_PAD_JOURNAL";
        return tr("Fermez la carte [B]. Appuyez [Up] pour ouvrir le journal.",
                  "Close the map [B]. Press [Up] to open the journal.");
    case TUTORIAL_JOURNAL_FILTER:
        *voice="TUTORIAL_PAD_JOURNAL_FILTER";
        return tr("Ouvrez Quêtes [A]. Pointez sur En cours avec [RS] et validez [A] pour filtrer la liste.",
                  "Open Quests [A]. Point at In progress with [RS] and confirm [A] to filter the list.");
    case TUTORIAL_TRACK:
        *voice="TUTORIAL_PAD_TRACK";
        return tr("Affichez toutes les quêtes. Sélectionnez celle des loups, ajoutez une étoile [A] puis épinglez-la [A] pour la suivre à l’écran.",
                  "Show all quests. Select the wolf quest, mark it with a star [A] and pin it [A] to track it on screen.");
    case TUTORIAL_SHEET:
        *voice="TUTORIAL_PAD_SHEET";
        return tr("Fermez le journal [B]. Appuyez [Left] pour ouvrir la fiche. Changez de section avec [LB] / [RB].",
                  "Close the journal [B]. Press [Left] to open your character sheet. Switch sections with [LB] / [RB].");
    case TUTORIAL_PORTRAIT:
        *voice="TUTORIAL_PAD_PORTRAIT";
        return tr("Sélectionnez votre portrait [A] pour voir les visages disponibles. Revenez en arrière [B] pour garder le vôtre.",
                  "Select your portrait [A] to see the available faces. Go back [B] to keep your current portrait.");
    case TUTORIAL_SPELLS:
        *voice="TUTORIAL_PAD_SPELLS";
        return tr("Fermez la fiche [B]. Maintenez [RB], visez Magie et relâchez. Sur Agilité du Feu, ouvrez les raccourcis [X], choisissez la case 2 et validez [A].",
                  "Close your sheet [B]. Hold [RB], point at Magic and release. Highlight Agility of Fire, open quick slots [X], choose slot two and confirm [A].");
    case TUTORIAL_SKILLS:
        *voice="TUTORIAL_PAD_SKILLS";
        return tr("Revenez en arrière [B] et ouvrez Compétences avec la roue [RB]. Sur Vol à la tire, ouvrez les raccourcis [X] et validez la case 3 [A].",
                  "Go back [B] and open Skills with [RB] wheel. Highlight Pick Pocket, open quick slots [X] and confirm slot three [A].");
    case TUTORIAL_SCHEMATICS:
        *voice="TUTORIAL_PAD_SCHEMATICS";
        return tr("Fermez le panneau [B]. Maintenez [RB], pointez sur Schémas et relâchez pour voir les composants.",
                  "Close the panel [B]. Hold [RB], point at Schematics and release to see crafting components.");
    case TUTORIAL_REST:
        *voice="TUTORIAL_PAD_REST";
        return tr("Revenez en arrière [B] et choisissez Repos dans la roue [RB] pour voir les durées possibles.",
                  "Go back [B] and choose Rest from [RB] wheel to see how long you can rest.");
    case TUTORIAL_SERVICES:
        *voice="TUTORIAL_PAD_SERVICES";
        return tr("Fermez le panneau [B]. Appuyez sur Start et ouvrez les Options. Dans Graphismes, choisissez Libre ou Vue suivie sous Mode de caméra, puis revenez au jeu [B].",
                  "Close the panel [B]. Press Start and open Options. Under Graphics, set Camera mode to Free or Follow Camera, then return to the game [B].");
    case TUTORIAL_ROUTE:
        *voice="TUTORIAL_PAD_ROUTE";
        return tr("Les sorties sont ouvertes. Appuyez [Right]. Tracez une route vers l’est avec [RS] et validez [A]. Sélectionnez Suivre le chemin tracé [A].",
                  "The exits are open. Press [Right]. Mark a route east with [RS] and confirm [A]. Select Follow the plotted route [A].");
    case TUTORIAL_FIGHT:
        *voice="TUTORIAL_PAD_FIGHT";
        return tr("Allez à l’est avec [LS] pour trouver les trois loups. Entrez en combat avec le bouton du haut [Y]. Restez en tour par tour.",
                  "Move east with [LS] to find the three wolves. Use the top face button [Y] to enter combat. Stay in turn-based mode.");
    case TUTORIAL_TURN:
        *voice="TUTORIAL_PAD_TURN";
        return tr("Appuyez sur [R3] pour changer de cible. Attaquez [A] puis appuyez sur [L3] pour terminer le tour.",
                  "Click [R3] to cycle targets. Attack [A], then click [L3] to end your turn.");
    case TUTORIAL_AI:
        *voice="TUTORIAL_PAD_AI";
        return tr("Pointez sur la commande du compagnon en surbrillance avec [RS] et validez [A] pour alterner entre contrôle manuel et automatique.",
                  "Point at the highlighted companion control with [RS] and confirm [A] to switch between manual and automatic turns.");
    case TUTORIAL_LOG:
        *voice="TUTORIAL_PAD_LOG";
        return tr("Pointez sur le journal de combat avec [RS] et ouvrez-le [A] pour lire les attaques. Battez les trois loups.",
                  "Point at the combat log with [RS] and open it [A] to review attacks. Defeat all three wolves.");
    default:return NULL; /* The closing narration is shared. */
    }
}

static const char* tutorial_pad_return_line(const char** voice)
{
    *voice="TUTORIAL_PAD_RETURN";
    return tr("Appuyez sur L3 pour reprendre le contrôle de votre héros.",
              "Press L3 to switch back to your hero.");
}
