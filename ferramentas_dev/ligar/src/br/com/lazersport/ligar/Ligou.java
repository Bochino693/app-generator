package br.com.lazersport.ligar;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

/**
 * O APARELHO LIGOU: abre o jogo.
 *
 * E olha de novo aos 5, 15 e 30 segundos: a tela inicial da TV Box às vezes
 * termina de carregar depois e cobre o jogo. Com o jogo aparecendo não faz nada,
 * mesmo que haja uma pergunta do Android por cima (a do Arduino no USB): trazer
 * o jogo para a frente esconderia a pergunta.
 *
 * O aviso é devolvido na hora: segurá-lo faria o Android achar que o jogo travou.
 */
public class Ligou extends BroadcastReceiver {
    private static final long[] DE_NOVO_MS = {5000, 15000, 30000};

    @Override
    public void onReceive(Context c, Intent i) {
        final Context app = c.getApplicationContext();
        Log.i(Ligar.MARCA, "o aparelho ligou (" + i.getAction() + ")");
        if (!Ligar.telaCriada) {
            abrir(app);
        }
        Handler relogio = new Handler(Looper.getMainLooper());
        for (long espera : DE_NOVO_MS) {
            relogio.postDelayed(new Runnable() {
                @Override
                public void run() {
                    if (!Ligar.aparece && !Ligar.pedindo) {
                        abrir(app);
                    }
                }
            }, espera);
        }
    }

    private static void abrir(Context app) {
        try {
            Log.i(Ligar.MARCA, "abrindo o jogo: " + Ligar.abrirJogo(app));
        } catch (Throwable erro) {
            Log.w(Ligar.MARCA, "abrir o jogo", erro);
        }
    }
}
