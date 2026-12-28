/* Xelu's Free Controller Prompts, CC0. Nicolae Berbece and Paul Paun.
 * https://thoseawesomeguys.com/prompts/ — contrast adjusted for the HUD.
 * Atlas columns follow PadMark, rows follow PadFamily at each size. */
typedef enum PadFamily { PAD_XBOX, PAD_NINTENDO, PAD_PS, PAD_FAMILIES } PadFamily;

static PadFamily pad_family(void)
{
    if (!gamepad.device) return PAD_XBOX;
    SDL_GamepadType type = SDL_GetRealGamepadType(gamepad.device);
    if (type == SDL_GAMEPAD_TYPE_UNKNOWN) type = SDL_GetGamepadType(gamepad.device);
    if (type == SDL_GAMEPAD_TYPE_PS3 || type == SDL_GAMEPAD_TYPE_PS4 || type == SDL_GAMEPAD_TYPE_PS5)
        return PAD_PS;
    if (modern_pad_detect_swap_confirm(&gamepad)) return PAD_NINTENDO;
    if (SDL_GetGamepadButtonLabel(gamepad.device, SDL_GAMEPAD_BUTTON_SOUTH) == SDL_GAMEPAD_BUTTON_LABEL_CROSS)
        return PAD_PS;
    return PAD_XBOX;
}

static int pad_button_mark(SDL_GamepadButton button)
{
    switch (button) {
    case SDL_GAMEPAD_BUTTON_SOUTH: return PAD_SOUTH;
    case SDL_GAMEPAD_BUTTON_EAST: return PAD_EAST;
    case SDL_GAMEPAD_BUTTON_WEST: return PAD_WEST;
    case SDL_GAMEPAD_BUTTON_NORTH: return PAD_NORTH;
    case SDL_GAMEPAD_BUTTON_LEFT_STICK: return PAD_L3;
    case SDL_GAMEPAD_BUTTON_RIGHT_STICK: return PAD_R3;
    case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER: return PAD_LB;
    case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER: return PAD_RB;
    case SDL_GAMEPAD_BUTTON_START: return PAD_MENU;
    case SDL_GAMEPAD_BUTTON_BACK: return PAD_VIEW;
    default: return PAD_CROSS;
    }
}

static SDL_Texture* pad_marks;

static void pad_mark_draw(int mark, SDL_FRect rect, SDL_Color tint)
{
    if (!pad_marks) return;
    /* Use the closest prefiltered artwork at the physical display size.
     * Cells are 3:2, with narrower buttons centred on transparent padding. */
    float height = rect.h * density;
    int side = height > 50 ? 64 : height > 30 ? 40 : 24;
    int top = side == 64 ? 0 : side == 40 ? 64 : 104;
    float width = side * pad_mark_aspect(mark);
    SDL_FRect src = {
        (mark + .5f) * side * 1.5f - width * .5f,
        (float)(top * PAD_FAMILIES + pad_family() * side), width, (float)side
    };
    Uint8 shade = tint.r || tint.g || tint.b ? 255 : 0;
    SDL_SetTextureColorMod(pad_marks, shade, shade, shade);
    SDL_SetTextureAlphaMod(pad_marks, tint.a);
    SDL_RenderTexture(renderer, pad_marks, &src, &rect);
}

static const char* pad_mark_text(int mark)
{
    /* UTF-8 for U+E000..U+E03F. */
    static char codes[PAD_MARK_COUNT][4];
    codes[mark][0]=(char)0xee;
    codes[mark][1]=(char)0x80;
    codes[mark][2]=(char)(0x80+mark);
    return codes[mark];
}

static const char* pad_button_text(SDL_GamepadButton button)
{
    return pad_mark_text(pad_button_mark(button));
}

/* Parse only controller hints, never arbitrary player names, notes or keys.
 * Bracketed face buttons denote actions, so A/B follow the user's swap. */
static bool pad_word_byte(unsigned char c)
{
    return (c>='A' && c<='Z') || (c>='a' && c<='z') || (c>='0' && c<='9') || c=='_';
}

static void pad_format_prompt(char* out,size_t size,const char* text)
{
    static const struct { const char* token; int mark; } names[]={
        {"LB / L1",PAD_LB},{"RB / R1",PAD_RB},
        {"[View]",PAD_VIEW},{"[Vista]",PAD_VIEW},
        {"[LB]",PAD_LB},{"[RB]",PAD_RB},{"[LT]",PAD_LT},{"[RT]",PAD_RT},
        {"[L3]",PAD_L3},{"[R3]",PAD_R3},
        {"L1",PAD_LB},{"R1",PAD_RB},{"L2",PAD_LT},{"R2",PAD_RT},
        {"LB",PAD_LB},{"RB",PAD_RB},{"LT",PAD_LT},{"RT",PAD_RT},
        {"L3",PAD_L3},{"R3",PAD_R3},{"Start",PAD_MENU},{"View",PAD_VIEW},
        {"[LS]",PAD_LS},{"[RS]",PAD_RS},{"[D-pad]",PAD_CROSS},
        {"[Up]",PAD_UP},{"[Down]",PAD_DOWN},{"[Left]",PAD_LEFT},{"[Right]",PAD_RIGHT},
        {"[Steam]",PAD_STEAM},{"[DeckX]",PAD_DECK_X},
    };
    const char* start=text;
    if(!size)return;
    while (*text) {
        size_t used=0;
        int mark=-1;
        if(text[0]=='[' && text[1] && text[2]==']') {
            if(text[1]=='A')mark=pad_button_mark(modern_pad_confirm(&gamepad));
            if(text[1]=='B')mark=pad_button_mark(modern_pad_back(&gamepad));
            if(text[1]=='X')mark=PAD_WEST;
            if(text[1]=='Y')mark=PAD_NORTH;
            if(mark>=0)used=3;
        }
        if(mark<0 && (text==start || !pad_word_byte(text[-1]))) {
            for(size_t i=0;i<SDL_arraysize(names);i++) {
                const char* token=names[i].token;
                if(*text!=*token)continue;
                size_t n=strlen(token);
                if(strncmp(text,token,n) || pad_word_byte(text[n]))continue;
                mark=names[i].mark;used=n;break;
            }
        }
        const char* piece=text;
        size_t bytes;
        if(mark>=0) {
            piece=pad_mark_text(mark);
            bytes=3;
        } else {
            const char* next=text;
            codepoint(&next);
            bytes=used=next-text;
        }
        if(bytes>=size)break;
        memcpy(out,piece,bytes);out+=bytes;size-=bytes;text+=used;
    }
    *out=0;
}
