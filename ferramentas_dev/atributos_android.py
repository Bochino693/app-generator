"""Gera lsgerador/modelos/android_publico.json: os números que o Android dá aos atributos e temas dele.

O Gerador precisa deles para juntar ao manifesto do APK o que os complementos dos jogos pedem (nativos.py).
A fonte são os arquivos públicos do Android SDK (platforms;android-35, pasta data/res/values):

    python ferramentas_dev/atributos_android.py <pasta com public-final.xml, attrs.xml e attrs_manifest.xml>
"""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SAIDA = Path(__file__).resolve().parents[1] / "lsgerador" / "modelos" / "android_publico.json"


def main() -> int:
    pasta = Path(sys.argv[1])
    numeros = {"attr": {}, "style": {}}
    for item in ET.parse(pasta / "public-final.xml").getroot().iter():
        if item.tag == "public" and item.get("type") in numeros and item.get("id"):
            numeros[item.get("type")][item.get("name")] = int(item.get("id"), 16)
        elif item.tag in ("public-group", "staging-public-group") and item.get("type") in numeros:
            n = int(item.get("first-id"), 16)
            for filho in item:
                numeros[item.get("type")][filho.get("name")] = n
                n += 1
    formatos, valores = {}, {}
    for arquivo in ("attrs.xml", "attrs_manifest.xml"):
        for item in ET.parse(pasta / arquivo).getroot().iter("attr"):
            nome = item.get("name")
            if item.get("format"):
                formatos.setdefault(nome, set()).update(item.get("format").split("|"))
            for filho in item:
                if filho.tag in ("enum", "flag"):
                    formatos.setdefault(nome, set()).add(filho.tag)
                    valores.setdefault(nome, {})[filho.get("name")] = int(filho.get("value"), 0) & 0xFFFFFFFF
    letra = {"boolean": "b", "integer": "i", "enum": "e", "flag": "f", "string": "s", "reference": "r",
             "dimension": "d", "color": "c", "float": "n", "fraction": "p"}
    attr = {}
    for nome, numero in sorted(numeros["attr"].items()):
        ficha = [numero, "".join(sorted(letra[f] for f in formatos.get(nome, ())))]
        if nome in valores:
            ficha.append(valores[nome])
        attr[nome] = ficha
    SAIDA.write_text(json.dumps({"attr": attr, "style": dict(sorted(numeros["style"].items()))},
                                separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{SAIDA}: {len(attr)} atributos, {len(numeros['style'])} temas, {SAIDA.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
