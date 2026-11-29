#!/usr/bin/env python3
"""Рилс из видео Екатерины + подпись со страницы материала на сайте.

    python3 design/make_reel.py <видео> <адрес-материала> <ГГГГ-ММ-ДДTЧЧ:ММ> [папка]
    python3 design/make_reel.py --paid <видео> <адрес-тетради> <ГГГГ-ММ-ДДTЧЧ:ММ> [папка]

Видео перекодируется под требования Инстаграма: 1080×1920, H.264, AAC, 30 к/с.
Горизонтальное видео ставится по центру, сверху и снизу — размытое то же видео.
Звук остаётся как был. Подпись — название, возраст и описание со страницы материала,
затем «Скачать бесплатно — ссылка в шапке профиля» и хэштеги.
С --paid — рилс про платную тетрадь: подпись со страницы без цены и ссылки на оплату
(строки с ценой вырезаются), в конце «Подробнее — на сайте davayuznaem.ru».
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_post  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    st = d["streams"][0]
    w, h = st["width"], st["height"]
    rot = 0
    for sd in st.get("side_data_list", []) or []:
        rot = abs(int(sd.get("rotation", 0)))
    if rot in (90, 270):
        w, h = h, w
    return w, h, float(d["format"]["duration"])


def encode(src, dst, max_seconds=90):
    w, h, dur = probe(src)
    vertical = abs(w / h - 9 / 16) < 0.03
    if vertical:
        vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p"
        args = ["-vf", vf]
    else:
        fc = ("[0:v]split=2[a][b];"
              "[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3,eq=brightness=0.04[bg];"
              "[b]scale=1080:-2[fg];"
              "[bg][fg]overlay=(W-w)/2:(H-h)/2,fps=30,format=yuv420p[v]")
        args = ["-filter_complex", fc, "-map", "[v]", "-map", "0:a?"]
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, *args,
           "-t", str(min(dur, max_seconds)),
           "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "22", "-maxrate", "8M", "-bufsize", "16M",
           "-g", "60", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
           "-movflags", "+faststart", dst]
    subprocess.run(cmd, check=True)
    return dur > max_seconds


PRICE = re.compile(r"₽|руб|\bцен[аеуы]|оплат|купи|покуп|скидк|корзин", re.I)
PAID_TAIL = "\n\nПодробнее — на сайте davayuznaem.ru"


def no_price(text):
    """Убирает предложения с ценой, оплатой и покупкой; остальной текст — как на сайте."""
    out = []
    for line in text.split("\n"):
        parts = re.split(r"(?<=[.!?])\s+", line)
        out.append(" ".join(p for p in parts if not PRICE.search(p)))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def reel_caption(m, paid=False):
    meta = " · ".join(x for x in (m["age"], m["format"].replace(" · PDF", "")) if x)
    if paid:
        meta = no_price(meta)
    full = site_post.caption(m)
    tags = full.rsplit("\n\n", 1)[-1]
    head = f"{m['title']}\n{meta}\n\n{m['description']}" if meta else f"{m['title']}\n\n{m['description']}"
    if paid:
        head = no_price(head)
        assert not PRICE.search(head), "в подписи осталась цена"
        return head + PAID_TAIL + "\n\n" + tags
    return head + site_post.TAIL + "\n\n" + tags


def build(video, slug, when, folder=None, paid=False):
    m = site_post.material(slug, paid=paid)  # без --paid падает, если материал не бесплатный
    date = when[:10]
    out = Path(folder) if folder else ROOT / "posts" / "drafts" / f"{date}-reel-{slug}"
    out.mkdir(parents=True, exist_ok=True)
    cut = encode(video, str(out / "reel.mp4"))
    meta = {"publish_at": f"{when}:00+03:00", "type": "reel", "video": "reel.mp4",
            "caption": reel_caption(m, paid), "thumb_offset_ms": 1500}
    (out / "post.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "source.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")
    return out, m, cut


if __name__ == "__main__":
    args = sys.argv[1:]
    paid = "--paid" in args
    args = [a for a in args if a != "--paid"]
    out, m, cut = build(*args[:4], paid=paid)
    size = (out / "reel.mp4").stat().st_size / 1e6
    print(out, "—", m["title"], f"({size:.1f} МБ)" + (" — обрезано до 90 с" if cut else ""))
