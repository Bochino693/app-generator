package org.godotengine.godot.plugin;

import android.app.Activity;
import android.view.View;

import java.util.List;

import org.godotengine.godot.Godot;

/**
 * Só para compilar: as assinaturas do GodotPlugin do Godot 3.6 que o complemento usa.
 * A classe de verdade já está dentro do APK (não entra no complemento); os testes do
 * Gerador conferem que o complemento só chama o que está nesta lista.
 */
public abstract class GodotPlugin {
    public GodotPlugin(Godot godot) {
    }

    protected Activity getActivity() {
        return null;
    }

    public View onMainCreate(Activity activity) {
        return null;
    }

    public void onMainResume() {
    }

    public void onMainDestroy() {
    }

    public abstract String getPluginName();

    public List<String> getPluginMethods() {
        return null;
    }
}
