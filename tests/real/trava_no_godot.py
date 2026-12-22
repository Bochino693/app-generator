"""A trava padrão dentro de um Godot de verdade, com um jogo que a atrapalha de propósito.

    python3 tests/real/trava_no_godot.py <godot 3> <godot 4> [pasta das fotos]

O jogo de mentira faz o que os jogos da casa fazem: gira a tela inteira para a TV em pé, tem uma parte que
nunca pausa e "come" a tecla 5 (crédito), e desenha na camada 9999. O robô digita o serial tecla por tecla,
como um teclado, e confere: o serial chega inteiro ao campo, o quadro fica todo dentro da tela (com e sem o
teclado do Android aberto), o jogo só anda depois do serial, e o que a trava parou volta a andar.

A janela que muda de tamanho (a de Windows abre e só depois vira tela cheia) não pode mostrar o jogo em volta
da ativação, nem por um quadro: o robô olha as bordas da tela em cada quadro depois da mudança.

Tela limpa: depois do serial, e em toda abertura seguinte, na tela só fica o que o jogo desenha. Nada da
trava, nem um aviso, nem um número: quem confere são as cores da própria tela.

Permissões: o jogo pede a câmera assim que abre, como o Lazer Shot. O pedido só pode chegar ao Android depois
do serial; na máquina já ativada ele passa direto. E, com o recado de "ligou sozinho" da peça Android, o que
ainda seria perguntado não chega ao Android: o jogo ouve um "não" e segue.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve()
sys.path.insert(0, str(AQUI.parents[2]))

from lsgerador import licenca, ligar, trava  # noqa: E402

SERIAL = "KIDS-2345-6789-ABCD"
SAL = "0123456789abcdef0123456789abcdef"

JOGO = '''extends Node
# a parte do jogo que nunca pausa e pega a tecla 5
var creditos := 0
var quadros := 0
func _ready():
	set("pause_mode", 2)
	set("process_mode", 3)
	OS.request_permission("CAMERA")
	OS.request_permissions()
	var camada = CanvasLayer.new()
	camada.layer = 9999
	add_child(camada)
	var tapa = ColorRect.new()
	tapa.color = Color(0.6, 0, 0.6)
	tapa.set("rect_size", Vector2(300, 3000))
	tapa.set("size", Vector2(300, 3000))
	camada.add_child(tapa)
	if @GIRO@:
		var janela = get_tree().root
		janela.global_canvas_transform = Transform2D(Vector2(0, -1), Vector2(1, 0), Vector2(0, 720))
func _process(_d):
	quadros += 1
func _input(e):
	if e is InputEventKey and e.pressed and e.@CODIGO@ == KEY_5:
		creditos += 1
		get_tree().root.set_input_as_handled()
'''

ROBO = '''extends Node
# (só relógios da árvore: eles andam com o jogo pausado, e a trava não os para)
var trava
var jogo
func _ready():
	@OUVIR@
	call_deferred("andar")
func dizer(certo, frase):
	print("LSTRAVA ", "OK " if certo else "FALHOU ", frase)
func teclar(letra):
	for apertada in [true, false]:
		var e = InputEventKey.new()
		var codigo = @ORD@
		e.set("scancode", codigo)
		e.set("keycode", codigo)
		e.unicode = codigo
		e.pressed = apertada
		Input.parse_input_event(e)
func dentro(controle, area):
	return area.grow(1).encloses(controle.get_global_rect())
func foto(nome):
	@FOTO@
func cores():
	# as cores que estão na tela (o jogo de mentira só desenha duas: o fundo e a faixa roxa)
	var i = @IMAGEM@
	var achadas = {}
	for y in range(0, int(i.get_size().y), 4):
		for x in range(0, int(i.get_size().x), 4):
			achadas[i.get_pixel(x, y).to_html(false)] = true
	return achadas.size()
func do_jogo(cor):
	# as duas cores do jogo de mentira: a faixa roxa e o fundo dele
	for c in [Color(0.6, 0, 0.6), Color(0.3, 0.3, 0.3)]:
		if abs(cor.r - c.r) + abs(cor.g - c.g) + abs(cor.b - c.b) < 0.03:
			return 1
	return 0
func bordas_do_jogo():
	# quantos pontos das bordas da tela são do jogo
	var i = @IMAGEM@
	var w = int(i.get_size().x)
	var h = int(i.get_size().y)
	var fora = 0
	for x in range(0, w, 4):
		fora += do_jogo(i.get_pixel(x, 0)) + do_jogo(i.get_pixel(x, h - 1))
	for y in range(0, h, 4):
		fora += do_jogo(i.get_pixel(0, y)) + do_jogo(i.get_pixel(w - 1, y))
	return fora
func a_mostra(no):
	# as partes da trava que estão sendo desenhadas
	var quantas = 1 if no is CanvasItem and no.is_visible_in_tree() else 0
	for filho in no.get_children():
		quantas += a_mostra(filho)
	return quantas
func tela_limpa(quando):
	dizer(a_mostra(trava) == 0 and cores() == 2, quando + " a tela é só do jogo (" + str(a_mostra(trava)) + " partes da trava, " + str(cores()) + " cores)")
func reabrir():
	# aberto de novo: a ativação não pode aparecer nem por um instante
	var piscou = 0
	for _n in range(40):
		piscou += a_mostra(trava)
		@ESPERA@(0.02)
	dizer(piscou == 0 and not get_tree().paused, "aberto de novo, a ativação não aparece nem por um instante")
	tela_limpa("aberto de novo,")
	dizer(trava._liberado and str(trava._pedidos) == "[]", "aberto de novo, a permissão que o jogo pede não espera nada")
	dizer(trava._sem_ninguem().size() == 0, "aberto de novo, a permissão que o jogo pede vai para o Android")
	print("LSTRAVA FIM")
	get_tree().quit()
var ouvidas = []
func ouvir(permissao, dada):
	ouvidas.append(str(permissao) + "=" + str(dada))
func ligou_sozinho():
	# o recado que a parte Android deixa quando o aparelho liga: duas permissões ainda seriam perguntadas
	@ESPERA@(0.5)
	dizer(trava._liberado and not get_tree().paused, "ligou sozinho e foi direto para o jogo")
	var dito = ""
	for cada in ouvidas:
		dito += cada.to_lower() + " "
	dizer(dito == "android.permission.camera=false android.permission.camera=false android.permission.read_media_images=false ", "ligou sozinho: nada é perguntado, e o jogo ouve um não: " + str(ouvidas))
	ouvidas.clear()
	dizer(not trava.pedir_permissao("android.permission.CAMERA") and not trava.pedir_permissao("READ_MEDIA_IMAGES"), "ligou sozinho: com o nome inteiro ou curto")
	@ESPERA@(0.2)
	dizer(ouvidas.size() == 2, "ligou sozinho: uma resposta por pedido: " + str(ouvidas))
	ouvidas.clear()
	var _n = trava.pedir_permissao("RECORD_AUDIO")
	@ESPERA@(0.2)
	dizer(ouvidas.size() == 0, "ligou sozinho: a que não seria perguntada passa direto")
	tela_limpa("ligou sozinho,")
	print("LSTRAVA FIM")
	get_tree().quit()
func andar():
	trava = get_node("/root/Licenca")
	jogo = get_node("/root/Jogo")
	if OS.get_environment("LSVEZ") == "2":
		reabrir()
		return
	if OS.get_environment("LSVEZ") == "3":
		ligou_sozinho()
		return
	@ESPERA@(1.0)
	var parado = jogo.quadros
	dizer(not trava._liberado and trava._pedidos.size() == 2, "a permissão que o jogo pediu ao abrir está esperando: " + str(trava._pedidos))
	var toda = trava._area_da_tela(0.0)
	dizer(trava._largura_do_serial(@TAMANHO@) <= trava._linha.get_global_rect().size.x - 16, "o serial inteiro cabe no campo")
	dizer(toda.size == (Vector2(720, 1280) if @GIRO@ else Vector2(1280, 720)), "a trava usa a tela como o jogo a desenha: " + str(toda))
	for c in [trava._titulo, trava._msg, trava._linha, trava._botao]:
		dizer(c.visible and dentro(c, toda), "dentro da tela: " + str(c.get_global_rect()))
	dizer(trava._fundo.get_global_rect().encloses(toda), "o fundo cobre a tela toda")
	for tamanho in [Vector2(800, 450), Vector2(1280, 720)]:
		@JANELA@
		var vazou = 0
		for _n in range(8):
			@QUADRO@
			vazou = max(vazou, bordas_do_jogo())
		dizer(vazou == 0, "a tela mudou para " + str(tamanho) + " e o jogo não apareceu em volta da ativação (" + str(vazou) + " pontos)")
		@ESPERA@(0.3)
	foto("aberta")
	trava.teclado_falso = 400
	@ESPERA@(0.5)
	var livre = trava._area_da_tela(400.0)
	for c in [trava._msg, trava._linha, trava._botao]:
		dizer(c.visible and dentro(c, livre), "acima do teclado: " + str(c.get_global_rect()) + " em " + str(livre))
	foto("teclado")
	trava.teclado_falso = -9280             # (o Android antigo em tela inteira responde assim)
	@ESPERA@(0.5)
	livre = trava._area_da_tela(432.0)
	for c in [trava._msg, trava._linha, trava._botao]:
		dizer(c.visible and dentro(c, livre), "Android que não diz a altura do teclado: " + str(c.get_global_rect()) + " em " + str(livre))
	dizer(trava._largura_do_serial(@TAMANHO@) <= trava._linha.get_global_rect().size.x - 16, "o serial inteiro cabe no campo")
	foto("semaltura")
	trava._linha.visible = false            # (máquina bloqueada: sem campo não há teclado, e o título aparece)
	@ESPERA@(0.3)
	dizer(trava._titulo.visible and trava._area.is_equal_approx(toda), "sem o campo, o título aparece e o quadro volta ao meio")
	trava._linha.visible = true
	trava._linha.grab_focus()
	trava.teclado_falso = 0
	@ESPERA@(0.3)
	for letra in "@SERIAL@":
		teclar(letra)
		@ESPERA@(0.03)
	@ESPERA@(0.2)
	dizer(trava._linha.text == "@SERIAL@", "o serial chegou inteiro ao campo: " + trava._linha.text)
	dizer(jogo.creditos == 0, "o jogo não pegou tecla nenhuma atrás da trava")
	dizer(jogo.quadros == parado and get_tree().paused, "o jogo não andou atrás da trava")
	trava._ao_ativar()
	@ESPERA@(0.5)
	dizer(not get_tree().paused and jogo.quadros > parado, "com o serial o jogo anda")
	tela_limpa("depois do serial,")
	dizer(trava._liberado and trava._pedidos.size() == 0, "depois do serial a permissão foi pedida")
	teclar("5")
	@ESPERA@(0.2)
	dizer(jogo.creditos == 1, "a tecla 5 voltou a ser do jogo")
	dizer(jogo.get("pause_mode") == 2 or jogo.get("process_mode") == 3, "a parte que nunca pausa voltou ao que era")
	print("LSTRAVA FIM")
	get_tree().quit()
'''


def provar(godot: str, motor: str, giro: bool, fotos: Path | None) -> list:
    g3 = motor.startswith("3.")
    trocas = {"@GIRO@": "true" if giro else "false", "@CODIGO@": "scancode" if g3 else "keycode", "@SERIAL@": SERIAL,
              "@ORD@": "ord(letra)" if g3 else "letra.unicode_at(0)",
              "@OUVIR@": ('get_tree().connect("on_request_permissions_result", self, "ouvir")' if g3 else
                          "get_tree().on_request_permissions_result.connect(ouvir)"),
              "@TAMANHO@": "0" if g3 else 'trava._linha.get_theme_font_size("font_size")'}
    rotulo = f"godot{motor[0]}-{'girado' if giro else 'deitado'}"
    if fotos and g3:
        trocas["@FOTO@"] = ('var i = get_tree().root.get_texture().get_data()\n\ti.flip_y()\n\t'
                            f'i.save_png("{fotos}/{rotulo}-" + nome + ".png")')
    elif fotos:
        trocas["@FOTO@"] = f'get_tree().root.get_texture().get_image().save_png("{fotos}/{rotulo}-" + nome + ".png")'
    else:
        trocas["@FOTO@"] = "pass"

    trocas["@JANELA@"] = "OS.window_size = tamanho" if g3 else "get_tree().root.size = Vector2i(tamanho)"
    trocas["@QUADRO@"] = ('yield(VisualServer, "frame_post_draw")' if g3 else "await RenderingServer.frame_post_draw")
    trocas["@IMAGEM@"] = ("get_tree().root.get_texture().get_data()\n\ti.lock()" if g3
                          else "get_tree().root.get_texture().get_image()")

    def pronto(texto: str) -> str:
        for de, para in trocas.items():
            texto = texto.replace(de, para)
        antes, depois = (("yield(get_tree().create_timer(", ', "timeout")') if g3 else
                         ("await get_tree().create_timer(", ".timeout"))
        return "\n".join(linha.replace("@ESPERA@(", antes) + depois if "@ESPERA@" in linha else linha
                         for linha in texto.split("\n"))

    with tempfile.TemporaryDirectory() as pasta:
        p = Path(pasta)
        (p / "autoload").mkdir()
        texto = trava.texto_da_trava(motor, "Jogo")
        leitura = "OS.get_virtual_keyboard_height()" if g3 else "DisplayServer.virtual_keyboard_get_height()"
        assert leitura in texto
        texto = texto.replace(leitura, "teclado_falso").replace(' or OS.get_name() != "Android"', "")
        texto += "\nvar teclado_falso := 0\n"        # (só a ALTURA do teclado é de mentira)
        (p / "autoload/Licenca.gd").write_text(texto, encoding="utf-8")
        (p / "licenca_local.gd").write_text(
            licenca.conteudo_licenca_local(motor, licenca.hash_serial(SERIAL, SAL), SAL), encoding="utf-8")
        (p / "jogo.gd").write_text(pronto(JOGO), encoding="utf-8")
        (p / "robo.gd").write_text(pronto(ROBO), encoding="utf-8")
        (p / "m.tscn").write_text(f'[gd_scene format={2 if g3 else 3}]\n\n[node name="Menu" type="Node"]\n')
        (p / "project.godot").write_text(
            f'config_version={4 if g3 else 5}\n[application]\nconfig/name="lstrava-{rotulo}"\n'
            'run/main_scene="res://m.tscn"\n[autoload]\nLicenca="*res://autoload/Licenca.gd"\n'
            'Jogo="*res://jogo.gd"\nRobo="*res://robo.gd"\n[display]\nwindow/size/width=1280\n'
            'window/size/height=720\nwindow/size/viewport_width=1280\nwindow/size/viewport_height=720\n'
            '[rendering]\nquality/driver/driver_name="GLES2"\nrenderer/rendering_method="gl_compatibility"\n',
            encoding="utf-8")
        assert ligar.segurar_pedidos(p, trava.TravaPosta(p)) == ["jogo.gd"]
        comando = [godot, "--path", pasta, "--audio-driver", "Dummy"]
        if not os.environ.get("DISPLAY") and sys.platform.startswith("linux"):
            comando = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24", *comando]
        linhas = []
        for vez in ("1", "2", "3"):     # na 2ª a máquina já está ativada; na 3ª o aparelho acabou de ligar
            if vez == "3":
                [guardado] = p.rglob("licenca.cfg")     # (a pasta do jogo, onde a peça Android escreve)
                (guardado.parent / "lazer_sem_ninguem").write_text(
                    "android.permission.CAMERA\nandroid.permission.READ_MEDIA_IMAGES\n", encoding="utf-8")
            saida = subprocess.run(comando, capture_output=True, timeout=50, stdin=subprocess.DEVNULL,
                                   env={**os.environ, "HOME": pasta, "XDG_DATA_HOME": pasta + "/dados", "LSVEZ": vez})
            linhas += (saida.stdout + saida.stderr).decode("utf-8", "replace").splitlines()
    ditas = [linha for linha in linhas if linha.startswith("LSTRAVA ")]
    for linha in ditas:
        print(f"   {rotulo}: {linha[8:]}")
    ruins = [linha for linha in ditas if " FALHOU " in linha]
    if ditas.count("LSTRAVA FIM") != 3:
        ruins.append("o roteiro não chegou ao fim")
        print("\n".join(linhas[-25:]))
    ruins += [linha for linha in linhas if "SCRIPT ERROR" in linha]
    return [f"{rotulo}: {r}" for r in ruins]


JOGO_SEM_TRAVA = '''extends Node
var ouvidas = ""
func ouvir(permissao, dada):
	ouvidas += str(permissao).to_lower() + "=" + str(dada).to_lower() + " "
func dizer(certo, frase):
	print("LSTRAVA ", "OK " if certo else "FALHOU ", frase)
func _ready():
	@OUVIR@
	call_deferred("andar")
func andar():
	var tudo = OS.request_permissions()
	var camera: bool = OS.request_permission("CAMERA")
	var _som = OS.request_permission("RECORD_AUDIO")
	@ESPERA@(0.3)
	if OS.get_environment("LSVEZ") == "1":
		dizer(ouvidas == "", "sem a trava, aberto à mão: os pedidos vão para o Android")
	else:
		dizer(not tudo and not camera and ouvidas == "android.permission.camera=false android.permission.read_media_images=false android.permission.camera=false ", "sem a trava, ligou sozinho: nada é perguntado, e o jogo ouve um não: " + ouvidas)
	print("LSTRAVA FIM")
	get_tree().quit()
'''


def provar_sem_trava(godot: str, motor: str) -> list:
    """O APK sem serial não leva a trava: os pedidos do jogo passam pelo Permissao_godot*.gd."""
    g3 = motor.startswith("3.")
    rotulo = f"godot{motor[0]}-sem-trava"
    texto = JOGO_SEM_TRAVA.replace("@OUVIR@", (
        'get_tree().connect("on_request_permissions_result", self, "ouvir")' if g3 else
        "get_tree().on_request_permissions_result.connect(ouvir)")).replace(
        "@ESPERA@(0.3)", 'yield(get_tree().create_timer(0.3), "timeout")' if g3 else "await get_tree().create_timer(0.3).timeout")
    linhas = []
    with tempfile.TemporaryDirectory() as pasta:
        p = Path(pasta)
        (p / "jogo.gd").write_text(texto, encoding="utf-8")
        (p / "m.tscn").write_text(f'[gd_scene format={2 if g3 else 3}]\n\n[node name="Menu" type="Node"]\n')
        (p / "project.godot").write_text(
            f'config_version={4 if g3 else 5}\n[application]\nconfig/name="{rotulo}"\nrun/main_scene="res://m.tscn"\n'
            f'config/use_custom_user_dir=true\nconfig/custom_user_dir_name="{rotulo}"\n'
            '[autoload]\nJogo="*res://jogo.gd"\n[rendering]\nquality/driver/driver_name="GLES2"\n'
            'renderer/rendering_method="gl_compatibility"\n', encoding="utf-8")
        assert ligar.segurar_pedidos(p, trava.TravaPosta(p), motor, sem_trava=True) == ["jogo.gd"]
        comando = [godot, "--path", pasta, "--audio-driver", "Dummy"]
        if not os.environ.get("DISPLAY") and sys.platform.startswith("linux"):
            comando = ["xvfb-run", "-a", "-s", "-screen 0 1280x720x24", *comando]
        for vez in ("1", "2"):
            if vez == "2":
                recado = p / "dados" / rotulo / "lazer_sem_ninguem"
                recado.parent.mkdir(parents=True, exist_ok=True)
                recado.write_text("android.permission.CAMERA\nandroid.permission.READ_MEDIA_IMAGES\n", encoding="utf-8")
            saida = subprocess.run(comando, capture_output=True, timeout=50, stdin=subprocess.DEVNULL,
                                   env={**os.environ, "HOME": pasta, "XDG_DATA_HOME": pasta + "/dados", "LSVEZ": vez})
            linhas += (saida.stdout + saida.stderr).decode("utf-8", "replace").splitlines()
    ditas = [linha for linha in linhas if linha.startswith("LSTRAVA ")]
    for linha in ditas:
        print(f"   {rotulo}: {linha[8:]}")
    ruins = [linha for linha in linhas if " FALHOU " in linha or "SCRIPT ERROR" in linha]
    if ditas.count("LSTRAVA FIM") != 2:
        ruins.append("o roteiro não chegou ao fim")
        print("\n".join(linhas[-25:]))
    return [f"{rotulo}: {r}" for r in ruins]


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    fotos = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)
    ruins = []
    for godot, motor in ((sys.argv[1], "3.6"), (sys.argv[2], "4.6.1")):
        for giro in (False, True):
            ruins += provar(godot, motor, giro, fotos)
        ruins += provar_sem_trava(godot, motor)
    print("TUDO CERTO" if not ruins else "FALHOU:\n  " + "\n  ".join(ruins))
    return 1 if ruins else 0


if __name__ == "__main__":
    sys.exit(main())
