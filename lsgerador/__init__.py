"""Gerador Lazer & Sport: monta o jogo de UMA máquina (APK ou EXE) com o serial dela.

O programa conversa com o site (gera ou acha o serial), baixa o código do
jogo do GitHub (pelo link temporário que o site entrega), grava SÓ o hash
do serial dentro do jogo, liga a criptografia dos scripts e chama o Godot.
No fim desfaz tudo na cópia do código, confere o arquivo pronto e registra
no histórico do site.
"""

VERSAO = "2.0.0"
NOME = "Gerador Lazer & Sport"
