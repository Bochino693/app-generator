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
 * termina de carregar depois e aparece por cima. Com o jogo já na frente (ele é
 * a tela inicial, ou a própria TV Box o abriu), não faz nada.
 */
public class Ligou extends BroadcastReceiver {
    private static final long[] DE_NOVO_MS = {5000, 15000, 30000};

    @Override
    public void onReceive(Context c, Intent i) {
        final Context app = c.getApplicationContext();
        final PendingResult fim = goAsync();
        Log.i(Ligar.MARCA, "o aparelho ligou (" + i.getAction() + ")");
        if (!Ligar.telaCriada) {
            abrir(app);
        }
        Handler relogio = new Handler(Looper.getMainLooper());
        for (int n = 0; n < DE_NOVO_MS.length; n++) {
            final boolean ultima = n == DE_NOVO_MS.length - 1;
            relogio.postDelayed(new Runnable() {
                @Override
                public void run() {
                    if (!Ligar.naFrente) {
                        abrir(app);
                    }
                    if (ultima) {
                        fim.finish();
                    }
                }
            }, DE_NOVO_MS[n]);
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
