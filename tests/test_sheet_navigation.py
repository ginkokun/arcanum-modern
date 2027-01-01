#!/usr/bin/env python3
"""Check the real sheet action routing across independent attributes and tabs."""
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'source/src/ui/modern_ui.c').read_text()
sheet = (root / 'source/src/ui/modern_sheet.inc').read_text()
a = source.index('        if(action>=651 && action<=654)')
b = source.index('\n    }\n    return false;', a)
actions = source[a:b]
a = sheet.index('typedef struct SheetDetail {')
b = sheet.index('\nstatic void sheet_value(', a)
select = sheet[a:b]
a = sheet.index('static void sheet_stat_control(')
stat_control = sheet[a:sheet.index('\n}', a)]
# The controller draws its own focus frame. The stat row never needs an underline.
assert 'rule(' not in stat_control
a = stat_control.index('    sheet_hover_detail(row,')
stat_feedback = stat_control[a:stat_control.index('    char number[', a)]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
typedef uint64_t Uint64;
#include <stdio.h>
typedef struct {float x,y,w,h;} SDL_FRect;
static struct {bool active;} gamepad;
static float mouse_x,mouse_y;
static bool inside(SDL_FRect r,float x,float y){return x>=r.x && x<r.x+r.w && y>=r.y && y<r.y+r.h;}
static int sheet_category=1,sheet_page,sheet_selected,description_scroll,sheet_scheme_page;
static int scheme_choice=-1;
static int modern_charedit_scheme_count(void){return 19;}
static void modern_charedit_scheme_select(int index){scheme_choice=index;}
static void sheet_scheme_focus(void){sheet_scheme_page=1;}
static int sheet_detail_category=1,sheet_detail_index,sheet_degree=-1;
static char message_text[2];
static int changed_category=-1,changed_index=-1,changed_direction;
static void modern_charedit_adjust(int category,int index,int direction) {
    changed_category=category;changed_index=index;changed_direction=direction;
}
''' + select + r'''
static void sheet_adjust_selected(int category,int index,int direction) {
    sheet_select_detail(category,index);
    modern_charedit_adjust(category,index,direction);
}
static bool action(int action){
''' + actions + r'''
return false;
}
static void expect_adjust(int button,int category,int index,int direction) {
    changed_category=changed_index=-1;
    assert(action(button));
    assert(changed_category==category && changed_index==index && changed_direction==direction);
}
static void draw_stat(SDL_FRect row,int index) {
''' + stat_feedback + r'''
}
static void check_hover(void) {
    SDL_FRect row={10,10,110,35};
    action(653);action(675);action(680);
    mouse_x=50;mouse_y=20;
    for(int i=0;i<10;i++){
        draw_stat(row,i);
        SheetDetail d=sheet_footer_detail();
        assert(d.category==0 && d.index==i && d.degree==-1);
        assert(sheet_selected==15 && sheet_degree==4 && description_scroll==0);
        description_scroll=3;
        draw_stat(row,i);
        assert(description_scroll==3);
    }
    mouse_x=250;draw_stat(row,2);
    assert(sheet_footer_detail().index==9 && description_scroll==3);
    mouse_x=50;sheet_hover_detail(row,3,15,2);
    assert(sheet_footer_detail().degree==2 && sheet_degree==4 && !description_scroll);
    gamepad.active=true;draw_stat(row,0);
    SheetDetail d=sheet_footer_detail();
    assert(d.category==3 && d.index==15 && d.degree==4);
    action(692);draw_stat(row,0);draw_stat(row,2);
    assert(sheet_footer_detail().index==2);
    gamepad.active=false;draw_stat(row,1);
    assert(sheet_footer_detail().index==1);
    action(651);assert(sheet_footer_detail().category==1);
}
int main(void) {
    check_hover();
    /* Attribute controls remain attributes even with the magic tab selected. */
    action(653); action(675); /* Last of sixteen colleges. */
    assert(sheet_selected==15 && sheet_detail_category==3);
    expect_adjust(625,0,2,1); /* Strength, not a magic purchase. */
    expect_adjust(624,0,2,-1);
    assert(sheet_selected==15 && sheet_category==3);
    expect_adjust(641,3,15,1);expect_adjust(640,3,15,-1);
    action(680);assert(sheet_degree==4 && sheet_detail_index==15);
    /* Fatigue and all remaining attributes have independent increment pairs. */
    expect_adjust(621,0,0,1);expect_adjust(623,0,1,1);expect_adjust(639,0,9,1);
    /* Last technology discipline and seventh schematic stay addressable. */
    action(652);action(667);action(682);
    assert(sheet_detail_category==2 && sheet_detail_index==7 && sheet_degree==6);
    expect_adjust(641,2,7,1);assert(sheet_degree==-1);
    /* Technical skills are distinct from technological disciplines. */
    action(651);action(687);action(663);
    assert(sheet_selected==15 && sheet_detail_category==1);
    expect_adjust(607,1,15,1);expect_adjust(606,1,15,-1);
    action(685);expect_adjust(603,1,5,1); /* Pickpocket. */
    action(686);expect_adjust(605,1,10,1); /* Heal, social group. */
    description_scroll=12;action(690);
    assert(sheet_detail_category==0 && sheet_detail_index==0 && description_scroll==0);
    action(653);assert(sheet_selected==0 && sheet_detail_category==3 && sheet_degree==-1);
    action(654);assert(sheet_category==4&&sheet_scheme_page==1);
    action(656);action(656);assert(sheet_scheme_page==2);
    action(662);assert(scheme_choice==18);
    action(655);action(655);action(655);assert(sheet_scheme_page==0);
    action(660);assert(scheme_choice==0);
    action(651);action(656);assert(sheet_scheme_page==0&&scheme_choice==0);
    puts("PASS: hover, controller selection, scrolling, independent attribute edits, all skill groups, last college/discipline, recipe selection and detail reset");
}
'''
with tempfile.TemporaryDirectory(prefix='arcanum-sheet-routing-') as folder:
    path=Path(folder)/'test.c';exe=Path(folder)/'test';path.write_text(code)
    subprocess.run([*shlex.split(os.environ.get('CC','cc')),'-std=c17','-Wall','-Wextra','-Werror',str(path),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
