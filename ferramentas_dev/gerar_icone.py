"""Gera assets/icone.ico e os PNGs da tela a partir de assets/icone.svg.

Uso (só quem mexe no ícone precisa): python ferramentas_dev/gerar_icone.py
Precisa de Node com Playwright (Chromium) e de Pillow.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parents[1]
SVG = RAIZ / "assets" / "icone.svg"
TAMANHOS = [16, 20, 24, 32, 40, 48, 64, 128, 256]

NODE = r"""
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const [svgPath, outDir, ...lados] = process.argv.slice(2);
  const svg = fs.readFileSync(svgPath, 'utf8');
  const nav = await chromium.launch();
  for (const l of lados) {
    const pagina = await nav.newPage({ viewport: { width: +l, height: +l } });
    await pagina.setContent(`<style>html,body{margin:0;background:transparent}svg{display:block;width:${l}px;height:${l}px}</style>${svg}`);
    await pagina.screenshot({ path: `${outDir}/${l}.png`, omitBackground: true });
    await pagina.close();
  }
  await nav.close();
})();
"""


def main():
    lados = sorted(set(TAMANHOS + [512]))
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "render.js"
        script.write_text(NODE, encoding="utf-8")
        subprocess.run(["node", str(script), str(SVG), tmp, *map(str, lados)], check=True)
        imagens = {l: Image.open(Path(tmp) / f"{l}.png").convert("RGBA").copy() for l in lados}
    imagens[256].save(RAIZ / "assets" / "icone.ico", format="ICO", sizes=[(t, t) for t in TAMANHOS],
                      append_images=[imagens[t] for t in TAMANHOS if t != 256])
    web = RAIZ / "lsgerador" / "web" / "img"
    web.mkdir(parents=True, exist_ok=True)
    imagens[256].save(web / "icone-256.png", optimize=True)
    imagens[64].save(web / "icone-64.png", optimize=True)
    imagens[512].save(RAIZ / "assets" / "icone-512.png", optimize=True)
    (web / "favicon.ico").write_bytes((RAIZ / "assets" / "icone.ico").read_bytes())
    for lado in (128, 64, 48, 32, 24, 16) if "--previa" in sys.argv else ():
        imagens[lado].save(RAIZ / "assets" / f".previa-{lado}.png")
    print("ok:", ", ".join(str(t) for t in TAMANHOS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
