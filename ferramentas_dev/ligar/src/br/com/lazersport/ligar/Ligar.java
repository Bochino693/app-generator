package br.com.lazersport.ligar;

import android.app.Activity;
import android.app.Application;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.PermissionInfo;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Log;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * O JOGO LIGA COM A TV BOX, E NADA É PERGUNTADO ANTES DO ATIVADOR.
 *
 * O Gerador Lazer &amp; Sport põe esta peça em todo APK. Ela é a "aplicação" do
 * jogo (o Android a cria antes de qualquer tela) e cuida de duas coisas:
 *
 * 1. LIGAR: o aviso de "ligou" do Android chega na Ligou, que abre o jogo. Até o
 *    Android 9 isso basta. Do 10 em diante o Android só deixa um app abrir
 *    sozinho com "Sobrepor a outros apps" permitido: a página dessa permissão é
 *    aberta uma vez, logo depois da ativação, com o operador ainda na frente da
 *    máquina. Nunca no meio de uma partida: só nos primeiros segundos. Nunca com
 *    o aparelho acabando de ligar (há TV Box que abre o jogo por conta própria, e
 *    não haveria ninguém ali para responder), nem se o jogo já é a tela inicial.
 *
 * 2. DEPOIS DO ATIVADOR: enquanto o serial não foi digitado, as portas do jogo
 *    por onde o Android faz perguntas (usar o Arduino que está no USB, ser a
 *    tela inicial) ficam desligadas, e voltam a ser como eram na ativação.
 *
 * 3. LIGANDO SOZINHO, NENHUMA PERGUNTA: há jogo que pede a câmera ou as fotos toda
 *    vez que abre. Se o operador negou, fechou a pergunta ou permitiu só algumas
 *    fotos, o Android perguntava de novo a cada ligada, por cima do jogo, sem
 *    ninguém ali para responder. Nessa abertura a peça deixa um recado para a trava
 *    (SEM_NINGUEM), e ela não passa o pedido adiante. Aberto à mão, pergunta.
 *
 * A tela inicial que o jogo traz volta SEMPRE a ser como era: no Dragon Bowling e
 * no Strike Kids, desligada quer dizer "o operador devolveu a TV", e aí nem o
 * "ligou" nem o guarda do próprio jogo trazem o jogo para a frente. É por isso que
 * a Ligou também olha isso (devolvida). E a única tela inicial do aparelho não é
 * desligada nem antes do ativador: a TV Box preparada pelo PREPARAR_TV.bat de um
 * jogo está com a de fábrica desligada, e ficaria sem nenhuma.
 *
 * Quem diz que o jogo está liberado é a trava: ela grava o arquivo LIBERADO na
 * pasta do jogo. Esse arquivo não abre nada: sem o serial a trava continua lá.
 * APK gerado sem a trava traz isso escrito no manifesto.
 *
 * Nenhum método deixa um erro escapar: um erro de Java aqui derrubaria o jogo.
 */
public class Ligar extends Application {
    static final String MARCA = "LazerLigar";
    private static final String LIBERADO = "lazer_liberado";
    /** No manifesto: "sim" se o APK foi gerado sem a trava. */
    private static final String SEM_TRAVA = "br.com.lazersport.ligar.SEM_TRAVA";
    /** No manifesto: "sim" se o jogo traz o próprio aviso de "ligou". */
    private static final String JOGO_ABRE = "br.com.lazersport.ligar.JOGO_ABRE";
    private static final String GUARDADO = "lazer_ligar";
    /** Recado para a trava: as permissões que fariam o Android perguntar, numa abertura sem ninguém na frente. */
    private static final String SEM_NINGUEM = "lazer_sem_ninguem";
    private static final String USB = "android.hardware.usb.action.USB_DEVICE_ATTACHED";

    private static final long OLHAR_MS = 1000;
    /** O jogo tem que estar na frente, sem nenhuma pergunta aberta, há este tempo: as perguntas do
     *  próprio jogo (câmera, Arduino) vêm uma atrás da outra, e esta fica para depois delas. */
    private static final long SOSSEGO_MS = 8000;
    /** Depois disto (da abertura ou da ativação) não pede mais nada: pode haver alguém jogando. */
    private static final long PRAZO_MS = 90 * 1000;
    /** O aparelho acabou de ligar: o jogo pode ter sido aberto por ele, sem ninguém na frente da máquina. */
    private static final long ACABOU_DE_LIGAR_MS = 3 * 60 * 1000;
    /** Quantas vezes a página é aberta, no total, se o operador não permitir. */
    private static final int VEZES = 3;

    /** O comprovante da trava: se existe, a máquina já foi ativada um dia. */
    private static final String COMPROVANTE = "licenca.cfg";
    /** Com o comprovante e sem o recado (o APK foi trocado por um novo), espera a trava decidir. */
    private static final long TRAVA_DECIDE_MS = 20 * 1000;

    static volatile boolean telaCriada = false;
    static volatile boolean naFrente = false;
    /** A tela do jogo aparece, mesmo com uma pergunta pequena do Android por cima dela. */
    static volatile boolean aparece = false;
    /** A página do "sobrepor" foi aberta por aqui: o jogo não volta para cima dela. */
    static volatile boolean pedindo = false;
    /** Quando chegou o aviso de "ligou" (0: não chegou neste processo). */
    static volatile long ligouEm = 0;

    private final Handler relogio = new Handler(Looper.getMainLooper());
    private Activity tela;
    private List<ComponentName> asPortas;
    private boolean liberado;
    private boolean pedido = false;
    /** O serial foi digitado nesta abertura: o operador está na frente da máquina. */
    private boolean ativadoAgora = false;
    /** APK sem a trava, aberto pela primeira vez: quem instalou está na frente da máquina. */
    private boolean estreia = false;
    private long desde;
    private long sossegadoDesde;

    @Override
    public void onCreate() {
        super.onCreate();
        try {
            if (!processoDoJogo()) {
                return;
            }
            liberado = estaLiberado();
            desde = SystemClock.elapsedRealtime();
            SharedPreferences p = getSharedPreferences(GUARDADO, MODE_PRIVATE);
            estreia = "sim".equals(noManifesto(SEM_TRAVA)) && !p.getBoolean("aberto", false);
            if (estreia) {
                p.edit().putBoolean("aberto", true).apply();
            }
            if (liberado) {
                abrirPortas();
            } else if (!new File(getFilesDir(), COMPROVANTE).exists()) {
                fecharPortas();     // (desligar a tela inicial de máquina já ativada faria a TV Box perguntar de novo qual usar)
            }
            registerActivityLifecycleCallbacks(new Telas());
        } catch (Throwable erro) {
            Log.w(MARCA, "comeco", erro);
        }
    }

    /** O Godot reinicia o jogo por outro processo (ProcessPhoenix): nele não há nada a fazer. */
    private boolean processoDoJogo() {
        try {
            java.io.FileInputStream f = new java.io.FileInputStream("/proc/self/cmdline");
            byte[] b = new byte[256];
            int n = f.read(b);
            f.close();
            String nome = new String(b, 0, Math.max(n, 0), "UTF-8");
            int fim = nome.indexOf('\0');
            return getPackageName().equals(fim < 0 ? nome.trim() : nome.substring(0, fim));
        } catch (Throwable erro) {
            return true;
        }
    }

    private String noManifesto(String nome) {
        try {
            Bundle b = getPackageManager().getApplicationInfo(getPackageName(), PackageManager.GET_META_DATA).metaData;
            Object v = b == null ? null : b.get(nome);
            return v == null ? "" : v.toString();
        } catch (Throwable erro) {
            return "";
        }
    }

    private boolean estaLiberado() {
        return "sim".equals(noManifesto(SEM_TRAVA)) || new File(getFilesDir(), LIBERADO).exists();
    }

    // ------------------------------------------------------------ as telas do jogo
    private final class Telas implements ActivityLifecycleCallbacks {
        @Override
        public void onActivityCreated(Activity a, Bundle b) {
            telaCriada = true;
            avisarSeNaoHaNinguem();     // (antes de o Godot começar: a trava lê quando o jogo pede a permissão)
        }

        @Override
        public void onActivityStarted(Activity a) {
            aparece = true;
        }

        @Override
        public void onActivityResumed(Activity a) {
            naFrente = true;
            pedindo = false;
            tela = a;
            sossegadoDesde = SystemClock.elapsedRealtime();
            relogio.removeCallbacks(olhar);
            relogio.postDelayed(olhar, OLHAR_MS);
        }

        @Override
        public void onActivityPaused(Activity a) {
            naFrente = false;
            relogio.removeCallbacks(olhar);
        }

        @Override
        public void onActivityStopped(Activity a) {
            aparece = false;
        }

        @Override
        public void onActivitySaveInstanceState(Activity a, Bundle b) {
        }

        @Override
        public void onActivityDestroyed(Activity a) {
            if (a == tela) {
                tela = null;
                telaCriada = false;
            }
        }
    }

    private final Runnable olhar = new Runnable() {
        @Override
        public void run() {
            boolean continua = true;
            try {
                continua = umaOlhada();
            } catch (Throwable erro) {
                Log.w(MARCA, "olhada", erro);
            }
            if (continua && naFrente) {
                relogio.postDelayed(this, OLHAR_MS);
            }
        }
    };

    /** false = não há mais nada a esperar nesta abertura. */
    private boolean umaOlhada() {
        long agora = SystemClock.elapsedRealtime();
        if (!liberado) {
            if (!estaLiberado()) {
                if (agora - desde < TRAVA_DECIDE_MS && new File(getFilesDir(), COMPROVANTE).exists()) {
                    return true;
                }
                fecharPortas();     // há jogo que religa a tela inicial dele logo que abre (o quiosque dos Kids)
                return true;
            }
            liberado = true;
            ativadoAgora = true;
            desde = agora;
            sossegadoDesde = agora;
            Log.i(MARCA, "ativado: as perguntas do Android estao liberadas");
            abrirPortas();
        }
        if (!estaLiberado()) {      // (a trava não aceitou a ativação guardada: voltou a pedir o serial)
            liberado = false;
            return true;
        }
        if (pedido || Build.VERSION.SDK_INT < 29 || agora - desde > PRAZO_MS || podeAbrirSozinho()) {
            return false;
        }
        if (tela == null || !tela.hasWindowFocus()) {   // há uma pergunta aberta por cima
            sossegadoDesde = agora;
            return true;
        }
        if (agora - sossegadoDesde < SOSSEGO_MS) {
            return true;
        }
        pedido = true;
        if (temAlguemNaFrente() && !jaEhATelaInicial()) {
            pedirSobrepor(tela);
        } else {
            Log.i(MARCA, "nao pede o 'sobrepor': " + (temAlguemNaFrente() ? "o jogo e a tela inicial" : "acabou de ligar"));
        }
        return false;
    }

    // ------------------------------------------------------------ abrir sozinho no Android 10+
    boolean podeAbrirSozinho() {
        try {
            return Build.VERSION.SDK_INT < 29 || Settings.canDrawOverlays(this);
        } catch (Throwable erro) {
            return false;
        }
    }

    /** O serial acabou de ser digitado, é a primeira abertura do jogo, ou o aparelho já está ligado há um tempo. */
    private boolean temAlguemNaFrente() {
        return ativadoAgora || SystemClock.elapsedRealtime() > ACABOU_DE_LIGAR_MS
                || getSharedPreferences(GUARDADO, MODE_PRIVATE).getInt("vezes", 0) == 0;
    }

    // ------------------------------------------------------------ as permissões que o jogo pede ao abrir
    private void avisarSeNaoHaNinguem() {
        try {
            long agora = SystemClock.elapsedRealtime();
            boolean ligando = agora < ACABOU_DE_LIGAR_MS || (ligouEm > 0 && agora - ligouEm < ACABOU_DE_LIGAR_MS);
            // (com a trava, liberado na hora de abrir = ativado numa abertura anterior)
            String perguntas = ligando && !estreia && estaLiberado() ? perguntariam() : "";
            File recado = new File(getFilesDir(), SEM_NINGUEM);
            if (perguntas.isEmpty()) {
                recado.delete();
                return;
            }
            FileOutputStream f = new FileOutputStream(recado);
            f.write(perguntas.getBytes("UTF-8"));
            f.close();
            Log.i(MARCA, "ligando sozinho, nao pergunta: " + perguntas.trim().replace('\n', ' '));
        } catch (Throwable erro) {
            Log.w(MARCA, "sem ninguem", erro);
        }
    }

    /** As permissões deste jogo que o Android ainda perguntaria, uma por linha. */
    private String perguntariam() throws PackageManager.NameNotFoundException {
        StringBuilder r = new StringBuilder();
        PackageManager pm = getPackageManager();
        String[] todas = pm.getPackageInfo(getPackageName(), PackageManager.GET_PERMISSIONS).requestedPermissions;
        for (String nome : todas == null || Build.VERSION.SDK_INT < 23 ? new String[0] : todas) {
            boolean pergunta;
            if ("android.permission.MANAGE_EXTERNAL_STORAGE".equals(nome)) {    // (o Godot abre uma página para esta)
                pergunta = Build.VERSION.SDK_INT >= 30 && !Environment.isExternalStorageManager();
            } else {
                pergunta = checkSelfPermission(nome) != PackageManager.PERMISSION_GRANTED && perigosa(pm, nome);
            }
            if (pergunta) {
                r.append(nome).append('\n');
            }
        }
        return r.toString();
    }

    private static boolean perigosa(PackageManager pm, String nome) {
        try {
            return (pm.getPermissionInfo(nome, 0).protectionLevel & PermissionInfo.PROTECTION_MASK_BASE)
                    == PermissionInfo.PROTECTION_DANGEROUS;
        } catch (Throwable erro) {
            return false;       // (permissão que este Android não conhece: ele não pergunta)
        }
    }

    private void pedirSobrepor(Activity a) {
        SharedPreferences p = getSharedPreferences(GUARDADO, MODE_PRIVATE);
        int vezes = p.getInt("vezes", 0);
        if (vezes >= VEZES) {
            return;
        }
        Intent dele = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName()));
        boolean abriu = abrir(a, dele) || abrir(a, new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION));
        Log.i(MARCA, "pedindo 'sobrepor a outros apps' para ligar com o aparelho: " + (abriu ? "aberto" : "sem essa pagina"));
        if (!abriu) {
            return;
        }
        pedindo = true;
        p.edit().putInt("vezes", vezes + 1).apply();
        // (do Android 11 em diante essa página abre na lista de aplicativos, mesmo pedindo a deste jogo)
        final String aviso = Build.VERSION.SDK_INT >= 30
                ? "Toque em " + getApplicationInfo().loadLabel(getPackageManager()) + ", permita e aperte VOLTAR"
                : "Para o jogo abrir sozinho ao ligar: permita e aperte VOLTAR.";
        Toast.makeText(this, aviso, Toast.LENGTH_LONG).show();
        relogio.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (!naFrente && !podeAbrirSozinho()) {
                    Toast.makeText(Ligar.this, aviso, Toast.LENGTH_LONG).show();
                }
            }
        }, 3500);
    }

    private boolean abrir(Activity a, Intent i) {
        try {
            a.startActivity(i);     // (sem perguntar antes se existe: o Android 11 responde "não" mesmo existindo)
            return true;
        } catch (Throwable erro) {
            Log.i(MARCA, "nao abriu " + i.getAction() + ": " + erro);
            return false;
        }
    }

    // ------------------------------------------------------------ as portas por onde o Android pergunta
    /** As telas do jogo que atendem o Arduino no USB ou a tecla Home (menos a tela do próprio jogo). */
    private List<ComponentName> portas() {
        if (asPortas != null) {
            return asPortas;
        }
        PackageManager pm = getPackageManager();
        List<ComponentName> doJogo = achar(pm, new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER));
        doJogo.addAll(achar(pm, new Intent(Intent.ACTION_MAIN).addCategory("android.intent.category.LEANBACK_LAUNCHER")));
        List<ComponentName> todas = achar(pm, casa());
        todas.addAll(achar(pm, new Intent(USB)));
        List<ComponentName> r = new ArrayList<ComponentName>();
        for (ComponentName c : todas) {
            if (!doJogo.contains(c) && !r.contains(c)) {
                r.add(c);
            }
        }
        asPortas = r;
        return r;
    }

    private static Intent casa() {
        return new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME);
    }

    private List<ComponentName> achar(PackageManager pm, Intent i) {
        i.setPackage(getPackageName());
        int desligadas = Build.VERSION.SDK_INT >= 24 ? PackageManager.MATCH_DISABLED_COMPONENTS
                : PackageManager.GET_DISABLED_COMPONENTS;
        List<ComponentName> r = new ArrayList<ComponentName>();
        for (ResolveInfo x : pm.queryIntentActivities(i, desligadas)) {
            if (x.activityInfo != null) {
                r.add(new ComponentName(x.activityInfo.packageName, x.activityInfo.name));
            }
        }
        return r;
    }

    private void fecharPortas() {
        PackageManager pm = getPackageManager();
        SharedPreferences p = getSharedPreferences(GUARDADO, MODE_PRIVATE);
        for (ComponentName c : portas()) {
            try {
                int era = pm.getComponentEnabledSetting(c);
                if (era == PackageManager.COMPONENT_ENABLED_STATE_DISABLED || (daCasa(c) && unicaTelaInicial())) {
                    continue;
                }
                // (guarda antes de desligar: se a luz cair no meio, a volta continua certa)
                p.edit().putInt("porta:" + c.getClassName(), era).commit();
                pm.setComponentEnabledSetting(c, PackageManager.COMPONENT_ENABLED_STATE_DISABLED, PackageManager.DONT_KILL_APP);
                Log.i(MARCA, "ate a ativacao, desligada: " + c.getClassName());
            } catch (Throwable erro) {
                Log.w(MARCA, "fechar " + c, erro);
            }
        }
    }

    private void abrirPortas() {
        PackageManager pm = getPackageManager();
        SharedPreferences p = getSharedPreferences(GUARDADO, MODE_PRIVATE);
        for (String chave : new ArrayList<String>(p.getAll().keySet())) {
            if (!chave.startsWith("porta:")) {
                continue;
            }
            String classe = chave.substring(6);
            try {
                pm.setComponentEnabledSetting(new ComponentName(getPackageName(), classe), p.getInt(chave, 0),
                        PackageManager.DONT_KILL_APP);
                Log.i(MARCA, "de volta: " + classe);
            } catch (Throwable erro) {
                Log.w(MARCA, "abrir " + classe, erro);     // (a versão nova do jogo pode não ter mais essa tela)
            }
            p.edit().remove(chave).apply();
        }
    }

    /** O jogo já é a tela inicial deste aparelho? Então o Android o abre ao ligar, sem permissão nenhuma.
     *  Só é perguntado do Android 10 em diante, e a quem sabe: do 11 em diante um app não enxerga as telas
     *  iniciais dos outros, e perguntando "qual abre?" a resposta era sempre a do próprio jogo. */
    private boolean jaEhATelaInicial() {
        try {
            android.app.role.RoleManager papeis = (android.app.role.RoleManager) getSystemService("role");
            return papeis != null && papeis.isRoleHeld(android.app.role.RoleManager.ROLE_HOME);
        } catch (Throwable erro) {
            return false;
        }
    }

    private boolean daCasa(ComponentName c) {
        return achar(getPackageManager(), casa()).contains(c);
    }

    /** Não há outra tela inicial ligada neste aparelho? (Do Android 11 em diante um app não enxerga as dos
     *  outros: lá responde não.) */
    private boolean unicaTelaInicial() {
        if (Build.VERSION.SDK_INT >= 30) {
            return false;
        }
        for (ResolveInfo x : getPackageManager().queryIntentActivities(casa(), PackageManager.MATCH_DEFAULT_ONLY)) {
            // (prioridade negativa: a tela vazia que o Android usa enquanto liga)
            if (x.activityInfo != null && x.priority >= 0 && !"android".equals(x.activityInfo.packageName)
                    && !getPackageName().equals(x.activityInfo.packageName)) {
                return false;
            }
        }
        return true;
    }

    /** O jogo traz o próprio aviso de "ligou" (e o guarda, e o menu "DEVOLVER A TV" que manda nos dois)? */
    boolean jogoAbre() {
        return "sim".equals(noManifesto(JOGO_ABRE));
    }

    /** O operador devolveu a TV no menu do jogo: a tela inicial dele está desligada, e não foi por aqui. */
    boolean devolvida() {
        try {
            SharedPreferences p = getSharedPreferences(GUARDADO, MODE_PRIVATE);
            for (ComponentName c : portas()) {
                if (jogoAbre() && daCasa(c) && !p.contains("porta:" + c.getClassName())
                        && getPackageManager().getComponentEnabledSetting(c) == PackageManager.COMPONENT_ENABLED_STATE_DISABLED) {
                    return true;
                }
            }
        } catch (Throwable erro) {
            Log.w(MARCA, "devolvida", erro);
        }
        return false;
    }

    // ------------------------------------------------------------ abrir o jogo
    static boolean abrirJogo(Context c) {
        PackageManager pm = c.getPackageManager();
        Intent i = pm.getLaunchIntentForPackage(c.getPackageName());
        if (i == null && Build.VERSION.SDK_INT >= 21) {
            i = pm.getLeanbackLaunchIntentForPackage(c.getPackageName());
        }
        if (i == null) {
            return false;
        }
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        c.startActivity(i);
        return true;
    }
}
