extends RefCounted

# ===== EXEMPLO (placeholder) — NÃO é o serial de verdade =====
# Substituído na hora de montar pelo tools\preparar_licenca.ps1 -Serial <senha>.
# NÃO comite a versão preenchida (ela tem o hash do serial da máquina).

func hash_serial() -> String: return "COLE_rode_tools_preparar_licenca_ps1_com_o_serial"
func salt() -> String: return "COLE"
