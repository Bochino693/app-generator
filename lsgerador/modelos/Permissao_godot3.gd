extends Reference
## As permissões que o jogo pede ao Android, no APK gerado SEM a trava do serial.
##
## O Gerador Lazer & Sport põe este script só na montagem e troca por ele o
## OS.request_permission(s) do jogo (com a trava, quem faz isso é o Licenca.gd, e
## com as mesmas regras). O repositório do jogo não muda.
##
## O aparelho acabou de ligar e abriu o jogo sozinho: não há ninguém para responder, e
## a pergunta ficaria por cima do jogo. A parte Android (ferramentas_dev/ligar) deixa
## escrito o que seria perguntado. Aberto à mão, ou passado o começo, o pedido segue
## para o Android como sempre.

const SEM_NINGUEM := "user://lazer_sem_ninguem"

static func pedir_permissao(nome: String = "") -> bool:
	var calar := _sem_ninguem()
	if nome != "":
		var inteiro := nome if "." in nome else "android.permission." + nome
		calar = [inteiro] if calar.has(inteiro) else []
	if calar.empty():
		return OS.request_permissions() if nome == "" else OS.request_permission(nome)
	for cada in calar:      # o mesmo que o jogo ouve quando alguém não permite
		Engine.get_main_loop().call_deferred("emit_signal", "on_request_permissions_result", cada, false)
	return false

static func _sem_ninguem() -> Array:
	var f := File.new()
	if OS.get_ticks_msec() > 120000 or f.open(SEM_NINGUEM, File.READ) != OK:
		return []
	var nomes := Array(f.get_as_text().split("\n", false))
	f.close()
	return nomes
