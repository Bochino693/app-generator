package br.com.lazersport.ligar;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;

/**
 * O APARELHO LIGOU: abre o jogo.
 *
 * E olha de novo aos 5, 15 e 30 segundos: a tela inicial da TV Box às vezes
 * termina de carregar depois e cobre o jogo. Com o jogo aparecendo não faz nada,
 * mesmo que haja uma pergunta do Android por cima (a do Arduino no USB): trazer
 * o jogo para a frente esconderia a pergunta.
 *
 * O jogo que traz o próprio aviso de "ligou" (Dragon Bowling, Strike Kids) abre por
 * ele; esta é a segunda garantia, que chega um pouco depois. Se o operador devolveu
 * a TV no menu do jogo, nada abre. E, como esses jogos abrem sozinhos a página
 * "tela inicial" do Android enquanto ninguém os escolhe, ela sai da frente em
 * seguida: logo depois de ligar não há ninguém ali para responder.
 *
 * O aviso é devolvido na hora: segurá-lo faria o Android achar que o jogo travou.
 */
public class Ligou extends BroadcastReceiver {
    private static final long[] DE_NOVO_MS = {5000, 15000, 30000};
    private static final long[] DEPOIS_DO_JOGO_MS = {3000, 8000, 15000, 30000, 45000, 60000, 90000};

    @Override
    public void onReceive(Context c, Intent i) {
        final Context app = c.getApplicationContext();
        Ligar.ligouEm = SystemClock.elapsedRealtime();
        Log.i(Ligar.MARCA, "o aparelho ligou (" + i.getAction() + ")");
        boolean doJogo = false;
        if (app instanceof Ligar) {
            if (((Ligar) app).devolvida()) {
                Log.i(Ligar.MARCA, "a TV foi devolvida no menu do jogo: nada abre");
                return;
            }
            doJogo = ((Ligar) app).jogoAbre();
        }
        if (!Ligar.telaCriada && !doJogo) {
            abrir(app);
        }
        Handler relogio = new Handler(Looper.getMainLooper());
        for (long espera : doJogo ? DEPOIS_DO_JOGO_MS : DE_NOVO_MS) {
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
