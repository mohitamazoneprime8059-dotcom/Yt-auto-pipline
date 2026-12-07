def make_2d_scene(idx, seed_str):
    rng = random.Random(idx * 7919 + sum(ord(c) for c in seed_str))
    c1, c2, acc = THEMES[idx % len(THEMES)]
    cw, ch = int(FRAME_W * 1.3), int(FRAME_H * 1.3)

    # 1. Multi-stop dramatic sky + volumetric god-rays + warm core glow
    y, x = np.mgrid[0:ch, 0:cw].astype(np.float32)
    yg = y / max(ch - 1, 1)
    gx, gy = cw * [0.50, 0.36, 0.64, 0.50][idx % 4], ch * [0.33, 0.28, 0.36, 0.26][idx % 4]
    dist = np.sqrt((x - gx) ** 2 + (y - gy) ** 2)
    core_glow = np.exp(-(dist / (cw * 0.26)) ** 2)[..., None]
    halo_glow = np.exp(-(dist / (cw * 0.55)) ** 2)[..., None]
    rays = ((0.5 + 0.5 * np.cos(np.arctan2(y - gy, x - gx) * (16 + idx * 2))) * np.exp(-dist / (cw * 0.82)))[..., None]

    c1_f = np.array(c1, dtype=np.float32)
    c2_f = np.array(c2, dtype=np.float32)
    acc_f = np.array(acc, dtype=np.float32)
    mid_c = c1_f * 0.45 + c2_f * 0.55

    sky = np.where(
        yg[..., None] < 0.55,
        c1_f * (1.0 - (yg[..., None] / 0.55)) + mid_c * (yg[..., None] / 0.55),
        mid_c * (1.0 - ((yg[..., None] - 0.55) / 0.45)) + c2_f * ((yg[..., None] - 0.55) / 0.45),
    )
    sky = sky * (1.0 - 0.42 * halo_glow) + acc_f * (0.52 * core_glow + 0.28 * halo_glow + 0.22 * rays)
    img = Image.fromarray(np.clip(sky, 0, 255).astype(np.uint8), "RGB")

    # 2. Deep & mid-layer atmospheric mist/clouds
    mist = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    md = ImageDraw.Draw(mist, "RGBA")
    for _ in range(30):
        mx, my = rng.randint(0, cw), rng.randint(int(ch * 0.10), int(ch * 0.80))
        rx, ry = rng.randint(190, 480), rng.randint(45, 130)
        mc = acc if rng.random() < 0.34 else c2
        md.ellipse([mx - rx, my - ry, mx + rx, my + ry], fill=(*mc, rng.randint(18, 46)))
    img = Image.alpha_composite(img.convert("RGBA"), mist.filter(ImageFilter.GaussianBlur(26))).convert("RGB")

    # 3. Rich foreground architecture & storytelling elements
    fg = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg, "RGBA")
    wall_dark = (12, 8, 22, 245)
    pillar_dark = (20, 14, 34, 252)
    rim_warm = tuple(min(255, int(v * 0.9 + 25)) for v in acc)

    if idx % 4 == 0:
        # Grand sanctuary pillars, stepped pediment, glowing arch & sacred seal
        for px in [int(cw * 0.09), int(cw * 0.82)]:
            pw = int(cw * 0.09)
            fd.rectangle([px, int(ch * 0.22), px + pw, ch], fill=pillar_dark)
            fd.line([(px + pw, int(ch * 0.22)), (px + pw, ch)], fill=(*rim_warm, 120), width=4)
            fd.rectangle([px - 22, int(ch * 0.19), px + pw + 22, int(ch * 0.24)], fill=wall_dark)
            for by in range(int(ch * 0.27), int(ch * 0.86), int(ch * 0.075)):
                fd.rectangle([px - 8, by, px + pw + 8, by + 11], fill=(*acc, 95))

        fd.polygon(
            [(int(cw * 0.07), int(ch * 0.20)), (int(cw * 0.50), int(ch * 0.09)), (int(cw * 0.93), int(ch * 0.20))],
            fill=pillar_dark,
        )

        acx, atop, abot, aw = int(cw * 0.50), int(ch * 0.40), int(ch * 0.83), int(cw * 0.23)
        for g in range(7, 0, -1):
            pad = g * 24
            fd.rounded_rectangle([acx - aw - pad, atop - pad, acx + aw + pad, abot], radius=aw + pad, fill=(*acc, int(30 / g)))
        fd.rounded_rectangle([acx - aw, atop, acx + aw, abot], radius=aw, fill=wall_dark, outline=(*rim_warm, 145), width=5)
        fd.rounded_rectangle([acx - int(aw * 0.72), atop + 38, acx + int(aw * 0.72), abot], radius=int(aw * 0.72), fill=(*acc, 78))
        fd.line([(acx, atop + 40), (acx, abot)], fill=wall_dark, width=8)
        fd.ellipse([acx - 115, int(ch * 0.53), acx + 115, int(ch * 0.69)], outline=(*rim_warm, 200), width=6)

        for st in range(5):
            sy = int(ch * (0.83 + st * 0.032))
            sx0 = int(cw * (0.24 - st * 0.02))
            sx1 = int(cw * (0.76 + st * 0.02))
            fd.rectangle([sx0, sy, sx1, sy + 28], fill=(18 + st * 2, 12 + st, 28 + st * 2, 245))
    elif idx % 4 == 1:
        # Ancient stone stairs + explorer silhouette holding glowing lantern
        for step in range(8):
            sy0 = int(ch * (0.54 + step * 0.038))
            sx0 = int(cw * (0.26 - step * 0.022))
            sx1 = int(cw * (0.74 + step * 0.022))
            fd.rectangle([sx0, sy0, sx1, sy0 + 44], fill=(20 + step * 2, 14 + step, 32 + step * 2, 245))
            fd.line([(sx0, sy0), (sx1, sy0)], fill=(*rim_warm, 90), width=3)
        fd.polygon([(0, ch), (0, int(ch * 0.78)), (cw, int(ch * 0.74)), (cw, ch)], fill=wall_dark)
        px, py = int(cw * 0.48), int(ch * 0.74)
        fd.ellipse([px - 28, py - 180, px + 28, py - 124], fill=pillar_dark)
        fd.polygon([(px - 56, py - 122), (px + 56, py - 122), (px + 76, py + 14), (px - 76, py + 14)], fill=pillar_dark)
        fd.line([(px + 58, py - 96), (px + 102, py - 190)], fill=(*rim_warm, 235), width=9)
        for g in range(6, 0, -1):
            fd.ellipse([px + 102 - g * 20, py - 200 - g * 20, px + 102 + g * 20, py - 200 + g * 20], fill=(*acc, int(65 / g)))
    elif idx % 4 == 2:
        # Mystical energy rings, geometric sigils & floating monolith shards
        vcx, vcy = int(cw * 0.50), int(ch * 0.49)
        for r_idx in range(1, 8):
            rad = r_idx * 68
            fd.ellipse([vcx - rad, vcy - int(rad * 1.15), vcx + rad, vcy + int(rad * 1.15)], outline=(*acc, max(35, 205 - r_idx * 22)), width=4)
        for _ in range(22):
            ang = rng.uniform(0, 2 * math.pi)
            dist_r = rng.randint(85, 440)
            bx, by = int(vcx + math.cos(ang) * dist_r), int(vcy + math.sin(ang) * dist_r * 1.1)
            sz = rng.randint(14, 38)
            fd.polygon([(bx, by - sz), (bx + sz, by), (bx, by + sz), (bx - sz, by)], fill=(*rim_warm, rng.randint(95, 220)))
        fd.polygon([(0, ch), (0, int(ch * 0.80)), (cw, int(ch * 0.76)), (cw, ch)], fill=wall_dark)
    else:
        # Dramatic mountain ridge + vertical sacred light pillar
        fd.polygon(
            [(0, ch), (0, int(ch * 0.62)), (int(cw * 0.24), int(ch * 0.47)), (int(cw * 0.50), int(ch * 0.64)), (int(cw * 0.76), int(ch * 0.45)), (cw, int(ch * 0.60)), (cw, ch)],
            fill=pillar_dark,
        )
        bx = int(cw * 0.50)
        for g in range(4, 0, -1):
            fd.rectangle([bx - g * 14, int(ch * 0.08), bx + g * 14, int(ch * 0.78)], fill=(*acc, int(65 / g)))
        fd.polygon([(0, ch), (0, int(ch * 0.76)), (cw, int(ch * 0.78)), (cw, ch)], fill=wall_dark)

    # 4. Crisp rising embers & light particles
    for _ in range(110):
        ex, ey, er = rng.randint(0, cw), rng.randint(int(ch * 0.10), int(ch * 0.95)), rng.randint(2, 6)
        fd.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(*rim_warm, rng.randint(110, 240)))

    res = Image.alpha_composite(img.convert("RGBA"), fg).convert("RGB")
    res = ImageEnhance.Contrast(res).enhance(1.14)
    res = ImageEnhance.Color(res).enhance(1.20)
    res = ImageEnhance.Sharpness(res).enhance(1.18)
    return np.asarray(res.filter(ImageFilter.GaussianBlur(0.30)), np.uint8)
