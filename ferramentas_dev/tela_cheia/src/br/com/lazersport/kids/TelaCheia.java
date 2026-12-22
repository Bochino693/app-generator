package br.com.lazersport.kids;

import android.app.Activity;
import android.os.Build;
import android.util.Log;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.view.WindowInsets;
import android.view.WindowManager;

import org.godotengine.godot.Godot;
import org.godotengine.godot.plugin.GodotPlugin;

/**
 * O jogo na TELA INTEIRA da TV Box: sem barra do sistema, sem margem guardada para ela, e também na
 * moldura preta ("overscan") que o Android da TV deixa em volta da imagem.
 *
 * É o que o roteiro de APK do Super Boxing e o do Swish Arena fazem reescrevendo a tela que abre o jogo
 * (GodotApp.java) e montando tudo pelo Gradle. O Gerador não recompila o motor: faz o mesmo daqui, como
 * um complemento do Godot, que é avisado quando a tela do jogo abre e quando ela volta para a frente.
 *
 * Nenhum erro escapa: um erro de Java aqui derrubaria o jogo.
 */
public class TelaCheia extends GodotPlugin {
    private static final String MARCA = "LazerTelaCheia";

    private static final int SEM_BARRAS = View.SYSTEM_UI_FLAG_LAYOUT_STABLE
            | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
            | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
            | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
            | View.SYSTEM_UI_FLAG_FULLSCREEN
            | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY;

    public TelaCheia(Godot godot) {
        super(godot);
    }

    @Override
    public String getPluginName() {
        return MARCA;
    }

    @Override
    public View onMainCreate(final Activity tela) {
        try {
            tela.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            tela.getWindow().getDecorView().getViewTreeObserver().addOnWindowFocusChangeListener(
                    new ViewTreeObserver.OnWindowFocusChangeListener() {
                        @Override
                        public void onWindowFocusChanged(boolean naFrente) {
                            if (naFrente) {
                                ocupar(tela);
                            }
                        }
                    });
        } catch (Throwable erro) {
            Log.w(MARCA, "abrir", erro);
        }
        ocupar(tela);
        return null;
    }

    @Override
    public void onMainResume() {
        ocupar(getActivity());
    }

    private static void ocupar(Activity tela) {
        if (tela == null) {
            return;
        }
        try {
            tela.getWindow().addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN
                    | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                    | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS
                    | WindowManager.LayoutParams.FLAG_LAYOUT_IN_OVERSCAN);
            tela.getWindow().getDecorView().setSystemUiVisibility(SEM_BARRAS);
            ViewGroup conteudo = (ViewGroup) tela.findViewById(android.R.id.content);
            View area = conteudo != null && conteudo.getChildCount() > 0 ? conteudo.getChildAt(0) : null;
            if (area == null) {
                return;
            }
            area.setPadding(0, 0, 0, 0);
            if (Build.VERSION.SDK_INT >= 20) {
                area.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
                    @Override
                    public WindowInsets onApplyWindowInsets(View v, WindowInsets margens) {
                        v.setPadding(0, 0, 0, 0);
                        return margens;
                    }
                });
            }
        } catch (Throwable erro) {
            Log.w(MARCA, "ocupar", erro);
        }
    }
}
