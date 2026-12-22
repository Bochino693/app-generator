package br.com.lazersport.kids;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.Process;
import android.util.Log;

import java.util.Arrays;
import java.util.List;

import org.godotengine.godot.Godot;
import org.godotengine.godot.plugin.GodotPlugin;

/**
 * O MODO QUIOSQUE dos jogos da Lazer &amp; Sport: o jogo como TELA INICIAL da TV Box.
 *
 * O Android não deixa um app abrir sozinho só por estar instalado; o que ele
 * abre ao ligar (e na tecla Home) é a "tela inicial". Este complemento deixa o
 * jogo ser essa tela -- e deixar de ser, pelas configurações do próprio jogo.
 *
 * No GDScript ele aparece como Engine.get_singleton("LazerQuiosque"), com:
 *   definir(ligado)     liga/desliga o jogo como candidato a tela inicial;
 *   e_inicio()          true se o jogo JÁ É a tela inicial escolhida;
 *   escolher_inicio()   abre a pergunta do Android "qual tela inicial usar".
 *
 * Nenhum método deixa um erro escapar: um erro de Java aqui derrubaria o jogo.
 */
public class Quiosque extends GodotPlugin {
    static final String MARCA = "LazerQuiosque";

    /** Fica true enquanto o jogo está aberto neste processo (a Inicio consulta). */
    static volatile boolean jogoAberto = false;

    /** Depois deste tempo aberto, o jogo "abriu de verdade": a conta da saída de emergência zera. */
    private static final long ABRIU_MS = 20 * 1000;

    /** O jogo já ficou aberto esse tempo? (antes disso o motor pode nem ter terminado de subir) */
    private volatile boolean ficouAberto = false;

    public Quiosque(Godot godot) {
        super(godot);
        jogoAberto = true;
        try {
            new Handler(Looper.getMainLooper()).postDelayed(new Runnable() {
                @Override
                public void run() {
                    ficouAberto = true;
                    try {
                        Activity tela = getActivity();
                        if (tela != null) {
                            Inicio.zerarTentativas(tela.getApplicationContext());
                        }
                    } catch (Throwable erro) {
                        Log.w(MARCA, "abriu", erro);
                    }
                }
            }, ABRIU_MS);
        } catch (Throwable erro) {
            Log.w(MARCA, "relogio", erro);
        }
    }

    /**
     * O Android está fechando a tela do jogo (ao ligar o aparelho ele às vezes fecha e abre de novo).
     *
     * Com o motor ainda subindo, a desmontagem do Godot CAI -- e, quando cai o app que é a tela inicial,
     * o Android esquece que ele era a tela inicial e passa a perguntar qual usar. O processo ia acabar
     * de qualquer jeito logo depois: acabando antes, limpo, não há queda e o jogo abre de novo sozinho.
     */
    @Override
    public void onMainDestroy() {
        if (!ficouAberto) {
            Log.i(MARCA, "fechado antes de acabar de abrir: saindo sem desmontar o motor");
            Process.killProcess(Process.myPid());
        }
    }

    @Override
    public String getPluginName() {
        return MARCA;
    }

    @Override
    public List<String> getPluginMethods() {
        return Arrays.asList("definir", "e_inicio", "escolher_inicio");
    }

    /** A pergunta "quem atende a tecla Home?". */
    static Intent telaInicial() {
        Intent casa = new Intent(Intent.ACTION_MAIN);
        casa.addCategory(Intent.CATEGORY_HOME);
        return casa;
    }

    /** O pacote que hoje atende a tecla Home ("android" = ninguém fixo: o Android pergunta). */
    static String donoDaTelaInicial(PackageManager pm) {
        ResolveInfo achado = pm.resolveActivity(telaInicial(), PackageManager.MATCH_DEFAULT_ONLY);
        if (achado == null || achado.activityInfo == null || achado.activityInfo.packageName == null) {
            return "";
        }
        return achado.activityInfo.packageName;
    }

    /** Liga ou desliga a Inicio (a porta de entrada da tecla Home) sem fechar o jogo. */
    static void ligar(Activity tela, boolean ligado) {
        PackageManager pm = tela.getPackageManager();
        ComponentName inicio = new ComponentName(tela, Inicio.class);
        int quero = ligado ? PackageManager.COMPONENT_ENABLED_STATE_ENABLED
                : PackageManager.COMPONENT_ENABLED_STATE_DISABLED;
        // (no manifesto a Inicio vem DESLIGADA: o quiosque só existe depois que o jogo abre e pede)
        if (pm.getComponentEnabledSetting(inicio) != quero) {
            pm.setComponentEnabledSetting(inicio, quero, PackageManager.DONT_KILL_APP);
        }
        if (!ligado) {
            // desligado, o jogo também deixa de ser a tela inicial ESCOLHIDA: a escolha antiga não
            // fica guardada no Android
            try {
                pm.clearPackagePreferredActivities(tela.getPackageName());
            } catch (Throwable erro) {
                Log.w(MARCA, "escolha antiga", erro);
            }
        }
    }

    public void definir(boolean ligado) {
        try {
            Activity tela = getActivity();
            if (tela != null) {
                ligar(tela, ligado);
            }
        } catch (Throwable erro) {
            Log.w(MARCA, "definir", erro);
        }
    }

    public boolean e_inicio() {
        try {
            Activity tela = getActivity();
            return tela != null && tela.getPackageName().equals(donoDaTelaInicial(tela.getPackageManager()));
        } catch (Throwable erro) {
            Log.w(MARCA, "e_inicio", erro);
            return false;
        }
    }

    public void escolher_inicio() {
        final Activity tela = getActivity();
        if (tela == null) {
            return;
        }
        tela.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                try {
                    perguntar(tela);
                } catch (Throwable erro) {
                    Log.w(MARCA, "escolher_inicio", erro);
                }
            }
        });
    }

    /**
     * Leva o operador até a escolha da tela inicial, do jeito que cada Android tem:
     *   Android 10 ou mais novo: a pergunta pronta "usar este app como tela inicial?";
     *   ninguém fixo (o comum logo depois de instalar): a tecla Home, e o Android pergunta;
     *   outra tela inicial já fixa: a página "App de início" das configurações.
     */
    static void perguntar(Activity tela) {
        PackageManager pm = tela.getPackageManager();
        String dono = donoDaTelaInicial(pm);
        if (tela.getPackageName().equals(dono)) {
            return; // já é o jogo
        }
        if (Build.VERSION.SDK_INT >= 29 && Papel.pedir(tela)) {
            return;
        }
        boolean outraFixa = dono.length() > 0 && !"android".equals(dono);
        if (outraFixa && Build.VERSION.SDK_INT >= 21) {
            Intent ajustes = new Intent("android.settings.HOME_SETTINGS");
            if (ajustes.resolveActivity(pm) != null) {
                tela.startActivity(ajustes);
                return;
            }
        }
        Intent casa = telaInicial();
        casa.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        tela.startActivity(casa);
    }
}
