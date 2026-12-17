package br.com.lazersport.kids;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;

/**
 * A porta de entrada da tecla Home: o Android abre esta tela (ao ligar a TV Box
 * e a cada Home) e ela só faz uma coisa -- abre o jogo e sai da frente.
 *
 * É uma tela à parte, e não o próprio jogo, para o modo quiosque poder ser
 * desligado (a tela é desativada) sem o jogo sumir da lista de apps.
 *
 * SAÍDA DE EMERGÊNCIA: se o jogo não conseguir ficar aberto (fecha sozinho logo
 * depois de abrir, várias vezes seguidas), esta tela se desliga e a TV Box volta
 * para a tela inicial de fábrica -- senão o aparelho ficaria preso tentando
 * abrir o jogo. Quando o jogo abrir de novo com o quiosque ligado, ela volta.
 *
 * A conta não usa relógio (TV Box sem internet liga sempre na mesma data e hora):
 * conta as aberturas SEGUIDAS em que o jogo não chegou a ficar 20 segundos aberto.
 * Quem zera a conta é o próprio jogo, depois desses 20 segundos (Quiosque).
 */
public class Inicio extends Activity {
    private static final String NOTAS = "lazer_quiosque";
    private static final int TENTATIVAS = 5;  // aberturas seguidas sem o jogo ficar aberto = o jogo não abre

    @Override
    protected void onCreate(Bundle guardado) {
        super.onCreate(guardado);
        try {
            if (jogoNaoAbre()) {
                Log.w(Quiosque.MARCA, "o jogo nao esta ficando aberto: modo quiosque desligado ate ele abrir de novo");
                Quiosque.ligar(this, false);
            } else {
                abrirOJogo();
            }
        } catch (Throwable erro) {
            Log.w(Quiosque.MARCA, "inicio", erro);
        }
        finish();
    }

    /**
     * Leva o jogo para a frente: o que já está aberto, ou um novo se não há nenhum.
     *
     * Dois cuidados, os dois vistos de verdade no emulador:
     *
     * 1. NUNCA uma segunda cópia do jogo por cima da primeira. Até o Android 11 a tela do Godot é uma
     *    tela comum, e o Android abre OUTRA por cima quando o pedido não é idêntico ao que abriu a
     *    primeira (cada lista de apps monta o seu) -- e o Godot cai com duas no mesmo processo. O
     *    SINGLE_TOP diz "se ela já é a de cima, é ela mesma": nunca nasce a segunda.
     *
     * 2. O pedido é o mesmo de uma lista de apps comum (abrir + lista de apps + a tela), sem mais nada.
     *
     * (O que impede o Android 8 a 11 de confundir esta tela com o jogo ao ligar o aparelho está no
     * manifesto: a taskAffinity vazia desta tela.)
     */
    private void abrirOJogo() {
        PackageManager pm = getPackageManager();
        Intent achado = pm.getLaunchIntentForPackage(getPackageName());
        if (achado == null && Build.VERSION.SDK_INT >= 21) {
            achado = pm.getLeanbackLaunchIntentForPackage(getPackageName());
        }
        Intent jogo = new Intent(Intent.ACTION_MAIN);
        jogo.addCategory(Intent.CATEGORY_LAUNCHER);
        if (achado != null && achado.getComponent() != null) {
            jogo.setComponent(achado.getComponent());
        } else {
            jogo.setClassName(this, "com.godot.game.GodotApp");
        }
        jogo.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        startActivity(jogo);
        overridePendingTransition(0, 0);  // sem animação de troca de tela: o jogo só aparece
    }

    /** Conta as aberturas seguidas em que o jogo estava FECHADO e não chegou a ficar aberto. */
    private boolean jogoNaoAbre() {
        SharedPreferences notas = getSharedPreferences(NOTAS, Context.MODE_PRIVATE);
        if (Quiosque.jogoAberto) {  // Home apertado com o jogo aberto: não é falha
            return false;
        }
        int vezes = notas.getInt("vezes", 0) + 1;
        if (vezes >= TENTATIVAS) {
            notas.edit().remove("vezes").commit();
            return true;
        }
        notas.edit().putInt("vezes", vezes).commit();
        return false;
    }

    /** O jogo ficou aberto: a conta recomeça. */
    static void zerarTentativas(Context contexto) {
        contexto.getSharedPreferences(NOTAS, Context.MODE_PRIVATE).edit().remove("vezes").apply();
    }
}
