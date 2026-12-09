"""Build the GitHub Pages presentation from the exported PDF and source PPTX."""

from __future__ import annotations

import html
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def slide_two_art(pptx: Path, assets_dir: Path) -> dict[str, str]:
    required = {
        "article": "Captura de ecrã",
        "qr": "ALphafold.png",
        "john": "john.png",
        "demis": "demis.png",
    }
    found: dict[str, str] = {}
    with ZipFile(pptx) as archive:
        slide = ET.fromstring(archive.read("ppt/slides/slide2.xml"))
        relationships = ET.fromstring(
            archive.read("ppt/slides/_rels/slide2.xml.rels")
        )
        rel_targets = {item.attrib["Id"]: item.attrib["Target"] for item in relationships}

        for picture in slide.findall(".//p:spTree/p:pic", NS):
            props = picture.find(".//p:cNvPr", NS)
            if props is None:
                continue
            label = " ".join((props.get("title", ""), props.get("descr", "")))
            kind = next(
                (name for name, marker in required.items() if marker.lower() in label.lower()),
                None,
            )
            if kind is None:
                continue

            blip = picture.find(".//a:blip", NS)
            transform = picture.find("p:spPr/a:xfrm", NS)
            if blip is None or transform is None:
                raise ValueError(f"Elemento de imagem incompleto no slide 2: {label}")
            rel_id = blip.get(f"{{{NS['r']}}}embed")
            source = posixpath.normpath(
                posixpath.join("ppt/slides", rel_targets[rel_id])
            )
            destination = assets_dir / f"slide2-{kind}.png"
            destination.write_bytes(archive.read(source))

            offset = transform.find("a:off", NS)
            extent = transform.find("a:ext", NS)
            if offset is None or extent is None:
                raise ValueError(f"Posição da imagem não encontrada no slide 2: {label}")
            presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
            slide_size = presentation.find("p:sldSz", NS)
            if slide_size is None:
                raise ValueError("Tamanho dos slides não encontrado no PPTX.")
            values = (
                int(offset.get("x", "0")),
                int(offset.get("y", "0")),
                int(extent.get("cx", "0")),
                int(extent.get("cy", "0")),
            )
            found[kind] = ",".join(
                f"{value * 100 / int(slide_size.get(axis, '1')):.4f}%"
                for value, axis in zip(values, ("cx", "cy", "cx", "cy"))
            )

    missing = set(required) - set(found)
    if missing:
        raise ValueError(f"Imagens em falta no slide 2 do PPTX: {', '.join(sorted(missing))}")
    return found


def slide_three_reveals(pptx: Path) -> list[dict[str, str | int]]:
    with ZipFile(pptx) as archive:
        slide = ET.fromstring(archive.read("ppt/slides/slide3.xml"))
        presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
        slide_size = presentation.find("p:sldSz", NS)
        timing = slide.find(".//p:timing", NS)
        if slide_size is None or timing is None:
            raise ValueError("Animações do slide 3 não encontradas no PPTX.")

        steps: list[list[str]] = []
        current_step: list[str] | None = None
        for node in timing.iter():
            if not node.tag.endswith("}cTn"):
                continue
            effect = node.get("nodeType")
            if effect == "clickEffect":
                current_step = []
                steps.append(current_step)
            elif effect != "withEffect" or current_step is None:
                continue
            target = node.find(".//p:spTgt", NS)
            if target is not None and target.get("spid"):
                current_step.append(target.get("spid", ""))

        shapes = {
            props.get("id", ""): shape
            for shape in slide.findall(".//p:spTree/p:sp", NS)
            if (props := shape.find(".//p:cNvPr", NS)) is not None
        }
        reveals = []
        for step_number, targets in enumerate(steps, 1):
            for shape_id in targets:
                shape = shapes.get(shape_id)
                if shape is None:
                    raise ValueError(f"Forma animada não encontrada no slide 3: {shape_id}")
                transform = shape.find("p:spPr/a:xfrm", NS)
                if transform is None:
                    raise ValueError(f"Posição da forma animada não encontrada: {shape_id}")
                offset = transform.find("a:off", NS)
                extent = transform.find("a:ext", NS)
                if offset is None or extent is None:
                    raise ValueError(f"Geometria da forma animada incompleta: {shape_id}")
                text = " ".join(
                    "".join(item.text or "" for item in paragraph.findall(".//a:t", NS))
                    for paragraph in shape.findall(".//a:p", NS)
                ).strip()
                values = (
                    int(offset.get("x", "0")),
                    int(offset.get("y", "0")),
                    int(extent.get("cx", "0")),
                    int(extent.get("cy", "0")),
                )
                reveals.append(
                    {
                        "left": f"{values[0] * 100 / int(slide_size.get('cx', '1')):.4f}%",
                        "top": f"{values[1] * 100 / int(slide_size.get('cy', '1')):.4f}%",
                        "width": f"{values[2] * 100 / int(slide_size.get('cx', '1')):.4f}%",
                        "height": f"{values[3] * 100 / int(slide_size.get('cy', '1')):.4f}%",
                        "step": step_number,
                        "label": text,
                    }
                )
        if not reveals:
            raise ValueError("O slide 3 não tem elementos animados reconhecidos.")
        return reveals


def render_slides(pdf: Path, slides_dir: Path) -> int:
    info = subprocess.run(
        ["pdfinfo", str(pdf)], check=True, capture_output=True, text=True
    ).stdout
    match = re.search(r"^Pages:\s+(\d+)\s*$", info, re.MULTILINE)
    if match is None:
        raise ValueError(f"Não foi possível determinar o número de páginas: {pdf}")
    count = int(match.group(1))

    for image in slides_dir.glob("slide-*.png"):
        image.unlink()
    with tempfile.TemporaryDirectory(prefix="alphafold-slides-") as temp:
        prefix = Path(temp) / "slide"
        subprocess.run(
            [
                "pdftoppm",
                "-png",
                "-r",
                "120",
                "-f",
                "1",
                "-l",
                str(count),
                "-forcenum",
                str(pdf),
                str(prefix),
            ],
            check=True,
        )
        for index, image in enumerate(sorted(Path(temp).glob("slide-*.png")), 1):
            shutil.copy2(image, slides_dir / f"slide-{index:02}.png")
    return count


def page_html(
    count: int, art: dict[str, str], slide_three: list[dict[str, str | int]]
) -> str:
    overlays = []
    for kind, filename, alt in (
        ("article", "slide2-article.png", "Artigo científico"),
        ("qr", "slide2-qr.png", "Código QR"),
        ("john", "slide2-john.png", "John Jumper"),
        ("demis", "slide2-demis.png", "Demis Hassabis"),
    ):
        left, top, width, height = art[kind].split(",")
        overlays.append(
            f'<img id="reveal-{kind}" class="reveal {kind}" '
            f'src="assets/{filename}" alt="{alt}" '
            f'style="left:{left};top:{top};width:{width};height:{height}" hidden>'
        )
    article_left, article_top, article_width, article_height = art["article"].split(",")
    slide_three_masks = []
    for reveal in slide_three:
        slide_three_masks.append(
            '<div class="reveal-mask" '
            f'data-step="{reveal["step"]}" '
            f'aria-label="{html.escape(str(reveal["label"]), quote=True)}" '
            f'style="left:calc({reveal["left"]} - 0.5%);'
            f'top:calc({reveal["top"]} - 0.5%);'
            f'width:calc({reveal["width"]} + 1%);'
            f'height:calc({reveal["height"]} + 1.3%)"></div>'
        )
    return f"""<!doctype html>
<html lang="pt">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="Apresentação do trabalho da UC Ómicas sobre o AlphaFold.">
<title>AlphaFold — UC Ómicas</title>
<style>
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; width: 100%; height: 100%; overflow: hidden; background: #171322; }}
body {{ color: #fff; font-family: Arial, sans-serif; }}
#stage {{ position: fixed; inset: 0; display: grid; place-items: center; }}
#canvas {{ position: relative; width: min(100vw, 133.333vh); aspect-ratio: 4 / 3; overflow: hidden; }}
#slide-image {{ display: block; width: 100%; height: 100%; }}
#slide-image.fade-in {{ animation: fade-in 240ms ease-out; }}
#slide-two {{ position: absolute; inset: 0; overflow: hidden; display: none; }}
#slide-two.on {{ display: block; }}
#slide-three {{ position: absolute; inset: 0; overflow: hidden; display: none; pointer-events: none; }}
#slide-three.on {{ display: block; }}
.body-background {{ position: absolute; inset: 13.72% 0 0; background: #d9d2e9; }}
.reveal {{ position: absolute; display: block; object-fit: fill; }}
.reveal[hidden] {{ display: none; }}
.article {{ z-index: 1; }}
.article-cover {{ position: absolute; z-index: 2; background: #d9d2e9; }}
.john, .demis {{ z-index: 2; animation: fade-in 300ms ease-out; }}
.qr {{ z-index: 3; }}
.reveal-mask {{ position: absolute; z-index: 4; border-radius: 999px; background: #d9d2e9; pointer-events: none; transition: opacity 450ms ease; }}
.reveal-mask.shown {{ opacity: 0; }}
.page-number {{ position: absolute; right: 2.2%; bottom: 2.1%; color: #8c8790; font-size: clamp(12px, 1.4vw, 18px); }}
#controls {{ position: fixed; left: 50%; bottom: 14px; transform: translateX(-50%); display: flex; align-items: center; gap: 12px; padding: 8px 12px; border-radius: 999px; background: rgb(23 19 34 / 82%); }}
button {{ border: 0; border-radius: 999px; padding: 9px 16px; background: #fff; color: #211b2c; font-size: 15px; cursor: pointer; }}
button:focus-visible {{ outline: 3px solid #d5b9ff; outline-offset: 2px; }}
#position {{ min-width: 62px; text-align: center; font-size: 14px; }}
#help {{ position: fixed; right: 12px; bottom: 14px; color: #fff; font-size: 12px; text-shadow: 0 1px 3px #000; }}
@keyframes fade-in {{ from {{ opacity: 0; }} to {{ opacity: 1; }} }}
@media (prefers-reduced-motion: reduce) {{ *, *::before, *::after {{ animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }} }}
@media (max-width: 600px) {{ #help {{ display: none; }} #controls {{ bottom: 8px; gap: 6px; }} button {{ padding: 8px 12px; }} }}
</style>
</head>
<body>
<main id="stage" aria-label="Apresentação de slides">
  <div id="canvas">
    <img id="slide-image" src="slides/slide-01.png" alt="Slide 1 de {count}">
    <div id="slide-two" aria-hidden="true">
      <div class="body-background"></div>
      <div id="article-cover" class="article-cover" style="left:{article_left};top:{article_top};width:{article_width};height:{article_height}" hidden></div>
      {''.join(overlays)}
      <span class="page-number">2</span>
    </div>
    <div id="slide-three" aria-hidden="true">{''.join(slide_three_masks)}</div>
  </div>
</main>
<nav id="controls" aria-label="Controlos da apresentação">
  <button id="previous" type="button" aria-label="Slide ou passo anterior">Anterior</button>
  <span id="position" aria-live="polite">1 / {count}</span>
  <button id="next" type="button" aria-label="Slide ou passo seguinte">Seguinte</button>
  <button id="fullscreen" type="button" aria-label="Alternar ecrã inteiro">Ecrã inteiro</button>
</nav>
<div id="help">← → navegar · Slides 2 e 3 têm elementos para revelar</div>
<script>
const total = {count};
const page = document.getElementById('slide-image');
const slideTwo = document.getElementById('slide-two');
const slideThree = document.getElementById('slide-three');
const revealMasks = [...slideThree.querySelectorAll('.reveal-mask')];
const position = document.getElementById('position');
const article = document.getElementById('reveal-article');
const articleCover = document.getElementById('article-cover');
const qr = document.getElementById('reveal-qr');
const john = document.getElementById('reveal-john');
const demis = document.getElementById('reveal-demis');
let current = 0;
let build = 0;

function update() {{
  page.src = `slides/slide-${{String(current + 1).padStart(2, '0')}}.png`;
  page.alt = `Slide ${{current + 1}} de ${{total}}`;
  page.classList.remove('fade-in');
  void page.offsetWidth;
  page.classList.add('fade-in');
  const isAnimatedSlide = current === 1;
  const isTimelineSlide = current === 2;
  slideTwo.classList.toggle('on', isAnimatedSlide);
  slideTwo.setAttribute('aria-hidden', String(!isAnimatedSlide));
  slideThree.classList.toggle('on', isTimelineSlide);
  slideThree.setAttribute('aria-hidden', String(!isTimelineSlide));
  revealMasks.forEach(mask => {{
    mask.classList.toggle('shown', isTimelineSlide && Number(mask.dataset.step) <= build);
  }});
  article.hidden = !isAnimatedSlide || build === 0;
  articleCover.hidden = !isAnimatedSlide || build !== 0;
  qr.hidden = !isAnimatedSlide || build !== 0;
  john.hidden = !isAnimatedSlide || build < 2;
  demis.hidden = !isAnimatedSlide || build < 3;
  position.textContent = `${{current + 1}} / ${{total}}` +
    (isAnimatedSlide ? ` · ${{build + 1}}/4` :
      isTimelineSlide ? ` · ${{build + 1}}/${{Math.max(...revealMasks.map(mask => Number(mask.dataset.step))) + 1}}` : '');
  history.replaceState(null, '', `#${{current + 1}}`);
}}

function advance(direction) {{
  const maxBuild = current === 1 ? 3 :
    current === 2 ? Math.max(...revealMasks.map(mask => Number(mask.dataset.step))) : 0;
  if ((current === 1 || current === 2) && direction > 0 && build < maxBuild) {{
    build += 1;
  }} else if ((current === 1 || current === 2) && direction < 0 && build > 0) {{
    build -= 1;
  }} else {{
    current = Math.max(0, Math.min(total - 1, current + direction));
    if (current === 1 || current === 2) build = 0;
  }}
  update();
}}

document.getElementById('previous').addEventListener('click', () => advance(-1));
document.getElementById('next').addEventListener('click', () => advance(1));
document.getElementById('fullscreen').addEventListener('click', () => {{
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen();
}});
document.addEventListener('keydown', event => {{
  if (['ArrowRight', 'PageDown', ' ', 'Enter'].includes(event.key)) {{
    event.preventDefault();
    advance(1);
  }} else if (['ArrowLeft', 'PageUp', 'Backspace'].includes(event.key)) {{
    event.preventDefault();
    advance(-1);
  }} else if (event.key === 'Home') {{
    current = 0;
    update();
  }} else if (event.key === 'End') {{
    current = total - 1;
    update();
  }}
}});
document.getElementById('stage').addEventListener('click', event => {{
  if (event.target.closest('#controls')) return;
  advance(event.clientX > innerWidth * 0.35 ? 1 : -1);
}});
let touchStart = null;
document.addEventListener('touchstart', event => {{
  touchStart = event.changedTouches[0].clientX;
}}, {{ passive: true }});
document.addEventListener('touchend', event => {{
  if (touchStart === null) return;
  const distance = event.changedTouches[0].clientX - touchStart;
  if (Math.abs(distance) > 40) advance(distance < 0 ? 1 : -1);
  touchStart = null;
}}, {{ passive: true }});
const requested = Number(location.hash.slice(1));
if (Number.isInteger(requested) && requested >= 1 && requested <= total) {{
  current = requested - 1;
}}
update();
</script>
</body>
</html>
"""


def main(pdf: Path, pptx: Path) -> None:
    docs = ROOT / "docs"
    slides_dir = docs / "slides"
    assets_dir = docs / "assets"
    slides_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    count = render_slides(pdf, slides_dir)
    art = slide_two_art(pptx, assets_dir)
    slide_three = slide_three_reveals(pptx)
    for old_asset in assets_dir.glob("slide2-*.png"):
        if old_asset.name not in {
            "slide2-article.png",
            "slide2-qr.png",
            "slide2-john.png",
            "slide2-demis.png",
        }:
            old_asset.unlink()
    (docs / "index.html").write_text(
        page_html(count, art, slide_three), encoding="utf-8"
    )
    (docs / ".nojekyll").write_text("", encoding="utf-8")
    print(f"OK: {count} slides -> {docs / 'index.html'}")


if __name__ == "__main__":
    pdf = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "Alphafold_omicas_pptx.pdf"
    pptx = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "Alphafold_omicas.pptx"
    main(pdf, pptx)
