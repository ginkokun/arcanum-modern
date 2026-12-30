/* Exact factual credits table from two independent page reads and tie resolution.
 * Image identity from eleven actual resolved source files in two isolated runs.
 * Logo entries refer only to a verified rectangle in that same existing image.
 * Separate Renaissance roster/link deliberately not included. */
#ifndef MODERN_CREDIT_BINDINGS_H
#define MODERN_CREDIT_BINDINGS_H
#include "modern_credit_text_layout.h"
#include <string.h>
typedef struct {
    int slide;const char* resource;size_t bytes;int width,height;const char* sha256;
    const char* logo_label;CreditRect logo;const CreditTextPage* text;
} CreditBinding;

static const CreditTextRow credit_rows_01[]={
    {"Jason D. Anderson",1},
    {"Leonard Boyarsky",1},
    {"Tim Cain",1},
    {"David Bragg",1},
    {"Mark Harrison",1},
    {"Chris Jones",1},
    {"Michael McCarthy",1},
    {"Chad Moore",1},
    {"Steve Moret",1},
    {"Yong Park",1},
    {"Jesse Reynolds",1},
    {"Sharon Shellman",1},
};
static const CreditTextPage credit_text_01={true,false,12,credit_rows_01,UINT64_C(0x8)};

static const CreditTextRow credit_rows_02[]={
    {"In-House Testing and Design",2},
    {"Sissie Chang",1},
    {"Tiffany Chu",1},
    {"Scott Jacobson",1},
    {"Cynthia Komm",1},
    {"Additional Monster Animations",2},
    {"Dominick Cecere",1},
    {"Additional Character Modeling and Texturing",2},
    {"Michael Dean",1},
    {"Sound Programming",2},
    {"Kurt Dekker",1},
    {"Generated Dialog",2},
    {"Edward R. G. Mortimer",1},
};
static const CreditTextPage credit_text_02={true,false,13,credit_rows_02,UINT64_C(0xaa0)};

static const CreditTextRow credit_rows_03[]={
    {"Additional Cinematics",3},
    {"Blur Studios",3},
    {"CG Supervisor",2},
    {"Jeremy Cook",1},
    {"Producer",2},
    {"Al Shier",1},
    {"Animation Team",2},
    {"Asier Lavina Hernaez",1},
    {"Noel McGinn",1},
    {"Paul Taylor",1},
    {"Bill Zahn",1},
    {"Computer Café",3},
    {"Animation Team",2},
    {"Jeff Goldman",1},
    {"Domenic DiGiorgio",1},
    {"David Ebner",1},
    {"Akira Orikasa",1},
    {"Mike Bozulich",1},
    {"Taron Baysal",1},
    {"Steve Arguello",1},
    {"Brandon Davis",1},
    {"Trevor Harder",1},
    {"Shannon Wegner",1},
    {"Vicki Weimer",1},
};
static const CreditTextPage credit_text_03={true,false,24,credit_rows_03,UINT64_C(0x802)};

static const CreditTextRow credit_rows_04[]={
    {"Senior Vice President",2},
    {"J. Mark Hood",1},
    {"Development",3},
    {"Executive Producer",2},
    {"Mark Seibert",1},
    {"Sr. Producers",2},
    {"Don Wilkins",1},
    {"Jeff Pobst",1},
    {"Assistant Producer",2},
    {"Bernadette Pryor",1},
    {"Marketing",3},
    {"Vice President Marketing",2},
    {"Jim Veevaert",1},
    {"Director of Marketing",2},
    {"Koren Buckner",1},
    {"Product Manager",2},
    {"Charles Holtzclaw",1},
    {"Marketing Producer",2},
    {"Glenn Oliver",1},
};
static const CreditTextPage credit_text_04={true,false,19,credit_rows_04,UINT64_C(0x404)};

static const CreditTextRow credit_rows_05[]={
    {"Web Editor",2},
    {"Guy Welch",1},
    {"Marketing Info. Manager",2},
    {"Ingrid Pelzer",1},
    {"Marketing Info. Assistant",2},
    {"Jelaine Kraetsch",1},
    {"European Brand Manager",2},
    {"Michael Fuller",1},
    {"Public Relations",3},
    {"Public Relations Manager",2},
    {"Adam Kahn",1},
    {"Public Relations Coordinator",2},
    {"Kellie Hobin",1},
    {"Creative Services",2},
    {"Orlena Yeung",1},
    {"Manual Graphic Design",2},
    {"Arthur Hagman",1},
    {"Package Design",2},
    {"Azyenberg Group",1},
};
static const CreditTextPage credit_text_05={true,false,19,credit_rows_05,UINT64_C(0x100)};

static const CreditTextRow credit_rows_06[]={
    {"Music Composition and Recording",2},
    {"Ben Houge",1},
    {"Art Production",2},
    {"Ray Bornstein",1},
    {"Art and Animation",2},
    {"Jason Robertson",1},
    {"Dialogue Recording",3},
    {"Voice Directing & Casting",2},
    {"Jeff Pobst",1},
    {"Leonard Boyarsky",1},
    {"Chad Moore",1},
    {"Voice Recording Specialist",2},
    {"Mike Caviezal",1},
    {"Voices Recorded at",2},
    {"Waves Sound Recorders, LA CA.",1},
    {"Voice Recording Engineer",2},
    {"Michael Klinger",1},
    {"Voice Casting Services",2},
    {"The Voicecaster, Burbank CA",1},
    {"Voice Casting Directors",2},
    {"Huck Liggett",1},
    {"Martha Mayakis",1},
    {"LeAnne Koehnen",1},
};
static const CreditTextPage credit_text_06={true,false,23,credit_rows_06,UINT64_C(0x40)};

static const CreditTextRow credit_rows_07[]={
    {"Talent Paymaster",2},
    {"The Talent Fund, Half-Moon Bay, CA.",1},
    {"Sound Effects",2},
    {"Ben Houge",1},
    {"Post Processing",2},
    {"Ben Houge",1},
    {"Mike Caviezal",1},
    {"Audio Engineering",2},
    {"Evan Buehler",1},
    {"Cast of Characters",3},
    {"Virgil",2},
    {"Rino Romano",1},
    {"Raven",2},
    {"Tasia Valenza",1},
    {"Simeon Tor",2},
    {"Dwight Schultz",1},
    {"Silver Lady",2},
    {"Diane Pershing",1},
    {"Kan Hua, Narrator",2},
    {"Kay Kuter",1},
    {"Z'an Al'urin",2},
    {"Phillese Sampler",1},
};
static const CreditTextPage credit_text_07={true,false,22,credit_rows_07,UINT64_C(0x200)};

static const CreditTextRow credit_rows_08[]={
    {"Loghaire",2},
    {"Barry Dennen",1},
    {"Kerghan",2},
    {"Jeff Coopwood",1},
    {"Gilbert Bates",2},
    {"Nick Jameson",1},
    {"Magnus",2},
    {"Julian West",1},
    {"Arronax, Gar, Joachim, Nasrudin",2},
    {"Jim Ward",1},
    {"Franklin",2},
    {"Michael Gough",1},
    {"Torian",2},
    {"Mark Klastorin",1},
    {"M'in Gorad",2},
    {"Gisselle Loren",1},
    {"Geoffrey",2},
    {"Richard Tatum",1},
    {"Quality Assurance",3},
    {"QA Director",2},
    {"Gary Stevens",1},
};
static const CreditTextPage credit_text_08={true,false,21,credit_rows_08,UINT64_C(0x40000)};

static const CreditTextRow credit_rows_09[]={
    {"QA Supervisor",2},
    {"Ken Eaton",1},
    {"QA Leads",2},
    {"Chad Martin",1},
    {"Chris Mason",1},
    {"QA Testers",2},
    {"Aaron Contreras",1},
    {"Joe Easter",1},
    {"Sonya Faugno",1},
    {"Danny Harrison",1},
    {"Zach Hays",1},
    {"Dave Jordan",1},
    {"Rich Nelson",1},
    {"Quang Pham",1},
    {"Jon Pulling",1},
    {"Niko Simonson",1},
    {"Lester Stocker",1},
    {"Brian Wilkinson",1},
    {"Hardware Compatibility",3},
    {"Compatibility Lab Manager",2},
    {"Pat Callahan",1},
    {"Compatibility Lab Tech.",2},
    {"Sean Meichle",1},
    {"Mark Storie",1},
};
static const CreditTextPage credit_text_09={true,false,24,credit_rows_09,UINT64_C(0x40000)};

static const CreditTextRow credit_rows_10[]={
    {"Support Staff",3},
    {"Corp. Product Certification",2},
    {"Chris Slack",1},
    {"Matthew Kangas",1},
    {"Tech. Support Manager",2},
    {"Brian Moss",1},
    {"Sierra.com",3},
    {"Titan Producers",2},
    {"Ross Perez",1},
    {"Ron Daniels",1},
    {"Titan Lead Engineer",2},
    {"Erik De Bonte",1},
    {"Titan Engineers",2},
    {"Mike Nicolino",1},
    {"Lee Olds",1},
    {"Noel Wade",1},
    {"Brian Rothstein",1},
    {"Len Skiena",1},
    {"Dean Webster",1},
    {"Titan QA Lead Tester",2},
    {"Eric Harman",1},
    {"Titan QA Tester",2},
    {"David Cain",1},
};
static const CreditTextPage credit_text_10={true,false,23,credit_rows_10,UINT64_C(0x40)};

static const CreditTextRow credit_rows_11[]={
    {"ROW Producer",2},
    {"Warren Wright",1},
    {"Special Thanks",3},
    {"Hubert Joly",1},
    {"Dave Grenewetzki",1},
    {"Phillip O'Niel",1},
    {"Ralph Giuffre",1},
    {"Suki Havre",1},
    {"Brad Nelson",1},
    {"Eric Roeder",1},
    {"Nancy Rinchardt",1},
    {"Ron Crawford",1},
    {"Kelly Zmak",1},
    {"Flavie Gufflet",1},
    {"Mark Iverson",1},
    {"Christine Smith",1},
    {"Patricia Rice",1},
    {"Beth Freeman",1},
    {"Angie Raymundo",1},
    {"Arcanum Beta Testers",1},
};
static const CreditTextPage credit_text_11={true,false,20,credit_rows_11,UINT64_C(0x4)};

static const CreditBinding credit_bindings[]={
    {45,"slide\\Credits.bmp",481078,800,600,"36ebb67ee0eab03d473376ac2f64764647f670349de7b8452828aefa983500bf","TROIKA",{327,83,168,40},&credit_text_01},
    {46,"slide\\Credits2.bmp",481080,800,600,"66812d698835939ae1b89bc473a8bee94dc68f192fad5895a39a35384ab5176d",NULL,{0,0,0,0},&credit_text_02},
    {47,"slide\\Credits3.bmp",481080,800,600,"5a4691689dc05782cf188ebf54016f340542adb50d3619707711159a186eaccf",NULL,{0,0,0,0},&credit_text_03},
    {48,"slide\\Credits4.bmp",481080,800,600,"90ea84c4530ede82ee17e60fbd338b6a744557629e080dfbf17c6939c1e14ac0","SIERRA™",{331,83,164,40},&credit_text_04},
    {49,"slide\\Credits5.bmp",481080,800,600,"f847d3c1bbdef3192270e184b5c4ab9551cf6947b9c19451e61e491c7ca2ad2c","SIERRA™",{331,83,165,41},&credit_text_05},
    {50,"slide\\Credits6.bmp",481080,800,600,"5e41fa54679b7694c7b8a0f8ab80a704fa6b2955d1a38a82224715081c376c39","SIERRA™",{331,83,165,40},&credit_text_06},
    {51,"slide\\Credits7.bmp",481080,800,600,"a0234f8f7ca27d357b31d876b2e66301454d35b9c4b35067e5569a63be756997","SIERRA™",{331,83,164,41},&credit_text_07},
    {52,"slide\\Credits8.bmp",481080,800,600,"483d491fe9950f45eb7cffa5b30f3a8eab150aaddc5afad8a969f632bef9c359","SIERRA™",{331,83,164,41},&credit_text_08},
    {53,"slide\\Credits9.bmp",481080,800,600,"d25310b51add8f3c030e7816fd92ff2ed70a52ecd9ebdfded428c2dbe27b83a4","SIERRA™",{331,83,164,41},&credit_text_09},
    {54,"slide\\Credits10.bmp",481080,800,600,"a98ad60f1694cf02e8a8a2fc54263f248abb97e631bb058ccc237be521ca44c1","SIERRA™",{331,83,164,41},&credit_text_10},
    {55,"slide\\Credits11.bmp",481080,800,600,"8c2f1446390aeb390a19d38406887a43a0ba7983e8fe29272c5b56450f0c7330","SIERRA™",{332,84,163,39},&credit_text_11},
};
static const CreditBinding* credit_find_binding(int slide,const char* resource) {
    if(!resource) return NULL;
    for(size_t i=0;i<sizeof(credit_bindings)/sizeof(credit_bindings[0]);i++) {
        const CreditBinding* b=&credit_bindings[i];
        if(b->slide==slide && strcmp(b->resource,resource)==0) return b;
    }
    return NULL;
}
static bool credit_binding_matches(const CreditBinding* b,size_t bytes,int w,int h,const uint8_t digest[32]) {
    static const char hex[]="0123456789abcdef";
    if(!b || !digest || bytes!=b->bytes || w!=b->width || h!=b->height) return false;
    for(size_t i=0;i<32;i++) if(b->sha256[2*i]!=hex[digest[i]>>4] || b->sha256[2*i+1]!=hex[digest[i]&15]) return false;
    return true;
}
static bool credit_binding_logo_valid(const CreditBinding* b) {
    if(!b) return false;
    if(!b->logo_label) return true;
    CreditRect r=b->logo;
    return isfinite(r.x)&&isfinite(r.y)&&isfinite(r.w)&&isfinite(r.h)&&r.x>=0&&r.y>=0&&r.w>0&&r.h>0
        &&r.x+r.w<=b->width&&r.y+r.h<=b->height;
}
#endif
