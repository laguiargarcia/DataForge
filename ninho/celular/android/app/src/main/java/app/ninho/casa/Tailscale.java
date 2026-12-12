package app.ninho.casa;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.os.SystemClock;

/**
 * O pedido de conectar ao app do Tailscale (com.tailscale.ipn.CONNECT_VPN). O Tailscale o aceita de
 * qualquer app, sem permissão, numa activity transparente (AutomationActivity) e num receiver
 * (IPNReceiver); a activity acorda com mais certeza um Tailscale parado, e o receiver fica para as
 * versões que ainda não a têm. Com a rede já ligada, o pedido não muda nada.
 */
final class Tailscale {

    static final String PACOTE = "com.tailscale.ipn";
    static final String ACAO_CONECTAR = "com.tailscale.ipn.CONNECT_VPN";

    // A activity do Tailscale tira a casca da frente por um instante: sem este intervalo, a volta
    // dela poderia pedir de novo.
    private static final long INTERVALO_MS = 10_000;
    private static long ultimoPedido = -INTERVALO_MS;

    private Tailscale() {}

    /** Pede ao Tailscale para conectar; false quando ele não está instalado. */
    static boolean conectar(Activity activity) {
        long agora = SystemClock.elapsedRealtime();
        if (agora - ultimoPedido < INTERVALO_MS) {
            return true;
        }
        ultimoPedido = agora;
        Intent pedido = new Intent(ACAO_CONECTAR).setPackage(PACOTE);
        try {
            activity.startActivity(pedido);
            return true;
        } catch (ActivityNotFoundException semActivity) {
            if (activity.getPackageManager().queryBroadcastReceivers(pedido, 0).isEmpty()) {
                return false;
            }
            activity.sendBroadcast(pedido);
            return true;
        }
    }
}
