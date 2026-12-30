/* Private MRV-996 proof: source-only, no original credits data or assets.
 * Candidate helper proposed for modern_credits.inc, not a production patch.
 * Measured glyph dimensions must come from the current native font renderer.
 */
#ifndef CREDIT_TEXT_LAYOUT_H
#define CREDIT_TEXT_LAYOUT_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <math.h>
#define CREDIT_MAX_ROWS 40
typedef struct {float x,y,w,h;} CreditRect;
typedef struct {float left,top,right,bottom,advance;} CreditGlyphBounds;
typedef struct {const char* text; int font;} CreditTextRow;
typedef struct {
  bool identity_verified;
  bool artwork_only;
  size_t count;
  const CreditTextRow* rows;
  /* Original factual group starts; bit zero is intentionally ignored. */
  uint64_t group_starts;
} CreditTextPage;
typedef bool (*CreditMeasure)(int font,const char* text,CreditGlyphBounds* b,void* context);
typedef struct {float x,y;int font;const char* text;} CreditPlacedRow;
typedef struct {size_t count;float scale;CreditPlacedRow rows[CREDIT_MAX_ROWS];} CreditLayout;
static bool credit_text_layout(const CreditTextPage* p,CreditRect panel,
    float padding,float gap,float min_scale,CreditMeasure measure,void* ctx,CreditLayout* out) {
    if(!out) return false;
    *out=(CreditLayout){0};
    if(!p||!p->identity_verified||p->artwork_only||!p->rows||!p->count
        ||p->count>CREDIT_MAX_ROWS||!measure||!isfinite(min_scale)
        ||min_scale<=0||min_scale>1||!isfinite(panel.x)||!isfinite(panel.y)
        ||!isfinite(panel.w)||!isfinite(panel.h)||!isfinite(padding)||padding<0
        ||!isfinite(gap)||gap<0) return false;
    float w=panel.w-2*padding,h=panel.h-2*padding;
    if(w<=0||h<=0) return false;
    CreditGlyphBounds b[CREDIT_MAX_ROWS];
    float width=0,height=0;
    for(size_t i=0;i<p->count;i++) {
        const CreditTextRow* r=&p->rows[i];
        if(!r->text||!*r->text||!measure(r->font,r->text,&b[i],ctx)) return false;
        CreditGlyphBounds g=b[i];
        if(!isfinite(g.left)||!isfinite(g.right)||!isfinite(g.top)
          ||!isfinite(g.bottom)||!isfinite(g.advance)||g.advance<=0
          ||g.right<=g.left||g.bottom<=g.top) return false;
        width=fmaxf(width,g.right-g.left);
        height+=g.bottom-g.top;
    }
    height+=gap*(p->count-1);
    for(size_t i=1;i<p->count;i++) if(p->group_starts&(UINT64_C(1)<<i)) height+=3*gap;
    if(!isfinite(width)||!isfinite(height)||width<=0||height<=0) return false;
    float scale=fminf(1,fminf(w/width,h/height));
    if(!isfinite(scale)||scale<min_scale) return false;
    float y=panel.y+(panel.h-height*scale)/2;
    for(size_t i=0;i<p->count;i++) {
        CreditGlyphBounds g=b[i];
        const CreditTextRow* r=&p->rows[i];
        if(i && (p->group_starts&(UINT64_C(1)<<i))) y+=3*gap*scale;
        out->rows[i]=(CreditPlacedRow){panel.x+(panel.w-(g.right-g.left)*scale)/2-g.left*scale,
           y-g.top*scale,r->font,r->text};
        y+=(g.bottom-g.top+gap)*scale;
    }
    out->scale=scale;out->count=p->count;
    return true;
}
#endif
