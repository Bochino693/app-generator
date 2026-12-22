extends Node

## ========================================================================
## ATIVADOR / LICENÇA DO JOGO — 100% OFFLINE  (Lazer & Sport)
## ========================================================================
## O jogo não fala com a internet NUNCA. Ele já vem com o SERIAL daquela
## máquina embutido (na verdade o HASH do serial — o serial em si não fica no
## APK). No 1º boot o operador digita o serial; o jogo confere LOCALMENTE e
## libera. Depois disso, liga e roda sozinho, sem wifi, para sempre.
##
## TRAVAS (no modo offline):
##   1) Só abre com o serial certo (a "senha" daquela máquina).
##   2) Depois de ativado, fica amarrado a ESTE aparelho (se copiarem o APK
##      para outra TV Box, ela pede o serial de novo).
##   3) Anti-tentativas: errar o serial MUITAS vezes BLOQUEIA a máquina de
##      vez e apaga a licença (só volta reinstalando o APK). Aviso na tela.
##   4) (opcional) Criptografia do PCK: impede abrir o APK e ler o código
##      (precisa de export templates próprios; ligada no preparar_licenca).
##
## COMO O SERIAL ENTRA: o arquivo licenca_local.gd (na raiz), que o Gerador
## Lazer & Sport escreve na hora de montar o jogo de cada máquina.
##
## ESTA É A TRAVA PADRÃO DO GERADOR: ele a coloca sozinho, na hora de montar,
## em TODO jogo -- no lugar da cópia que o repositório do jogo tiver. O jogo
## não precisa de nada: nem de fonte, nem de cena, nem de ajuste no projeto.
##
## ELA NÃO TEM ATALHO NENHUM. Este arquivo só existe dentro do APK/EXE montado
## pelo Gerador (ele sai do projeto no fim da montagem), então não há "modo
## editor" para respeitar: quem testa o jogo no Godot usa o código do
## repositório, onde esta trava não está.

const JOGO := "__JOGO__"
const ARQUIVO := "user://licenca.cfg"
const TRAVA := "user://trava.cfg"
const EMBUTIDO := "res://licenca_local.gd"
const RECADO := "user://lazer_liberado"
const SEM_NINGUEM := "user://lazer_sem_ninguem"

# Quantos erros de serial até BLOQUEAR a máquina de vez.
const MAX_ERROS := 5

# ---- Estado ------------------------------------------------------------

var _hash_serial := ""   # hash do serial certo (vem do APK)
var _salt := ""          # tempero do hash (vem do APK)
var _config_ok := false

var _erros := 0          # tentativas erradas já feitas neste aparelho
var _bloqueado := false  # máquina bloqueada de vez

var _cortina : CanvasLayer = null
var _fundo : ColorRect = null
var _centro : CenterContainer = null
var _area := Rect2()     # onde o quadro da ativação está agora
var _parados := {}       # partes do jogo que "nunca pausam", paradas pela trava (id -> modo de antes)
var _quadro := 0
var _vb : VBoxContainer = null
var _titulo : Label = null
var _msg : Label = null
var _linha : LineEdit = null
var _status : Label = null
var _botao : Button = null
var _fonte_base = null


var _trancado := false
var _liberado := false
var _pedidos := []        # permissões que o jogo pediu com a máquina trancada

func _ready() -> void:
	pause_mode = Node.PAUSE_MODE_PROCESS

	# SEM ATALHO: aqui não existe "se for o editor, não trava". Uma marca de
	# exportação escrita no preset ("editor", por exemplo) se passaria pelo
	# editor dentro do jogo pronto e abriria tudo sem serial.
	_carregar_fonte_base()
	_trancado = true
	get_tree().paused = true
	AudioServer.set_bus_mute(0, true)
	_montar_cortina()

	_carregar_embutido()
	if not _config_ok:
		_mostrar_config()
		return

	_carregar_trava()
	if _bloqueado:
		_mostrar_bloqueado()
		return

	# Já ativado nesta máquina antes? Confere o comprovante local e libera.
	if _comprovante_vale():
		_liberar()
	else:
		_mostrar_ativacao()


# ---- Serial embutido (gerado na hora de montar o APK) ------------------

func _carregar_embutido() -> void:
	var script = load(EMBUTIDO) if ResourceLoader.exists(EMBUTIDO) else null
	if script == null:
		script = load(EMBUTIDO)  # fallback: exports onde exists() do .gd não acha o .gdc
	if script == null:
		_config_ok = false
		return
	var obj = script.new()
	if not (obj.has_method("hash_serial") and obj.has_method("salt")):
		_config_ok = false
		return
	_hash_serial = str(obj.hash_serial())
	_salt = str(obj.salt())
	_config_ok = _hash_serial != "" and _salt != "" and _hash_serial.find("COLE_") == -1


# ---- Conferência do serial (offline) -----------------------------------

func _normaliza(serial: String) -> String:
	return serial.strip_edges().to_upper().replace("-", "").replace(" ", "")

func _hash_de(serial: String) -> String:
	var ctx := HashingContext.new()
	ctx.start(HashingContext.HASH_SHA256)
	ctx.update((_salt + ":" + _normaliza(serial)).to_utf8())
	return ctx.finish().hex_encode()

func _serial_confere(serial: String) -> bool:
	if not _config_ok:
		return false
	return _hash_de(serial) == _hash_serial


# ---- Guardião / gravação segura ---------------------------------------

func _guardiao():
	return get_node_or_null("/root/Guardiao")

func _carregar_cfg(cfg: ConfigFile, caminho: String) -> int:
	var g = _guardiao()
	if g and g.has_method("carregar_seguro"):
		return g.carregar_seguro(cfg, caminho)
	return cfg.load(caminho)

func _gravar_cfg(cfg: ConfigFile, caminho: String) -> void:
	var g = _guardiao()
	if g and g.has_method("gravar_seguro"):
		g.gravar_seguro(cfg, caminho)
	else:
		cfg.save(caminho)


# ---- Comprovante local (amarra ao aparelho; não pede serial todo dia) --

func _prova(device: String) -> String:
	var ctx := HashingContext.new()
	ctx.start(HashingContext.HASH_SHA256)
	ctx.update((device + "|" + _hash_serial + "|" + _salt).to_utf8())
	return ctx.finish().hex_encode()

func _gravar_comprovante() -> void:
	var cfg := ConfigFile.new()
	var device := OS.get_unique_id()
	cfg.set_value("lic", "device", device)
	cfg.set_value("lic", "prova", _prova(device))
	_gravar_cfg(cfg, ARQUIVO)

func _comprovante_vale() -> bool:
	var cfg := ConfigFile.new()
	if _carregar_cfg(cfg, ARQUIVO) != OK:
		return false
	var device := OS.get_unique_id()
	if str(cfg.get_value("lic", "device", "")) != device:
		return false
	return str(cfg.get_value("lic", "prova", "")) == _prova(device)


# ---- Camada 3: anti-tentativas / bloqueio ------------------------------

func _carregar_trava() -> void:
	var cfg := ConfigFile.new()
	if _carregar_cfg(cfg, TRAVA) != OK:
		_erros = 0
		_bloqueado = false
		return
	# A trava é por aparelho: APK copiado para outra box começa do zero nela.
	if str(cfg.get_value("trava", "device", "")) != OS.get_unique_id():
		_erros = 0
		_bloqueado = false
		return
	_erros = int(cfg.get_value("trava", "erros", 0))
	_bloqueado = bool(cfg.get_value("trava", "bloqueado", false))

func _gravar_trava() -> void:
	var cfg := ConfigFile.new()
	cfg.set_value("trava", "device", OS.get_unique_id())
	cfg.set_value("trava", "erros", _erros)
	cfg.set_value("trava", "bloqueado", _bloqueado)
	_gravar_cfg(cfg, TRAVA)

func _apagar_arquivo(caminho: String) -> void:
	var d := Directory.new()
	if d.file_exists(caminho):
		d.remove(caminho)

func _bloquear() -> void:
	_bloqueado = true
	_erros = MAX_ERROS
	_gravar_trava()
	_apagar_arquivo(ARQUIVO)   # apaga a licença: a máquina "morre" até reinstalar
	_mostrar_bloqueado()


# ---- Liberar / telas ---------------------------------------------------

func _processo_trava() -> void:
	# Reforco a cada frame: mesmo que algo tente despausar ou tocar som,
	# enquanto trancado o jogo volta a congelar e continua MUDO.
	if _trancado:
		if not get_tree().paused:
			get_tree().paused = true
		if not AudioServer.is_bus_mute(0):
			AudioServer.set_bus_mute(0, true)

func _process(_delta) -> void:
	_processo_trava()
	if _trancado:
		if _quadro % 10 == 0:
			_congelar(get_tree().root)
		_quadro += 1
		_acompanhar_a_tela()

# Atrás da trava NADA do jogo anda. As partes marcadas como "nunca pausa" seguiam
# vivas e pegavam as teclas do serial (um 5 digitado virava "crédito" e sumia do
# campo: serial certo dava errado, e errar demais bloqueia a máquina).
func _congelar(no: Node) -> void:
	if no == self:
		return
	if no.pause_mode == Node.PAUSE_MODE_PROCESS:
		var id := no.get_instance_id()
		if not _parados.has(id):
			_parados[id] = no.pause_mode
		no.pause_mode = Node.PAUSE_MODE_STOP
	for filho in no.get_children():
		_congelar(filho)

func _descongelar() -> void:
	for id in _parados:
		var no = instance_from_id(id)
		if no != null and is_instance_valid(no) and no.pause_mode == Node.PAUSE_MODE_STOP:
			no.pause_mode = _parados[id]
	_parados.clear()

func _liberar() -> void:
	_trancado = false
	_descongelar()
	_liberado = true
	_avisar_o_android(true)
	AudioServer.set_bus_mute(0, false)
	if _cortina:
		_cortina.visible = false
	get_tree().paused = false
	call_deferred("_fazer_pedidos")

# ---- Permissões do Android: só depois do ativador ---------------------
# Na montagem o Gerador troca o OS.request_permission(s) do jogo por esta função:
# com a máquina trancada o pedido espera, e o Android só pergunta depois do serial.
# nome vazio = todas as permissões do aplicativo.

func pedir_permissao(nome: String = "") -> bool:
	if not _liberado:
		if not _pedidos.has(nome):
			_pedidos.append(nome)
		return false
	var calar := _sem_ninguem()
	if nome != "":
		var inteiro := nome if "." in nome else "android.permission." + nome
		calar = [inteiro] if calar.has(inteiro) else []
	if calar.empty():
		return OS.request_permissions() if nome == "" else OS.request_permission(nome)
	for cada in calar:      # o mesmo que o jogo ouve quando alguém não permite
		get_tree().call_deferred("emit_signal", "on_request_permissions_result", cada, false)
	return false

# O aparelho acabou de ligar e abriu o jogo sozinho: não há ninguém para responder, e a
# pergunta ficaria por cima do jogo. A parte Android deixa escrito o que seria perguntado.
# Aberto à mão, ou passado o começo, o pedido segue para o Android como sempre.
func _sem_ninguem() -> Array:
	var f := File.new()
	if OS.get_ticks_msec() > 120000 or f.open(SEM_NINGUEM, File.READ) != OK:
		return []
	var nomes := Array(f.get_as_text().split("\n", false))
	f.close()
	return nomes

func _fazer_pedidos() -> void:
	var pedidos := _pedidos.duplicate()
	_pedidos.clear()
	if pedidos.has(""):
		pedidos = [""]
	for nome in pedidos:
		pedir_permissao(nome)

# Conta para a parte Android do Gerador (ferramentas_dev/ligar) se já foi ativado.
# É só um recado: ele não abre nada, quem tranca é este script.
func _avisar_o_android(ativado: bool) -> void:
	if OS.get_name() != "Android":
		return
	if ativado:
		var f := File.new()
		if f.open(RECADO, File.WRITE) == OK:
			f.store_string("1")
			f.close()
	else:
		var _e = Directory.new().remove(RECADO)
		_e = Directory.new().remove(SEM_NINGUEM)     # (o serial vai ser digitado: há alguém aqui)

func _mostrar_ativacao() -> void:
	_avisar_o_android(false)
	get_tree().paused = true
	_titulo.text = "ATIVAÇÃO"
	_msg.text = "Digite o serial desta máquina para liberar o jogo."
	_linha.visible = true
	_botao.visible = true
	_botao.disabled = false
	if _erros > 0:
		_set_status("Atenção: %d tentativa(s) errada(s). Faltam %d para BLOQUEAR a máquina." % [_erros, MAX_ERROS - _erros])
	else:
		_set_status("")
	_cortina.visible = true
	_linha.grab_focus()

func _mostrar_config() -> void:
	_avisar_o_android(false)
	get_tree().paused = true
	_titulo.text = "APP MAL CONFIGURADO"
	_msg.text = "Este jogo foi montado sem o serial embutido. Monte de novo pelo Gerador Lazer & Sport."
	_linha.visible = false
	_botao.visible = false
	_set_status("")
	_cortina.visible = true

func _mostrar_bloqueado() -> void:
	_avisar_o_android(false)
	get_tree().paused = true
	_titulo.text = "MÁQUINA BLOQUEADA"
	_titulo.add_color_override("font_color", Color(1, 0.35, 0.3))
	_msg.text = "Esta máquina foi bloqueada por tentativas erradas demais.\nPara usar de novo, reinstale o aplicativo com o serial correto."
	_linha.visible = false
	_botao.visible = false
	_set_status("")
	_cortina.visible = true


func _ao_ativar() -> void:
	if _bloqueado:
		return
	var s := _linha.text
	if _normaliza(s).length() < 4:
		_set_status("Digite o serial completo.")
		return
	_botao.disabled = true
	if _serial_confere(s):
		_erros = 0
		_gravar_trava()
		_gravar_comprovante()
		_liberar()
	else:
		_erros += 1
		_gravar_trava()
		if _erros >= MAX_ERROS:
			_bloquear()
			return
		_set_status("Serial errado. Faltam %d tentativa(s) antes de BLOQUEAR a máquina." % (MAX_ERROS - _erros))
		_botao.disabled = false
		_linha.grab_focus()

func _ao_enter(_txt: String) -> void:
	_ao_ativar()


# ---- Cortina (tela montada por código, sem .tscn) ---------------------
# Centralização robusta e adaptada à resolução real da TV.

func _montar_cortina() -> void:
	_cortina = CanvasLayer.new()
	_cortina.layer = 100000  # acima de qualquer camada do jogo (há jogo que desenha na 9999)
	add_child(_cortina)

	var fundo := ColorRect.new()
	fundo.color = Color(0.03, 0.04, 0.07, 1)
	fundo.set_anchors_and_margins_preset(Control.PRESET_WIDE)
	fundo.mouse_filter = Control.MOUSE_FILTER_STOP
	_cortina.add_child(fundo)
	_fundo = fundo

	var centro := CenterContainer.new()
	centro.set_anchors_and_margins_preset(Control.PRESET_WIDE)
	centro.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_cortina.add_child(centro)
	_centro = centro

	_vb = VBoxContainer.new()
	_vb.alignment = BoxContainer.ALIGN_CENTER
	centro.add_child(_vb)

	_titulo = _novo_label("", 64, Color(1, 0.82, 0.25))
	_titulo.align = Label.ALIGN_CENTER
	_vb.add_child(_titulo)

	_msg = _novo_label("", 34, Color(0.92, 0.94, 1))
	_msg.align = Label.ALIGN_CENTER
	_msg.autowrap = true
	_vb.add_child(_msg)

	_linha = LineEdit.new()
	_linha.max_length = 19
	_linha.align = LineEdit.ALIGN_CENTER
	_linha.placeholder_text = "XXXX-XXXX-XXXX-XXXX"
	_linha.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	_aplicar_fonte(_linha, 44)
	_linha.connect("text_entered", self, "_ao_enter")
	_vb.add_child(_linha)

	_botao = Button.new()
	_botao.text = "ATIVAR"
	_botao.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	_aplicar_fonte(_botao, 40)
	_botao.connect("pressed", self, "_ao_ativar")
	_vb.add_child(_botao)

	_status = _novo_label("", 28, Color(1, 0.6, 0.55))
	_status.align = Label.ALIGN_CENTER
	_status.autowrap = true
	_vb.add_child(_status)

	get_viewport().connect("size_changed", self, "_ajustar_tamanhos")
	call_deferred("_ajustar_tamanhos")

# O teclado do Android, aberto na tela deitada, cobria o campo: o serial era digitado
# às cegas. Com ele aberto o quadro sobe para a parte livre e o título sai.
# Em tela inteira o Android 10 ou mais antigo não diz a altura dele (vem um número
# negativo): aí o quadro fica sempre na parte que nenhum teclado cobre.
func _altura_do_teclado() -> float:
	if _linha == null or not _linha.visible or OS.get_name() != "Android":
		return 0.0
	var janela : Vector2 = OS.window_size
	var altura : float = OS.get_virtual_keyboard_height()
	if janela.y <= 0.0:
		return 0.0
	if altura < 0.0 or altura > janela.y:
		altura = janela.y * (0.6 if janela.x > janela.y else 0.45)
	return altura * get_viewport().get_visible_rect().size.y / janela.y

# A tela nas medidas em que o jogo desenha, menos o que o teclado cobre. Há jogo que
# gira a tela inteira para a TV em pé: sem esta conta o quadro saía cortado.
func _area_da_tela(teclado: float) -> Rect2:
	var vista : Vector2 = get_viewport().get_visible_rect().size
	if vista.x <= 1 or vista.y <= 1:
		vista = Vector2(1280, 720)
	vista.y = max(vista.y - teclado, 1.0)
	return get_viewport().global_canvas_transform.affine_inverse().xform(Rect2(Vector2.ZERO, vista))

func _acompanhar_a_tela() -> void:
	if _centro == null:
		return
	var teclado := _altura_do_teclado()
	var area := _area_da_tela(teclado)
	if area.is_equal_approx(_area):
		return
	_area = area
	var toda := _area_da_tela(0.0)
	_fundo.set_anchors_preset(Control.PRESET_TOP_LEFT)
	# O fundo passa MUITO das bordas: quando a janela cresce (abre pequena e vira tela cheia),
	# o quadro seguinte já sai do tamanho novo, e o jogo apareceria na sobra.
	var sobra := toda.size * 4.0
	_fundo.rect_position = toda.position - sobra
	_fundo.rect_size = toda.size + sobra * 2.0
	_titulo.visible = teclado <= 0.0
	_ajustar_tamanhos()
	_centro.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_centro.rect_position = area.position
	_centro.rect_size = area.size

func _ajustar_tamanhos() -> void:
	if _vb == null:
		return
	var tela : Vector2 = _area_da_tela(_altura_do_teclado()).size
	var escala : float = clamp(tela.y / 320.0, 0.5, 1.0)   # pouca altura livre: tudo encolhe junto
	var larg : float = clamp(tela.x * 0.8, min(320.0, tela.x * 0.95), 1100.0)
	var campo : float = min(tela.x * 0.92, 640.0)
	var alt_campo : float = clamp(tela.y * 0.09, 56.0, 110.0) * escala
	_vb.set("custom_constants/separation", int(clamp(tela.y * 0.025, 14.0, 40.0) * escala))
	_letra(_titulo, int(64 * escala))
	_letra(_msg, int(34 * escala))
	_letra(_status, int(28 * escala))
	_letra(_botao, int(40 * escala))
	var letra := int(44 * escala)
	_letra(_linha, letra)
	var serial_todo := _largura_do_serial(letra)
	if serial_todo > campo - 28.0:                          # o serial inteiro tem que aparecer no campo
		_letra(_linha, int(max(14.0, letra * (campo - 28.0) / serial_todo)))
	_titulo.rect_min_size = Vector2(larg, 0)
	_msg.rect_min_size = Vector2(larg, 0)
	_status.rect_min_size = Vector2(larg, 0)
	_linha.rect_min_size = Vector2(campo, alt_campo)
	_botao.rect_min_size = Vector2(clamp(tela.x * 0.35, min(240.0, tela.x * 0.9), 460.0), alt_campo)

func _letra(no: Control, tam: int) -> void:
	var f = no.get_font("font")
	if f is DynamicFont:
		f.size = tam

func _largura_do_serial(_tam: int) -> float:
	var f = _linha.get_font("font")
	return f.get_string_size(_linha.placeholder_text).x


# ---- Fonte / helpers de UI --------------------------------------------
# Procura uma fonte de TEXTO do próprio jogo (qualquer .ttf/.otf), para a
# tela do ativador não sair com letra minúscula na TV. Serve em todos os
# jogos (fontes/ ou fonts/), sem depender de um .tres específico.

const _R := "res" + "://"  # montado em pedaços: não vira dependência na lista da build

func _carregar_fonte_base() -> void:
	var candidatos := [
		"fonte.ttf", "fonts/padrao_g3.tres", "assets/fonts/padrao.tres",
		"fontes/titan.ttf", "fontes/titan_one.ttf",
		"fontes/bungee.ttf", "fontes/opensans.ttf",
		"fontes/Unbounded-Bold.ttf", "fontes/Sora-ExtraBold.ttf",
		"fonts/Exo2-ExtraBold.ttf", "fonts/Exo2-Bold.ttf",
		"fonts/titan.ttf", "fonts/Barlow-Bold.ttf",
	]
	for rel in candidatos:
		var caminho : String = _R + rel
		if ResourceLoader.exists(caminho):
			_fonte_base = load(caminho)
			return
	# Nada nos nomes conhecidos: varre as pastas de fonte e pega a 1ª de texto.
	var achada := _achar_fonte_ttf()
	if achada != "" and ResourceLoader.exists(achada):
		_fonte_base = load(achada)
	# Jogo sem fonte nenhuma (tudo desenhado por código): usa uma do aparelho.
	# A letra padrão do Godot 3 não aumenta e sairia minúscula na TV.
	if _fonte_base == null:
		_fonte_base = _fonte_do_aparelho()

func _fonte_do_aparelho():
	var caminhos := [
		"/system/fonts/Roboto-Bold.ttf", "/system/fonts/Roboto-Regular.ttf",
		"/system/fonts/DroidSans-Bold.ttf", "/system/fonts/DroidSans.ttf",
		"/system/fonts/NotoSans-Regular.ttf",
	]
	var windows := OS.get_environment("WINDIR").replace("\\", "/")
	if windows != "":
		for nome in ["segoeuib.ttf", "arialbd.ttf", "arial.ttf", "tahoma.ttf"]:
			caminhos.append(windows + "/Fonts/" + nome)
	caminhos.append("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
	var arquivo := File.new()
	for caminho in caminhos:
		if arquivo.file_exists(caminho):
			var dados := DynamicFontData.new()
			dados.font_path = caminho
			return dados
	return null

func _achar_fonte_ttf() -> String:
	for base in [_R + "fontes", _R + "fonts", _R + "assets/fonts", _R + "assets/fontes", _R + "ui/fontes", _R + "ui/fonts"]:
		var d := Directory.new()
		if d.open(base) != OK:
			continue
		d.list_dir_begin(true, true)
		var nome := d.get_next()
		while nome != "":
			if not d.current_is_dir():
				var low := nome.to_lower()
				if (low.ends_with(".ttf") or low.ends_with(".otf")) and low.find("simbolo") == -1 and low.find("emoji") == -1 and low.find("icon") == -1 and low.find("icone") == -1:
					d.list_dir_end()
					return base + "/" + nome
			nome = d.get_next()
		d.list_dir_end()
	return ""

func _fonte(tam: int):
	if _fonte_base == null:
		return null
	if _fonte_base is DynamicFont:
		var f : DynamicFont = _fonte_base.duplicate()
		f.size = tam
		return f
	if _fonte_base is DynamicFontData:
		var f := DynamicFont.new()
		f.font_data = _fonte_base
		f.size = tam
		return f
	return _fonte_base

func _aplicar_fonte(no: Control, tam: int) -> void:
	var f = _fonte(tam)
	if f != null:
		no.add_font_override("font", f)

func _novo_label(txt: String, tam: int, cor: Color) -> Label:
	var l := Label.new()
	l.text = txt
	_aplicar_fonte(l, tam)
	l.add_color_override("font_color", cor)
	return l

func _set_status(txt: String) -> void:
	if _status:
		_status.text = txt
