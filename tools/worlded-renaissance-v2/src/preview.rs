use crate::{assets::Assets, palette};
// 00557EF0 and 00557CD0 render into the client rectangle of a
// 36 x 36 DLU control. Its outer two pixels are WS_EX_CLIENTEDGE.
pub(crate) fn property_image(
    assets: &mut Assets,
    view: &crate::render::View,
    art: u32,
    w: usize,
    h: usize,
    button: bool,
) -> Vec<u32> {
    let mut pixels = vec![0x2850b4; w * h];
    if w < 9 || h < 9 {
        return pixels;
    }
    let id = if art == u32::MAX { 0x50840000 } else { art };
    if let Ok(sprite) = assets.sprite(id) {
        let scale = 0.9
            * (((w - 4) as f64 / sprite.width as f64).min((h - 4) as f64 / sprite.height as f64));
        let scale = if scale > 1. { scale.floor() } else { scale };
        let sw = (sprite.width as f64 * scale) as usize;
        let sh = (sprite.height as f64 * scale) as usize;
        let x = (w - sw) / 2;
        let y = (h - sh) / 2;
        let tint = view.art_color(id);
        let surface = uses_surface(id);
        for (dy, sy) in samples(sprite.height, sh, surface).enumerate() {
            for (dx, sx) in samples(sprite.width, sw, surface).enumerate() {
                let p = sprite.pixels[sy * sprite.width + sx];
                if p != 0 {
                    pixels[(y + dy) * w + x + dx] = tint(p);
                }
            }
        }
    }
    // A picture button adds a raised edge. The worn armor preview is static.
    let colors = [(160, 255), (105, 227), (255, 105), (227, 160)];
    frame(&mut pixels, w, h, &colors[..if button { 4 } else { 2 }]);
    pixels
}

// Static 1010 has an etched edge around the full-size image.
pub(crate) fn panel_frame(pixels: &mut [u32], w: usize, h: usize) {
    frame(pixels, w, h, &[(160, 255), (255, 160)]);
}

fn frame(pixels: &mut [u32], w: usize, h: usize, colors: &[(u32, u32)]) {
    for (i, &(light, dark)) in colors.iter().take(w.min(h) / 2).enumerate() {
        let (top, bottom) = (light * 0x010101, dark * 0x010101);
        for y in i..h - i {
            pixels[y * w + i] = top;
            pixels[y * w + w - i - 1] = bottom;
        }
        pixels[i * w + i..i * w + w - i - 1].fill(top);
        pixels[(h - i - 1) * w + i..(h - i) * w - i].fill(bottom);
    }
}

// 0051DE60 routes inventory icons and most interface art through the
// software blitter. Ordinary map sprites use cached DirectDraw surfaces.
fn uses_surface(id: u32) -> bool {
    match id >> 28 {
        5 => id & 0x80 != 0,
        6 => id & 0x3000 == 0,
        8 | 9 => false,
        _ => true,
    }
}

fn samples(source: usize, dest: usize, surface: bool) -> impl Iterator<Item = usize> {
    let span = dest.max(1);
    let offset = source / span / 2;
    let ratio = source as f32 / span as f32;
    let (mut index, mut error) = (0, 0.5_f32);
    (0..dest).map(move |i| {
        if surface {
            // 005375A0 uses Blt. The first pixel is inset by half the
            // integer reduction factor, then ties round upwards.
            return (offset + (i * source + span / 2) / span).min(source - 1);
        }
        // 0051ECB0 advances only when the running error exceeds one.
        let sample = index.min(source - 1);
        error += ratio;
        while error > 1. {
            index += 1;
            error -= 1.;
        }
        sample
    })
}

#[test]
fn property_stretch_uses_tig_pixel_boundaries() {
    assert_eq!(
        samples(4, 8, false).collect::<Vec<_>>(),
        [0, 0, 1, 1, 2, 2, 3, 3]
    );
    assert_eq!(samples(11, 4, false).collect::<Vec<_>>(), [0, 3, 5, 8]);
    assert_eq!(samples(7, 0, true).count(), 0);
    assert_eq!(samples(168, 33, uses_surface(0x40000080)).next(), Some(2));
    assert_eq!(samples(51, 40, uses_surface(0x70500040)).nth(20), Some(26));
    assert_eq!(samples(124, 45, uses_surface(0x601c1009)).next(), Some(0));
}

pub(crate) fn thumbnail(
    assets: &mut Assets,
    art: u32,
    pixels: &mut [u32],
    w: usize,
    h: usize,
) -> anyhow::Result<()> {
    anyhow::ensure!(w > 0 && h > 0, "Empty thumbnail");
    let sprite = match art >> 28 {
        0 => assets.tile(art),
        1 => palette::structure_preview(assets, art).or_else(|_| assets.sprite(art)),
        _ => assets.sprite(art),
    }
    .map_err(|error| anyhow::anyhow!("Missing art {art:#010x}. {error:#}"))?;
    fit(&sprite, pixels, w, h, Some(f64::INFINITY));
    Ok(())
}
// 00402780 doubles small art at most. Tool 8 scales continuously.
pub(crate) fn panel_thumbnail(
    a: &mut Assets,
    art: u32,
    pixels: &mut [u32],
    w: usize,
    h: usize,
    tool: usize,
) {
    match tool {
        4 => {
            if let Ok(s) = palette::structure_preview(a, art) {
                centered(&[s], pixels, w, h, 1);
            }
        }
        12 => {
            // 00401B70 and 00402780 use the decimal facade number in
            // interface font 327 at double size, independent of the ART.
            let number = crate::assets::facade_index(art).to_string();
            let digits = number
                .bytes()
                .map(|b| a.sprite(0x51470000 | u32::from(b - 31) << 8))
                .collect::<Result<Vec<_>, _>>();
            if let Ok(digits) = digits {
                centered(&digits, pixels, w, h, 2);
            }
        }
        _ => {
            if let Ok(s) = a.sprite(art) {
                fit(&s, pixels, w, h, (tool != 8).then_some(2.0));
            }
        }
    }
}

// 00517880 counts the horizontal hotspot as the advance, except
// for the final glyph whose entire width contributes to the line.
fn centered(images: &[crate::assets::Sprite], pixels: &mut [u32], w: usize, h: usize, scale: i32) {
    let Some((last, prefix)) = images.split_last() else {
        return;
    };
    let width = prefix.iter().map(|s| s.center_x).sum::<i32>() + last.width as i32;
    let mut left = (w as i32 - width * scale) / 2;
    let top = (h as i32 - last.height as i32 * scale) / 2;
    for s in images {
        for y in top.max(0)..(top + s.height as i32 * scale).min(h as i32) {
            let row = ((y - top) / scale) as usize * s.width;
            for x in left.max(0)..(left + s.width as i32 * scale).min(w as i32) {
                let p = s.pixels[row + ((x - left) / scale) as usize];
                if p != 0 {
                    pixels[y as usize * w + x as usize] = p;
                }
            }
        }
        left += s.center_x * scale;
    }
}
pub(crate) fn ground_thumbnail(a: &mut Assets, art: u32, pixels: &mut [u32], w: usize, h: usize) {
    let Ok(s) = a.tile(art) else { return };
    fit(&s, pixels, w, h, Some(2.0));
}
fn fit(s: &crate::assets::Sprite, pixels: &mut [u32], w: usize, h: usize, limit: Option<f64>) {
    let ratio = (w as f64 / s.width as f64).min(h as f64 / s.height as f64);
    let scale = if ratio > 1.0 {
        limit.map_or(ratio, |max| ratio.floor().min(max))
    } else {
        ratio
    };
    let sw = ((s.width as f64 * scale) as usize).min(w);
    let sh = ((s.height as f64 * scale) as usize).min(h);
    // 004081E0 and 00402780 request the original palette (flag 4).
    // 0051E740 routes that flag to the software sampler for all art types.
    for (y, sy) in samples(s.height, sh, false).enumerate() {
        for (x, sx) in samples(s.width, sw, false).enumerate() {
            let p = s.pixels[sy * s.width + sx];
            if p != 0 {
                pixels[(y + (h - sh) / 2) * w + x + (w - sw) / 2] = p;
            }
        }
    }
}
#[test]
fn palette_reduction_and_etched_preview() {
    let sprite = crate::assets::Sprite {
        width: 10,
        height: 3,
        center_x: 0,
        center_y: 0,
        pixels: (1..=30).collect(),
    };
    let mut slot = [0; 4];
    fit(&sprite, &mut slot, 4, 1, None);
    assert_eq!(slot, [1, 4, 8, 0]);
    let mut panel = [1; 25];
    panel_frame(&mut panel, 5, 5);
    assert_eq!(&panel[10..15], &[0xa0a0a0, 0xffffff, 1, 0xa0a0a0, 0xffffff]);
}
pub(crate) fn slot_index(page: usize, slot: usize, count: usize) -> Option<usize> {
    page.checked_add(slot).filter(|&i| i < count)
}

#[test]
fn every_browser_page_has_contiguous_indices() {
    for size in [10, 18] {
        for count in [0, 1, size, size + 1, 52] {
            let all = (0..count)
                .step_by(size)
                .flat_map(|page| (0..size).filter_map(move |i| slot_index(page, i, count)))
                .collect::<Vec<_>>();
            assert_eq!(all, (0..count).collect::<Vec<_>>());
        }
    }
}
