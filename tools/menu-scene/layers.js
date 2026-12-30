/* Cuts the calculated table into the pictures of game/modern-ui. */
const WIDTH=3346;                // 32:9 at 941 rows; narrower screens show its middle
const AXIS=8;                    // the stand's axis is 4 px right of the middle in main-menu.png and stays there

async function start(pictures){
  bg=await load(pictures.background);mm=await load(pictures.main);
  Wb=WIDTH+AXIS;wood=makeWood();art=wholeThings();lookOfThings(art);
  caseArt=mk(WIDE,PH);caseArt.getContext("2d").drawImage(art,0,0);wheelsInit();emptyWindow();dial=makeDial();
}
function stillScene(c){          // everything behind the board, with the wheels and the hands at rest
  g=c.getContext("2d");
  wheels(0);g.save();g.translate(MX,0);g.imageSmoothingQuality="high";g.globalCompositeOperation="lighter";g.drawImage(gDeep,GB.x,GB.y,GB.w,GB.h);g.globalCompositeOperation="source-over";g.drawImage(gCv,GB.x,GB.y,GB.w,GB.h);hands(new Date(2026,0,1,10,9,36));g.drawImage(dial.glass,dial.x0,dial.y0,dial.w,dial.h);g.restore();
  const o=mk(WIDTH,PH);o.getContext("2d").drawImage(c,0,0);return o;
}
function boardShade(c){          // the light that the board takes off the table: rows 579 to 941, half size, multiplied
  const o=mk(WIDTH/2,181),x=o.getContext("2d");x.imageSmoothingQuality="high";x.fillStyle="#fff";x.fillRect(0,0,o.width,1);x.drawImage(c,0,579,WIDTH,362,0,0,o.width,181);return o;
}
async function board(picture){   // the board, its stand, and the gun in front of them
  mm=await load(picture);plaque=makePlaque();return putFront();
}
async function layers(pictures){
  await start(pictures);
  const made=makeScene(),light=glows(made),fine=GB.Z;      // the glow first: the painted hands must not shine through
  GB.Z=SCALE;wheelsInit();const atlas=clockwork();GB.Z=fine;wheelsInit();      // it needs no more points than its picture has
  return {"menu-scene.png":stillScene(made.c),"menu-board-shade.png":boardShade(made.shade),"menu-board.png":await board(pictures.main),"menu-board-plain.png":await board(pictures.plain),
    "menu-clockwork.png":atlas,...light};
}
