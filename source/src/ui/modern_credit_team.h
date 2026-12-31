#ifndef MODERN_CREDIT_TEAM_H
#define MODERN_CREDIT_TEAM_H
#include "modern_credit_text_layout.h"
#define CREDIT_TEAM_URL "https://github.com/adraenor/arcanum-modern"
#include <stdio.h>
#include <string.h>
typedef enum { CL_NONE, CL_UNOFFICIAL, CL_FAITHFUL, CL_PROJECT, CL_MAINTAINER, CL_CONTRIBUTOR, CL_FOUNDATIONS, CL_AND_CONTRIBUTORS, CL_CONTRIBUTORS, CL_LOCALIZATION, CL_ES, CL_FR, CL_DE, CL_IT, CL_RU, CL_UK, CL_PL, CL_CZ, CL_ORIGINAL, CL_OFFICIAL_TEAM, CL_OFFICIAL_VOICE, CL_OFFICIAL, CL_UAP_ADAPT, CL_RENAISSANCE, CL_DONOR, CL_PARTICIPANT, CL_AND_TEAM, CL_ORIGINAL_ARCANUM, CL_OTHER, CL_JA } CreditLabel;
typedef enum { CREDIT_TEAM, CREDIT_LOCALIZATIONS } CreditExtraPage;
typedef const char* (*CreditLabelText)(CreditLabel label,bool localized);
typedef struct {CreditLabel label; const char* value; CreditLabel tail; int font; float x,y,w,h; bool gold;} CreditTeamRow;
static const CreditTeamRow credit_team_rows[]={
    {CL_UNOFFICIAL,"",CL_NONE,1,533,159,990,32,false},
    {CL_FAITHFUL,"",CL_NONE,1,533,195,990,29,false},
    {CL_PROJECT,"",CL_NONE,CREDIT_SECTION_FONT,533,239,990,32,true},
    {CL_MAINTAINER,"Adraenor",CL_NONE,1,533,278,990,28,false},
    {CL_CONTRIBUTOR,"Ilya Nechay (ginkokun)",CL_NONE,1,533,308,990,28,false},
    {CL_FOUNDATIONS,"",CL_NONE,CREDIT_SECTION_FONT,273,359,500,34,true},
    {CL_NONE,"Arcanum Community Edition — Alex Batalov",CL_AND_CONTRIBUTORS,1,273,401,500,28,false},
    {CL_NONE,"Unofficial Arcanum Patch — Drog Black Tooth",CL_NONE,1,273,435,500,28,false},
    {CL_NONE,"UAP Hotfixes — Dergash",CL_NONE,1,273,469,500,28,false},
    {CL_NONE,"Arcanum Improved Descriptions — SCARaw",CL_AND_CONTRIBUTORS,1,273,503,500,28,false},
    {CL_CONTRIBUTORS,"",CL_NONE,CREDIT_SECTION_FONT,793,359,500,34,true},
    {CL_NONE,"javicacheiro · xojltoh · hwang207",CL_NONE,1,793,407,500,32,false},
    {CL_NONE,"7guest · Arrjik · petrepatrasc",CL_NONE,1,793,446,500,32,false},
    {CL_NONE,"OliverCooperMirror · Seldon24",CL_NONE,1,793,485,500,25,false},
    {CL_NONE,"LazarusHimself",CL_NONE,1,793,512,500,25,false},
    {CL_ORIGINAL_ARCANUM,"Troika Games · Sierra",CL_NONE,1,533,561,990,30,false},
    {CL_NONE,"github.com/adraenor/arcanum-modern",CL_NONE,1,533,602,990,30,true},
    {CL_OTHER,"",CL_NONE,CREDIT_ROLE_FONT,533,646,990,30,false},
};
static const CreditTeamRow credit_localization_rows[]={
    {CL_LOCALIZATION,"",CL_NONE,CREDIT_SECTION_FONT,533,26,990,40,true},
    {CL_ES,"",CL_NONE,CREDIT_ROLE_FONT,273,96,500,27,true},
    {CL_ORIGINAL,"Clan DLAN",CL_NONE,1,273,130,500,25,false},
    {CL_NONE,"UAP 091225: L@Zar0",CL_NONE,1,273,157,500,25,false},
    {CL_RENAISSANCE,"Adraenor",CL_NONE,1,273,184,500,25,false},
    {CL_FR,"",CL_NONE,CREDIT_ROLE_FONT,273,233,500,27,true},
    {CL_OFFICIAL_TEAM,"",CL_NONE,1,273,267,500,25,false},
    {CL_PARTICIPANT,"Philippe Tessier",CL_NONE,1,273,294,500,25,false},
    {CL_RENAISSANCE,"Adraenor",CL_NONE,1,273,321,500,25,false},
    {CL_DE,"",CL_NONE,CREDIT_ROLE_FONT,273,370,500,27,true},
    {CL_OFFICIAL_VOICE,"",CL_NONE,1,273,404,500,25,false},
    {CL_DONOR,"Drog Black Tooth",CL_NONE,1,273,431,500,25,false},
    {CL_RENAISSANCE,"Adraenor",CL_NONE,1,273,458,500,25,false},
    {CL_IT,"",CL_NONE,CREDIT_ROLE_FONT,273,507,500,27,true},
    {CL_ORIGINAL,"Tommaso (Sololuminoso)",CL_NONE,1,273,541,500,25,false},
    {CL_RENAISSANCE,"Michele (MicheleLopsDev)",CL_NONE,1,273,568,500,25,false},
    {CL_JA,"",CL_NONE,CREDIT_ROLE_FONT,273,612,500,27,true},
    {CL_ORIGINAL,"higesho",CL_NONE,1,273,646,500,25,false},
    {CL_RENAISSANCE,"Adraenor",CL_AND_CONTRIBUTORS,1,273,673,500,25,false},
    {CL_RU,"",CL_NONE,CREDIT_ROLE_FONT,793,96,500,27,true},
    {CL_NONE,"Grand Fix: Double G / Gentle_Giant, eml78",CL_NONE,1,793,130,500,25,false},
    {CL_NONE,"Mini Fix: Thorn",CL_NONE,1,793,157,500,25,false},
    {CL_RENAISSANCE,"Ilya Nechay (ginkokun)",CL_NONE,1,793,184,500,25,false},
    {CL_UK,"",CL_NONE,CREDIT_ROLE_FONT,793,233,500,27,true},
    {CL_ORIGINAL,"Artem Sylchuk (lu4nik)",CL_NONE,1,793,267,500,25,false},
    {CL_RENAISSANCE,"Ilya Nechay (ginkokun)",CL_NONE,1,793,294,500,25,false},
    {CL_PL,"",CL_NONE,CREDIT_ROLE_FONT,793,370,500,27,true},
    {CL_OFFICIAL,"Play-It",CL_NONE,1,793,404,500,25,false},
    {CL_UAP_ADAPT,"Eselter",CL_NONE,1,793,431,500,25,false},
    {CL_RENAISSANCE,"Ilya Nechay (ginkokun)",CL_NONE,1,793,458,500,25,false},
    {CL_CZ,"",CL_NONE,CREDIT_ROLE_FONT,793,507,500,27,true},
    {CL_ORIGINAL,"Birdman",CL_AND_TEAM,1,793,541,500,25,false},
    {CL_UAP_ADAPT,"DDTerr",CL_NONE,1,793,568,500,25,false},
    {CL_RENAISSANCE,"Ilya Nechay (ginkokun)",CL_NONE,1,793,595,500,25,false},
};
#define CREDIT_TEAM_MAX_ROWS 40
#define CREDIT_TEAM_LINE_BYTES 1024
typedef struct {CreditPlacedRow row; float scale; CreditRect ink; bool gold;} CreditTeamPlaced;
typedef struct {CreditRect panel, logo_src, logo_dst, link, divider; size_t count;
    char text[CREDIT_TEAM_MAX_ROWS][CREDIT_TEAM_LINE_BYTES];
    CreditTeamPlaced rows[CREDIT_TEAM_MAX_ROWS];} CreditTeamLayout;
/* Keep label translation separate from the factual immutable names. Do not
 * interpret a translation as a printf format or allow an overlong line to
 * silently truncate. Fallback to English is page-atomic. */
static bool credit_team_line(const CreditTeamRow* row,CreditLabelText label,bool localized,char* out,size_t cap)
{
    const char* head=label(row->label,localized);
    const char* tail=label(row->tail,localized);
    if(!head || !tail) return false;
    int n=snprintf(out,cap,"%s%s%s%s%s",head,*head && *row->value?": ":"",row->value,*tail?" ":"",tail);
    return n>0 && (size_t)n<cap;
}
static bool credit_team_layout_in_panel(CreditExtraPage page,CreditRect panel,
    CreditLabelText label,bool localized,CreditMeasure measure,void* context,CreditTeamLayout* out)
{
    if(!out) return false;
    *out=(CreditTeamLayout){0};
    if(!measure || !label || !isfinite(panel.x) || !isfinite(panel.y)
        || !isfinite(panel.w) || !isfinite(panel.h) || panel.w<=0 || panel.h<=0
        || (page!=CREDIT_TEAM && page!=CREDIT_LOCALIZATIONS)) return false;
    const CreditTeamRow* rows=page==CREDIT_TEAM?credit_team_rows:credit_localization_rows;
    size_t count=page==CREDIT_TEAM?sizeof(credit_team_rows)/sizeof(*rows):sizeof(credit_localization_rows)/sizeof(*rows);
    if(count>CREDIT_TEAM_MAX_ROWS)return false;
    float pw=panel.w,ph=panel.h;
    float unit=fminf(pw/1066,ph/711), x=panel.x+(pw-1066*unit)/2,y=panel.y+(ph-711*unit)/2;
    if(page==CREDIT_TEAM){
        out->logo_src=(CreditRect){624,147,427,174};
        out->logo_dst=(CreditRect){x+369*unit,y+20*unit,328*unit,328*174.0f/427*unit};
        if(out->logo_dst.y+out->logo_dst.h>y+159*unit) return false;
        out->divider=(CreditRect){x+532*unit,y+359*unit,2*unit,176*unit};
    } else {
        out->divider=(CreditRect){x+532*unit,y+96*unit,2*unit,602*unit};
    }
    for(size_t i=0;i<count;i++){
        const CreditTeamRow* row=&rows[i]; CreditGlyphBounds b;
        if(!credit_team_line(row,label,localized,out->text[i],sizeof(out->text[i]))
            || !measure(row->font,out->text[i],&b,context))return false;
        float w=b.right-b.left,h=b.bottom-b.top;
        if(!isfinite(w)||!isfinite(h)||w<=0||h<=0)return false;
        float scale=fminf(1,fminf(row->w*unit/w,row->h*unit/h));
        /* Do not turn a long or broken translation into microscopic text. */
        if(!isfinite(scale)||scale<.35f)return false;
        CreditRect ink={x+row->x*unit-w*scale/2, y+row->y*unit+(row->h*unit-h*scale)/2,w*scale,h*scale};
        if(ink.x<panel.x||ink.y<panel.y||ink.x+ink.w>panel.x+panel.w||ink.y+ink.h>panel.y+panel.h)return false;
        for(size_t j=0;j<i;j++){
            CreditRect a=out->rows[j].ink;
            if(ink.x<a.x+a.w && a.x<ink.x+ink.w && ink.y<a.y+a.h && a.y<ink.y+ink.h)return false;
        }
        out->rows[i]=(CreditTeamPlaced){{ink.x-b.left*scale,ink.y-b.top*scale,row->font,out->text[i]},scale,ink,row->gold};
    }
    out->panel=panel; out->count=count;
    if(page==CREDIT_TEAM)out->link=out->rows[count-2].ink;
    return true;
}
static bool credit_team_layout(CreditExtraPage page,float canvas_w,float canvas_h,
    CreditLabelText label,bool localized,CreditMeasure measure,void* context,CreditTeamLayout* out)
{
    if(!isfinite(canvas_w)||!isfinite(canvas_h) || canvas_w<900 || canvas_h<600) return false;
    float pw=fminf(canvas_w-32,1200), ph=canvas_h-196;
    return credit_team_layout_in_panel(page,(CreditRect){(canvas_w-pw)/2,81,pw,ph},
        label,localized,measure,context,out);
}
static bool credit_team_layout_in_panel_fallback(CreditExtraPage page,CreditRect panel,
    CreditLabelText label,CreditMeasure measure,void* context,CreditTeamLayout* out)
{
    return credit_team_layout_in_panel(page,panel,label,true,measure,context,out)
        || credit_team_layout_in_panel(page,panel,label,false,measure,context,out);
}
static bool credit_team_layout_fallback(CreditExtraPage page,float canvas_w,float canvas_h,
    CreditLabelText label,CreditMeasure measure,void* context,CreditTeamLayout* out)
{
    return credit_team_layout(page,canvas_w,canvas_h,label,true,measure,context,out)
        || credit_team_layout(page,canvas_w,canvas_h,label,false,measure,context,out);
}
#endif
