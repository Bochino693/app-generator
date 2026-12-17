package br.com.lazersport.kids;

import android.app.Activity;
import android.app.role.RoleManager;
import android.content.Intent;

/**
 * Android 10 ou mais novo: a tela inicial é um "papel" do sistema, e existe uma
 * pergunta pronta para pedir esse papel. Fica numa classe à parte porque o
 * Android mais antigo nem conhece o RoleManager: lá esta classe nunca é carregada.
 */
final class Papel {
    private Papel() {
    }

    /** Mostra a pergunta do sistema. Devolve false se este aparelho não tem essa pergunta. */
    static boolean pedir(Activity tela) {
        try {
            RoleManager papeis = (RoleManager) tela.getSystemService(Activity.ROLE_SERVICE);
            if (papeis == null || !papeis.isRoleAvailable(RoleManager.ROLE_HOME)) {
                return false;
            }
            if (papeis.isRoleHeld(RoleManager.ROLE_HOME)) {
                return true;
            }
            Intent pergunta = papeis.createRequestRoleIntent(RoleManager.ROLE_HOME);
            if (pergunta.resolveActivity(tela.getPackageManager()) == null) {
                return false;
            }
            tela.startActivityForResult(pergunta, 7193);
            return true;
        } catch (Throwable erro) {
            return false;
        }
    }
}
