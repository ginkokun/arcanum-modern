#ifndef ARCANUM_GAME_SCRIPT_INTERNAL_H_
#define ARCANUM_GAME_SCRIPT_INTERNAL_H_

#include "game/script.h"

/* A successful lock must be paired with an unlock of the same script. */
ScriptFile* script_lock(int script_id);
void script_unlock(int script_id);

#endif
